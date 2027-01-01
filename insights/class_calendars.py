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
import re
import uuid
import json
from collections import defaultdict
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
LIVE = ("app_meta", "class_calendars_live")       # the run going now (or last): who asked, which tasks finished
PROGRESS = "class_calendars_progress"             # per task ("t0", "t1"...): how far it has got
STUCK_AFTER = 3 * 3600                            # a run not finished after this long stopped without saying
SCOPE = "https://www.googleapis.com/auth/calendar.events"
# Adding the school's colours as custom event labels changes the calendar's own settings, which calendar.events
# doesn't allow. Asked for separately, so a school that hasn't added it keeps Google's colours and nothing else changes.
LABEL_SCOPE = "https://www.googleapis.com/auth/calendar.calendars"
CALENDAR = "https://www.googleapis.com/calendar/v3/calendars/primary/events"
MARK = "class"                                    # extendedProperties.private.insights on every event Insights makes
TAG = "insights"
FULL_HOURS = range(0, 5)                          # a run in these local hours checks everyone's calendar in full

# Google Calendar's event colours (colorId: name, how it looks).
COLORS = {"1": ("Lavender", "#7986cb"), "2": ("Sage", "#33b679"), "3": ("Grape", "#8e24aa"),
          "4": ("Flamingo", "#e67c73"), "5": ("Banana", "#f6bf26"), "6": ("Tangerine", "#f4511e"),
          "7": ("Peacock", "#039be5"), "8": ("Graphite", "#616161"), "9": ("Blueberry", "#3f51b5"),
          "10": ("Basil", "#0b8043"), "11": ("Tomato", "#d50000")}

DEFAULTS = {"on": False, "teachers": True, "students": True, "types": [1, 2, 3], "mode": "series", "title": "section",
            "block_in_title": False, "reminders": False, "color_by": "course", "rules": [], "skip": [],
            "free_words": ["lunch", "community time", "clubs", "asb"], "students_free": True,
            "check": "strict", "replace_old": False, "until": "", "near_days": 14, "weekends": False,
            "workers": 20, "bb_workers": 6}
TYPE_NAMES = {1: "Academics", 2: "Activities", 3: "Advisory"}
DAYS = "calendar_sync_days"                     # per day: what Blackbaud had, checked (see calendar_source)
OLD = ("hubSource", "hub")                      # the events the school's own sync script made before Insights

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
    for k in ("on", "teachers", "students", "block_in_title", "reminders", "students_free", "replace_old", "weekends"):
        if k in body:
            cfg[k] = bool(body[k])
    if "types" in body:
        types = sorted({int(t) for t in (body.get("types") or []) if str(t).isdigit() and int(t) in TYPE_NAMES})
        if not types:
            raise CalendarError("Choose at least one of Academics, Activities and Advisory.")
        cfg["types"] = types
    if body.get("check") in ("strict", "audit", "off"):
        cfg["check"] = body["check"]
    if "free_words" in body:
        raw = body["free_words"] if isinstance(body["free_words"], list) else str(body["free_words"] or "").split(",")
        cfg["free_words"] = [w.strip().lower()[:40] for w in raw if w.strip()][:30]
    if "near_days" in body:
        cfg["near_days"] = max(3, min(60, int(body.get("near_days") or 14)))
    if body.get("mode") in ("series", "single"):
        cfg["mode"] = body["mode"]
    if body.get("title") in ("section", "course", "course_section"):
        cfg["title"] = body["title"]
    if body.get("color_by") in ("course", "one"):
        cfg["color_by"] = body["color_by"]
    if "color" in body and str(body["color"]) in COLORS:
        cfg["color"] = str(body["color"])
    if "rules" in body:
        rules = []
        for r in (body.get("rules") or [])[:60]:
            match = str(r.get("match") or "").strip()[:60]
            hexv = str(r.get("hex") or "").strip().lower()
            if hexv and not re.fullmatch(r"#[0-9a-f]{6}", hexv):
                raise CalendarError(f"{match or 'A rule'}: give its own colour like #006272.")
            if match and str(r.get("color")) in COLORS:
                rules.append({"match": match, "color": str(r["color"]), "hex": hexv})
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


