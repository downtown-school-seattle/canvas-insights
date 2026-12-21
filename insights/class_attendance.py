"""Class attendance: each student's absences and tardies in each class, with
lines for each term (and any class) that flag students to their advisors and
the people who watch attendance.

Attendance comes from Blackbaud. Its API returns absences one day at a time
and not by class, so the school builds an **advanced list** in Blackbaud
(Reporting → Manage lists): one row per absence or tardy in a class, with the
student, the class (section), the date, the attendance or excuse type, and
the term. Insights reads it with the school's Blackbaud connection
(`GET /v1/lists/advanced/{id}`) and finds the columns by their names.

**When it's read.** The nightly job never gets Blackbaud's secrets, so the
list is read by the web app: when someone who uses this opens Insights and
the last read is more than a few hours old, or when they choose **Read
now**. Each read replaces what was kept.

**What's kept**, per student and class for this school year: the counts
(absences, excused absences, tardies), the most recent date, and when the
student first reached each line. Not the days themselves, the excuse types
or any comments: Blackbaud stays the record.

**The lines.** Each term has a watch line and an alert line (a number of
absences in one class), and any class can have its own (a lab that meets
every day). Excused absences count or not, and a number of tardies can count
as one absence. A student reaching a line in a class is flagged: on Home and
in the daily summary email of their advisor and of the people named for
Attendance alerts on the Settings page, and on their profile.

Who sees it: Insights admins and the people named for Attendance alerts see
every student and set it up; an advisor sees their advisees; a teacher sees
their own classes on a student's profile (when the list has the teacher's
email).
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone

from flask import Blueprint, current_app, jsonify, render_template, request, session

from . import settings_store as ss
from .records import Refusal, _cell, _key, _num, list_rows, lists_available, match
from .store import StoreError

bp = Blueprint("class_attendance", __name__)

CONFIG = ("app_meta", "class_attendance")
COLL = "class_attendance"
REFRESH_HOURS = 4      # read again on a visit when the last read is older than this
RECENT_DAYS = 14       # "lately": absences in the last two weeks
NEW_DAYS = 7           # a line reached this recently is news on Home and in the summary
KINDS = ("absent", "excused", "tardy", "ignore")
DEFAULTS = {
    "list": {"list_id": 0, "name": "", "columns": {}},
    "kinds": {},                 # attendance type as Blackbaud names it -> one of KINDS
    "rule": {"watch": 4, "alert": 6, "excused": True, "tardies": 3},
    "terms": {},                 # term name -> {"watch", "alert"}
    "courses": {},               # class name -> {"watch", "alert"}
}
COLUMNS = {
    # what -> words that name it (lowercase letters only), most specific first
    "email": ("email", "emailaddress", "studentemail", "studentemailaddress"),
    "name": ("studentname", "name", "fullname", "lastnamefirstname", "student"),
    "first": ("firstname", "preferredname", "nickname"),
    "last": ("lastname", "surname"),
    "course": ("groupname", "sectionname", "coursetitle", "coursename", "course", "class", "group", "section", "offering"),
    "date": ("date", "calendardate", "attendancedate", "absencedate", "day", "meetingdate"),
    "kind": ("attendancetype", "excusetype", "excusedescription", "excuse", "attendance", "type", "status", "code"),
    "category": ("excusecategory", "category", "excused"),
    "term": ("term", "termname", "duration", "markingperiod", "session"),
    "teacher": ("teacheremail", "facultyemail", "sectionteacheremail", "teacheremailaddress"),
}
NOT_STUDENT = ("teacher", "faculty", "advisor", "parent", "guardian", "created", "user")


class _Busy(Exception):
    pass


def _store():
    return current_app.extensions["request_store"]


def _now() -> datetime:
    clock = current_app.extensions.get("clock")
    return clock() if clock else datetime.now(timezone.utc)


def _iso(d: datetime) -> str:
    return d.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _today() -> date:
    from zoneinfo import ZoneInfo

    return _now().astimezone(ZoneInfo(ss.school().timezone)).date()


def _parse(v) -> datetime | None:
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        return None


# --- Who ----------------------------------------------------------------------------------


def _launched() -> bool:
    return bool(session.get("user") and session.get("desk")) and not session.get("student")


def can_manage() -> bool:
    """Every student, and the setup: admins and the people named for Attendance alerts."""
    if not _launched():
        return False
    me = ss.my_id()
    return ss.is_admin() or (me > 0 and me in ss.editor_ids("attendance"))


def _my_advisees() -> set[int]:
    from .planner import my_advisees

    return my_advisees(ss.my_id()) if ss.my_id() else set()


def can_use() -> bool:
    """The page: managers, and advisors once the list is set up."""
    if not _launched():
        return False
    if can_manage():
        return True
    try:
        return bool(config()["list"]["list_id"]) and bool(_my_advisees())
    except StoreError:
        return False


# --- Settings -----------------------------------------------------------------------------


def config() -> dict:
    doc = _store().get(*CONFIG) or {}
    out = {k: ({**v, **(doc.get(k) or {})} if isinstance(v, dict) else doc.get(k, v)) for k, v in DEFAULTS.items()}
    out["last_read"] = doc.get("last_read") or {}
    out["seen"] = doc.get("seen") or {"terms": [], "courses": [], "kinds": []}
    return out


def _save(changes: dict) -> None:
    if _store().get(*CONFIG) is None:
        _store().put(*CONFIG, {})
    _store().update(*CONFIG, lambda d: {**d, **changes})


def detect(names: list[str], chosen: dict | None = None) -> dict:
    """Which column holds what, from the column names (and any chosen by hand)."""
    chosen = chosen or {}
    keys = {n: _key(n) for n in names}
    out: dict[str, str] = {}
    for what in ("teacher", *[w for w in COLUMNS if w != "teacher"]):
        if chosen.get(what) in names:
            out[what] = chosen[what]
            continue
        taken = set(out.values())

        def ok(n):
            if n in taken:
                return False
            if what in ("email", "name", "first", "last") and any(x in keys[n] for x in NOT_STUDENT):
                return False
            if what == "teacher":
                return "email" in keys[n] and ("teacher" in keys[n] or "faculty" in keys[n])
            return not (what == "date" and ("created" in keys[n] or "birth" in keys[n] or "modified" in keys[n]))

        hit = next((n for w in COLUMNS[what] for n in names if keys[n] == w and ok(n)), None)
        if hit is None and what not in ("name",):
            hit = next((n for w in COLUMNS[what] for n in names if w in keys[n] and ok(n)), None)
        if hit:
            out[what] = hit
    return out


def guess_kind(value: str) -> str:
    """What an attendance type means, from its name; the school can change it."""
    v = _key(value)
    if not v:
        return "absent"
    if "tard" in v or "late" in v:
        return "tardy"
    if any(x in v for x in ("present", "notreported", "schoolactivity", "schoolbusiness", "schoolsponsored", "fieldtrip",
                            "athletic", "virtual", "remote", "online", "canceled", "cancelled", "didnotmeet")):
        return "ignore"
    if "unexcus" in v:
        return "absent"
    if any(x in v for x in ("excus", "medical", "illness", "ill", "sick", "religious", "family", "bereavement", "college",
                            "doctor", "appointment", "planned")):
        return "excused"
    return "absent"


def _kind(row: dict, cols: dict, kinds: dict) -> str:
    value = _cell(row, cols, "kind")
    k = kinds.get(value) or guess_kind(value)
    if k in ("absent", "excused") and cols.get("category"):
        cat = _key(_cell(row, cols, "category"))
        if "unexcus" in cat or cat in ("false", "no", "n", "0"):
            k = "absent"
        elif "excus" in cat or cat in ("true", "yes", "y", "1"):
            k = "excused"
    return k


def full_year(term: str) -> bool:
    t = _key(term)
    return "year" in t or t.startswith("full") or t == "fy"


def rule_for(cfg: dict, course: str, term: str) -> dict:
    """The lines for one class: its own, else its term's, else the school's."""
    base = cfg["rule"]
    own = cfg["courses"].get(course) or cfg["terms"].get(term) or {}
    return {"watch": int(own.get("watch", base["watch"]) or 0), "alert": int(own.get("alert", base["alert"]) or 0),
            "own": "course" if course in cfg["courses"] else ("term" if term in cfg["terms"] else "")}


def level_of(count: int, rule: dict) -> str:
    if rule["alert"] and count >= rule["alert"]:
        return "alert"
    if rule["watch"] and count >= rule["watch"]:
        return "watch"
    return ""


def counted(c: dict, cfg: dict) -> int:
    r = cfg["rule"]
    per = int(r.get("tardies") or 0)
    return c["absent"] + (c["excused"] if r.get("excused") else 0) + (c["tardy"] // per if per > 0 else 0)


# --- Reading Blackbaud's list -----------------------------------------------------------------


def summarize(rows: list[dict], cols: dict, cfg: dict, year_start: date, today: date) -> list[dict]:
    """One student's rows, as one entry per class: counts, the line, and the
    latest date. Rows outside this school year are left out; the same day
    and type twice in one class counts once."""
    classes: dict[tuple[str, str], dict] = {}
    seen: set[tuple] = set()
    recent_from = today - timedelta(days=RECENT_DAYS)
    for row in rows:
        k = _kind(row, cols, cfg["kinds"])
        if k == "ignore":
            continue
        raw = _cell(row, cols, "date")
        d = None
        if raw:
            try:
                d = date.fromisoformat(raw[:10])
            except ValueError:
                try:
                    d = datetime.strptime(raw.split()[0], "%m/%d/%Y").date()
                except ValueError:
                    d = None
            if d and not (year_start <= d <= today):
                continue
        course = _cell(row, cols, "course") or "Unnamed class"
        term = _cell(row, cols, "term")
        mark = (course, term, str(d or raw), k)
        if d and mark in seen:
            continue
        seen.add(mark)
        c = classes.setdefault((course, term), {"course": course, "term": term, "absent": 0, "excused": 0, "tardy": 0,
                                                "recent": 0, "last": "", "teachers": []})
        c[k] += 1
        if d and k != "tardy" and d >= recent_from and (k == "absent" or cfg["rule"].get("excused")):
            c["recent"] += 1
        if d and str(d) > c["last"]:
            c["last"] = str(d)
        t = _cell(row, cols, "teacher").lower()
        if t and t not in c["teachers"]:
            c["teachers"].append(t)
    out = []
    for c in classes.values():
        rule = rule_for(cfg, c["course"], c["term"])
        n = counted(c, cfg)
        out.append({**c, "count": n, "watch": rule["watch"], "alert": rule["alert"], "level": level_of(n, rule),
                    "key": _key(c["course"])[:60] + ":" + _key(c["term"])[:20]})
    return sorted(out, key=lambda c: ({"alert": 0, "watch": 1}.get(c["level"], 2), -c["count"], c["course"].lower()))


def read(by: str = "", force: bool = True) -> dict:
    """Read the list and replace what's kept. Returns what changed."""
    from .planner import year_of
    from .records import _students

    cfg = config()
    if not cfg["list"]["list_id"]:
        raise Refusal(409, "Choose the Blackbaud attendance list first (Setup).")
    now = _now()

    def claim(d):
        last = _parse((d.get("reading") or {}).get("at"))
        if last and (now - last).total_seconds() < 300:
            raise _Busy()
        if not force:
            done = _parse((d.get("last_read") or {}).get("at"))
            if done and (now - done).total_seconds() < REFRESH_HOURS * 3600:
                raise _Busy()
        return {**d, "reading": {"at": _iso(now), "by": by}}

    if _store().get(*CONFIG) is None:
        _store().put(*CONFIG, {})
    try:
        _store().update(*CONFIG, claim)
    except _Busy:
        return {"skipped": True, **cfg["last_read"]}
    try:
        rows = list_rows(cfg["list"]["list_id"])
        names = sorted({k for r in rows[:200] for k in r})
        cols = detect(names, cfg["list"]["columns"])
        if not cols.get("course") or not (cols.get("email") or cols.get("name") or cols.get("last")):
            raise Refusal(409, "The list needs the student's email (or name) and the class. Check its columns on Setup.")
        today = _today()
        y = year_of(today)
        start = date(y, ss.school().year_start_month, 1)
        students = {int(s["student_id"]): s for s in _students() if s.get("student_id")}
        by_student, lost = match(rows, cols, list(students.values()))
        seen = {"terms": sorted({_cell(r, cols, "term") for r in rows if _cell(r, cols, "term")})[:40],
                "courses": sorted({_cell(r, cols, "course") for r in rows if _cell(r, cols, "course")})[:400],
                "kinds": sorted({_cell(r, cols, "kind") for r in rows})[:60]}
        new_flags, kept = 0, set()
        stamp = _iso(now)
        for sid, srows in by_student.items():
            classes = summarize(srows, cols, cfg, start, today)
            old = _store().get(COLL, str(sid)) or {}
            flags_old = old.get("flags") or {}
            flags = {}
            for c in classes:
                if not c["level"]:
                    continue
                before = flags_old.get(c["key"]) or {}
                if before.get("level") == c["level"] or (before.get("level") == "alert" and c["level"] == "watch"):
                    # Already flagged at this line (or higher): keep when it was reached.
                    flags[c["key"]] = before if before.get("level") == c["level"] else {"level": "watch", "at": before.get("at", stamp)}
                else:
                    flags[c["key"]] = {"level": c["level"], "at": stamp}
                    new_flags += 1
            s = students.get(sid) or {}
            if not s.get("class_of") and s.get("email"):
                from .desk import _class_year

                s = {**s, "class_of": _class_year(s["email"])}
            level = "alert" if any(c["level"] == "alert" for c in classes) else ("watch" if any(c["level"] for c in classes) else "")
            _store().put(COLL, str(sid), {
                "student_id": sid, "name": s.get("name", ""), "email": s.get("email", ""), "class_of": s.get("class_of"),
                "year": y, "classes": classes, "level": level, "flags": flags,
                "absences": sum(c["absent"] + c["excused"] for c in classes), "tardies": sum(c["tardy"] for c in classes),
                "recent": sum(c["recent"] for c in classes), "read_at": stamp,
                "teachers": sorted({t for c in classes for t in c["teachers"]})})
            kept.add(str(sid))
        for d in _store().all(COLL):
            if str(d.get("student_id", d.get("id"))) not in kept:
                _store().delete(COLL, str(d.get("student_id", d.get("id"))))
        last = {"at": stamp, "by": by, "rows": len(rows), "students": len(kept), "unmatched": lost, "new": new_flags}
        _save({"last_read": last, "seen": seen, "reading": {}})
        return last
    except Exception:
        _save({"reading": {}})
        raise


