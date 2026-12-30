"""Looking ahead: next year's and the year after's sections and teaching load,
from students' 4-year plans, and where graduation requirements will pinch.

For the people who keep the 4-year planner (and Insights admins). For each of
the next two school years:

* who will be enrolled (current students by class year, plus the new students
  the school expects, entered here);
* for each course, how many have planned it, and an estimate that also counts
  students who haven't planned that year yet (and the new students) the way
  the planned students in their grade did;
* sections (the estimate over the course's capacity in that year's Scheduler
  setup, or the section size here), and per department the sections and
  teachers they'd take (sections over the sections a teacher takes);
* by class year, how many students still have a graduation requirement their
  plans don't cover, and which.

Read from what Insights keeps; nothing is changed. An estimate, and it says so.
"""

from __future__ import annotations

import math

from flask import Blueprint, current_app, jsonify, request, session

from . import settings_store as ss
from .store import StoreError

bp = Blueprint("ahead", __name__)

DOC = ("planner_meta", "looking_ahead")


def _store():
    return current_app.extensions["request_store"]


def can_use() -> bool:
    return bool(session.get("user")) and not session.get("student") and (ss.is_admin() or ss.can_edit("planner"))


def settings() -> dict:
    return {"size": 16, "per_teacher": 5, "incoming": {}, **(_store().get(*DOC) or {})}


def _capacities(label: str) -> dict[str, int]:
    try:
        from .scheduler import _setup

        return {c["code"].lower(): int(c.get("capacity") or 0) for c in _setup(label)["courses"] if c.get("code")}
    except Exception:  # noqa: BLE001 - no Scheduler setup for that year
        return {}


def _ravenna(label: str) -> dict[int, int] | None:
    try:
        from . import admits

        return admits.incoming_by_grade(label)
    except Exception:  # noqa: BLE001 - Ravenna not set up, or its last check unreadable
        return None


