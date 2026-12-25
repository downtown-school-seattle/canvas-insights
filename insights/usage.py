"""How Insights is used, for its admins: is it better than what came before?

Two kinds of numbers, both in aggregate only:

1. **Page opens**, counted per part of Insights, per week, per role (student
   or staff), with the number of different people. Nothing records who: each
   person becomes a short code that changes every week, so weeks can't be
   linked to one another or back to anyone. No one's activity can be looked
   up, and there's nothing per teacher.
2. **Outcomes**, worked out from the records Insights already keeps: how
   long work recovery plans take to fill in, how quickly absence plans are
   decided, whether late and missing work falls on academic support plans,
   how many questionnaires are answered, how many people chose a weekly
   summary or none.

Shown on the Usage page (Insights admins only) and copied by the nightly job
into BigQuery (insights_usage, insights_outcomes) for dashboards.
"""

from __future__ import annotations

import hashlib
import hmac
from datetime import date, datetime, timedelta, timezone
from statistics import median
from zoneinfo import ZoneInfo

from flask import Blueprint, current_app, jsonify, render_template, session

from . import settings_store
from .settings_store import school as school_settings
from .store import StoreError

bp = Blueprint("usage", __name__)

USAGE = "usage_weekly"
PAGES = {"/home": "home", "/requests": "requests", "/recovery": "recovery", "/eap": "eap", "/students": "students",
         "/support": "support", "/curriculum": "curriculum", "/planner": "planner", "/counseling": "counseling",
         "/evals": "evals", "/settings": "settings", "/docket": "docket"}
LABELS = {"home": "Home", "requests": "Requests", "recovery": "Work recovery", "eap": "Academic support",
          "students": "Students", "support": "Student support", "curriculum": "Scope & sequence", "planner": "4-year plan",
          "counseling": "College counseling", "evals": "Course evaluations", "settings": "Settings", "docket": "Docket"}
WINDOW_DAYS = 120


def _store():
    return current_app.extensions["request_store"]


def _today() -> date:
    clock = current_app.extensions.get("clock")
    now = clock() if clock else datetime.now(timezone.utc)
    return now.astimezone(ZoneInfo(school_settings().timezone)).date()


def week_of(d: date) -> str:
    y, w, _ = d.isocalendar()
    return f"{y}-W{w:02d}"


# --- 1. Counting page opens -----------------------------------------------------------


def record(path: str) -> None:
    """Count one page open. Never fails the page it's counting."""
    area = PAGES.get(path.rstrip("/") or "/")
    user = session.get("user") or {}
    if not area or not user or not session.get("desk"):
        return
    try:
        week = week_of(_today())
        role = "student" if session.get("student") else "staff"
        secret = current_app.config["SETTINGS"].session_secret.encode()
        who = hmac.new(secret, f"{week}:{user.get('canvas_user_id')}".encode(), hashlib.sha256).hexdigest()[:10]
        store, doc_id = _store(), f"{week}-{area}"
        if store.get(USAGE, doc_id) is None:
            store.put(USAGE, doc_id, {"week": week, "area": area, "opens": {}, "people": {}})

        def change(d):
            d.setdefault("opens", {})[role] = int(d.get("opens", {}).get(role, 0)) + 1
            people = d.setdefault("people", {}).setdefault(role, [])
            if who not in people:
                people.append(who)
            return d

        store.update(USAGE, doc_id, change)
    except Exception as e:  # noqa: BLE001 - counting is never worth an error page
        current_app.logger.info("usage: %s", e)


def weekly(store, weeks: int = 10, today: date | None = None) -> list[dict]:
    """Rows of (week, area, role, opens, people) for the last few weeks."""
    today = today or date.today()
    wanted = {week_of(today - timedelta(weeks=i)) for i in range(weeks)}
    out = []
    for d in store.all(USAGE):
        if d.get("week") not in wanted:
            continue
        for role, n in (d.get("opens") or {}).items():
            out.append({"week": d["week"], "area": d.get("area", ""), "role": role, "opens": int(n),
                        "people": len((d.get("people") or {}).get(role) or [])})
    return sorted(out, key=lambda r: (r["week"], r["area"], r["role"]))


# --- 2. Outcomes from the records -----------------------------------------------------------


def _dt(v) -> datetime | None:
    if not v:
        return None
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _days(a, b) -> float | None:
    a, b = _dt(a), _dt(b)
    return round((b - a).total_seconds() / 86400, 1) if a and b and b >= a else None


def _med(xs) -> float | None:
    xs = [x for x in xs if x is not None]
    return round(median(xs), 1) if xs else None


