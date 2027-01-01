"""Student support: every student across every current course.

Reads each course the way the course view does (as the signed-in staff
member, whose Canvas role must let them read all courses), runs the same
per-course analysis, and combines the results by student. Nothing is
written down; the combined result is kept in memory for a few minutes.
"""

from __future__ import annotations

import threading
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime

from . import readiness, tags
from .analytics import FLAG_LABELS, build_insights
from .canvas import CanvasClient, CanvasError, CanvasPermissionError
from .config import SchoolSettings
from .sources import LiveCanvasSource, parse_time

PARALLEL_COURSES = 10     # courses read at once (each in three lanes: see LiveCanvasSource.fetch_course)
CACHE_SECONDS = 600       # a read this recent is used as it is
STALE_SECONDS = 3600      # one up to an hour old is shown straight away while the page reads Canvas again
CACHE_MAX = 20


@dataclass
class SchoolData:
    students: dict[int, dict] = field(default_factory=dict)
    courses: list[dict] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    fetched_at: float = 0.0
    canvas_requests: int = 0
    # Every differentiation tag in each course, with its members (tags.py).
    course_tags: dict[int, list[dict]] = field(default_factory=dict)
    # Held while changing tags, so two changes don't interleave.
    lock: threading.Lock = field(default_factory=threading.Lock, repr=False)
    # The Mondays of the last twenty weeks; each student's course has its weeks
    # (patterns.py) under "weekly". Only ever in this memory, never written down.
    weeks: list = field(default_factory=list)


def current_courses(client: CanvasClient, account_id: str, now: datetime) -> list[dict]:
    """Published courses with students, in a term that's in progress."""
    courses = client.get_all(
        f"/accounts/{account_id}/courses",
        {
            "with_enrollments": "true",
            "published": "true",
            "state[]": ["available"],
            "include[]": ["term", "total_students", "teachers"],
        },
    )

    def term_state(c: dict) -> str:
        term = c.get("term") or {}
        start, end = parse_time(term.get("start_at")), parse_time(term.get("end_at"))
        if start is None and end is None:
            return "undated"
        if (start is None or start <= now) and (end is None or now <= end):
            return "current"
        return "other"

    # Only terms with dates covering today. Undated terms (Canvas's Default
    # Term, where sandboxes and test courses usually sit) are never included.
    out = []
    for c in courses:
        if (c.get("total_students") or 0) <= 0 or term_state(c) != "current":
            continue
        # A course can have its own dates inside the term (a fall semester
        # course in a year-long term): it's "active" while those cover today.
        start, end = parse_time(c.get("start_at")), parse_time(c.get("end_at"))
        ended = bool(end and end < now)
        not_started = bool(start and start > now)
        out.append({"id": c["id"], "name": c.get("name") or "", "code": c.get("course_code") or "",
                    "term": ((c.get("term") or {}).get("name") or "No term"),
                    "teachers": [t.get("display_name") or "" for t in c.get("teachers") or [] if t.get("display_name")],
                    "active": not (ended or not_started),
                    "dates_note": ("Ended " + end.date().isoformat()) if ended else
                                  ("Starts " + start.date().isoformat()) if not_started else ""})
    return out


def _course_result(make_client, course: dict, settings: SchoolSettings, now: datetime, weeks: list | None = None):
    client = make_client()
    source = LiveCanvasSource(client)
    data = source.fetch_course(course["id"])
    result = build_insights(data, settings, now, group="all", tag="all", period=None)
    if weeks:
        from zoneinfo import ZoneInfo

        from .patterns import course_weeks

        result["weekly"] = course_weeks(data, weeks, ZoneInfo(settings.timezone))
    for t in source.tag_catalog:
        t["label"] = tags.label(t["set"], t["name"])
    # Report card readiness for every grading period (by its title, so the
    # same period lines up across courses), from the same read.
    result["readiness"] = {p["label"]: readiness.summary(readiness.check(data, p["key"], now))
                           for p in readiness.periods(data, now)}
    result["report_period"] = next(p["label"] for p in readiness.periods(data, now)
                                   if p["key"] == readiness.report_period(readiness.periods(data, now), now))
    return result, client.requests_made, source.tag_catalog


