"""Long tasks: work that takes minutes, kept on the server so nobody has to keep a page open.

Each one is a record in ``long_tasks``: what it is, who started it, how far it has got, and where to see it.
The top bar's "Running now" lists the signed-in person's (and, for admins, everyone's) while they run, and
whoever started one gets a notification when it's done.

Three kinds of work report into it:

* work Insights does itself in the ``insights-tasks`` Cloud Run job (schedule builds), which updates the
  record as it goes; until IT has set that job up, the work runs while the page waits, as before;
* work Canvas or Google does (course copies, Drive handovers), which Insights asks about when someone who can
  see it has Insights open (see ``refresh``);
* class calendars, which keep their own progress (class_calendars.live_view) and are shown here too.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from flask import Blueprint, current_app, jsonify, request, session

from . import settings_store as ss
from .store import StoreError

log = logging.getLogger(__name__)
bp = Blueprint("tasks", __name__)

COLL = "long_tasks"
JOB = "insights-tasks"
JOB_SEEN = ("app_meta", "tasks_job")      # the job has run at least once: builds can be long
SHOW_DONE = timedelta(minutes=30)           # a finished task stays in the list this long, unless dismissed
KEEP = timedelta(days=14)
STUCK = timedelta(minutes=45)               # running this long without a word: it stopped without saying
ASK_EVERY = 10                              # seconds between asking Canvas or Google how outside work is going


def _store():
    return current_app.extensions["request_store"]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _when(s: str) -> datetime | None:
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None


def _me() -> dict:
    user = (session.get("user") or {}) if session else {}
    return {"id": int(user.get("canvas_user_id") or 0), "name": user.get("name", "")}


# --- Keeping the record ---------------------------------------------------------------------------


def start(kind: str, title: str, link: str = "", total: int = 0, unit: str = "", refs=None, state: str = "running",
          stage: str = "", **extra) -> dict:
    """A new long task, started by whoever is signed in."""
    me = _me()
    doc = {"kind": kind, "title": title[:160], "link": link, "state": state, "stage": stage, "stage_at": _now(),
           "done": 0, "total": int(total or 0), "unit": unit, "refs": refs or [], "by": me["name"], "by_id": me["id"],
           "started": _now(), "at": _now(), "ended": "", "message": "", "told": False, "seen": False, **extra}
    tid = _store().create(COLL, doc)
    _tidy(me["id"])
    return {**doc, "id": tid}


def update(tid: str, **fields) -> dict | None:
    """How far it has got (best effort: keeping track never stops the work)."""
    if "stage" in fields:
        fields.setdefault("stage_at", _now())
    try:
        return _store().update(COLL, tid, lambda d: {**d, **fields, "at": _now()})
    except StoreError as e:
        log.info("long task %s: couldn't note progress: %s", tid, e)
        return None


def finish(tid: str, ok: bool = True, message: str = "", **fields) -> dict | None:
    """It's done (or it stopped). Whoever started it hears, once."""
    claimed = {"tell": False}

    def mark(d: dict):
        claimed["tell"] = not d.get("told")
        return {**d, **fields, "state": "done" if ok else "failed", "message": message[:400], "ended": d.get("ended") or _now(),
                "at": _now(), "told": True, "stage": "", "stage_at": _now()}

    try:
        doc = _store().update(COLL, tid, mark)
    except StoreError as e:
        log.warning("long task %s: couldn't note the end: %s", tid, e)
        return None
    if claimed["tell"] and doc.get("by_id"):
        from . import notify

        subject = f"{doc['title']}: {'done' if ok else 'it stopped'}"
        notify.log([int(doc["by_id"])], subject, message or ("Done." if ok else "It stopped."))
    return doc


def _tidy(me_id: int) -> None:
    """Forget this person's tasks from more than two weeks ago."""
    cutoff = datetime.now(timezone.utc) - KEEP
    try:
        for d in _store().query(COLL, "by_id", "==", me_id):
            when = _when(d.get("started", ""))
            if when and when < cutoff and d.get("state") not in ("running", "queued"):
                _store().delete(COLL, d["id"])
    except StoreError:
        pass


def job_known() -> bool:
    try:
        return bool((_store().get(*JOB_SEEN) or {}).get("at"))
    except StoreError:
        return False