def outcomes(store, today: date) -> list[dict]:
    """Each: {area, measure, value, note}. Over the last WINDOW_DAYS days."""
    since = datetime.combine(today - timedelta(days=WINDOW_DAYS), datetime.min.time(), timezone.utc)
    recent = lambda v: (_dt(v) or datetime.min.replace(tzinfo=timezone.utc)) >= since  # noqa: E731
    out = []

    def add(area, measure, value, note=""):
        out.append({"area": area, "measure": measure, "value": value, "note": note})

    # Work recovery: how long until every class is filled in, and how often a reminder was needed.
    plans = [p for p in store.all("recovery_plans") if recent(p.get("created_at"))]
    filled, reminded, waiting = [], 0, 0
    for p in plans:
        cs = list((p.get("courses") or {}).values())
        if cs and all(c.get("status") != "waiting" for c in cs):
            filled.append(_days(p.get("created_at"), max((c.get("submitted_at") or "" for c in cs), default="")))
        elif p.get("status") != "closed":
            waiting += 1
        if any(str(e.get("what", "")).startswith("Reminded") for e in p.get("log") or []):
            reminded += 1
    add("recovery", "Plans started", len(plans))
    add("recovery", "Median days until every class filled in", _med(filled), f"{len(filled)} fully filled in")
    add("recovery", "Plans that needed a reminder", f"{reminded} of {len(plans)}" if plans else None)
    add("recovery", "Open plans still waiting on a teacher", waiting)

    # Requests: how quickly teachers decide, and whether it's before the absence.
    absences = [a for a in store.all("absences") if recent(a.get("created_at")) and a.get("status") != "cancelled"]
    waits, before, decided = [], 0, 0
    for a in absences:
        for c in (a.get("courses") or {}).values():
            if c.get("decided_at"):
                decided += 1
                waits.append(_days(a.get("created_at"), c["decided_at"]))
                if str(c["decided_at"])[:10] < str(a.get("start") or "9999"):
                    before += 1
    add("requests", "Absence plans", len(absences))
    add("requests", "Median days for a teacher to decide", _med(waits), f"{decided} class decision{'s' if decided != 1 else ''}")
    add("requests", "Decided before the absence", f"{round(before / decided * 100)}%" if decided else None)
    books = [b for b in store.all("bookings") if recent(b.get("created_at"))]
    add("requests", "Accommodated tests booked", len(books))
    add("requests", "Tests that needed a teacher to choose a time",
        sum(1 for b in books if b.get("status") == "needs_time" or b.get("timed_by_teacher")))

    # Academic support: is late and missing work going down?
    cases = list(store.all("eap_cases"))
    better = tracked = 0
    for e in cases:
        snaps = [c["snapshot"] for c in e.get("checkins") or [] if c.get("snapshot")]
        if len(snaps) >= 2:
            tracked += 1
            if snaps[-1]["missing"] + snaps[-1]["late"] < snaps[0]["missing"] + snaps[0]["late"]:
                better += 1
    add("eap", "Open plans", sum(1 for e in cases if e.get("status") == "open"))
    add("eap", "Monitoring", sum(1 for e in cases if e.get("status") == "monitoring"))
    add("eap", "Late and missing work down since the plan started", f"{better} of {tracked}" if tracked else None,
        "plans with at least two Canvas snapshots")

    # College counseling: questionnaires answered.
    try:
        from .counseling import config as ccfg, part_on

        if part_on("questionnaires"):
            students = store.all("counsel_students")
            for q in ccfg()["questionnaires"]:
                if q.get("status") == "draft":
                    continue
                n = sum(1 for d in students if ((d.get("answers") or {}).get(q["id"]) or {}).get("status") == "submitted")
                add("counseling", f"Answered: {q.get('title', '')}", n)
    except Exception as e:  # noqa: BLE001 - one part never hides the rest
        current_app.logger.info("usage counseling: %s", e)

    # 4-year plans: sent and decided.
    sent = approved = 0
    for s in store.all("planner_students"):
        for plan in (s.get("plans") or {}).values():
            if plan.get("status") in ("submitted", "approved", "changes"):
                sent += 1
            if plan.get("status") == "approved":
                approved += 1
    add("planner", "Plans sent to an advisor", sent)
    add("planner", "Plans approved", approved)

    # The summary email: who turned it down.
    prefs = [p.get("digest") for p in store.all("people_prefs")]
    add("summary", "Chose a weekly summary", prefs.count("weekly"))
    add("summary", "Turned the summary off", prefs.count("off"))
    return out


# --- The page ------------------------------------------------------------------------------


@bp.route("/usage")
def page():
    if not (session.get("user") and session.get("desk")):
        return render_template("message.html", title="Open Insights from Canvas",
                               message="Open Insights from the left-hand menu in Canvas."), 401
    if not settings_store.is_admin():
        return render_template("message.html", title="For Insights admins",
                               message="Usage is for the people who run Insights."), 403
    from . import spa

    return spa.page("usage", "Usage") or render_template("usage.html", school_name=school_settings().name)


@bp.route("/api/usage")
def data():
    if not (session.get("user") and session.get("desk")) or not settings_store.is_admin():
        return jsonify({"error": "forbidden", "message": "Usage is for Insights admins."}), 403
    try:
        store, today = _store(), _today()
        return jsonify({"weeks": weekly(store, 10, today), "labels": LABELS, "outcomes": outcomes(store, today),
                        "window_days": WINDOW_DAYS, "this_week": week_of(today)})
    except StoreError as e:
        current_app.logger.error("usage: %s", e)
        return jsonify({"error": "store", "message": "Couldn't read just now. Try again in a minute."}), 503
