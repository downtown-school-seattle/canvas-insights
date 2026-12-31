"""Class calendars: everyone's classes from Blackbaud in their own Google Calendar, colour-coded, kept up to date.

Each teacher and student gets their classes as events on their primary calendar (so free/busy and room
booking see them), made as them through the web app's domain-wide delegation (the
``calendar.events`` scope it already has). The `insights-calendars` Cloud Run job does the work
(``python -m insights.jobs calendars``), every 20 minutes in the school day and once in full each night;
an admin can also start it, or try it on one person, from Admin → Class calendars.

Fast because it does little:

* **Series, not single events.** A class that meets at the same time in the same room through a month is
  one event, with the other days as RFC 5545 ``RDATE``s (rotating schedules have no weekly pattern, so a
  plain ``RRULE`` won't do). A student's year is about a hundred events rather than a thousand. A
  "one event per meeting" mode is there too, for anyone who'd rather have it.
* **Only what changed.** What each person should have is fingerprinted; a run only calls Google for
  people whose fingerprint moved since the last run. The nightly run lists each person's calendar and
  puts back anything deleted or edited by hand.
* **In parallel.** People are worked on side by side (a pool of threads, each person's calls one at a
  time, which keeps inside Google's per-person limits), and the job can split people across several
  Cloud Run tasks (CLOUD_RUN_TASK_INDEX/COUNT): the first reads Blackbaud once and shares the plan.

Safe by design: events carry ``extendedProperties.private.insights = "class"`` and an id made from the
person and the class, so Insights only ever touches its own events, and making one twice is harmless.
Months before this one are never changed, so last month's classes stay where they were. Read-only on
Blackbaud. Nothing about students is stored here beyond the email addresses whose calendars it keeps.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from flask import Blueprint, current_app, jsonify, request, session

from . import settings_store as ss
from .store import StoreError

log = logging.getLogger("insights.class_calendars")
bp = Blueprint("class_calendars", __name__)

CONFIG = ("app_meta", "class_calendars")
STATUS = ("app_meta", "class_calendars_run")
ASKED = ("app_meta", "class_calendars_asked")    # a run an admin asked for: {"mode", "email", "at", "by"}
STATE = "calendar_sync"                           # per person: what Insights put in their calendar
PLAN = "calendar_sync_plan"                       # per person, only while a run is split across tasks
LIST = "class_calendars"
JOB = "insights-calendars"
SCOPE = "https://www.googleapis.com/auth/calendar.events"
CALENDAR = "https://www.googleapis.com/calendar/v3/calendars/primary/events"
MARK = "class"                                    # extendedProperties.private.insights on every event Insights makes
TAG = "insights"
FULL_HOURS = range(0, 5)                          # a run in these local hours checks everyone's calendar in full

# Google Calendar's event colours (colorId: name, how it looks).
COLORS = {"1": ("Lavender", "#7986cb"), "2": ("Sage", "#33b679"), "3": ("Grape", "#8e24aa"),
          "4": ("Flamingo", "#e67c73"), "5": ("Banana", "#f6bf26"), "6": ("Tangerine", "#f4511e"),
          "7": ("Peacock", "#039be5"), "8": ("Graphite", "#616161"), "9": ("Blueberry", "#3f51b5"),
          "10": ("Basil", "#0b8043"), "11": ("Tomato", "#d50000")}

DEFAULTS = {"on": False, "teachers": True, "students": True, "mode": "series", "title": "course",
            "block_in_title": True, "reminders": False, "color_by": "course", "rules": [], "skip": [],
            "until": "", "workers": 20}


class CalendarError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.message = message
        self.status = status


def _store():
    return current_app.extensions["request_store"]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _tz() -> ZoneInfo:
    return ZoneInfo(ss.school().timezone)


def today() -> date:
    return datetime.now(_tz()).date()


def config() -> dict:
    try:
        return {**DEFAULTS, **(_store().get(*CONFIG) or {})}
    except StoreError:
        return dict(DEFAULTS)


def status() -> dict:
    try:
        return _store().get(*STATUS) or {}
    except StoreError:
        return {}


def save(body: dict) -> dict:
    cfg = config()
    for k in ("on", "teachers", "students", "block_in_title", "reminders"):
        if k in body:
            cfg[k] = bool(body[k])
    if body.get("mode") in ("series", "single"):
        cfg["mode"] = body["mode"]
    if body.get("title") in ("course", "course_section"):
        cfg["title"] = body["title"]
    if body.get("color_by") in ("course", "one"):
        cfg["color_by"] = body["color_by"]
    if "color" in body and str(body["color"]) in COLORS:
        cfg["color"] = str(body["color"])
    if "rules" in body:
        rules = []
        for r in (body.get("rules") or [])[:60]:
            match = str(r.get("match") or "").strip()[:60]
            if match and str(r.get("color")) in COLORS:
                rules.append({"match": match, "color": str(r["color"])})
        cfg["rules"] = rules
    if "skip" in body:
        raw = body["skip"] if isinstance(body["skip"], list) else str(body["skip"] or "").replace(",", " ").split()
        cfg["skip"] = sorted({str(e).strip().lower() for e in raw if "@" in str(e)})[:500]
    if "until" in body:
        u = str(body.get("until") or "")[:10]
        if u:
            try:
                date.fromisoformat(u)
            except ValueError:
                raise CalendarError("Give the last day like 2028-06-15.") from None
        cfg["until"] = u
    if "workers" in body:
        cfg["workers"] = max(1, min(64, int(body.get("workers") or 20)))
    _store().put(*CONFIG, cfg)
    ss.record("class_calendars", "Class calendars: settings changed")
    return cfg


# --- What each person should have ------------------------------------------------------------------------


def color_for(course: str, code: str, cfg: dict) -> str:
    """The colour of a course: the first rule whose text is in its name or starts its code, else one picked from
    its name (the same every run), or the one colour the school chose."""
    for r in cfg.get("rules") or []:
        m = r["match"].lower()
        if m in course.lower() or code.lower().startswith(m):
            return r["color"]
    if cfg.get("color_by") == "one":
        return cfg.get("color") or "7"
    return str(int(hashlib.sha256((course or code).lower().encode()).hexdigest(), 16) % 11 + 1)


def _hhmm(v) -> str:
    from .periods import hhmm

    return hhmm(v)


def event_id(email: str, key: str) -> str:
    """Google event ids may use 0-9 and a-v: the person and the class, so making one twice can't duplicate it."""
    digest = hashlib.sha256(f"{email.lower()}|{key}".encode()).digest()
    return "ins" + base64.b32hexencode(digest).decode().lower().rstrip("=")[:32]


