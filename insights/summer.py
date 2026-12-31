"""New school year: August's work in one guided run, in the order it depends on.

Each step reads where it stands from what Insights already keeps (nothing here calls Canvas, Blackbaud or Google),
and says what's next. The page does each step with the endpoints its own page uses, after a preview and a yes:

1. Canvas terms for the year (Blackbaud → Setup's terms, made from Blackbaud's names and dates).
2. Courses, sections and class lists (Courses & rosters: compare, then make the ticked changes).
3. Content in the new courses (Course rollover).
4. Advisories (the advisory planner, and its Blackbaud file).
5. New students' accounts (Account changes' Google accounts; Canvas accounts from New students from Ravenna).
6. The year's dates on the year ribbon, and the course setup checklist for teachers.

For Insights admins.
"""

from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

from flask import Blueprint, current_app, jsonify, request

from . import settings_store as ss

bp = Blueprint("summer", __name__)
TITLE = "New school year"


def _store():
    return current_app.extensions["request_store"]


def _today() -> date:
    return datetime.now(ZoneInfo(ss.school().timezone)).date()


def _label(y: int) -> str:
    return f"{y}-{str(y + 1)[-2:]}"


def years(today: date | None = None) -> list[str]:
    """The year starting next (or this) fall first, then the one before it."""
    t = today or _today()
    y = t.year if t.month <= 8 else t.year + 1
    return [_label(y), _label(y - 1)]


def _step(key, title, state, detail, href="", depends=(), **extra) -> dict:
    return {"key": key, "title": title, "state": state, "detail": detail, "href": href, "depends": list(depends), **extra}


def _safe(fn, default):
    try:
        return fn()
    except Exception as e:  # noqa: BLE001 - one step that can't be read doesn't stop the page
        current_app.logger.info("summer: %s", e)
        return default


def _terms(year: str) -> dict:
    from . import rosters

    chosen = (rosters.config().get("terms") or {}).get(year) or {}
    if chosen.get("Full year"):
        return _step("terms", "Canvas terms", "done", f"{len(chosen)} Blackbaud term{'s' if len(chosen) != 1 else ''} "
                     "matched to Canvas terms.", "/blackbaud#setup", chosen=chosen)
    return _step("terms", "Canvas terms", "ready", "Make the year's terms in Canvas from Blackbaud's names and dates, "
                 "and match them.", "/blackbaud#setup", chosen=chosen)


def _courses(year: str) -> dict:
    from . import rosters

    runs = [r for r in _store().all(rosters.RUNS) if r.get("year") == year]
    depends = ["terms"]
    if not runs:
        return _step("courses", "Courses, sections and class lists", "ready",
                     "Compare Canvas with Blackbaud to see the year's new courses, sections and students.",
                     "/blackbaud#rosters", depends)
    run = max(runs, key=lambda r: r.get("stamp", 0))
    applied = run.get("applied") or {}
    ticked = [r for r in run.get("rows") or [] if r.get("default", True)]
    left = [r for r in ticked if not (applied.get(r["id"]) or {}).get("ok")]
    kinds: dict[str, int] = {}
    for r in left:
        kinds[r["kind"]] = kinds.get(r["kind"], 0) + 1
    if left:
        return _step("courses", "Courses, sections and class lists", "ready",
                     f"{len(left)} change{'s' if len(left) != 1 else ''} from the compare of {str(run.get('at', ''))[:10]} still to make.",
                     "/blackbaud#rosters", depends, run_id=run["id"], left=kinds, at=run.get("at", ""))
    return _step("courses", "Courses, sections and class lists", "done",
                 f"Every change from the compare of {str(run.get('at', ''))[:10]} is made. Compare again after Blackbaud changes.",
                 "/blackbaud#rosters", depends, run_id=run["id"], left={}, at=run.get("at", ""))


def _content(year: str) -> dict:
    from . import rollover

    snap = _store().get(rollover.TARGETS, year) or {}
    courses = snap.get("courses") or []
    ids = {str(c["id"]) for c in courses}
    copies = [d for d in _store().all(rollover.COPIES) if str(d.get("course_id")) in ids]
    done = sum(1 for d in copies if d.get("state") in rollover.DONE)
    if not courses:
        return _step("content", "Content in the new courses", "waiting",
                     "Once the year's courses are in Canvas, Course rollover copies last year's content into them.",
                     "/rollover", ["courses"])
    state = "done" if done >= len(courses) else "ready"
    return _step("content", "Content in the new courses", state,
                 f"{done} of {len(courses)} course{'s' if len(courses) != 1 else ''} copied from last year "
                 "(a course a teacher chose to start blank, or that already has content, isn't copied).",
                 "/rollover", ["courses"], copied=done, of=len(courses))


