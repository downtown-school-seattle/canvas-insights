"""Patterns: what's changing for students, whether support helped, which
courses generate the most support, and whether accommodations get used.

For the student support team. The week-by-week picture of each student
(missing work, how graded work has gone, the running grade) is worked out
from the same school-wide read of Canvas that Student support makes, and kept
only in that read's memory for a few minutes: no grade or score is ever
written down, the same rule as everywhere in Insights. Everything else comes
from what Insights already keeps.

* **Who's changing:** students whose last two weeks differ most from the four
  before (a falling running grade, weaker graded work, more missing work, an
  attendance line reached, concerns in official notes), and those turning a
  corner. Ranked by how much changed, with the reasons; not a risk score.
* **Did the support work?** For each academic support plan, work recovery
  plan and student discussed at a support meeting, the four weeks before
  against the weeks after, by kind of support. Students are usually picked
  at their worst week, so some improvement is expected anyway: the page
  says so.
* **Courses and support:** which courses come up most in work recovery,
  academic support, attendance lines and accommodated tests, per ten
  students. About courses, never teachers.
* **Accommodations used:** students with test accommodations who had tests
  but booked none, or booked late.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from statistics import median
from zoneinfo import ZoneInfo

from flask import Blueprint, current_app, jsonify, request, session

from . import settings_store as ss
from .store import StoreError

bp = Blueprint("patterns", __name__)

WEEKS = 20
RECENT, BEFORE = 2, 4      # who's changing: the last two weeks against the four before
SPAN = 4                   # did it help: four weeks either side


def _monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


def weeks_to(today: date, n: int = WEEKS) -> list[date]:
    last = _monday(today)
    return [last - timedelta(weeks=n - 1 - i) for i in range(n)]


# --- Built inside Student support's read (school.py), held only in memory ------------------------------


def course_weeks(data, weeks: list[date], tz: ZoneInfo) -> dict[int, dict]:
    """Each student's weeks in one course: missing work due that week, the
    percentage on graded work due that week, and the running percentage."""
    index = {w: i for i, w in enumerate(weeks)}
    points = {a.id: a.points_possible for a in data.assignments}
    due_of = {a.id: a.due_at for a in data.assignments}
    per: dict[int, list] = {}
    for s in data.submissions:
        per.setdefault(s.user_id, []).append(s)
    out = {}
    for uid, subs in per.items():
        n = len(weeks)
        missing = [0] * n
        graded = []
        for s in subs:
            if s.excused:
                continue
            due = s.due_at or due_of.get(s.assignment_id)
            day = due.astimezone(tz).date() if due else None
            wk = index.get(_monday(day)) if day else None
            if wk is not None and s.missing:
                missing[wk] += 1
            pts = points.get(s.assignment_id)
            if s.score is not None and pts and s.workflow_state == "graded":
                when = day or (s.graded_at.astimezone(tz).date() if s.graded_at else None)
                if when:
                    graded.append((when, float(s.score), float(pts)))
        graded.sort()
        pct, week, got, of, j = [], [], 0.0, 0.0, 0
        for w in weeks:
            end = w + timedelta(days=6)
            wg = wo = 0.0
            while j < len(graded) and graded[j][0] <= end:
                got += graded[j][1]
                of += graded[j][2]
                if graded[j][0] >= w:
                    wg += graded[j][1]
                    wo += graded[j][2]
                j += 1
            pct.append(round(got / of * 100, 1) if of else None)
            week.append(round(wg / wo * 100, 1) if wo else None)
        out[uid] = {"missing": missing, "pct": pct, "week": week}
    return out


def _mean(vals) -> float | None:
    have = [v for v in vals if v is not None]
    return sum(have) / len(have) if have else None


def student_weeks(rec: dict, n: int) -> dict:
    """A student's weeks across their courses: missing summed, percentages averaged over courses with one."""
    series = [c["weekly"] for c in rec.get("courses") or [] if c.get("weekly")]
    if not series:
        return {"missing": [0] * n, "pct": [None] * n, "week": [None] * n}
    return {"missing": [sum(s["missing"][i] for s in series) for i in range(n)],
            "pct": [_mean(s["pct"][i] for s in series) for i in range(n)],
            "week": [_mean(s["week"][i] for s in series) for i in range(n)]}


# --- Who's changing ---------------------------------------------------------------------------------


def _store():
    return current_app.extensions["request_store"]


