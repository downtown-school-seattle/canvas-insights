"""The year ribbon at the top of every page in the new look: the school
year's months, its terms (as Canvas has them, kept from the last time an
admin's read saw them), the dates an Insights admin marks (breaks, exam
weeks, events), today, and how many summatives fall in each week (from the
Test & project calendar's last read: every course for staff, a student's
own courses for a student). Read-only; nothing here calls Canvas."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from zoneinfo import ZoneInfo

from flask import Blueprint, jsonify, session

from . import settings_store as ss
from .store import StoreError

bp = Blueprint("year", __name__)

TERMS = ("app_meta", "year_terms")


def _store():
    from .canvas_tools import _store as store

    return store()


def keep_terms(terms: list[dict]) -> None:
    """Called wherever Insights reads the account's terms (Courses & rosters, the calendar's read)."""
    keep = [{"name": t.get("name") or "", "start": t.get("start") or "", "end": t.get("end") or ""}
            for t in terms if t.get("start") and t.get("end") and (t.get("name") or "").lower() != "default term"]
    if not keep:  # no dated terms in this read: keep what the ribbon had
        return
    try:
        _store().put(*TERMS, {"terms": keep})
    except StoreError:
        pass


def _bounds(today: date, start_month: int) -> tuple[date, date]:
    y = today.year if today.month >= start_month else today.year - 1
    start = date(y, start_month, 1)
    end = date(y + 1, start_month, 1) - timedelta(days=1)
    return start, end


def build(today: date, me: int, student: bool) -> dict:
    s = ss.school()
    start, end = _bounds(today, s.year_start_month)
    try:
        terms = (_store().get(*TERMS) or {}).get("terms") or []
    except StoreError:
        terms = []
    terms = [t for t in terms if t["end"] >= start.isoformat() and t["start"] <= end.isoformat()]
    marks = [{"name": n, "kind": k, "start": a, "end": b} for n, k, a, b in s.year_marks
             if b >= start.isoformat() and a <= end.isoformat()]
    weeks: dict[str, int] = defaultdict(int)
    try:
        from .workload import COURSES

        for c in _store().all(COURSES):
            if student and me not in (c.get("students") or []):
                continue
            for it in c.get("items") or []:
                try:
                    d = date.fromisoformat(it["due"])
                except (KeyError, ValueError):
                    continue
                if start <= d <= end:
                    weeks[(d - timedelta(days=d.weekday())).isoformat()] += 1
    except StoreError:
        pass
    duties = []
    if not student:
        from . import runbook

        duties = [d for d in runbook.ribbon(today, me) if start.isoformat() <= d["date"] <= end.isoformat()]
    return {"start": start.isoformat(), "end": end.isoformat(), "today": today.isoformat(), "terms": terms, "marks": marks,
            "weeks": dict(weeks), "scope": "mine" if student else "school", "duties": duties}


@bp.route("/api/year")
def year():
    if not (session.get("user") and session.get("desk")):
        return jsonify({"error": "unauthorized", "message": "Open Insights from Canvas."}), 401
    s = ss.school()
    from .canvas_tools import _me

    today = _now_local(s.timezone)
    return jsonify(build(today, _me()["id"], bool(session.get("student"))))


def _now_local(tz: str) -> date:
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).astimezone(ZoneInfo(tz)).date()
