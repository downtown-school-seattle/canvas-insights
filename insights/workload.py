"""Test & project calendar: the major work due each school day, and the
days a student has too much of it.

"Major" is what Insights already calls summative: a "(S)" title, or the
school's summative pattern on the title or the assignment group (the same
rule as the course view's Summative tag). Published assignments with a due
date, from a week ago to eight weeks ahead.

Reading every course needs an account-wide Canvas sign-in, and the nightly
job has none, so the calendar is a **snapshot**: read by an Insights admin or
a Canvas tools person (with their own sign-in) when they open it or Home and
the last read is more than 12 hours old, or with **Read Canvas now**.
Everyone on staff sees it:

* **The school** by class year: each day's major items, and how many
  students have more than the school's line (3 by default) due that day.
* **Your students** (a teacher's own courses): their days, and the students
  with a heavy day; with names only for a teacher's own students.
* **Try a date**: before setting a due date, how many of a course's students
  already have major work due that day, and who would pass the line.

Kept (`workload_courses`, one per course, and `app_meta/workload`): each
course's name, teachers, student IDs, and its major assignments' names and
due dates. No submissions or grades.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from flask import Blueprint, current_app, jsonify, render_template, request, session

from . import settings_store as ss
from .canvas import CanvasClient, CanvasError
from .canvas_tools import Refusal, _client, _guard, _me, _now, _store
from .canvas_tools import can_use as can_read_account
from .store import StoreError

bp = Blueprint("workload", __name__)

META = ("app_meta", "workload")
COURSES = "workload_courses"
STALE_HOURS = 12
BEHIND, AHEAD = 7, 56
DEFAULT_LIMIT = 3


def _tz() -> ZoneInfo:
    return ZoneInfo(ss.school().timezone)


def _today() -> date:
    return datetime.now(_tz()).date()


def meta() -> dict:
    return {"limit": DEFAULT_LIMIT, "read_at": "", "by": "", "courses": 0, **(_store().get(*META) or {})}


def _staff() -> bool:
    return bool(session.get("user") and session.get("desk")) and not session.get("student")


# --- Reading Canvas -----------------------------------------------------------------------


def read_course(client: CanvasClient, c: dict, today: date, settings) -> dict:
    from .analytics import assignment_kind
    from .curriculum import KIND_PREFIX
    from .sources import parse_time

    groups = {g["id"]: g.get("name", "") for g in client.get_all(f"/courses/{c['id']}/assignment_groups")}
    items = []
    for a in client.get_all(f"/courses/{c['id']}/assignments", {"order_by": "due_at"}):
        if not a.get("published", True) or not a.get("due_at"):
            continue
        name = a.get("name") or ""
        if assignment_kind(name, groups.get(a.get("assignment_group_id"), ""), settings) != "S":
            continue
        due = parse_time(a["due_at"]).astimezone(_tz()).date()
        if today - timedelta(days=BEHIND) <= due <= today + timedelta(days=AHEAD):
            items.append({"id": a["id"], "name": KIND_PREFIX.sub("", name).strip() or name, "due": str(due),
                          "group": groups.get(a.get("assignment_group_id"), "")})
    students = sorted({int(e["user_id"]) for e in client.get_all(f"/courses/{c['id']}/enrollments", {
        "type[]": ["StudentEnrollment"], "state[]": ["active"], "per_page": 100}) if e.get("user_id")})
    return {"course_id": c["id"], "name": c["name"], "code": c.get("code", ""), "teacher_ids": c.get("teacher_ids") or [],
            "teachers": c.get("teachers") or [], "students": students, "items": items}


def read_all(by: str) -> dict:
    from .curriculum import _all_courses, current_year
    from .rollover import _each
    from .settings_store import school

    client = _client()
    today = _today()
    courses = _all_courses(client, current_year())
    settings = school()

    def one(c):
        try:
            return read_course(client, c, today, settings)
        except CanvasError:
            return None

    got = [r for r in _each(one, courses) if r]
    try:  # the year ribbon's terms, while Insights is reading as someone who can see them
        from .rosters import canvas_terms

        canvas_terms(client)
    except Exception:  # noqa: BLE001 - the ribbon can do without terms
        pass
    keep = {str(r["course_id"]) for r in got}
    for r in got:
        _store().put(COURSES, str(r["course_id"]), r)
    for d in _store().all(COURSES):
        if str(d.get("course_id")) not in keep:
            _store().delete(COURSES, str(d.get("course_id")))
    names = _student_names()
    m = {**meta(), "read_at": _now(), "by": by, "courses": len(got), "unread": len(courses) - len(got),
         "names_at": names.get("_at", "")}
    _store().put(*META, m)
    return m


def _student_names() -> dict:
    """Students' names and class years, from what Insights already keeps."""
    out = {}
    try:
        for d in _store().all("planner_students"):
            sid = d.get("student_id") or d.get("id")
            if str(sid).isdigit():
                year = d.get("class_of")
                if not year and d.get("email"):
                    from .desk import _class_year

                    year = _class_year(d["email"])
                out[int(sid)] = {"name": d.get("name", ""), "class_of": year}
    except StoreError:
        pass
    return out


