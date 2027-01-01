"""Scheduler: next year's master schedule, built from what students asked for.

The people who build the schedule (named for "Scheduler" on the Settings
page, and Insights admins) set up the year: the blocks in the rotation,
rooms, teachers and what each can teach, courses and how many sections,
rules between courses, and study hall supervision. Students and their
course requests come from approved 4-year plans, from a file exported from
the school's information system (incoming students who aren't in Canvas
yet, and requests made there), or are typed in. Then the solver
(schedule_solver.py) builds the whole schedule at once: sections into
blocks, teachers, students and rooms, weighing every request.

Each build is kept as a run, to compare and to export for the school's
information system: sections, student enrollments, and course requests, as
CSV files with the column names the school's import expects (set on the
Export tab, since every school's import is a little different).

Who sees what: only the people named for the scheduler and admins. Nothing
here is shown to students or families, and nothing is sent to anyone.

Storage: per school year, one document for the setup (scheduler) and one
for the students and their requests (scheduler_students); each build is a
document in scheduler_runs. A draft (scheduler_drafts) is a copy of a year to
try something in without touching the year itself: its setup and students
are kept under the key "<year>~<draft id>", and its builds say so. Every
save keeps a version (schedule_versions.py), which is also where drafts are
compared and merged back.
"""

from __future__ import annotations

import csv
import io
import re
from datetime import datetime, timezone

from flask import Blueprint, Response, current_app, jsonify, redirect, render_template, request, session

from . import schedule_solver, settings_store
from .settings_store import school as school_settings
from .store import StoreError, new_id

bp = Blueprint("scheduler", __name__)

SETUP = "scheduler"
STUDENTS = "scheduler_students"
RUNS = "scheduler_runs"
DRAFTS = "scheduler_drafts"   # drafts: a copy of a year's setup and students to try things in
RUNS_KEPT = 30
MAX_STUDENTS = 2000
MAX_TIME = 90  # seconds: a build that runs while the page waits answers well within the web server's two minutes
MAX_TIME_JOB = 600  # seconds: a build in the insights-tasks job, where nobody waits on the page

DEFAULT_BLOCKS = [{"id": str(i), "name": f"Block {i}", "day": "A" if i <= 3 else "B"} for i in range(1, 7)]
TERM_WORDS = (("S1", ("fall", "semester 1", "sem 1", "s1", "first semester", "1st semester")),
              ("S2", ("spring", "semester 2", "sem 2", "s2", "second semester", "2nd semester")))

# What each export can hold, and the columns it starts with. Column names
# follow the school information system's import templates as far as they
# are known; the Export tab changes them to match the school's own.
EXPORT_FIELDS = {
    "sections": {
        "section_identifier": "Section identifier", "course_code": "Course code", "course_title": "Course title",
        "section_number": "Section number", "school_year": "School year", "duration": "Duration (term)",
        "level": "School level", "block": "Block", "block_id": "Block number", "day": "Day",
        "teacher_name": "Teacher", "teacher_host_id": "Teacher ID", "teacher_email": "Teacher email",
        "room": "Room", "capacity": "Capacity", "enrolled": "Students", "schedule_set": "Schedule set", "fixed": "Fixed text"},
    "enrollments": {
        "host_id": "Student ID", "canvas_id": "Canvas ID", "first_name": "First name", "last_name": "Last name",
        "name": "Full name", "email": "Email", "grade": "Grade", "school_year": "School year",
        "term": "Term", "level": "School level", "section_identifier": "Section identifier",
        "course_code": "Course code", "course_title": "Course title", "block": "Block", "fixed": "Fixed text"},
    "requests": {
        "host_id": "Student ID", "canvas_id": "Canvas ID", "first_name": "First name", "last_name": "Last name",
        "name": "Full name", "email": "Email", "grade": "Grade", "school_year": "School year",
        "level": "School level", "course_code": "Course code", "course_title": "Course title",
        "alternate": "Alternate (Y/N)", "alternate_for": "Alternate for (course code)",
        "priority": "Required or elective", "rank": "Order", "fixed": "Fixed text"},
}
DEFAULT_COLUMNS = {
    "sections": ["section_identifier", "course_code", "course_title", "school_year", "duration", "level", "block",
                 "teacher_name", "room", "capacity"],
    "enrollments": ["host_id", "first_name", "last_name", "school_year", "term", "level", "section_identifier"],
    "requests": ["host_id", "first_name", "last_name", "school_year", "level", "course_code", "alternate",
                 "alternate_for", "priority"],
}
DEFAULT_HEADERS = {
    "section_identifier": "section_identifier", "course_code": "course_code", "course_title": "course_title",
    "school_year": "school_year_label", "duration": "this_duration", "level": "level_description",
    "block": "block", "teacher_name": "faculty", "room": "room", "capacity": "max_students",
    "host_id": "host_id", "first_name": "firstname", "last_name": "lastname", "term": "term_name",
    "alternate": "alternate", "alternate_for": "alternate_for", "priority": "priority",
}


# Blackbaud's Data import layouts (Core → System tools → Data import), by
# their required fields: (file header, our field). The Export tab sets a
# file's columns to one of these in a click.
BB_LAYOUTS = {
    "sections-code": {"kind": "sections", "name": "Academic Section-Insert, by course code",
                      "columns": [("section_identifier", "section_identifier"), ("school_year_label", "school_year"),
                                  ("this_duration", "duration"), ("level_description", "level"), ("course_code", "course_code")]},
    "sections-blocks": {"kind": "sections", "name": "Academic Section-Insert, by course code, with blocks",
                        "columns": [("section_identifier", "section_identifier"), ("school_year_label", "school_year"),
                                    ("this_duration", "duration"), ("level_description", "level"), ("course_code", "course_code"),
                                    ("block", "block"), ("schedule_set", "schedule_set")]},
    "enrollments-host": {"kind": "enrollments", "name": "Academic Enrollment, by student host ID",
                         "columns": [("host_id", "host_id"), ("firstname", "first_name"), ("lastname", "last_name"),
                                     ("school_year_label", "school_year"), ("term_name", "term"),
                                     ("level_description", "level"), ("section_identifier", "section_identifier")]},
}


class Refusal(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def _store():
    return current_app.extensions["request_store"]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _text(v, limit: int = 200) -> str:
    return str(v if v is not None else "").strip()[:limit]


def _me() -> dict:
    user = session.get("user") or {}
    return {"id": int(user.get("canvas_user_id") or 0), "name": user.get("name", "")}


def can_schedule() -> bool:
    try:
        return settings_store.is_admin() or settings_store.can_edit("scheduler")
    except Exception:  # noqa: BLE001 - the nav never breaks a page
        return False


def _guard(fn):
    def wrapper(*args, **kwargs):
        if not (session.get("user") and session.get("desk")):
            return _error(403, "Open Insights from Canvas first.")
        if not can_schedule():
            return _error(403, "Only the people named for the scheduler on the Settings page can use it.")
        if request.method != "GET":
            from .desk import _csrf_ok

            if not _csrf_ok():
                return _error(400, "Reload the page and try again.")
        try:
            return fn(*args, **kwargs)
        except Refusal as e:
            return _error(e.status, e.message)
        except StoreError as e:
            current_app.logger.error("scheduler store: %s", e)
            return _error(503, "Couldn't save or read the schedule just now. Try again in a minute.")

    wrapper.__name__ = fn.__name__
    return wrapper


def _error(status: int, message: str):
    return jsonify({"error": "refused", "message": message}), status


# --- Years ----------------------------------------------------------------------------------


def _year_label(first: int) -> str:
    return f"{first}-{str(first + 1)[-2:]}"


def next_year() -> str:
    """The school year being planned: the one after this one."""
    from .planner import _today, year_of

    return _year_label(year_of(_today()) + 1)


def _year(v) -> str:
    y = _text(v, 7) or next_year()
    if not re.fullmatch(r"\d{4}-\d{2}", y):
        raise Refusal(400, "Choose a school year like 2027-28.")
    return y


# --- Where a year (or a draft of it) is kept ----------------------------------------------------


def year_of(key: str) -> str:
    """The school year of a storage key: "2027-28", or "2027-28~<draft>"."""
    return key.split("~", 1)[0]


def draft_of(key: str) -> str:
    return key.split("~", 1)[1] if "~" in key else ""


def _draft_param() -> str:
    body = request.get_json(silent=True) if request.method != "GET" else None
    d = str((body or {}).get("draft") or request.args.get("draft") or "").strip()
    if d and not re.fullmatch(r"[a-z0-9]{6,32}", d):
        raise Refusal(400, "That isn't a draft.")
    return d


def _space(year: str) -> str:
    """Where this request's setup and students are: the year itself, or a
    draft of it. Only an open draft can be changed."""
    d = _draft_param()
    if not d:
        return year
    doc = _store().get(DRAFTS, d)
    if not doc or doc.get("year") != year:
        raise Refusal(404, "That draft is gone. Go back to the main schedule.")
    if request.method != "GET" and doc.get("status") != "open":
        raise Refusal(409, "That draft was merged or set aside, so it can't be changed. Reopen it under Versions.")
    return f"{year}~{d}"


def _writable(key: str) -> None:
    """A draft that's been merged or set aside can be looked at, not changed."""
    d = draft_of(key)
    if d and (_store().get(DRAFTS, d) or {}).get("status") != "open":
        raise Refusal(409, "That draft was merged or set aside, so it can't be changed. Reopen it under Versions.")


def _put_setup(key: str, doc: dict, what: str) -> None:
    _store().put(SETUP, key, doc)
    _version(key, what)


def _version(key: str, what: str) -> None:
    """Keep a version of what was just saved. A version that can't be kept
    (too big, say) never undoes the save itself."""
    from . import schedule_versions

    try:
        schedule_versions.record(key, what)
    except StoreError as e:
        current_app.logger.warning("scheduler: couldn't keep a version of %s: %s", key, e)


def _setup(key: str) -> dict:
    year = year_of(key)
    doc = _store().get(SETUP, key) or {}
    return {"year": year, "blocks": doc.get("blocks") or [dict(b) for b in DEFAULT_BLOCKS],
            "rooms": doc.get("rooms") or [], "teachers": doc.get("teachers") or [],
            "courses": doc.get("courses") or [], "rules": doc.get("rules") or [], "duties": doc.get("duties") or [],
            "pins": doc.get("pins") or [], "templates": doc.get("templates") or [],
            "options": {"time_limit": 60, "seniors_first": True, "plan_statuses": ["approved"],
                        **(doc.get("options") or {})},
            "export": _export_settings(doc.get("export") or {}, year),
            "updated_by": doc.get("updated_by", ""), "updated_at": doc.get("updated_at", ""),
            "exists": bool(doc)}


def _export_settings(e: dict, year: str) -> dict:
    cols = {}
    for kind, fields in EXPORT_FIELDS.items():
        saved = [c for c in (e.get("columns") or {}).get(kind) or [] if c.get("field") in fields]
        cols[kind] = saved or [{"header": DEFAULT_HEADERS.get(f, f), "field": f, "value": ""}
                               for f in DEFAULT_COLUMNS[kind]]
    return {"school_year": e.get("school_year") or year, "level": e.get("level") or "Upper School",
            "terms": {"Y": "Full Year", "S1": "1st Semester", "S2": "2nd Semester", **(e.get("terms") or {})},
            "year_terms": e.get("year_terms") or ["1st Semester", "2nd Semester"],
            "section_format": e.get("section_format") or "{code}-{n}",
            "schedule_set": e.get("schedule_set") or "",
            "columns": cols}


def _students(key: str) -> list[dict]:
    return (_store().get(STUDENTS, key) or {}).get("students") or []


def _save_students(key: str, students: list[dict], what: str = "Students and requests") -> None:
    if len(students) > MAX_STUDENTS:
        raise Refusal(400, f"That's more than {MAX_STUDENTS} students.")
    _store().put(STUDENTS, key, {"year": year_of(key), "students": students, "updated_at": _now(),
                                 "updated_by": _me()["name"]})
    _version(key, what)


# --- Cleaning what the page sends ------------------------------------------------------------


def _slug(v: str, prefix: str = "") -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (v or "").lower()).strip("-")[:40]
    return prefix + (s or new_id()[:8])