def start_job() -> bool:
    """Start the tasks job, which picks up every queued task. False if it isn't set up (or Google said no)."""
    from .google import GoogleAuth

    http = current_app.extensions["http"]
    try:
        auth = GoogleAuth(http)
        url = f"https://run.googleapis.com/v2/projects/{auth.project_id()}/locations/{auth.region()}/jobs/{JOB}:run"
        resp = http.post(url, json={}, headers={"Authorization": f"Bearer {auth.token()}"}, timeout=10)
        if resp.status_code >= 300:
            log.info("couldn't start %s: %s %s", JOB, resp.status_code, resp.text[:200])
        return resp.status_code < 300
    except Exception as e:  # noqa: BLE001 - the work then runs while the page waits
        log.info("couldn't start %s: %s", JOB, e)
        return False


# --- Asking Canvas and Google how their part is going ------------------------------------------


def refresh(doc: dict) -> dict:
    """For work done elsewhere: ask how it's going (not more than every few seconds), and finish it when it's
    done. Only the person who started a course copy can ask Canvas about it (Canvas answers as them); anyone can
    read what was last learned."""
    if doc.get("state") != "running" or doc.get("kind") not in ("rollover", "drive"):
        return doc
    asked = _when(doc.get("asked", ""))
    if asked and (datetime.now(timezone.utc) - asked).total_seconds() < ASK_EVERY:
        return doc
    try:
        if doc["kind"] == "rollover":
            return _rollover(doc)
        return _drive(doc)
    except Exception as e:  # noqa: BLE001 - the list still shows what was known
        log.info("long task %s: couldn't ask how it's going: %s", doc.get("id"), e)
        return doc


def _rollover(doc: dict) -> dict:
    from . import rollover

    ids = [str(i) for i in doc.get("refs") or []]
    copies = [c for c in (_store().get(rollover.COPIES, i) for i in ids) if c]
    if doc.get("by_id") and doc["by_id"] == _me()["id"] and session.get("desk"):
        from .desk import _client

        rollover.follow(_client(), copies)
        copies = [c for c in (_store().get(rollover.COPIES, i) for i in ids) if c]
    ended = [c for c in copies if c.get("state") in rollover.DONE + rollover.FAILED]
    failed = [c for c in copies if c.get("state") in rollover.FAILED]
    fields = {"done": len(ended), "total": len(ids), "asked": _now()}
    if len(ended) >= len(ids):
        msg = f"{len(ended) - len(failed)} of {len(ids)} course{'s' if len(ids) != 1 else ''} copied."
        if failed:
            msg += f" {len(failed)} didn't copy: see Course rollover."
        return finish(doc["id"], ok=not failed or len(failed) < len(ids), message=msg, **fields) or doc
    return update(doc["id"], **fields) or doc


def _drive(doc: dict) -> dict:
    from . import lifecycle
    from .directory import Google

    admin = lifecycle.config().get("google_admin")
    if not admin:
        return doc
    g = Google(admin)
    states = dict(doc.get("states") or {})
    for ref in doc.get("refs") or []:
        if states.get(ref["email"]) in ("completed", "failed") or not ref.get("id"):
            continue
        states[ref["email"]] = g.transfer_status(ref["id"])
    ended = [e for e, s in states.items() if s in ("completed", "failed")]
    failed = [e for e, s in states.items() if s == "failed"]
    total = len(doc.get("refs") or [])
    fields = {"done": len(ended), "total": total, "states": states, "asked": _now()}
    if len(ended) >= total:
        msg = f"Drive files handed on for {total - len(failed)} of {total} account{'s' if total != 1 else ''}."
        if failed:
            msg += f" Google couldn't finish {', '.join(failed)}."
        return finish(doc["id"], ok=len(failed) < total, message=msg, **fields) or doc
    return update(doc["id"], **fields) or doc


# --- What the top bar shows ----------------------------------------------------------------------


def view(doc: dict) -> dict:
    now = datetime.now(timezone.utc)
    stuck = False
    if doc.get("state") in ("running", "queued"):
        at = _when(doc.get("at") or doc.get("started", ""))
        stuck = bool(at and now - at > STUCK)
    return {k: doc.get(k) for k in ("id", "kind", "title", "link", "state", "stage", "stage_at", "done", "total", "unit",
                                     "by", "started", "ended", "message", "limit")} | {"stuck": stuck, "mine": doc.get("by_id") == _me()["id"]}


def visible() -> list[dict]:
    """The signed-in person's tasks that are running or just finished, and, for admins, everyone's running ones."""
    me = _me()
    now = datetime.now(timezone.utc)
    docs = {d["id"]: d for d in _store().query(COLL, "by_id", "==", me["id"])} if me["id"] else {}
    if ss.is_admin():
        for state in ("running", "queued"):
            docs.update({d["id"]: d for d in _store().query(COLL, "state", "==", state)})
    out = []
    for d in docs.values():
        if d.get("state") in ("done", "failed"):
            ended = _when(d.get("ended", ""))
            if d.get("seen") or d.get("by_id") != me["id"] or not ended or now - ended > SHOW_DONE:
                continue
        else:
            d = refresh(d)
        out.append(view(d))
    out += _calendars()
    return sorted(out, key=lambda t: (t["state"] not in ("running", "queued"), t.get("started") or ""), reverse=False)