def stale() -> bool:
    try:
        at = meta().get("read_at") or ""
        if not at:
            return True
        then = datetime.fromisoformat(at.replace("Z", "+00:00"))
        return (datetime.now(timezone.utc) - then).total_seconds() > STALE_HOURS * 3600
    except (StoreError, ValueError):
        return False


# --- The calendar ------------------------------------------------------------------------------


def _school_days(start: date, days: int) -> list[date]:
    out, d = [], start
    while len(out) < days:
        if d.weekday() < 5:
            out.append(d)
        d += timedelta(days=1)
    return out


def build(me: int, start: date, weeks: int = 4) -> dict:
    """Days × class years, with each day's items and heavy students."""
    m = meta()
    limit = int(m.get("limit") or DEFAULT_LIMIT)
    courses = _store().all(COURSES)
    names = _student_names()
    mine_courses = [c for c in courses if me in (c.get("teacher_ids") or [])]
    my_students = {s for c in mine_courses for s in c.get("students") or []}
    days = [str(d) for d in _school_days(start, weeks * 5)]
    dayset = set(days)
    per_student: dict[int, dict[str, list]] = defaultdict(lambda: defaultdict(list))
    items_by_day: dict[str, list] = defaultdict(list)
    for c in courses:
        for it in c.get("items") or []:
            if it["due"] not in dayset:
                continue
            entry = {"course": c["name"], "course_id": c["course_id"], "name": it["name"], "mine": c in mine_courses}
            items_by_day[it["due"]].append(entry)
            for s in c.get("students") or []:
                per_student[s][it["due"]].append(entry)

    def year_of(sid):
        return (names.get(sid) or {}).get("class_of") or ""

    years = sorted({year_of(s) for c in courses for s in c.get("students") or [] if year_of(s)})
    grid = {}
    for d in days:
        row = {"items": items_by_day.get(d, []), "years": {}, "mine": {"heavy": [], "busy": 0}}
        for y in years + [""]:
            row["years"][str(y)] = {"heavy": 0, "busy": 0}
        for s, by_day in per_student.items():
            n = len(by_day.get(d, []))
            if not n:
                continue
            y = str(year_of(s))
            bucket = row["years"].setdefault(y, {"heavy": 0, "busy": 0})
            bucket["busy"] += 1
            if n >= limit:
                bucket["heavy"] += 1
            if s in my_students:
                row["mine"]["busy"] += 1
                if n >= limit:
                    row["mine"]["heavy"].append({"name": (names.get(s) or {}).get("name") or f"Student {s}", "count": n,
                                                 "items": [f"{e['course']}: {e['name']}" for e in by_day[d]]})
        grid[d] = row
    return {"days": days, "years": [str(y) for y in years], "grid": grid, "limit": limit,
            "mine": [{"id": c["course_id"], "name": c["name"], "students": len(c.get("students") or [])} for c in mine_courses],
            "read_at": m.get("read_at", ""), "by": m.get("by", ""), "courses": m.get("courses", 0)}


