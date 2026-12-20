"""The views, as pure functions of course data.

No I/O here, so every rule can be tested with plain objects and reused by any
data source.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import replace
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
        # How the class did: each graded score as a percentage, without names.
        pts = a.points_possible
        spread = sorted(round(s.score / pts * 100, 1) for s in graded if s.score is not None and pts) if pts else []
        waits = [_days(now - s.submitted_at) for s in awaiting if s.submitted_at]
        all_turnaround += turnaround
        graded_total += len(graded)
        commented_total += commented
        rows.append(
            {
                "assignment_id": a.id,
                "name": a.name,
                "kind": a.kind,
                "url": a.html_url,
                "due_at": _iso(a.latest_due),
                "submitted": len(submitted),
                "graded": len(graded),
                "awaiting": len(awaiting),
                "oldest_wait_days": max(waits) if waits else None,
                "median_turnaround_days": median(turnaround) if turnaround else None,
                "with_comments": commented,
                "spread": spread,
                "median_pct": median(spread) if spread else None,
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
    tag_ids = {t.id for t in data.diff_tags}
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
            rec["missing"].append(
                {"assignment_id": a.id, "name": a.name, "kind": a.kind, "url": a.html_url, "due_at": _iso(due), "_due": due}
            )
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
                "diff_tags": [f"tag:{t}" for t in st.diff_tag_ids if t in tag_ids],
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
        "kind": a.kind,
        "url": a.html_url,
        "due_at": _iso(a.latest_due),
        "submission_types": list(a.submission_types),
        "reason": reason,
        **extra,
    }


# --- Tags ------------------------------------------------------------------

TAG_PREFIX = re.compile(r"^\s*\((S|F)\)\s*", re.IGNORECASE)
OTHER_TAG = re.compile(r"^\s*\([A-Za-z]{1,3}\)")
KIND_LABELS = {"S": "Summative", "F": "Formative"}


def assignment_kind(name: str, group_name: str, settings: SchoolSettings) -> str | None:
    """Summative or formative, from the title first, then the group's name."""
    s_rx = re.compile(settings.summative_pattern, re.IGNORECASE) if settings.summative_pattern else None
    f_rx = re.compile(settings.formative_pattern, re.IGNORECASE) if settings.formative_pattern else None
    texts = [name, group_name]
    # A title that starts with some other tag, like "(R) Upcoming summative
    # work" for a reminder, is labelled already: don't read words in it.
    tag = OTHER_TAG.match(name or "")
    if tag and not (s_rx and s_rx.search(tag.group(0))) and not (f_rx and f_rx.search(tag.group(0))):
        texts = [group_name]
    for text in texts:
        if s_rx and s_rx.search(text or ""):
            return "S"
        if f_rx and f_rx.search(text or ""):
            return "F"
    return None


def tag_assignments(data: CourseData, settings: SchoolSettings) -> tuple[CourseData, list[dict], dict[int, list[str]]]:
    """Mark each assignment's kind, strip "(S)"/"(F)" from titles, and list
    the tags worth offering: All work, Summative, Formative, then each
    assignment group that has graded work."""
    group_names = {g.id: g.name for g in data.groups}
    assignments, tags_by_id = [], {}
    for a in data.assignments:
        kind = assignment_kind(a.name, group_names.get(a.group_id, ""), settings)
        a = replace(a, kind=kind, name=TAG_PREFIX.sub("", a.name) or a.name)
        assignments.append(a)
        keys = ["all"]
        if kind:
            keys.append(f"kind:{kind}")
        if a.group_id in group_names:
            keys.append(f"group:{a.group_id}")
        tags_by_id[a.id] = keys

    counted = [a for a in assignments if _counts_toward_work(a)]
    tags = [{"key": "all", "label": "All work", "type": "all", "count": len(counted)}]
    for kind in ("S", "F"):
        n = sum(1 for a in counted if a.kind == kind)
        if n:
            tags.append({"key": f"kind:{kind}", "label": KIND_LABELS[kind], "type": "kind", "count": n})
    kind_sets = {frozenset(a.id for a in counted if a.kind == k) for k in ("S", "F")}
    for g in data.groups:
        ids = frozenset(a.id for a in counted if a.group_id == g.id)
        # A group like "Summative Assignments (S)" repeats the Summative chip.
        if ids and ids not in kind_sets:
            tags.append({"key": f"group:{g.id}", "label": g.name, "type": "group", "count": len(ids)})
    return replace(data, assignments=assignments), tags, tags_by_id


# --- Students: support flags and all feedback in one place ----------------

FLAG_LABELS = {
    "missing": "Missing work",
    "low_grade": "Low grade",
    "low_summative": "Low summative average",
    "declining": "Scores dropping",
    "often_late": "Often late",
    "inactive": "Nothing turned in lately",
}


def _pct(score: float | None, points: float | None) -> float | None:
    if score is None or not points:
        return None
    return round(100 * score / points, 1)