def changes(school, today: date) -> list[dict]:
    weeks = getattr(school, "weeks", None) or weeks_to(today)
    n = len(weeks)
    recent, before = range(n - RECENT, n), range(n - RECENT - BEFORE, n - RECENT)
    since = weeks[n - RECENT]
    # From what Insights keeps.
    lines: dict[int, list[str]] = {}
    try:
        from . import class_attendance as ca

        now = datetime.now(timezone.utc)
        for d in _store().all(ca.COLL):
            got = ca.flagged_lines(d, now)
            if got:
                lines[int(d.get("student_id") or d["id"])] = [c["course"] for c in got]
    except (StoreError, ValueError):
        pass
    concerns: dict[int, set] = {}
    try:
        from .notes import COUNTS

        for sid, rows in ((_store().get(*COUNTS) or {}).get("students") or {}).items():
            got = {r[2] for r in rows if r[0] >= since.isoformat()}
            if got:
                concerns[int(sid)] = got
    except StoreError:
        pass
    out = []
    for sid, rec in school.students.items():
        w = student_weeks(rec, n)
        down, up, why_down, why_up = 0.0, 0.0, [], []
        now_pct, then_pct = w["pct"][n - 1], w["pct"][n - 1 - RECENT] if n > RECENT else None
        change = None
        if now_pct is not None and then_pct is not None:
            d = now_pct - then_pct
            # Said in whole points from the grades as shown, so "81% to 84%" is "3 points".
            change = round(now_pct) - round(then_pct)
            if d <= -2:
                down += -d * 1.5
                why_down.append(f"Running grade down {abs(change)} points in two weeks ({round(then_pct)}% to {round(now_pct)}%)")
            elif d >= 2:
                up += d * 1.5
                why_up.append(f"Running grade up {change} points in two weeks ({round(then_pct)}% to {round(now_pct)}%)")
        r_wk, b_wk = _mean(w["week"][i] for i in recent), _mean(w["week"][i] for i in before)
        if r_wk is not None and b_wk is not None:
            d = r_wk - b_wk
            if d <= -8:
                down += -d * 0.3
                why_down.append(f"Graded work these two weeks {r_wk:.0f}%, against {b_wk:.0f}% before")
            elif d >= 8:
                up += d * 0.3
                why_up.append(f"Graded work these two weeks {r_wk:.0f}%, against {b_wk:.0f}% before")
        r_miss = sum(w["missing"][i] for i in recent)
        b_miss = sum(w["missing"][i] for i in before) / (BEFORE / RECENT)
        if r_miss - b_miss >= 2:
            down += (r_miss - b_miss) * 1.5
            why_down.append(f"{r_miss} pieces missing from these two weeks, against about {b_miss:.0f} a fortnight before")
        elif b_miss - r_miss >= 2 and r_miss == 0:
            up += (b_miss - r_miss) * 1.5
            why_up.append(f"Nothing missing from these two weeks, against about {b_miss:.0f} a fortnight before")
        if sid in lines:
            down += 4
            why_down.append("Reached an attendance line: " + ", ".join(lines[sid]))
        if sid in concerns:
            down += 2 * len(concerns[sid])
            why_down.append(f"Concerns in official notes from {len(concerns[sid])} teacher{'s' if len(concerns[sid]) != 1 else ''}")
        if down >= 4 or up >= 4:
            way = "down" if down >= up else "up"
            out.append({"sid": sid, "name": rec.get("name", ""), "way": way, "size": round(max(down, up), 1),
                        "reasons": why_down if way == "down" else why_up, "also": why_up if way == "down" else why_down,
                        "week": [None if v is None else round(v) for v in w["pct"][-8:]], "change": change})
    return sorted(out, key=lambda r: -r["size"])


# --- Did the support work? -------------------------------------------------------------------------


