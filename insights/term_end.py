"""End of term: close courses that have ended, and check next term's.

Two lists from Canvas, read as the signed-in person (Courses & rosters'
people), each change ticked, previewed and undoable:

- **Ended, still open to students.** A course whose own end date has passed
  but that students can still use, because Canvas only keeps to a course's
  dates when "Students can only participate between these dates" is on (a
  fall course in a year-long term, say). The fix turns that on, so students
  keep read-only access from the end date, as at the end of a term. Undo
  turns it back off. (Courses are never concluded: in Canvas, concluding
  concludes every enrollment, and unconcluding doesn't restore them.)
- **Next term, not ready.** Courses starting soon (a term starting within
  the next three months, or in the last three weeks) that are unpublished,
  have no teacher or no students, or have nothing in them yet. Publishing is
  the one change made here (undo unpublishes, which Canvas allows until
  students have submitted work); the rest are for Courses & rosters (compare
  with Blackbaud, copy last year's course, blueprints).
"""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta

from flask import Blueprint, jsonify, request

from . import rosters
from .canvas import CanvasClient, CanvasError
from .rosters import Refusal, _account, _client, _guard, _me, _now, _store
from .sources import parse_time

bp = Blueprint("term_end", __name__)

RUNS = "term_end_runs"
ENDED_WITHIN = 120      # days: ended courses older than this aren't listed
STARTS_WITHIN = 90      # days ahead
STARTED_WITHIN = 21     # days back: a term that has just begun still counts
PARALLEL = 6


def _courses(client: CanvasClient, term_id=None) -> list[dict]:
    params = {"include[]": ["teachers", "total_students", "term"], "state[]": ["created", "claimed", "available"], "per_page": 100}
    if term_id is not None:
        params["enrollment_term_id"] = term_id
    return client.get_all(f"/accounts/{_account()}/courses", params)


def _has_content(client: CanvasClient, course_id: int) -> bool:
    for path in (f"/courses/{course_id}/modules", f"/courses/{course_id}/assignments"):
        if client.get(path, {"per_page": 1}):
            return True
    return False


def _row(kind: str, c: dict, **extra) -> dict:
    return {"id": f"{kind}:{c['id']}", "kind": kind, "course_id": c["id"], "name": c.get("name") or "",
            "code": c.get("course_code") or "", "term": (c.get("term") or {}).get("name") or "",
            "teachers": [t.get("display_name") or "" for t in c.get("teachers") or [] if t.get("display_name")], **extra}


def check(client: CanvasClient, today: date) -> dict:
    ended, starting, seen = [], [], set()
    terms = rosters.canvas_terms(client)
    soon = [t for t in terms if t["start"] and today - timedelta(days=STARTED_WITHIN) <= date.fromisoformat(t["start"])
            <= today + timedelta(days=STARTS_WITHIN)]
    current = [t for t in terms if (not t["start"] or date.fromisoformat(t["start"]) <= today)
               and (not t["end"] or date.fromisoformat(t["end"]) >= today)]
    # Ended courses: in a current term (a term that has ended closes its
    # courses itself), with their own end date passed and not kept to.
    for t in current:
        for c in _courses(client, t["id"]):
            end = parse_time(c.get("end_at"))
            if c["id"] in seen or c.get("workflow_state") != "available" or not end or c.get("restrict_enrollments_to_course_dates"):
                continue
            days = (today - end.date()).days
            if 0 < days <= ENDED_WITHIN:
                seen.add(c["id"])
                ended.append(_row("close", c, end=end.date().isoformat(), students=c.get("total_students") or 0, default=True,
                                  label=f"Close {c.get('name') or 'this course'} to students (ended {end.date().isoformat()}); they keep read-only access"))
    upcoming = []
    for t in soon:
        upcoming += [c for c in _courses(client, t["id"]) if c["id"] not in seen]
    with ThreadPoolExecutor(max_workers=PARALLEL) as pool:
        content = dict(zip([c["id"] for c in upcoming], pool.map(lambda c: _safe_content(client, c["id"]), upcoming)))
    for c in upcoming:
        seen.add(c["id"])
        problems = []
        unpublished = c.get("workflow_state") in ("created", "claimed", "unpublished")  # Canvas's API says "unpublished"
        if not c.get("teachers"):
            problems.append("no teacher")
        if not (c.get("total_students") or 0):
            problems.append("no students")
        if content.get(c["id"]) is False:
            problems.append("nothing in it yet")
        if not unpublished and not problems:
            continue
        starts = (c.get("term") or {}).get("start_at") or c.get("start_at") or ""
        row = _row("publish" if unpublished else "starting", c, problems=problems, starts=str(starts)[:10],
                   students=c.get("total_students") or 0, unpublished=unpublished,
                   default=unpublished and not problems)
        row["label"] = (f"Publish {row['name']}" if unpublished else row["name"]) + (f" ({', '.join(problems)})" if problems else "")
        starting.append(row)
    ended.sort(key=lambda r: (r["end"], r["name"].lower()))
    starting.sort(key=lambda r: (r["starts"], r["name"].lower()))
    return {"ended": ended, "starting": starting,
            "terms": {"current": [t["name"] for t in current], "soon": [t["name"] for t in soon]}}


