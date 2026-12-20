"""A student's term at a glance: absences, missing work and how their grades
have moved, week by week, so patterns line up.

Grades and missing work are read from Canvas as the person looking, each time
(Canvas decides which courses they can read), and turned into weekly counts and
running percentages here. Nothing from Canvas is written down. Planned
absences and support plans come from what Insights keeps, under the same rules
as the rest of the student's profile.

The grade line is the average of each course's running percentage of graded
work due so far. It isn't Canvas's grade (which can weight assignment groups),
and the page says so.
"""

from __future__ import annotations

import time
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from flask import Blueprint, current_app, jsonify, session, url_for

from . import settings_store
from .canvas import CanvasAuthError, CanvasClient, CanvasError, CanvasPermissionError
from .oauth import clear_token, current_token
from .store import StoreError

bp = Blueprint("term_strip", __name__)

MAX_WEEKS = 20


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _tz() -> ZoneInfo:
    return ZoneInfo(settings_store.school().timezone)


def _monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


def _local_day(iso: str | None) -> date | None:
    if not iso:
        return None
    try:
        if len(iso) == 10:
            return date.fromisoformat(iso)
        return datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(_tz()).date()
    except ValueError:
        return None


def weeks_between(start: date, today: date) -> list[date]:
    """Mondays from the week of `start` to this week, at most MAX_WEEKS (the latest)."""
    first, last = _monday(start), _monday(today)
    out = []
    w = first
    while w <= last:
        out.append(w)
        w += timedelta(days=7)
    return out[-MAX_WEEKS:] or [last]


def course_series(subs: list[dict], weeks: list[date]) -> dict:
    """Weekly missing and late counts, and the running percentage of graded
    work due by the end of each week, for one course's submissions."""
    index = {w: i for i, w in enumerate(weeks)}
    missing, late = [0] * len(weeks), [0] * len(weeks)
    graded = []
    for sub in subs:
        if sub.get("excused"):
            continue
        a = sub.get("assignment") or {}
        due = _local_day(a.get("due_at") or sub.get("cached_due_date"))
        wk = index.get(_monday(due)) if due else None
        if wk is not None:
            if sub.get("missing"):
                missing[wk] += 1
            elif sub.get("late"):
                late[wk] += 1
        pts = a.get("points_possible")
        if sub.get("score") is not None and pts and sub.get("workflow_state") == "graded":
            when = due or _local_day(sub.get("graded_at"))
            if when:
                graded.append((when, float(sub["score"]), float(pts)))
    graded.sort()
    pct, week, got, out_of, j = [], [], 0.0, 0.0, 0
    for w in weeks:
        end = w + timedelta(days=6)
        wk_got = wk_of = 0.0
        while j < len(graded) and graded[j][0] <= end:
            got += graded[j][1]; out_of += graded[j][2]
            if graded[j][0] >= w:
                wk_got += graded[j][1]; wk_of += graded[j][2]
            j += 1
        pct.append(round(got / out_of * 100, 1) if out_of else None)
        week.append(round(wk_got / wk_of * 100, 1) if wk_of else None)
    return {"missing": missing, "late": late, "pct": pct, "week": week}


def average(series: list[list[float | None]]) -> list[float | None]:
    """Week by week, the mean of the courses that have a value that week."""
    if not series:
        return []
    out = []
    for vals in zip(*series):
        have = [v for v in vals if v is not None]
        out.append(round(sum(have) / len(have), 1) if have else None)
    return out


def _absence_days(store, sid: int, weeks: list[date], me: int, all_: bool) -> tuple[list[int], list[dict]]:
    """School days (Mon–Fri) in each week covered by a planned absence the viewer may see."""
    days, shown = [0] * len(weeks), []
    index = {w: i for i, w in enumerate(weeks)}
    for a in store.query("absences", "student_id", "==", sid):
        if a.get("status") == "cancelled":
            continue
        if not all_ and not any(me in (c.get("teacher_ids") or []) for c in (a.get("courses") or {}).values()):
            continue
        start, end = _local_day(a.get("start")), _local_day(a.get("end") or a.get("start"))
        if not start or not end:
            continue
        d, n = start, 0
        while d <= end and n < 120:
            if d.weekday() < 5 and _monday(d) in index:
                days[index[_monday(d)]] += 1
            d += timedelta(days=1); n += 1
        if _monday(start) in index or _monday(end) in index:
            shown.append({"start": str(start), "end": str(end), "reasons": a.get("reasons") or []})
    return days, shown