def color_for(texts: list[str], code: str, cfg: dict) -> tuple[str, str]:
    """A class's colour: (Google colorId, the school's own colour or ""). The first rule whose text is in its block,
    title or course, or starts its course code, wins (put ASB before Block 4, say); otherwise one picked from the
    course's name (the same every run), or the one colour the school chose."""
    for r in cfg.get("rules") or []:
        m = r["match"].lower()
        if any(m in (t or "").lower() for t in texts) or (code and code.lower().startswith(m)):
            return r["color"], r.get("hex") or ""
    if cfg.get("color_by") == "one":
        return cfg.get("color") or "7", ""
    name = next((t for t in texts[1:] if t), "") or code
    return str(int(hashlib.sha256(name.lower().encode()).hexdigest(), 16) % 11 + 1), ""


def label_id(hexv: str) -> str:
    """The same custom label id on every calendar for one colour (Google's labels are named by UUIDs)."""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"insights:calendar-label:{hexv.lower()}"))


def event_id(email: str, key: str) -> str:
    """Google event ids may use 0-9 and a-v: the person and the class, so making one twice can't duplicate it."""
    digest = hashlib.sha256(f"{email.lower()}|{key}".encode()).digest()
    return "ins" + base64.b32hexencode(digest).decode().lower().rstrip("=")[:32]


def _key_month(key: str) -> str:
    return key.split("|")[-1][:7]


def _people(m: dict, sec: dict, emails: dict[str, str], same_day: dict, cfg: dict) -> list[tuple[str, str]]:
    """Who a meeting is for: [(email, "teacher" | "student")]. Teachers as Blackbaud lists them on the meeting
    (by email, or by user id through the rosters); else as it lists them on another meeting of the section that
    day; else the section's roster leaders. Students from the roster, between enrolling and leaving."""
    out = []
    if cfg.get("teachers", True):
        found = [t["email"] or emails.get(t["id"], "") for t in m.get("teachers") or []]
        found = [e for e in found if e] or sorted(same_day.get((m["section"], m["day"]), set())) \
            or [t["email"] for t in sec["teachers"] if t.get("email")]
        out += [(e.lower(), "teacher") for e in dict.fromkeys(found)]
    if cfg.get("students", True):
        day = m["day"]
        out += [(s["email"].lower(), "student") for s in sec["students"] if s.get("email")
                and (not s.get("enrolled") or s["enrolled"] <= day) and (not s.get("left") or s["left"] > day)]
    return out


def plan(meetings: list[dict], sections: dict[int, dict], cfg: dict, tz: str, emails: dict[str, str] | None = None) -> dict[str, dict[str, dict]]:
    """Every person's events: {email: {key: event body}}, from the checked meetings and the rosters."""
    emails = emails or {}
    skip = set(cfg.get("skip") or [])
    series = cfg.get("mode", "series") == "series"
    types = set(cfg.get("types") or [1, 2, 3])
    same_day: dict[tuple, set] = defaultdict(set)
    for m in meetings:
        for t in m.get("teachers") or []:
            e = t.get("email") or emails.get(t.get("id", ""), "")
            if e:
                same_day[(m["section"], m["day"])].add(e.lower())
    groups: dict[str, dict[str, dict]] = {}
    for m in meetings:
        sec = sections.get(m["section"])
        start, end = _hhmm(m.get("start")), _hhmm(m.get("end"))
        if not sec or not start or not end or end <= start or m.get("type", sec["type"]) not in types:
            continue
        day = m["day"]
        rm = m.get("room") or sec.get("room") or ""
        block = m.get("block") or sec.get("block") or ""
        key = (f"{sec['id']}|{start}|{end}|{rm}|{day[:7]}" if series else f"{sec['id']}|{day}|{start}")
        for email, kind in _people(m, sec, emails, same_day, cfg):
            if email in skip:
                continue
            g = groups.setdefault(email, {}).setdefault(key, {"section": sec, "start": start, "end": end, "room": rm,
                                                              "block": block, "title": m.get("title") or "",
                                                              "kind": kind, "days": set()})
            g["days"].add(day)
    return {email: {key: _body(email, key, g, cfg, tz) for key, g in evs.items()} for email, evs in groups.items()}


