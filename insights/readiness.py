"""Report card readiness: is a course's Canvas gradebook finished for a
grading period?

Grades don't flow from Canvas to Blackbaud, so teachers copy them over. The
risk is copying from a gradebook that isn't done. For one course and one
grading period this lists, from the course data Insights already reads:

To fix before report cards
- ungraded: turned in but not graded yet.
- blank: past due with no score and not excused (Canvas leaves the grade
  as if the work didn't exist).
- hidden: graded, but the grade isn't posted, so students and families can't
  see it (a manual posting policy).
- unpublished: an unpublished assignment due in the period that would count.

Worth a look
- after: graded after the period ended (only once it has), so a grade copied
  at the end may since have changed.
- undated: published, counts, but has no due date, so it sits in no period.

Only assignments that count toward the final grade are checked, and only
active students. Nothing here writes to Canvas.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from .sources import Assignment, CourseData

FIX = ("ungraded", "blank", "hidden", "unpublished")
LOOK = ("after", "undated")
LABELS = {
    "ungraded": "Turned in, not graded",
    "blank": "Past due, no score",
    "hidden": "Graded, not posted to students",
    "unpublished": "Unpublished, would count",
    "after": "Graded after the period ended",
    "undated": "No due date",
}
NAMES_KEPT = 40          # students listed per assignment
REPORT_SEASON = timedelta(days=21)


def _iso(d: datetime | None) -> str | None:
    return d.isoformat() if d else None


def periods(data: CourseData, now: datetime) -> list[dict]:
    """Each grading period, plus "All year"."""
    out = []
    for p in data.periods:
        out.append({"key": str(p.id), "label": p.title, "start": _iso(p.start), "end": _iso(p.end),
                    "ended": bool(p.end and p.end < now), "current": bool(p.start and p.end and p.start <= now <= p.end)})
    out.append({"key": "all", "label": "All year", "start": None, "end": None, "ended": False, "current": False})
    return out


def report_period(options: list[dict], now: datetime) -> str:
    """The period report cards are most likely about: one that ended in the
    last three weeks, else the one in progress, else all year."""
    recent = [p for p in options if p["ended"] and p["end"] and now - datetime.fromisoformat(p["end"]) <= REPORT_SEASON]
    if recent:
        return max(recent, key=lambda p: p["end"])["key"]
    return next((p["key"] for p in options if p["current"]), "all")


def _counts(a: Assignment) -> bool:
    """Toward the final grade: not left out of it, and graded at all."""
    if not a.counts or a.grading_type == "not_graded":
        return False
    return (a.points_possible or 0) > 0 or a.grading_type in ("pass_fail", "letter_grade", "gpa_scale", "complete_incomplete")


def check(data: CourseData, period_key: str | None, now: datetime) -> dict:
    options = periods(data, now)
    key = period_key if any(p["key"] == period_key for p in options) else report_period(options, now)
    p = next(p for p in options if p["key"] == key)
    start = datetime.fromisoformat(p["start"]) if p["start"] else None
    end = datetime.fromisoformat(p["end"]) if p["end"] else None
    cutoff = min(now, end) if end else now
    within = lambda d: d is not None and (start is None or d >= start) and (end is None or d <= end)  # noqa: E731

    names = {st.id: st.name for st in data.students}
    counted = {a.id: a for a in data.assignments if _counts(a)}
    found: dict[str, dict[int, set[int]]] = {k: {} for k in FIX + LOOK}

    def add(kind: str, a: Assignment, sid: int | None = None) -> None:
        found[kind].setdefault(a.id, set())
        if sid is not None:
            found[kind][a.id].add(sid)

    for a in counted.values():
        if not a.has_due_date and a.published:
            add("undated", a)
        elif not a.published and any(within(d) for d in (a.due_at, *a.all_due_dates)):
            add("unpublished", a)
    for s in data.submissions:
        a = counted.get(s.assignment_id)
        if a is None or not a.published or s.user_id not in names or s.excused:
            continue
        due = s.due_at or a.due_at
        if not within(due):
            continue
        if s.workflow_state in ("submitted", "pending_review"):
            add("ungraded", a, s.user_id)
        elif s.score is None and due <= cutoff:
            add("blank", a, s.user_id)
        elif s.score is not None and s.posted is False:
            add("hidden", a, s.user_id)
        if p["ended"] and s.graded_at and end and s.graded_at > end:
            add("after", a, s.user_id)

    def items(kind: str) -> list[dict]:
        out = []
        for aid, sids in found[kind].items():
            a = counted[aid]
            due = a.due_at or a.latest_due
            people = sorted((names[i] for i in sids), key=str.lower)
            out.append({"assignment": a.name, "url": a.html_url, "due_at": _iso(due), "students": people[:NAMES_KEPT],
                        "count": len(sids)})
        out.sort(key=lambda x: (x["due_at"] or "9999", x["assignment"].lower()))
        return out

    result = {kind: items(kind) for kind in FIX + LOOK}
    counts = {kind: (sum(i["count"] for i in result[kind]) if kind not in ("unpublished", "undated") else len(result[kind]))
              for kind in FIX + LOOK}
    return {
        "period": p, "periods": options, "labels": LABELS, "fix": list(FIX), "look": list(LOOK),
        "counts": counts, "items": result,
        "ready": not any(counts[k] for k in FIX),
        "checked": len(counted),
    }


def summary(full: dict) -> dict:
    """The school-wide view keeps counts and fewer names per course."""
    return {"period": full["period"]["label"], "ready": full["ready"], "counts": full["counts"],
            "items": {k: [{**i, "students": i["students"][:12]} for i in v] for k, v in full["items"].items()}}
