"""Class times from Blackbaud: who meets where, and when, for the next two weeks.

Read with the school's Blackbaud reading connection (never anyone's own
sign-in), from SKY API's schedule meetings and the year's academic rosters,
and kept as two kinds of document:

* ``periods_sections``: each section's course, block, teachers' and
  students' emails (from the rosters);
* ``periods_days``: one per date, that day's meetings (section, start, end,
  block, room).

Home's day sheet lays a person's day out by these times, and a student's
profile says where they are right now. A read happens at most every few
hours, when someone opens Home (the page asks; it never waits on it). Read
only: nothing here writes to Blackbaud or Canvas.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from flask import Blueprint, current_app, jsonify, session

from . import settings_store as ss
from .store import StoreError

bp = Blueprint("periods", __name__)

META = ("app_meta", "periods")
SECTIONS = "periods_sections"
DAYS = "periods_days"
AHEAD = 14          # days read each time
STALE_HOURS = 6
BUSY_MINUTES = 5    # a read in progress holds others off this long


def _store():
    return current_app.extensions["request_store"]


def _tz() -> ZoneInfo:
    return ZoneInfo(ss.school().timezone)


def today() -> date:
    return datetime.now(_tz()).date()


def on() -> bool:
    from . import blackbaud

    try:
        return blackbaud.on() and blackbaud.connection() is not None
    except StoreError:
        return False


def meta() -> dict:
    try:
        return {"read_at": "", "error": "", "days": 0, "sections": 0, **(_store().get(*META) or {})}
    except StoreError:
        return {"read_at": "", "error": "", "days": 0, "sections": 0}


def _age_hours(at: str) -> float | None:
    try:
        then = datetime.fromisoformat(at.replace("Z", "+00:00"))
    except ValueError:
        return None
    return (datetime.now(timezone.utc) - then).total_seconds() / 3600


def stale() -> bool:
    m = meta()
    if m.get("reading_at") and (_age_hours(m["reading_at"]) or 99) * 60 < BUSY_MINUTES:
        return False
    age = _age_hours(m.get("read_at") or "")
    return age is None or age > STALE_HOURS


# --- Reading Blackbaud -----------------------------------------------------------------------------


def hhmm(value) -> str:
    """Blackbaud gives a meeting's times on a dummy date ("1900-01-01T09:36:00-05:00"):
    the clock time is the school's own, so keep just that."""
    m = re.search(r"T(\d{2}):(\d{2})", str(value or ""))
    return f"{m.group(1)}:{m.group(2)}" if m else ""


def read(by: str = "") -> dict:
    """Read the next two weeks of class meetings and the year's rosters."""
    from . import blackbaud as bb
    from .planner import year_of
    from .rosters import config as rosters_config

    store = _store()
    store.put(*META, {**meta(), "reading_at": _now()})
    try:
        r = bb.reader()
        start = today()
        y = year_of(start)
        label = bb.year_label(r, f"{y}-{str(y + 1)[-2:]}")
        sections = {}
        for s in bb.academic_rosters(r, label, rosters_config().get("levels") or []):
            sections[s["id"]] = {"id": s["id"], "course": s["course"], "code": s["code"],
                                 "teachers": sorted({t["email"] for t in s["teachers"] if t["email"]}),
                                 "teacher_names": [t["name"] for t in s["teachers"]],
                                 "students": sorted({p["email"] for p in s["students"] if p["email"]
                                                     and not (p["left"] and p["left"] < start.isoformat())})}
        days: dict[str, list[dict]] = {}
        for m in r.values("/v1/schedules/meetings", {"start_date": start.isoformat(),
                                                     "end_date": (start + timedelta(days=AHEAD - 1)).isoformat(),
                                                     "offering_types": "1"}):
            sid, day = m.get("section_id"), str(m.get("meeting_date") or "")[:10]
            if not sid or not day:
                continue
            sid = int(sid)
            if sid in sections and m.get("block_name"):
                sections[sid].setdefault("block", str(m["block_name"]))
            days.setdefault(day, []).append({"section": sid, "start": hhmm(m.get("start_time")), "end": hhmm(m.get("end_time")),
                                             "block": str(m.get("block_name") or ""), "room": str(m.get("room_name") or "")})
    except bb.BlackbaudError as e:
        out = {**meta(), "reading_at": "", "error": e.message, "tried_at": _now()}
        store.put(*META, out)
        return out
    for sec in sections.values():
        store.put(SECTIONS, str(sec["id"]), sec)
    keep = set()
    for day, meetings in days.items():
        meetings.sort(key=lambda x: (x["start"] or "99", x["block"]))
        store.put(DAYS, day, {"date": day, "meetings": meetings})
        keep.add(day)
    for d in store.all(DAYS):
        if d.get("date") not in keep and (d.get("date") or "") < start.isoformat():
            store.delete(DAYS, d["date"])
    out = {"read_at": _now(), "by": by, "error": "", "reading_at": "", "days": len(days), "sections": len(sections)}
    store.put(*META, out)
    return out


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# --- Using what was read ---------------------------------------------------------------------------