def refresh_if_stale(by: str = "") -> dict | None:
    """Read when the last read is older than REFRESH_HOURS (a visit's worth)."""
    try:
        cfg = config()
        if not cfg["list"]["list_id"]:
            return None
        from .records import _bb_ready

        if not _bb_ready():
            return None
        done = _parse(cfg["last_read"].get("at"))
        if done and (_now() - done).total_seconds() < REFRESH_HOURS * 3600:
            return None
        return read(by, force=False)
    except Exception as e:  # noqa: BLE001 - a visit never fails because of this
        current_app.logger.warning("class attendance: couldn't read the list: %s", e)
        return None


# --- What's flagged -----------------------------------------------------------------------------


def _fresh(flag: dict, now: datetime) -> bool:
    at = _parse(flag.get("at"))
    return bool(at and (now - at).days < NEW_DAYS)


def flagged_lines(doc: dict, now: datetime, only_new: bool = True) -> list[dict]:
    """The classes where this student reached a line (lately, by default)."""
    out = []
    for c in doc.get("classes") or []:
        f = (doc.get("flags") or {}).get(c.get("key")) or {}
        if c.get("level") and f and (not only_new or _fresh(f, now)):
            out.append({**c, "since": f.get("at", "")})
    return out


def describe(c: dict) -> str:
    line = c["alert"] if c["level"] == "alert" else c["watch"]
    what = "alert" if c["level"] == "alert" else "watch"
    parts = [f"{c['absent'] + c['excused']} absence{'s' if c['absent'] + c['excused'] != 1 else ''}"]
    if c["tardy"]:
        parts.append(f"{c['tardy']} tard{'ies' if c['tardy'] != 1 else 'y'}")
    return f"{c['course']}" + (f" ({c['term']})" if c["term"] else "") + f": {', '.join(parts)}, at the {what} line ({line})"