def try_date(course_id: int, day: str, me: int, manage: bool) -> dict:
    m = meta()
    limit = int(m.get("limit") or DEFAULT_LIMIT)
    c = _store().get(COURSES, str(course_id))
    if not c:
        raise Refusal(404, "That course isn't in the calendar yet.")
    if me not in (c.get("teacher_ids") or []) and not manage:
        raise Refusal(403, "Try dates for your own courses.")
    names = _student_names()
    load: dict[int, list] = defaultdict(list)
    for other in _store().all(COURSES):
        if other["course_id"] == course_id:
            continue
        for it in other.get("items") or []:
            if it["due"] == day:
                for s in other.get("students") or []:
                    load[s].append(f"{other['name']}: {it['name']}")
    students = c.get("students") or []
    already = [s for s in students if load.get(s)]
    over = [{"name": (names.get(s) or {}).get("name") or f"Student {s}", "items": load[s]}
            for s in students if len(load.get(s, [])) + 1 >= limit]
    return {"course": c["name"], "day": day, "students": len(students), "already": len(already), "over": over,
            "limit": limit, "own": [it["name"] for it in c.get("items") or [] if it["due"] == day]}


# --- Pages and API ----------------------------------------------------------------------------------


@bp.route("/calendar")
def page():
    if not (session.get("user") and session.get("desk")):
        return render_template("message.html", title="Open Insights from Canvas",
                               message="Open Insights from the left-hand menu in Canvas."), 401
    if not _staff():
        return render_template("message.html", title="Test & project calendar", message="The calendar is for staff."), 403
    from .desk import csrf_token

    from . import spa

    return spa.page("workload", "Test & project calendar") or render_template("workload.html", school_name=ss.school().name, csrf=csrf_token())


@bp.route("/api/workload")
@_guard(staff_ok=True)
def overview():
    raw = request.args.get("start") or ""
    try:
        t = _today()
        if t.weekday() >= 5:  # a weekend: the coming week
            t += timedelta(days=7 - t.weekday())
        start = date.fromisoformat(raw) if raw else t - timedelta(days=t.weekday())
    except ValueError:
        raise Refusal(400, "Choose a week.")
    out = build(_me()["id"], start)
    out.update(can_read=can_read_account(), stale=stale(), manage=can_read_account())
    return jsonify(out)


@bp.route("/api/workload/read", methods=["POST"])
@_guard()
def read_now():
    body = request.get_json(silent=True) or {}
    if body.get("if_stale") and not stale():
        return jsonify({"read": False})
    return jsonify({"read": True, **read_all(_me()["name"])})


@bp.route("/api/workload/try")
@_guard(staff_ok=True)
def try_it():
    try:
        cid = int(request.args.get("course") or 0)
        day = str(date.fromisoformat(request.args.get("day") or ""))
    except ValueError:
        raise Refusal(400, "Choose a course and a date.")
    return jsonify(try_date(cid, day, _me()["id"], can_read_account()))


@bp.route("/api/workload/settings", methods=["POST"])
@_guard()
def save_settings():
    body = request.get_json(silent=True) or {}
    try:
        limit = int(body.get("limit") or 0)
    except (TypeError, ValueError):
        limit = 0
    if not 2 <= limit <= 10:
        raise Refusal(400, "The line is a number of major items in one day, from 2 to 10.")
    _store().put(*META, {**meta(), "limit": limit})
    ss.record("admins", f"Test & project calendar: a heavy day is {limit} or more")
    return jsonify({"limit": limit})