def build_school(make_client, account_id: str, settings: SchoolSettings, now: datetime, on_progress=None) -> SchoolData:
    from zoneinfo import ZoneInfo

    from .patterns import weeks_to

    lister = make_client()
    courses = current_courses(lister, account_id, now)
    weeks = weeks_to(now.astimezone(ZoneInfo(settings.timezone)).date())
    school = SchoolData(courses=courses, canvas_requests=lister.requests_made, weeks=weeks)
    say = on_progress or (lambda done, total: None)
    say(0, len(courses))

    with ThreadPoolExecutor(max_workers=PARALLEL_COURSES) as pool:
        futures = {pool.submit(_course_result, make_client, c, settings, now, weeks): c for c in courses}
        finished = {"n": 0}
        lock = threading.Lock()

        def tick(_fut):
            with lock:
                finished["n"] += 1
                say(finished["n"], len(courses))
        for fut in futures:
            fut.add_done_callback(tick)
        results = []
        for fut, course in futures.items():
            try:
                result, made, catalog = fut.result()
                school.canvas_requests += made
                school.course_tags[course["id"]] = catalog
                results.append((course, result))
            except CanvasPermissionError:
                school.skipped.append(course["name"])
            except CanvasError:
                school.skipped.append(course["name"])

    for course, result in sorted(results, key=lambda cr: cr[0]["name"].lower()):
        _add_course(school, course, result)
        course["readiness"] = result["readiness"]
        course["report_period"] = result["report_period"]
    for sid in school.students:
        tags.refresh_student(school, sid)
    school.fetched_at = time.time()
    return school


def _add_course(school: SchoolData, course: dict, result: dict) -> None:
    missing = {r["student_id"]: r for r in result["views"]["all"]["all"]["missing"]["students"]}
    period = next((p["label"] for p in result["periods"] if p["key"] == result["selected"]["period"]), "All year")
    for st in result["students"]["students"]:
        sid = st["student_id"]
        rec = school.students.setdefault(
            sid,
            {"student_id": sid, "name": st["name"], "sortable_name": st["sortable_name"], "tags": set(), "courses": []},
        )
        m = missing.get(sid, {})
        rec["courses"].append(
            {
                "course_id": course["id"],
                "active": course.get("active", True),
                "name": course["name"],
                "code": course["code"],
                "term": course["term"],
                "period": period,
                "current_score": st["current_score"],
                "averages": st["averages"],
                "flags": st["flags"],
                "missing": m.get("missing", 0),
                "recent_missing": m.get("recent_missing", 0),
                "late": m.get("late", 0),
                "comment_count": st["comment_count"],
                "feedback": st["feedback"],
                "weekly": (result.get("weekly") or {}).get(sid),
            }
        )


# How much each flag counts toward a student's place in the list. Grades,
# missing work and nothing turned in outweigh a dip in scores or late work,
# which fire often and on their own rarely mean a student is in trouble.
FLAG_WEIGHTS = {"low_grade": 3, "low_summative": 3, "missing": 3, "inactive": 3, "declining": 1, "often_late": 1}


def terms(school: SchoolData) -> list[dict]:
    """The terms the current courses are in, biggest first."""
    counts: dict[str, int] = {}
    for c in school.courses:
        counts[c["term"]] = counts.get(c["term"], 0) + 1
    return [{"name": n, "courses": k} for n, k in sorted(counts.items(), key=lambda t: (-t[1], t[0].lower()))]


def in_term(rec: dict, term: str | None) -> dict | None:
    """The student with only their courses in this term (None if they have none)."""
    if not term:
        return rec
    courses = [c for c in rec["courses"] if c["term"] == term]
    return {**rec, "courses": courses} if courses else None


