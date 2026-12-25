"""Lays out a timeline (Gantt chart): which days it covers, and where each bar sits.

Positions are day numbers from the first day shown; the screens (web/src/features/Timeline.tsx) turns
them into widths on screen (the security headers don't allow inline styles).
"""

from __future__ import annotations

from datetime import date, timedelta

from . import dates
from .model import STATUS_LABEL, assignees_of

MAX_WEEKS = 26


def layout(tasks: list[dict], milestones: list[dict], on: date, group_by_project: bool) -> dict:
    spans = []
    for t in tasks:
        start, due = dates.parse(t.get("start")), dates.parse(t.get("due"))
        if start or due:
            spans.append((start or due, due or start))
    first = min([s for s, _ in spans] + [dates.parse(m["date"]) for m in milestones] + [on]) - timedelta(days=3)
    last = max([e for _, e in spans] + [dates.parse(m["date"]) for m in milestones] + [on + timedelta(days=28)])
    begin = dates.week_start(first)
    end = min(dates.week_start(last) + timedelta(days=13), begin + timedelta(weeks=MAX_WEEKS) - timedelta(days=1))
    days = (end - begin).days + 1

    def offset(d: date) -> int:
        return max(0, min(days, (d - begin).days))

    by_id = {t["id"]: t for t in tasks}
    rows, undated = [], []
    groups: dict[str, list[dict]] = {}
    for t in tasks:
        groups.setdefault(t["project"]["key"] if group_by_project else "", []).append(t)
    for key in sorted(groups):
        items = groups[key]
        if group_by_project:
            rows.append({"kind": "group", "key": key, "title": items[0]["project"]["name"]})
        dated = [t for t in items if t.get("start") or t.get("due")]
        dated.sort(key=lambda t: (t.get("start") or t.get("due"), t.get("due") or "", t["number"]))
        for t in _waiting_after_blockers(dated):
            start = dates.parse(t.get("start") or t.get("due"))
            due = dates.parse(t.get("due") or t.get("start"))
            open_ = t["status"] != "done"
            late = open_ and due < on
            blockers = [by_id[i] for i in t.get("waits_on", []) if i in by_id]
            at_risk = open_ and any(
                b["status"] != "done" and (
                    (dates.parse(b.get("due") or b.get("start")) or on) >= start
                    or (b.get("due") and dates.parse(b["due"]) < on))
                for b in blockers)
            rows.append({"kind": "task", "task": t, "key": t["key"], "title": t["title"], "status": t["status"],
                         "status_label": STATUS_LABEL[t["status"]], "assignee": t.get("assignee"), "assignees": assignees_of(t),
                         "start": offset(start), "span": max(1, offset(due + timedelta(days=1)) - offset(start)),
                         "clipped": start < begin or due > end, "late": late, "at_risk": at_risk and not late,
                         "start_iso": start.isoformat(), "due_iso": due.isoformat(),
                         "waits_on": [b["key"] for b in blockers]})
        undated += [t for t in items if not (t.get("start") or t.get("due"))]
    for m in sorted(milestones, key=lambda m: m["date"]):
        d = dates.parse(m["date"])
        if begin <= d <= end:
            rows.append({"kind": "milestone", "name": m["name"], "at": offset(d), "date": dates.long(m["date"])})

    ticks = []
    d = begin
    while d <= end:
        # The first day gets a label unless a month starts within 3 days (the labels would overlap).
        first_shown = d == begin and not any((d + timedelta(days=k)).day == 1 for k in range(1, 4))
        near_month_start = any((d + timedelta(days=k)).day == 1 for k in range(-2, 3)) and d.day != 1
        if d.day == 1 or first_shown or (d.weekday() == 0 and not near_month_start):
            ticks.append({"at": offset(d), "label": str(d.day),
                          "month": d.strftime("%b") if d.day == 1 or first_shown else "", "month_start": d.day == 1})
        d += timedelta(days=1)
    closed = []  # weekends, shaded lightly
    d = begin
    while d <= end:
        if d.weekday() == 5:
            closed.append({"at": offset(d), "span": min(2, days - offset(d))})
        d += timedelta(days=1)
    return {"begin": begin.isoformat(), "days": days, "today": offset(on) if begin <= on <= end else None,
            "rows": rows, "ticks": ticks, "weekends": closed, "undated": undated}


def _waiting_after_blockers(tasks: list[dict]) -> list[dict]:
    """Keep the date order, but put each task right under the first task it waits on,
    so the arrows between them stay short and don't cross other bars."""
    ids = {t["id"] for t in tasks}
    children: dict[str, list[dict]] = {}
    for t in tasks:
        for blocker in t.get("waits_on", []):
            if blocker in ids:
                children.setdefault(blocker, []).append(t)
    out, placed = [], set()

    def emit(t):
        out.append(t)
        placed.add(t["id"])
        for child in children.get(t["id"], []):
            if child["id"] not in placed:
                emit(child)

    for t in tasks:
        if t["id"] not in placed and not any(b in ids and b not in placed for b in t.get("waits_on", [])):
            emit(t)
    out += [t for t in tasks if t["id"] not in placed]  # can't happen without loops, but never drop a task
    return out