def _key_month(key: str) -> str:
    return key.split("|")[-1][:7]


def plan(meetings: list[dict], sections: dict[int, dict], cfg: dict, tz: str) -> dict[str, dict[str, dict]]:
    """Every person's events: {email: {key: event body}}, from Blackbaud's meetings and rosters."""
    skip = set(cfg.get("skip") or [])
    series = cfg.get("mode", "series") == "series"
    # Group meetings per person and per event, keeping the dates.
    groups: dict[str, dict[str, dict]] = {}
    for m in meetings:
        sec = sections.get(m["section"])
        start, end = _hhmm(m.get("start")), _hhmm(m.get("end"))
        if not sec or not start or not end or end <= start:
            continue
        day = m["day"]
        room, block = m.get("room") or "", m.get("block") or sec.get("block") or ""
        people = []
        if cfg.get("teachers", True):
            people += [t["email"] for t in sec["teachers"] if t.get("email")]
        if cfg.get("students", True):
            people += [s["email"] for s in sec["students"] if s.get("email")
                       and (not s.get("enrolled") or s["enrolled"] <= day) and (not s.get("left") or s["left"] > day)]
        key = (f"{sec['id']}|{start}|{end}|{room}|{day[:7]}" if series else f"{sec['id']}|{day}|{start}")
        for email in people:
            email = email.lower()
            if email in skip:
                continue
            g = groups.setdefault(email, {}).setdefault(key, {"section": sec, "start": start, "end": end, "room": room,
                                                              "block": block, "days": set()})
            g["days"].add(day)
    return {email: {key: _body(email, key, g, cfg, tz) for key, g in evs.items()} for email, evs in groups.items()}


