"""Calendar links: a private address each person can subscribe to in Google
Calendar (or any calendar app), carrying what Insights knows about their days.

For staff: accommodated tests in their classes, students away from their
classes, summatives due in their courses, the dates on the year ribbon, and
(if they choose) their own class times from Blackbaud and what's due in Docket. For a student: their
own accommodated tests and planned absences, what's due in their courses, the
school's dates and their classes.

Student names stay out of the calendar unless the person turns them on: a
calendar is often shared, and the link works for anyone who has it. The link
is a long random secret; only a hash of it is kept as the lookup key, and the
person can make a new one (the old one stops working) or turn it off.

Calendar apps fetch the link without anyone signed in, so this route needs no
session. It only reads what Insights already keeps; nothing calls Canvas.
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from flask import Blueprint, Response, current_app, jsonify, request, session

from . import settings_store as ss
from .store import StoreError

bp = Blueprint("feed", __name__)

FEEDS = "calendar_feeds"
PARTS = {"tests": "Accommodated tests", "absences": "Planned absences", "due": "Summatives due",
         "school": "School dates (breaks, exams, events)", "classes": "Your class times (from Blackbaud)", "docket": "Your Docket tasks' due dates"}
BEHIND, AHEAD = 30, 180


def _store():
    return current_app.extensions["request_store"]


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


# A link stops working when its person hasn't opened Insights in this long (it
# starts again on their next visit), so a calendar subscription left behind by
# someone who's gone doesn't keep showing students' tests.
ACTIVE_DAYS = 60


def _key(f: dict) -> str:
    """The stored key for a person's link: its hash (Insights keeps no copy of the link itself)."""
    return f.get("key") or (_hash(f["token"]) if f.get("token") else "")


def turn_off(user: str = "", email: str = "") -> int:
    """Turn off the calendar links of a person who has left or handed over their
    work (by Canvas ID or email). Returns how many were turned off."""
    store = _store()
    gone = 0
    docs = []
    if user:
        docs += store.query(FEEDS, "user", "==", str(user))
    if email:
        docs += [d for d in store.query(FEEDS, "email", "==", email.lower()) if d.get("id") not in {x.get("id") for x in docs}]
    for d in docs:
        store.delete(FEEDS, d["id"])
        gone += 1
        prefs = store.get("people_prefs", str(d.get("user"))) or {}
        f = dict(prefs.get("feed") or {})
        if _key(f) == d["id"]:
            f.pop("token", None)
            f.pop("key", None)
            store.put("people_prefs", str(d.get("user")), {**prefs, "feed": f})
    return gone


def _active(owner: dict, today: date) -> bool:
    """Has the link's person opened Insights in the last ACTIVE_DAYS days?"""
    from .desk import PEOPLE

    seen = (_store().get(PEOPLE, str(owner.get("user"))) or {}).get("seen_at") or owner.get("made_at") or ""
    try:
        when = datetime.fromisoformat(str(seen).replace("Z", "+00:00")).date()
    except ValueError:
        return False
    return (today - when).days <= ACTIVE_DAYS


def _me() -> str:
    return str((session.get("user") or {}).get("canvas_user_id") or "")


def default_parts(student: bool) -> list[str]:
    parts = ["tests", "due", "school"] if student else ["tests", "absences", "due", "school"]
    # A school that already sends accommodated tests as Google Calendar invitations needn't send them twice.
    if not student and getattr(current_app.extensions.get("calendar"), "enabled", False):
        parts.remove("tests")
    return parts


def _settings(prefs: dict, student: bool) -> dict:
    f = prefs.get("feed") or {}
    parts = [p for p in f.get("parts") or default_parts(student) if p in PARTS]
    return {"key": _key(f), "names": bool(f.get("names")) and not student, "parts": parts}


def _url(token: str) -> str:
    base = current_app.config["SETTINGS"].tool_base_url
    return f"{base}/feed/{token}.ics"