def home_items() -> list[dict]:
    if not _launched():
        return []
    try:
        cfg = config()
    except StoreError:
        return []
    if not cfg["list"]["list_id"]:
        return []
    now = _now()
    manage = can_manage()
    mine = _my_advisees()
    if not manage and not mine:
        return []
    items, others = [], 0
    for d in _store().all(COLL):
        sid = int(d.get("student_id") or 0)
        lines = flagged_lines(d, now)
        if not lines:
            continue
        if sid in mine:
            top = lines[0]
            items.append({"area": "attendance", "kind": "advisor", "href": f"/students#{sid}",
                          "title": f"{d.get('name', 'An advisee')}: attendance in {top['course']}",
                          "detail": "; ".join(describe(c) for c in lines[:3]), "urgent": any(c["level"] == "alert" for c in lines)})
        elif manage:
            others += 1
    if others:
        items.append({"area": "attendance", "kind": "staff", "href": "/attendance",
                      "title": f"{others} student{'s' if others != 1 else ''} reached an attendance line this week",
                      "detail": "In at least one class. See who, and their counts.", "urgent": False})
    return items


def summary_lines(store, now: datetime) -> dict[int, list[dict]]:
    """For the nightly summary (no request, no Blackbaud): what each advisor
    and each person named for Attendance alerts should hear about."""
    out: dict[int, list[dict]] = {}
    cfg = store.get(*CONFIG) or {}
    if not (cfg.get("list") or {}).get("list_id"):
        return out
    try:
        watchers = ss.editor_ids("attendance")
    except RuntimeError:
        watchers = set()
    advisors = (store.get("planner_meta", "advisees") or {}).get("map") or {}
    for d in store.all(COLL):
        sid = str(d.get("student_id") or d.get("id"))
        for c in flagged_lines(d, now):
            item = {"key": f"attend:{sid}:{c['key']}:{c['level']}", "area": "attendance", "due": None,
                    "line": f"{d.get('name', '')}, {describe(c)}"}
            adv = advisors.get(sid) or []
            ids = {int(a["id"]) for a in ([adv] if isinstance(adv, dict) else adv) if a.get("id")}
            for tid in ids | set(watchers):
                out.setdefault(tid, []).append(item)
    return out