def _body(email: str, key: str, g: dict, cfg: dict, tz: str) -> dict:
    sec, days = g["section"], sorted(g["days"])
    section_name = g["title"] or sec.get("name") or sec["course"]
    title = {"section": section_name, "course": sec["course"] or section_name,
             "course_section": f"{sec['course']} ({sec['identifier']})" if sec.get("identifier") else sec["course"]
             }.get(cfg.get("title", "section")) or section_name or "Class"
    if cfg.get("block_in_title") and g["block"] and g["block"].lower() not in title.lower():
        title = f"{title} · {g['block']}"
    teachers = ", ".join(t["name"] for t in sec["teachers"] if t.get("name"))
    lines = [x for x in (g["block"], f"Teacher: {teachers}" if teachers else "", f"Room {g['room']}" if g["room"]
                         and not g["room"].lower().startswith("room") else g["room"]) if x]
    lines.append("From Blackbaud, kept up to date by Insights: changes made here are put back at the next update.")
    texts = [g["block"], section_name, sec["course"]]
    color, hexv = color_for(texts, sec.get("code") or "", cfg)
    joined = " ".join(texts + [TYPE_NAMES.get(sec["type"], "")]).lower()
    free = (g["kind"] == "student" and cfg.get("students_free", True)) or any(w in joined for w in cfg.get("free_words") or [])
    first = days[0]
    body = {"id": event_id(email, key), "summary": title[:200], "location": g["room"],
            "description": "\n".join(lines),
            "start": {"dateTime": f"{first}T{g['start']}:00", "timeZone": tz},
            "end": {"dateTime": f"{first}T{g['end']}:00", "timeZone": tz},
            "colorId": color, "transparency": "transparent" if free else "opaque", "status": "confirmed",
            "guestsCanModify": False,
            "reminders": {"useDefault": True} if cfg.get("reminders") else {"useDefault": False, "overrides": []},
            "extendedProperties": {"private": {TAG: MARK, "key": key}}}
    if hexv:
        body["eventLabelId"] = label_id(hexv)
        body["extendedProperties"]["private"]["hex"] = hexv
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


def _window(cfg: dict) -> tuple[date, date]:
    from .planner import year_of

    now = today()
    y = year_of(now)
    return now.replace(day=1), (date.fromisoformat(cfg["until"]) if cfg.get("until") else date(y + 1, 6, 30))


def _levels(p) -> list[dict]:
    """School levels as the Master Schedule wants them (its level number), without the "Entire School" one."""
    from .rosters import config as rosters_config

    rows = [lv for lv in p.r.values("/v1/levels") if lv.get("id") is not None]
    out = [{"id": str(lv["id"]), "num": str(lv.get("level_num") or lv.get("level_number") or lv["id"]),
            "name": str(lv.get("name") or lv.get("abbreviation") or lv["id"])} for lv in rows]
    wanted = {str(x) for x in rosters_config().get("levels") or []}
    if wanted:
        out = [lv for lv in out if lv["id"] in wanted or lv["num"] in wanted]
    real = [lv for lv in out if "entire school" not in lv["name"].lower()]
    return real or out


