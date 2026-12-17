"""Canvas changes after a plan is set.

When a teacher approves their part of a planned absence, or fills in their
part of a work recovery plan, Insights remembers the Canvas work it showed
them (each assignment and its due date). If the teacher later adds an
assignment in that window, moves a due date or deletes one, the plan would
quietly miss it. So when a teacher opens Insights, their approved parts are
checked against Canvas again (a few at a time, at most every few hours,
with the teacher's own Canvas sign-in) and anything that changed is flagged:
on Home, on the plan itself, and in the summary email, until they mark it
reviewed or update their part.

Nothing runs in the nightly job: it has no Canvas sign-in, by design.
"""

from __future__ import annotations

import time
from datetime import date, datetime, timedelta

from flask import Blueprint, current_app, jsonify, request, session

from .canvas import CanvasAuthError, CanvasError
from .store import StoreError

bp = Blueprint("watch", __name__)

RECHECK = 3 * 3600   # a part is checked at most this often
PER_VISIT = 8        # parts checked per visit, so opening Insights stays quick
WATCH_DAYS = 21      # an absence is watched until three weeks after the student is back


def fingerprint(items: list[dict], key: str = "id") -> dict[str, dict]:
    """What a teacher saw: {assignment id: {"name", "due_at"}}."""
    return {str(i[key]): {"name": i.get("name", ""), "due_at": i.get("due_at", "")} for i in items if i.get(key)}


def diff(seen: dict, now: dict, planned: set[str] = frozenset()) -> dict:
    """New work (not seen, not already in the plan), due dates that moved,
    and work that's gone (deleted, unpublished, or moved out of the window)."""
    new = [{"id": int(a), **v} for a, v in now.items() if a not in seen and a not in planned]
    moved = [{"id": int(a), "name": v["name"], "was": seen[a]["due_at"], "now": v["due_at"]}
             for a, v in now.items() if a in seen and (seen[a].get("due_at") or "") != (v.get("due_at") or "")]
    gone = [{"id": int(a), "name": v.get("name", "")} for a, v in seen.items() if a not in now]
    out = {k: v for k, v in (("new", new), ("moved", moved), ("gone", gone)) if v}
    return out


def describe(changes: dict) -> str:
    """'2 new assignments, 1 due date moved'."""
    parts = []
    if changes.get("new"):
        n = len(changes["new"])
        parts.append(f"{n} new assignment{'s' if n != 1 else ''}")
    if changes.get("moved"):
        n = len(changes["moved"])
        parts.append(f"{n} due date{'s' if n != 1 else ''} moved")
    if changes.get("gone"):
        n = len(changes["gone"])
        parts.append(f"{n} assignment{'s' if n != 1 else ''} gone")
    return ", ".join(parts)


def _store():
    return current_app.extensions["request_store"]


# --- What a teacher has approved, and how to read it now ----------------------------


def _absence_work(client, doc: dict, cid: str) -> dict:
    from .desk import _course_work, _window

    first, last = _window(date.fromisoformat(doc["start"]), date.fromisoformat(doc["end"]))
    return fingerprint(_course_work(client, int(cid), first, last))


def _recovery_work(client, doc: dict, cid: str) -> dict:
    from .recovery import canvas_work

    return fingerprint(canvas_work(doc, client, int(cid)), key="assignment_id")


def _parts(me: int, today: date):
    """(collection, doc, course id, read function, planned ids) for each part
    this teacher approved that's still worth watching."""
    from .desk import ABSENCES
    from .recovery import PLANS

    store = _store()
    for a in store.query(ABSENCES, "teacher_ids", "array-contains", me):
        end = a.get("end") or ""
        if a.get("status") == "cancelled" or not end or date.fromisoformat(end) + timedelta(days=WATCH_DAYS) < today:
            continue
        for cid, c in (a.get("courses") or {}).items():
            if c.get("status") == "approved" and me in (c.get("teacher_ids") or []):
                yield ABSENCES, a, cid, _absence_work, set()
    for p in store.query(PLANS, "teacher_ids", "array-contains", me):
        if p.get("status") == "closed":
            continue
        for cid, c in (p.get("courses") or {}).items():
            if c.get("status") == "done" and me in (c.get("teacher_ids") or []):
                planned = {str(i["assignment_id"]) for i in c.get("items") or [] if i.get("assignment_id")}
                yield PLANS, p, cid, _recovery_work, planned