def _events(store, sid: int, weeks: list[date], me: int, v: dict, advisor: bool) -> list[dict]:
    """Support plans that started (and academic support check-ins) in these weeks."""
    first, last = weeks[0], weeks[-1] + timedelta(days=6)
    out = []
    if v["on"].get("recovery"):
        all_ = v["recovery"] or advisor
        for p in store.query("recovery_plans", "student_id", "==", sid):
            if not all_ and me not in (p.get("teacher_ids") or []):
                continue
            d = _local_day(p.get("start") or p.get("created_at"))
            if d and first <= d <= last:
                out.append({"day": str(d), "kind": "recovery", "text": "Work recovery plan" + (" after an absence" if p.get("kind") == "absence" else "")})
    if v["on"].get("eap"):
        from .eap import KINDS

        all_ = v["eap"] or advisor
        for e in store.query("eap_cases", "student_id", "==", sid):
            if not all_:
                continue
            d = _local_day(e.get("opened_at"))
            if d and first <= d <= last:
                out.append({"day": str(d), "kind": "eap", "text": KINDS.get(e.get("kind"), "Academic support plan") + " started"})
            for c in e.get("checkins") or []:
                d = _local_day(c.get("at"))
                if d and first <= d <= last:
                    out.append({"day": str(d), "kind": "checkin", "text": "Academic support check-in"})
    out.sort(key=lambda e: e["day"])
    return out


def _client() -> CanvasClient:
    token = current_token()
    if token is None:
        raise CanvasAuthError("no token", 401)
    s = current_app.config["SETTINGS"]
    return CanvasClient(s.canvas_base_url, token, current_app.extensions["http"],
                        sleep=current_app.extensions.get("sleep") or time.sleep)


def _canvas(sid: int) -> tuple[list[dict], date | None]:
    """The student's current courses, with their submissions, as the viewer can read them."""
    from .desk import _term_over

    client = _client()
    courses, starts = [], []
    for c in client.get_all(f"/users/{sid}/courses", {"enrollment_state": "active", "state[]": ["available"],
                                                      "include[]": ["term", "total_scores"]}):
        if _term_over(c):
            continue
        enr = next((e for e in c.get("enrollments") or [] if e.get("type") in ("student", "StudentEnrollment")), None)
        if not enr:
            continue
        start = _local_day((c.get("term") or {}).get("start_at") or c.get("start_at"))
        if start:
            starts.append(start)
        row = {"course_id": c["id"], "name": c.get("name", ""), "score": enr.get("computed_current_score"), "subs": None}
        try:
            subs = [x for x in client.get_all(f"/courses/{c['id']}/students/submissions",
                                              {"student_ids[]": [sid], "include[]": ["assignment"]})
                    if int(x.get("user_id") or sid) == sid]
            if any("assignment" not in x for x in subs):   # an older Canvas, or one that left it out
                by_id = {a["id"]: a for a in client.get_all(f"/courses/{c['id']}/assignments")}
                subs = [{**x, "assignment": x.get("assignment") or by_id.get(x.get("assignment_id"), {})} for x in subs]
            row["subs"] = subs
        except CanvasPermissionError:
            pass
        courses.append(row)
    return courses, (min(starts) if starts else None)


@bp.route("/api/students/<int:sid>/term")
def term(sid: int):
    from . import profile

    if not profile._launched() or session.get("student"):
        return profile._error(403, "Open Insights from Canvas first.")
    v = profile.viewer()
    me = v["id"]
    advisor = me in (profile._advisor_of(sid).get("ids") or [])
    if not (profile._broad(v) or advisor or sid in profile._involved(v)):
        return profile._error(403, "That student isn't one you work with in Insights.")
    today = _now().astimezone(_tz()).date()
    store = current_app.extensions["request_store"]

    canvas_note, courses, start = "", [], None
    try:
        courses, start = _canvas(sid)
    except CanvasAuthError:
        clear_token()
        return jsonify({"error": "reauth", "message": "Canvas needs you to sign in again.",
                        "reauth_url": url_for("oauth.start", next="students")}), 401
    except CanvasPermissionError:
        canvas_note = "Your Canvas account can't read this student's courses, so grades and missing work aren't shown."
    except CanvasError as e:
        current_app.logger.warning("term strip: %s", e)
        canvas_note = "Canvas didn't answer just now, so grades and missing work aren't shown. Try again in a minute."

    if not start:
        month = settings_store.school().year_start_month
        year = today.year if today.month >= month else today.year - 1
        start = max(date(year, month, 1), today - timedelta(weeks=MAX_WEEKS))
    weeks = weeks_between(start, today)

    shown = []
    for c in courses:
        if c["subs"] is None:
            shown.append({"name": c["name"], "unreadable": True})
            continue
        s = course_series(c["subs"], weeks)
        shown.append({"name": c["name"], "score": c["score"], **s})
    readable = [c for c in shown if not c.get("unreadable")]
    try:
        all_requests = v["requests"] or advisor
        absent, absences = _absence_days(store, sid, weeks, me, all_requests) if (v["on"].get("absences")) else ([0] * len(weeks), [])
        events = _events(store, sid, weeks, me, v, advisor)
    except StoreError:
        return profile._error(503, "Couldn't read just now. Try again in a minute.")
    return jsonify({
        "weeks": [str(w) for w in weeks], "today": str(today),
        "absent": absent, "absences": absences, "events": events,
        "missing": [sum(c["missing"][i] for c in readable) for i in range(len(weeks))],
        "late": [sum(c["late"][i] for c in readable) for i in range(len(weeks))],
        "average": average([c["pct"] for c in readable]),
        "week_average": average([c["week"] for c in readable]),
        "courses": shown, "low_grade": settings_store.school().low_grade_threshold,
        "canvas_note": canvas_note or ("" if readable else "No current courses in Canvas that you can read."),
    })