def read_school(cfg: dict, refresh: str = "full", store_days: bool = True) -> dict:
    """What calendars should have, from Blackbaud: {"meetings", "sections", "emails", "first", "last", "read"
    (days refreshed), "recovered", "issues", "warnings"}.

    refresh: "full" reads every day from the first of this month to the last day; "near" reads the next
    `near_days` and takes the other days from what earlier reads kept (reading any day not kept); "kept"
    reads only the days not kept (for previews). Raises SourceError when the data doesn't add up and the check is
    strict, or when Blackbaud suddenly has nothing."""
    from . import calendar_source as src
    from . import sis

    p = sis.provider()
    p.forget_cache()                          # what Blackbaud says now, not what an earlier read kept
    first, last = _window(cfg)
    from .planner import year_of
    from .rosters import config as rosters_config

    y = year_of(today())
    label = p.year_label(f"{y}-{str(y + 1)[-2:]}")
    types = [t for t in cfg.get("types") or [1, 2, 3] if t in TYPE_NAMES]
    if not hasattr(p, "r"):                    # a student information system without Blackbaud's School API
        secs = {s["id"]: {**s, "type": 1, "name": s.get("name") or s["course"], "block": "", "block_id": "", "room": "",
                          "level_id": ""} for s in p.academic_rosters(label, rosters_config().get("levels") or [])}
        ms = []
        d = first
        while d <= last:
            e = min(d + timedelta(days=29), last)
            ms += [{**m, "type": 1, "title": "", "block_id": "", "teachers": []} for m in p.meetings(d.isoformat(), e.isoformat())]
            d = e + timedelta(days=1)
        return {"meetings": ms, "sections": secs, "emails": {}, "first": first, "last": last, "read": [],
                "recovered": [], "issues": [], "warnings": []}
    secs, emails = src.sections(p.r, label, rosters_config().get("levels") or [], types)
    if not secs:
        raise src.SourceError("Blackbaud returned no sections for this year: calendars were left as they are.")
    kept = {d["id"]: d for d in _store().all(DAYS)} if refresh != "full" else {}
    all_days = [first + timedelta(days=i) for i in range((last - first).days + 1)]
    if refresh == "kept":
        todo = [d for d in all_days if d.isoformat() not in kept]
    elif refresh == "near":
        near = today() + timedelta(days=cfg.get("near_days", 14))
        todo = [d for d in all_days if (today() <= d <= near) or d.isoformat() not in kept]
    else:
        todo = all_days
    if not cfg.get("weekends"):
        todo = [d for d in todo if d.weekday() < 5]
    found = src.meetings(p.r, todo, types, workers=cfg.get("bb_workers", 6)) if todo else []
    issues, warnings, recovered = [], [], []
    if todo and cfg.get("check", "strict") != "off":
        lv = _levels(p)
        level_of = {x["id"]: x["num"] for x in lv}
        lo, hi = min(todo), max(todo)
        occ, issues = src.master(p.r, lv, sorted({s["type"] for s in secs.values()} & set(types)), lo, hi)
        if refresh != "full":                   # only the days read are checked
            occ = [o for o in occ if o["day"] in {d.isoformat() for d in todo}]
        res = src.check(found, secs, occ, lo, hi, level_of)
        found, recovered = res["meetings"], res["recovered"]
        issues += res["issues"]
        warnings = res["warnings"]
        if issues and cfg.get("check", "strict") == "strict":
            raise src.SourceError(f"Blackbaud's data didn't check out ({len(issues)} issue{'s' if len(issues) != 1 else ''}): "
                                  "calendars were left as they are.", issues)
    prior = sum(len(doc.get("meetings") or []) for doc in (kept.values() if kept else _store().all(DAYS)))
    if todo and not found and prior:
        raise src.SourceError("Blackbaud suddenly returned no meetings at all: calendars were left as they are.")
    by_day: dict[str, list] = defaultdict(list)
    for m in found:
        by_day[m["day"]].append(m)
    if store_days:
        for d in todo:
            _store().put(DAYS, d.isoformat(), {"meetings": by_day.get(d.isoformat(), []), "at": _now()})
    read_days = {d.isoformat() for d in todo}
    meetings = list(found)
    for day, doc in kept.items():
        if day not in read_days and first.isoformat() <= day <= last.isoformat():
            meetings += doc.get("meetings") or []
    return {"meetings": meetings, "sections": secs, "emails": emails, "first": first, "last": last,
            "read": sorted(read_days), "recovered": recovered, "issues": issues, "warnings": warnings}


def _hhmm(v) -> str:
    from .calendar_source import hhmm

    return hhmm(v)