def baseline(collection: str, doc_id: str, cid: str, seen: dict) -> None:
    """What the teacher just saw becomes what later checks compare against."""

    def change(d):
        c = d["courses"][cid]
        c["canvas_seen"] = seen
        c["canvas_checked_at"] = time.time()
        c.pop("canvas_changes", None)
        return d

    _store().update(collection, doc_id, change)


def check(client, me: int, today: date, budget: int = PER_VISIT) -> int:
    """Check this teacher's approved parts against Canvas. Returns how many
    now have changes flagged."""
    flagged = 0
    now = time.time()
    for collection, doc, cid, read, planned in sorted(
            _parts(me, today), key=lambda p: float(p[1]["courses"][p[2]].get("canvas_checked_at") or 0)):
        c = doc["courses"][cid]
        if budget <= 0:
            break
        if now - float(c.get("canvas_checked_at") or 0) < RECHECK:
            continue
        budget -= 1
        try:
            current = read(client, doc, cid)
        except CanvasAuthError:
            raise
        except CanvasError as e:
            current_app.logger.info("watch: couldn't read course %s: %s", cid, e)
            _store().update(collection, doc["id"], lambda d: d["courses"][cid].update(canvas_checked_at=now) or d)
            continue
        if "canvas_seen" not in c:  # approved before Insights kept this: start from now
            baseline(collection, doc["id"], cid, current)
            continue
        changes = diff(c["canvas_seen"], current, planned)

        def change(d, changes=changes):
            x = d["courses"][cid]
            x["canvas_checked_at"] = now
            if changes:
                x["canvas_changes"] = {**changes, "at": datetime.now().astimezone().isoformat(timespec="seconds")}
            else:
                x.pop("canvas_changes", None)
            return d

        _store().update(collection, doc["id"], change)
        flagged += 1 if changes else 0
    return flagged


# --- Routes -----------------------------------------------------------------------------


def _client():
    from .desk import _client as desk_client

    return desk_client()


def _me_id() -> int:
    from .desk import _me

    return _me()["id"]


@bp.route("/api/watch/check", methods=["POST"])
def check_route():
    """Home calls this after it's drawn, so opening Insights stays quick."""
    if not (session.get("user") and session.get("desk")) or session.get("student"):
        return jsonify({"flagged": 0})
    from .desk import _csrf_ok
    from .home import _today

    if not _csrf_ok():
        return jsonify({"error": "csrf", "message": "Reload the page and try again."}), 400
    try:
        flagged = check(_client(), _me_id(), _today())
    except (CanvasError, StoreError) as e:  # a nicety: never an error on Home
        current_app.logger.info("watch: %s", e)
        flagged = 0
    return jsonify({"flagged": flagged})


@bp.route("/api/watch/reviewed", methods=["POST"])
def reviewed():
    """The teacher has looked at what changed: what Canvas has now becomes
    the new starting point."""
    if not (session.get("user") and session.get("desk")) or session.get("student"):
        return jsonify({"error": "forbidden", "message": "Open Insights from Canvas first."}), 403
    from .desk import ABSENCES, _csrf_ok
    from .recovery import PLANS

    if not _csrf_ok():
        return jsonify({"error": "csrf", "message": "Reload the page and try again."}), 400
    body = request.get_json(silent=True) or {}
    collection = {"absence": ABSENCES, "recovery": PLANS}.get(body.get("kind"))
    doc_id, cid = str(body.get("id") or ""), str(body.get("course_id") or "")
    doc = _store().get(collection, doc_id) if collection and doc_id else None
    me = _me_id()
    c = ((doc or {}).get("courses") or {}).get(cid)
    if not c or me not in (c.get("teacher_ids") or []):
        return jsonify({"error": "forbidden", "message": "Only this class's teachers mark changes reviewed."}), 403
    doc["id"] = doc_id
    read = _absence_work if collection == ABSENCES else _recovery_work
    try:
        baseline(collection, doc_id, cid, read(_client(), doc, cid))
    except CanvasError as e:
        return jsonify({"error": "canvas", "message": "Canvas didn't respond as expected. Try again in a minute."}), 502
    return jsonify({"ok": True})