def project(today) -> dict:
    from .planner import STUDENTS, _class_of, classify, config, is_current, is_sample, summarize, year_label, year_of

    cfg = config()
    subjects = {r["id"]: r["name"] for r in cfg["requirements"]}
    opts = settings()
    this = year_of(today)
    docs = []
    for d in _store().all(STUDENTS):
        if is_sample(d.get("student_id") or 0) or not is_current(d, today):
            continue
        cls = d.get("class_of") or _class_of(d.get("email", ""), cfg)
        if cls:
            docs.append({**d, "class_of": int(cls)})
    years = []
    for first in (this + 1, this + 2):
        label = year_label(first)
        spring = first + 1                     # a class of `spring` graduates this year: grade 12
        planned: dict[str, dict] = {}
        by_grade_planned: dict[int, int] = {}
        unplanned: dict[int, int] = {}
        enrolled = 0
        for d in docs:
            grade = 12 - (d["class_of"] - spring)
            if not 9 <= grade <= 12:
                continue
            enrolled += 1
            plan = ((d.get("plans") or {}).get(label) or {}).get("courses") or []
            if not plan:
                unplanned[grade] = unplanned.get(grade, 0) + 1
                continue
            by_grade_planned[grade] = by_grade_planned.get(grade, 0) + 1
            for c in plan:
                key = (c.get("code") or c.get("name") or "").lower()
                if not key or c.get("summer") or c.get("provider"):
                    continue
                subject = c.get("subject") or classify(c.get("code", ""), c.get("name", ""), cfg)["subject"]
                row = planned.setdefault(key, {"code": c.get("code", ""), "name": c.get("name", ""), "subject": subject,
                                               "planned": 0, "by_grade": {}})
                row["planned"] += 1
                row["by_grade"][grade] = row["by_grade"].get(grade, 0) + 1
        # New students: a number entered here goes to 9th grade; otherwise Ravenna's, grade by grade.
        entered = label in (opts["incoming"] or {})
        ravenna = _ravenna(label)
        by_grade_in = {9: int(opts["incoming"][label] or 0)} if entered else (ravenna or {})
        by_grade_in = {g: n for g, n in by_grade_in.items() if 9 <= g <= 12 and n}
        incoming = sum(by_grade_in.values())
        waiting = dict(unplanned)
        for g, n in by_grade_in.items():
            waiting[g] = waiting.get(g, 0) + n
        caps = _capacities(label)
        courses, depts = [], {}
        for key, row in planned.items():
            extra = 0.0
            for g, n in waiting.items():
                if n and by_grade_planned.get(g):
                    extra += n * row["by_grade"].get(g, 0) / by_grade_planned[g]
            estimate = round(row["planned"] + extra)
            cap = caps.get(key) or int(opts["size"])
            sections = math.ceil(estimate / cap) if estimate else 0
            courses.append({**{k: v for k, v in row.items() if k != "by_grade"}, "estimate": estimate, "capacity": cap,
                            "from_scheduler": bool(caps.get(key)), "sections": sections,
                            "department": subjects.get(row["subject"], row["subject"] or "Other")})
            dep = depts.setdefault(courses[-1]["department"], {"department": courses[-1]["department"], "sections": 0, "courses": 0})
            dep["sections"] += sections
            dep["courses"] += 1
        per = max(1, int(opts["per_teacher"]))
        for dep in depts.values():
            dep["teachers"] = round(dep["sections"] / per, 1)
        no_share = sorted(g for g, n in waiting.items() if n and not by_grade_planned.get(g))
        years.append({"label": label, "enrolled": enrolled + incoming, "incoming": incoming,
                      "incoming_from": "entered" if entered else ("ravenna" if ravenna else ""),
                      "ravenna_by_grade": {str(g): n for g, n in sorted((ravenna or {}).items())} if ravenna else None,
                      "incoming_by_grade": {str(g): n for g, n in sorted(by_grade_in.items())},
                      "planned_students": sum(by_grade_planned.values()),
                      "unplanned": {str(g): n for g, n in sorted(unplanned.items())}, "no_share_grades": no_share,
                      "courses": sorted(courses, key=lambda c: (c["department"], -c["estimate"])),
                      "departments": sorted(depts.values(), key=lambda d: -d["sections"]),
                      "sections": sum(c["sections"] for c in courses),
                      "teachers": round(sum(c["sections"] for c in courses) / per, 1)})
    gaps: dict[int, dict] = {}
    for d in docs:
        cls = d["class_of"]
        if cls <= this:
            continue
        try:
            s = summarize(d, cfg)
        except Exception:  # noqa: BLE001 - one odd record never hides the rest
            continue
        g = gaps.setdefault(cls, {"class_of": cls, "students": 0, "short": 0, "by_requirement": {}})
        g["students"] += 1
        names = {x["name"].split(":")[0] for x in s["gaps"]}
        if names:
            g["short"] += 1
            for n in names:
                g["by_requirement"][n] = g["by_requirement"].get(n, 0) + 1
    return {"years": years, "gaps": [gaps[k] for k in sorted(gaps)], "settings": opts}


@bp.route("/api/planner/ahead", methods=["GET", "POST"])
def ahead():
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from .desk import _csrf_ok

    if not (session.get("user") and session.get("desk")) or not can_use():
        return jsonify({"error": "forbidden", "message": "For the people who keep the 4-year planner."}), 403
    try:
        if request.method == "POST":
            if not _csrf_ok():
                return jsonify({"error": "csrf", "message": "Reload the page and try again."}), 400
            body = request.get_json(silent=True) or {}
            opts = settings()
            try:
                if "size" in body:
                    opts["size"] = max(1, min(60, int(body["size"])))
                if "per_teacher" in body:
                    opts["per_teacher"] = max(1, min(10, int(body["per_teacher"])))
                if "incoming" in body:
                    # A year given as null goes back to Ravenna's numbers.
                    opts["incoming"] = {str(k)[:7]: max(0, min(500, int(v or 0))) for k, v in (body.get("incoming") or {}).items()
                                        if v is not None}
            except (TypeError, ValueError):
                return jsonify({"error": "bad", "message": "Use whole numbers."}), 400
            _store().put(*DOC, opts)
        today = datetime.now(ZoneInfo(ss.school().timezone)).date()
        return jsonify(project(today))
    except StoreError:
        return jsonify({"error": "store", "message": "Couldn't read just now. Try again in a minute."}), 503