def _body(email: str, key: str, g: dict, cfg: dict, tz: str) -> dict:
    sec, days = g["section"], sorted(g["days"])
    title = sec["course"] or sec.get("code") or "Class"
    if cfg.get("title") == "course_section" and sec.get("identifier"):
        title = f"{title} ({sec['identifier']})"
    if cfg.get("block_in_title", True) and g["block"]:
        title = f"{title} · {g['block']}"
    teachers = ", ".join(t["name"] for t in sec["teachers"] if t.get("name"))
    lines = [x for x in (f"Block {g['block']}" if g["block"] else "", f"Teacher: {teachers}" if teachers else "",
                         f"Room {g['room']}" if g["room"] else "") if x]
    lines.append("From Blackbaud, kept up to date by Insights: changes made here are put back at the next update.")
    first = days[0]
    body = {"id": event_id(email, key), "summary": title[:200], "location": g["room"],
            "description": "\n".join(lines),
            "start": {"dateTime": f"{first}T{g['start']}:00", "timeZone": tz},
            "end": {"dateTime": f"{first}T{g['end']}:00", "timeZone": tz},
            "colorId": color_for(sec["course"], sec.get("code") or "", cfg),
            "transparency": "opaque", "status": "confirmed", "guestsCanModify": False,
            "reminders": {"useDefault": True} if cfg.get("reminders") else {"useDefault": False, "overrides": []},
            "extendedProperties": {"private": {TAG: MARK, "key": key}}}
    if len(days) > 1:
        t = g["start"].replace(":", "") + "00"
        body["recurrence"] = [f"RDATE;TZID={tz}:" + ",".join(d.replace("-", "") + "T" + t for d in days[1:])]
    body["extendedProperties"]["private"]["hash"] = _hash(body)
    return body


def _hash(body: dict) -> str:
    plain = {k: v for k, v in body.items() if k != "extendedProperties"}
    return hashlib.sha256(json.dumps(plain, sort_keys=True).encode()).hexdigest()[:20]


def fingerprint(events: dict[str, dict]) -> str:
    return hashlib.sha256(json.dumps(sorted((k, b["extendedProperties"]["private"]["hash"]) for k, b in events.items())).encode()).hexdigest()[:24]


def read_school(cfg: dict) -> tuple[list[dict], dict[int, dict], date, date]:
    """Blackbaud's meetings from the first of this month to the last day, and the year's rosters."""
    from . import sis
    from .planner import year_of
    from .rosters import config as rosters_config

    p = sis.provider()
    p.forget_cache()                         # what Blackbaud says now, not what an earlier read kept
    now = today()
    first = now.replace(day=1)
    y = year_of(now)
    last = date.fromisoformat(cfg["until"]) if cfg.get("until") else date(y + 1, 6, 30)
    label = p.year_label(f"{y}-{str(y + 1)[-2:]}")
    sections: dict[int, dict] = {}
    for s in p.academic_rosters(label, rosters_config().get("levels") or []):
        sections[s["id"]] = {"id": s["id"], "course": s["course"], "code": s["code"], "identifier": s.get("identifier", ""),
                             "teachers": [{"email": t["email"], "name": t["name"]} for t in s["teachers"]],
                             "students": [{"email": x["email"], "enrolled": x.get("enrolled", ""), "left": x.get("left", "")}
                                          for x in s["students"]]}
    meetings: list[dict] = []
    start = first
    while start <= last:                       # SKY API reads at most 30 days at a time
        end = min(start + timedelta(days=29), last)
        meetings += p.meetings(start.isoformat(), end.isoformat())
        start = end + timedelta(days=1)
    return meetings, sections, first, last


# --- Putting it in Google Calendar -------------------------------------------------------------------------