def _ids(v, known: set | None = None, limit: int = 50) -> list[str]:
    out = []
    for x in (v or [])[:limit] if isinstance(v, list) else []:
        x = _text(x, 60)
        if x and (known is None or x in known) and x not in out:
            out.append(x)
    return out


def _n(v, default: int, lo: int, hi: int) -> int:
    try:
        return max(lo, min(hi, int(v)))
    except (TypeError, ValueError):
        return default


def _unique(items: list[dict], what: str) -> list[dict]:
    seen = set()
    for it in items:
        if it["id"] in seen:
            raise Refusal(400, f"Two {what} have the same ID ({it['id']}).")
        seen.add(it["id"])
    return items


def clean_setup(part: str, value, setup: dict):
    """One part of the setup, checked. Lenient where a setup is simply
    unfinished (a course nobody teaches yet); strict where it's wrong."""
    blocks = {b["id"] for b in setup["blocks"]}
    rooms = {r["id"] for r in setup["rooms"]}
    teachers = {t["id"] for t in setup["teachers"]}
    courses = {c["id"] for c in setup["courses"]}
    if not isinstance(value, (list, dict)):
        raise Refusal(400, "That isn't a setup the scheduler understands.")
    if part == "blocks":
        out = [{"id": _text(b.get("id"), 20) or str(i + 1), "name": _text(b.get("name"), 60) or f"Block {i + 1}",
                "day": _text(b.get("day"), 20)} for i, b in enumerate(value[:20]) if isinstance(b, dict)]
        if not out:
            raise Refusal(400, "Keep at least one block.")
        return _unique(out, "blocks")
    if part == "rooms":
        return _unique([{"id": _text(r.get("id"), 40) or _slug(_text(r.get("name"), 60), "r-"),
                         "name": _text(r.get("name"), 60) or _text(r.get("id"), 40),
                         "capacity": _n(r.get("capacity"), 20, 1, 500),
                         "features": [f.lower() for f in _ids(r.get("features"), limit=10)],
                         "unavailable": _ids(r.get("unavailable"), blocks)}
                        for r in value[:200] if isinstance(r, dict) and (r.get("name") or r.get("id"))], "rooms")
    if part == "teachers":
        n = len(setup["blocks"])
        return _unique([{"id": _text(t.get("id"), 60) or _slug(_text(t.get("name"), 80), "t-"),
                         "name": _text(t.get("name"), 80), "email": _text(t.get("email"), 120).lower(),
                         "host_id": _text(t.get("host_id"), 40),
                         "max_sections": _n(t.get("max_sections"), n, 0, n), "max_per_day": _n(t.get("max_per_day"), 0, 0, n),
                         "unavailable": _ids(t.get("unavailable"), blocks), "prefer_free": _ids(t.get("prefer_free"), blocks),
                         "home_room": _text(t.get("home_room"), 40) if _text(t.get("home_room"), 40) in rooms else "",
                         "note": _text(t.get("note"), 300)}
                        for t in value[:300] if isinstance(t, dict) and _text(t.get("name"), 80)], "teachers")
    if part == "courses":
        out = []
        for c in value[:400]:
            if not isinstance(c, dict) or not (_text(c.get("code"), 40) or _text(c.get("name"), 120)):
                continue
            code = _text(c.get("code"), 40) or _slug(_text(c.get("name"), 120)).upper()
            sections = _n(c.get("sections"), 1, 0, 20)
            ts = []
            for t in c.get("teachers") or []:
                tid = _text(t.get("id") if isinstance(t, dict) else t, 60)
                if tid in teachers and tid not in [x["id"] for x in ts]:
                    ts.append({"id": tid, "max": _n(t.get("max") if isinstance(t, dict) else None, 20, 0, 20)})
            out.append({"id": _text(c.get("id"), 60) or _slug(code, "c-"), "code": code,
                        "name": _text(c.get("name"), 120) or code, "bb_code": _text(c.get("bb_code"), 40),
                        "term": c.get("term") if c.get("term") in schedule_solver.TERMS else "Y",
                        "sections": sections, "sections_max": max(sections, _n(c.get("sections_max"), sections, 0, 20)),
                        "capacity": _n(c.get("capacity"), 18, 1, 500), "min_size": _n(c.get("min_size"), 0, 0, 500),
                        "teachers": ts, "blocks": _ids(c.get("blocks"), blocks), "prefer_blocks": _ids(c.get("prefer_blocks"), blocks),
                        "needs": [f.lower() for f in _ids(c.get("needs"), limit=10)], "rooms": _ids(c.get("rooms"), rooms),
                        "spread": c.get("spread", True) is not False, "note": _text(c.get("note"), 300)})
        return _unique(out, "courses")
    if part == "rules":
        out = []
        for r in value[:200]:
            if isinstance(r, dict) and r.get("kind") in ("same_block", "different_block"):
                cs = _ids(r.get("courses"), courses)
                if len(cs) >= 2:
                    out.append({"kind": r["kind"], "courses": cs, "note": _text(r.get("note"), 200)})
        return out
    if part == "duties":
        n = len(setup["blocks"])
        return [{"id": _text(d.get("id"), 40) or new_id()[:8], "name": _text(d.get("name"), 60) or "Study hall",
                 "per_block": _n(d.get("per_block"), 1, 0, 20), "blocks": _ids(d.get("blocks"), blocks),
                 "staff": _ids(d.get("staff"), teachers, 300), "max_per_person": _n(d.get("max_per_person"), n, 0, n),
                 "room": _text(d.get("room"), 40) if _text(d.get("room"), 40) in rooms else ""}
                for d in value[:20] if isinstance(d, dict)]
    if part == "pins":
        out = []
        for p in value[:500]:
            if isinstance(p, dict) and _text(p.get("course"), 60) in courses:
                out.append({"course": _text(p.get("course"), 60), "section": _n(p.get("section"), 1, 1, 20),
                            "block": _text(p.get("block"), 20) if _text(p.get("block"), 20) in blocks else "",
                            "teacher": _text(p.get("teacher"), 60) if _text(p.get("teacher"), 60) in teachers else "",
                            "room": _text(p.get("room"), 40) if _text(p.get("room"), 40) in rooms else ""})
        return out
    if part == "templates":
        out = []
        for t in value[:20]:
            if not isinstance(t, dict):
                continue
            out.append({"grade": _n(t.get("grade"), 9, 0, 13), "requests": _requests(t.get("requests"), courses)})
        return out
    if part == "options":
        statuses = _ids(value.get("plan_statuses"), {"approved", "submitted", "draft"}) or ["approved"]
        return {"time_limit": _n(value.get("time_limit"), 60, 10, MAX_TIME),
                "seniors_first": value.get("seniors_first", True) is not False, "plan_statuses": statuses}
    if part == "export":
        cols = {}
        for kind, fields in EXPORT_FIELDS.items():
            cols[kind] = [{"header": _text(c.get("header"), 60) or _text(c.get("field"), 40),
                           "field": c["field"], "value": _text(c.get("value"), 120)}
                          for c in ((value.get("columns") or {}).get(kind) or [])[:40]
                          if isinstance(c, dict) and c.get("field") in fields]
        terms = value.get("terms") or {}
        return {"school_year": _text(value.get("school_year"), 40), "level": _text(value.get("level"), 60),
                "terms": {k: _text(terms.get(k), 60) for k in schedule_solver.TERMS if _text(terms.get(k), 60)},
                "year_terms": [x for x in (_text(t, 60) for t in (value.get("year_terms") or [])[:4]) if x],
                "section_format": _text(value.get("section_format"), 60) or "{code}-{n}",
                "schedule_set": _text(value.get("schedule_set"), 80), "columns": cols}
    raise Refusal(400, "That isn't part of the setup.")