def supports(school, today: date) -> list[dict]:
    """Each support that started in the weeks Insights can see, with before and after."""
    weeks = getattr(school, "weeks", None) or weeks_to(today)
    n = len(weeks)
    starts: list[tuple[str, str, int, str, str]] = []   # kind, label, sid, date, href
    store = _store()
    if ss.feature_on("eap"):
        from .eap import CASES, KINDS

        for d in store.all(CASES):
            if d.get("opened_at"):
                starts.append(("eap", KINDS.get(d.get("kind"), "Academic support"), int(d.get("student_id") or 0),
                               d["opened_at"][:10], f"/eap#{d['id']}"))
    if ss.feature_on("recovery"):
        from .recovery import PLANS

        for d in store.all(PLANS):
            if d.get("created_at"):
                starts.append(("recovery", "Work recovery", int(d.get("student_id") or 0), d["created_at"][:10], f"/recovery#{d['id']}"))
    try:
        from .meetings import MEETINGS

        for m in store.query(MEETINGS, "status", "==", "closed"):
            for it in m.get("items") or []:
                if it.get("discussed"):
                    starts.append(("meeting", "Discussed at a support meeting", int(it["sid"]), m.get("date", ""), "/meetings"))
    except StoreError:
        pass
    rows = []
    for kind, label, sid, day, href in starts:
        rec = school.students.get(sid)
        try:
            d = date.fromisoformat(day)
        except ValueError:
            continue
        if not rec or not (weeks[0] <= d <= today):
            continue
        i = weeks.index(_monday(d))
        w = student_weeks(rec, n)
        before = [k for k in range(max(0, i - SPAN), i)]
        after = [k for k in range(i + 1, min(n, i + 1 + SPAN))]
        if len(before) < 2:
            continue
        row = {"kind": kind, "label": label, "sid": sid, "name": rec.get("name", ""), "date": day, "href": href,
               "weeks_after": len(after)}
        if len(after) < 2:
            row["too_soon"] = True
            rows.append(row)
            continue
        mb, ma = sum(w["missing"][k] for k in before) / len(before), sum(w["missing"][k] for k in after) / len(after)
        gb, ga = _mean(w["week"][k] for k in before), _mean(w["week"][k] for k in after)
        pb = w["pct"][before[-1]]
        pa = w["pct"][after[-1]]
        row.update({"missing_before": round(mb, 1), "missing_after": round(ma, 1),
                    "graded_before": None if gb is None else round(gb), "graded_after": None if ga is None else round(ga),
                    "grade_before": None if pb is None else round(pb), "grade_after": None if pa is None else round(pa)})
        better = (ma < mb - 0.25) or (gb is not None and ga is not None and ga > gb + 3)
        worse = (ma > mb + 0.25) or (gb is not None and ga is not None and ga < gb - 3)
        row["way"] = "better" if better and not worse else "worse" if worse and not better else "mixed" if better else "same"
        rows.append(row)
    return sorted(rows, key=lambda r: r["date"], reverse=True)


def summary(rows: list[dict]) -> list[dict]:
    out = []
    for kind, label in (("eap", "Academic support plans"), ("recovery", "Work recovery plans"), ("meeting", "Discussed at a support meeting")):
        done = [r for r in rows if r["kind"] == kind and not r.get("too_soon")]
        if not done and not any(r["kind"] == kind for r in rows):
            continue
        dm = [r["missing_after"] - r["missing_before"] for r in done]
        dg = [r["graded_after"] - r["graded_before"] for r in done if r.get("graded_after") is not None and r.get("graded_before") is not None]
        out.append({"kind": kind, "label": label, "n": len(done), "waiting": sum(1 for r in rows if r["kind"] == kind and r.get("too_soon")),
                    "better": sum(1 for r in done if r["way"] == "better"), "worse": sum(1 for r in done if r["way"] == "worse"),
                    "missing_change": round(median(dm), 1) if dm else None, "graded_change": round(median(dg)) if dg else None})
    return out


# --- Courses and support ------------------------------------------------------------------------------


def _clean(name: str) -> str:
    """A course's name without its section or a grade typed after it ("Algebra 1 - 2", "Geometry, D+")."""
    import re

    name = re.sub(r"\s*[-–(].*$", "", (name or "").strip())
    return re.sub(r",\s*[A-F][+-]?$|,\s*\d{1,3}%$", "", name).strip()


def _norm(name: str) -> str:
    return _clean(name).lower()


def courses_and_support() -> list[dict]:
    """Per course (by name, across sections): how often it comes up in support, per ten students."""
    from .workload import COURSES

    store = _store()
    rows: dict[str, dict] = {}

    def row(name):
        key = _norm(name)
        if not key:
            return None
        return rows.setdefault(key, {"course": _clean(name), "students": 0, "recovery": 0, "eap": 0,
                                     "attendance": 0, "tests": 0})

    for c in store.all(COURSES):
        r = row(c.get("name", ""))
        if r is not None:
            r["students"] += len(c.get("students") or [])
    for d in store.all("recovery_plans"):
        for c in (d.get("courses") or {}).values():
            r = row(c.get("name", ""))
            if r is not None:
                r["recovery"] += 1
    for d in store.all("eap_cases"):
        names = {v.get("name", "") for v in (d.get("input") or {}).values()} | ({d["course"]} if d.get("course") else set())
        for name in names:
            r = row(name)
            if r is not None:
                r["eap"] += 1
    try:
        from . import class_attendance as ca

        for d in store.all(ca.COLL):
            for c in d.get("classes") or []:
                if c.get("level"):
                    r = row(c.get("course", ""))
                    if r is not None:
                        r["attendance"] += 1
    except StoreError:
        pass
    for b in store.all("bookings"):
        if b.get("status") != "cancelled":
            r = row(b.get("course_name", ""))
            if r is not None:
                r["tests"] += 1
    out = []
    for r in rows.values():
        total = r["recovery"] + r["eap"] + r["attendance"]
        if not (total or r["tests"]):
            continue
        r["total"] = total
        r["per10"] = round(total / r["students"] * 10, 1) if r["students"] else None
        out.append(r)
    return sorted(out, key=lambda r: (-(r["per10"] or 0), -r["total"]))