def profile_section(sid: int, me: int, my_email: str, advisor: bool) -> dict | None:
    """The Attendance section of a student's profile, or None."""
    cfg = config()
    if not cfg["list"]["list_id"]:
        return None
    manage = can_manage()
    doc = _store().get(COLL, str(sid)) or {}
    classes = doc.get("classes") or []
    if not (manage or advisor):
        classes = [c for c in classes if my_email and my_email.lower() in (c.get("teachers") or [])]
        if not classes:
            return None
    now = _now()
    rows = []
    for c in classes:
        n = c["absent"] + c["excused"]
        detail = [f"{n} absence{'s' if n != 1 else ''}" + (f" ({c['excused']} excused)" if c["excused"] else "")]
        if c["tardy"]:
            detail.append(f"{c['tardy']} tard{'ies' if c['tardy'] != 1 else 'y'}")
        if c.get("recent"):
            detail.append(f"{c['recent']} in the last two weeks")
        nxt = c["alert"] - c["count"] if c["level"] != "alert" and c["alert"] else 0
        state = {"alert": f"at the alert line ({c['alert']})", "watch": f"at the watch line ({c['watch']})"}.get(c["level"], "")
        if not state and nxt == 1:
            state = "1 from the alert line"
        rows.append({"text": c["course"] + (f" ({c['term']})" if c["term"] else ""), "detail": " · ".join(detail),
                     "state": state, "hot": c["level"] == "alert", "when": c.get("last", ""), "href": "/attendance#student/" + str(sid)
                     if (manage or advisor) else ""})
    read_at = cfg["last_read"].get("at", "")
    return {"key": "attendance", "title": "Class attendance", "href": "/attendance" if (manage or advisor) else "",
            "rows": rows, "empty": "No absences or tardies in Blackbaud's list this year.",
            "note": _read_note(read_at)}