def _requests(v, courses: set) -> list[dict]:
    out, seen = [], set()
    for q in (v or [])[:20] if isinstance(v, list) else []:
        if not isinstance(q, dict):
            continue
        cid = _text(q.get("course"), 60)
        if cid not in courses or cid in seen:
            continue
        seen.add(cid)
        out.append({"course": cid, "required": q.get("required", True) is not False,
                    "alternates": [a for a in _ids(q.get("alternates"), courses, 5) if a != cid]})
    return out


def clean_student(s: dict, setup: dict) -> dict:
    courses = {c["id"] for c in setup["courses"]}
    blocks = {b["id"] for b in setup["blocks"]}
    first, last = _text(s.get("first_name"), 60), _text(s.get("last_name"), 60)
    name = _text(s.get("name"), 120) or " ".join(x for x in (first, last) if x)
    if not name:
        raise Refusal(400, "Give the student a name.")
    return {"id": _text(s.get("id"), 60) or "m-" + new_id()[:10], "name": name, "first_name": first,
            "last_name": last, "email": _text(s.get("email"), 120).lower(), "host_id": _text(s.get("host_id"), 40),
            "canvas_id": _n(s.get("canvas_id"), 0, 0, 10**12), "grade": _n(s.get("grade"), 0, 0, 13),
            "source": s.get("source") if s.get("source") in ("plan", "import", "manual") else "manual",
            "incoming": bool(s.get("incoming")), "requests": _requests(s.get("requests"), courses),
            "unavailable": _ids(s.get("unavailable"), blocks), "note": _text(s.get("note"), 300)}


# --- What's still missing --------------------------------------------------------------------


def issues(setup: dict, students: list[dict]) -> list[dict]:
    """What would stop a build, or make it worse than it needs to be."""
    out = []
    if not setup["courses"]:
        out.append({"level": "stop", "text": "Add the courses next year will offer (Setup > Courses)."})
    for c in setup["courses"]:
        if c["sections"] and not c["teachers"]:
            out.append({"level": "stop", "text": f"{c['name']}: choose who can teach it."})
    if not students:
        out.append({"level": "stop", "text": "Add students and their requests (Students tab)."})
    else:
        none = [s for s in students if not s["requests"]]
        if none:
            out.append({"level": "warn", "text": f"{len(none)} student{'s have' if len(none) != 1 else ' has'} no requests yet."})
    if not setup["rooms"]:
        out.append({"level": "warn", "text": "No rooms yet: sections will be placed without rooms."})
    demand = {}
    for s in students:
        for q in s["requests"]:
            demand[q["course"]] = demand.get(q["course"], 0) + 1
    for c in setup["courses"]:
        seats = c["sections_max"] * c["capacity"]
        if demand.get(c["id"], 0) > seats:
            out.append({"level": "warn", "text": f"{c['name']}: {demand[c['id']]} students asked, "
                                                  f"but {c['sections_max']} section{'s hold' if c['sections_max'] != 1 else ' holds'} "
                                                  f"{seats}."})
    try:
        for reason in schedule_solver.precheck(schedule_solver.normalize(problem(setup, students))):
            out.append({"level": "stop", "text": reason})
    except schedule_solver.ProblemError as e:
        out.append({"level": "stop", "text": str(e)})
    return out


def problem(setup: dict, students: list[dict], time_limit: int | None = None) -> dict:
    return {"blocks": setup["blocks"], "rooms": setup["rooms"], "teachers": setup["teachers"],
            "courses": [c for c in setup["courses"] if c["sections_max"] and c["teachers"]],
            "rules": setup["rules"], "duties": setup["duties"], "pins": setup["pins"],
            "students": [{"id": s["id"], "name": s["name"], "grade": s["grade"], "requests": s["requests"],
                          "unavailable": s["unavailable"]} for s in students],
            "locks": [], "options": {"time_limit": time_limit or setup["options"]["time_limit"],
                                     "seniors_first": setup["options"]["seniors_first"]}}


def demand(setup: dict, students: list[dict]) -> list[dict]:
    """For each course: how many asked for it first, as an alternate, and
    the seats its sections hold."""
    first, alt = {}, {}
    for s in students:
        for q in s["requests"]:
            first[q["course"]] = first.get(q["course"], 0) + 1
            for a in q.get("alternates") or []:
                alt[a] = alt.get(a, 0) + 1
    return [{"course": c["id"], "first": first.get(c["id"], 0), "alternate": alt.get(c["id"], 0),
             "seats": c["sections"] * c["capacity"], "seats_max": c["sections_max"] * c["capacity"]}
            for c in setup["courses"]]


# --- The page and what it reads ---------------------------------------------------------------


@bp.route("/scheduler")
def page():
    if not (session.get("user") and session.get("desk")):
        return render_template("message.html", title="Open Insights from Canvas",
                               message="Open Insights from the left-hand menu in Canvas, then choose Scheduler."), 401
    if not can_schedule():
        return render_template("message.html", title="Scheduler",
                               message="The scheduler is for the people who build the school's schedule. "
                                       "An Insights admin can add you on the Settings page."), 403
    from . import spa
    from .desk import csrf_token

    return spa.page("scheduler", "Scheduler") or render_template(
        "scheduler.html", school_name=school_settings().name, csrf=csrf_token())


@bp.route("/scheduler/<path:rest>")
def page_view(rest):
    """A view's own address (/scheduler/courses, /scheduler/run/<id>/grid):
    the new look draws it; the classic page has the same view after a #."""
    from . import spa

    if spa.look() == "new" and spa.assets():
        return page()
    from urllib.parse import urlencode

    query = urlencode([(k, v) for k, v in request.args.items(multi=True) if k != "panel"])
    return redirect("/scheduler" + ("?" + query if query else "") + "#" + rest)


def _space_of(r: dict) -> str:
    """Which year or draft a build belongs to (builds made before drafts: the year)."""
    return r.get("space") or r["year"]


def _run_meta(r: dict) -> dict:
    return {"id": r["id"], "name": r.get("name", ""), "at": r.get("at", ""), "by": r.get("by", ""),
            "space": _space_of(r), "version": r.get("version", ""),
            "status": (r.get("result") or {}).get("status", ""), "stats": (r.get("result") or {}).get("stats") or {},
            "chosen": bool(r.get("chosen")), "adjusted": len(r.get("adjustments") or [])}


def _payload(key: str) -> dict:
    year = year_of(key)
    setup = _setup(key)
    students = _students(key)
    runs = sorted((r for r in _store().query(RUNS, "year", "==", year) if _space_of(r) == key),
                  key=lambda r: r.get("at", ""), reverse=True)
    years = sorted({next_year(), year, *(d.get("year") or d["id"] for d in _store().all(SETUP) if "~" not in d["id"])},
                   reverse=True)
    from . import schedule_versions

    return {"year": year, "years": years, "next_year": next_year(), "setup": setup, "students": students,
            "runs": [_run_meta(r) for r in runs], "issues": issues(setup, students),
            "demand": demand(setup, students), "fields": EXPORT_FIELDS, "bb_layouts": BB_LAYOUTS, "max_time": max_time(),
            "has_previous": any(y < year for y in years if _store().get(SETUP, y)),
            "me": _me(), "blackbaud": _blackbaud_connected(),
            "draft": schedule_versions.draft_meta(draft_of(key)) if draft_of(key) else None,
            "drafts": schedule_versions.drafts_meta(year), "head": schedule_versions.head_meta(key)}


def _blackbaud_connected() -> bool:
    try:
        from . import blackbaud

        return blackbaud.on() and blackbaud.connection() is not None
    except Exception:  # noqa: BLE001 - never breaks the page
        return False


def _canvas_sis_ids() -> dict[int, str]:
    """Students' Canvas SIS user IDs (the school's student IDs), if the
    signed-in person's Canvas role can see them. Empty otherwise."""
    from . import planner
    from .canvas import CanvasError

    try:
        client = planner._client()
        account = (session.get("desk") or {}).get("account_id") or "1"
        users = client.get_all(f"/accounts/{account}/users", {"enrollment_type": "student", "per_page": 100})
    except CanvasError:
        return {}
    return {int(u["id"]): str(u["sis_user_id"]) for u in users if u.get("id") and u.get("sis_user_id")}


@bp.route("/api/scheduler")
@_guard
def overview():
    return jsonify(_payload(_space(_year(request.args.get("year")))))


@bp.route("/api/scheduler/setup", methods=["POST"])
@_guard
def save_setup():
    body = request.get_json(silent=True) or {}
    year = _year(body.get("year"))
    changes = body.get("changes") or {}
    if not isinstance(changes, dict) or not changes:
        raise Refusal(400, "Nothing to save.")
    key = _space(year)
    setup = _setup(key)
    # Blocks, rooms and teachers first: later parts refer to them.
    order = ["blocks", "rooms", "teachers", "courses", "rules", "duties", "pins", "templates", "options", "export"]
    for part in sorted(changes, key=lambda p: order.index(p) if p in order else 99):
        setup[part] = clean_setup(part, changes[part], setup)
    # Whatever pointed at something now gone is dropped with it.
    for part in ("courses", "rules", "duties", "pins", "templates"):
        if part not in changes:
            setup[part] = clean_setup(part, setup[part], setup)
    me = _me()
    doc = {k: setup[k] for k in order}
    doc.update(year=year, updated_by=me["name"], updated_at=_now())
    labels = {"blocks": "Blocks", "rooms": "Rooms", "teachers": "Teachers", "courses": "Courses", "rules": "Rules",
              "duties": "Study hall", "pins": "Fixed sections", "templates": "Usual courses by grade",
              "options": "Build options", "export": "Export"}
    _put_setup(key, doc, ", ".join(labels.get(p, p) for p in changes))
    if "courses" in changes or "blocks" in changes:
        _tidy_students(key, setup)
    return jsonify(_payload(key))