# --- Accommodations used -------------------------------------------------------------------------------


def accommodations_used(today: date) -> list[dict]:
    """Students whose differentiation tags give them test accommodations, against the tests they had
    this term (summatives in their courses) and what they booked."""
    from .accommodation_tags import COLLECTION, HOLDERS
    from .workload import COURSES

    s = ss.school()
    mapped = {k for k, _label, _acc in s.accommodation_tags}
    if not mapped:
        return []
    store = _store()
    holders = (store.get(COLLECTION, HOLDERS) or {}).get("students") or {}
    start = (today - timedelta(weeks=12)).isoformat()
    names = {}
    try:
        from .profile import _everyone

        names = {sid: p.get("name", "") for sid, p in _everyone().items()}
    except StoreError:
        pass
    tests: dict[int, int] = {}
    for c in store.all(COURSES):
        n = sum(1 for it in c.get("items") or [] if start <= (it.get("due") or "") <= today.isoformat())
        for sid in c.get("students") or []:
            tests[sid] = tests.get(sid, 0) + n
    out = []
    for sid_s, keys in holders.items():
        if not set(keys) & mapped or not sid_s.isdigit():
            continue
        sid = int(sid_s)
        books = [b for b in store.query("bookings", "student_id", "==", sid) if b.get("status") != "cancelled" and (b.get("date") or "") >= start]
        late = 0
        for b in books:
            try:
                made = datetime.fromisoformat(str(b.get("created_at", "")).replace("Z", "+00:00")).date()
                if (date.fromisoformat(b["date"]) - made).days < 2:
                    late += 1
            except (ValueError, KeyError):
                pass
        had = tests.get(sid, 0)
        if had >= 2 and (len(books) == 0 or late):
            out.append({"sid": sid, "name": names.get(sid, "") or f"Student {sid}", "tests": had, "booked": len(books), "late": late,
                        "note": "Had tests, booked none" if not books else f"{late} booked with under two days' notice"})
    return sorted(out, key=lambda r: (r["booked"], -r["tests"]))


# --- Routes ---------------------------------------------------------------------------------------


@bp.route("/patterns")
@bp.route("/patterns/<any(support, courses, accommodations):tab>")
def page(tab: str = ""):
    from flask import render_template

    from . import spa
    from .meetings import team

    if not (session.get("user") and session.get("desk")) or not team():
        return render_template("message.html", title="Patterns", message="For the student support team."), 403
    return spa.page("patterns", "Patterns") or render_template(
        "message.html", title="Patterns", message="This page needs Insights' new look, which isn't built on this copy."), 200


def _today() -> date:
    return datetime.now(ZoneInfo(ss.school().timezone)).date()


@bp.route("/api/patterns/<part>")
def part(part: str):
    from .meetings import team

    if not (session.get("user") and session.get("desk")) or not team():
        return jsonify({"error": "forbidden", "message": "For the student support team."}), 403
    today = _today()
    try:
        if part == "courses":
            return jsonify({"courses": courses_and_support()})
        if part == "accommodations":
            return jsonify({"students": accommodations_used(today), "mapped": bool(ss.school().accommodation_tags)})
        if part not in ("changes", "support"):
            return jsonify({"error": "missing", "message": "Not a part of Patterns."}), 404
        from . import support

        if not support._allowed():
            return jsonify({"error": "canvas", "message": "This needs the same Canvas access as Student support: open Insights "
                            "from Canvas's left-hand menu with an admin role that can read every course."}), 403
        school, err = support._school(fresh=request.args.get("refresh") == "1")
        if err is not None:
            return err
        read_at = datetime.fromtimestamp(school.fetched_at, timezone.utc).isoformat() if school.fetched_at else ""
        if part == "changes":
            return jsonify({"students": changes(school, today), "read_at": read_at, "skipped": school.skipped})
        rows = supports(school, today)
        return jsonify({"summary": summary(rows), "rows": rows, "read_at": read_at})
    except StoreError:
        return jsonify({"error": "store", "message": "Couldn't read just now. Try again in a minute."}), 503