def _view(prefs: dict, student: bool, token: str = "") -> dict:
    """The link's settings. The link itself is shown only when it's made:
    Insights keeps just its hash, so a lost link is replaced, not looked up."""
    f = _settings(prefs, student)
    return {"on": bool(f["key"]), "url": _url(token) if token else "", "names": f["names"],
            "parts": f["parts"], "choices": [{"key": k, "label": v} for k, v in PARTS.items()
                                             if not (k == "classes" and not _classes_known())
                                             and not (k == "docket" and not _has_docket())],
            "student": student, "active_days": ACTIVE_DAYS, "invites": bool(getattr(current_app.extensions.get("calendar"), "enabled", False))}


def _has_docket() -> bool:
    from docket import bridge

    return bridge.in_menu()


def _classes_known() -> bool:
    from . import periods

    return periods.on()


@bp.route("/api/feed", methods=["GET", "POST"])
def api():
    from .desk import _csrf_ok

    me = _me()
    if not me or not session.get("desk"):
        return jsonify({"error": "forbidden", "message": "Open Insights from Canvas first."}), 403
    student = bool(session.get("student"))
    store = _store()
    try:
        prefs = store.get("people_prefs", me) or {}
    except StoreError:
        return jsonify({"error": "store", "message": "Couldn't read just now. Try again in a minute."}), 503
    legacy = (prefs.get("feed") or {}).get("token")
    if legacy:  # from before links were kept only as a hash
        f = {k: v for k, v in (prefs.get("feed") or {}).items() if k != "token"}
        prefs = {**prefs, "feed": {**f, "key": _hash(legacy)}}
        try:
            store.put("people_prefs", me, prefs)
        except StoreError:
            pass
    if request.method == "GET":
        return jsonify(_view(prefs, student))
    if not _csrf_ok():
        return jsonify({"error": "csrf", "message": "Reload the page and try again."}), 400
    body = request.get_json(silent=True) or {}
    f = _settings(prefs, student)
    action = body.get("action")
    if "parts" in body:
        parts = [p for p in body.get("parts") or [] if p in PARTS]
        if not parts:
            return jsonify({"error": "bad", "message": "Choose at least one thing for the calendar."}), 400
        f["parts"] = parts
    if "names" in body and not student:
        f["names"] = bool(body["names"])
    user = session.get("user") or {}
    token = ""
    try:
        if action in ("make", "new", "off") and f["key"]:
            store.delete(FEEDS, f["key"])
            f["key"] = ""
        if action in ("make", "new"):
            token = secrets.token_urlsafe(32)
            f["key"] = _hash(token)
            store.put(FEEDS, f["key"], {"user": me, "email": (user.get("email") or "").lower(),
                                         "name": user.get("name", ""), "student": student,
                                         "made_at": datetime.now(timezone.utc).isoformat(timespec="seconds")})
        prefs = {**prefs, "feed": f}
        store.put("people_prefs", me, prefs)
    except StoreError:
        return jsonify({"error": "store", "message": "Couldn't save just now. Try again in a minute."}), 503
    return jsonify(_view(prefs, student, token))


# --- The calendar itself ----------------------------------------------------------------------------