def _tidy_students(key: str, setup: dict) -> None:
    """Requests for a course that's gone, or blocks that are gone, go too."""
    students = _students(key)
    if not students:
        return
    tidy = [clean_student(s, setup) for s in students]
    if tidy != students:
        _save_students(key, tidy, "Requests for courses or blocks that are gone")


@bp.route("/api/scheduler/start", methods=["POST"])
@_guard
def start():
    """Start a year's setup: copy an earlier year's, or read this year's
    courses and teachers from Insights (the scope & sequence and the 4-year
    planner's course list)."""
    body = request.get_json(silent=True) or {}
    year = _year(body.get("year"))
    how = body.get("from")
    key = _space(year)
    setup = _setup(key)
    if how == "previous":
        earlier = sorted((d for d in _store().all(SETUP) if "~" not in d["id"] and (d.get("year") or d["id"]) < year),
                         key=lambda d: d.get("year") or d["id"])
        if not earlier:
            raise Refusal(404, "There's no earlier year to copy.")
        src = _setup(earlier[-1].get("year") or earlier[-1]["id"])
        doc = {k: src[k] for k in ("blocks", "rooms", "teachers", "courses", "rules", "duties", "templates", "options")}
        doc["export"] = {**src["export"], "school_year": year}
        doc["pins"] = []
        added = f"Copied {src['year']}'s setup."
    elif how == "insights":
        courses, teachers = courses_from_insights(setup)
        doc = {k: setup[k] for k in ("blocks", "rooms", "rules", "duties", "pins", "templates", "options", "export")}
        doc["teachers"], doc["courses"] = teachers, courses
        added = (f"Added {len(courses) - len(setup['courses'])} courses and "
                 f"{len(teachers) - len(setup['teachers'])} teachers.")
    else:
        raise Refusal(400, "Start from an earlier year or from Insights.")
    doc.update(year=year, updated_by=_me()["name"], updated_at=_now())
    _put_setup(key, doc, added)
    return jsonify({**_payload(key), "message": added})


def _term_of(terms: list[str]) -> str:
    words = " ".join(terms).lower()
    found = [t for t, keys in TERM_WORDS if any(k in words for k in keys)]
    return found[0] if len(found) == 1 else "Y"


def courses_from_insights(setup: dict) -> tuple[list[dict], list[dict]]:
    """This year's courses (from the scope & sequence's copy of Canvas) and
    the 4-year planner's course list, merged into what's set up already.
    Each Canvas course is a section; its teachers become the teachers."""
    from . import planner
    from .curriculum import EVIDENCE, current_year

    teachers = list(setup["teachers"])
    by_name = {t["name"].lower(): t for t in teachers}

    def teacher(name: str) -> str:
        t = by_name.get(name.lower())
        if not t:
            t = {"id": _slug(name, "t-"), "name": name, "email": "", "host_id": "", "max_sections": len(setup["blocks"]),
                 "max_per_day": 0, "unavailable": [], "prefer_free": [], "home_room": "", "note": ""}
            while t["id"] in {x["id"] for x in teachers}:
                t["id"] += "-2"
            teachers.append(t)
            by_name[name.lower()] = t
        return t["id"]

    courses = list(setup["courses"])
    have = {c["code"].lower() for c in courses}
    grouped: dict[str, dict] = {}
    try:
        evidence = _store().query(EVIDENCE, "year", "==", current_year())
    except StoreError:
        evidence = []
    for e in evidence:
        code = e.get("code") or ""
        if not code or e.get("earlier"):
            continue
        g = grouped.setdefault(code.lower(), {"code": code, "name": e.get("name") or code, "terms": [], "count": {},
                                              "teachers": []})
        term = e.get("term") or ""
        g["terms"].append(term)
        g["count"][term] = g["count"].get(term, 0) + 1
        for t in e.get("teachers") or []:
            if t and t not in g["teachers"]:
                g["teachers"].append(t)
    cfg = planner.config()
    offered = {c["code"].lower(): c for c in cfg["catalog"] if c.get("code") and c.get("offered") is not False
               and not c.get("before_entry") and not c.get("provider")}
    for key, g in sorted(grouped.items()):
        if key in have or (cfg["catalog"] and key not in offered and any(
                c.get("code", "").lower() == key and c.get("offered") is False for c in cfg["catalog"])):
            continue
        n = max(g["count"].values()) if g["count"] else 1
        courses.append(_new_course(g["code"], g["name"], _term_of(g["terms"]), n, [teacher(t) for t in g["teachers"]]))
        have.add(key)
    for key, c in sorted(offered.items()):
        if key not in have:
            courses.append(_new_course(c["code"], c.get("name") or c["code"], "Y", 1, []))
            have.add(key)
    return courses, sorted(teachers, key=lambda t: t["name"].lower())


def _new_course(code: str, name: str, term: str, sections: int, teacher_ids: list[str]) -> dict:
    return {"id": _slug(code, "c-"), "code": code, "name": name, "bb_code": "", "term": term,
            "sections": sections, "sections_max": sections, "capacity": 18, "min_size": 0,
            "teachers": [{"id": t, "max": 20} for t in teacher_ids], "blocks": [], "prefer_blocks": [],
            "needs": [], "rooms": [], "spread": True, "note": ""}


# --- Students and requests --------------------------------------------------------------------


@bp.route("/api/scheduler/students", methods=["POST"])
@_guard
def save_student():
    body = request.get_json(silent=True) or {}
    year = _year(body.get("year"))
    key = _space(year)
    setup = _setup(key)
    s = clean_student(body.get("student") or {}, setup)
    students = _students(key)
    for i, old in enumerate(students):
        if old["id"] == s["id"]:
            students[i] = {**old, **s, "source": old.get("source", s["source"])}
            break
    else:
        students.append(s)
    _save_students(key, students, f"Student: {s['name']}")
    return jsonify(_payload(key))


@bp.route("/api/scheduler/students/delete", methods=["POST"])
@_guard
def delete_students():
    body = request.get_json(silent=True) or {}
    year = _year(body.get("year"))
    key = _space(year)
    gone = set(_ids(body.get("ids"), limit=MAX_STUDENTS))
    if body.get("all"):
        gone = {s["id"] for s in _students(key)}
    _save_students(key, [s for s in _students(key) if s["id"] not in gone],
                   f"Removed {len(gone)} student{'s' if len(gone) != 1 else ''}")
    return jsonify(_payload(key))


def _course_lookup(setup: dict) -> dict[str, str]:
    """Course code (ours, or the information system's) or name -> course id."""
    out = {}
    for c in setup["courses"]:
        for k in (c["name"], c["code"], c.get("bb_code") or ""):
            if k:
                out[k.strip().lower()] = c["id"]
    return out


@bp.route("/api/scheduler/students/from-plans", methods=["POST"])
@_guard
def from_plans():
    """Each student's plan for the year (approved, or also sent, as the
    setup says) becomes their requests. Students already here keep anything
    typed by hand; their requests from plans are replaced."""
    from . import planner

    body = request.get_json(silent=True) or {}
    year = _year(body.get("year"))
    key = _space(year)
    setup = _setup(key)
    statuses = set(setup["options"]["plan_statuses"])
    lookup = _course_lookup(setup)
    cfg = planner.config()
    core = {r["id"] for r in cfg["requirements"] if r.get("core")}
    first = int(year[:4])
    students = {s["id"]: s for s in _students(key)}
    added = updated = 0
    unknown: dict[str, int] = {}
    skipped = 0
    for doc in _store().all(planner.STUDENTS):
        plan = (doc.get("plans") or {}).get(year)
        if not plan or plan.get("status", "draft") not in statuses:
            if plan and plan.get("courses"):
                skipped += 1
            continue
        reqs = []
        for pc in plan.get("courses") or []:
            if pc.get("summer") or pc.get("provider"):
                continue  # taken elsewhere: nothing to schedule here
            cid = lookup.get((pc.get("code") or "").lower()) or lookup.get((pc.get("name") or "").lower())
            if not cid:
                label = pc.get("code") or pc.get("name") or "?"
                unknown[label] = unknown.get(label, 0) + 1
                continue
            if cid not in [r["course"] for r in reqs]:
                # The academic core (English, math, …) is required; the rest can give way if they must.
                subject = pc.get("subject") or planner.classify(pc.get("code") or "", pc.get("name") or "", cfg)["subject"]
                reqs.append({"course": cid, "required": subject in core, "alternates": []})
        class_of = planner._class_of(doc.get("email") or "", cfg)
        sid = f"c-{doc.get('student_id')}"
        old = students.get(sid) or next((s for s in students.values() if s.get("canvas_id") == doc.get("student_id")), None)
        name = doc.get("name") or ""
        base = {"id": old["id"] if old else sid, "name": name, "email": doc.get("email") or "",
                "canvas_id": doc.get("student_id") or 0,
                "grade": 12 - (class_of - (first + 1)) if class_of else 0, "source": "plan",
                "requests": reqs, "unavailable": (old or {}).get("unavailable") or [],
                "host_id": (old or {}).get("host_id", ""), "note": (old or {}).get("note", "")}
        if old:
            updated += 1
            students[old["id"]] = clean_student({**old, **base, "first_name": old.get("first_name"),
                                                 "last_name": old.get("last_name")}, setup)
        else:
            added += 1
            students[sid] = clean_student(base, setup)
    # Students' IDs in the information system: Canvas's SIS IDs hold them.
    sis = _canvas_sis_ids() if any(not s.get("host_id") and s.get("canvas_id") for s in students.values()) else {}
    filled = 0
    for s in students.values():
        if not s.get("host_id") and s.get("canvas_id") and sis.get(int(s["canvas_id"])):
            s["host_id"] = sis[int(s["canvas_id"])]
            filled += 1
    _save_students(key, list(students.values()), "Brought in 4-year plans")
    msg = f"From 4-year plans: {added} added, {updated} updated."
    if filled:
        msg += f" Student IDs filled in from Canvas for {filled}."
    if skipped:
        msg += f" {skipped} plan{'s' if skipped != 1 else ''} for {year} not counted yet (not {' or '.join(sorted(statuses))})."
    return jsonify({**_payload(key), "message": msg,
                    "unknown": sorted(({"course": k, "students": v} for k, v in unknown.items()),
                                      key=lambda x: -x["students"])})