def _read_note(at: str) -> str:
    """When Blackbaud's list was last read, in the school's time: 'Read from Blackbaud today at 7:05 AM'."""
    if not at:
        return ""
    try:
        from zoneinfo import ZoneInfo
        tz = ZoneInfo(ss.school().timezone)
        when = datetime.fromisoformat(at.replace("Z", "+00:00")).astimezone(tz)
    except ValueError:
        return ""
    today = _now().astimezone(tz).date()
    day = "today" if when.date() == today else "yesterday" if when.date() == today - timedelta(days=1) else f"on {when:%b} {when.day}"
    return f"Read from Blackbaud {day} at {when:%-I:%M %p}"


# --- Pages and API ---------------------------------------------------------------------------


def _guard(fn):
    def wrapper(*args, **kwargs):
        from .blackbaud import BlackbaudError
        from .desk import _csrf_ok

        if not _launched():
            return jsonify({"error": "forbidden", "message": "Open Insights from Canvas first."}), 403
        if request.method != "GET" and not _csrf_ok():
            return jsonify({"error": "csrf", "message": "Reload the page and try again."}), 400
        if not can_use():
            return jsonify({"error": "forbidden", "message": "Class attendance is for advisors, the people named for Attendance alerts, and Insights admins."}), 403
        try:
            return fn(*args, **kwargs)
        except Refusal as e:
            return jsonify({"error": "refused", "message": e.message}), e.status
        except BlackbaudError as e:
            return jsonify({"error": "blackbaud", "message": "Blackbaud didn't answer as expected: " + str(e)
                            + ". The list needs the connected Blackbaud account to have access to it."}), 502
        except StoreError as e:
            current_app.logger.error("class attendance: %s", e)
            return jsonify({"error": "store", "message": "Couldn't save or read just now. Try again in a minute."}), 503

    wrapper.__name__ = fn.__name__
    return wrapper