def _safe_content(client: CanvasClient, course_id: int):
    try:
        return _has_content(client, course_id)
    except CanvasError:
        return None   # couldn't tell: say nothing


@bp.route("/api/term-end/check", methods=["POST"])
@_guard("run")
def run_check():
    client = _client()
    from .settings_store import school as school_settings
    from zoneinfo import ZoneInfo

    today = datetime.now(ZoneInfo(school_settings().timezone)).date()
    out = check(client, today)
    me = _me()
    doc = {**out, "at": _now(), "stamp": time.time(), "by": me["name"], "applied": {}}
    doc["id"] = _store().create(RUNS, doc)
    return jsonify(doc)


@bp.route("/api/term-end/runs/<run_id>/apply", methods=["POST"])
@_guard("run")
def apply(run_id: str):
    run = _store().get(RUNS, run_id)
    if run is None:
        raise Refusal(404, "That check isn't there any more: check again.")
    want = set((request.get_json(silent=True) or {}).get("ids") or [])
    rows = [r for r in run["ended"] + run["starting"] if r["id"] in want and r["kind"] in ("close", "publish")
            and not (run["applied"].get(r["id"]) or {}).get("ok")]
    if not rows:
        raise Refusal(400, "Tick the changes to make.")
    client = _client()
    done, deadline = {}, time.time() + 45
    for r in rows:
        if time.time() > deadline:
            break
        try:
            if r["kind"] == "close":
                client.put(f"/courses/{r['course_id']}", {"course[restrict_enrollments_to_course_dates]": "true"})
                done[r["id"]] = {"ok": True, "undo": {"course[restrict_enrollments_to_course_dates]": "false"}}
            else:
                client.put(f"/courses/{r['course_id']}", {"course[event]": "offer"})
                done[r["id"]] = {"ok": True, "undo": {"course[event]": "claim"}}
        except CanvasError as e:
            done[r["id"]] = {"ok": False, "message": str(e)[:200]}

    def change(d):
        d["applied"].update(done)

    run = _store().update(RUNS, run_id, change)
    left = len([r for r in rows if r["id"] not in done])
    return jsonify({"applied": run["applied"], "left": left})


@bp.route("/api/term-end/runs/<run_id>/undo", methods=["POST"])
@_guard("run")
def undo(run_id: str):
    run = _store().get(RUNS, run_id)
    if run is None:
        raise Refusal(404, "That check isn't there any more.")
    client = _client()
    rows = {r["id"]: r for r in run["ended"] + run["starting"]}
    undone = {}
    for rid, a in run["applied"].items():
        if not a.get("ok") or a.get("undone") or rid not in rows:
            continue
        try:
            client.put(f"/courses/{rows[rid]['course_id']}", a["undo"])
            undone[rid] = {**a, "undone": True}
        except CanvasError as e:
            undone[rid] = {**a, "undo_error": str(e)[:200]}

    def change(d):
        d["applied"].update(undone)

    run = _store().update(RUNS, run_id, change)
    failed = [rid for rid, a in undone.items() if a.get("undo_error")]
    return jsonify({"applied": run["applied"], "undone": len(undone) - len(failed), "failed": len(failed)})