@bp.route("/api/scheduler/from-blackbaud", methods=["POST"])
@_guard
def from_blackbaud():
    """Fill in what the exports need from Blackbaud's classes this year:
    teachers' emails, courses' codes in Blackbaud, and students' IDs (from
    Canvas's SIS IDs). Only empty fields are filled; nothing is changed in
    Blackbaud or Canvas. Matched by name or email."""
    from . import planner, sis
    from .rosters import config as rosters_config

    body = request.get_json(silent=True) or {}
    year = _year(body.get("year"))
    key = _space(year)
    setup = _setup(key)
    try:
        p = sis.provider()
        first = planner.year_of(planner._today())
        label = p.year_label(_year_label(first))
        sections = p.academic_rosters(label, rosters_config()["levels"])
    except sis.SisError as e:
        raise Refusal(e.status if e.status < 500 else 502, e.message)
    norm = planner._norm
    teachers_bb = {}
    courses_bb = {}
    for sec in sections:
        for t in sec["teachers"]:
            teachers_bb.setdefault(norm(t["name"]), t)
        if sec["code"]:
            courses_bb.setdefault(norm(sec["course"]), sec["code"])
            courses_bb.setdefault(sec["code"].lower(), sec["code"])
    t_filled = c_filled = 0
    for t in setup["teachers"]:
        hit = teachers_bb.get(norm(t.get("name", "")))
        if hit and not t.get("email") and hit["email"]:
            t["email"] = hit["email"]
            t_filled += 1
    for c in setup["courses"]:
        if c.get("bb_code"):
            continue
        code = courses_bb.get(norm(c.get("name", ""))) or courses_bb.get((c.get("code") or "").lower())
        if code and code != c.get("code"):
            c["bb_code"] = code
            c_filled += 1
        elif code:
            c["bb_code"] = code
    me = _me()
    doc = {k: setup[k] for k in ["blocks", "rooms", "teachers", "courses", "rules", "duties", "pins", "templates",
                                 "options", "export"]}
    doc.update(year=year, updated_by=me["name"], updated_at=_now())
    _put_setup(key, doc, "Filled in from Blackbaud")
    students = _students(key)
    sis = _canvas_sis_ids() if any(not s.get("host_id") and s.get("canvas_id") for s in students) else {}
    s_filled = 0
    for s in students:
        if not s.get("host_id") and s.get("canvas_id") and sis.get(int(s["canvas_id"])):
            s["host_id"] = sis[int(s["canvas_id"])]
            s_filled += 1
    if s_filled:
        _save_students(key, students, "Student IDs from Canvas")
    msg = (f"From Blackbaud ({label}): emails for {t_filled} teacher{'s' if t_filled != 1 else ''}, "
           f"Blackbaud codes for {c_filled} course{'s' if c_filled != 1 else ''}; student IDs from Canvas for "
           f"{s_filled}. Only empty fields were filled.")
    return jsonify({**_payload(key), "message": msg})


# CSV columns the importer recognises, in lowercase without spaces or punctuation.
HEADERS = {
    "host_id": ("hostid", "studentid", "id", "userid", "studentnumber", "studentuserid", "studenthostid"),
    "first_name": ("firstname", "first", "studentfirstname", "givenname", "preferredname", "nickname"),
    "last_name": ("lastname", "last", "studentlastname", "surname", "familyname"),
    "name": ("name", "studentname", "fullname", "student"),
    "email": ("email", "emailaddress", "studentemail"),
    "grade": ("grade", "gradelevel", "grade_level", "currentgrade", "entering grade", "enteringgrade", "nextgrade",
              "gradelevelentering", "class"),
    "course": ("coursecode", "course", "courseid", "coursetitle", "coursename", "course_code", "requestedcourse"),
    "alternate": ("alternate", "alt", "isalternate", "alternateflag", "requesttype"),
    "alternate_for": ("alternatefor", "alternateto", "replaces"),
    "priority": ("priority", "required", "elective", "requirement"),
}


def _key(h: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (h or "").lower())


def read_csv(text: str) -> tuple[list[dict], dict]:
    """Rows from a CSV export, with the columns we recognise named our way.
    Returns (rows, which of their headers became which of ours)."""
    text = (text or "").lstrip("\ufeff")
    if not text.strip():
        raise Refusal(400, "The file is empty.")
    sample = text[:4000]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",\t;")
    except csv.Error:
        dialect = csv.excel
    rows = list(csv.reader(io.StringIO(text), dialect))
    if len(rows) < 2:
        raise Refusal(400, "The file needs a header row and at least one student.")
    header = rows[0]
    found = {}
    keys = {_key(alias): ours for ours, aliases in HEADERS.items() for alias in aliases}
    for i, h in enumerate(header):
        ours = keys.get(_key(h))
        if ours and ours not in found:
            found[ours] = i
    out = []
    for r in rows[1:]:
        if not any(c.strip() for c in r):
            continue
        out.append({ours: (r[i].strip() if i < len(r) else "") for ours, i in found.items()})
    return out, {ours: header[i] for ours, i in found.items()}


def _grade(v: str) -> int:
    m = re.search(r"\d{1,2}", v or "")
    if m:
        return _n(m.group(0), 0, 0, 13)
    return {"freshman": 9, "sophomore": 10, "junior": 11, "senior": 12}.get((v or "").strip().lower(), 0)


def _match(students: dict, row: dict) -> dict | None:
    hid, email = row.get("host_id", ""), (row.get("email") or "").lower()
    first, last = (row.get("first_name") or "").lower(), (row.get("last_name") or "").lower()
    name = (row.get("name") or f"{row.get('first_name', '')} {row.get('last_name', '')}").strip().lower()
    for s in students.values():
        if hid and s.get("host_id") == hid:
            return s
    for s in students.values():
        if email and s.get("email") == email:
            return s
    for s in students.values():
        if name and s["name"].lower() == name:
            return s
        if first and last and s.get("first_name", "").lower() == first and s.get("last_name", "").lower() == last:
            return s
    return None


@bp.route("/api/scheduler/students/import", methods=["POST"])
@_guard
def import_students():
    """A CSV exported from the school's information system: a list of
    students (incoming students who aren't in Canvas yet, say), or course
    requests, one row per request. Either way, people are matched by ID,
    then email, then name; new ones are added."""
    body = request.get_json(silent=True) or {}
    year = _year(body.get("year"))
    key = _space(year)
    setup = _setup(key)
    rows, headers = read_csv(_text(body.get("csv"), 2_000_000))
    if not ({"host_id", "name", "first_name", "email"} & set(headers)):
        raise Refusal(400, "Couldn't find a student ID, name or email column. Columns found: "
                           + (", ".join(headers.values()) or "none recognised") + ".")
    incoming = bool(body.get("incoming"))
    lookup = _course_lookup(setup)
    students = {s["id"]: s for s in _students(key)}
    added = matched = requests_added = 0
    unknown: dict[str, int] = {}
    replaced: set[str] = set()
    for row in rows:
        s = _match(students, row)
        if s is None:
            name = row.get("name") or " ".join(x for x in (row.get("first_name"), row.get("last_name")) if x)
            if not name and not row.get("host_id"):
                continue
            s = clean_student({"id": f"b-{row['host_id']}" if row.get("host_id") else None,
                               "name": name or row["host_id"], "first_name": row.get("first_name"),
                               "last_name": row.get("last_name"), "email": row.get("email"),
                               "host_id": row.get("host_id"), "grade": _grade(row.get("grade", "")),
                               "source": "import", "incoming": incoming}, setup)
            students[s["id"]] = s
            added += 1
        else:
            matched += 1
            for k in ("host_id", "email", "first_name", "last_name"):
                if row.get(k) and not s.get(k):
                    s[k] = row[k].lower() if k == "email" else row[k]
            if row.get("grade") and not s.get("grade"):
                s["grade"] = _grade(row["grade"])
        if "course" in headers and row.get("course"):
            cid = lookup.get(row["course"].lower())
            if not cid:
                unknown[row["course"]] = unknown.get(row["course"], 0) + 1
                continue
            # An import of requests replaces what the student had: it's the newer list.
            if s["id"] not in replaced:
                s["requests"] = []
                replaced.add(s["id"])
            alt = (row.get("alternate") or "").strip().lower() in ("y", "yes", "true", "1", "x", "alternate", "alt")
            alt_for = lookup.get((row.get("alternate_for") or "").lower())
            required = (row.get("priority") or "").strip().lower() not in ("elective", "e", "optional", "n", "no", "false", "0")
            reqs = s["requests"]
            if alt:
                target = next((q for q in reqs if q["course"] == alt_for), None) if alt_for else (reqs[-1] if reqs else None)
                if target and cid != target["course"] and cid not in target["alternates"]:
                    target["alternates"].append(cid)
                    requests_added += 1
                continue
            if cid not in [q["course"] for q in reqs]:
                reqs.append({"course": cid, "required": required, "alternates": []})
                requests_added += 1
    _save_students(key, [clean_student(s, setup) for s in students.values()], "Imported a file")
    msg = f"{added} added, {matched} matched" + (f", {requests_added} requests" if "course" in headers else "") + "."
    return jsonify({**_payload(key), "message": msg, "columns": headers,
                    "unknown": sorted(({"course": k, "students": v} for k, v in unknown.items()),
                                      key=lambda x: -x["students"])})


