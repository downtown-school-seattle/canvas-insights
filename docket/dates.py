"""Dates the way people at school think about them: in the school's time zone."""

from __future__ import annotations

import calendar
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo


def school_tz() -> ZoneInfo:
    """The school's time zone, from Insights' Settings."""
    from flask import has_app_context

    if has_app_context():
        from insights.settings_store import school

        return ZoneInfo(school().timezone)
    return ZoneInfo("America/Los_Angeles")


def today() -> date:
    return datetime.now(school_tz()).date()


def parse(value: str | None) -> date | None:
    return date.fromisoformat(value) if value else None


def due_group(due: str | None, on: date) -> str:
    """overdue, today, week (the rest of this week), later or none."""
    d = parse(due)
    if d is None:
        return "none"
    if d < on:
        return "overdue"
    if d == on:
        return "today"
    if d <= on + timedelta(days=6 - on.weekday()):
        return "week"
    return "later"


def short(value: str | None, on: date) -> str:
    d = parse(value)
    if d is None:
        return "No date"
    if d == on:
        return "Today"
    if d == on + timedelta(days=1):
        return "Tomorrow"
    if on < d <= on + timedelta(days=6):
        return d.strftime("%a")
    if d.year == on.year:
        return f"{d.strftime('%b')} {d.day}"
    return f"{d.strftime('%b')} {d.day}, {d.year}"


def long(value: str | None) -> str:
    d = parse(value)
    return f"{d.strftime('%a, %b')} {d.day}, {d.year}" if d else ""


def week_start(d: date) -> date:
    return d - timedelta(days=d.weekday())


def ago(when: datetime | None, now: datetime) -> str:
    if when is None:
        return ""
    if when.tzinfo is None:
        from datetime import timezone
        when = when.replace(tzinfo=timezone.utc)
    seconds = (now - when).total_seconds()
    if seconds < 60:
        return "just now"
    if seconds < 3600:
        return f"{int(seconds // 60)} min ago"
    local = when.astimezone(school_tz())
    local_now = now.astimezone(school_tz())
    if local.date() == local_now.date():
        return local.strftime("%-I:%M %p").lower()
    if (local_now.date() - local.date()).days < 7:
        return local.strftime("%a %-I:%M %p").replace("AM", "am").replace("PM", "pm")
    return f"{local.strftime('%b')} {local.day}"


def next_due(due: str, repeat: str) -> str:
    """The next due date for a repeating task."""
    d = date.fromisoformat(due)
    if repeat == "weekdays":
        d += timedelta(days=1)
        while d.weekday() >= 5:
            d += timedelta(days=1)
    elif repeat == "weekly":
        d += timedelta(days=7)
    elif repeat == "biweekly":
        d += timedelta(days=14)
    elif repeat in ("monthly", "yearly"):
        year, month = (d.year, d.month + 1) if repeat == "monthly" else (d.year + 1, d.month)
        if month > 12:
            year, month = year + 1, 1
        last = calendar.monthrange(year, month)[1]
        d = date(year, month, min(d.day, last))
    else:
        raise ValueError(repeat)
    return d.isoformat()