class Calendar:
    """One person's primary calendar, as them. Retries Google's "slow down" answers with growing waits."""

    def __init__(self, http, auth, email: str, sleep=None):
        self.http, self.auth, self.email, self.sleep = http, auth, email, sleep or time.sleep
        self.calls = 0

    def _call(self, method: str, url: str, **kw):
        delay = 1.0
        for attempt in range(6):
            token = self.auth.delegated_token(self.email, SCOPE)
            self.calls += 1
            resp = self.http.request(method, url, headers={"Authorization": f"Bearer {token}"}, timeout=30, **kw)
            slow = resp.status_code in (429, 500, 502, 503) or (resp.status_code == 403 and
                                                               any(w in resp.text for w in ("rateLimitExceeded", "userRateLimitExceeded", "quotaExceeded")))
            if slow and attempt < 5:
                self.sleep(delay)
                delay = min(delay * 2, 32)
                continue
            return resp
        return resp

    def listed(self) -> dict[str, dict]:
        """Insights' class events in this calendar: {key: {"id", "hash", "status"}}."""
        out, page = {}, None
        for _ in range(50):
            params = {"privateExtendedProperty": f"{TAG}={MARK}", "maxResults": 2500, "showDeleted": "false",
                      "fields": "nextPageToken,items(id,status,extendedProperties)", **({"pageToken": page} if page else {})}
            resp = self._call("GET", CALENDAR, params=params)
            if resp.status_code >= 400:
                raise CalendarError(_why(resp, self.email), 502)
            body = resp.json()
            for e in body.get("items") or []:
                priv = (e.get("extendedProperties") or {}).get("private") or {}
                if priv.get(TAG) == MARK and priv.get("key"):
                    out[priv["key"]] = {"id": e["id"], "hash": priv.get("hash", ""), "status": e.get("status", "")}
            page = body.get("nextPageToken")
            if not page:
                break
        return out

    def put(self, body: dict) -> None:
        resp = self._call("POST", CALENDAR, json=body)
        if resp.status_code == 409:      # there already (perhaps deleted by hand): bring it back as it should be
            resp = self._call("PUT", f"{CALENDAR}/{body['id']}", json=body)
        if resp.status_code >= 400:
            raise CalendarError(_why(resp, self.email), 502)

    def update(self, body: dict) -> None:
        resp = self._call("PUT", f"{CALENDAR}/{body['id']}", json=body)
        if resp.status_code == 404:
            resp = self._call("POST", CALENDAR, json=body)
        if resp.status_code >= 400:
            raise CalendarError(_why(resp, self.email), 502)

    def delete(self, eid: str) -> None:
        resp = self._call("DELETE", f"{CALENDAR}/{eid}", params={"sendUpdates": "none"})
        if resp.status_code >= 400 and resp.status_code not in (404, 410):
            raise CalendarError(_why(resp, self.email), 502)


def _why(resp, email: str) -> str:
    try:
        msg = (resp.json().get("error") or {}).get("message") or ""
    except ValueError:
        msg = resp.text[:200]
    low = msg.lower()
    if resp.status_code in (401, 403) and (not msg or any(w in low for w in ("delegat", "unauthorized", "not authorized"))):
        return (f"Google refused Insights acting as {email}: check the web app's domain-wide delegation has "
                f"{SCOPE} (docs/SETUP.md), and that {email} has Google Calendar.")
    return f"Google Calendar said {resp.status_code} for {email}: {msg[:200]}"