@bp.route("/api/scheduler/students/templates", methods=["POST"])
@_guard
def apply_templates():
    """Students with no requests yet (incoming students, usually) get their
    grade's usual courses."""
    body = request.get_json(silent=True) or {}
    year = _year(body.get("year"))
    key = _space(year)
    setup = _setup(key)
    by_grade = {t["grade"]: t["requests"] for t in setup["templates"]}
    n = 0
    students = _students(key)
    for s in students:
        if not s["requests"] and by_grade.get(s["grade"]):
            s["requests"] = [dict(q) for q in by_grade[s["grade"]]]
            n += 1
    _save_students(key, students, "Usual courses for students with no requests")
    return jsonify({**_payload(key), "message": f"Gave {n} student{'s' if n != 1 else ''} their grade's usual courses."})


# --- Building --------------------------------------------------------------------------------


def max_time() -> int:
    """How long a build may take: longer once the insights-tasks job has shown it's set up."""
    from . import tasks

    return MAX_TIME_JOB if tasks.job_known() else MAX_TIME


STAGES = {"checking": "Checking the setup", "sections": "Placing sections in blocks with teachers",
          "students": "Placing students in sections", "rooms": "Giving sections rooms", "saving": "Saving the build"}


@bp.route("/api/scheduler/build", methods=["POST"])
@_guard
def build():
    """A build runs in the insights-tasks job, on the server, and reports how far it has got; whoever started it
    hears when it's done. Until IT has set that job up, it runs while the page waits (up to 90 seconds)."""
    from . import schedule_versions, tasks

    body = request.get_json(silent=True) or {}
    year = _year(body.get("year"))
    key = _space(year)
    setup = _setup(key)
    students = _students(key)
    stops = [i["text"] for i in issues(setup, students) if i["level"] == "stop"]
    if stops:
        raise Refusal(400, "Not ready to build: " + " ".join(stops[:3]))
    limit = _n(body.get("time_limit"), setup["options"]["time_limit"], 10, MAX_TIME_JOB)
    runs = [r for r in _store().query(RUNS, "year", "==", year) if _space_of(r) == key]
    name = _text(body.get("name"), 80) or f"Build {len(runs) + 1}"
    # The version it was built from is kept as long as the build is.
    version = schedule_versions.keep_head(key)
    qs = f"?year={year}" + (f"&draft={draft_of(key)}" if draft_of(key) else "")
    task = tasks.start("build", f"Schedule build: {name}", link=f"/scheduler/build{qs}", state="queued",
                       stage="Waiting for the server", limit=limit, year=year, space=key, version=version, name=name)
    if tasks.start_job():
        return jsonify({"task": tasks.view(task), **_payload(key)})
    # No job (yet): build now, while the page waits.
    tasks.update(task["id"], state="running", limit=min(limit, MAX_TIME))
    doc = tasks._store().get(tasks.COLL, task["id"])
    run_id = build_now({**doc, "id": task["id"], "limit": min(limit, MAX_TIME)})
    return jsonify({"run": _run_view(_store().get(RUNS, run_id)), "task": tasks.view(tasks._store().get(tasks.COLL, task["id"])),
                    **_payload(key)})


def build_now(task: dict) -> str:
    """Build the schedule a task asks for, noting each stage on the task, keep it, and finish the task."""
    from . import tasks

    key, year, limit = task["space"], task["year"], int(task.get("limit") or MAX_TIME)
    tasks.update(task["id"], stage=STAGES["checking"])
    setup, students = _setup(key), _students(key)

    def progress(stage: str, **info):
        tasks.update(task["id"], stage=STAGES.get(stage, stage), **({"step": info["step"]} if "step" in info else {}))

    result = schedule_solver.solve(problem(setup, students, limit), progress=progress)
    tasks.update(task["id"], stage=STAGES["saving"])
    runs = sorted((r for r in _store().query(RUNS, "year", "==", year) if _space_of(r) == key),
                  key=lambda r: r.get("at", ""))
    doc = {"year": year, "space": key, "draft": draft_of(key), "version": task.get("version") or "", "at": _now(),
           "by": task.get("by", ""), "name": task.get("name") or f"Build {len(runs) + 1}", "chosen": False, "result": result,
           "students": {s["id"]: {"name": s["name"], "grade": s["grade"]} for s in students}}
    run_id = _store().create(RUNS, doc)
    # Keep the newest; a chosen one is always kept.
    extra = [r for r in runs if not r.get("chosen")][:max(0, len(runs) + 1 - RUNS_KEPT)]
    for r in extra:
        _store().delete(RUNS, r["id"])
    secs = (result.get("stats") or {}).get("seconds")
    current_app.logger.info("scheduler: built %s for %s in %ss (%s)", run_id, year, secs, result.get("status"))
    st = result.get("status")
    placed = result.get("stats") or {}
    if st in ("optimal", "feasible"):
        msg = (f"{doc['name']} is ready, built in {round(secs or 0)} seconds"
               + (f": {placed['met']} of {placed['requests']} requests met." if placed.get("requests") else ".")
               + (" It's the best schedule for this setup." if st == "optimal" else ""))
    else:
        msg = f"{doc['name']} didn't find a schedule: {result.get('message') or st}"
    qs = f"?year={year}" + (f"&draft={draft_of(key)}" if draft_of(key) else "")
    tasks.finish(task["id"], ok=st in ("optimal", "feasible"), message=msg, result={"run": run_id},
                 link=f"/scheduler/run/{run_id}/grid{qs}")
    return run_id


def _run_build(app, task: dict) -> None:
    build_now(task)


def _register():
    from . import tasks

    tasks.runner("build")(_run_build)


_register()


def _run_view(r: dict) -> dict:
    if not r:
        raise Refusal(404, "That build has been deleted.")
    return {**_run_meta(r), "year": r["year"], "result": r.get("result") or {}, "students": r.get("students") or {},
            # Hand changes since the build (schedule_adjust.py), newest last, and
            # the build's figures before them.
            "adjustments": [{k: a.get(k) for k in ("at", "by", "what")} for a in r.get("adjustments") or []],
            "original_stats": r.get("original_stats")}


def _run(run_id: str) -> dict:
    r = _store().get(RUNS, run_id)
    if not r:
        raise Refusal(404, "That build has been deleted.")
    return r


@bp.route("/api/scheduler/runs/<run_id>")
@_guard
def run(run_id):
    return jsonify(_run_view(_run(run_id)))


@bp.route("/api/scheduler/runs/<run_id>/update", methods=["POST"])
@_guard
def update_run(run_id):
    body = request.get_json(silent=True) or {}
    r = _run(run_id)

    def fn(doc):
        if "name" in body:
            doc["name"] = _text(body.get("name"), 80) or doc.get("name", "")
        if "chosen" in body:
            doc["chosen"] = bool(body["chosen"])

    if body.get("chosen"):  # one chosen build a year (and one in each draft)
        for other in _store().query(RUNS, "year", "==", r["year"]):
            if other["id"] != run_id and other.get("chosen") and _space_of(other) == _space_of(r):
                _store().update(RUNS, other["id"], lambda d: {**d, "chosen": False})
    _store().update(RUNS, run_id, fn)
    return jsonify({"run": _run_view(_run(run_id)), **_payload(_space_of(r))})


@bp.route("/api/scheduler/runs/<run_id>/delete", methods=["POST"])
@_guard
def delete_run(run_id):
    r = _run(run_id)
    _store().delete(RUNS, run_id)
    return jsonify(_payload(_space_of(r)))


@bp.route("/api/scheduler/runs/<run_id>/pin", methods=["POST"])
@_guard
def pin_run(run_id):
    """Keep this build's sections where they are (all of them, or the
    courses named) for the next build, which then only fills in around
    them: the way to fix part of a schedule and rework the rest."""
    body = request.get_json(silent=True) or {}
    r = _run(run_id)
    year = r["year"]
    key = _space_of(r)
    _writable(key)
    setup = _setup(key)
    only = set(_ids(body.get("courses"), limit=400))
    what = body.get("what") or ["block", "teacher", "room"]
    pins = {(p["course"], p["section"]): p for p in setup["pins"]}
    known = {c["id"] for c in setup["courses"]}
    for sec in (r.get("result") or {}).get("sections") or []:
        if sec["course"] not in known or (only and sec["course"] not in only):
            continue
        pins[(sec["course"], sec["n"])] = {"course": sec["course"], "section": sec["n"],
                                           "block": sec["block"] if "block" in what else "",
                                           "teacher": sec["teacher"] if "teacher" in what else "",
                                           "room": sec.get("room", "") if "room" in what else ""}
    setup["pins"] = clean_setup("pins", list(pins.values()), setup)
    doc = {k: setup[k] for k in ("blocks", "rooms", "teachers", "courses", "rules", "duties", "pins", "templates",
                                 "options", "export")}
    doc.update(year=year, updated_by=_me()["name"], updated_at=_now())
    _put_setup(key, doc, f"Fixed sections from {r.get('name', 'a build')}")
    return jsonify({**_payload(key), "message": f"{len(setup['pins'])} sections pinned for the next build."})


