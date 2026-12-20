"""Pretend Canvas work for one demo student's current courses, so a profile's
term at a glance has a term to show: steady work from September, a dip with
some missing work through November, and a recovery after the academic support
plan starts. Invented; only for scripts/demo.py."""

from __future__ import annotations

import random
from datetime import date, datetime, time, timedelta, timezone


def _iso(d: date) -> str:
    return datetime.combine(d, time(23, 59), tzinfo=timezone.utc).isoformat().replace("+00:00", "Z")


def seed(fake, student_id: int, today: date) -> None:
    rng = random.Random(student_id)
    for n, c in enumerate(fake.histories.get(student_id, [])):
        term = c.get("term") or {}
        start = date.fromisoformat((term.get("start_at") or "")[:10] or str(today))
        end = date.fromisoformat((term.get("end_at") or "")[:10] or str(today))
        if c.get("state", "active") != "active" or not (start <= today <= end) or c["id"] in fake.courses:
            continue
        assignments, subs = [], []
        d, k = start + timedelta(days=4 + n), 0
        while d < today:
            k += 1
            aid = c["id"] * 1000 + k
            assignments.append({"id": aid, "name": f"Week {k} work", "due_at": _iso(d), "points_possible": 20,
                                "published": True, "submission_types": ["online_upload"], "grading_type": "points"})
            slump = date(today.year, 10, 26) <= d <= date(today.year, 11, 25) if today.month >= 10 else False
            base = 0.62 if slump and n % 3 != 2 else 0.86
            missing = slump and rng.random() < (0.45 if n % 3 != 2 else 0.1)
            graded = d < today - timedelta(days=3)
            score = None if missing or not graded else round(20 * min(1.0, max(0.3, rng.gauss(base, 0.06))))
            subs.append({"assignment_id": aid, "user_id": student_id, "workflow_state": "graded" if score is not None else "unsubmitted",
                         "score": score, "missing": missing, "late": (not missing) and slump and rng.random() < 0.25,
                         "excused": False, "cached_due_date": _iso(d), "submitted_at": None if missing else _iso(d),
                         "graded_at": _iso(d + timedelta(days=3)) if score is not None else None, "submission_comments": []})
            d += timedelta(days=7 if k % 2 else 5)
        fake.courses[c["id"]] = {"course": {"id": c["id"], "name": c["name"], "course_code": c.get("course_code", "")},
                                 "term": term, "sections": [], "enrollments": [], "assignments": assignments, "submissions": subs,
                                 "groups": [], "grading_periods": [], "categories": [], "cat_groups": {}, "group_users": {}}