def sync_person(cal: Calendar, want: dict[str, dict], had: dict[str, dict], month: str, full: bool) -> dict:
    """Make one calendar match: {"events": new state, "made", "changed", "removed"}. Never touches months before
    `month`. `full` lists the calendar first, to put back what was deleted or edited by hand."""
    now = cal.listed() if full else {k: {"id": v["id"], "hash": v["hash"]} for k, v in had.items()}
    events, made, changed, removed = {}, 0, 0, 0
    for key, body in want.items():
        h = body["extendedProperties"]["private"]["hash"]
        cur = now.get(key)
        if _key_month(key) < month and cur:          # an earlier month: left as it is
            events[key] = {"id": cur["id"], "hash": cur["hash"]}
            continue
        if not cur:
            cal.put(body)
            made += 1
        elif cur["hash"] != h:
            cal.update(body)
            changed += 1
        events[key] = {"id": body["id"], "hash": h}
    for key, cur in now.items():
        if key in want:
            continue
        if _key_month(key) < month:
            events[key] = {"id": cur["id"], "hash": cur["hash"]}
            continue
        cal.delete(cur["id"])
        removed += 1
    return {"events": events, "made": made, "changed": changed, "removed": removed, "calls": cal.calls}


# --- A run ------------------------------------------------------------------------------------------------


def _shard(email: str, count: int) -> int:
    return int(hashlib.sha256(email.encode()).hexdigest(), 16) % max(1, count)


def run(app, mode: str = "", http=None, auth=None, task: int | None = None, tasks: int | None = None,
        execution: str = "", email: str = "") -> dict:
    """One run. mode: "changes" (only people whose classes changed), "full" (check every calendar), "remove"
    (take Insights' class events out of everyone's calendar from this month on), or "person" (one email).
    Without a mode, the time decides: full in the night, changes otherwise; a run an admin asked for wins."""
    from .google import GoogleAuth

    http = http or app.extensions["http"]
    auth = auth or GoogleAuth(http)
    task = int(os.environ.get("CLOUD_RUN_TASK_INDEX", "0")) if task is None else task
    tasks = int(os.environ.get("CLOUD_RUN_TASK_COUNT", "1")) if tasks is None else tasks
    execution = execution or os.environ.get("CLOUD_RUN_EXECUTION", "") or f"local-{int(time.time())}"
    started = time.time()
    with app.app_context():
        store = _store()
        cfg = config()
        tz = ss.school().timezone
        asked = store.get(*ASKED) or {}
        if not mode:
            if asked.get("mode"):
                mode, email = asked["mode"], asked.get("email", "")
            else:
                mode = "full" if datetime.now(_tz()).hour in FULL_HOURS else "changes"
        if mode != "remove" and not cfg["on"] and mode != "person":
            return {"skipped": "Class calendars are off"}
        month = today().strftime("%Y-%m")
        # The plan: read by the first task, shared with the others through the store when there are several.
        if mode == "remove":
            wanted, read = {}, {"meetings": 0, "sections": 0}
        elif task == 0:
            meetings, sections, _, _ = read_school(cfg)
            wanted = plan(meetings, sections, cfg, tz)
            read = {"meetings": len(meetings), "sections": len(sections)}
            if tasks > 1:
                for e, evs in wanted.items():
                    store.put(PLAN, e, {"execution": execution, "events": evs})
                store.put("app_meta", "class_calendars_plan", {"execution": execution, "people": sorted(wanted)})
        else:
            wanted, read = _wait_for_plan(store, execution), {}
        if task == 0 and asked:
            store.delete(*ASKED)
        states = {d["id"]: d for d in store.all(STATE)}
        people = sorted(set(wanted) | set(states)) if mode != "person" else [email.lower()]
        people = [p for p in people if tasks <= 1 or _shard(p, tasks) == task]
        work = []
        for p in people:
            want = wanted.get(p, {})
            had = (states.get(p) or {}).get("events") or {}
            if mode == "changes" and (states.get(p) or {}).get("fp") == fingerprint(want) and not (states.get(p) or {}).get("error"):
                continue
            if not want and not had and mode != "full":
                continue
            work.append((p, want, had))
        results = _work(app, http, auth, work, month, full=mode in ("full", "person"), workers=cfg["workers"])
        totals = {"made": 0, "changed": 0, "removed": 0, "calls": 0}
        errors = []
        for p, want, out in results:
            if "error" in out:
                errors.append({"email": p, "error": out["error"]})
                prev = states.get(p) or {}
                store.put(STATE, p, {**{k: v for k, v in prev.items() if k != "id"}, "error": out["error"], "at": _now()})
                continue
            for k in totals:
                totals[k] += out[k]
            if out["events"] or states.get(p):
                store.put(STATE, p, {"fp": fingerprint(want), "events": out["events"], "error": "", "at": _now(),
                                     "count": len(want)})
        summary = {"at": _now(), "mode": mode, "task": task, "tasks": tasks, "execution": execution,
                   "people": len(wanted), "worked": len(work), **totals, **read,
                   "errors": errors[:50], "error_count": len(errors), "ok": not errors,
                   "seconds": round(time.time() - started, 1), "email": email if mode == "person" else ""}
        if task == 0 and mode != "person":        # trying one person doesn't hide how the job last went
            store.put(*STATUS, summary)
        log.info("class calendars %s: %s people worked, %s made, %s changed, %s removed, %s errors in %ss",
                 mode, len(work), totals["made"], totals["changed"], totals["removed"], len(errors), summary["seconds"])
        return summary