class Calendar:
    """One person's primary calendar, as them. Retries Google's "slow down" answers with growing waits."""

    def __init__(self, http, auth, email: str, sleep=None, pace=None):
        self.http, self.auth, self.email, self.sleep = http, auth, email, sleep or time.sleep
        self.pace = pace
        self.calls = 0
        self.labels_ok: bool | None = None

    def _call(self, method: str, url: str, scope: str = SCOPE, **kw):
        delay = 1.0
        for attempt in range(6):
            token = self.auth.delegated_token(self.email, scope)
            if self.pace:
                self.pace()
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

    def labels(self, hexes: set[str]) -> bool:
        """The school's own colours as this calendar's custom event labels (the person owns their calendar, so
        Insights acting as them may add them). False when Google won't: events then use their Google colour."""
        if self.labels_ok is not None:
            return self.labels_ok
        url = "https://www.googleapis.com/calendar/v3/calendars/primary"
        try:
            resp = self._call("GET", url, scope=LABEL_SCOPE, params={"fields": "labelProperties"})
            if resp.status_code >= 400:
                raise CalendarError(_why(resp, self.email), 502)
            have = list(((resp.json() or {}).get("labelProperties") or {}).get("eventLabels") or [])
            ids = {x.get("id") for x in have}
            new = [{"id": label_id(h), "name": f"Insights {h}", "backgroundColor": h} for h in sorted(hexes) if label_id(h) not in ids]
            if new:
                resp = self._call("PATCH", url, scope=LABEL_SCOPE, json={"labelProperties": {"eventLabels": have + new}})
                if resp.status_code >= 400:
                    raise CalendarError(_why(resp, self.email), 502)
            self.labels_ok = True
        except Exception as e:  # noqa: BLE001 - no calendar.calendars delegation, or Google said no: Google's colours
            log.info("class calendars: no custom colours for %s (%s); using Google's colours", self.email, e)
            self.labels_ok = False
        return self.labels_ok

    def _ready(self, body: dict) -> tuple[dict, dict]:
        """The body as Google takes it, and the query: a custom colour needs eventLabelVersion=1 (and the label
        on the calendar; without it, the rule's Google colour)."""
        if not body.get("eventLabelId"):
            return body, {"sendUpdates": "none"}
        if self.labels({body["extendedProperties"]["private"].get("hex", "")} - {""}):
            return body, {"sendUpdates": "none", "eventLabelVersion": 1}
        return {k: v for k, v in body.items() if k != "eventLabelId"}, {"sendUpdates": "none"}

    def put(self, body: dict) -> None:
        body, q = self._ready(body)
        resp = self._call("POST", CALENDAR, json=body, params=q)
        if resp.status_code == 409:      # there already (perhaps deleted by hand): bring it back as it should be
            resp = self._call("PUT", f"{CALENDAR}/{body['id']}", json=body, params=q)
        if resp.status_code >= 400:
            raise CalendarError(_why(resp, self.email), 502)

    def update(self, body: dict) -> None:
        body, q = self._ready(body)
        resp = self._call("PUT", f"{CALENDAR}/{body['id']}", json=body, params=q)
        if resp.status_code == 404:
            resp = self._call("POST", CALENDAR, json=body, params=q)
        if resp.status_code >= 400:
            raise CalendarError(_why(resp, self.email), 502)

    def old_events(self, since: date, tz: str) -> list[str]:
        """The events the school's own sync script made (hubSource=hub) from `since` on: Insights takes over."""
        out, page = [], None
        start = datetime(since.year, since.month, since.day, tzinfo=ZoneInfo(tz)).isoformat()
        for _ in range(50):
            params = {"privateExtendedProperty": f"{OLD[0]}={OLD[1]}", "timeMin": start, "maxResults": 2500,
                      "singleEvents": "true", "fields": "nextPageToken,items(id,extendedProperties)",
                      **({"pageToken": page} if page else {})}
            resp = self._call("GET", CALENDAR, params=params)
            if resp.status_code >= 400:
                raise CalendarError(_why(resp, self.email), 502)
            body = resp.json()
            out += [e["id"] for e in body.get("items") or []
                    if ((e.get("extendedProperties") or {}).get("private") or {}).get(OLD[0]) == OLD[1]]
            page = body.get("nextPageToken")
            if not page:
                break
        return out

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


def sync_person(cal: Calendar, want: dict[str, dict], had: dict[str, dict], month: str, full: bool,
                replace_old: date | None = None, tz: str = "") -> dict:
    """Make one calendar match: {"events": new state, "made", "changed", "removed", "replaced"}. Never touches
    months before `month`. `full` lists the calendar first, to put back what was deleted or edited by hand.
    `replace_old` (a date) first takes out the old sync script's events from that day on."""
    replaced = 0
    if replace_old and want:
        for eid in cal.old_events(replace_old, tz):
            cal.delete(eid)
            replaced += 1
    now = cal.listed() if full else {k: {"id": v["id"], "hash": v["hash"]} for k, v in had.items()}
    hexes = {b["extendedProperties"]["private"].get("hex", "") for b in want.values()} - {""}
    if hexes:
        cal.labels(hexes)                       # every colour this person needs, added to their calendar at once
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
    return {"events": events, "made": made, "changed": changed, "removed": removed, "replaced": replaced, "calls": cal.calls}


# --- A run ------------------------------------------------------------------------------------------------


def _shard(email: str, count: int) -> int:
    return int(hashlib.sha256(email.encode()).hexdigest(), 16) % max(1, count)