def _manager_only():
    if not can_manage():
        raise Refusal(403, "Only Insights admins and the people named for Attendance alerts can change this.")


@bp.route("/attendance")
def page():
    if not (session.get("user") and session.get("desk")):
        return render_template("message.html", title="Open Insights from Canvas",
                               message="Open Insights from the left-hand menu in Canvas."), 401
    if not can_use():
        return render_template("message.html", title="Class attendance",
                               message="Class attendance is for advisors, the people named for Attendance alerts, and Insights admins."), 403
    from .desk import csrf_token

    from . import spa

    return spa.page("attendance", "Class attendance") or render_template("class_attendance.html", school_name=ss.school().name, csrf=csrf_token())


def _public(cfg: dict) -> dict:
    out = {k: cfg[k] for k in ("list", "kinds", "rule", "terms", "courses", "last_read", "seen")}
    out["guesses"] = {v: guess_kind(v) for v in cfg["seen"].get("kinds") or []}
    return out


@bp.route("/api/class-attendance")
@_guard
def overview():
    from .planner import advisor_of
    from .records import _bb_ready

    cfg = config()
    manage = can_manage()
    mine = _my_advisees()
    now = _now()
    students = []
    for d in _store().all(COLL):
        sid = int(d.get("student_id") or 0)
        if not manage and sid not in mine:
            continue
        adv = advisor_of(sid) or {}
        students.append({"id": sid, "name": d.get("name", ""), "class_of": d.get("class_of"), "advisor": adv.get("name", ""),
                         "mine": sid in mine, "level": d.get("level", ""), "absences": d.get("absences", 0),
                         "tardies": d.get("tardies", 0), "recent": d.get("recent", 0), "classes": d.get("classes") or [],
                         "new": bool(flagged_lines(d, now))})
    students.sort(key=lambda s: ({"alert": 0, "watch": 1}.get(s["level"], 2), -s["absences"], s["name"].lower()))
    return jsonify({"config": _public(cfg) if manage else {"rule": cfg["rule"], "last_read": cfg["last_read"],
                                                            "list": {"list_id": cfg["list"]["list_id"]}},
                    "manage": manage, "blackbaud": _bb_ready(), "students": students, "kinds": KINDS,
                    "refresh_hours": REFRESH_HOURS})


@bp.route("/api/class-attendance/refresh", methods=["POST"])
@_guard
def refresh():
    """On a visit: reads the list if the last read is stale."""
    out = refresh_if_stale((session.get("user") or {}).get("name", ""))
    return jsonify({"read": bool(out and not out.get("skipped")), **(out or {})})


@bp.route("/api/class-attendance/read", methods=["POST"])
@_guard
def read_now():
    from .records import _bb_ready

    if not _bb_ready():
        raise Refusal(409, "Connect Blackbaud first (Blackbaud → Setup).")
    return jsonify(read((session.get("user") or {}).get("name", "")))