def _calendars() -> list[dict]:
    from . import class_calendars as cc

    try:
        if not cc.can_manage():
            return []
        live = cc.live_view()
    except Exception:  # noqa: BLE001
        return []
    if not live or not (live["running"] or live["stuck"]):
        return []
    what = {"changes": "Class calendars: checking for changes", "full": "Class calendars: checking every calendar",
            "remove": "Class calendars: taking the classes out"}.get(live.get("mode"), "Class calendars")
    return [{"id": f"calendars-{live['execution']}", "kind": "calendars", "title": what, "link": "/class-calendars",
             "state": "running", "stage": "Reading Blackbaud" if live["phase"] == "reading" else "Updating calendars",
             "stage_at": live.get("started"), "done": live.get("done", 0), "total": live.get("total", 0), "unit": "people",
             "by": live.get("by", ""), "started": live.get("started"), "ended": "", "message": "", "limit": None,
             "stuck": live["stuck"], "mine": False}]


@bp.route("/api/tasks")
def running():
    if not session.get("user") or session.get("student"):
        return jsonify({"tasks": []})
    try:
        return jsonify({"tasks": visible()})
    except StoreError as e:
        return jsonify({"tasks": [], "error": str(e)})


@bp.route("/api/tasks/<tid>", methods=["GET", "POST"])
def one(tid: str):
    """One task (for the page that started it), or, POSTed, dismissed from the list."""
    from .desk import _csrf_ok

    if not session.get("user") or session.get("student"):
        return jsonify({"error": "forbidden", "message": "Open Insights from Canvas first."}), 403
    doc = _store().get(COLL, tid)
    if not doc or (doc.get("by_id") != _me()["id"] and not ss.is_admin()):
        return jsonify({"error": "not_found", "message": "That task isn't there any more."}), 404
    if request.method == "POST":
        if not _csrf_ok():
            return jsonify({"error": "csrf", "message": "Reload the page and try again."}), 400
        doc = update(tid, seen=True) or doc
        return jsonify({"task": view(doc)})
    doc = refresh(doc)
    return jsonify({"task": {**view(doc), "result": doc.get("result") or {}}})


# --- The job --------------------------------------------------------------------------------------


RUNNERS = {}          # kind -> function(app, task doc) -> None; each finishes its task itself


def runner(kind: str):
    def wrap(fn):
        RUNNERS[kind] = fn
        return fn
    return wrap


def claim(store) -> dict | None:
    """The oldest queued task, marked as running so no other run takes it too."""
    queued = sorted(store.query(COLL, "state", "==", "queued"), key=lambda d: d.get("started", ""))
    for d in queued:
        got = {"ok": False}

        def take(x: dict):
            got["ok"] = x.get("state") == "queued"
            return {**x, "state": "running", "at": _now()} if got["ok"] else x

        try:
            doc = store.update(COLL, d["id"], take)
        except StoreError:
            continue
        if got["ok"]:
            return doc
    return None


def run_queued(app) -> int:
    """Everything queued, one after another (``python -m insights.jobs tasks``). Returns how many it did."""
    from . import scheduler  # noqa: F401 - registers the build runner

    n = 0
    with app.app_context():
        store = app.extensions["request_store"]
        store.put(*JOB_SEEN, {"at": _now()})
        while True:
            doc = claim(store)
            if not doc:
                break
            n += 1
            fn = RUNNERS.get(doc.get("kind"))
            if not fn:
                with app.test_request_context():
                    finish(doc["id"], ok=False, message=f"Insights doesn't know how to run '{doc.get('kind')}'.")
                continue
            try:
                with app.test_request_context():        # as the person who started it, for notices and records
                    session["user"] = {"canvas_user_id": doc.get("by_id") or 0, "name": doc.get("by", "")}
                    fn(app, doc)
            except Exception as e:  # noqa: BLE001 - one failing task shouldn't stop the rest
                log.error("long task %s (%s) failed: %s", doc["id"], doc.get("kind"), e)
                with app.test_request_context():
                    session["user"] = {"canvas_user_id": doc.get("by_id") or 0, "name": doc.get("by", "")}
                    finish(doc["id"], ok=False, message=f"It stopped: {str(e)[:200]}")
    return n
