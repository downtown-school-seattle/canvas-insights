"""Requests: test accommodation bookings and planned absences, in Canvas.

Students open Insights from Canvas's left-hand menu to book
accommodations for an in-class summative or to plan an absence. Teachers
review and approve from the same page. Who someone is, their courses,
teachers and assignments all come from Canvas as the signed-in person; only
the requests themselves are stored (see store.py).

* A test booking creates a Google Calendar invite for the student and the
  teacher (two linked sittings for split tests).
* A planned absence lists, for each course the student will miss, the Canvas
  work due while they're out and shortly after. The list is read live, so
  work a teacher adds later shows up, marked as new. Each course's teacher
  approves their part, and can give the student new due dates in Canvas.
"""

from __future__ import annotations

import hmac
import re
import secrets
import time
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from flask import Blueprint, current_app, jsonify, render_template, request, session, url_for

from . import settings_store
from .settings_store import school as school_settings
from .analytics import assignment_kind
from .canvas import CanvasAuthError, CanvasClient, CanvasError, CanvasPermissionError
from .oauth import clear_token, current_token
from .sources import parse_time
from .store import StoreError

bp = Blueprint("desk", __name__)

ABSENCES = "absences"
BOOKINGS = "bookings"
PEOPLE = "people"
MAX_TEXT = 2000
MAX_ABSENCE_DAYS = 60
COURSE_CACHE_SECONDS = 300
# "(S)"/"(F)" in a title: shown as a badge instead.
KIND_PREFIX = re.compile(r"\s*\((S|F)\)\s*", re.IGNORECASE)

_course_cache: dict[tuple[str, str], tuple[float, list[dict]]] = {}


