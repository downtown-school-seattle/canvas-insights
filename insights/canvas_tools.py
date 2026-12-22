"""Canvas tools: earlier courses for teachers, and a Canvas check-up.

**Course access.** A teacher new to the school, or teaching a course for the
first time, needs last year's Canvas courses for it to see what was taught
and to copy from. Once a course or its term has ended, Canvas won't let
anyone add people to it through the People page. Insights gives access the
way Canvas allows: a section of its own in the old course for that
teacher, whose dates override the course's and the term's, with the teacher
enrolled in it (as a designer by default, so they can look and copy but
aren't listed as its teacher). Access ends on the date chosen; Remove ends
it sooner. If Canvas refuses to enroll anyone in an ended course, Insights
moves the course's end date to tomorrow for the moment it takes to enroll
them, then puts it back, and says it did.

Teachers ask for access from Scope & sequence (Earlier years of a course);
the people who run Canvas tools see the requests on Home and here.

**Check-up.** One read of the Canvas account that lists, in plain words,
what usually needs tidying, each with the fix Insights can make (ticked,
made as the person, undoable) or where to fix it:

* courses in a term that has started, with students, still unpublished;
* courses with students but no teacher;
* empty courses (no students, nothing in them, made over a month ago),
  which can be deleted (Canvas admins can restore a deleted course);
* courses in the Default Term (often sandboxes or a mistake) with students;
* courses that ended long ago but still let students participate;
* people enrolled as both a student and a teacher in the same course.

Who: Insights admins, the people named for Canvas tools on the Settings
page, and the Courses & rosters people. Changes need a Canvas admin role.
"""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from flask import Blueprint, current_app, jsonify, render_template, request, session

from . import settings_store as ss
from .canvas import CanvasAuthError, CanvasClient, CanvasError, CanvasPermissionError
from .oauth import clear_token, current_token
from .sources import parse_time
from .store import StoreError

bp = Blueprint("canvas_tools", __name__)

LIST = "canvas_tools"
GRANTS = "course_access"
ASKS = "course_access_requests"
RUNS = "checkup_runs"
ROLES = {"DesignerEnrollment": "Designer (can look and copy; not listed as a teacher)",
         "TeacherEnrollment": "Teacher", "TaEnrollment": "TA"}
EMPTY_AFTER = 30         # days: a course made more recently than this isn't called empty
OLD_OPEN_AFTER = 120     # days past its end: End of term covers the rest
PARALLEL = 6