@bp.route("/api/scheduler/conflicts")
@_guard
def conflicts():
    year = _year(request.args.get("year"))
    key = _space(year)
    setup = _setup(key)
    students = _students(key)
    try:
        rows = schedule_solver.conflict_matrix(problem(setup, students), limit=60)
    except schedule_solver.ProblemError as e:
        raise Refusal(400, str(e))
    return jsonify({"pairs": rows})


# --- Exports ----------------------------------------------------------------------------------


def _csv(name: str, header: list[str], rows: list[list]) -> Response:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(header)
    for r in rows:
        w.writerow([_safe(v) for v in r])
    resp = Response(buf.getvalue(), mimetype="text/csv")
    resp.headers["Content-Disposition"] = f'attachment; filename="{name}"'
    return resp


def _safe(v) -> str:
    """No spreadsheet formulas from names people typed."""
    from .cells import safe_cell

    return safe_cell(v)


def _section_id(fmt: str, sec: dict, course: dict) -> str:
    code = course.get("bb_code") or course.get("code") or sec["code"]
    try:
        return fmt.format(code=code, n=sec["n"], block=sec["block"])
    except (KeyError, IndexError, ValueError):
        return f"{code}-{sec['n']}"


def _columns(setup: dict, kind: str) -> list[dict]:
    return setup["export"]["columns"][kind]


def _first_last(s: dict) -> tuple[str, str]:
    if s.get("first_name") or s.get("last_name"):
        return s.get("first_name", ""), s.get("last_name", "")
    parts = (s.get("name") or "").rsplit(" ", 1)
    return (parts[0], parts[1]) if len(parts) == 2 else (parts[0], "")


@bp.route("/api/scheduler/export/requests.csv")
@_guard
def export_requests():
    year = _year(request.args.get("year"))
    key = _space(year)
    setup = _setup(key)
    ex = setup["export"]
    cmap = {c["id"]: c for c in setup["courses"]}
    cols = _columns(setup, "requests")
    rows = []
    for s in sorted(_students(key), key=lambda s: (-s["grade"], s["name"].lower())):
        first, last = _first_last(s)
        rank = 0
        for q in s["requests"]:
            for i, cid in enumerate([q["course"]] + q["alternates"]):
                c = cmap.get(cid)
                if not c:
                    continue
                rank += 1
                vals = {"host_id": s.get("host_id", ""), "canvas_id": s.get("canvas_id") or "", "first_name": first,
                        "last_name": last, "name": s["name"], "email": s.get("email", ""), "grade": s["grade"] or "",
                        "school_year": ex["school_year"], "level": ex["level"],
                        "course_code": c.get("bb_code") or c["code"], "course_title": c["name"],
                        "alternate": "Y" if i else "N",
                        "alternate_for": (cmap[q["course"]].get("bb_code") or cmap[q["course"]]["code"]) if i else "",
                        "priority": "Required" if q["required"] else "Elective", "rank": rank}
                rows.append([c["value"] if c["field"] == "fixed" else vals.get(c["field"], "") for c in cols])
    return _csv(f"course-requests-{year}.csv", [c["header"] for c in cols], rows)


@bp.route("/api/scheduler/runs/<run_id>/export/<kind>.csv")
@_guard
def export_run(run_id, kind):
    r = _run(run_id)
    year = r["year"]
    setup = _setup(_space_of(r))
    ex = setup["export"]
    result = r.get("result") or {}
    secs = result.get("sections") or []
    if not secs:
        raise Refusal(400, "This build has no schedule to export.")
    cmap = {c["id"]: c for c in setup["courses"]}
    tmap = {t["id"]: t for t in setup["teachers"]}
    bmap = {b["id"]: b for b in setup["blocks"]}
    rmap = {x["id"]: x for x in setup["rooms"]}
    sid_of = {s["id"]: _section_id(ex["section_format"], s, cmap.get(s["course"]) or {}) for s in secs}
    stamp = re.sub(r"[^A-Za-z0-9]+", "-", r.get("name") or "build").strip("-").lower()
    if kind == "sections":
        cols = _columns(setup, "sections")
        rows = []
        for s in secs:
            c, t = cmap.get(s["course"]) or {}, tmap.get(s["teacher"]) or {}
            vals = {"section_identifier": sid_of[s["id"]], "course_code": c.get("bb_code") or s["code"],
                    "course_title": s["name"], "section_number": s["n"], "school_year": ex["school_year"],
                    "duration": ex["terms"].get(s["term"], s["term"]), "level": ex["level"],
                    "block": (bmap.get(s["block"]) or {}).get("name", s["block"]), "block_id": s["block"],
                    "day": (bmap.get(s["block"]) or {}).get("day", ""), "teacher_name": s.get("teacher_name", ""),
                    "teacher_host_id": t.get("host_id", ""), "teacher_email": t.get("email", ""),
                    "room": (rmap.get(s.get("room")) or {}).get("name", s.get("room", "")),
                    "capacity": s.get("capacity", ""), "enrolled": s.get("size", len(s.get("students") or [])),
                    "schedule_set": ex.get("schedule_set", "")}
            rows.append([col["value"] if col["field"] == "fixed" else vals.get(col["field"], "") for col in cols])
        return _csv(f"sections-{year}-{stamp}.csv", [c["header"] for c in cols], rows)
    if kind == "enrollments":
        cols = _columns(setup, "enrollments")
        people = {s["id"]: s for s in _students(_space_of(r))}
        rows = []
        for s in secs:
            terms = ex["year_terms"] if s["term"] == "Y" and ex["year_terms"] else [ex["terms"].get(s["term"], s["term"])]
            for st_id in s.get("students") or []:
                p = people.get(st_id) or {"id": st_id, **((r.get("students") or {}).get(st_id) or {"name": st_id})}
                first, last = _first_last(p)
                for term in terms:
                    vals = {"host_id": p.get("host_id", ""), "canvas_id": p.get("canvas_id") or "",
                            "first_name": first, "last_name": last, "name": p.get("name", ""),
                            "email": p.get("email", ""), "grade": p.get("grade") or "",
                            "school_year": ex["school_year"], "term": term, "level": ex["level"],
                            "section_identifier": sid_of[s["id"]],
                            "course_code": (cmap.get(s["course"]) or {}).get("bb_code") or s["code"],
                            "course_title": s["name"], "block": (bmap.get(s["block"]) or {}).get("name", s["block"])}
                    rows.append([col["value"] if col["field"] == "fixed" else vals.get(col["field"], "") for col in cols])
        return _csv(f"enrollments-{year}-{stamp}.csv", [c["header"] for c in cols], rows)
    if kind == "grid":
        # The master schedule as people read it: a row per teacher, a column per block.
        blocks = setup["blocks"]
        by = {}
        for s in secs:
            by.setdefault(s["teacher"], {}).setdefault(s["block"], []).append(
                s["name"] + (f" ({(rmap.get(s.get('room')) or {}).get('name', '')})" if s.get("room") else ""))
        for d in result.get("duties") or []:
            for t in d.get("staff") or []:
                by.setdefault(t, {}).setdefault(d["block"], []).append(d["name"])
        rows = [[(tmap.get(t) or {}).get("name", t)] + ["; ".join(by[t].get(b["id"], [])) for b in blocks]
                for t in sorted(by, key=lambda t: (tmap.get(t) or {}).get("name", t))]
        return _csv(f"master-schedule-{year}-{stamp}.csv", ["Teacher"] + [b["name"] for b in blocks], rows)
    raise Refusal(404, "There's no export by that name.")