def summary(rec: dict) -> dict:
    """One student's row in the school list (no feedback text)."""
    by_flag: dict[str, list[str]] = {}
    for c in rec["courses"]:
        for f in c["flags"]:
            by_flag.setdefault(f["key"], []).append(c["name"])
    scores = [c["current_score"] for c in rec["courses"] if c["current_score"] is not None]
    lowest = min(rec["courses"], key=lambda c: c["current_score"] if c["current_score"] is not None else 1e9)
    order = sorted(by_flag, key=lambda k: (-FLAG_WEIGHTS.get(k, 1), -len(by_flag[k])))
    return {
        "student_id": rec["student_id"],
        "name": rec["name"],
        "sortable_name": rec["sortable_name"],
        "tags": sorted(rec["tags"], key=str.lower),
        "course_count": len(rec["courses"]),
        "flags": [{"key": k, "label": FLAG_LABELS[k], "courses": by_flag[k]} for k in order],
        "concern": sum(FLAG_WEIGHTS.get(k, 1) * len(v) for k, v in by_flag.items()),
        "flag_count": sum(len(v) for v in by_flag.values()),
        "flagged_courses": sum(1 for c in rec["courses"] if c["flags"]),
        "lowest_grade": min(scores) if scores else None,
        "lowest_course": lowest["name"] if scores else None,
        "recent_missing": sum(c["recent_missing"] for c in rec["courses"]),
        "missing": sum(c["missing"] for c in rec["courses"]),
        "late": sum(c["late"] for c in rec["courses"]),
    }


def concern_order(row: dict) -> tuple:
    """Most concerning first: weighted flags, then lowest grade."""
    grade = row["lowest_grade"] if row["lowest_grade"] is not None else 101
    return (-row["concern"], grade, row["sortable_name"].lower())


def detail(rec: dict) -> dict:
    """Everything about one student, course by course."""
    courses = sorted(({k: v for k, v in c.items() if k != "weekly"} for c in rec["courses"]),
                     key=lambda c: (-len(c["flags"]), c["name"].lower()))
    return {**summary(rec), "courses": courses}


# --- Memory cache, per staff member and account -----------------------------

_cache: "OrderedDict[tuple[str, str], SchoolData]" = OrderedDict()
_lock = threading.Lock()
_building: dict[tuple[str, str], threading.Lock] = {}
_progress: dict[tuple[str, str], dict] = {}


def progress(key: tuple[str, str]) -> dict | None:
    """How far this person's read of every course has got, while it runs: {"done", "total", "started"}."""
    with _lock:
        p = _progress.get(key)
        return dict(p) if p else None


def note_progress(key: tuple[str, str], done: int, total: int) -> None:
    with _lock:
        p = _progress.setdefault(key, {"started": time.time()})
        p.update(done=done, total=total)


def is_stale(data: SchoolData) -> bool:
    return time.time() - data.fetched_at >= CACHE_SECONDS


def get_school(key: tuple[str, str], build, fresh: bool = False, stale_ok: bool = False) -> SchoolData:
    """The cached school data for this person, building it at most once at a
    time per person (a second tab waits for the first instead of re-reading
    every course). With stale_ok, a read up to an hour old comes back straight away (is_stale says so, and the
    page then asks for a fresh one in the background)."""
    with _lock:
        hit = _cache.get(key)
        if hit and not fresh and time.time() - hit.fetched_at < CACHE_SECONDS:
            return hit
        if hit and not fresh and stale_ok and time.time() - hit.fetched_at < STALE_SECONDS:
            return hit
        building = _building.setdefault(key, threading.Lock())
    with building:
        with _lock:
            hit = _cache.get(key)
            if hit and not fresh and time.time() - hit.fetched_at < CACHE_SECONDS:
                return hit
        try:
            school = build()
        finally:
            with _lock:
                _progress.pop(key, None)
        with _lock:
            _cache[key] = school
            _cache.move_to_end(key)
            while len(_cache) > CACHE_MAX:
                _cache.popitem(last=False)
        return school


def forget_all() -> None:
    with _lock:
        _cache.clear()