def _average(rows: list[dict]) -> float | None:
    """Points earned over points possible, like a gradebook total."""
    scored = [r for r in rows if r["pct"] is not None]
    possible = sum(r["points"] for r in scored)
    return round(100 * sum(r["score"] for r in scored) / possible, 1) if possible else None


def students_view(
    data: CourseData,
    settings: SchoolSettings,
    now: datetime,
    labels: dict[int, str],
    tags_by_id: dict[int, list[str]],
) -> dict:
    counted = {a.id: a for a in data.assignments if _counts_toward_work(a)}
    tag_ids = {t.id for t in data.diff_tags}
    window_start = now - timedelta(days=settings.recent_window_days)
    subs_by_student: dict[int, list[Submission]] = defaultdict(list)
    for s in data.submissions:
        if s.assignment_id in counted:
            subs_by_student[s.user_id].append(s)

    # For the "inactive" flag, only count work Canvas can see turned in:
    # online submissions, or work the teacher has already scored for anyone.
    # (Paper work nobody has graded yet tells us nothing.)
    graded_any = {s.assignment_id for s in data.submissions if s.score is not None}
    knowable = {
        a.id
        for a in counted.values()
        if a.id in graded_any
        or (a.submission_types and not set(a.submission_types) <= set(settings.untracked_submission_types))
    }

    out = []
    for st in data.students:
        rows = []
        late_recent = missing_recent = due_recent = done_recent = 0
        for s in subs_by_student.get(st.id, []):
            a = counted[s.assignment_id]
            due = s.due_at or a.latest_due
            missing = _is_missing(s)
            if due and window_start <= due <= now:
                if s.late and not s.excused:
                    late_recent += 1
                if missing:
                    missing_recent += 1
                if a.id in knowable:
                    due_recent += 1
                    if s.submitted_at or s.score is not None or s.excused:
                        done_recent += 1
            if s.submitted_at and s.submitted_at >= window_start:
                done_recent += 1
            graded = s.workflow_state == "graded" and s.score is not None and not s.excused
            if not (graded or s.comments or s.rubric or missing or s.late):
                continue
            rows.append(
                {
                    "assignment_id": a.id,
                    "name": a.name,
                    "kind": a.kind,
                    "tags": tags_by_id.get(a.id, ["all"]),
                    "url": a.html_url,
                    "due_at": _iso(due),
                    "_sort": due or s.graded_at or s.submitted_at,
                    "score": s.score if graded else None,
                    "points": a.points_possible or 0,
                    "pct": _pct(s.score, a.points_possible) if graded else None,
                    "late": bool(s.late) and not s.excused,
                    "missing": missing,
                    "excused": s.excused,
                    "comments": [
                        {"author": c.author, "text": c.text, "at": _iso(c.at), "by_student": c.by_student}
                        for c in s.comments
                    ],
                    "rubric": [
                        {"criterion": m.criterion, "points": m.points, "comments": m.comments} for m in s.rubric
                    ],
                }
            )
        rows.sort(key=lambda r: r["_sort"] or datetime.min.replace(tzinfo=now.tzinfo), reverse=True)
        for r in rows:
            del r["_sort"]

        averages = {
            "all": _average(rows),
            "S": _average([r for r in rows if r["kind"] == "S"]),
            "F": _average([r for r in rows if r["kind"] == "F"]),
        }
        flags = []

        def flag(key: str, detail: str) -> None:
            flags.append({"key": key, "label": FLAG_LABELS[key], "detail": detail})

        if missing_recent >= settings.missing_flag_threshold:
            flag("missing", f"{missing_recent} missing in the last {settings.recent_window_days} days")
        if st.current_score is not None and st.current_score < settings.low_grade_threshold:
            flag("low_grade", f"Current grade {st.current_score:.0f}%")
        if averages["S"] is not None and averages["S"] < settings.low_summative_threshold:
            flag("low_summative", f"Summative average {averages['S']:.0f}%")
        scored = [r["pct"] for r in rows if r["pct"] is not None]  # newest first
        n = settings.decline_window
        if n > 0 and len(scored) >= 2 * n:
            recent, before = sum(scored[:n]) / n, sum(scored[n : 2 * n]) / n
            if before - recent >= settings.decline_points:
                flag("declining", f"Last {n} scored: {recent:.0f}% on average, down from {before:.0f}%")
        if late_recent >= settings.late_threshold:
            flag("often_late", f"{late_recent} late in the last {settings.recent_window_days} days")
        if due_recent >= 2 and done_recent == 0:
            flag(
                "inactive",
                f"None of the {due_recent} assignments due in the last {settings.recent_window_days} days "
                "has been turned in or scored",
            )

        out.append(
            {
                "student_id": st.id,
                "name": st.name,
                "sortable_name": st.sortable_name,
                "section_ids": [str(sid) for sid in st.section_ids],
                "sections": [labels.get(sid, "") for sid in st.section_ids],
                "diff_tags": [f"tag:{t}" for t in st.diff_tag_ids if t in tag_ids],
                "group_keys": [str(sid) for sid in st.section_ids] + [f"tag:{t}" for t in st.diff_tag_ids],
                "current_score": st.current_score,
                "averages": averages,
                "flags": flags,
                "comment_count": sum(1 for r in rows for c in r["comments"] if not c["by_student"])
                + sum(1 for r in rows for m in r["rubric"] if m["comments"]),
                "feedback": rows,
            }
        )
    out.sort(key=lambda r: (-len(r["flags"]), r["sortable_name"].lower()))
    return {
        "summary": {
            "students": len(out),
            "flagged": sum(1 for r in out if r["flags"]),
            "by_flag": {k: sum(1 for r in out if any(f["key"] == k for f in r["flags"])) for k in FLAG_LABELS},
        },
        "flag_labels": FLAG_LABELS,
        "thresholds": {
            "missing": settings.missing_flag_threshold,
            "window_days": settings.recent_window_days,
            "low_grade": settings.low_grade_threshold,
            "low_summative": settings.low_summative_threshold,
            "decline_points": settings.decline_points,
            "decline_window": settings.decline_window,
            "late": settings.late_threshold,
        },
        "students": out,
    }