def run(app, mode: str = "", http=None, auth=None, task: int | None = None, tasks: int | None = None,
        execution: str = "", email: str = "") -> dict:
    """One run, and how far it has got kept as it goes, so the page can show it and whoever asked for it hears
    when it's done (see _run)."""
    task = int(os.environ.get("CLOUD_RUN_TASK_INDEX", "0")) if task is None else task
    tasks = int(os.environ.get("CLOUD_RUN_TASK_COUNT", "1")) if tasks is None else tasks
    execution = execution or os.environ.get("CLOUD_RUN_EXECUTION", "") or f"local-{int(time.time())}"
    try:
        return _run(app, mode, http, auth, task, tasks, execution, email)
    except Exception as e:  # noqa: BLE001 - noted for the page and the person who asked, then raised for the job
        if mode != "person":
            with app.app_context():
                try:
                    _finish(task, execution, {"ok": False, "error": str(getattr(e, "message", "") or e)[:300]})
                except Exception:  # noqa: BLE001
                    log.warning("class calendars: couldn't note the failure")
        raise


def _run(app, mode: str, http, auth, task: int, tasks: int, execution: str, email: str) -> dict:
    """One run. mode: "changes" (only people whose classes changed), "full" (check every calendar), "remove"
    (take Insights' class events out of everyone's calendar from this month on), or "person" (one email).
    Without a mode, the time decides: full in the night, changes otherwise; a run an admin asked for wins."""
    from .google import GoogleAuth

    http = http or app.extensions["http"]
    auth = auth or GoogleAuth(http)
    started = time.time()
    with app.app_context():
        store = _store()
        cfg = config()
        tz = ss.school().timezone
        asked = store.get(*ASKED) or {}
        if not mode and task > 0:
            # The first task decides (it takes what an admin asked for, then clears it): wait for its word.
            mode = _wait_for_mode(store, execution)
            asked = {}
        if not mode:
            if asked.get("mode"):
                mode, email = asked["mode"], asked.get("email", "")
            else:
                mode = "full" if datetime.now(_tz()).hour in FULL_HOURS else "changes"
        if mode != "remove" and not cfg["on"] and mode != "person":
            return {"skipped": "Class calendars are off"}
        live = mode != "person"
        if live:
            if task == 0:
                store.put(*LIVE, {"execution": execution, "mode": mode, "tasks": tasks, "started": _now(),
                                  "by": asked.get("by", ""), "by_id": int(asked.get("by_id") or 0), "finished": [], "told": False})
            _progress(task, execution, {"phase": "reading" if task == 0 else "waiting", "started": _now()}, fresh=True)
        month = today().strftime("%Y-%m")
        # The plan: read by the first task, shared with the others through the store when there are several.
        if mode == "remove":
            wanted, read = {}, {"meetings": 0, "sections": 0}
        elif task == 0:
            from .calendar_source import SourceError

            try:
                school = read_school(cfg, refresh="full" if mode == "full" else "near")
            except SourceError as e:
                summary = {"at": _now(), "mode": mode, "ok": False, "error": e.message, "issues": e.issues[:30],
                           "issue_count": len(e.issues), "seconds": round(time.time() - started, 1),
                           "email": email if mode == "person" else ""}
                if mode != "person":
                    store.put(*STATUS, summary)
                    _finish(task, execution, summary)
                if task == 0 and asked:
                    store.delete(*ASKED)
                log.warning("class calendars: %s", e.message)
                return summary
            wanted = plan(school["meetings"], school["sections"], cfg, tz, school["emails"])
            read = {"meetings": len(school["meetings"]), "sections": len(school["sections"]),
                    "days_read": len(school["read"]), "recovered": len(school["recovered"]),
                    "issues": school["issues"][:30], "issue_count": len(school["issues"]),
                    "warning_count": len(school["warnings"])}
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
        old = today().replace(day=1) if cfg.get("replace_old") and mode in ("full", "person") else None
        totals = {"made": 0, "changed": 0, "removed": 0, "replaced": 0, "calls": 0}
        errors = []
        counts = {"done": 0, "last": 0.0}
        if live:
            _progress(task, execution, {"phase": "writing", "total": len(work), "people": len(wanted)})

        def done(p, want, out):
            """Each person saved as soon as their calendar is done, so a long run that stops keeps what it did."""
            if "error" in out:
                errors.append({"email": p, "error": out["error"]})
                prev = states.get(p) or {}
                store.put(STATE, p, {**{k: v for k, v in prev.items() if k != "id"}, "error": out["error"], "at": _now()})
            else:
                for k in totals:
                    totals[k] += out[k]
                if out["events"] or states.get(p):
                    store.put(STATE, p, {"fp": fingerprint(want), "events": out["events"], "error": "", "at": _now(),
                                         "count": len(want)})
            counts["done"] += 1
            if live and (time.monotonic() - counts["last"] > 3 or counts["done"] == len(work)):
                counts["last"] = time.monotonic()
                _progress(task, execution, {"done": counts["done"], "errors": len(errors), **totals})

        _work(app, http, auth, work, month, full=mode in ("full", "person"), workers=cfg["workers"],
              replace_old=old, tz=tz, on_done=done)
        summary = {"at": _now(), "mode": mode, "task": task, "tasks": tasks, "execution": execution,
                   "people": len(wanted), "worked": len(work), **totals, **read,
                   "errors": errors[:50], "error_count": len(errors), "ok": not errors,
                   "seconds": round(time.time() - started, 1), "email": email if mode == "person" else ""}
        if task == 0 and mode != "person":        # trying one person doesn't hide how the job last went
            store.put(*STATUS, summary)
        if live:
            _finish(task, execution, summary)
        log.info("class calendars %s: %s people worked, %s made, %s changed, %s removed, %s errors in %ss",
                 mode, len(work), totals["made"], totals["changed"], totals["removed"], len(errors), summary["seconds"])
        return summary


