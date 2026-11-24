"""The three views, as pure functions of course data.

No I/O here, so every rule can be tested with plain objects and reused by any
data source.
"""

from __future__ import annotations

import re
from collections import defaultdict
from datetime import datetime, timedelta
from statistics import median

from .config import SchoolSettings
from .sources import Assignment, CourseData, Section, Submission

AWAITING_STATES = {"submitted", "pending_review"}
NEVER_GRADED_TYPES = {"not_graded"}


def _iso(dt: datetime | None) -> str | None:
    return dt.isoformat() if dt else None


def _days(delta: timedelta) -> float:
    return round(delta.total_seconds() / 86400, 1)


def section_labels(sections: list[Section], pattern: str) -> dict[int, str]:
    """Label each section, e.g. "Block 3", using the school's pattern."""
    rx = re.compile(pattern, re.IGNORECASE) if pattern else None
    labels = {}
    for s in sections:
        label = s.name
        if rx:
            for text in (s.sis_id or "", s.name):
                m = rx.search(text)
                if m:
                    label = m.group(1) if m.groups() else m.group(0)
                    break
        labels[s.id] = label
    return labels


def _counts_toward_work(a: Assignment) -> bool:
    return (
        a.published
        and a.grading_type not in NEVER_GRADED_TYPES
        and not NEVER_GRADED_TYPES.intersection(a.submission_types)
    )


def _is_missing(s: Submission) -> bool:
    return not s.excused and (s.missing or s.late_policy_status == "missing")


# --- Grading and feedback ---------------------------------------------------


def feedback_view(data: CourseData, student_ids: set[int], now: datetime) -> dict:
    subs_by_assignment: dict[int, list[Submission]] = defaultdict(list)
    for s in data.submissions:
        if s.user_id in student_ids and not s.excused:
            subs_by_assignment[s.assignment_id].append(s)

    rows = []
    all_turnaround: list[float] = []
    graded_total = commented_total = 0
    for a in data.assignments:
        if not _counts_toward_work(a):
            continue
        subs = subs_by_assignment.get(a.id, [])
        submitted = [s for s in subs if s.submitted_at]
        awaiting = [s for s in subs if s.workflow_state in AWAITING_STATES]
        graded = [s for s in subs if s.workflow_state == "graded"]
        if not submitted and not graded:
            continue
        turnaround = [
            _days(s.graded_at - s.submitted_at)
            for s in graded
            if s.submitted_at and s.graded_at and s.graded_at >= s.submitted_at
        ]
        commented = sum(1 for s in graded if s.teacher_comment_count > 0)
        waits = [_days(now - s.submitted_at) for s in awaiting if s.submitted_at]
        all_turnaround += turnaround
        graded_total += len(graded)
        commented_total += commented
        rows.append(
            {
                "assignment_id": a.id,
                "name": a.name,
                "url": a.html_url,
                "due_at": _iso(a.latest_due),
                "submitted": len(submitted),
                "graded": len(graded),
                "awaiting": len(awaiting),
                "oldest_wait_days": max(waits) if waits else None,
                "median_turnaround_days": median(turnaround) if turnaround else None,
                "with_comments": commented,
            }
        )

    rows.sort(key=lambda r: (-r["awaiting"], -(r["oldest_wait_days"] or 0), r["name"].lower()))
    waits = [r["oldest_wait_days"] for r in rows if r["oldest_wait_days"] is not None]
    return {
        "summary": {
            "awaiting": sum(r["awaiting"] for r in rows),
            "assignments_awaiting": sum(1 for r in rows if r["awaiting"]),
            "oldest_wait_days": max(waits) if waits else None,
            "median_turnaround_days": median(all_turnaround) if all_turnaround else None,
            "graded": graded_total,
            "comment_rate": round(commented_total / graded_total, 3) if graded_total else None,
        },
        "assignments": rows,
    }


# --- Missing and late work --------------------------------------------------