@bp.route("/api/class-attendance/lists")
@_guard
def blackbaud_lists():
    _manager_only()
    from .records import _bb_ready

    if not _bb_ready():
        raise Refusal(409, "Connect Blackbaud first (Blackbaud → Setup).")
    return jsonify({"lists": lists_available()})


@bp.route("/api/class-attendance/lists/<int:list_id>/columns")
@_guard
def list_columns(list_id):
    _manager_only()
    rows = list_rows(list_id)[:500]
    names = sorted({k for r in rows for k in r})
    found = detect(names)
    kinds = sorted({_cell(r, found, "kind") for r in rows}) if found.get("kind") else []
    return jsonify({"columns": names, "found": found, "rows": len(rows),
                    "kinds": [{"value": k, "guess": guess_kind(k)} for k in kinds][:60]})


def _count(v, what: str) -> int:
    n = _num(v)
    if n is None or not 0 <= n <= 200 or n != int(n):
        raise Refusal(400, f"The {what} should be a whole number from 0 to 200.")
    return int(n)


def _lines(raw: dict, what: str) -> dict:
    out = {}
    for name, r in list((raw or {}).items())[:400]:
        name = str(name).strip()[:160]
        if not name or not isinstance(r, dict):
            continue
        w, a = _count(r.get("watch"), "watch line"), _count(r.get("alert"), "alert line")
        if a and w and w > a:
            raise Refusal(400, f"For {name}, the watch line is above the alert line.")
        out[name] = {"watch": w, "alert": a}
    return out


@bp.route("/api/class-attendance/config", methods=["POST"])
@_guard
def save_config():
    _manager_only()
    body = request.get_json(silent=True) or {}
    changes = {}
    if "list" in body:
        b = body["list"] or {}
        try:
            lid = int(b.get("list_id") or 0)
        except (TypeError, ValueError):
            raise Refusal(400, "Choose a list.")
        cols = {k: str(v)[:120] for k, v in (b.get("columns") or {}).items() if k in COLUMNS and v}
        changes["list"] = {"list_id": lid, "name": str(b.get("name") or "")[:160], "columns": cols}
    if "kinds" in body:
        kinds = {}
        for k, v in list((body["kinds"] or {}).items())[:80]:
            if v not in KINDS:
                raise Refusal(400, "Each attendance type is an absence, an excused absence, a tardy, or not counted.")
            kinds[str(k)[:120]] = v
        changes["kinds"] = kinds
    if "rule" in body:
        r = body["rule"] or {}
        rule = {"watch": _count(r.get("watch"), "watch line"), "alert": _count(r.get("alert"), "alert line"),
                "excused": bool(r.get("excused")), "tardies": _count(r.get("tardies", 0), "number of tardies")}
        if rule["watch"] and rule["alert"] and rule["watch"] > rule["alert"]:
            raise Refusal(400, "The watch line is above the alert line.")
        changes["rule"] = rule
    if "terms" in body:
        changes["terms"] = _lines(body["terms"], "term")
    if "courses" in body:
        changes["courses"] = _lines(body["courses"], "class")
    if changes:
        _save(changes)
        ss.record("admins", "Class attendance settings changed")
        # The lines may have moved: count again from what's kept, without Blackbaud.
        recount()
    return jsonify({"config": _public(config())})


def recount() -> int:
    """Apply changed lines to what's kept (no new read). New lines reached are flagged."""
    cfg = config()
    stamp = _iso(_now())
    n = 0
    for d in _store().all(COLL):
        classes = []
        flags = dict(d.get("flags") or {})
        for c in d.get("classes") or []:
            rule = rule_for(cfg, c["course"], c["term"])
            cnt = counted(c, cfg)
            lvl = level_of(cnt, rule)
            classes.append({**c, "count": cnt, "watch": rule["watch"], "alert": rule["alert"], "level": lvl})
            before = flags.get(c["key"]) or {}
            if not lvl:
                flags.pop(c["key"], None)
            elif before.get("level") != lvl:
                flags[c["key"]] = {"level": lvl, "at": before.get("at", stamp) if before.get("level") == "alert" else stamp}
        level = "alert" if any(c["level"] == "alert" for c in classes) else ("watch" if any(c["level"] for c in classes) else "")
        _store().put(COLL, str(d.get("student_id") or d["id"]), {**d, "classes": classes, "flags": flags, "level": level})
        n += 1
    return n