# --- Everything for one course ----------------------------------------------


def period_options(data: CourseData, now: datetime) -> list[dict]:
    """"All year" plus each grading period, marking the one in progress."""
    out = [{"key": "all", "label": "All year", "current": False}]
    for p in data.periods:
        current = bool(p.start and p.end and p.start <= now <= p.end)
        out.append({"key": str(p.id), "label": p.title, "current": current, "start": _iso(p.start), "end": _iso(p.end)})
    return out


def default_period(periods: list[dict]) -> str:
    return next((p["key"] for p in periods if p["current"]), "all")


def in_period(data: CourseData, period_key: str) -> CourseData:
    """Only assignments due within the grading period (by their latest due
    date). Work with no due date belongs to no period."""
    if period_key == "all":
        return data
    p = next((p for p in data.periods if str(p.id) == period_key), None)
    if p is None:
        return data
    keep = [
        a
        for a in data.assignments
        if a.latest_due and (p.start is None or a.latest_due >= p.start) and (p.end is None or a.latest_due <= p.end)
    ]
    return replace(data, assignments=keep)


def build_insights(
    data: CourseData,
    settings: SchoolSettings,
    now: datetime,
    group: str | None = None,
    tag: str | None = None,
    period: str | None = "all",
) -> dict:
    """The views for one group of students, one kind of work and one grading
    period. Leave ``group`` or ``tag`` as None to build every combination."""
    periods = period_options(data, now)
    if period is None or not any(p["key"] == period for p in periods):
        period = default_period(periods) if period is None else "all"
    data = in_period(data, period)
    data, tags, tags_by_id = tag_assignments(data, settings)
    labels = section_labels(data.sections, settings.section_label_pattern)
    groups: list[tuple[str, str, set[int], str]] = [("all", "All students", {st.id for st in data.students}, "all")]
    sections = []
    for sec in data.sections:
        members = {st.id for st in data.students if sec.id in st.section_ids}
        if members:
            sections.append((str(sec.id), labels[sec.id], members, "section"))
    if len(sections) > 1:  # one section: "All students" already covers it
        groups += sections
    tag_extra = {}
    for dtag in data.diff_tags:
        members = {st.id for st in data.students if dtag.id in st.diff_tag_ids}
        if members:
            groups.append((f"tag:{dtag.id}", dtag.name, members, "tag"))
            tag_extra[f"tag:{dtag.id}"] = {"short": dtag.short or dtag.name, "set": dtag.set_name}

    want_groups = [g for g in groups if group is None or g[0] == group] or groups[:1]
    want_tags = [t for t in tags if tag is None or t["key"] == tag] or tags[:1]
    views: dict[str, dict] = {}
    for t in want_tags:
        if t["key"] == "all":
            tagged = data
        else:
            tagged = replace(data, assignments=[a for a in data.assignments if t["key"] in tags_by_id[a.id]])
        for key, _, members, _kind in want_groups:
            views.setdefault(key, {})[t["key"]] = {
                "feedback": feedback_view(tagged, members, now),
                "missing": missing_view(tagged, members, settings, now, labels),
                "blind_spots": blind_spot_view(tagged, members, settings, now),
            }
    return {
        "course": {"id": data.id, "name": data.name, "code": data.course_code},
        "groups": [
            {"key": k, "label": label, "students": len(m), "type": kind, **tag_extra.get(k, {})}
            for k, label, m, kind in groups
        ],
        "tags": tags,
        "periods": periods,
        "selected": {"group": want_groups[0][0], "tag": want_tags[0]["key"], "period": period},
        "views": views,
        "students": students_view(data, settings, now, labels, tags_by_id),
        "generated_at": now.isoformat(),
    }