def missing_view(
    data: CourseData, student_ids: set[int], settings: SchoolSettings, now: datetime, labels: dict[int, str]
) -> dict:
    counted = {a.id: a for a in data.assignments if _counts_toward_work(a)}
    window_start = now - timedelta(days=settings.recent_window_days)
    per_student: dict[int, dict] = {
        st.id: {"missing": [], "late": 0} for st in data.students if st.id in student_ids
    }
    for s in data.submissions:
        if s.user_id not in per_student or s.assignment_id not in counted:
            continue
        rec = per_student[s.user_id]
        if _is_missing(s):
            a = counted[s.assignment_id]
            due = s.due_at or a.latest_due
            rec["missing"].append({"assignment_id": a.id, "name": a.name, "url": a.html_url, "due_at": _iso(due), "_due": due})
        elif s.late and not s.excused:
            rec["late"] += 1

    rows = []
    for st in data.students:
        if st.id not in per_student:
            continue
        rec = per_student[st.id]
        items = sorted(rec["missing"], key=lambda m: m["_due"] or datetime.min.replace(tzinfo=now.tzinfo), reverse=True)
        recent = sum(1 for m in items if m["_due"] and window_start <= m["_due"] <= now)
        for m in items:
            del m["_due"]
        rows.append(
            {
                "student_id": st.id,
                "name": st.name,
                "sortable_name": st.sortable_name,
                "sections": [labels.get(sid, "") for sid in st.section_ids],
                "missing": len(items),
                "recent_missing": recent,
                "late": rec["late"],
                "flagged": recent >= settings.missing_flag_threshold,
                "missing_items": items,
            }
        )
    rows.sort(key=lambda r: (not r["flagged"], -r["recent_missing"], -r["missing"], r["sortable_name"].lower()))
    return {
        "summary": {
            "students": len(rows),
            "flagged": sum(1 for r in rows if r["flagged"]),
            "with_missing": sum(1 for r in rows if r["missing"]),
            "missing_total": sum(r["missing"] for r in rows),
            "late_total": sum(r["late"] for r in rows),
            "threshold": settings.missing_flag_threshold,
            "window_days": settings.recent_window_days,
        },
        "students": rows,
    }


# --- Blind spots ------------------------------------------------------------

REASONS = {
    "untracked_type": "Paper or no-submission work: Canvas never marks it missing, and none has been marked by hand.",
    "no_due_date": "No due date: Canvas will never mark it late or missing.",
    "unpublished_past_due": "Unpublished, but its due date has passed.",
}


def blind_spot_view(data: CourseData, student_ids: set[int], settings: SchoolSettings, now: datetime) -> dict:
    untracked = set(settings.untracked_submission_types)
    subs_by_assignment: dict[int, list[Submission]] = defaultdict(list)
    for s in data.submissions:
        if s.user_id in student_ids:
            subs_by_assignment[s.assignment_id].append(s)

    rows = []
    graded_published = 0
    for a in data.assignments:
        due = a.latest_due
        past_due = due is not None and due < now
        if not a.published:
            if past_due:
                rows.append(_blind_row(a, "unpublished_past_due"))
            continue
        if not _counts_toward_work(a) or not (a.points_possible or 0) > 0:
            continue
        graded_published += 1
        if not a.has_due_date:
            rows.append(_blind_row(a, "no_due_date"))
            continue
        types = set(a.submission_types)
        if past_due and types and types <= untracked:
            subs = subs_by_assignment.get(a.id, [])
            marked = sum(1 for s in subs if s.late_policy_status == "missing")
            no_score = sum(1 for s in subs if s.score is None and not s.excused)
            if marked == 0 and no_score > 0:
                rows.append(_blind_row(a, "untracked_type", students_without_score=no_score))

    rows.sort(key=lambda r: (list(REASONS).index(r["reason"]), r["due_at"] or "", r["name"].lower()))
    blind_graded = sum(1 for r in rows if r["reason"] != "unpublished_past_due")
    return {
        "summary": {
            "count": len(rows),
            "by_reason": {k: sum(1 for r in rows if r["reason"] == k) for k in REASONS},
            "graded_assignments": graded_published,
            "tracked_share": round(1 - blind_graded / graded_published, 3) if graded_published else None,
        },
        "reasons": REASONS,
        "assignments": rows,
    }


def _blind_row(a: Assignment, reason: str, **extra) -> dict:
    return {
        "assignment_id": a.id,
        "name": a.name,
        "url": a.html_url,
        "due_at": _iso(a.latest_due),
        "submission_types": list(a.submission_types),
        "reason": reason,
        **extra,
    }


# --- Everything for one course ----------------------------------------------


def build_insights(data: CourseData, settings: SchoolSettings, now: datetime) -> dict:
    """All three views for the whole course and for each section."""
    labels = section_labels(data.sections, settings.section_label_pattern)
    groups: list[tuple[str, str, set[int]]] = [("all", "All sections", {st.id for st in data.students})]
    for sec in data.sections:
        members = {st.id for st in data.students if sec.id in st.section_ids}
        if members:
            groups.append((str(sec.id), labels[sec.id], members))
    if len(groups) == 2:
        groups = groups[:1]  # one section: "All" already covers it

    views = {}
    for key, _, members in groups:
        views[key] = {
            "feedback": feedback_view(data, members, now),
            "missing": missing_view(data, members, settings, now, labels),
            "blind_spots": blind_spot_view(data, members, settings, now),
        }
    return {
        "course": {"id": data.id, "name": data.name, "code": data.course_code},
        "groups": [{"key": k, "label": label, "students": len(m)} for k, label, m in groups],
        "views": views,
        "generated_at": now.isoformat(),
    }