class Refusal(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


# --- Plumbing ---------------------------------------------------------------


def _settings():
    return current_app.config["SETTINGS"]


def _store():
    return current_app.extensions["request_store"]


def _students_on() -> bool:
    from . import notify

    return notify.students_on()


def _calendar():
    return current_app.extensions["calendar"]


def _tz() -> ZoneInfo:
    return ZoneInfo(school_settings().timezone)


def _now() -> datetime:
    clock = current_app.extensions.get("clock")
    return clock() if clock else datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _me() -> dict:
    user = session.get("user") or {}
    return {"id": int(user["canvas_user_id"]), "name": user.get("name", ""), "email": user.get("email", "")}


def _allowed() -> bool:
    return bool(session.get("user") and session.get("desk"))


def _is_admin() -> bool:
    # Insights admins only (INSIGHTS_ADMINS), not every Canvas admin role.
    from . import settings_store

    return settings_store.is_admin()


def _client() -> CanvasClient:
    token = current_token()
    if token is None:
        raise CanvasAuthError("no token", 401)
    s = _settings()
    return CanvasClient(s.canvas_base_url, token, current_app.extensions["http"],
                        sleep=current_app.extensions.get("sleep") or time.sleep)


def _error(status: int, code: str, message: str, **extra):
    return jsonify({"error": code, "message": message, **extra}), status


def _guard(fn):
    """Common checks and error handling for the JSON endpoints."""

    def wrapper(*args, **kwargs):
        if not _allowed():
            return _error(403, "forbidden", "Open Insights from the left-hand menu in Canvas.")
        if request.method != "GET" and not _csrf_ok():
            return _error(400, "csrf", "Reload the page and try again.")
        try:
            return fn(*args, **kwargs)
        except Refusal as e:
            return _error(e.status, "refused", e.message)
        except CanvasAuthError:
            clear_token()
            return _error(401, "reauth", "Canvas needs you to sign in again.",
                          reauth_url=url_for("oauth.start", next="desk"))
        except CanvasPermissionError as e:
            current_app.logger.warning("requests: %s", e)
            return _error(403, "forbidden", "Canvas didn't allow that. " + str(e))
        except CanvasError as e:
            current_app.logger.warning("requests: %s", e)
            return _error(502, "canvas", "Canvas didn't respond as expected. Try again in a minute.")
        except StoreError as e:
            current_app.logger.error("requests store: %s", e)
            return _error(503, "store", "Couldn't save or read requests just now. Try again in a minute.")

    wrapper.__name__ = fn.__name__
    return wrapper


def csrf_token() -> str:
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(32)
    return session["csrf"]


def _due_time(client: CanvasClient, course_id: int) -> str:
    from .sources import default_due_time

    return default_due_time(client, course_id, current_app.extensions.setdefault("due_times", {}))


def _csrf_ok() -> bool:
    sent = request.headers.get("X-CSRF-Token", "")
    return bool(session.get("csrf")) and hmac.compare_digest(sent, session["csrf"]) and request.is_json


def _text(value, limit: int = MAX_TEXT) -> str:
    return str(value or "").strip()[:limit]


def _date(value) -> date:
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        raise Refusal(400, "Choose a valid date.")


def remember_person(user_id: str, name: str, email: str, student: bool = False) -> None:
    """Keep each person's email, so calendar invites can reach teachers.
    Canvas doesn't let students read teachers' email addresses. Whether
    they launched as a student keeps them out of the staff people search."""
    if not email:
        return
    try:
        current_app.extensions["request_store"].put(
            PEOPLE, str(user_id), {"name": name, "email": email.lower(), "student": bool(student),
                                   "seen_at": _iso(_now())}
        )
    except StoreError as e:
        current_app.logger.warning("couldn't remember person: %s", e)


def _emails(user_ids) -> dict[int, str]:
    out = {}
    for uid in user_ids:
        person = _store().get(PEOPLE, str(uid))
        if person and person.get("email"):
            out[int(uid)] = person["email"]
    return out


# --- Canvas, as the signed-in person -----------------------------------------


def my_courses(client: CanvasClient, role: str) -> list[dict]:
    """Current courses where the signed-in person is a student ("student")
    or teaches ("teacher", including TAs)."""
    key = (session["user"]["canvas_user_id"], role)
    hit = _course_cache.get(key)
    if hit and time.time() - hit[0] < COURSE_CACHE_SECONDS:
        return hit[1]
    types = ["student"] if role == "student" else ["teacher", "ta"]
    courses: dict[int, dict] = {}
    for t in types:
        for c in client.get_all("/courses", {"enrollment_type": t, "enrollment_state": "active",
                                             "state[]": ["available"], "include[]": ["teachers", "term"]}):
            if _term_over(c):
                continue
            courses[c["id"]] = {
                "id": c["id"],
                "name": c.get("name") or "",
                "teachers": [{"id": tch["id"], "name": tch.get("display_name") or ""} for tch in c.get("teachers") or []],
            }
    result = sorted(courses.values(), key=lambda c: c["name"].lower())
    _course_cache[key] = (time.time(), result)
    return result


def _term_over(course: dict) -> bool:
    end = parse_time((course.get("term") or {}).get("end_at"))
    return bool(end and end < datetime.now(timezone.utc))


def forget_courses() -> None:
    _course_cache.clear()


def _course_work(client: CanvasClient, course_id: int, start: datetime, end: datetime) -> list[dict]:
    """Assignments in a course due in [start, end], as the signed-in person
    sees them (a student sees their own due dates)."""
    s = school_settings()
    groups = {g["id"]: g.get("name", "") for g in client.get_all(f"/courses/{course_id}/assignment_groups")}
    items = []
    for a in client.get_all(f"/courses/{course_id}/assignments", {"order_by": "due_at"}):
        due = parse_time(a.get("due_at"))
        if not due or not (start <= due <= end) or not a.get("published", True):
            continue
        items.append({
            "id": a["id"],
            "name": KIND_PREFIX.sub("", a.get("name") or "").strip() or a.get("name") or "",
            "due_at": _iso(due),
            "kind": assignment_kind(a.get("name", ""), groups.get(a.get("assignment_group_id"), ""), s),
            "url": a.get("html_url") or "",
            "created_at": a.get("created_at") or "",
        })
    return items


def _message(client: CanvasClient, recipients, subject: str, body: str, course_id: int) -> bool:
    """An email (or Canvas message) to teachers (see notify.py)."""
    from . import notify

    return notify.to_staff(client, recipients, subject, body, course_id)


def _tell_student(client: CanvasClient, student_id, subject: str, body: str, course_id: int) -> bool:
    from . import notify

    return notify.to_student(client, student_id, subject, body, course_id)


def _changes():
    from . import changes

    return changes


def _my_advisees() -> set[int]:
    try:
        from .planner import my_advisees

        return my_advisees(_me()["id"])
    except StoreError:
        return set()


def _menu() -> str:
    return school_settings().menu_label


# --- Pages ----------------------------------------------------------------------


@bp.route("/requests")
def page():
    if not _allowed():
        return render_template(
            "message.html",
            title=f"Open {_menu()} from Canvas",
            message=f"Open {_menu()} from the left-hand menu in Canvas.",
        ), 401
    s = _settings()
    from . import spa

    return spa.page("requests", "Requests") or render_template("requests.html", school_name=school_settings().name, csrf=csrf_token(),
                           admin=_is_admin(), menu_label=_menu())


@bp.route("/api/requests/me")
@_guard
def me():
    client = _client()
    s = school_settings()
    teaching = my_courses(client, "teacher")
    if teaching:
        session["staff"] = True  # shows the Scope & sequence link everywhere
    from . import accommodation_tags
    return jsonify({
        "me": _me(),
        "admin": _is_admin(),
        "sees_all": {"absences": _sees_all("absences"), "bookings": _sees_all("bookings")},
        "settings": bool(settings_store.my_areas()),
        "student_courses": my_courses(client, "student"),
        "teacher_courses": my_courses(client, "teacher"),
        "canvas_url": _settings().canvas_base_url,
        "calendar": bool(getattr(_calendar(), "enabled", False)),
        "student_invites": _students_on(),
        # Schedule changes (changes.py): on once someone processes them.
        "changes": {"on": _changes().turned_on(), "registrar": _changes().turned_on() and _changes().is_registrar(),
                    "advisor": bool(_my_advisees())},
        "options": {
            "accommodations": list(s.accommodations),
            # What this student may book: their tags' accommodations, if the
            # school bases them on differentiation tags.
            "mine": accommodation_tags.offered(_store(), _me()["id"]),
            "accommodation_notes": dict(s.accommodation_notes),
            "start_times": [{"time": t, "label": label} for t, label in s.test_start_times],
            "blocks": {name: list(b) for name, b in s.test_blocks},
            "test_minutes": s.test_minutes,
            "min_gap_minutes": s.min_gap_minutes,
            "notice_hours": s.booking_notice_hours,
            "reasons": list(s.absence_reasons),
            "lookahead_days": s.absence_lookahead_days,
            "timezone": s.timezone,
            "test_time_note": s.test_time_note,
        },
    })


# --- Planned absences -----------------------------------------------------------


def _window(start: date, end: date) -> tuple[datetime, datetime]:
    tz = _tz()
    lookahead = school_settings().absence_lookahead_days
    first = datetime.combine(start, datetime.min.time(), tz)
    last = datetime.combine(end + timedelta(days=lookahead), datetime.max.time(), tz)
    return first, last


def _check_dates(start: date, end: date) -> None:
    if end < start:
        raise Refusal(400, "The last day can't be before the first day.")
    if (end - start).days > MAX_ABSENCE_DAYS:
        raise Refusal(400, f"Plan absences of up to {MAX_ABSENCE_DAYS} days at a time.")
    if end < _now().astimezone(_tz()).date():
        raise Refusal(400, "That absence is already over.")


@bp.route("/api/requests/absence-preview")
@_guard
def absence_preview():
    start, end = _date(request.args.get("start")), _date(request.args.get("end"))
    _check_dates(start, end)
    client = _client()
    first, last = _window(start, end)
    courses = []
    for c in my_courses(client, "student"):
        courses.append({**c, "items": _course_work(client, c["id"], first, last)})
    return jsonify({"courses": courses, "returns_on": str(end + timedelta(days=1)),
                    "window_end": str(end + timedelta(days=school_settings().absence_lookahead_days))})


def _clean_plans(raw) -> dict:
    plans = {}
    for aid, p in (raw or {}).items():
        if not str(aid).isdigit() or not isinstance(p, dict):
            continue
        text, by = _text(p.get("plan")), _text(p.get("by"), 10)
        if by:
            _date(by)
        if text or by:
            plans[str(aid)] = {"plan": text, "by": by}
    return plans


@bp.route("/api/requests/absences", methods=["POST"])
@_guard
def create_absence():
    body = request.get_json(silent=True) or {}
    start, end = _date(body.get("start")), _date(body.get("end"))
    _check_dates(start, end)
    s = school_settings()
    reasons = [r for r in body.get("reasons") or [] if r in s.absence_reasons]
    if not reasons:
        raise Refusal(400, "Choose at least one reason.")
    client = _client()
    mine = {c["id"]: c for c in my_courses(client, "student")}
    chosen = body.get("courses") or {}
    if not chosen:
        raise Refusal(400, "Choose the classes you'll miss.")
    me, now = _me(), _iso(_now())
    courses = {}
    for cid, plan in chosen.items():
        if not str(cid).isdigit() or int(cid) not in mine:
            raise Refusal(400, "Those classes don't match your current courses.")
        c = mine[int(cid)]
        if not c["teachers"]:
            raise Refusal(400, f"Canvas doesn't list a teacher for {c['name']}.")
        plan = plan if isinstance(plan, dict) else {}
        extra = _text(plan.get("extra"))
        courses[str(c["id"])] = {
            "name": c["name"],
            "teacher_ids": [t["id"] for t in c["teachers"]],
            "teacher_names": [t["name"] for t in c["teachers"]],
            "status": "pending",
            "plans": _clean_plans(plan.get("plans")),
            "extra": [{"text": extra, "by": "student", "by_name": me["name"], "at": now}] if extra else [],
            "new_due": {},
            "decided_by": "", "decided_at": "", "teacher_note": "", "updated_after_decision": False,
        }
    doc = {
        "student_id": me["id"], "student_name": me["name"], "student_email": me["email"],
        "start": str(start), "end": str(end), "reasons": reasons, "note": _text(body.get("note")),
        "created_at": now, "updated_at": now, "status": "active",
        "course_ids": sorted(int(c) for c in courses),
        "teacher_ids": sorted({t for c in courses.values() for t in c["teacher_ids"]}),
        "courses": courses,
    }
    doc_id = _store().create(ABSENCES, doc)
    dates = _dates_text(doc)
    from . import notify

    notify.to_teachers(client, [{"id": int(cid), **c} for cid, c in courses.items()],
                       lambda names: f"Planned absence: {me['name']}, {dates}",
                       lambda names: f"{me['name']} has planned an absence ({dates}; {', '.join(reasons).lower()}) and will "
                                     f"miss {names}. Their plan is waiting for your approval in "
                                     f"{_menu()} (Canvas's left-hand menu).", first=True)
    return jsonify({"id": doc_id}), 201


def _dates_text(doc: dict) -> str:
    a, b = date.fromisoformat(doc["start"]), date.fromisoformat(doc["end"])
    fmt = lambda d: d.strftime("%a %b ") + str(d.day)  # noqa: E731
    return fmt(a) if a == b else f"{fmt(a)} to {fmt(b)}"


def _sees_all(kind: str) -> bool:
    """Admins, and the people named on the Settings page to see every
    planned absence ("absences") or accommodation booking ("bookings").
    Seeing doesn't let them change anything."""
    if _is_admin():
        return True
    me = settings_store.my_id()
    lst = "absence_viewers" if kind == "absences" else "booking_viewers"
    return me > 0 and me in settings_store.editor_ids(lst)


def _absence_for(doc_id: str, client: CanvasClient) -> tuple[dict, str, set[int]]:
    """The absence, the viewer's relation to it ("student", "teacher",
    "admin") and the courses they may act on as its teacher."""
    doc = _store().get(ABSENCES, doc_id)
    if doc is None:
        raise Refusal(404, "That planned absence doesn't exist.")
    me = _me()
    if doc["student_id"] == me["id"]:
        return doc, "student", set()
    teaching = {c["id"] for c in my_courses(client, "teacher")} & set(doc["course_ids"])
    if teaching:
        return doc, "teacher", teaching
    if _is_admin():
        return doc, "admin", set()
    if _sees_all("absences"):
        return doc, "viewer", set()
    raise Refusal(404, "That planned absence doesn't exist.")


def _absence_summary(doc: dict) -> dict:
    return {
        "id": doc["id"], "student_id": doc["student_id"], "student_name": doc["student_name"],
        "start": doc["start"], "end": doc["end"], "reasons": doc["reasons"], "status": doc["status"],
        "created_at": doc["created_at"],
        "courses": [{"course_id": int(cid), "name": c["name"], "status": c["status"],
                     "teacher_ids": c["teacher_ids"], "teacher_names": c["teacher_names"],
                     "updated_after_decision": c.get("updated_after_decision", False)}
                    for cid, c in sorted(doc["courses"].items(), key=lambda kv: kv[1]["name"].lower())],
    }


@bp.route("/api/requests/absences/<doc_id>")
@_guard
def absence(doc_id: str):
    client = _client()
    doc, relation, teaching = _absence_for(doc_id, client)
    first, last = _window(date.fromisoformat(doc["start"]), date.fromisoformat(doc["end"]))
    courses = []
    for cid, c in sorted(doc["courses"].items(), key=lambda kv: kv[1]["name"].lower()):
        try:
            items = _course_work(client, int(cid), first, last)
            items_note = ""
        except CanvasPermissionError:
            items, items_note = [], "Canvas didn't let you read this course's assignments."
        for it in items:
            it["new"] = bool(it["created_at"] and it["created_at"] > doc["created_at"])
            it["plan"] = c["plans"].get(str(it["id"]))
            it["new_due"] = c["new_due"].get(str(it["id"]))
        # Plans for work no longer in the window (moved or deleted) stay visible.
        listed = {str(it["id"]) for it in items}
        gone = [{"id": int(aid), **p} for aid, p in c["plans"].items() if aid not in listed]
        decides = int(cid) in teaching
        courses.append({**{k: v for k, v in c.items() if k not in ("plans", "new_due")},
                        "course_id": int(cid), "items": items, "items_note": items_note, "other_plans": gone,
                        "can_decide": decides,
                        # New due dates start at the course's default time in Canvas.
                        "due_time": _due_time(client, int(cid)) if decides else ""})
    return jsonify({**_absence_summary(doc), "note": doc["note"], "relation": relation,
                    "returns_on": str(date.fromisoformat(doc["end"]) + timedelta(days=1)),
                    "courses": courses, "canvas_url": _settings().canvas_base_url})


@bp.route("/api/requests/absences/<doc_id>/courses/<int:course_id>/plan", methods=["POST"])
@_guard
def update_plan(doc_id: str, course_id: int):
    """The student updates their plan for one course (e.g. for work added
    after they planned). An approved course stays approved; its teacher is
    told what changed."""
    client = _client()
    doc, relation, _ = _absence_for(doc_id, client)
    if relation != "student":
        raise Refusal(403, "Only the student can change their plan.")
    if doc["status"] != "active" or str(course_id) not in doc["courses"]:
        raise Refusal(400, "That plan can't be changed.")
    body = request.get_json(silent=True) or {}
    plans, extra, now = _clean_plans(body.get("plans")), _text(body.get("extra")), _iso(_now())
    me = _me()

    def change(d):
        c = d["courses"][str(course_id)]
        c["plans"].update(plans)
        if extra:
            c["extra"].append({"text": extra, "by": "student", "by_name": me["name"], "at": now})
        if c["status"] == "changes":
            c["status"] = "pending"
        elif c["status"] == "approved":
            c["updated_after_decision"] = True
        d["updated_at"] = now

    doc = _store().update(ABSENCES, doc_id, change)
    c = doc["courses"][str(course_id)]
    _message(client, c["teacher_ids"], f"Planned absence updated: {me['name']}",
             f"{me['name']} updated their plan for {c['name']} ({_dates_text(doc)}). See {_menu()} in Canvas.",
             course_id)
    return jsonify({"ok": True})


@bp.route("/api/requests/absences/<doc_id>/courses/<int:course_id>/items", methods=["POST"])
@_guard
def add_item(doc_id: str, course_id: int):
    """A teacher (or the student) adds something to a course's list that
    isn't a Canvas assignment, e.g. "make up the lab on Tuesday"."""
    client = _client()
    doc, relation, teaching = _absence_for(doc_id, client)
    if not (relation == "student" or course_id in teaching):
        raise Refusal(403, "Only the student and this course's teachers can add to its list.")
    text = _text((request.get_json(silent=True) or {}).get("text"))
    if not text:
        raise Refusal(400, "Write what needs doing.")
    me, now = _me(), _iso(_now())

    def change(d):
        d["courses"][str(course_id)]["extra"].append(
            {"text": text, "by": "student" if relation == "student" else "teacher", "by_name": me["name"], "at": now})
        d["updated_at"] = now

    doc = _store().update(ABSENCES, doc_id, change)
    if relation != "student":
        _tell_student(client, doc["student_id"], f"Planned absence: {doc['courses'][str(course_id)]['name']}",
                 f"{me['name']} added to your plan for {doc['courses'][str(course_id)]['name']}: {text}", course_id)
    return jsonify({"ok": True})


@bp.route("/api/requests/absences/<doc_id>/courses/<int:course_id>/decision", methods=["POST"])
@_guard
def decide(doc_id: str, course_id: int):
    """A teacher approves their course's part of the plan, or asks for
    changes. New due dates can be applied in Canvas for this student only."""
    client = _client()
    doc, _, teaching = _absence_for(doc_id, client)
    if course_id not in teaching:
        raise Refusal(403, "Only this course's teachers can approve its part of the plan.")
    body = request.get_json(silent=True) or {}
    decision = body.get("decision")
    if decision not in ("approve", "changes"):
        raise Refusal(400, "Choose approve or ask for changes.")
    note = _text(body.get("note"))
    if decision == "changes" and not note:
        raise Refusal(400, "Say what the student should change.")
    new_due: dict[str, dict] = {}
    for aid, when in (body.get("new_due") or {}).items():
        if not str(aid).isdigit() or not when:
            continue
        due = parse_time(str(when))
        if due is None:
            raise Refusal(400, "Choose valid new due dates.")
        new_due[str(aid)] = {"due_at": _iso(due), "applied": False, "error": ""}
    if new_due and body.get("apply_in_canvas"):
        for aid, nd in new_due.items():
            try:
                client.post(f"/courses/{course_id}/assignments/{aid}/overrides", {
                    "assignment_override[student_ids][]": [str(doc["student_id"])],
                    "assignment_override[due_at]": nd["due_at"],
                })
                nd["applied"] = True
            except CanvasError as e:
                nd["error"] = ("This student already has a separate due date for this assignment; change it in "
                               "Canvas." if "taken" in str(e).lower() or "already" in str(e).lower() else str(e)[:200])
    me, now = _me(), _iso(_now())

    def change(d):
        c = d["courses"][str(course_id)]
        c.update(status="approved" if decision == "approve" else "changes", decided_by=me["name"],
                 decided_at=now, teacher_note=note, updated_after_decision=False)
        c["new_due"].update(new_due)
        d["updated_at"] = now

    doc = _store().update(ABSENCES, doc_id, change)
    if decision == "approve":
        # What the teacher approved against, so later Canvas changes are caught (watch.py).
        from . import watch

        try:
            first, last = _window(date.fromisoformat(doc["start"]), date.fromisoformat(doc["end"]))
            watch.baseline(ABSENCES, doc_id, str(course_id), watch.fingerprint(_course_work(client, course_id, first, last)))
        except (CanvasError, StoreError) as e:
            current_app.logger.info("absence %s: couldn't note the Canvas work: %s", doc_id, e)
    c = doc["courses"][str(course_id)]
    verb = "approved your plan" if decision == "approve" else "asked you to change your plan"
    _tell_student(client, doc["student_id"], f"Planned absence: {c['name']}",
             f"{me['name']} {verb} for {c['name']} ({_dates_text(doc)})." + (f"\n\n{note}" if note else "")
             + (f"\n\nNew due dates were set for {len([n for n in new_due.values() if n['applied']])} "
                "assignment(s) in Canvas." if any(n["applied"] for n in new_due.values()) else ""),
             course_id)
    return jsonify({"ok": True, "new_due": new_due})


@bp.route("/api/requests/absences/<doc_id>/cancel", methods=["POST"])
@_guard
def cancel_absence(doc_id: str):
    client = _client()
    doc, relation, _ = _absence_for(doc_id, client)
    if relation != "student":
        raise Refusal(403, "Only the student can cancel their planned absence.")
    now = _iso(_now())
    _store().update(ABSENCES, doc_id, lambda d: d.update(status="cancelled", updated_at=now))
    from . import notify

    notify.to_teachers(client, [{"id": int(cid), **c} for cid, c in doc["courses"].items()],
                       lambda names: f"Planned absence cancelled: {doc['student_name']}",
                       lambda names: f"{doc['student_name']} cancelled their planned absence ({_dates_text(doc)}), "
                                     f"which would have missed {names}.")
    return jsonify({"ok": True})


# --- Test accommodation bookings ------------------------------------------------------


@bp.route("/api/requests/assessments")
@_guard
def assessments():
    """Upcoming work in one of the student's courses, summatives first."""
    client = _client()
    course_id = request.args.get("course", "")
    mine = {str(c["id"]) for c in my_courses(client, "student")}
    if course_id not in mine:
        raise Refusal(400, "Choose one of your current courses.")
    now = _now()
    items = _course_work(client, int(course_id), now, now + timedelta(days=60))
    items.sort(key=lambda it: (it["kind"] != "S", it["due_at"]))
    return jsonify({"items": items})


def _at(day: date, hhmm: str) -> datetime:
    if not re.fullmatch(r"\d{2}:\d{2}", hhmm or ""):
        raise Refusal(400, "Choose a start time.")
    h, m = (int(x) for x in hhmm.split(":"))
    return datetime(day.year, day.month, day.day, h, m, tzinfo=_tz())


def _event(doc: dict, start: datetime, minutes: int, part: str) -> dict:
    s = _settings()
    accs = ", ".join(doc["accommodations"])
    what = doc["assessment"]["name"] or "test"
    from . import notify

    student = [doc["student_email"]] if notify.students_on() else []
    attendees = [{"email": e} for e in [*student, *doc["teacher_emails"]] if e]
    return {
        "summary": f"Test accommodations: {doc['student_name']} ({doc['course_name']}){part}",
        "description": f"{doc['student_name']} is taking {what} in {doc['course_name']} with: {accs}."
                       + (f"\n\nNote: {doc['note']}" if doc.get("note") else "")
                       + f"\n\nBooked in {school_settings().menu_label} in Canvas.",
        "start": {"dateTime": start.isoformat(), "timeZone": school_settings().timezone},
        "end": {"dateTime": (start + timedelta(minutes=minutes)).isoformat(), "timeZone": school_settings().timezone},
        "attendees": attendees,
        "visibility": "private",
        "transparency": "transparent",
        "guestsCanInviteOthers": False,
        "guestsCanModify": False,
        "reminders": {"useDefault": True},
    }


def _sittings(doc: dict, day: date, first: str, second: str) -> list[tuple[datetime, int]]:
    s = school_settings()
    blocks = tuple(doc.get("blocks") or s.blocks_for(doc["accommodations"]))
    start = _at(day, first)
    if start < _now() + timedelta(hours=s.booking_notice_hours):
        raise Refusal(400, f"Book at least {s.booking_notice_hours} hours before the test.")
    sittings = [(start, blocks[0])]
    if len(blocks) > 1:
        later = _at(day, second) if second else None
        if later is None:
            raise Refusal(400, "Choose when the second sitting starts.")
        if later < start + timedelta(minutes=blocks[0] + s.min_gap_minutes):
            raise Refusal(400, f"The second sitting has to start at least {s.min_gap_minutes} minutes "
                               "after the first one ends.")
        sittings.append((later, blocks[1]))
    return sittings


def _schedule(doc: dict, sittings) -> list[str]:
    cal = _calendar()
    ids = []
    for i, (start, minutes) in enumerate(sittings):
        part = f", sitting {i + 1} of {len(sittings)}" if len(sittings) > 1 else ""
        event_id = cal.create(_event(doc, start, minutes, part))
        if event_id:
            ids.append(event_id)
    return ids


@bp.route("/api/requests/bookings", methods=["POST"])
@_guard
def create_booking():
    body = request.get_json(silent=True) or {}
    s = school_settings()
    client = _client()
    mine = {c["id"]: c for c in my_courses(client, "student")}
    course = mine.get(int(body["course_id"])) if str(body.get("course_id", "")).isdigit() else None
    if course is None:
        raise Refusal(400, "Choose one of your current courses.")
    from . import accommodation_tags
    mine = accommodation_tags.offered(_store(), _me()["id"])
    if mine["state"] == "tags" and not mine["accommodations"]:
        raise Refusal(400, "There are no test accommodations on file for you. If that's wrong, talk to the academic support team.")
    accs = [a for a in mine["accommodations"] if a in (body.get("accommodations") or [])]
    if not accs:
        raise Refusal(400, "Choose at least one accommodation.")
    day = _date(body.get("date"))
    if day.weekday() >= 5:
        raise Refusal(400, "Choose a school day.")
    first, second = _text(body.get("start"), 5), _text(body.get("second_start"), 5)
    custom = _text(body.get("custom_request"))
    allowed = {t for t, _ in s.test_start_times}
    if first and first not in allowed or second and second not in allowed:
        raise Refusal(400, "Choose one of the listed start times.")
    if not first and not custom:
        raise Refusal(400, "Choose a start time, or explain what time would work.")
    aid = body.get("assessment_id")
    me = _me()
    teacher_ids = [t["id"] for t in course["teachers"]]
    doc = {
        "student_id": me["id"], "student_name": me["name"], "student_email": me["email"],
        "course_id": course["id"], "course_name": course["name"],
        "teacher_ids": teacher_ids, "teacher_names": [t["name"] for t in course["teachers"]],
        "teacher_emails": list(_emails(teacher_ids).values()),
        "assessment": {"id": int(aid) if str(aid or "").isdigit() else None,
                       "name": _text(body.get("assessment_name"), 255)},
        "date": str(day), "start": first, "second_start": second if first else "",
        "custom_request": custom, "accommodations": accs, "note": _text(body.get("note")),
        # "tags": checked against their differentiation tags; "unread": tags
        # weren't read yet, so the teacher checks; "off": the school's list.
        "accommodations_from": mine["state"],
        # Kept with the booking, so a later settings change doesn't alter it.
        "blocks": list(s.blocks_for(accs)), "status": "needs_time" if not first else "scheduled",
        "event_ids": [], "created_at": _iso(_now()), "updated_at": _iso(_now()),
    }
    sittings = _sittings(doc, day, first, second) if first else []
    if not first and datetime.combine(day, datetime.max.time(), _tz()) < _now():
        raise Refusal(400, "That date has passed.")
    if sittings:
        doc["event_ids"] = _schedule(doc, sittings)
    doc_id = _store().create(BOOKINGS, doc)
    when = day.strftime("%a %b ") + str(day.day)
    from . import notify

    if doc["status"] == "needs_time" and notify.first_right_away():
        _message(client, teacher_ids, f"Test accommodations: {me['name']} needs a time",
                 f"{me['name']} needs test accommodations ({', '.join(accs)}) for "
                 f"{doc['assessment']['name'] or 'a test'} on {when}, but none of the standard start times "
                 f"work: \"{custom}\". Choose a time in {_menu()} in Canvas.", course["id"])
    elif not doc["teacher_emails"]:
        _message(client, teacher_ids, f"Test accommodations: {me['name']}, {when}",
                 f"{me['name']} booked test accommodations ({', '.join(accs)}) for "
                 f"{doc['assessment']['name'] or 'a test'} on {when}. See {_menu()} in Canvas.", course["id"])
    return jsonify({"id": doc_id, "status": doc["status"], "invited": bool(doc["event_ids"])}), 201


def _booking_for(doc_id: str, client: CanvasClient) -> tuple[dict, str]:
    doc = _store().get(BOOKINGS, doc_id)
    if doc is None:
        raise Refusal(404, "That booking doesn't exist.")
    if doc["student_id"] == _me()["id"]:
        return doc, "student"
    if doc["course_id"] in {c["id"] for c in my_courses(client, "teacher")}:
        return doc, "teacher"
    if _is_admin():
        return doc, "admin"
    if _sees_all("bookings"):
        return doc, "viewer"
    raise Refusal(404, "That booking doesn't exist.")


@bp.route("/api/requests/bookings/<doc_id>/schedule", methods=["POST"])
@_guard
def schedule_booking(doc_id: str):
    """A teacher sets a time for a booking none of the standard times fit."""
    client = _client()
    doc, relation = _booking_for(doc_id, client)
    if relation != "teacher":
        raise Refusal(403, "Only the course's teachers can set a custom time.")
    if doc["status"] == "cancelled":
        raise Refusal(400, "That booking was cancelled.")
    body = request.get_json(silent=True) or {}
    day = _date(body.get("date") or doc["date"])
    first, second = _text(body.get("start"), 5), _text(body.get("second_start"), 5)
    blocks = tuple(doc.get("blocks") or school_settings().blocks_for(doc["accommodations"]))
    start = _at(day, first)
    sittings = [(start, blocks[0])]
    if len(blocks) > 1:
        later = _at(day, second) if second else start + timedelta(minutes=blocks[0] + school_settings().min_gap_minutes)
        sittings.append((later, blocks[1]))
    if start < _now():
        raise Refusal(400, "Choose a time that hasn't passed.")
    doc["teacher_emails"] = list(_emails(doc["teacher_ids"]).values())
    for event_id in doc["event_ids"]:
        _calendar().cancel(event_id)
    event_ids = _schedule(doc, sittings)
    now = _iso(_now())
    _store().update(BOOKINGS, doc_id, lambda d: d.update(
        date=str(day), start=first, second_start=sittings[1][0].strftime("%H:%M") if len(sittings) > 1 else "",
        status="scheduled", event_ids=event_ids, teacher_emails=doc["teacher_emails"], updated_at=now,
        timed_by_teacher=True))
    when = f"{day.strftime('%a %b ')}{day.day} at {start.strftime('%-I:%M %p')}"
    _tell_student(client, doc["student_id"], f"Test accommodations: {doc['course_name']}",
             f"Your accommodated test for {doc['course_name']} is set for {when}.", doc["course_id"])
    return jsonify({"ok": True})


@bp.route("/api/requests/bookings/<doc_id>/cancel", methods=["POST"])
@_guard
def cancel_booking(doc_id: str):
    client = _client()
    doc, relation = _booking_for(doc_id, client)
    if relation not in ("student", "teacher"):
        raise Refusal(403, "Only the student or the course's teachers can cancel a booking.")
    for event_id in doc["event_ids"]:
        _calendar().cancel(event_id)
    now = _iso(_now())
    _store().update(BOOKINGS, doc_id, lambda d: d.update(status="cancelled", updated_at=now))
    return jsonify({"ok": True})


# --- Lists ------------------------------------------------------------------------------


def _chunks(values: list, size: int = 30):
    for i in range(0, len(values), size):
        yield values[i:i + size]


def _booking_summary(doc: dict) -> dict:
    keep = ("id", "student_id", "student_name", "course_id", "course_name", "teacher_names", "assessment",
            "date", "start", "second_start", "custom_request", "accommodations", "accommodations_from", "note", "blocks",
            "status", "created_at")
    out = {k: doc.get(k) for k in keep}
    out["invited"] = bool(doc.get("event_ids"))
    return out


@bp.route("/api/requests")
@_guard
def overview():
    """Everything the signed-in person should see: their own requests as a
    student, requests in courses they teach, and (for admins, on request)
    every request in the school."""
    client = _client()
    me = _me()
    store = _store()
    today = str(_now().astimezone(_tz()).date())
    scope = request.args.get("scope", "")

    def recent_absence(d):
        return d["end"] >= str(date.fromisoformat(today) - timedelta(days=14))

    def recent_booking(d):
        return d["date"] >= str(date.fromisoformat(today) - timedelta(days=7))

    out = {"today": today}
    out["mine"] = {
        "absences": [_absence_summary(d) for d in store.query(ABSENCES, "student_id", "==", me["id"]) if recent_absence(d)],
        "bookings": [_booking_summary(d) for d in store.query(BOOKINGS, "student_id", "==", me["id"]) if recent_booking(d)],
    }
    teaching = [c["id"] for c in my_courses(client, "teacher")]
    absences, bookings = {}, {}
    for group in _chunks(teaching):
        for d in store.query(ABSENCES, "course_ids", "array-contains-any", group):
            absences[d["id"]] = d
        for d in store.query(BOOKINGS, "course_id", "in", group):
            bookings[d["id"]] = d
    from . import changes
    out["changes"] = changes.lists(me["id"])
    out["teaching"] = {
        "course_ids": teaching,
        "absences": [_absence_summary(d) for d in absences.values() if d["status"] == "active" and recent_absence(d)],
        "bookings": [_booking_summary(d) for d in bookings.values() if recent_booking(d)],
    }
    if scope == "all" and (_sees_all("absences") or _sees_all("bookings")):
        out["all"] = {}
        if _sees_all("absences"):
            out["all"]["absences"] = [_absence_summary(d) for d in store.all(ABSENCES)
                                      if d["status"] == "active" and recent_absence(d)]
        if _sees_all("bookings"):
            out["all"]["bookings"] = [_booking_summary(d) for d in store.all(BOOKINGS) if recent_booking(d)]
    return jsonify(out)


# --- The whole school: every request, filtered on the page ------------------------


def _class_year(email: str) -> int | None:
    from .planner import _class_of, config as planner_config

    try:
        return _class_of(email or "", planner_config())
    except Exception:  # noqa: BLE001 - a guess for filtering, never essential
        return None


@bp.route("/api/requests/all")
@_guard
def whole_school():
    """Every absence and booking (for those who see them all), from a date
    on: the page filters, sorts and searches them."""
    if not (_sees_all("absences") or _sees_all("bookings")):
        raise Refusal(403, "You can't see every student's requests. An Insights admin can add you on the Settings page.")
    today = _now().astimezone(_tz()).date()
    since = request.args.get("since") or ""
    try:
        since_day = date.fromisoformat(since) if since else today - timedelta(days=30)
    except ValueError:
        raise Refusal(400, "That isn't a date.")
    store = _store()
    years: dict[str, int | None] = {}

    def year_of(doc):
        email = doc.get("student_email") or ""
        if email not in years:
            years[email] = _class_year(email)
        return years[email]

    out = {"today": str(today), "since": str(since_day), "can_delete": _is_admin(), "absences": None, "bookings": None}
    if _sees_all("absences"):
        rows = []
        for d in store.all(ABSENCES):
            if d.get("end", "") < str(since_day):
                continue
            row = _absence_summary(d)
            row["class_of"] = year_of(d)
            rows.append(row)
        out["absences"] = rows
    if _sees_all("bookings"):
        rows = []
        for d in store.all(BOOKINGS):
            if d.get("date", "") < str(since_day):
                continue
            row = _booking_summary(d)
            row["class_of"] = year_of(d)
            rows.append(row)
        out["bookings"] = rows
    return jsonify(out)


@bp.route("/api/requests/delete", methods=["POST"])
@_guard
def delete_requests():
    """Insights admins: delete absences and bookings for good (test entries,
    duplicates). A booking's calendar invite is cancelled first."""
    if not _is_admin():
        raise Refusal(403, "Only Insights admins can delete requests.")
    body = request.get_json(silent=True) or {}
    absences = [str(x) for x in (body.get("absences") or [])][:500]
    bookings = [str(x) for x in (body.get("bookings") or [])][:500]
    store = _store()
    done = 0
    for doc_id in absences:
        if store.get(ABSENCES, doc_id) is not None:
            store.delete(ABSENCES, doc_id)
            done += 1
    for doc_id in bookings:
        doc = store.get(BOOKINGS, doc_id)
        if doc is None:
            continue
        if doc.get("status") != "cancelled":
            for event_id in doc.get("event_ids") or []:
                try:
                    _calendar().cancel(event_id)
                except Exception as e:  # noqa: BLE001 - the invite is a courtesy
                    current_app.logger.warning("couldn't cancel invite %s: %s", event_id, e)
        store.delete(BOOKINGS, doc_id)
        done += 1
    current_app.logger.warning("user %s deleted %s requests", _me()["id"], done)
    return jsonify({"deleted": done})
