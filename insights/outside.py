"""One history of every change Insights makes outside itself: in Canvas and in
Blackbaud, whoever made it and from whichever part of Insights.

Each part keeps its own record too (Courses & rosters' compares, a
handover, a rollover...), with its own undo; this is the one place to see
them all together. Recorded where the changes are made (CanvasClient._write
and the Blackbaud Writer), so nothing can be missed: a change is written
here only once Canvas or Blackbaud has accepted it. Messages sent through
Canvas's inbox aren't listed (they're in each person's notification bell);
everything else is, in plain words where Insights knows them, otherwise by
the address it changed. Best effort: recording never stops a change.

For Insights admins.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone

from flask import Blueprint, current_app, has_request_context, jsonify, request, session

from . import settings_store as ss
from .store import StoreError

bp = Blueprint("outside", __name__)

LOG = "outside_changes"
SKIP = (re.compile(r"^/conversations"),)
# Which part of Insights a change came from (by the address it was asked at), and where its own record is.
AREAS = [
    ("/api/rosters", "Courses & rosters", "/blackbaud/rosters"), ("/api/term-end", "End of term", "/blackbaud/term"),
    ("/api/attendance", "Blackbaud attendance", "/blackbaud/attendance"), ("/api/rollover", "Course rollover", "/rollover"),
    ("/api/canvas", "Canvas tools", "/canvas"),
    ("/api/handover", "Hand over work", "/handover"), ("/api/transitions", "Arrivals & exits", "/transitions"),
    ("/api/support", "Student support", "/support/tags"), ("/api/ai-disclosure", "AI use disclosures", ""), ("/api/courses", "A course's view", ""),
    ("/api/requests", "Requests", "/requests"), ("/api/eap", "Academic support", "/eap"), ("/api/recovery", "Work recovery", "/recovery"),
    ("/api/course-setup", "Course setup", "/course-setup"), ("/api/evals", "Course evaluations", "/evals"),
    ("/api/cleanup", "Former students", "/settings/former"), ("/api/lifecycle", "Account changes", "/lifecycle"),
    ("/api/retention", "Data retention", "/retention"), ("/api/admits", "New students from Ravenna", "/admits"),
]
TYPES = {"TeacherEnrollment": "a teacher", "StudentEnrollment": "a student", "TaEnrollment": "a TA", "ObserverEnrollment": "an observer"}


def _store():
    return current_app.extensions["request_store"]


def _person(uid) -> str:
    try:
        p = _store().get("people", str(uid)) or {}
    except StoreError:
        p = {}
    return p.get("name") or f"user {uid}"


def _course(cid) -> str:
    try:
        from .workload import COURSES

        c = _store().get(COURSES, str(cid)) or {}
    except StoreError:
        c = {}
    return c.get("name") or f"course {cid}"


def describe(system: str, method: str, path: str, data: dict | None) -> str:
    """A change in plain words."""
    d = data or {}
    if system == "blackbaud":
        if path == "/v1/attendance":
            return "Recorded a planned absence in Blackbaud's attendance"
        if path == "/v1/users" and method == "PATCH":
            return f"Set the school email in Blackbaud to {d.get('email', '')}".rstrip()
        return f"{method} {path} in Blackbaud"
    if system == "google":
        who = d.get("email", "")
        return {("POST", "/users"): f"Made a Google account: {who}",
                ("PUT", "/users/suspend"): f"Suspended the Google account {who}",
                ("PUT", "/users/unsuspend"): f"Turned the Google account {who} back on",
                ("PUT", "/users/move"): f"Moved {who} to {d.get('unit', '')} in Google",
                ("POST", "/groups/members"): f"Added {who} to the Google group {d.get('group', '')}",
                ("DELETE", "/groups/members"): f"Removed {who} from the Google group {d.get('group', '')}",
                ("DELETE", "/users"): f"Deleted the Google account {who}",
                ("POST", "/transfers"): "Started handing a former account's Drive files to someone"}.get(
                    (method, path), f"{method} {path} in Google Workspace")
    if system == "jumpcloud":
        who = d.get("email", "")
        return {("POST", "/systemusers"): f"Made a JumpCloud account: {who}",
                ("PUT", "/systemusers/suspend"): f"Suspended {who} in JumpCloud",
                ("PUT", "/systemusers/unsuspend"): f"Turned {who} back on in JumpCloud",
                ("POST", "/v2/usergroups/members"): f"Added {who} to a JumpCloud group"}.get((method, path), f"{method} {path} in JumpCloud")
    m = re.fullmatch(r"/sections/(\d+)/enrollments", path)
    if m and method == "POST":
        return f"Enrolled {_person(d.get('enrollment[user_id]'))} as {TYPES.get(d.get('enrollment[type]'), 'a member')} (section {m.group(1)})"
    m = re.fullmatch(r"/courses/(\d+)/enrollments", path)
    if m and method == "POST":
        return f"Enrolled {_person(d.get('enrollment[user_id]'))} as {TYPES.get(d.get('enrollment[type]'), 'a member')} in {_course(m.group(1))}"
    m = re.fullmatch(r"/courses/(\d+)/enrollments/(\d+)/reactivate", path)
    if m:
        return f"Switched an enrollment back on in {_course(m.group(1))}"
    m = re.fullmatch(r"/courses/(\d+)/enrollments/(\d+)", path)
    if m and method == "DELETE":
        task = d.get("task", "")
        verb = "Made an enrollment inactive" if task in ("inactivate", "deactivate") else "Concluded an enrollment" if task == "conclude" \
            else "Removed an enrollment"
        return f"{verb} in {_course(m.group(1))}"
    if re.fullmatch(r"/accounts/\d+/courses", path) and method == "POST":
        return f"Made a course: {d.get('course[name]', '')}".rstrip(": ")
    m = re.fullmatch(r"/courses/(\d+)/sections", path)
    if m and method == "POST":
        return f"Made a section in {_course(m.group(1))}: {d.get('course_section[name]', '')}".rstrip(": ")
    if re.fullmatch(r"/sections/\d+", path) and method == "PUT":
        return f"Renamed a section to {d.get('course_section[name]', '')}"
    m = re.fullmatch(r"/courses/(\d+)", path)
    if m and method == "PUT":
        what = sorted({k.removeprefix("course[").rstrip("]").replace("_", " ") for k in d if k.startswith("course[")} | ({"published state"} if "offer" in d or "course[event]" in d else set()))
        return f"Changed {_course(m.group(1))}" + (f": {', '.join(what)}" if what else "")
    if m and method == "DELETE":
        return f"Deleted {_course(m.group(1))}"
    m = re.fullmatch(r"/courses/(\d+)/content_migrations", path)
    if m:
        return f"Copied content into {_course(m.group(1))}"
    if re.fullmatch(r"/accounts/\d+/users", path) and method == "POST":
        return f"Made a Canvas account for {d.get('user[name]', '') or d.get('pseudonym[unique_id]', 'someone')}"
    if path.startswith("/calendar_events"):
        return {"POST": "Added a Canvas calendar event", "PUT": "Changed a Canvas calendar event"}.get(method, "Removed a Canvas calendar event")
    m = re.fullmatch(r"/courses/(\d+)/assignments/(\d+)", path)
    if m and method == "PUT":
        return f"Changed an assignment in {_course(m.group(1))}"
    m = re.fullmatch(r"/courses/(\d+)/assignments/(\d+)/submissions/(\d+)", path)
    if m:
        return f"Added a comment for {_person(m.group(3))} in {_course(m.group(1))}"
    if re.search(r"/groups|/group_categories|/differentiation_tag", path):
        return "Changed differentiation tags"
    return f"{method} {path} in Canvas"


def record(system: str, method: str, path: str, data: dict | None = None) -> None:
    """Note one accepted change. Never raises."""
    try:
        if system == "canvas" and any(p.search(path) for p in SKIP):
            return
        where, area, href = "", "", ""
        by, by_id = "Nightly job", 0
        if has_request_context():
            where = request.path
            u = session.get("user") or {}
            by, by_id = u.get("name") or "Someone", ss.my_id()
            for prefix, label, link in AREAS:
                if where.startswith(prefix):
                    area, href = label, link
                    break
        _store().create(LOG, {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "system": system, "method": method,
                              "path": path, "what": describe(system, method, path, data)[:300], "by": by, "by_id": by_id,
                              "area": area or where or "Insights", "href": href})
    except Exception as e:  # noqa: BLE001 - recording never stops a change
        try:
            current_app.logger.info("outside changes: couldn't record: %s", e)
        except RuntimeError:
            pass


# --- The page -------------------------------------------------------------------------------------


@bp.route("/history")
def page():
    from flask import render_template

    from . import spa

    if not (session.get("user") and session.get("desk")) or not ss.is_admin():
        return render_template("message.html", title="Changes in Canvas and Blackbaud", message="For Insights admins."), 403
    return spa.page("history", "Changes in Canvas and Blackbaud") or render_template(
        "message.html", title="Changes in Canvas and Blackbaud", message="This page needs Insights' new look, which isn't built on this copy."), 200


@bp.route("/api/history")
def history():
    if not (session.get("user") and session.get("desk")) or not ss.is_admin():
        return jsonify({"error": "forbidden", "message": "For Insights admins."}), 403
    try:
        rows = sorted(_store().all(LOG), key=lambda d: d.get("at", ""), reverse=True)
    except StoreError:
        return jsonify({"error": "store", "message": "Couldn't read just now. Try again in a minute."}), 503
    since = request.args.get("since", "")
    if since:
        rows = [r for r in rows if r.get("at", "") >= since]
    keep = ("id", "at", "system", "what", "by", "area", "href", "path", "method")
    return jsonify({"changes": [{k: r.get(k, "") for k in keep} for r in rows[:2000]], "total": len(rows)})
