"""Work recovery: getting a student back on track after a long absence, or
up to speed after joining mid-year.

A coordinator (named on the Settings page) starts a plan for a student. The
student's current courses come from Canvas, and each course's teacher gets a
task in Insights with the work from the time the student was out already
listed from Canvas, with whether the student has turned each piece in.
Teachers sort it: required (with a date), modified, or excused, add anything
Canvas doesn't know (a lab, a presentation), and save. Optionally, they can
let Insights excuse items in the gradebook and give the student the new due
dates in Canvas.

The student sees one plan across all their classes, ticks off what's done,
and gets a Canvas message as each class's part is ready. The coordinator
sees who has filled in their part, reminds the rest, and closes the plan
when the student is caught up.

Who sees what: coordinators and Insights admins see every plan; a teacher
sees the plans for students in their courses (their own courses' parts to
fill in, the rest read-only); a student sees their own. Nothing about grades
is kept: only whether each assignment had been turned in when the teacher
opened the plan.
"""

from __future__ import annotations

import time
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from flask import Blueprint, current_app, jsonify, render_template, request, session, url_for

from . import settings_store
from .canvas import CanvasAuthError, CanvasClient, CanvasError, CanvasPermissionError
from .oauth import clear_token, current_token
from .settings_store import school as school_settings
from .sources import parse_time
from .store import StoreError, new_id

bp = Blueprint("recovery", __name__)

PLANS = "recovery_plans"
MAX_TEXT = 4000
KINDS = {"absence": "Extended absence", "transfer": "Joining mid-year"}
DECISIONS = ("required", "modified", "excused", "done")


