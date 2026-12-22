"""Student profiles: one student at a glance, across Insights.

Read only from what Insights keeps (never Canvas), so a profile opens at
once. Each section shows only to the people who'd see that information in
its own part of Insights, and only while that part is switched on:

- Classes (from the 4-year planner's copy of Canvas) and the advisor: anyone
  who can open the profile.
- Requests (planned absences, accommodated tests): admins, Requests and
  Student support editors and the advisor see them all; a teacher sees the
  ones in their own classes.
- Work recovery: admins, coordinators, Student support editors and the
  advisor; a teacher sees plans that include their classes.
- Academic support: admins, the academic support team and the advisor see a
  summary; a teacher sees a plan only when their input was asked for.
- 4-year plan: admins, the planner's keepers, Student support editors and
  the advisor.
- College counseling: admins and counselors; a teacher sees the letters the
  student asked them for.

A teacher with none of these has no profile to open. Students don't use
profiles: their Home page already shows them everything about themselves.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

from flask import Blueprint, current_app, jsonify, render_template, session

from . import settings_store
from .settings_store import school as school_settings
from .store import StoreError

bp = Blueprint("profile", __name__)


def _store():
    return current_app.extensions["request_store"]


def _today() -> date:
    clock = current_app.extensions.get("clock")
    now = clock() if clock else datetime.now(timezone.utc)
    return now.astimezone(ZoneInfo(school_settings().timezone)).date()


def _error(status: int, message: str):
    return jsonify({"error": "refused", "message": message}), status


def _launched() -> bool:
    return bool(session.get("user") and session.get("desk"))


def viewer() -> dict:
    """What this person may see, across all students."""
    can = settings_store.can_edit
    admin = settings_store.is_admin() or settings_store.canvas_admin()
    on = settings_store.feature_on
    return {"id": settings_store.my_id(), "admin": admin, "support": admin or can("support"),
            "requests": admin or can("requests") or can("support"), "recovery": admin or can("recovery") or can("support"),
            "eap": admin or can("eap"), "planner": admin or can("planner") or can("support"),
            "counseling": admin or can("counseling"), "attendance": admin or settings_store.my_id() in settings_store.editor_ids("attendance"),
            "on": {k: on(k) for k in settings_store.FEATURES}}


def _broad(v: dict) -> bool:
    return any(v[k] for k in ("admin", "support", "requests", "recovery", "eap", "planner", "counseling", "attendance"))


def _advisor_of(sid: int) -> dict:
    from .planner import advisor_of

    return advisor_of(sid) or {}


# --- Who the person can look up ---------------------------------------------------------


def _involved(v: dict) -> set[int]:
    """Students a teacher or advisor is tied to through Insights."""
    me, store, out = v["id"], _store(), set()
    from .planner import my_advisees

    out |= set(my_advisees(me))
    for coll, field in (("absences", "teacher_ids"), ("recovery_plans", "teacher_ids"), ("eap_cases", "teacher_ids")):
        try:
            for d in store.query(coll, field, "array-contains", me):
                if d.get("student_id"):
                    out.add(int(d["student_id"]))
        except StoreError:
            pass
    for b in store.query("bookings", "teacher_ids", "array-contains", me):
        if b.get("student_id"):
            out.add(int(b["student_id"]))
    for s in store.query("counsel_students", "rec_teacher_ids", "array-contains", me):
        out.add(int(s.get("student_id") or s["id"]))
    return out


def _everyone() -> dict[int, dict]:
    from .planner import STUDENTS, is_current

    today, found = _today(), {}
    for d in _store().all(STUDENTS):
        if d.get("history") and not is_current(d, today):
            continue
        sid = int(d.get("student_id") or d["id"])
        found[sid] = {"id": sid, "name": d.get("name", ""), "email": d.get("email", ""), "class_of": d.get("class_of")}
    for p in _store().all("people"):
        if p.get("student") and str(p.get("id", "")).isdigit():
            found.setdefault(int(p["id"]), {"id": int(p["id"]), "name": p.get("name", ""), "email": p.get("email", ""),
                                            "class_of": None})
    return found


def _class_year(email: str):
    from .desk import _class_year

    return _class_year(email)


# --- Pages ---------------------------------------------------------------------------------


@bp.route("/students")
def page():
    if not _launched():
        return render_template("message.html", title="Open Insights from Canvas",
                               message="Open Insights from the left-hand menu in Canvas, then choose Students."), 401
    if session.get("student"):
        return render_template("message.html", title="Not for students",
                               message="Your Home page in Insights shows everything about you."), 403
    from . import spa
    from .desk import csrf_token

    return spa.page("students", "Students") or render_template("students.html", school_name=school_settings().name, csrf=csrf_token())


@bp.route("/api/students")
def lookup():
    if not _launched() or session.get("student"):
        return _error(403, "Open Insights from Canvas first.")
    v = viewer()
    people = _everyone()
    ids = set(people) if _broad(v) else _involved(v)
    from .planner import my_advisees

    advisees = set(my_advisees(v["id"]))
    rows = []
    for sid in ids:
        p = people.get(sid) or _name_from_records(sid)
        if not p:
            continue
        rows.append({**p, "class_of": p.get("class_of") or _class_year(p.get("email", "")), "mine": sid in advisees})
    rows.sort(key=lambda r: (r["name"] or "").lower())
    return jsonify({"students": rows, "all": _broad(v), "advising": bool(advisees)})


def _name_from_records(sid: int) -> dict | None:
    for coll in ("absences", "recovery_plans", "eap_cases", "bookings"):
        for d in _store().query(coll, "student_id", "==", sid):
            return {"id": sid, "name": d.get("student_name", ""), "email": d.get("student_email", ""), "class_of": None}
    d = _store().get("counsel_students", str(sid))
    if d:
        return {"id": sid, "name": d.get("name", ""), "email": d.get("email", ""), "class_of": d.get("class_of")}
    return None


def _seen(sid: int, sections: list[dict]) -> str:
    """Mark what's new on this profile since this person last opened it, and
    remember today as their last look. Returns the date of the last look."""
    from datetime import date as _date

    store = current_app.extensions["request_store"]
    me = str((session.get("user") or {}).get("canvas_user_id") or "")
    if not me:
        return ""
    prefs = store.get("people_prefs", me) or {}
    seen = dict(prefs.get("seen_students") or {})
    last = seen.get(str(sid), "")
    if last:
        for sec in sections:
            for r in sec.get("rows") or []:
                if str(r.get("when") or "")[:10] > last:
                    r["new"] = True
    today = str(_date.today())
    if last != today:
        seen[str(sid)] = today
        if len(seen) > 400:
            seen = dict(sorted(seen.items(), key=lambda kv: kv[1])[-400:])
        try:
            store.put("people_prefs", me, {**prefs, "seen_students": seen})
        except StoreError:
            pass
    return last


@bp.route("/api/students/<int:sid>")
def profile(sid: int):
    if not _launched() or session.get("student"):
        return _error(403, "Open Insights from Canvas first.")
    try:
        return _profile(sid)
    except StoreError as e:
        current_app.logger.error("profile store: %s", e)
        return _error(503, "Couldn't read just now. Try again in a minute.")


def _profile(sid: int):
    v = viewer()
    me = v["id"]
    store, today, on = _store(), _today(), v["on"]
    adv = _advisor_of(sid)
    advisor = me in (adv.get("ids") or [])
    broad = _broad(v) or advisor
    from .planner import STUDENTS, active_course

    pdoc = store.get(STUDENTS, str(sid)) or {}
    who = (_everyone().get(sid) if broad else None) or _name_from_records(sid) or {}
    name = pdoc.get("name") or who.get("name", "")
    email = pdoc.get("email") or who.get("email", "")
    sections = []

    # Requests --------------------------------------------------------------
    if on.get("absences") or on.get("bookings"):
        all_ = v["requests"] or advisor
        rows = []
        for a in sorted(store.query("absences", "student_id", "==", sid), key=lambda a: a.get("start", ""), reverse=True):
            mine = [c for c in (a.get("courses") or {}).values() if all_ or me in (c.get("teacher_ids") or [])]
            if not mine or a.get("status") == "cancelled":
                continue
            pending = sum(1 for c in mine if c.get("status") == "pending")
            rows.append({"text": "Planned absence: " + _span(a.get("start"), a.get("end")),
                         "detail": "; ".join(a.get("reasons") or []) + " · " + ", ".join(c.get("name", "") for c in mine),
                         "state": f"{pending} waiting" if pending else "approved", "hot": bool(pending),
                         "when": a.get("start", ""), "upcoming": (a.get("end") or "") >= str(today),
                         "href": "/requests#absence/" + a["id"]})
        for b in sorted(store.query("bookings", "student_id", "==", sid), key=lambda b: b.get("date", ""), reverse=True):
            if not all_ and me not in (b.get("teacher_ids") or []):
                continue
            if b.get("status") == "cancelled":
                continue
            rows.append({"text": "Accommodated test: " + b.get("course_name", ""),
                         "detail": ", ".join(b.get("accommodations") or []) + (" · " + (b.get("assessment") or {}).get("name", "") if (b.get("assessment") or {}).get("name") else ""),
                         "state": "needs a time" if b.get("status") == "needs_time" else "scheduled",
                         "hot": b.get("status") == "needs_time", "when": b.get("date", ""),
                         "upcoming": (b.get("date") or "") >= str(today), "href": "/requests"})
        if rows or all_:
            rows.sort(key=lambda r: (not r["upcoming"], r["when"] if r["upcoming"] else "", r["when"]), reverse=False)
            sections.append({"key": "requests", "title": "Absences and tests", "href": "/requests", "rows": rows[:12],
                             "empty": "No planned absences or accommodated tests."})

    # Class attendance (from Blackbaud's list) ------------------------------------
    if on.get("blackbaud"):
        from . import class_attendance

        sec = class_attendance.profile_section(sid, me, (session.get("user") or {}).get("email", ""), advisor)
        if sec:
            sections.append(sec)

    # Work recovery ------------------------------------------------------------
    if on.get("recovery"):
        all_ = v["recovery"] or advisor
        rows = []
        for p in sorted(store.query("recovery_plans", "student_id", "==", sid), key=lambda p: p.get("created_at", ""), reverse=True):
            if not all_ and me not in (p.get("teacher_ids") or []):
                continue
            cs = list((p.get("courses") or {}).values())
            waiting = sum(1 for c in cs if c.get("status") == "waiting")
            items = [i for c in cs for i in c.get("items") or [] if i.get("decision") in ("required", "modified")]
            done = sum(1 for i in items if i.get("student_done"))
            rows.append({"text": ("After an absence: " if p.get("kind") == "absence" else "Joined mid-year: ") + _span(p.get("start"), p.get("end")),
                         "detail": f"{len(cs) - waiting} of {len(cs)} classes filled in" + (f" · {done} of {len(items)} done by the student" if items else ""),
                         "state": "closed" if p.get("status") == "closed" else ("waiting on teachers" if waiting else "open"),
                         "hot": p.get("status") != "closed" and bool(waiting), "when": p.get("start", ""),
                         "href": "/recovery#plan/" + p["id"]})
        if rows or all_:
            sections.append({"key": "recovery", "title": "Work recovery", "href": "/recovery", "rows": rows,
                             "empty": "No work recovery plans."})

    # Academic support ----------------------------------------------------------
    if on.get("eap"):
        all_ = v["eap"] or advisor
        rows = []
        from .eap import KINDS, REASONS, STATUSES

        for e in sorted(store.query("eap_cases", "student_id", "==", sid), key=lambda e: e.get("opened_at", ""), reverse=True):
            asked = [c for c in (e.get("input") or {}).values() if me in (c.get("teacher_ids") or [])]
            if not all_ and not asked:
                continue
            snaps = [c.get("snapshot") for c in e.get("checkins") or [] if c.get("snapshot")]
            trend = " → ".join(str(s["missing"] + s["late"]) for s in snaps[-4:])
            row = {"text": KINDS.get(e.get("kind"), "Plan"), "state": STATUSES.get(e.get("status"), "").lower(),
                   "hot": e.get("status") == "open", "when": (e.get("opened_at") or "")[:10], "href": "/eap#case/" + e["id"]}
            if all_:
                row["detail"] = "; ".join(REASONS.get(r, r) for r in e.get("reasons") or []) + (
                    f" · late and missing: {trend}" if trend else "") + (
                    f" · next check-in {_span(e['next_checkin'], '')}" if e.get("next_checkin") and e.get("status") != "closed" else "")
            else:
                row["detail"] = "Your input asked for: " + ", ".join(c.get("name", "") for c in asked) + (
                    "" if all(c.get("text") for c in asked) else " (not given yet)")
            rows.append(row)
        if rows or all_:
            sections.append({"key": "eap", "title": "Academic support", "href": "/eap", "rows": rows,
                             "empty": "No academic support plans."})

    # 4-year plan ---------------------------------------------------------------
    if on.get("planner") and (v["planner"] or advisor):
        rows = []
        for label, plan in sorted((pdoc.get("plans") or {}).items()):
            st = plan.get("status") or "draft"
            rows.append({"text": f"Plan for {label}", "detail": f"{len(plan.get('courses') or [])} courses",
                         "state": {"submitted": "waiting for approval", "approved": "approved", "changes": "changes asked"}.get(st, "draft"),
                         "hot": st == "submitted", "when": "", "href": "/planner#student/" + str(sid)})
        sections.append({"key": "planner", "title": "4-year plan", "href": "/planner#student/" + str(sid), "rows": rows,
                         "empty": "No plans started yet."})

    # College counseling -------------------------------------------------------------
    if on.get("counseling"):
        from .counseling import part_on

        cdoc = store.get("counsel_students", str(sid)) or {}
        rows = []
        if v["counseling"] and part_on("lists"):
            cols = cdoc.get("colleges") or []
            if cols:
                sent = sum(1 for c in cols if c.get("stage") not in ("Considering", "Applying", "Withdrawn", "", None))
                admitted = sum(1 for c in cols if c.get("stage") in ("Admitted", "Enrolling"))
                nxt = sorted(c["deadline"] for c in cols if c.get("deadline") and c["deadline"] >= str(today)
                             and c.get("stage") in ("Considering", "Applying"))
                enrolling = next((c.get("name", "") for c in cols if c.get("stage") == "Enrolling"), "")
                rows.append({"text": f"College list: {len(cols)} college{'s' if len(cols) != 1 else ''}",
                             "detail": f"{sent} applied, {admitted} admitted" + (f" · enrolling at {enrolling}" if enrolling else "")
                                       + (f" · next deadline {_span(nxt[0], "")}" if nxt else ""),
                             "state": "", "hot": False, "when": "", "href": "/counseling#student/" + str(sid)})
        if v["counseling"] and part_on("questionnaires"):
            # Each questionnaire they've answered, with the answers to read here.
            from .counseling import config as ccfg

            given = cdoc.get("answers") or {}
            for q in ccfg()["questionnaires"]:
                a = given.get(q["id"]) or {}
                if a.get("status") not in ("submitted", "draft"):
                    continue
                vals = a.get("answers") or {}
                answers = []
                for qq in q.get("questions") or []:
                    val = vals.get(qq.get("id"))
                    if isinstance(val, list):
                        val = ", ".join(str(x) for x in val)
                    answers.append({"label": qq.get("label", ""), "value": "" if val in (None, "") else str(val)})
                rows.append({"text": q.get("title", "Questionnaire"),
                             "detail": "Sent " + _span(a.get("submitted_at", ""), "") if a.get("status") == "submitted" else "Started, not sent yet",
                             "state": "", "hot": False, "when": "", "href": "/counseling#student/" + str(sid),
                             "answers": answers})
        for r in (cdoc.get("recs") or []) if part_on("letters") else []:
            if r.get("status") == "withdrawn" or not (v["counseling"] or r.get("teacher_id") == me):
                continue
            rows.append({"text": "Letter: " + r.get("teacher_name", ""), "detail": r.get("course", ""),
                         "state": {"requested": "waiting for the teacher", "accepted": "writing", "submitted": "sent",
                                   "declined": "declined"}.get(r.get("status"), r.get("status", "")), "hot": r.get("status") == "requested",
                         "when": (r.get("requested_at") or "")[:10],
                         "href": "/counseling#student/" + str(sid) if v["counseling"] else "/counseling#letters"})
        if rows or v["counseling"]:
            sections.append({"key": "counseling", "title": "College counseling", "href": "/counseling", "rows": rows,
                             "empty": "Nothing yet."})

    if not broad and not sections:
        return _error(403, "You don't have anything in Insights about this student.")
    # Teachers who reached here only through one class don't get empty sections from the broad roles.
    sections = [s for s in sections if s["rows"] or broad]

    classes = [{"name": c.get("name", ""), "code": c.get("code", "")} for c in pdoc.get("history") or [] if active_course(c, today)]
    links = []
    if v["support"] and on.get("support"):
        links.append({"href": "/support#student=" + str(sid), "text": "Grades and missing work (Student support)"})
    last_seen = _seen(sid, sections)
    from . import periods

    now = periods.where_now(email) if email and periods.on() else None
    from . import meetings

    return jsonify({"last_seen": last_seen, "now": now, "meeting": meetings.team(), "student": {"id": sid, "name": name, "email": email if broad else "",
                                "class_of": pdoc.get("class_of") or _class_year(email),
                                "advisor": adv.get("name", ""), "advisors": len(adv.get("ids") or [])},
                    "you": "advisor" if advisor else ("staff" if _broad(v) else "teacher"),
                    "classes": sorted(classes, key=lambda c: c["name"].lower()), "sections": sections, "links": links})


def _span(start, end) -> str:
    def fmt(s):
        try:
            d = date.fromisoformat(str(s)[:10])
        except ValueError:
            return ""
        return d.strftime("%a %b ") + str(d.day)
    a, b = fmt(start or ""), fmt(end or "")
    return a if not b or a == b else f"{a} to {b}"


def sees_page() -> bool:
    """For the menu: anyone with a broad role, any advisor, or a teacher
    tied to students through Insights."""
    if not _launched() or session.get("student"):
        return False
    v = viewer()
    if _broad(v):
        return True
    from .planner import my_advisees

    return bool(my_advisees(v["id"])) or bool(_involved(v))