@bp.route("/api/scheduler/runs/<run_id>/blackbaud-check")
@_guard
def blackbaud_check(run_id):
    """Will this build's files import into Blackbaud? What its Data import
    needs that's missing here, and (if Blackbaud is connected, read only)
    names Blackbaud won't recognise. Nothing is sent to Blackbaud."""
    r = _run(run_id)
    setup = _setup(_space_of(r))
    ex = setup["export"]
    secs = (r.get("result") or {}).get("sections") or []
    if not secs:
        raise Refusal(400, "This build has no schedule to check.")
    cmap = {c["id"]: c for c in setup["courses"]}
    people = {s["id"]: s for s in _students(_space_of(r))}
    problems = []

    def add(level, text, items=()):
        items = list(items)
        problems.append({"level": level, "text": text, "items": items[:30], "more": max(0, len(items) - 30)})

    # The files' columns against Blackbaud's layouts.
    for kind, need in (("sections", BB_LAYOUTS["sections-code"]), ("enrollments", BB_LAYOUTS["enrollments-host"])):
        headers = {c["header"] for c in _columns(setup, kind)}
        missing = [h for h, _ in need["columns"] if h not in headers]
        if missing:
            add("error", f"The {kind} file doesn't have the columns Blackbaud's {need['name']} needs: {', '.join(missing)}. "
                         "Use the Blackbaud layout on the Export tab.")
        allowed = {h for lay in BB_LAYOUTS.values() if lay["kind"] == kind for h, _ in lay["columns"]}
        extra = [h for h in (c["header"] for c in _columns(setup, kind)) if h not in allowed]
        if extra and not missing:
            add("warn", f"The {kind} file has columns Blackbaud's layout doesn't list. If the import refuses them, "
                        "use the Blackbaud layout on the Export tab:", extra)
    for name, value in (("School year", ex["school_year"]), ("School level", ex["level"])):
        if not str(value).strip():
            add("error", f"{name} is empty on the Export tab.")
    used_terms = sorted({s["term"] for s in secs})
    term_names = [ex["terms"].get(t, "") for t in used_terms]
    if any(not t.strip() for t in term_names):
        add("error", "A term name is empty on the Export tab.")
    if any(c["field"] == "schedule_set" for c in _columns(setup, "sections")) and not ex.get("schedule_set", "").strip():
        add("error", "The sections file has a schedule set column, but the schedule set is empty on the Export tab.")
    ids = {}
    for sec in secs:
        ids.setdefault(_section_id(ex["section_format"], sec, cmap.get(sec["course"]) or {}), []).append(sec)
    dupes = [f"{k} ({len(v)} sections)" for k, v in ids.items() if len(v) > 1]
    if dupes:
        add("error", "Section identifiers must be different, but some repeat. Add {n} to the section identifier on the Export tab.", dupes)
    no_code = sorted({sec["name"] for sec in secs if not ((cmap.get(sec["course"]) or {}).get("bb_code") or sec.get("code"))})
    if no_code:
        add("error", "Courses with no course code (Blackbaud matches sections on it):", no_code)
    no_teacher = sorted({f"{sec['name']} {sec['n']}" for sec in secs if not sec.get("teacher")})
    if no_teacher:
        add("warn", "Sections with no teacher (the import doesn't set teachers; add them in Blackbaud):", no_teacher)
    enrolled = {st for sec in secs for st in sec.get("students") or []}
    no_id = sorted((people.get(st) or {"name": st}).get("name", st) for st in enrolled if not (people.get(st) or {}).get("host_id"))
    if no_id:
        add("error", f"{len(no_id)} of {len(enrolled)} students have no student ID (host ID), so their enrollments can't "
                     "import. On the Students tab, “Fill in IDs and codes from Blackbaud” takes them from Canvas.", no_id)

    checked = False
    from . import blackbaud as bb

    if bb.on() and bb.connection():
        try:
            rd = bb.reader()
            years = [str(y.get("school_year_label") or "") for y in rd.values("/v1/years")]
            if ex["school_year"] not in years:
                add("error", f"Blackbaud has no school year “{ex['school_year']}”. Its years include: "
                             + ", ".join(y for y in years[-4:] if y) + ".")
            lv = [x["name"] for x in bb.levels(rd)]
            if ex["level"] not in lv:
                add("error", f"Blackbaud has no school level “{ex['level']}”. Its levels: {', '.join(lv)}.")
            if ex["school_year"] in years:
                bb_terms = {t["name"] for t in bb.terms(rd, ex["school_year"])}
                unknown = sorted({t for t in term_names + list(ex["year_terms"]) if t and t not in bb_terms})
                if unknown and bb_terms:
                    add("warn", "Term names Blackbaud doesn't have for " + ex["school_year"] + " (check the names on the "
                                "Export tab against Blackbaud's terms: " + ", ".join(sorted(bb_terms)) + "):", unknown)
            from .rosters import config as rosters_config

            label_now = bb.year_label(rd, _year_label(_this_year_first()))
            known = {sec["code"] for sec in bb.academic_rosters(rd, label_now, rosters_config()["levels"]) if sec.get("code")}
            new_codes = sorted({(cmap.get(sec["course"]) or {}).get("bb_code") or sec.get("code") or "" for sec in secs} - known - {""})
            if known and new_codes:
                add("warn", "Course codes not in Blackbaud's classes this year. New courses must be added in Blackbaud "
                            "before their sections import:", new_codes)
            checked = True
        except bb.BlackbaudError as e:
            add("warn", "Couldn't check against Blackbaud: " + e.message)
    errors = sum(1 for p in problems if p["level"] == "error")
    return jsonify({"problems": problems, "errors": errors, "warnings": len(problems) - errors,
                    "checked_blackbaud": checked, "sections": len(secs), "students": len(enrolled)})


def _this_year_first() -> int:
    from . import planner

    return planner.year_of(planner._today())


# --- Does a plan fit? (the 4-year planner asks) -----------------------------------------------


def build_for(year: str) -> dict | None:
    """The build a plan for `year` is checked against: the one chosen for
    the year, otherwise the newest that produced a schedule."""
    # Only the year's own builds: never one made in a draft.
    runs = [r for r in _store().query(RUNS, "year", "==", year)
            if (r.get("result") or {}).get("sections") and _space_of(r) == year]
    if not runs:
        return None
    chosen = [r for r in runs if r.get("chosen")]
    return (chosen or sorted(runs, key=lambda r: r.get("at", ""), reverse=True))[0]


def fit_years() -> list[str]:
    """School years with a schedule to check plans against."""
    years = {r.get("year") for r in _store().all(RUNS)
             if (r.get("result") or {}).get("sections") and _space_of(r) == r.get("year")}
    return sorted(y for y in years if y)


def check_plan(year: str, plan_courses: list[dict], core: set[str], subject_of) -> dict:
    """Whether a plan's courses for `year` fit the schedule: a section of
    each, with a seat, none meeting at once. Core courses are placed first;
    for any that can't be, why, and courses in the same subject that would
    fit instead. `subject_of(code, name)` gives a course's planner subject."""
    run = build_for(year)
    if not run:
        return {"year": year, "build": None}
    setup = _setup(year)
    lookup = _course_lookup(setup)
    cmap = {c["id"]: c for c in setup["courses"]}
    bmap = {b["id"]: b for b in setup["blocks"]}
    order = {b["id"]: i for i, b in enumerate(setup["blocks"])}
    rmap = {r["id"]: r["name"] for r in setup["rooms"]}
    secs = run["result"]["sections"]
    by_course: dict[str, list[dict]] = {}
    for s in secs:
        by_course.setdefault(s["course"], []).append(s)

    wanted, not_offered, seen = [], [], set()
    for pc in plan_courses:
        if pc.get("summer") or pc.get("provider"):
            continue
        cid = lookup.get((pc.get("code") or "").lower()) or lookup.get((pc.get("name") or "").lower())
        name = pc.get("name") or pc.get("code") or "?"
        if not cid or cid not in by_course:
            not_offered.append(name)
            continue
        if cid in seen:
            continue
        seen.add(cid)
        subject = pc.get("subject") or subject_of(pc.get("code") or "", name)
        wanted.append({"course": cid, "name": cmap[cid]["name"], "subject": subject, "core": subject in core})
    wanted.sort(key=lambda w: (not w["core"], len(by_course[w["course"]])))

    def slots(s):
        return {(s["block"], t) for t in schedule_solver.TERMS[s["term"]]}

    def seats(s):
        return s.get("capacity", 0) - s.get("size", len(s.get("students") or []))

    # A small search: every way of placing each course (or leaving it out),
    # keeping the arrangement that places the most (core first).
    best = {"score": (-1, -1, -1), "pick": {}}

    def search(i, used, pick, score):
        if i == len(wanted):
            if score > best["score"]:
                best["score"], best["pick"] = score, dict(pick)
            return
        # Stop when even placing everything left can't beat the best so far.
        if (score[0] + sum(1 for w in wanted[i:] if w["core"]), score[1] + len(wanted) - i) < best["score"][:2]:
            return
        w = wanted[i]
        for s in sorted(by_course[w["course"]], key=lambda s: -seats(s)):
            if seats(s) <= 0 or slots(s) & used:
                continue
            pick[w["course"]] = s
            search(i + 1, used | slots(s), pick, (score[0] + w["core"], score[1] + 1, score[2] + min(seats(s), 5)))
            del pick[w["course"]]
        search(i + 1, used, pick, score)

    search(0, set(), {}, (0, 0, 0))
    pick = best["pick"]
    used = set().union(*(slots(s) for s in pick.values())) if pick else set()

    def where(s):
        b = bmap.get(s["block"]) or {}
        return {"course": s["course"], "name": s["name"], "section": s["n"], "block": s["block"],
                "block_name": b.get("name", s["block"]), "day": b.get("day", ""), "term": s["term"],
                "teacher": s.get("teacher_name", ""), "room": rmap.get(s.get("room"), ""), "seats_left": seats(s)}

    def step(c):  # "L201" -> ("L", 201), from the information system's code or ours
        for code in (c.get("bb_code"), c.get("code")):
            m = re.fullmatch(r"([A-Za-z]+)\s?-?(\d+)", code or "")
            if m:
                return m.group(1).upper(), int(m.group(2))
        return None

    def below(c, than):
        a, b = step(c), step(than)
        return bool(a and b and a[0] == b[0] and a[1] < b[1])

    def subject(c):  # by our code, or the information system's
        found = subject_of(c.get("code", ""), c.get("name", ""))
        return subject_of(c["bb_code"], c.get("name", "")) if found == "electives" and c.get("bb_code") else found

    placed = sorted((where(s) for s in pick.values()), key=lambda x: (order.get(x["block"], 99), x["term"]))
    unplaced = []
    for w in wanted:
        if w["course"] in pick:
            continue
        why = []
        for s in sorted(by_course[w["course"]], key=lambda s: order.get(s["block"], 99)):
            b = (bmap.get(s["block"]) or {}).get("name", s["block"])
            clash = next((p for p in pick.values() if slots(p) & slots(s)), None)
            if seats(s) <= 0:
                why.append(f"{b}: full")
            elif clash:
                why.append(f"{b}: {clash['name']}")
        # Others in the subject with a seat in a block still free.
        options = []
        for cid, ss in by_course.items():
            c = cmap.get(cid) or {}
            if cid == w["course"] or cid in pick or subject(c) != w["subject"]:
                continue
            if below(c, cmap[w["course"]]):
                continue  # not a step back down a sequence (Spanish 1 for Advanced Spanish)
            s = next((s for s in ss if seats(s) > 0 and not (slots(s) & used)), None)
            if s:
                options.append(where(s))
        unplaced.append({**w, "reason": "meets in " + "; ".join(why) + "." if why else "",
                         "options": options[:4]})
    free = [bmap[b]["name"] for b in sorted(bmap, key=lambda b: order[b])
            if not any(b == u[0] for u in used)]
    return {"year": year, "build": {"name": run.get("name", ""), "at": run.get("at", ""), "chosen": bool(run.get("chosen"))},
            "fits": not unplaced and not not_offered, "placed": placed, "unplaced": unplaced,
            "not_offered": not_offered, "free_blocks": free}