def _wait_for_mode(store, execution: str, wait: float = 120, sleep=None) -> str:
    sleep = sleep or time.sleep
    waited = 0.0
    while waited < wait:
        live = store.get(*LIVE) or {}
        if live.get("execution") == execution:
            return str(live.get("mode") or "")
        sleep(2)
        waited += 2
    return ""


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


def _progress(task: int, execution: str, fields: dict, fresh: bool = False) -> None:
    """How far one task has got, for the page (best effort: progress never stops the work)."""
    try:
        doc = {} if fresh else (_store().get(PROGRESS, f"t{task}") or {})
        doc.pop("id", None)
        if doc.get("execution") not in (None, execution):
            doc = {}
        _store().put(PROGRESS, f"t{task}", {**doc, **fields, "execution": execution, "task": task, "at": _now()})
    except Exception as e:  # noqa: BLE001
        log.info("class calendars: couldn't note progress: %s", e)


def _finish(task: int, execution: str, summary: dict) -> None:
    """A task is done. The last of a run's tasks to finish tells whoever asked for it (or, for a scheduled run
    that went wrong, the people named for class calendars)."""
    _progress(task, execution, {"phase": "done" if summary.get("ok", True) else "failed", "finished": True,
                                "error": summary.get("error", ""), "error_count": summary.get("error_count", 0)})
    claimed = {"tell": False}

    def mark(d: dict):
        claimed["tell"] = False
        if d.get("execution") != execution:
            return d
        fin = sorted(set(d.get("finished") or []) | {task})
        d["finished"] = fin
        if len(fin) >= int(d.get("tasks") or 1) and not d.get("told"):
            d["told"], d["ended"] = True, _now()
            claimed["tell"] = True
        return d

    try:
        live = _store().update(*LIVE, mark)
    except StoreError:
        return
    if claimed["tell"]:
        _tell(live)


def run_totals(execution: str) -> dict:
    docs = [d for d in _store().all(PROGRESS) if d.get("execution") == execution]
    out = {k: sum(int(d.get(k) or 0) for d in docs) for k in ("total", "done", "made", "changed", "removed", "replaced", "errors")}
    out["people"] = max([int(d.get("people") or 0) for d in docs] or [0])
    out["failed"] = [d.get("error") for d in docs if d.get("phase") == "failed" and d.get("error")]
    return out


def _tell(live: dict) -> None:
    from . import notify

    t = run_totals(live["execution"])
    try:
        secs = (datetime.fromisoformat(live["ended"]) - datetime.fromisoformat(live["started"])).total_seconds()
    except (KeyError, ValueError):
        secs = 0
    took = f"{round(secs / 60)} minutes" if secs >= 90 else f"{round(secs)} seconds"
    what = {"changes": "Checking for changes", "full": "Checking every calendar", "remove": "Taking the classes out"}.get(live.get("mode"), "The run")
    if t["failed"]:
        subject, body = f"Class calendars: {what.lower()} stopped", f"It stopped: {t['failed'][0]} See Admin → Class calendars."
    else:
        subject = f"Class calendars: {what.lower()} is done"
        body = (f"{t['done']} of {t['total']} calendars updated in {took}: {t['made']} events made, {t['changed']} changed, "
                f"{t['removed']} taken out." + (f" {t['errors']} had a problem: see Admin → Class calendars." if t["errors"] else ""))
    if live.get("by_id"):
        notify.log([int(live["by_id"])], subject, body)
    elif t["failed"] or t["errors"]:
        people = set(ss.editor_ids(LIST))
        if people:
            notify.log(people, subject, body)