def _wait_for_plan(store, execution: str, wait: float = 240, sleep=None) -> dict:
    sleep = sleep or time.sleep
    waited = 0.0
    while waited < wait:
        meta = store.get("app_meta", "class_calendars_plan") or {}
        if meta.get("execution") == execution:
            out = {}
            for e in meta.get("people") or []:
                d = store.get(PLAN, e) or {}
                if d.get("execution") == execution:
                    out[e] = d.get("events") or {}
            return out
        sleep(5)
        waited += 5
    raise CalendarError("The first task didn't share what to put in calendars in time.", 504)


def _work(app, http, auth, work: list, month: str, full: bool, workers: int) -> list:
    """Each person's calendar on its own thread, many at once."""
    out = []
    lock = threading.Lock()

    def one(p, want, had):
        try:
            res = sync_person(Calendar(http, auth, p), want, had, month, full)
        except CalendarError as e:
            res = {"error": e.message}
        except Exception as e:  # noqa: BLE001 - one person's trouble doesn't stop the rest
            res = {"error": str(e)[:300]}
        with lock:
            out.append((p, want, res))

    if not work:
        return out
    with ThreadPoolExecutor(max_workers=max(1, min(workers, len(work)))) as pool:
        for f in as_completed([pool.submit(one, *w) for w in work]):
            f.result()
    return out


def ask(mode: str, by: str, email: str = "") -> dict:
    """Ask for a run: noted for the job, and the job started (if Insights may start it)."""
    if mode not in ("changes", "full", "remove", "person"):
        raise CalendarError("Ask for changes, full, remove or person.")
    _store().put(*ASKED, {"mode": mode, "email": email, "at": _now(), "by": by})
    started = start_job()
    return {"asked": mode, "started": started}


def start_job() -> bool:
    from .google import GoogleAuth

    http = current_app.extensions["http"]
    try:
        auth = GoogleAuth(http)
        url = f"https://run.googleapis.com/v2/projects/{auth.project_id()}/locations/{auth.region()}/jobs/{JOB}:run"
        resp = http.post(url, json={}, headers={"Authorization": f"Bearer {auth.token()}"}, timeout=10)
        return resp.status_code < 300
    except Exception as e:  # noqa: BLE001 - the next scheduled run still picks the request up
        log.warning("couldn't start %s: %s", JOB, e)
        return False


# --- Pages ------------------------------------------------------------------------------------------------


def can_manage() -> bool:
    return ss.is_admin() or (session.get("user") or {}).get("id") in ss.editor_ids(LIST)


def _guard(write: bool = False):
    from .desk import _csrf_ok

    if not (session.get("user") and session.get("desk")) or session.get("student"):
        return jsonify({"error": "forbidden", "message": "Open Insights from Canvas first."}), 403
    if not can_manage():
        return jsonify({"error": "forbidden", "message": "For Insights admins and the people named for class calendars."}), 403
    if write and not _csrf_ok():
        return jsonify({"error": "csrf", "message": "Reload the page and try again."}), 400
    return None