def _esc(text: str) -> str:
    return (str(text or "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
            .replace("\r\n", "\\n").replace("\n", "\\n"))


def _fold(line: str) -> str:
    """Lines longer than 75 octets continue on the next line after a space (RFC 5545)."""
    raw = line.encode()
    if len(raw) <= 75:
        return line
    out, cur = [], b""
    for ch in line:
        b = ch.encode()
        if len(cur) + len(b) > (75 if not out else 74):
            out.append(cur.decode())
            cur = b""
        cur += b
    out.append(cur.decode())
    return "\r\n ".join(out)


def _utc(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


class Cal:
    def __init__(self, name: str):
        self.lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Insights//Calendar link//EN", "CALSCALE:GREGORIAN",
                      "METHOD:PUBLISH", f"X-WR-CALNAME:{_esc(name)}", "X-PUBLISHED-TTL:PT6H",
                      "REFRESH-INTERVAL;VALUE=DURATION:PT6H"]
        self.stamp = _utc(datetime.now(timezone.utc))

    def add(self, uid: str, summary: str, *, start: datetime | None = None, end: datetime | None = None,
            day: date | None = None, last: date | None = None, description: str = "", location: str = "", url: str = ""):
        ev = ["BEGIN:VEVENT", f"UID:{uid}@insights", f"DTSTAMP:{self.stamp}", f"SUMMARY:{_esc(summary)}"]
        if day:
            ev += [f"DTSTART;VALUE=DATE:{day:%Y%m%d}", f"DTEND;VALUE=DATE:{(last or day) + timedelta(days=1):%Y%m%d}",
                   "TRANSP:TRANSPARENT"]
        else:
            ev += [f"DTSTART:{_utc(start)}", f"DTEND:{_utc(end)}", "TRANSP:TRANSPARENT"]
        if description:
            ev.append(f"DESCRIPTION:{_esc(description)}")
        if location:
            ev.append(f"LOCATION:{_esc(location)}")
        if url:
            ev.append(f"URL:{url}")
        ev.append("END:VEVENT")
        self.lines += ev

    def text(self) -> str:
        return "\r\n".join(_fold(x) for x in [*self.lines, "END:VCALENDAR"]) + "\r\n"


def _d(s: str) -> date | None:
    try:
        return date.fromisoformat(str(s)[:10])
    except ValueError:
        return None


def build(owner: dict, prefs: dict, today: date) -> str:
    """The calendar for one person, from what Insights keeps."""
    from .desk import ABSENCES, BOOKINGS

    s = ss.school()
    tz = ZoneInfo(s.timezone)
    student = bool(owner.get("student"))
    me = int(owner["user"]) if str(owner.get("user", "")).isdigit() else -1
    f = _settings(prefs, student)
    names, parts = f["names"], set(f["parts"])
    lo, hi = today - timedelta(days=BEHIND), today + timedelta(days=AHEAD)
    base = current_app.config["SETTINGS"].tool_base_url
    cal = Cal(f"{s.name} — {s.menu_label}" if s.name else s.menu_label)
    store = _store()

    if "tests" in parts and ss.feature_on("bookings"):
        rows = store.query(BOOKINGS, "student_id", "==", me) if student else store.query(BOOKINGS, "teacher_ids", "array-contains", me)
        for b in rows:
            day = _d(b.get("date", ""))
            if b.get("status") != "scheduled" or not day or not (lo <= day <= hi):
                continue
            blocks = b.get("blocks") or [60]
            what = (b.get("assessment") or {}).get("name") or "test"
            for n, at in enumerate([b.get("start") or "", b.get("second_start") or ""]):
                if not at or len(at) != 5:
                    continue
                h, m = int(at[:2]), int(at[3:])
                start = datetime(day.year, day.month, day.day, h, m, tzinfo=tz)
                mins = int(blocks[min(n, len(blocks) - 1)] or 60)
                part = " (second sitting)" if n else ""
                if student:
                    title = f"Accommodated test: {b.get('course_name', '')}{part}"
                    desc = f"{what}, with: {', '.join(b.get('accommodations') or [])}."
                elif names:
                    title = f"Accommodated test: {b.get('student_name', '')} ({b.get('course_name', '')}){part}"
                    desc = f"{b.get('student_name', '')} is taking {what} with: {', '.join(b.get('accommodations') or [])}."
                else:
                    title = f"Accommodated test ({b.get('course_name', '')}){part}"
                    desc = "Open Insights to see who is taking it and with what accommodations."
                cal.add(f"test-{b['id']}-{n}", title, start=start, end=start + timedelta(minutes=mins), description=desc,
                        url=f"{base}/requests")

    if "absences" in parts and ss.feature_on("absences"):
        rows = store.query(ABSENCES, "student_id", "==", me) if student else store.query(ABSENCES, "teacher_ids", "array-contains", me)
        for a in rows:
            first, last = _d(a.get("start", "")), _d(a.get("end", ""))
            if a.get("status") == "cancelled" or not first or not last or last < lo or first > hi:
                continue
            classes = sorted({c.get("name", "") for c in (a.get("courses") or {}).values()
                              if student or me in (c.get("teacher_ids") or [])} - {""})
            if student:
                title = "Planned absence"
            elif names:
                title = f"Away: {a.get('student_name', '')} ({', '.join(classes)})"
            else:
                title = f"A student away ({', '.join(classes)})" if classes else "A student away"
            cal.add(f"away-{a['id']}", title, day=first, last=last, description="Planned absence in Insights.",
                    url=f"{base}/requests")

    if "due" in parts:
        try:
            from .workload import COURSES

            for c in store.all(COURSES):
                if not (me in (c.get("students") or []) if student else me in (c.get("teacher_ids") or [])):
                    continue
                for it in c.get("items") or []:
                    day = _d(it.get("due", ""))
                    if day and lo <= day <= hi:
                        cal.add(f"due-{c.get('course_id')}-{it.get('id')}", f"Due: {it.get('name', '')} ({c.get('name', '')})",
                                day=day, description="A summative due, from the Test & project calendar.")
        except StoreError:
            pass

    if "school" in parts:
        for name, kind, a, b in s.year_marks:
            first, last = _d(a), _d(b)
            if first and last and last >= lo and first <= hi:
                cal.add(f"mark-{a}-{_hash(name)[:10]}", name, day=first, last=last)

    if "classes" in parts and owner.get("email"):
        from . import periods

        if periods.on():
            secs = periods._sections()
            for n in range(periods.AHEAD):
                day = today + timedelta(days=n)
                for m in periods.meetings_for(owner["email"], day, secs):
                    if not (m["start"] and m["end"]) or (student and m["teaching"]):
                        continue
                    sh, sm = int(m["start"][:2]), int(m["start"][3:])
                    eh, em = int(m["end"][:2]), int(m["end"][3:])
                    start = datetime(day.year, day.month, day.day, sh, sm, tzinfo=tz)
                    end = datetime(day.year, day.month, day.day, eh, em, tzinfo=tz)
                    cal.add(f"class-{m['section']}-{day:%Y%m%d}-{m['start'].replace(':', '')}", m["course"],
                            start=start, end=end, location=", ".join(x for x in (m["block"], m["room"]) if x))
    if "docket" in parts and not student:
        from docket import together

        try:
            for t in together.due_dates(str(me), str(owner.get("email") or "")):
                day = _d(t["due"])
                if day and lo <= day <= hi:
                    cal.add(f"docket-{t['key']}", f"{t['title']} ({t['key']})", day=day, url=t["url"],
                            description=f"Due in Docket{': ' + t['project'] if t['project'] else ''}.")
        except StoreError:
            pass
    return cal.text()


@bp.route("/feed/<token>.ics")
def calendar(token: str):
    if len(token) < 20:
        return Response("Not found\n", 404, mimetype="text/plain")
    try:
        owner = _store().get(FEEDS, _hash(token))
        prefs = (_store().get("people_prefs", str(owner.get("user"))) or {}) if owner else {}
    except StoreError:
        return Response("Try again later\n", 503, mimetype="text/plain", headers={"Retry-After": "300"})
    # The link must still be the person's current one (a new link or Turn off ends the old).
    if not owner or _key(prefs.get("feed") or {}) != _hash(token):
        return Response("This calendar link has been turned off.\n", 404, mimetype="text/plain")
    tz = ZoneInfo(ss.school().timezone)
    if not _active(owner, datetime.now(tz).date()):
        return Response(f"This calendar link is paused: its owner hasn't opened Insights in {ACTIVE_DAYS} days. "
                        "It starts again when they do.\n", 404, mimetype="text/plain")
    body = build(owner, prefs, datetime.now(tz).date())
    return Response(body, 200, mimetype="text/calendar", headers={
        "Cache-Control": "private, max-age=900", "Content-Disposition": 'inline; filename="insights.ics"',
        "X-Robots-Tag": "noindex"})