class Refusal(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


# --- Plumbing --------------------------------------------------------------------


def _store():
    return current_app.extensions["request_store"]


def _now() -> datetime:
    clock = current_app.extensions.get("clock")
    return clock() if clock else datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _tz() -> ZoneInfo:
    return ZoneInfo(school_settings().timezone)


def _today() -> date:
    return _now().astimezone(_tz()).date()


def _me() -> dict:
    user = session.get("user") or {}
    uid = str(user.get("canvas_user_id") or "")
    return {"id": int(uid) if uid.isdigit() else 0, "name": user.get("name", ""),
            "email": (user.get("email") or "").lower()}


def _text(value, limit: int = MAX_TEXT) -> str:
    return str(value or "").replace("\r\n", "\n").strip()[:limit]


def _date(value, what: str = "Date") -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        raise Refusal(400, f"{what} isn't a date.")


def _client() -> CanvasClient:
    token = current_token()
    if token is None:
        raise CanvasAuthError("no token", 401)
    s = current_app.config["SETTINGS"]
    return CanvasClient(s.canvas_base_url, token, current_app.extensions["http"],
                        sleep=current_app.extensions.get("sleep") or time.sleep)


def coordinator() -> bool:
    return settings_store.can_edit("recovery")


def _error(status: int, code: str, message: str, **extra):
    return jsonify({"error": code, "message": message, **extra}), status


def _guard(fn):
    def wrapper(*args, **kwargs):
        if not (session.get("user") and session.get("desk")):
            return _error(403, "forbidden", "Open Insights from the left-hand menu in Canvas.")
        if request.method != "GET":
            from .desk import _csrf_ok

            if not _csrf_ok():
                return _error(400, "csrf", "Reload the page and try again.")
        try:
            return fn(*args, **kwargs)
        except Refusal as e:
            return _error(e.status, "refused", e.message)
        except CanvasAuthError:
            clear_token()
            return _error(401, "reauth", "Canvas needs you to sign in again.",
                          reauth_url=url_for("oauth.start", next="recovery"))
        except CanvasPermissionError as e:
            current_app.logger.warning("recovery: %s", e)
            return _error(403, "forbidden", "Canvas didn't allow that. " + str(e))
        except CanvasError as e:
            current_app.logger.warning("recovery: %s", e)
            return _error(502, "canvas", "Canvas didn't respond as expected. Try again in a minute.")
        except StoreError as e:
            current_app.logger.error("recovery store: %s", e)
            return _error(503, "store", "Couldn't save or read plans just now. Try again in a minute.")

    wrapper.__name__ = fn.__name__
    return wrapper


# --- Who sees a plan ------------------------------------------------------------------


def _teaching_ids() -> set[int]:
    from .desk import my_courses

    try:
        return {c["id"] for c in my_courses(_client(), "teacher")}
    except CanvasPermissionError:
        return set()


def _relation(doc: dict, teaching: set[int] | None = None) -> str:
    me = _me()["id"]
    if coordinator():
        return "coordinator"
    if doc.get("student_id") == me:
        return "student"
    if me in (doc.get("teacher_ids") or []):
        return "teacher"
    teaching = _teaching_ids() if teaching is None else teaching
    if teaching & {int(c) for c in (doc.get("courses") or {})}:
        return "teacher"
    from .planner import advises

    if advises(me, doc.get("student_id") or 0):
        return "advisor"  # reads their advisee's plan
    return ""


def _plan(doc_id: str) -> tuple[dict, str]:
    doc = _store().get(PLANS, doc_id)
    if not doc:
        raise Refusal(404, "No such plan.")
    doc["id"] = doc_id
    rel = _relation(doc)
    if not rel:
        raise Refusal(403, "You can't see this plan.")
    return doc, rel


def _mine_to_fill(doc: dict, course_id: str, teaching: set[int] | None = None) -> bool:
    c = (doc.get("courses") or {}).get(course_id) or {}
    me = _me()["id"]
    if me in (c.get("teacher_ids") or []):
        return True
    teaching = _teaching_ids() if teaching is None else teaching
    return int(course_id) in teaching


# --- Summaries ---------------------------------------------------------------------------


def _course_view(c: dict, rel: str) -> dict:
    items = c.get("items") or []
    out = {k: c.get(k) for k in ("name", "code", "teacher_names", "status", "sessions_missed", "notes",
                                 "submitted_by", "submitted_at", "canvas_applied")}
    if rel != "student" and c.get("canvas_changes"):
        out["canvas_changes"] = c["canvas_changes"]
    out["items"] = items if rel != "student" or c.get("status") == "done" else []
    out["counts"] = {d: sum(1 for i in items if i.get("decision") == d) for d in DECISIONS}
    out["done_by_student"] = sum(1 for i in items if i.get("student_done"))
    out["to_do"] = sum(1 for i in items if i.get("decision") in ("required", "modified"))
    return out


def summary(doc: dict) -> dict:
    courses = doc.get("courses") or {}
    filled = sum(1 for c in courses.values() if c.get("status") in ("done", "not_needed"))
    to_do = done = 0
    for c in courses.values():
        for i in c.get("items") or []:
            if i.get("decision") in ("required", "modified"):
                to_do += 1
                done += 1 if i.get("student_done") else 0
    return {"id": doc["id"], "student_id": doc.get("student_id"), "student_name": doc.get("student_name", ""),
            "kind": doc.get("kind"), "kind_label": KINDS.get(doc.get("kind"), ""), "start": doc.get("start", ""),
            "end": doc.get("end", ""), "respond_by": doc.get("respond_by", ""), "status": doc.get("status", "open"),
            "created_at": doc.get("created_at", ""), "created_by": doc.get("created_by", ""),
            "courses": len(courses), "filled": filled, "items_to_do": to_do, "items_done": done,
            "waiting_on": sorted({n for c in courses.values() if c.get("status") == "waiting" for n in c.get("teacher_names") or []}),
            "class_of": doc.get("class_of")}


def _payload(doc: dict, rel: str) -> dict:
    teaching = _teaching_ids() if rel == "teacher" else set()
    courses = []
    for cid, c in sorted((doc.get("courses") or {}).items(), key=lambda kv: kv[1].get("name", "").lower()):
        view = _course_view(c, rel)
        view["course_id"] = int(cid)
        if rel == "coordinator":
            m = _messaged(doc) if "messaged" in doc else {}
            view["teachers"] = [{"id": t, "name": n, "messaged_at": m.get(str(t), "")}
                                for t, n in zip(c.get("teacher_ids") or [], c.get("teacher_names") or [])]
        view["mine"] = rel == "teacher" and _mine_to_fill(doc, cid, teaching)
        view["can_edit"] = view["mine"] or rel == "coordinator"
        courses.append(view)
    out = summary(doc)
    out.update(relation=rel, courses=courses, note=doc.get("note", ""), student_email=doc.get("student_email", "")
               if rel != "student" else "", log=list(reversed(doc.get("log") or []))[:30] if rel == "coordinator" else [],
               lookahead_days=school_settings().absence_lookahead_days,
               messaged_tracked="messaged" in doc)  # plans started before this was kept don't say
    return out


def _log(doc: dict, what: str) -> None:
    log = list(doc.get("log") or [])
    log.append({"at": _iso(_now()), "by": _me()["name"], "what": what})
    doc["log"] = log[-200:]


# --- Canvas -----------------------------------------------------------------------------


def _student_courses(client: CanvasClient, student_id: int) -> list[dict]:
    """The student's current courses with their teachers: from Canvas when
    the coordinator can read them, else from the 4-year planner's copy."""
    from .desk import _term_over

    try:
        rows = client.get_all(f"/users/{student_id}/courses", {"enrollment_state": "active", "state[]": ["available"],
                                                                "include[]": ["teachers", "term"]})
        out = []
        for c in rows:
            if _term_over(c):
                continue
            if not any(e.get("type") in ("student", "StudentEnrollment") for e in c.get("enrollments") or []):
                continue
            out.append({"id": c["id"], "name": c.get("name") or "", "code": c.get("course_code") or "",
                        "teachers": [{"id": t["id"], "name": t.get("display_name") or ""} for t in c.get("teachers") or []]})
        return sorted(out, key=lambda c: c["name"].lower())
    except CanvasPermissionError:
        pass
    from .planner import STUDENTS, active_course

    doc = _store().get(STUDENTS, str(student_id)) or {}
    today = _today()
    out = []
    for c in doc.get("history") or []:
        if active_course(c, today):
            out.append({"id": c["course_id"], "name": c.get("name", ""), "code": c.get("code", ""), "teachers": []})
    return out


def _fill_teachers(client: CanvasClient, courses: list[dict]) -> None:
    """Canvas sometimes lists a course without its teachers for the
    coordinator (or it was typed in): ask the course itself."""
    for c in courses:
        if c.get("teachers"):
            continue
        try:
            rows = client.get_all(f"/courses/{c['id']}/enrollments", {"type[]": ["TeacherEnrollment"], "per_page": 50})
            seen = {}
            for e in rows:
                if e.get("type", "TeacherEnrollment") == "TeacherEnrollment" and e.get("user_id"):
                    seen[int(e["user_id"])] = (e.get("user") or {}).get("name") or ""
            c["teachers"] = [{"id": i, "name": n} for i, n in seen.items()]
        except CanvasError as e:
            current_app.logger.info("recovery: teachers for %s: %s", c["id"], e)


def _messaged(doc: dict) -> dict:
    return doc.get("messaged") or {}


def _first_ask(client: CanvasClient, doc: dict, only: set[int] | None = None) -> list[int]:
    """Message each teacher in the plan who hasn't been asked yet: one
    message per teacher naming all their classes. Returns who got one."""
    from . import notify

    done = {int(t) for t in _messaged(doc)}
    courses = [{"id": int(cid), "name": c.get("name", ""),
                "teacher_ids": [t for t in c.get("teacher_ids") or [] if t not in done and (only is None or t in only)]}
               for cid, c in (doc.get("courses") or {}).items() if c.get("status") == "waiting"]
    if not any(c["teacher_ids"] for c in courses):
        return []
    name = doc.get("student_name", "")
    label = "a long absence" if doc.get("kind") == "absence" else "joining mid-year"
    respond_by = _date(doc.get("respond_by")) if doc.get("respond_by") else None
    by = f" by {respond_by.strftime('%a %b')} {respond_by.day}" if respond_by else ""
    return notify.to_teachers(
        client, courses, lambda names: f"Work recovery: {name}",
        lambda names: f"{name} needs a work recovery plan after {label}, for {names}. The work from that time is "
                      f"already listed from Canvas: please sort what's required, modified or excused in "
                      f"{school_settings().menu_label} > Work recovery{by}.", first=True, who=True)


def _window(doc: dict, client: CanvasClient, course_id: int) -> tuple[datetime | None, datetime]:
    """The assignments that matter: due while the student was out (and a few
    days after), or, for a new student, everything due before they joined."""
    tz = _tz()
    lookahead = school_settings().absence_lookahead_days
    if doc.get("kind") == "transfer":
        joined = date.fromisoformat(doc["start"])
        return None, datetime.combine(joined + timedelta(days=lookahead), datetime.max.time(), tz)
    start, end = date.fromisoformat(doc["start"]), date.fromisoformat(doc.get("end") or doc["start"])
    return (datetime.combine(start, datetime.min.time(), tz),
            datetime.combine(end + timedelta(days=lookahead), datetime.max.time(), tz))


def canvas_work(doc: dict, client: CanvasClient, course_id: int) -> list[dict]:
    """Assignments in the window, with whether the student turned each in."""
    from .analytics import assignment_kind
    from .desk import KIND_PREFIX

    s = school_settings()
    first, last = _window(doc, client, course_id)
    groups = {g["id"]: g.get("name", "") for g in client.get_all(f"/courses/{course_id}/assignment_groups")}
    rows = []
    for a in client.get_all(f"/courses/{course_id}/assignments", {"order_by": "due_at"}):
        due = parse_time(a.get("due_at"))
        if not due or not a.get("published", True) or due > last or (first and due < first):
            continue
        rows.append({"assignment_id": a["id"], "name": KIND_PREFIX.sub("", a.get("name") or "").strip() or a.get("name") or "",
                     "due_at": _iso(due), "url": a.get("html_url") or "",
                     "kind": assignment_kind(a.get("name", ""), groups.get(a.get("assignment_group_id"), ""), s) or "",
                     "points": a.get("points_possible")})
    if rows:
        try:
            subs = client.get_all(f"/courses/{course_id}/students/submissions",
                                  {"student_ids[]": [doc["student_id"]],
                                   "assignment_ids[]": [r["assignment_id"] for r in rows][:100]})
            by_id = {s.get("assignment_id"): s for s in subs}
            for r in rows:
                sub = by_id.get(r["assignment_id"]) or {}
                r["turned_in"] = bool(sub.get("submitted_at")) or sub.get("workflow_state") == "graded" and not sub.get("missing")
                r["missing"] = bool(sub.get("missing"))
                r["excused"] = bool(sub.get("excused"))
        except CanvasPermissionError:
            pass
    return rows


# --- Pages -------------------------------------------------------------------------------


@bp.route("/recovery")
def page():
    if not (session.get("user") and session.get("desk")):
        return render_template("message.html", title="Open Insights from Canvas",
                               message="Open Insights from the left-hand menu in Canvas, then choose Work recovery."), 401
    from .desk import csrf_token

    from . import spa

    return spa.page("recovery", "Work recovery") or render_template("recovery.html", school_name=school_settings().name, csrf=csrf_token())


@bp.route("/api/recovery")
@_guard
def overview():
    """The plans this person should see: every plan for coordinators, plans
    for students in their classes for teachers, and a student's own."""
    me = _me()
    store = _store()
    out = {"me": {"id": me["id"], "name": me["name"], "coordinator": coordinator(),
                  "student": bool(session.get("student"))},
           "kinds": KINDS, "mine": [], "teaching": [], "all": None}
    out["mine"] = [summary({**d}) for d in store.query(PLANS, "student_id", "==", me["id"]) if d.get("status") != "draft"]
    if not session.get("student"):
        teaching = _teaching_ids()
        found: dict[str, dict] = {}
        ids = sorted(teaching)
        for i in range(0, len(ids), 30):
            for d in store.query(PLANS, "course_ids", "array-contains-any", ids[i:i + 30]):
                found[d["id"]] = d
        rows = []
        for d in found.values():
            row = summary(d)
            mine = [cid for cid in (d.get("courses") or {}) if int(cid) in teaching]
            row["my_waiting"] = sum(1 for cid in mine if d["courses"][cid].get("status") == "waiting")
            row["my_courses"] = [d["courses"][cid].get("name", "") for cid in mine]
            rows.append(row)
        from .planner import my_advisees

        mine_ids = sorted(my_advisees(me["id"]))
        seen = {r["id"] for r in rows}
        for i in range(0, len(mine_ids), 30):
            for d in store.query(PLANS, "student_id", "in", mine_ids[i:i + 30]):
                if d["id"] not in seen:
                    row = summary(d)
                    row.update(my_waiting=0, my_courses=[], advisee=True)
                    rows.append(row)
        out["teaching"] = sorted(rows, key=lambda r: (r["status"] == "closed", -r["my_waiting"], r["created_at"]), reverse=False)
        if teaching:
            session["staff"] = True
    if coordinator():
        out["all"] = sorted((summary(d) for d in store.all(PLANS)), key=lambda r: r["created_at"], reverse=True)
    return jsonify(out)


@bp.route("/api/recovery/students")
@_guard
def find_students():
    """Coordinators: find a student by name, from people who've opened
    Insights, the 4-year planner's list, and Canvas when allowed."""
    if not coordinator():
        raise Refusal(403, "Only work recovery coordinators can start plans.")
    q = _text(request.args.get("q"), 60).lower()
    if len(q) < 2:
        return jsonify({"students": []})
    found: dict[int, dict] = {}
    from .planner import STUDENTS, is_current

    today = _today()
    for d in _store().all(STUDENTS):
        if d.get("history") and not is_current(d, today):
            continue  # graduated or left
        if q in (d.get("name") or "").lower() or q in (d.get("email") or "").lower():
            found[int(d["student_id"])] = {"id": int(d["student_id"]), "name": d.get("name", ""), "email": d.get("email", "")}
    for p in _store().all("people"):
        if p.get("student") and str(p.get("id", "")).isdigit() and (q in (p.get("name") or "").lower() or q in (p.get("email") or "").lower()):
            found.setdefault(int(p["id"]), {"id": int(p["id"]), "name": p.get("name", ""), "email": p.get("email", "")})
    account = (session.get("desk") or {}).get("account_id")
    if account and len(found) < 10:
        try:
            for u in _client().get(f"/accounts/{account}/users", {"search_term": q, "enrollment_type": "student", "per_page": 15}) or []:
                found.setdefault(int(u["id"]), {"id": int(u["id"]), "name": u.get("name", ""),
                                                "email": (u.get("login_id") or u.get("email") or "").lower()})
        except CanvasError:
            pass
    rows = sorted(found.values(), key=lambda p: p["name"].lower())[:15]
    return jsonify({"students": rows})


@bp.route("/api/recovery/students/<int:student_id>/courses")
@_guard
def student_courses(student_id):
    if not coordinator():
        raise Refusal(403, "Only work recovery coordinators can start plans.")
    return jsonify({"courses": _student_courses(_client(), student_id)})


@bp.route("/api/recovery/plans", methods=["POST"])
@_guard
def create():
    if not coordinator():
        raise Refusal(403, "Only work recovery coordinators can start plans.")
    body = request.get_json(silent=True) or {}
    kind = body.get("kind") if body.get("kind") in KINDS else None
    if not kind:
        raise Refusal(400, "Choose an absence or a new student.")
    try:
        student_id = int(body.get("student_id"))
    except (TypeError, ValueError):
        raise Refusal(400, "Choose a student.")
    start = _date(body.get("start"), "The first day")
    end = _date(body.get("end"), "The last day") if kind == "absence" else None
    if not start:
        raise Refusal(400, "Give the first day away." if kind == "absence" else "Give the day they joined.")
    if end and end < start:
        raise Refusal(400, "The last day is before the first.")
    respond_by = _date(body.get("respond_by"), "Respond by")
    chosen = {int(c) for c in body.get("course_ids") or [] if str(c).isdigit()}
    me = _me()
    # Starting twice (a double click, or trying again after an error) gives back the same plan.
    request_id = _text(body.get("request_id"), 64)
    for d in _store().query(PLANS, "student_id", "==", student_id):
        same_form = request_id and d.get("request_id") == request_id
        just_now = (d.get("created_by_id") == me["id"] and d.get("kind") == kind and d.get("start") == str(start)
                    and d.get("status") == "open" and (parse_time(d.get("created_at")) or datetime.min.replace(tzinfo=timezone.utc))
                    > _now() - timedelta(minutes=15))
        if same_form or just_now:
            return jsonify({"id": d["id"], "existing": True}), 200
    client = _client()
    courses = [c for c in _student_courses(client, student_id) if c["id"] in chosen]
    for extra in body.get("extra_courses") or []:
        # A course Canvas didn't list for the coordinator, typed in.
        if isinstance(extra, dict) and str(extra.get("id", "")).isdigit() and int(extra["id"]) not in {c["id"] for c in courses}:
            courses.append({"id": int(extra["id"]), "name": _text(extra.get("name"), 200) or f"Course {extra['id']}",
                            "code": "", "teachers": []})
    if not courses:
        raise Refusal(400, "Choose at least one class.")
    _fill_teachers(client, courses)
    name = _text(body.get("student_name"), 200)
    email = _text(body.get("student_email"), 200).lower()
    now = _iso(_now())
    from .desk import _class_year

    doc = {
        "student_id": student_id, "student_name": name, "student_email": email, "class_of": _class_year(email),
        "kind": kind, "start": str(start), "end": str(end) if end else "", "respond_by": str(respond_by) if respond_by else "",
        "note": _text(body.get("note"), 2000), "status": "open",
        "created_at": now, "created_by": me["name"], "created_by_id": me["id"],
        "course_ids": sorted(c["id"] for c in courses),
        "teacher_ids": sorted({t["id"] for c in courses for t in c["teachers"]}),
        "courses": {str(c["id"]): {"name": c["name"], "code": c.get("code", ""),
                                   "teacher_ids": [t["id"] for t in c["teachers"]],
                                   "teacher_names": [t["name"] for t in c["teachers"]],
                                   "status": "waiting", "items": [], "notes": "", "sessions_missed": None,
                                   "prefilled": False} for c in courses},
        "log": [{"at": now, "by": me["name"], "what": "Started the plan"}],
        "request_id": request_id, "messaged": {},
    }
    doc_id = _store().create(PLANS, doc)
    current_app.logger.info("recovery plan %s started by user %s", doc_id, me["id"])
    # Teachers are messaged by a second request (/notify), so a slow Canvas can't
    # make starting the plan look like it failed.
    return jsonify({"id": doc_id, "no_teachers": [c["name"] for c in courses if not c["teachers"]]}), 201


@bp.route("/api/recovery/plans/<doc_id>/notify", methods=["POST"])
@_guard
def notify_teachers(doc_id):
    """Message the plan's teachers who haven't been asked yet. Safe to repeat."""
    doc, rel = _plan(doc_id)
    if rel != "coordinator":
        raise Refusal(403, "Only coordinators message teachers.")
    from . import notify

    if not notify.first_right_away():
        return jsonify({"sent": 0, "later": True, **_payload(doc, rel)})
    got = _first_ask(_client(), doc)
    saved = _record_messaged(doc_id, got, "Messaged")
    return jsonify({"sent": len(got), "later": False, **_payload(saved, rel)})


def _record_messaged(doc_id: str, got: list[int], what: str) -> dict:
    now = _iso(_now())

    def change(d):
        m = dict(d.get("messaged") or {})
        for t in got:
            m[str(t)] = now
        d["messaged"] = m
        if got:
            _log(d, f"{what} {len(got)} teacher{'s' if len(got) != 1 else ''}")
        return d

    saved = _store().update(PLANS, doc_id, change)
    saved["id"] = doc_id
    return saved


@bp.route("/api/recovery/plans/<doc_id>")
@_guard
def plan(doc_id):
    doc, rel = _plan(doc_id)
    return jsonify(_payload(doc, rel))


@bp.route("/api/recovery/plans/<doc_id>/courses/<int:course_id>/work")
@_guard
def course_work(doc_id, course_id):
    """The Canvas work from the student's time away, for the teacher to sort.
    Items already sorted keep their decisions."""
    doc, rel = _plan(doc_id)
    cid = str(course_id)
    if cid not in (doc.get("courses") or {}):
        raise Refusal(404, "That class isn't in this plan.")
    if not (rel == "coordinator" or (rel == "teacher" and _mine_to_fill(doc, cid))):
        raise Refusal(403, "Only this class's teachers can fill in its part.")
    existing = {i.get("assignment_id"): i for i in doc["courses"][cid].get("items") or [] if i.get("assignment_id")}
    rows = []
    for r in canvas_work(doc, _client(), course_id):
        old = existing.get(r["assignment_id"])
        rows.append({**r, **({k: old.get(k) for k in ("id", "decision", "due", "note", "student_done") if k in old} if old else {})})
    return jsonify({"items": rows, "due_time": _due_time(_client(), course_id)})


def _due_time(client: CanvasClient, course_id: int) -> str:
    from .sources import default_due_time

    return default_due_time(client, course_id, current_app.extensions.setdefault("due_times", {}))


def _clean_items(raw, canvas_ids: set) -> list[dict]:
    out = []
    for i in (raw or [])[:120]:
        if not isinstance(i, dict):
            continue
        decision = i.get("decision") if i.get("decision") in DECISIONS else ""
        name = _text(i.get("name"), 300)
        if not name:
            continue
        aid = i.get("assignment_id")
        aid = int(aid) if str(aid or "").isdigit() else None
        due = _date(i.get("due"), "A due date")
        out.append({"id": _text(i.get("id"), 40) or new_id(), "assignment_id": aid, "name": name,
                    "kind": i.get("kind") if i.get("kind") in ("S", "F") else "",
                    "due_at": _text(i.get("due_at"), 40), "url": _text(i.get("url"), 500) if aid else "",
                    "turned_in": bool(i.get("turned_in")), "missing": bool(i.get("missing")),
                    "decision": decision, "due": str(due) if due and decision in ("required", "modified") else "",
                    "note": _text(i.get("note"), 1000), "student_done": bool(i.get("student_done"))})
    return out


@bp.route("/api/recovery/plans/<doc_id>/courses/<int:course_id>", methods=["POST"])
@_guard
def save_course(doc_id, course_id):
    """A teacher's part: each item's decision, extra items, notes. With
    `share`, the student is told; with `canvas`, excused items are excused
    in the gradebook and new dates are given to the student in Canvas."""
    doc, rel = _plan(doc_id)
    cid = str(course_id)
    if cid not in (doc.get("courses") or {}):
        raise Refusal(404, "That class isn't in this plan.")
    if not (rel == "coordinator" or (rel == "teacher" and _mine_to_fill(doc, cid))):
        raise Refusal(403, "Only this class's teachers can fill in its part.")
    body = request.get_json(silent=True) or {}
    items = _clean_items(body.get("items"), set())
    not_needed = bool(body.get("not_needed"))
    share = bool(body.get("share"))
    if share and not not_needed and any(i["decision"] == "" for i in items):
        raise Refusal(400, "Choose required, modified, excused or already done for every item, or remove it.")
    me, now = _me(), _iso(_now())
    sessions = body.get("sessions_missed")
    try:
        sessions = int(sessions) if sessions not in (None, "") else None
    except (TypeError, ValueError):
        raise Refusal(400, "Class sessions missed should be a number.")

    applied = {"excused": [], "dates": [], "failed": []}
    if share and body.get("canvas") and not not_needed:
        client = _client()
        tz = _tz()
        due_time = _due_time(client, course_id)  # Canvas's default for the course, as a date-only due date gets there
        for i in items:
            if not i["assignment_id"]:
                continue
            try:
                if i["decision"] == "excused":
                    client.put(f"/courses/{course_id}/assignments/{i['assignment_id']}/submissions/{doc['student_id']}",
                               {"submission[excuse]": "true"})
                    applied["excused"].append(i["assignment_id"])
                elif i["decision"] in ("required", "modified") and i["due"]:
                    due = datetime.combine(date.fromisoformat(i["due"]), datetime.strptime(due_time, "%H:%M").time(), tz)
                    client.post(f"/courses/{course_id}/assignments/{i['assignment_id']}/overrides", {
                        "assignment_override[student_ids][]": [doc["student_id"]],
                        "assignment_override[title]": f"Work recovery: {doc.get('student_name', '')}"[:255],
                        "assignment_override[due_at]": _iso(due)})
                    applied["dates"].append(i["assignment_id"])
            except CanvasError as e:
                current_app.logger.info("recovery canvas change for %s: %s", i["assignment_id"], e)
                applied["failed"].append(i["name"])

    def change(d):
        c = d["courses"][cid]
        was = c.get("status")
        c["items"] = items
        c["notes"] = _text(body.get("notes"), MAX_TEXT)
        c["sessions_missed"] = sessions
        c["prefilled"] = True
        if share:
            c["status"] = "not_needed" if not_needed else "done"
            c["submitted_by"] = me["name"]
            c["submitted_at"] = now
            if applied["excused"] or applied["dates"]:
                c["canvas_applied"] = {"excused": applied["excused"], "dates": applied["dates"], "at": now}
            if me["id"] and me["id"] not in c.get("teacher_ids", []) and rel == "teacher":
                c["teacher_ids"] = c.get("teacher_ids", []) + [me["id"]]
                c["teacher_names"] = c.get("teacher_names", []) + [me["name"]]
                d["teacher_ids"] = sorted(set(d.get("teacher_ids") or []) | {me["id"]})
        _log(d, ("Updated " if was in ("done", "not_needed") else "Filled in ") + c["name"] if share else "Saved a draft for " + c["name"])
        return d

    saved = _store().update(PLANS, doc_id, change)
    saved["id"] = doc_id
    if share and not not_needed:
        # What the teacher sorted against, so later Canvas changes are caught (watch.py).
        from . import watch

        try:
            watch.baseline(PLANS, doc_id, cid, watch.fingerprint(canvas_work(saved, _client(), course_id), key="assignment_id"))
            saved = _store().get(PLANS, doc_id)
            saved["id"] = doc_id
        except (CanvasError, StoreError) as e:
            current_app.logger.info("recovery %s: couldn't note the Canvas work: %s", doc_id, e)
    if share and not not_needed:
        c = saved["courses"][cid]
        n = sum(1 for i in items if i["decision"] in ("required", "modified"))
        from . import notify

        notify.to_student(_client(), saved["student_id"], f"Work recovery: {c['name']}",
                 f"Your work recovery plan for {c['name']} is ready: "
                 + (f"{n} thing{'s' if n != 1 else ''} to do" if n else "nothing to make up")
                 + f". See it in {school_settings().menu_label} > Work recovery, and talk to your teacher with any questions.",
                 course_id)
    out = _payload(saved, rel)
    out["applied"] = applied
    return jsonify(out)


@bp.route("/api/recovery/plans/<doc_id>/items/<item_id>/done", methods=["POST"])
@_guard
def tick(doc_id, item_id):
    """The student (or a coordinator) ticks an item done, or not."""
    doc, rel = _plan(doc_id)
    if rel not in ("student", "coordinator"):
        raise Refusal(403, "Only the student ticks off their work.")
    done = bool((request.get_json(silent=True) or {}).get("done", True))
    hit = [False]

    def change(d):
        for c in (d.get("courses") or {}).values():
            for i in c.get("items") or []:
                if i.get("id") == item_id:
                    i["student_done"] = done
                    i["done_at"] = _iso(_now()) if done else ""
                    hit[0] = True
        return d

    saved = _store().update(PLANS, doc_id, change)
    if not hit[0]:
        raise Refusal(404, "No such item.")
    saved["id"] = doc_id
    return jsonify(_payload(saved, rel))


@bp.route("/api/recovery/plans/<doc_id>/remind", methods=["POST"])
@_guard
def remind(doc_id):
    doc, rel = _plan(doc_id)
    if rel != "coordinator":
        raise Refusal(403, "Only coordinators send reminders.")
    from . import notify

    waiting = [{"id": int(cid), "name": c.get("name", ""), "teacher_ids": c.get("teacher_ids") or []}
               for cid, c in (doc.get("courses") or {}).items() if c.get("status") == "waiting"]
    got = notify.to_teachers(_client(), waiting, lambda names: f"Reminder: work recovery for {doc.get('student_name', '')}",
                             lambda names: f"{doc.get('student_name', '')}'s work recovery plan is still waiting for your "
                                           f"part for {names}. It's in {school_settings().menu_label} > Work recovery, "
                                           "with the work already listed from Canvas.", who=True)
    saved = _record_messaged(doc_id, got, "Reminded")
    return jsonify({"sent": len(got), **_payload(saved, rel)})


@bp.route("/api/recovery/plans/<doc_id>/status", methods=["POST"])
@_guard
def set_status(doc_id):
    doc, rel = _plan(doc_id)
    if rel != "coordinator":
        raise Refusal(403, "Only coordinators close plans.")
    new = (request.get_json(silent=True) or {}).get("status")
    if new not in ("open", "closed"):
        raise Refusal(400, "Open or closed.")

    def change(d):
        d["status"] = new
        _log(d, "Closed the plan" if new == "closed" else "Reopened the plan")
        return d

    saved = _store().update(PLANS, doc_id, change)
    saved["id"] = doc_id
    return jsonify(_payload(saved, rel))


@bp.route("/api/recovery/plans/<doc_id>/courses", methods=["POST"])
@_guard
def change_courses(doc_id):
    """Coordinators: add a class (a teacher who works with the student in
    another way, say) or take one out."""
    doc, rel = _plan(doc_id)
    if rel != "coordinator":
        raise Refusal(403, "Only coordinators change the classes in a plan.")
    body = request.get_json(silent=True) or {}
    remove = str(body.get("remove") or "")
    add = body.get("add") if isinstance(body.get("add"), dict) else None

    def change(d):
        if remove and remove in d.get("courses", {}):
            name = d["courses"].pop(remove).get("name", "")
            _log(d, f"Took out {name}")
        if add and str(add.get("id", "")).isdigit():
            cid = str(add["id"])
            known = {str(c["id"]): c for c in _student_courses(_client(), d["student_id"])}
            c = known.get(cid) or {"id": int(cid), "name": _text(add.get("name"), 200) or f"Course {cid}", "code": "", "teachers": []}
            c.setdefault("id", int(cid))
            _fill_teachers(_client(), [c])
            d.setdefault("courses", {})[cid] = {"name": c["name"], "code": c.get("code", ""),
                                                "teacher_ids": [t["id"] for t in c.get("teachers") or []],
                                                "teacher_names": [t["name"] for t in c.get("teachers") or []],
                                                "status": "waiting", "items": [], "notes": "", "sessions_missed": None,
                                                "prefilled": False}
            _log(d, f"Added {c['name']}")
        d["course_ids"] = sorted(int(c) for c in d.get("courses", {}))
        d["teacher_ids"] = sorted({t for c in d.get("courses", {}).values() for t in c.get("teacher_ids") or []})
        return d

    saved = _store().update(PLANS, doc_id, change)
    saved["id"] = doc_id
    return jsonify(_payload(saved, rel))


@bp.route("/api/recovery/plans/<doc_id>/delete", methods=["POST"])
@_guard
def delete(doc_id):
    doc, rel = _plan(doc_id)
    if rel != "coordinator":
        raise Refusal(403, "Only coordinators delete plans.")
    _store().delete(PLANS, doc_id)
    current_app.logger.warning("recovery plan %s deleted by user %s", doc_id, _me()["id"])
    return jsonify({"ok": True})


# --- Home -------------------------------------------------------------------------------


def home_items() -> list[dict]:
    """What's waiting, for the Home page. Store reads only (no Canvas)."""
    if not settings_store.feature_on("recovery"):
        return []
    me = _me()
    store = _store()
    out = []
    for d in store.query(PLANS, "student_id", "==", me["id"]):
        if d.get("status") == "closed":
            continue
        s = summary(d)
        left = s["items_to_do"] - s["items_done"]
        out.append({"area": "recovery", "kind": "student", "href": "/recovery#plan/" + d["id"],
                    "title": "Your work recovery plan",
                    "detail": (f"{left} thing{'s' if left != 1 else ''} left to do" if s["items_to_do"] else "Your teachers are filling it in")
                    + (f"; {s['courses'] - s['filled']} of {s['courses']} classes still to come" if s["filled"] < s["courses"] else ""),
                    "urgent": left > 0})
    if not session.get("student"):
        for d in store.query(PLANS, "teacher_ids", "array-contains", me["id"]):
            if d.get("status") == "closed":
                continue
            waiting = [c.get("name", "") for c in (d.get("courses") or {}).values()
                       if c.get("status") == "waiting" and me["id"] in (c.get("teacher_ids") or [])]
            if waiting:
                out.append({"area": "recovery", "kind": "teacher", "href": "/recovery#plan/" + d["id"],
                            "title": f"Work recovery for {d.get('student_name', '')}",
                            "detail": "Fill in " + ", ".join(waiting),
                            "urgent": True, "due": d.get("respond_by", "")})
            from .watch import describe

            for c in (d.get("courses") or {}).values():
                if c.get("canvas_changes") and me["id"] in (c.get("teacher_ids") or []):
                    out.append({"area": "recovery", "kind": "teacher", "href": "/recovery#plan/" + d["id"],
                                "title": f"Canvas changed: {d.get('student_name', '')}'s work recovery",
                                "detail": f"{c.get('name', '')}: {describe(c['canvas_changes'])} since you filled it in",
                                "urgent": True})
    if coordinator():
        open_plans = [d for d in store.query(PLANS, "status", "==", "open")]
        waiting = sum(1 for d in open_plans for c in (d.get("courses") or {}).values() if c.get("status") == "waiting")
        if open_plans:
            out.append({"area": "recovery", "kind": "coordinator", "href": "/recovery#all",
                        "title": f"{len(open_plans)} open work recovery plan{'s' if len(open_plans) != 1 else ''}",
                        "detail": f"{waiting} class{'es' if waiting != 1 else ''} still to fill in" if waiting else "Every class has filled in its part",
                        "urgent": False})
    if out or coordinator():
        session["recovery"] = True
    return out