def _view() -> dict:
    from . import sis

    st = status()
    try:
        states = _store().all(STATE)
    except StoreError:
        states = []
    return {"config": config(), "status": st, "colors": [{"id": k, "name": v[0], "hex": v[1]} for k, v in COLORS.items()],
            "connected": sis.connected() and sis.supports("meetings"),
            "asked": _store().get(*ASKED) or {},
            "people": len(states), "with_errors": sum(1 for d in states if d.get("error")),
            "events": sum(d.get("count", 0) for d in states)}


@bp.route("/api/class-calendars", methods=["GET", "POST"])
def api():
    refused = _guard(write=request.method == "POST")
    if refused:
        return refused
    if request.method == "POST":
        try:
            save(request.get_json(silent=True) or {})
        except CalendarError as e:
            return jsonify({"error": "calendars", "message": e.message}), e.status
    return jsonify(_view())


@bp.route("/api/class-calendars/preview")
def preview():
    """What one person would get, read from Blackbaud now; nothing goes to Google."""
    from . import sis

    refused = _guard()
    if refused:
        return refused
    email = str(request.args.get("email") or "").strip().lower()
    cfg = config()
    try:
        meetings, sections, first, last = read_school(cfg)
    except sis.SisError as e:
        return jsonify({"error": "calendars", "message": e.message}), 502
    mine = plan(meetings, sections, {**cfg, "skip": []}, ss.school().timezone).get(email, {})
    rows = {}
    for key, b in mine.items():
        sid, start, end = key.split("|")[0], b["start"]["dateTime"][11:16], b["end"]["dateTime"][11:16]
        days = 1 + (len(b["recurrence"][0].split(":", 1)[1].split(",")) if b.get("recurrence") else 0)
        r = rows.setdefault(b["summary"], {"title": b["summary"], "color": b["colorId"], "room": b["location"],
                                           "times": set(), "meetings": 0, "events": 0, "section": sid})
        r["times"].add(f"{start}–{end}")
        r["meetings"] += days
        r["events"] += 1
    out = sorted(({**r, "times": sorted(r["times"])} for r in rows.values()), key=lambda r: r["title"])
    return jsonify({"email": email, "classes": out, "events": len(mine), "from": first.isoformat(), "to": last.isoformat(),
                    "skipped": email in set(cfg.get("skip") or [])})


@bp.route("/api/class-calendars/try", methods=["POST"])
def try_one():
    """Put one person's classes in their calendar now, while the admin waits."""
    refused = _guard(write=True)
    if refused:
        return refused
    email = str((request.get_json(silent=True) or {}).get("email") or "").strip().lower()
    if "@" not in email:
        return jsonify({"error": "calendars", "message": "Give the person's school email."}), 400
    try:
        out = run(current_app._get_current_object(), mode="person", email=email, task=0, tasks=1, execution=f"try-{int(time.time())}")
    except CalendarError as e:
        return jsonify({"error": "calendars", "message": e.message}), e.status
    except Exception as e:  # noqa: BLE001 - shown on the page
        return jsonify({"error": "calendars", "message": str(getattr(e, "message", "") or e)[:300]}), 502
    ss.record("class_calendars", f"Class calendars: put {email}'s classes in their calendar")
    return jsonify({**_view(), "result": out})


@bp.route("/api/class-calendars/run", methods=["POST"])
def run_now():
    refused = _guard(write=True)
    if refused:
        return refused
    body = request.get_json(silent=True) or {}
    try:
        out = ask(str(body.get("mode") or "changes"), (session.get("user") or {}).get("name", ""))
    except CalendarError as e:
        return jsonify({"error": "calendars", "message": e.message}), e.status
    ss.record("class_calendars", f"Class calendars: asked for a run ({out['asked']})")
    return jsonify({**_view(), **out})


@bp.route("/class-calendars")
def page():
    from . import spa

    if not can_manage():
        return jsonify({"error": "forbidden", "message": "For Insights admins and the people named for class calendars."}), 403
    return spa.page("class-calendars", "Class calendars") or ("", 404)