class Refusal(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def _store():
    return current_app.extensions["request_store"]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _today() -> date:
    return datetime.now(ZoneInfo(ss.school().timezone)).date()


def _me() -> dict:
    u = session.get("user") or {}
    uid = str(u.get("canvas_user_id") or "")
    return {"id": int(uid) if uid.isdigit() else 0, "name": u.get("name", "")}


def can_use() -> bool:
    if not (session.get("user") and session.get("desk")) or session.get("student"):
        return False
    me = _me()["id"]
    return ss.is_admin() or (me > 0 and (me in ss.editor_ids(LIST) or me in ss.editor_ids("rosters")))


def _client() -> CanvasClient:
    token = current_token()
    if token is None:
        raise CanvasAuthError("no token", 401)
    s = current_app.config["SETTINGS"]
    return CanvasClient(s.canvas_base_url, token, current_app.extensions["http"],
                        sleep=current_app.extensions.get("sleep") or time.sleep)


def _account() -> str:
    return str((session.get("desk") or {}).get("account_id") or "self")


def _guard(staff_ok: bool = False):
    def wrap(fn):
        def wrapper(*args, **kwargs):
            from .desk import _csrf_ok

            if not (session.get("user") and session.get("desk")):
                return jsonify({"error": "forbidden", "message": "Open Insights from Canvas first."}), 403
            if request.method != "GET" and not _csrf_ok():
                return jsonify({"error": "csrf", "message": "Reload the page and try again."}), 400
            if not (can_use() or (staff_ok and not session.get("student"))):
                return jsonify({"error": "forbidden", "message": "Canvas tools are for Insights admins and the people named for them on the Settings page."}), 403
            try:
                return fn(*args, **kwargs)
            except Refusal as e:
                return jsonify({"error": "refused", "message": e.message}), e.status
            except CanvasAuthError:
                clear_token()
                from flask import url_for

                return jsonify({"error": "reauth", "message": "Canvas needs you to sign in again.",
                                "reauth_url": url_for("oauth.start", next="canvas")}), 401
            except CanvasPermissionError as e:
                return jsonify({"error": "forbidden", "message": "Canvas didn't allow that (it needs a Canvas admin role). " + str(e)}), 403
            except CanvasError:
                return jsonify({"error": "canvas", "message": "Canvas didn't respond as expected. Try again in a minute."}), 502
            except StoreError as e:
                current_app.logger.error("canvas tools: %s", e)
                return jsonify({"error": "store", "message": "Couldn't save or read just now. Try again in a minute."}), 503

        wrapper.__name__ = fn.__name__
        return wrapper
    return wrap


# --- Course access ----------------------------------------------------------------------


def _course_row(c: dict) -> dict:
    from .curriculum import _course_row as row

    return row(c)


def suggestions(client: CanvasClient, teacher_id: int) -> dict:
    """Earlier Canvas courses with the same course codes as the ones this
    teacher teaches now (or will soon), that they aren't in yet."""
    from .curriculum import course_key, current_year

    year = current_year()
    mine = client.get_all(f"/users/{teacher_id}/courses", {"enrollment_state": "active", "include[]": ["term"],
                                                           "state[]": ["available", "unpublished"]})
    keys, codes = set(), []
    for c in mine:
        for e in c.get("enrollments") or []:
            if e.get("type") in ("teacher", "ta", "designer"):
                k = course_key(c.get("course_code") or "", c["id"])
                if k not in keys:
                    keys.add(k)
                    codes.append({"key": k, "code": c.get("course_code") or "", "name": c.get("name") or ""})
    already = {c["id"] for c in mine}
    from .curriculum import _account_courses

    earlier = [c for c in _account_courses(client) if c["code"] and course_key(c["code"], c["id"]) in keys
               and c["id"] not in already and (not c["year"] or c["year"] < year)]
    earlier.sort(key=lambda c: (c["year"] or "", c["name"].lower()), reverse=True)
    granted = {g["course_id"] for g in _store().query(GRANTS, "teacher_id", "==", teacher_id) if g.get("status") == "active"}
    return {"teaching": codes, "courses": [{**c, "granted": c["id"] in granted} for c in earlier[:60]]}


def _ends(c: dict) -> str:
    return (c.get("end_at") or (c.get("term") or {}).get("end_at") or "")[:10]


def grant(client: CanvasClient, course_id: int, teacher: dict, role: str, until: date) -> dict:
    """Give one teacher access to one earlier course, until a date."""
    c = client.get(f"/courses/{course_id}", {"include[]": ["term"]})
    until_iso = f"{until.isoformat()}T23:59:00Z"
    sec = client.post(f"/courses/{course_id}/sections", {
        "course_section[name]": f"Access: {teacher['name']} (Insights)"[:250],
        "course_section[start_at]": _now(),
        "course_section[end_at]": until_iso,
        "course_section[restrict_enrollments_to_section_dates]": "true"})
    body = {"enrollment[user_id]": teacher["id"], "enrollment[type]": role, "enrollment[enrollment_state]": "active",
            "enrollment[notify]": "false"}
    method = "section"
    try:
        enr = client.post(f"/sections/{sec['id']}/enrollments", body)
    except (CanvasPermissionError, CanvasError) as first:
        if isinstance(first, CanvasAuthError):
            raise
        # Canvas wouldn't enroll anyone in an ended course: open it until
        # tomorrow for the moment it takes, then put its dates back.
        before = {"course[end_at]": c.get("end_at") or "",
                  "course[restrict_enrollments_to_course_dates]": "true" if c.get("restrict_enrollments_to_course_dates") else "false"}
        tomorrow = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat().replace("+00:00", "Z")
        client.put(f"/courses/{course_id}", {"course[end_at]": tomorrow, "course[restrict_enrollments_to_course_dates]": "true"})
        try:
            enr = client.post(f"/sections/{sec['id']}/enrollments", body)
        finally:
            client.put(f"/courses/{course_id}", before)
        method = "reopened"
    return {"course_id": course_id, "course_name": c.get("name") or "", "course_code": c.get("course_code") or "",
            "ended": _ends(c), "section_id": sec["id"], "enrollment_id": enr.get("id"), "method": method}


def _teacher(client: CanvasClient, tid: int, name: str = "") -> dict:
    try:
        u = client.get(f"/users/{tid}/profile")
        return {"id": tid, "name": u.get("name") or u.get("short_name") or name or f"Canvas user {tid}"}
    except CanvasAuthError:
        raise
    except CanvasError:
        known = (_store().get("people", str(tid)) or {}).get("name")
        return {"id": tid, "name": known or name or f"Canvas user {tid}"}


@bp.route("/api/canvas/access/suggest/<int:teacher_id>")
@_guard()
def suggest(teacher_id):
    client = _client()
    return jsonify({"teacher": _teacher(client, teacher_id, str(request.args.get("name") or "")[:120]),
                    **suggestions(client, teacher_id)})


@bp.route("/api/canvas/access", methods=["POST"])
@_guard()
def give_access():
    body = request.get_json(silent=True) or {}
    try:
        tid = int(body.get("teacher_id") or 0)
        ids = sorted({int(x) for x in body.get("courses") or []})
    except (TypeError, ValueError):
        raise Refusal(400, "Choose a teacher and courses.")
    if not tid or not ids:
        raise Refusal(400, "Choose a teacher and at least one course.")
    if len(ids) > 25:
        raise Refusal(400, "Give access to up to 25 courses at once.")
    role = body.get("role") if body.get("role") in ROLES else "DesignerEnrollment"
    try:
        until = date.fromisoformat(str(body.get("until") or ""))
    except ValueError:
        raise Refusal(400, "Choose until when.")
    if until <= _today() or until > _today() + timedelta(days=550):
        raise Refusal(400, "Choose a date in the next year and a half.")
    client = _client()
    teacher = _teacher(client, tid)
    me = _me()
    results = []
    for cid in ids:
        try:
            g = grant(client, cid, teacher, role, until)
            doc = {**g, "teacher_id": tid, "teacher_name": teacher["name"], "role": role, "until": str(until),
                   "status": "active", "granted_by": me["name"], "granted_at": _now()}
            doc["id"] = _store().create(GRANTS, doc)
            results.append({"course_id": cid, "ok": True, "name": g["course_name"], "method": g["method"]})
        except CanvasAuthError:
            raise
        except CanvasError as e:
            results.append({"course_id": cid, "ok": False, "message": str(e)[:200]})
    # Requests this answers are done.
    for a in _store().query(ASKS, "teacher_id", "==", tid):
        if a.get("status") == "open" and set(a.get("courses") or []) <= set(ids) | {r["course_id"] for r in results if r["ok"]}:
            _store().update(ASKS, a["id"], lambda d: {**d, "status": "done", "done_by": me["name"], "done_at": _now()})
    made = sum(1 for r in results if r["ok"])
    if made:
        ss.record(LIST, f"Gave {teacher['name']} access to {made} earlier course{'s' if made != 1 else ''} until {until}")
    return jsonify({"results": results})


@bp.route("/api/canvas/access")
@_guard()
def list_access():
    grants = sorted(_store().all(GRANTS), key=lambda g: (g.get("status") != "active", g.get("until") or ""))
    asks = [a for a in _store().all(ASKS) if a.get("status") == "open"]
    today = str(_today())
    for g in grants:
        if g.get("status") == "active" and (g.get("until") or "") < today:
            g["status"] = "ended"
    return jsonify({"grants": grants[:300], "requests": asks, "roles": ROLES,
                    "default_until": str(_today() + timedelta(days=120))})


@bp.route("/api/canvas/access/<gid>/remove", methods=["POST"])
@_guard()
def remove_access(gid):
    g = _store().get(GRANTS, gid)
    if not g:
        raise Refusal(404, "That access isn't there any more.")
    client = _client()
    notes = []
    if g.get("enrollment_id"):
        try:
            client.delete(f"/courses/{g['course_id']}/enrollments/{g['enrollment_id']}", {"task": "delete"})
        except CanvasAuthError:
            raise
        except CanvasError as e:
            notes.append(str(e))
    if g.get("section_id"):
        try:
            client.delete(f"/sections/{g['section_id']}")
        except CanvasAuthError:
            raise
        except CanvasError as e:
            notes.append(str(e))
    me = _me()
    _store().update(GRANTS, gid, lambda d: {**d, "status": "removed", "removed_by": me["name"], "removed_at": _now()})
    return jsonify({"ok": True, "notes": notes})


@bp.route("/api/canvas/access/requests", methods=["POST"])
@_guard(staff_ok=True)
def ask():
    """A teacher asks for access to earlier courses (from Scope & sequence)."""
    body = request.get_json(silent=True) or {}
    try:
        ids = sorted({int(x) for x in body.get("courses") or []})[:25]
    except (TypeError, ValueError):
        raise Refusal(400, "Choose the courses.")
    if not ids:
        raise Refusal(400, "Choose the courses.")
    me = _me()
    for a in _store().query(ASKS, "teacher_id", "==", me["id"]):
        if a.get("status") == "open" and set(ids) <= set(a.get("courses") or []):
            return jsonify({"ok": True, "already": True})
    _store().create(ASKS, {"teacher_id": me["id"], "teacher_name": me["name"], "courses": ids,
                           "names": [str(x)[:160] for x in body.get("names") or []][:25],
                           "note": str(body.get("note") or "")[:500], "status": "open", "at": _now()})
    return jsonify({"ok": True})


@bp.route("/api/canvas/access/requests/<rid>/decline", methods=["POST"])
@_guard()
def decline(rid):
    me = _me()
    _store().update(ASKS, rid, lambda d: {**d, "status": "declined", "done_by": me["name"], "done_at": _now()})
    return jsonify({"ok": True})


# --- Check-up -----------------------------------------------------------------------------


def _row(kind: str, c: dict, label: str, fix: bool, default: bool, **extra) -> dict:
    return {"id": f"{kind}:{c['id']}", "kind": kind, "course_id": c["id"], "name": c.get("name") or "",
            "code": c.get("course_code") or "", "term": (c.get("term") or {}).get("name") or "",
            "students": c.get("total_students") or 0,
            "teachers": [t.get("display_name") or "" for t in c.get("teachers") or [] if t.get("display_name")],
            "label": label, "fix": fix, "default": default, **extra}


def _has_content(client: CanvasClient, cid: int):
    try:
        for path in (f"/courses/{cid}/modules", f"/courses/{cid}/assignments"):
            if client.get(path, {"per_page": 1}):
                return True
        return False
    except CanvasError:
        return None


def checkup(client: CanvasClient, today: date) -> dict:
    from .rosters import canvas_terms

    terms = canvas_terms(client)
    by_id = {t["id"]: t for t in terms}
    current = [t for t in terms if t["start"] and date.fromisoformat(t["start"]) <= today
               and (not t["end"] or date.fromisoformat(t["end"]) >= today)]
    courses = client.get_all(f"/accounts/{_account()}/courses", {
        "include[]": ["teachers", "total_students", "term"], "state[]": ["created", "claimed", "available"], "per_page": 100})
    rows: list[dict] = []
    empties = []
    for c in courses:
        t = c.get("term") or {}
        term = by_id.get(c.get("enrollment_term_id")) or {}
        started = term.get("start") and date.fromisoformat(term["start"]) <= today
        ended = term.get("end") and date.fromisoformat(term["end"]) < today
        students = c.get("total_students") or 0
        unpublished = c.get("workflow_state") in ("created", "claimed", "unpublished")
        default_term = (t.get("name") or term.get("name") or "").strip().lower() == "default term"
        if unpublished and students and started and not ended:
            rows.append(_row("publish", c, f"Publish {c.get('name')}", True, True))
        if students and not c.get("teachers") and not ended:
            rows.append(_row("no_teacher", c, f"{c.get('name')} has students but no teacher", False, False))
        if default_term and students:
            target = current[0] if len(current) == 1 else None
            rows.append(_row("default_term", c, f"Move {c.get('name')} to {target['name']}" if target else f"{c.get('name')} is in the Default Term",
                             bool(target), False, to_term=target["id"] if target else None, to_term_name=target["name"] if target else "",
                             from_term=c.get("enrollment_term_id")))
        end = parse_time(c.get("end_at"))
        if end and not c.get("restrict_enrollments_to_course_dates") and not ended and (today - end.date()).days > OLD_OPEN_AFTER and students:
            rows.append(_row("close", c, f"Close {c.get('name')} to students (ended {end.date()})", True, True, end=str(end.date())))
        made = parse_time(c.get("created_at"))
        if not students and not c.get("blueprint") and made and (today - made.date()).days > EMPTY_AFTER:
            empties.append(c)
    with ThreadPoolExecutor(max_workers=PARALLEL) as pool:
        content = dict(zip([c["id"] for c in empties], pool.map(lambda c: _has_content(client, c["id"]), empties)))
    for c in empties:
        if content.get(c["id"]) is False:
            rows.append(_row("empty", c, f"Delete {c.get('name')} (empty)", True, False,
                             made=str(parse_time(c.get("created_at")).date())))
    # Student and teacher in the same course: current courses only.
    live = [c for c in courses if (c.get("total_students") or 0) and c.get("enrollment_term_id") in {t["id"] for t in current}][:200]

    def both(c):
        try:
            seen: dict[int, set] = {}
            for e in client.get_all(f"/courses/{c['id']}/enrollments", {"state[]": ["active", "invited"], "per_page": 100}):
                seen.setdefault(e.get("user_id"), set()).add(e.get("type"))
            return [uid for uid, types in seen.items() if "StudentEnrollment" in types and types & {"TeacherEnrollment", "TaEnrollment"}]
        except CanvasError:
            return []

    with ThreadPoolExecutor(max_workers=PARALLEL) as pool:
        for c, uids in zip(live, pool.map(both, live)):
            if uids:
                rows.append(_row("both", c, f"{plural_people(len(uids))} in {c.get('name')} as both a student and a teacher", False, False, users=uids))
    order = ["publish", "close", "no_teacher", "default_term", "both", "empty"]
    rows.sort(key=lambda r: (order.index(r["kind"]), r["name"].lower()))
    return {"rows": rows, "courses": len(courses), "terms": [t["name"] for t in current]}


def plural_people(n: int) -> str:
    return f"{n} person" if n == 1 else f"{n} people"


GROUPS = {
    "publish": ("Unpublished, but the term has started", "Students in these courses can't see them yet. Publishing lets them in; undo unpublishes (Canvas allows that until students submit work)."),
    "close": ("Ended long ago, students can still take part", "Students can still submit work. The fix makes students read-only after the course's end date; undo turns that back off."),
    "no_teacher": ("Students, but no teacher", "Add the teacher in Canvas (People) or with Courses & rosters."),
    "default_term": ("In the Default Term", "Usually a sandbox or a course made by hand. Courses here never end. Move it to this year's term (undo moves it back)."),
    "both": ("Someone is both a student and a teacher", "Usually a test or a mistake: a teacher added as a student sees and submits as one. Fix it on the course's People page."),
    "empty": ("Empty courses", "No students and nothing in them, made over a month ago. Deleting tidies course lists; Canvas admins can restore a deleted course (Admin → Restore courses), and undo does it here."),
}


@bp.route("/api/canvas/checkup", methods=["POST"])
@_guard()
def run_checkup():
    out = checkup(_client(), _today())
    me = _me()
    doc = {**out, "at": _now(), "by": me["name"], "applied": {}}
    doc["id"] = _store().create(RUNS, doc)
    runs = sorted(_store().all(RUNS), key=lambda r: r.get("at", ""), reverse=True)
    for old in runs[5:]:
        _store().delete(RUNS, old["id"])
    return jsonify({**doc, "groups": GROUPS})


@bp.route("/api/canvas/checkup")
@_guard()
def last_checkup():
    runs = sorted(_store().all(RUNS), key=lambda r: r.get("at", ""), reverse=True)
    return jsonify({"run": runs[0] if runs else None, "groups": GROUPS})


def _fix(client: CanvasClient, r: dict) -> dict:
    cid = r["course_id"]
    if r["kind"] == "publish":
        client.put(f"/courses/{cid}", {"course[event]": "offer"})
        return {"undo": ("put", {"course[event]": "claim"})}
    if r["kind"] == "close":
        client.put(f"/courses/{cid}", {"course[restrict_enrollments_to_course_dates]": "true"})
        return {"undo": ("put", {"course[restrict_enrollments_to_course_dates]": "false"})}
    if r["kind"] == "default_term" and r.get("to_term"):
        client.put(f"/courses/{cid}", {"course[term_id]": str(r["to_term"])})
        return {"undo": ("put", {"course[term_id]": str(r.get("from_term") or "")})}
    if r["kind"] == "empty":
        client.delete(f"/courses/{cid}", {"event": "delete"})
        return {"undo": ("put", {"course[event]": "undelete"})}
    raise Refusal(400, "Insights doesn't fix that one; fix it in Canvas.")


@bp.route("/api/canvas/checkup/<run_id>/apply", methods=["POST"])
@_guard()
def apply(run_id):
    run = _store().get(RUNS, run_id)
    if not run:
        raise Refusal(404, "That check-up isn't there any more: run it again.")
    want = set((request.get_json(silent=True) or {}).get("ids") or [])
    rows = [r for r in run["rows"] if r["id"] in want and r["fix"] and not (run["applied"].get(r["id"]) or {}).get("ok")]
    if not rows:
        raise Refusal(400, "Tick the fixes to make.")
    client = _client()
    done, deadline = {}, time.time() + 45
    for r in rows:
        if time.time() > deadline:
            break
        try:
            out = _fix(client, r)
            done[r["id"]] = {"ok": True, "at": _now(), "undo": list(out["undo"])}
        except CanvasAuthError:
            raise
        except (CanvasError, Refusal) as e:
            done[r["id"]] = {"ok": False, "message": (e.message if isinstance(e, Refusal) else str(e))[:200]}

    def change(d):
        d["applied"] = {**(d.get("applied") or {}), **done}
        return d

    run = _store().update(RUNS, run_id, change)
    made = sum(1 for a in done.values() if a.get("ok"))
    if made:
        ss.record(LIST, f"Canvas check-up: {made} fix{'es' if made != 1 else ''} made")
    return jsonify({"applied": run["applied"], "left": len([r for r in rows if r["id"] not in done])})


@bp.route("/api/canvas/checkup/<run_id>/undo", methods=["POST"])
@_guard()
def undo(run_id):
    run = _store().get(RUNS, run_id)
    if not run:
        raise Refusal(404, "That check-up isn't there any more.")
    client = _client()
    rows = {r["id"]: r for r in run["rows"]}
    undone = {}
    for rid, a in (run.get("applied") or {}).items():
        if not a.get("ok") or a.get("undone") or rid not in rows:
            continue
        _, data = a["undo"]
        try:
            client.put(f"/courses/{rows[rid]['course_id']}", data)
            undone[rid] = {**a, "undone": True}
        except CanvasError as e:
            undone[rid] = {**a, "undo_error": str(e)[:200]}

    def change(d):
        d["applied"] = {**(d.get("applied") or {}), **undone}
        return d

    run = _store().update(RUNS, run_id, change)
    return jsonify({"applied": run["applied"], "undone": sum(1 for a in undone.values() if a.get("undone")),
                    "failed": sum(1 for a in undone.values() if a.get("undo_error"))})


# --- Page and Home ---------------------------------------------------------------------


@bp.route("/canvas")
def page():
    if not (session.get("user") and session.get("desk")):
        return render_template("message.html", title="Open Insights from Canvas",
                               message="Open Insights from the left-hand menu in Canvas."), 401
    if not can_use():
        return render_template("message.html", title="Canvas tools",
                               message="Canvas tools are for Insights admins and the people named for them on the Settings page."), 403
    from .desk import csrf_token
    from . import blackbaud

    from . import spa

    shown = spa.page("canvas", "Canvas tools", {"canvas_tools": {"blackbaud": bool(blackbaud.on()), "canvas_url": current_app.config["SETTINGS"].canvas_base_url}})
    if shown:
        return shown
    return render_template("canvas_tools.html", school_name=ss.school().name, csrf=csrf_token(),
                           blackbaud=bool(blackbaud.on()), canvas_url=current_app.config["SETTINGS"].canvas_base_url)


def home_items() -> list[dict]:
    if not can_use():
        return []
    asks = [a for a in _store().all(ASKS) if a.get("status") == "open"]
    if not asks:
        return []
    names = sorted({a.get("teacher_name", "") for a in asks})
    return [{"area": "canvas", "kind": "admin", "href": "/canvas#access",
             "title": f"{len(asks)} request{'s' if len(asks) != 1 else ''} for access to earlier courses",
             "detail": ", ".join(names[:4]) + ("…" if len(names) > 4 else ""), "urgent": False}]