def live_view() -> dict | None:
    """The run going now, for the page: phase, how many calendars of how many, and whether it seems stuck."""
    live = _store().get(*LIVE) or {}
    if not live.get("execution"):
        return None
    t = run_totals(live["execution"])
    docs = [d for d in _store().all(PROGRESS) if d.get("execution") == live["execution"]]
    running = not live.get("told")
    phase = "done" if not running else ("reading" if any(d.get("phase") in ("reading", "waiting") for d in docs) or not docs else "writing")
    stuck = False
    if running:
        try:
            stuck = (datetime.now(timezone.utc) - datetime.fromisoformat(live["started"])).total_seconds() > STUCK_AFTER
        except (KeyError, ValueError):
            pass
    return {"execution": live["execution"], "mode": live.get("mode"), "started": live.get("started"), "ended": live.get("ended", ""),
            "by": live.get("by", ""), "running": running and not stuck, "stuck": stuck, "phase": phase,
            "tasks": live.get("tasks", 1), "finished": len(live.get("finished") or []), **t}


def _safe_live() -> dict | None:
    try:
        return live_view()
    except StoreError:
        return None


class Pace:
    """Google calls started no faster than `qps` a second across every thread (Google's own limits are per
    person, which delegation spreads out; this keeps the project's total polite too)."""

    def __init__(self, qps: float):
        self.gap = 1.0 / qps if qps > 0 else 0
        self.next = 0.0
        self.lock = threading.Lock()

    def __call__(self):
        if not self.gap:
            return
        with self.lock:
            now = time.monotonic()
            wait = self.next - now
            self.next = max(now, self.next) + self.gap
        if wait > 0:
            time.sleep(wait)


def _work(app, http, auth, work: list, month: str, full: bool, workers: int, replace_old=None, tz: str = "",
          qps: float = 50, on_done=None) -> list:
    """Each person's calendar on its own thread, many at once. on_done(person, want, result) runs for each as it
    finishes, one at a time, in the app's context."""
    out = []
    lock = threading.Lock()
    pace = Pace(qps)

    def one(p, want, had):
        try:
            res = sync_person(Calendar(http, auth, p, pace=pace), want, had, month, full, replace_old, tz)
        except CalendarError as e:
            res = {"error": e.message}
        except Exception as e:  # noqa: BLE001 - one person's trouble doesn't stop the rest
            res = {"error": str(e)[:300]}
        with lock:
            out.append((p, want, res))
            if on_done:
                with app.app_context():
                    on_done(p, want, res)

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
    _store().put(*ASKED, {"mode": mode, "email": email, "at": _now(), "by": by, "by_id": max(0, int(ss.my_id() or 0))})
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
    return bool(session.get("user") and not session.get("student") and (ss.is_admin() or ss.my_id() in ss.editor_ids(LIST)))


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
            "asked": _store().get(*ASKED) or {}, "live": _safe_live(),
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
    from .calendar_source import SourceError

    try:
        school = read_school(cfg, refresh="kept")
    except SourceError as e:
        return jsonify({"error": "calendars", "message": e.message, "issues": e.issues[:10]}), 502
    except sis.SisError as e:
        return jsonify({"error": "calendars", "message": e.message}), 502
    first, last = school["first"], school["last"]
    mine = plan(school["meetings"], school["sections"], {**cfg, "skip": []}, ss.school().timezone, school["emails"]).get(email, {})
    rows = {}
    for key, b in mine.items():
        sid, start, end = key.split("|")[0], b["start"]["dateTime"][11:16], b["end"]["dateTime"][11:16]
        days = 1 + (len(b["recurrence"][0].split(":", 1)[1].split(",")) if b.get("recurrence") else 0)
        r = rows.setdefault(b["summary"], {"title": b["summary"], "color": b["colorId"], "room": b["location"],
                                           "hex": b["extendedProperties"]["private"].get("hex", ""), "free": b["transparency"] == "transparent",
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