def _advisories(year: str) -> dict:
    from . import advisory

    doc = advisory.plan(year)
    if not doc["groups"]:
        return _step("advisories", "Advisories", "ready", "Start the year's advisories in the advisory planner.", "/advisory")
    people = _safe(lambda: advisory.roster(year), {})
    unplaced = sum(1 for k in people if k not in doc["placed"])
    if unplaced:
        return _step("advisories", "Advisories", "ready",
                     f"{unplaced} student{'s' if unplaced != 1 else ''} to place, then download the Blackbaud file.",
                     "/advisory", unplaced=unplaced)
    return _step("advisories", "Advisories", "done", "Everyone is placed. Download the Blackbaud file and import it.",
                 "/advisory", unplaced=0, file=f"/api/advisory/export.csv?year={year}&file=enrollment")


def _accounts() -> dict:
    from . import admits, lifecycle

    cfg = lifecycle.config()
    plan = _store().get(*lifecycle.PLAN) or {}
    ready = [a for a in plan.get("actions") or [] if a.get("system") in ("google", "jumpcloud") and a.get("verb") == "create"
             and not a.get("done") and not a.get("held_until")]
    rows = (_store().get(*admits.LAST) or {}).get("rows") or []
    canvas = _safe(lambda: [n["ravenna_id"] for n in admits.canvas_needed(rows)], []) if rows else []
    md = cfg.get("incoming_from") or ""
    if not plan:
        return _step("accounts", "Accounts for new students and staff", "ready",
                     "Check Account changes to see who needs an account.", "/lifecycle")
    if ready or canvas:
        bits = []
        if ready:
            bits.append(f"{len(ready)} Google or JumpCloud account{'s' if len(ready) != 1 else ''} to make")
        if canvas:
            bits.append(f"{len(canvas)} Canvas account{'s' if len(canvas) != 1 else ''} to make")
        return _step("accounts", "Accounts for new students and staff", "ready", "; ".join(bits) + ".", "/lifecycle",
                     ready=[a["id"] for a in ready], canvas=canvas, checked=plan.get("at", ""))
    return _step("accounts", "Accounts for new students and staff", "done",
                 f"No accounts waiting in the check of {str(plan.get('at', ''))[:10]}."
                 + (f" New students count from {md}." if md else ""), "/lifecycle", ready=[], canvas=[], checked=plan.get("at", ""))


def _dates(year: str) -> dict:
    marks = ss.school().year_marks
    first = int(year[:4])
    mine = [m for m in marks if f"{first}-07-01" <= str(m[2])[:10] <= f"{first + 1}-06-30"]
    return _step("dates", "The year's dates", "done" if mine else "ready",
                 f"{len(mine)} break{'s' if len(mine) != 1 else ''}, exam weeks and events on the year ribbon." if mine
                 else "Mark the year's breaks, exam weeks and events on the year ribbon.",
                 "/settings/school/sec-dates-on-the-year-ribbon")


def _setup() -> dict:
    return _step("course_setup", "Course setup checklist", "ready",
                 "Check the items teachers work through in each new course, and remind them.", "/course-setup", ["courses"])


def view(year: str) -> dict:
    steps = [_safe(lambda f=f: f(), None) for f in (lambda: _terms(year), lambda: _courses(year), lambda: _content(year),
                                                  lambda: _advisories(year), _accounts, lambda: _dates(year), _setup)]
    steps = [s for s in steps if s]
    done = {s["key"] for s in steps if s["state"] == "done"}
    for s in steps:      # a step waits while an earlier one it depends on isn't done
        if s["state"] == "ready" and any(d not in done for d in s["depends"]):
            s["state"] = "waiting"
            s["waiting_for"] = [d for d in s["depends"] if d not in done]
    return {"year": year, "years": years(), "steps": steps, "done": len(done), "of": len(steps)}


def allowed() -> bool:
    from flask import session

    return bool(session.get("user") and session.get("desk") and not session.get("student") and ss.is_admin())


@bp.route("/summer")
def page():
    from . import spa

    if not allowed():
        return jsonify({"error": "forbidden", "message": "For Insights admins."}), 403
    return spa.page("summer", TITLE) or ("", 404)


@bp.route("/api/summer")
def api():
    if not allowed():
        return jsonify({"error": "forbidden", "message": "For Insights admins."}), 403
    year = request.args.get("year") or years()[0]
    if year not in years():
        return jsonify({"error": "bad", "message": "Choose a school year like 2027-28."}), 400
    return jsonify(view(year))