def _sections() -> dict[int, dict]:
    try:
        return {int(d["id"]): d for d in _store().all(SECTIONS) if str(d.get("id", "")).isdigit()}
    except StoreError:
        return {}


def meetings_for(email: str, day: date, sections: dict[int, dict] | None = None) -> list[dict]:
    """One person's meetings on a day (as teacher or student), in time order."""
    email = (email or "").lower()
    if not email:
        return []
    try:
        doc = _store().get(DAYS, day.isoformat()) or {}
    except StoreError:
        return []
    secs = _sections() if sections is None else sections
    out = []
    for m in doc.get("meetings") or []:
        sec = secs.get(m["section"]) or {}
        teaching = email in (sec.get("teachers") or [])
        if not teaching and email not in (sec.get("students") or []):
            continue
        out.append({**m, "course": sec.get("course", ""), "teaching": teaching,
                    "teachers": sec.get("teacher_names") or []})
    return out


def known_day(day: date) -> bool:
    try:
        return _store().get(DAYS, day.isoformat()) is not None
    except StoreError:
        return False


def same_course(a: str, b: str) -> bool:
    """Canvas and Blackbaud name a course a little differently ("Algebra 1" and
    "Algebra 1 - 2 (Full Year)"): the same once what's in brackets is set
    aside, if the longer only adds a section after a dash ("Art" is not "Art
    History")."""
    def norm(s: str) -> str:
        return re.sub(r"\s+", " ", re.sub(r"\(.*?\)", "", (s or "").lower())).strip(" -")

    a, b = norm(a), norm(b)
    if not a or not b:
        return False
    short, long_ = sorted((a, b), key=len)
    return long_ == short or (long_.startswith(short) and re.fullmatch(r"\s*-\s*[\w.]+", long_[len(short):]) is not None)


def where_now(email: str, at: datetime | None = None) -> dict | None:
    """Where a student is now, from today's class times: in a class, between
    classes, or done for the day. None when Insights has no times for today."""
    at = at or datetime.now(_tz())
    day = at.date()
    if not known_day(day):
        return None
    mine = [m for m in meetings_for(email, day) if not m["teaching"] and m["start"] and m["end"]]
    t = f"{at.hour:02d}:{at.minute:02d}"
    for m in mine:
        if m["start"] <= t < m["end"]:
            return {"state": "in", "course": m["course"], "block": m["block"], "room": m["room"], "until": m["end"],
                    "teachers": m["teachers"]}
    later = [m for m in mine if m["start"] > t]
    if later:
        n = later[0]
        return {"state": "free", "course": n["course"], "block": n["block"], "room": n["room"], "until": n["start"],
                "teachers": n["teachers"], "first": not any(m["start"] < t for m in mine)}
    return {"state": "done" if mine else "none"}


# --- Routes ---------------------------------------------------------------------------------------


@bp.route("/api/periods/read", methods=["POST"])
def read_route():
    """Home asks for a read when the class times are older than a few hours.
    Anyone signed in can ask; it reads with the school's connection."""
    from .desk import _csrf_ok

    if not (session.get("user") and session.get("desk")):
        return jsonify({"error": "forbidden", "message": "Open Insights from Canvas first."}), 403
    if not _csrf_ok():
        return jsonify({"error": "csrf", "message": "Reload the page and try again."}), 400
    if not on():
        return jsonify({"error": "off", "message": "Blackbaud isn't connected."}), 404
    try:
        if not stale():
            return jsonify({"read": False, **_public(meta())})
        return jsonify({"read": True, **_public(read((session.get("user") or {}).get("name", "")))})
    except StoreError:
        return jsonify({"error": "store", "message": "Couldn't save just now. Try again in a minute."}), 503


def _public(m: dict) -> dict:
    return {"read_at": m.get("read_at", ""), "error": m.get("error", ""), "days": m.get("days", 0)}
