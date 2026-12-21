"""Extra Accountability Procedures (EAP): a plan for a student who is
struggling academically, started by the academic support team and tracked
until the student is back on track.

Only the people named for "Academic support" on the Settings page (the
Academic Dean, the Director of Student Support) start a plan; nothing is
flagged or started automatically. A plan records why it was started (the
handbook's markers: attendance, late or missing work, low grades, Academic
Warning), the meeting, likely causes (seen only by the team), an immediate
corrective action plan with owners and dates, the procedures that apply
(peer tutoring, office hours, outside tutoring...), a longer-term plan,
the student's own reflection, input from the student's teachers, regular
check-ins with a snapshot of grades and missing work read from Canvas, and
a log of contact with the family.

Who sees what: the team sees and changes everything. A student's advisor
reads the plan, gives their own input and adds check-ins (and, if they also
teach the student, input for that class when asked). The student's current teachers read the
whole plan too (unless the school turns that off), give input when asked,
and add quick notes ("came to office hours"); otherwise a teacher sees a
plan only when the team asks for their input, and only to give it. Nobody
but the team sees the family log or the team's notes on causes. The student sees their plan once
the team shares it (usually after the meeting): their reflection, the
actions, the procedures with when and where, their times (check-ins, office
hours) and how late and missing work has changed at each check-in, with any
note written for them; never the team's notes on causes, the check-in notes
or the family log.

Times: the team can set a check-in, office hours or tutoring for a date and
time, once or weekly. Each goes on the student's Canvas Calendar once the plan
is shared: added with the team member's Canvas sign-in if Canvas allows it
(admins), otherwise with the student's own the next time they open Insights.
Where Google Calendar is set up, it's also an invite for the student (when
messages to students are on), whoever set it, and the teacher it's with.
"""

from __future__ import annotations

import time
import re
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from flask import Blueprint, current_app, jsonify, render_template, request, session, url_for

from . import settings_store
from .canvas import CanvasAuthError, CanvasClient, CanvasError, CanvasPermissionError
from .oauth import clear_token, current_token
from .settings_store import school as school_settings
from .store import StoreError, new_id

bp = Blueprint("eap", __name__)

CASES = "eap_cases"
CLEANUP = "eap_calendar_cleanup"  # Canvas Calendar events left by deleted plans
MAX_TEXT = 4000
KINDS = {"eap": "Extra Accountability Procedures", "warning": "Academic Warning (with an EAP)",
         "dca": "Delayed Course Advancement"}
REASONS = {"attendance": "Excessive tardies or absences", "missing": "Two or more late or missing assignments",
           "low": "Multiple assignment grades of C- or lower", "warning": "Academic Warning grades",
           "dca": "Passed a course below C-", "other": "Something else"}
CAUSES = {"personal": "Personal issues", "skills": "Academic skills", "conduct": "Behavior contrary to Community Expectations"}
PROCEDURES = ["Mandatory peer tutoring", "Mandatory office hours", "Recommended outside tutoring or coaching"]
STATUSES = {"open": "Open", "monitoring": "Monitoring", "closed": "Closed"}
# Quick notes from the student's teachers, advisor or the team.
NOTE_KINDS = {"office_hours": "Came to office hours", "missed": "Missed office hours or a meeting",
              "work": "Caught up on work", "concern": "A concern", "note": "Note"}
CLASS_TEACHERS_STALE = 7 * 24 * 3600  # re-read who teaches the student a week later
TIME_KINDS = {"checkin": "Check-in", "office_hours": "Office hours", "tutoring": "Peer tutoring", "other": "Other"}


class Refusal(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def _store():
    return current_app.extensions["request_store"]


def _now() -> datetime:
    clock = current_app.extensions.get("clock")
    return clock() if clock else datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _today() -> date:
    return _now().astimezone(ZoneInfo(school_settings().timezone)).date()


def _me() -> dict:
    user = session.get("user") or {}
    uid = str(user.get("canvas_user_id") or "")
    return {"id": int(uid) if uid.isdigit() else 0, "name": user.get("name", ""),
            "email": (user.get("email") or "").lower()}


def _text(value, limit: int = MAX_TEXT) -> str:
    return str(value or "").replace("\r\n", "\n").strip()[:limit]


def _date(value) -> str:
    if not value:
        return ""
    try:
        return str(date.fromisoformat(str(value)[:10]))
    except ValueError:
        raise Refusal(400, f"{value} isn't a date.")


def _client() -> CanvasClient:
    token = current_token()
    if token is None:
        raise CanvasAuthError("no token", 401)
    s = current_app.config["SETTINGS"]
    return CanvasClient(s.canvas_base_url, token, current_app.extensions["http"],
                        sleep=current_app.extensions.get("sleep") or time.sleep)


def team() -> bool:
    """The academic support team: named on the Settings page (or an admin)."""
    return settings_store.can_edit("eap")


def _error(status: int, code: str, message: str, **extra):
    return jsonify({"error": code, "message": message, **extra}), status


def _guard(fn):
    def wrapper(*args, **kwargs):
        if not (session.get("user") and session.get("desk")):
            return _error(403, "forbidden", "Open Insights from the left-hand menu in Canvas.")
        if request.method != "GET":
            from .desk import _csrf_ok

            if not _csrf_ok():
                return _error(400, "csrf", "Reload the page and try again.")
        try:
            return fn(*args, **kwargs)
        except Refusal as e:
            return _error(e.status, "refused", e.message)
        except CanvasAuthError:
            clear_token()
            return _error(401, "reauth", "Canvas needs you to sign in again.", reauth_url=url_for("oauth.start", next="eap"))
        except CanvasPermissionError as e:
            current_app.logger.warning("eap: %s", e)
            return _error(403, "forbidden", "Canvas didn't allow that. " + str(e))
        except CanvasError as e:
            current_app.logger.warning("eap: %s", e)
            return _error(502, "canvas", "Canvas didn't respond as expected. Try again in a minute.")
        except StoreError as e:
            current_app.logger.error("eap store: %s", e)
            return _error(503, "store", "Couldn't save or read just now. Try again in a minute.")

    wrapper.__name__ = fn.__name__
    return wrapper


# --- Who sees a plan ----------------------------------------------------------------


def _relation(doc: dict) -> str:
    me = _me()["id"]
    if team():
        return "team"
    if doc.get("student_id") == me and doc.get("shared_with_student", True):
        return "student"
    from .planner import advises

    if advises(me, doc.get("student_id") or 0):
        return "advisor"
    if any(me in (t.get("teacher_ids") or []) for t in (doc.get("input") or {}).values()):
        return "teacher"
    if school_settings().eap_teachers_see and me in (doc.get("class_teacher_ids") or []):
        return "teacher"
    return ""


def _class_teachers(client: CanvasClient, student_id: int) -> dict | None:
    """Who teaches the student now, from Canvas ({"class_teacher_ids",
    "class_teachers_at"}), or None if Canvas wouldn't say."""
    from .recovery import _student_courses

    try:
        courses = _student_courses(client, student_id)
    except CanvasError:
        return None
    ids = sorted({t["id"] for c in courses for t in c.get("teachers") or []})
    if not ids:
        return None  # couldn't read teachers (the planner's copy has none): keep what we had
    return {"class_teacher_ids": ids, "class_teachers_at": time.time()}


def _refresh_class_teachers(doc_id: str, doc: dict) -> dict:
    """Keep the list of the student's teachers about a week fresh."""
    if time.time() - float(doc.get("class_teachers_at") or 0) < CLASS_TEACHERS_STALE:
        return doc
    found = _class_teachers(_client(), doc.get("student_id") or 0)
    if not found:
        return doc
    saved = _store().update(CASES, doc_id, lambda d: d.update(found))
    saved["id"] = doc_id
    return saved


def _case(doc_id: str) -> tuple[dict, str]:
    doc = _store().get(CASES, doc_id)
    if not doc:
        raise Refusal(404, "No such plan.")
    doc["id"] = doc_id
    rel = _relation(doc)
    if not rel:
        raise Refusal(403, "You can't see this plan.")
    return doc, rel


def _log(doc: dict, what: str) -> None:
    log = list(doc.get("log") or [])
    log.append({"at": _iso(_now()), "by": _me()["name"], "what": what})
    doc["log"] = log[-300:]


def _advisors(doc: dict) -> str:
    """The student's advisors now (advisories change), else as at the start."""
    from .planner import advisor_of

    return (advisor_of(doc.get("student_id") or 0) or {}).get("name") or doc.get("advisor_name", "")


def summary(doc: dict) -> dict:
    actions = doc.get("actions") or []
    checkins = doc.get("checkins") or []
    last = checkins[-1] if checkins else {}
    return {"id": doc["id"], "student_id": doc.get("student_id"), "student_name": doc.get("student_name", ""),
            "class_of": doc.get("class_of"), "kind": doc.get("kind"), "kind_label": KINDS.get(doc.get("kind"), ""),
            "status": doc.get("status"), "opened_at": doc.get("opened_at", ""), "opened_by": doc.get("opened_by", ""),
            "reasons": [REASONS.get(r, r) for r in doc.get("reasons") or []],
            "next_checkin": doc.get("next_checkin", ""), "actions": len(actions),
            "actions_done": sum(1 for a in actions if a.get("done")),
            "last_checkin": last.get("at", ""), "trend": [c.get("snapshot") for c in checkins if c.get("snapshot")][-6:],
            "confirmed": bool(doc.get("confirmed_by")), "advisor": _advisors(doc),
            "input_waiting": sum(1 for t in (doc.get("input") or {}).values() if not t.get("text"))}


def _payload(doc: dict, rel: str) -> dict:
    out = summary(doc)
    me = _me()["id"]
    out.update(relation=rel, procedures=doc.get("procedures") or [], other_procedure=doc.get("other_procedure", ""),
               long_term=doc.get("long_term", ""),
               reflection=doc.get("reflection") or {}, confirmed_by=doc.get("confirmed_by", ""),
               confirmed_at=doc.get("confirmed_at", ""), actions=doc.get("actions") or [],
               course=doc.get("course", ""), conditions=doc.get("conditions", ""), period=doc.get("period", ""),
               procedure_details=doc.get("procedure_details") or {},
               times=[_public_time(t) for t in doc.get("times") or []
                      if rel in ("team", "advisor", "student", "teacher") and not t.get("cancelled")])
    if rel == "student":
        # Within reason: the counts at each check-in, and any note written for them.
        out["checkins"] = [{"id": c["id"], "at": c["at"], "by": c.get("by", ""),
                            "student_note": c.get("student_note", ""),
                            "snapshot": {k: (c.get("snapshot") or {}).get(k) for k in ("missing", "late", "low", "at")}
                            if c.get("snapshot") else None}
                           for c in reversed(doc.get("checkins") or [])]
    sees_all = rel in ("team", "advisor") or (rel == "teacher" and school_settings().eap_teachers_see)
    if sees_all:
        out["notes"] = list(reversed(doc.get("staff_notes") or []))
        out["note_kinds"] = NOTE_KINDS
        # The meeting's notes are the team's record, not the student's.
        out["meeting"] = doc.get("meeting") or {}
        out.update(causes=doc.get("causes") or [], causes_note=doc.get("causes_note", "") if rel == "team" else "",
                   checkins=list(reversed(doc.get("checkins") or [])),
                   input=[{"course_id": int(k), **v} for k, v in (doc.get("input") or {}).items()],
                   advisor_input=doc.get("advisor_input") or {},
                   student_email=doc.get("student_email", ""), reason_note=doc.get("reason_note", ""))
    if rel == "team":
        out.update(family=list(reversed(doc.get("family") or [])), log=list(reversed(doc.get("log") or []))[:40],
                   shared_with_student=doc.get("shared_with_student", True))
    if rel == "teacher" and not sees_all:
        out["input"] = [{"course_id": int(k), **v} for k, v in (doc.get("input") or {}).items()
                        if me in (v.get("teacher_ids") or [])]
        out["actions"] = [a for a in out["actions"] if a.get("owner") in ("teacher", "student")]
        out["times"] = []
    if rel in ("teacher", "advisor"):
        # An advisor who also teaches the student gives input for their class too.
        out["my_input"] = [int(k) for k, v in (doc.get("input") or {}).items() if me in (v.get("teacher_ids") or [])]
    if rel == "teacher":
        out["student_email"] = ""
    return out


# --- Canvas: where the student stands now ---------------------------------------------


def snapshot(client: CanvasClient, student_id: int) -> dict:
    """Current grades, missing and late work, and low scores in each of the
    student's current courses, read as the signed-in staff member."""
    from .desk import _term_over

    s = school_settings()
    courses = []
    for c in client.get_all(f"/users/{student_id}/courses", {"enrollment_state": "active", "state[]": ["available"],
                                                             "include[]": ["term", "total_scores"]}):
        if _term_over(c):
            continue
        enr = next((e for e in c.get("enrollments") or [] if e.get("type") in ("student", "StudentEnrollment")), None)
        if not enr:
            continue
        row = {"course_id": c["id"], "name": c.get("name", ""), "score": enr.get("computed_current_score"),
               "missing": 0, "late": 0, "low": 0}
        try:
            subs = client.get_all(f"/courses/{c['id']}/students/submissions",
                                  {"student_ids[]": [student_id], "include[]": ["assignment"]})
            for sub in subs:
                a = sub.get("assignment") or {}
                if sub.get("missing") and not sub.get("excused"):
                    row["missing"] += 1
                if sub.get("late") and not sub.get("excused"):
                    row["late"] += 1
                pts = a.get("points_possible")
                if sub.get("score") is not None and pts and sub.get("workflow_state") == "graded" \
                        and sub["score"] / pts * 100 < s.eap_low_cutoff:
                    row["low"] += 1
        except CanvasPermissionError:
            row["unreadable"] = True
        courses.append(row)
    courses.sort(key=lambda r: r["name"].lower())
    return {"at": _iso(_now()), "courses": courses, "missing": sum(r["missing"] for r in courses),
            "late": sum(r["late"] for r in courses), "low": sum(r["low"] for r in courses),
            "below": sum(1 for r in courses if r["score"] is not None and r["score"] < s.eap_low_cutoff)}


# --- Pages ---------------------------------------------------------------------------


@bp.route("/eap")
def page():
    if not (session.get("user") and session.get("desk")):
        return render_template("message.html", title="Open Insights from Canvas",
                               message="Open Insights from the left-hand menu in Canvas, then choose Academic support."), 401
    from .desk import csrf_token

    from . import spa

    return spa.page("eap", "Academic support") or render_template("eap.html", school_name=school_settings().name, csrf=csrf_token())


@bp.route("/api/eap")
@_guard
def overview():
    me = _me()
    store = _store()
    if session.get("student"):
        student_sync()
    out = {"me": {"id": me["id"], "name": me["name"], "team": team(), "student": bool(session.get("student"))},
           "kinds": KINDS, "reasons": REASONS, "causes": CAUSES, "procedures": PROCEDURES, "statuses": STATUSES,
           "time_kinds": TIME_KINDS, "google_calendar": bool(getattr(_calendar(), "enabled", False)),
           "students_hear": _students_hear(),
           "cutoff": school_settings().eap_low_cutoff, "mine": [], "advising": [], "input": [], "teaching": [],
           "all": None}
    out["mine"] = [summary(d) for d in store.query(CASES, "student_id", "==", me["id"])
                   if d.get("shared_with_student", True) and d.get("status") != "closed"]
    if not session.get("student"):
        from .planner import my_advisees

        ids = sorted(my_advisees(me["id"]))
        for i in range(0, len(ids), 30):
            out["advising"] += [{**summary(d), "for_me": _asks(d, me["id"], "advisor")}
                                for d in store.query(CASES, "student_id", "in", ids[i:i + 30])]
        for d in store.query(CASES, "teacher_ids", "array-contains", me["id"]):
            mine = [v for v in (d.get("input") or {}).values() if me["id"] in (v.get("teacher_ids") or [])]
            if mine:
                out["input"].append({**summary(d), "courses": [v.get("name", "") for v in mine],
                                     "waiting": sum(1 for v in mine if not v.get("text")),
                                     "for_me": _asks(d, me["id"], "teacher")})
        out["teaching"] = []
        if school_settings().eap_teachers_see:
            asked = {r["id"] for r in out["input"]}
            out["teaching"] = [summary(d) for d in store.query(CASES, "class_teacher_ids", "array-contains", me["id"])
                               if d.get("status") != "closed" and d["id"] not in asked]
    if team():
        out["all"] = sorted((summary(d) for d in store.all(CASES)), key=lambda r: r["opened_at"], reverse=True)
    return jsonify(out)


def _asks(doc: dict, me: int, rel: str) -> list[str]:
    """What's still asked of this person on an open plan, in a few words."""
    if doc.get("status") == "closed":
        return []
    out = [f"Your input on {v.get('name', '')}" for v in (doc.get("input") or {}).values()
           if me in (v.get("teacher_ids") or []) and not v.get("text")]
    if rel == "advisor":
        if not (doc.get("advisor_input") or {}).get("text"):
            out.insert(0, "Your advisor input")
        steps = sum(1 for a in doc.get("actions") or [] if a.get("owner") == "advisor" and not a.get("done"))
        if steps:
            out.append(f"{steps} step{'s' if steps != 1 else ''} as advisor")
    return out


@bp.route("/api/eap/students")
@_guard
def find_students():
    if not team():
        raise Refusal(403, "Only the academic support team starts plans.")
    return _find()


def _find():
    q = _text(request.args.get("q"), 60).lower()
    if len(q) < 2:
        return jsonify({"students": []})
    from .planner import STUDENTS, is_current

    today = _today()
    found = {}
    for d in _store().all(STUDENTS):
        if d.get("history") and not is_current(d, today):
            continue
        if q in (d.get("name") or "").lower() or q in (d.get("email") or "").lower():
            found[int(d["student_id"])] = {"id": int(d["student_id"]), "name": d.get("name", ""), "email": d.get("email", "")}
    for p in _store().all("people"):
        if p.get("student") and str(p.get("id", "")).isdigit() and (q in (p.get("name") or "").lower() or q in (p.get("email") or "").lower()):
            found.setdefault(int(p["id"]), {"id": int(p["id"]), "name": p.get("name", ""), "email": p.get("email", "")})
    return jsonify({"students": sorted(found.values(), key=lambda p: p["name"].lower())[:15]})


@bp.route("/api/eap/cases", methods=["POST"])
@_guard
def create():
    if not team():
        raise Refusal(403, "Only the academic support team starts plans.")
    body = request.get_json(silent=True) or {}
    kind = body.get("kind") if body.get("kind") in KINDS else "eap"
    try:
        sid = int(body.get("student_id"))
    except (TypeError, ValueError):
        raise Refusal(400, "Choose a student.")
    reasons = [r for r in body.get("reasons") or [] if r in REASONS]
    if not reasons:
        raise Refusal(400, "Choose at least one reason.")
    from .desk import _class_year
    from .planner import advisor_of

    me, now = _me(), _iso(_now())
    email = _text(body.get("student_email"), 200).lower()
    adv = advisor_of(sid) or {}
    doc = {"student_id": sid, "student_name": _text(body.get("student_name"), 200), "student_email": email,
           "class_of": _class_year(email), "kind": kind, "status": "open", "reasons": reasons,
           "reason_note": _text(body.get("reason_note"), 2000), "period": _text(body.get("period"), 80),
           "course": _text(body.get("course"), 200), "conditions": "",
           "opened_at": now, "opened_by": me["name"], "advisor_id": adv.get("id"), "advisor_name": adv.get("name", ""),
           "meeting": {"date": _date(body.get("meeting_date")), "attendees": "", "notes": ""},
           "causes": [], "causes_note": "", "actions": [], "procedures": [], "other_procedure": "", "long_term": "",
           "reflection": {}, "input": {}, "teacher_ids": [], "checkins": [], "family": [],
           "next_checkin": _date(body.get("next_checkin")), "shared_with_student": False, "times": [],
           "log": [{"at": now, "by": me["name"], "what": "Started the plan"}]}
    if body.get("snapshot", True):
        try:
            doc["checkins"].append({"id": new_id(), "at": now, "by": me["name"], "note": "Where things stood when the plan started.",
                                    "snapshot": snapshot(_client(), sid)})
        except CanvasPermissionError:
            pass
    found = _class_teachers(_client(), sid)
    if found:
        doc.update(found)
    doc_id = _store().create(CASES, doc)
    current_app.logger.info("eap %s started by user %s", doc_id, me["id"])
    return jsonify({"id": doc_id}), 201


@bp.route("/api/eap/cases/<doc_id>")
@_guard
def case(doc_id):
    doc, rel = _case(doc_id)
    if rel == "team" and doc.get("status") != "closed":
        try:
            doc = _refresh_class_teachers(doc_id, doc)
        except StoreError:
            pass
    return jsonify(_payload(doc, rel))


@bp.route("/api/eap/cases/<doc_id>/notes", methods=["POST"])
@_guard
def add_note(doc_id):
    """A quick note from a teacher, the advisor or the team: "came to office
    hours", say. Not shown to the student."""
    doc, rel = _case(doc_id)
    if rel not in ("team", "advisor", "teacher") or (rel == "teacher" and not school_settings().eap_teachers_see):
        raise Refusal(403, "Only the student's teachers, advisor and the team add notes.")
    body = request.get_json(silent=True) or {}
    kind = body.get("kind") if body.get("kind") in NOTE_KINDS else "note"
    text = _text(body.get("text"), 2000)
    if kind == "note" and not text:
        raise Refusal(400, "Write the note first.")
    me = _me()
    note = {"id": new_id(), "at": _iso(_now()), "by": me["name"], "by_id": me["id"], "kind": kind, "text": text}

    def change(d):
        d["staff_notes"] = (list(d.get("staff_notes") or []) + [note])[-500:]
        _log(d, "Note: " + NOTE_KINDS[kind])
        return d

    saved = _store().update(CASES, doc_id, change)
    saved["id"] = doc_id
    return jsonify(_payload(saved, rel))


@bp.route("/api/eap/cases/<doc_id>/notes/<nid>/delete", methods=["POST"])
@_guard
def delete_note(doc_id, nid):
    doc, rel = _case(doc_id)
    note = next((n for n in doc.get("staff_notes") or [] if n.get("id") == nid), None)
    if not note:
        raise Refusal(404, "That note is already gone.")
    if rel != "team" and note.get("by_id") != _me()["id"]:
        raise Refusal(403, "Only whoever wrote a note, or the team, removes it.")

    def change(d):
        d["staff_notes"] = [n for n in d.get("staff_notes") or [] if n.get("id") != nid]
        return d

    saved = _store().update(CASES, doc_id, change)
    saved["id"] = doc_id
    return jsonify(_payload(saved, rel))


def _clean_actions(raw) -> list[dict]:
    out = []
    for a in (raw or [])[:40]:
        if not isinstance(a, dict) or not _text(a.get("text"), 500):
            continue
        out.append({"id": _text(a.get("id"), 40) or new_id(), "text": _text(a.get("text"), 500),
                    "owner": a.get("owner") if a.get("owner") in ("student", "teacher", "advisor", "team") else "student",
                    "due": _date(a.get("due")), "done": bool(a.get("done")), "done_at": _text(a.get("done_at"), 40)})
    return out


@bp.route("/api/eap/cases/<doc_id>", methods=["POST"])
@_guard
def save(doc_id):
    """The team changes the plan: meeting, causes, actions, procedures,
    long-term plan, next check-in, status, confirmation."""
    doc, rel = _case(doc_id)
    if rel != "team":
        raise Refusal(403, "Only the academic support team changes the plan.")
    body = request.get_json(silent=True) or {}
    me, now = _me(), _iso(_now())

    def change(d):
        what = []
        if "meeting" in body and isinstance(body["meeting"], dict):
            m = body["meeting"]
            d["meeting"] = {"date": _date(m.get("date")), "attendees": _text(m.get("attendees"), 500), "notes": _text(m.get("notes"))}
            what.append("the meeting")
        if "causes" in body:
            d["causes"] = [c for c in body.get("causes") or [] if c in CAUSES]
            d["causes_note"] = _text(body.get("causes_note"))
            what.append("causes")
        if "actions" in body:
            d["actions"] = _clean_actions(body["actions"])
            what.append("actions")
        if "procedures" in body:
            d["procedures"] = [p for p in body.get("procedures") or [] if p in PROCEDURES]
            d["other_procedure"] = _text(body.get("other_procedure"), 500)
            details = body.get("procedure_details") if isinstance(body.get("procedure_details"), dict) else {}
            keep = set(d["procedures"]) | ({d["other_procedure"]} if d["other_procedure"] else set())
            d["procedure_details"] = {k: _text(v, 500) for k, v in details.items() if k in keep and _text(v, 500)}
            what.append("procedures")
        if "long_term" in body:
            d["long_term"] = _text(body.get("long_term"))
            what.append("the longer-term plan")
        if "conditions" in body:
            d["conditions"] = _text(body.get("conditions"))
        if "next_checkin" in body:
            d["next_checkin"] = _date(body.get("next_checkin"))
        if "shared_with_student" in body and bool(body["shared_with_student"]) != d.get("shared_with_student", True):
            d["shared_with_student"] = bool(body["shared_with_student"])
            what.append("shared it with the student" if d["shared_with_student"] else "hid it from the student")
        if body.get("status") in STATUSES and body["status"] != d.get("status"):
            d["status"] = body["status"]
            what.append("status: " + STATUSES[body["status"]])
        if body.get("confirm"):
            d["confirmed_by"], d["confirmed_at"] = me["name"], now
            what.append("confirmed the plan")
        if what:
            _log(d, "Changed " + ", ".join(what))
        return d

    before = doc.get("shared_with_student", True), doc.get("status")
    saved = _store().update(CASES, doc_id, change)
    saved["id"] = doc_id
    if saved.get("status") == "closed" and before[1] != "closed":
        _cancel_upcoming(doc_id)
        saved = canvas_sync(doc_id)
    elif saved.get("shared_with_student", True) != before[0]:
        _invite_student(saved)
        saved = canvas_sync(doc_id)
    return jsonify(_payload(saved, rel))


@bp.route("/api/eap/cases/<doc_id>/checkins", methods=["POST"])
@_guard
def checkin(doc_id):
    """A check-in: a note, and (by default) a fresh snapshot from Canvas."""
    doc, rel = _case(doc_id)
    if rel not in ("team", "advisor"):
        raise Refusal(403, "Only the team and the student's advisor add check-ins.")
    body = request.get_json(silent=True) or {}
    note = _text(body.get("note"))
    snap = None
    if body.get("snapshot", True):
        try:
            snap = snapshot(_client(), doc["student_id"])
        except CanvasPermissionError:
            snap = None
    if not note and not snap:
        raise Refusal(400, "Write a note, or let Insights read where things stand in Canvas.")
    me, now = _me(), _iso(_now())

    found = _class_teachers(_client(), doc["student_id"]) if snap else None

    def change(d):
        if found:
            d.update(found)
        d.setdefault("checkins", []).append({"id": new_id(), "at": now, "by": me["name"], "note": note, "snapshot": snap,
                                             "student_note": _text(body.get("student_note"), 1000)})
        if rel == "team" and "next_checkin" in body:
            d["next_checkin"] = _date(body.get("next_checkin"))
        _log(d, "Checked in")
        return d

    saved = _store().update(CASES, doc_id, change)
    saved["id"] = doc_id
    return jsonify(_payload(saved, rel))


@bp.route("/api/eap/cases/<doc_id>/family", methods=["POST"])
@_guard
def family(doc_id):
    doc, rel = _case(doc_id)
    if rel != "team":
        raise Refusal(403, "Only the team logs contact with the family.")
    note = _text((request.get_json(silent=True) or {}).get("note"), 2000)
    if not note:
        raise Refusal(400, "Say what was shared.")
    me, now = _me(), _iso(_now())

    def change(d):
        d.setdefault("family", []).append({"at": now, "by": me["name"], "note": note})
        _log(d, "Logged contact with the family")
        return d

    saved = _store().update(CASES, doc_id, change)
    saved["id"] = doc_id
    return jsonify(_payload(saved, rel))


@bp.route("/api/eap/cases/<doc_id>/courses")
@_guard
def courses(doc_id):
    """The student's current classes, to choose whose teachers to ask."""
    doc, rel = _case(doc_id)
    if rel != "team":
        raise Refusal(403, "Only the team asks for teacher input.")
    from .recovery import _student_courses

    return jsonify({"courses": [{"id": c["id"], "name": c["name"], "teachers": [t["name"] for t in c["teachers"]],
                                 "teacher_ids": [t["id"] for t in c["teachers"]]}
                                for c in _student_courses(_client(), doc["student_id"])]})


@bp.route("/api/eap/cases/<doc_id>/input", methods=["POST"])
@_guard
def ask_input(doc_id):
    """The team asks the student's teachers for input on a course."""
    doc, rel = _case(doc_id)
    if rel != "team":
        raise Refusal(403, "Only the team asks for teacher input.")
    from .recovery import _student_courses

    client = _client()
    wanted = {int(c) for c in (request.get_json(silent=True) or {}).get("course_ids") or [] if str(c).isdigit()}
    courses = [c for c in _student_courses(client, doc["student_id"]) if c["id"] in wanted]
    if not courses:
        raise Refusal(400, "Choose at least one of the student's classes.")
    sent = 0

    def change(d):
        inp = dict(d.get("input") or {})
        for c in courses:
            old = inp.get(str(c["id"])) or {}
            inp[str(c["id"])] = {"name": c["name"], "teacher_ids": [t["id"] for t in c["teachers"]],
                                 "teacher_names": [t["name"] for t in c["teachers"]], "text": old.get("text", ""),
                                 "by": old.get("by", ""), "at": old.get("at", ""), "asked_at": _iso(_now())}
        d["input"] = inp
        d["teacher_ids"] = sorted({t for v in inp.values() for t in v.get("teacher_ids") or []})
        _log(d, "Asked for teacher input: " + ", ".join(c["name"] for c in courses))
        return d

    saved = _store().update(CASES, doc_id, change)
    from . import notify

    sent = notify.to_teachers(
        client, [{"id": c["id"], "name": c["name"], "teacher_ids": [t["id"] for t in c["teachers"]]} for c in courses],
        lambda names: f"Your input: {doc.get('student_name', '')}",
        lambda names: f"The academic support team has started a plan for {doc.get('student_name', '')} and would like "
                      f"your input on {names}: what you're seeing, and what would help. It's in "
                      f"{school_settings().menu_label} > Academic support.", first=True)
    saved["id"] = doc_id
    out = _payload(saved, rel)
    out["messaged"] = sent
    return jsonify(out)


@bp.route("/api/eap/cases/<doc_id>/input/<int:course_id>", methods=["POST"])
@_guard
def give_input(doc_id, course_id):
    doc, rel = _case(doc_id)
    entry = (doc.get("input") or {}).get(str(course_id))
    if not entry:
        raise Refusal(404, "No input was asked for that class.")
    me = _me()
    if rel != "team" and me["id"] not in (entry.get("teacher_ids") or []):
        raise Refusal(403, "Only that class's teachers give input.")
    text = _text((request.get_json(silent=True) or {}).get("text"))
    if not text:
        raise Refusal(400, "Write your input first.")

    def change(d):
        d["input"][str(course_id)].update(text=text, by=me["name"], at=_iso(_now()))
        _log(d, "Teacher input for " + entry.get("name", ""))
        return d

    saved = _store().update(CASES, doc_id, change)
    saved["id"] = doc_id
    return jsonify(_payload(saved, rel))


@bp.route("/api/eap/cases/<doc_id>/advisor-input", methods=["POST"])
@_guard
def give_advisor_input(doc_id):
    """The advisor's own input: what they see across the student's classes."""
    doc, rel = _case(doc_id)
    if rel not in ("advisor", "team"):
        raise Refusal(403, "Only the student's advisor gives advisor input.")
    text = _text((request.get_json(silent=True) or {}).get("text"))
    if not text:
        raise Refusal(400, "Write your input first.")
    me = _me()

    def change(d):
        d["advisor_input"] = {"text": text, "by": me["name"], "at": _iso(_now())}
        _log(d, "Advisor input")
        return d

    saved = _store().update(CASES, doc_id, change)
    saved["id"] = doc_id
    return jsonify(_payload(saved, rel))


@bp.route("/api/eap/cases/<doc_id>/reflection", methods=["POST"])
@_guard
def reflect(doc_id):
    doc, rel = _case(doc_id)
    if rel not in ("student", "team"):
        raise Refusal(403, "The student writes their reflection.")
    text = _text((request.get_json(silent=True) or {}).get("text"))
    if not text:
        raise Refusal(400, "Write your reflection first.")

    def change(d):
        d["reflection"] = {"text": text, "at": _iso(_now()), "by": _me()["name"]}
        _log(d, "Reflection written")
        return d

    saved = _store().update(CASES, doc_id, change)
    saved["id"] = doc_id
    return jsonify(_payload(saved, rel))


@bp.route("/api/eap/cases/<doc_id>/actions/<aid>", methods=["POST"])
@_guard
def tick(doc_id, aid):
    """Mark an action done: the team, or the student for their own."""
    doc, rel = _case(doc_id)
    action = next((a for a in doc.get("actions") or [] if a["id"] == aid), None)
    if not action:
        raise Refusal(404, "No such action.")
    if not (rel == "team" or (rel == "student" and action.get("owner") == "student")
            or (rel == "advisor" and action.get("owner") == "advisor")):
        raise Refusal(403, "You can't change that action.")
    done = bool((request.get_json(silent=True) or {}).get("done", True))

    def change(d):
        for a in d.get("actions") or []:
            if a["id"] == aid:
                a["done"], a["done_at"] = done, _iso(_now()) if done else ""
        return d

    saved = _store().update(CASES, doc_id, change)
    saved["id"] = doc_id
    return jsonify(_payload(saved, rel))


@bp.route("/api/eap/cases/<doc_id>/delete", methods=["POST"])
@_guard
def delete(doc_id):
    doc, rel = _case(doc_id)
    if rel != "team":
        raise Refusal(403, "Only the team deletes plans.")
    _cancel_upcoming(doc_id)
    left = [i for t in (canvas_sync(doc_id).get("times") or []) for i in t.get("canvas_ids") or []]
    if left:  # Canvas didn't let the team remove them: the student's own sign-in will
        _store().create(CLEANUP, {"student_id": doc.get("student_id"), "ids": left})
    _store().delete(CASES, doc_id)
    current_app.logger.warning("eap %s deleted by user %s", doc_id, _me()["id"])
    return jsonify({"ok": True})


# --- Times: check-ins, office hours, tutoring, on the student's calendar -------------


def _calendar():
    return current_app.extensions["calendar"]


def _students_hear() -> bool:
    from .notify import students_on

    return students_on()


def _tz() -> ZoneInfo:
    return ZoneInfo(school_settings().timezone)


def _public_time(t: dict) -> dict:
    out = {k: t.get(k, "") for k in ("id", "kind", "title", "with_name", "date", "start", "minutes", "where",
                                      "weekly_until", "by", "invited")}
    out["in_canvas"] = bool(t.get("canvas_ids"))
    return out


def _title(doc: dict, t: dict, student: bool = False) -> str:
    """The calendar event's name: says nothing about a support plan."""
    who = doc.get("student_name", "")
    if t["kind"] == "checkin":
        return f"Check-in with {t['with_name']}" if student or not who else f"Check-in: {who} with {t['with_name']}"
    what = t["title"] or TIME_KINDS[t["kind"]]
    with_ = f" with {t['with_name']}" if t.get("with_name") else ""
    return f"{what}{with_}" if student or not who else f"{what}: {who}{with_}"


def _attendees(doc: dict, t: dict) -> list[dict]:
    from .notify import students_on

    emails = [t.get("by_email"), t.get("with_email")]
    if doc.get("shared_with_student", True) and students_on() and doc.get("status") != "closed":
        emails.insert(0, doc.get("student_email"))
    seen, out = set(), []
    for e in emails:
        if e and e not in seen:
            seen.add(e)
            out.append({"email": e})
    return out


def _event(doc: dict, t: dict) -> dict:
    day = date.fromisoformat(t["date"])
    h, m = (int(x) for x in t["start"].split(":"))
    start = datetime(day.year, day.month, day.day, h, m, tzinfo=_tz())
    tz = school_settings().timezone
    event = {"summary": _title(doc, t, student=True),
             "description": f"Set up in {school_settings().menu_label} in Canvas." + (f"\n\nWhere: {t['where']}" if t.get("where") else ""),
             "location": t.get("where", ""),
             "start": {"dateTime": start.isoformat(), "timeZone": tz},
             "end": {"dateTime": (start + timedelta(minutes=t["minutes"])).isoformat(), "timeZone": tz},
             "attendees": _attendees(doc, t), "visibility": "private", "guestsCanInviteOthers": False,
             "guestsCanModify": False, "reminders": {"useDefault": True}}
    if t.get("weekly_until"):
        until = date.fromisoformat(t["weekly_until"])
        event["recurrence"] = [f"RRULE:FREQ=WEEKLY;UNTIL={until:%Y%m%d}T235959Z"]
    return event


def _weeks(t: dict) -> int:
    if not t.get("weekly_until"):
        return 0
    return (date.fromisoformat(t["weekly_until"]) - date.fromisoformat(t["date"])).days // 7


def _canvas_add(client: CanvasClient, doc: dict, t: dict) -> list[int]:
    """Put a time on the student's Canvas Calendar (weekly ones as a series)."""
    day = date.fromisoformat(t["date"])
    h, m = (int(x) for x in t["start"].split(":"))
    start = datetime(day.year, day.month, day.day, h, m, tzinfo=_tz())
    data = {"calendar_event[context_code]": f"user_{doc['student_id']}",
            "calendar_event[title]": _title(doc, t, student=True),
            "calendar_event[start_at]": _iso(start),
            "calendar_event[end_at]": _iso(start + timedelta(minutes=t["minutes"])),
            "calendar_event[location_name]": t.get("where", ""),
            "calendar_event[description]": f"Set up in {school_settings().menu_label}."}
    if _weeks(t):
        data.update({"calendar_event[duplicate][count]": str(_weeks(t)),
                     "calendar_event[duplicate][interval]": "1", "calendar_event[duplicate][frequency]": "weekly"})
    out = client.post("/calendar_events", data) or {}
    return [int(out["id"])] + [int(x["calendar_event"]["id"]) for x in out.get("duplicates") or []
                               if (x.get("calendar_event") or {}).get("id")]


def canvas_sync(doc_id: str, client: CanvasClient | None = None) -> dict:
    """Add the plan's upcoming times to the student's Canvas Calendar, and take
    cancelled ones off, with whatever Canvas sign-in is at hand. What Canvas
    doesn't allow waits for the student's own sign-in."""
    doc = _store().get(CASES, doc_id) or {}
    if not doc:
        return doc
    doc["id"] = doc_id
    client = client or _client()
    today = _today()
    shared = doc.get("shared_with_student", True) and doc.get("status") != "closed"
    done: dict[str, list[int] | None] = {}
    for t in doc.get("times") or []:
        try:
            if t.get("canvas_ids") and (t.get("cancelled") or not shared):
                for i in t["canvas_ids"]:
                    client.delete(f"/calendar_events/{i}", {"cancel_reason": "No longer needed"})
                done[t["id"]] = []
            elif not t.get("canvas_ids") and shared and _upcoming(t, today):
                done[t["id"]] = _canvas_add(client, doc, t)
        except (CanvasPermissionError, CanvasAuthError):
            continue  # waits for the student's own sign-in
        except CanvasError as e:
            current_app.logger.warning("eap canvas calendar: %s", e)
    if not done:
        return doc

    def change(d):
        for t in d.get("times") or []:
            if t["id"] in done:
                t["canvas_ids"] = done[t["id"]]
        return d

    saved = _store().update(CASES, doc_id, change)
    saved["id"] = doc_id
    return saved


def _canvas_waiting(doc: dict) -> bool:
    today = _today()
    shared = doc.get("shared_with_student", True) and doc.get("status") != "closed"
    return any((t.get("canvas_ids") and (t.get("cancelled") or not shared))
               or (not t.get("canvas_ids") and shared and _upcoming(t, today)) for t in doc.get("times") or [])


def student_sync() -> None:
    """When a student opens Insights: put any times the team couldn't add on
    their own Canvas Calendar. Only reads Canvas if something is waiting."""
    me = _me()
    if not (session.get("student") and me["id"]):
        return
    try:
        for d in _store().query(CASES, "student_id", "==", me["id"]):
            if _canvas_waiting(d):
                canvas_sync(d["id"])
        for c in _store().query(CLEANUP, "student_id", "==", me["id"]):
            client = _client()
            for i in c.get("ids") or []:
                try:
                    client.delete(f"/calendar_events/{i}", {"cancel_reason": "No longer needed"})
                except CanvasPermissionError:
                    pass
            _store().delete(CLEANUP, c["id"])
    except (CanvasError, StoreError) as e:
        current_app.logger.info("eap student calendar sync: %s", e)


def _next_on(t: dict, today: str) -> str:
    """The next day this time happens, from today (weekly ones repeat)."""
    first = date.fromisoformat(t["date"])
    now = date.fromisoformat(today)
    if first >= now or not t.get("weekly_until"):
        return t["date"]
    nxt = first + timedelta(days=((now - first).days + 6) // 7 * 7)
    return str(nxt) if str(nxt) <= t["weekly_until"] else ""


def _when_text(t: dict, today: str) -> str:
    day = date.fromisoformat(_next_on(t, today))
    h, m = (int(x) for x in t["start"].split(":"))
    clock = f"{(h % 12) or 12}:{m:02d} {'AM' if h < 12 else 'PM'}"
    return f"{day:%a}, {day:%b} {day.day}, {clock}"


def _upcoming(t: dict, today: date) -> bool:
    last = t.get("weekly_until") or t.get("date")
    return not t.get("cancelled") and bool(last) and date.fromisoformat(last) >= today


def _invite_student(doc: dict) -> None:
    """After sharing or hiding the plan: add or take the student off its upcoming times."""
    today = _today()
    for t in doc.get("times") or []:
        if t.get("event_id") and _upcoming(t, today):
            try:
                _calendar().update(t["event_id"], {"attendees": _attendees(doc, t)})
            except Exception as e:  # noqa: BLE001 - best effort; the time is on the plan either way
                current_app.logger.warning("eap invite update: %s", e)


def _cancel_upcoming(doc_id: str) -> dict:
    """Closing or deleting a plan takes its upcoming times off calendars."""
    today = _today()
    doc = _store().get(CASES, doc_id) or {}
    for t in doc.get("times") or []:
        if t.get("event_id") and _upcoming(t, today):
            try:
                _calendar().cancel(t["event_id"])
            except Exception as e:  # noqa: BLE001
                current_app.logger.warning("eap invite cancel: %s", e)

    def change(d):
        for t in d.get("times") or []:
            if _upcoming(t, today):
                t["cancelled"] = True
        return d

    if not doc:
        return doc
    saved = _store().update(CASES, doc_id, change)
    saved["id"] = doc_id
    return saved


@bp.route("/api/eap/cases/<doc_id>/times", methods=["POST"])
@_guard
def add_time(doc_id):
    """Set a check-in, office hours or tutoring time for the student, once or
    weekly, and send calendar invites."""
    doc, rel = _case(doc_id)
    if rel != "team":
        raise Refusal(403, "Only the academic support team sets times.")
    if doc.get("status") == "closed":
        raise Refusal(400, "This plan is closed.")
    body = request.get_json(silent=True) or {}
    kind = body.get("kind") if body.get("kind") in TIME_KINDS else None
    if not kind:
        raise Refusal(400, "Choose what it's for.")
    day = _date(body.get("date"))
    if not day:
        raise Refusal(400, "Choose the day.")
    if date.fromisoformat(day) < _today():
        raise Refusal(400, "Choose a day from today on.")
    start = _text(body.get("start"), 5)
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", start):
        raise Refusal(400, "Choose a start time.")
    try:
        minutes = int(body.get("minutes") or 30)
    except (TypeError, ValueError):
        minutes = 30
    minutes = max(5, min(minutes, 240))
    until = _date(body.get("weekly_until"))
    if until and not day < until <= str(date.fromisoformat(day) + timedelta(days=200)):
        raise Refusal(400, "Repeat weekly until a later day, within the school year.")
    me = _me()
    with_name, with_email = _text(body.get("with_name"), 200), ""
    if str(body.get("with_id") or "").isdigit():
        from .desk import _emails

        with_email = _emails([int(body["with_id"])]).get(int(body["with_id"]), "")
    elif body.get("with_me") or (kind == "checkin" and not with_name):
        with_name = with_name or me["name"]
    if kind != "other" and not with_name:
        raise Refusal(400, "Say who it's with.")
    t = {"id": new_id(), "kind": kind, "title": _text(body.get("title"), 120) if kind == "other" else "",
         "with_name": with_name, "with_email": with_email, "date": day, "start": start, "minutes": minutes,
         "where": _text(body.get("where"), 200), "weekly_until": until, "by": me["name"], "by_email": me["email"],
         "at": _iso(_now())}
    if kind == "other" and not t["title"]:
        raise Refusal(400, "Say what it's for.")
    cal = _calendar()
    try:
        t["event_id"] = cal.create(_event(doc, t)) if getattr(cal, "enabled", False) else ""
    except Exception as e:  # noqa: BLE001
        current_app.logger.warning("eap invite: %s", e)
        t["event_id"] = ""
    t["invited"] = [a["email"] for a in _attendees(doc, t)] if t["event_id"] else []

    def change(d):
        d.setdefault("times", []).append(t)
        if kind == "checkin" and (not d.get("next_checkin") or d["next_checkin"] < str(_today()) or day < d["next_checkin"]):
            d["next_checkin"] = day
        _log(d, f"Set a time: {TIME_KINDS[kind]} {day}" + (" weekly" if until else ""))
        return d

    saved = _store().update(CASES, doc_id, change)
    saved = canvas_sync(doc_id)
    out = _payload(saved, rel)
    out["calendar"] = bool(t["event_id"])
    return jsonify(out)


@bp.route("/api/eap/cases/<doc_id>/times/<tid>/cancel", methods=["POST"])
@_guard
def cancel_time(doc_id, tid):
    doc, rel = _case(doc_id)
    if rel != "team":
        raise Refusal(403, "Only the academic support team changes times.")
    t = next((x for x in doc.get("times") or [] if x["id"] == tid), None)
    if not t:
        raise Refusal(404, "No such time.")
    if t.get("event_id"):
        try:
            _calendar().cancel(t["event_id"])
        except Exception as e:  # noqa: BLE001
            current_app.logger.warning("eap invite cancel: %s", e)

    def change(d):
        for x in d.get("times") or []:
            if x["id"] == tid:
                x["cancelled"] = True
        _log(d, f"Cancelled a time: {TIME_KINDS.get(t['kind'], '')} {t['date']}")
        return d

    _store().update(CASES, doc_id, change)
    return jsonify(_payload(canvas_sync(doc_id), rel))


# --- Home --------------------------------------------------------------------------


def home_items() -> list[dict]:
    if not settings_store.feature_on("eap"):
        return []
    me = _me()
    store = _store()
    out = []
    today = str(_today())
    if session.get("student"):
        student_sync()
        has_plan = False
        for d in store.query(CASES, "student_id", "==", me["id"]):
            if d.get("status") == "closed" or not d.get("shared_with_student", True):
                continue
            has_plan = True  # the menu shows Academic support whether or not anything is due
            soon = sorted((t for t in d.get("times") or [] if not t.get("cancelled")
                           and today <= _next_on(t, today) <= str(_today() + timedelta(days=6))),
                          key=lambda t: _next_on(t, today) + t["start"])
            if soon:
                t = soon[0]
                out.append({"area": "eap", "kind": "student", "href": "/eap#case/" + d["id"],
                            "title": _title(d, t, student=True), "detail": _when_text(t, today) + (f" · {t['where']}" if t.get("where") else ""),
                            "urgent": False, "due": _next_on(t, today)})
            left = [a for a in d.get("actions") or [] if a.get("owner") == "student" and not a.get("done")]
            if not (d.get("reflection") or {}).get("text"):
                out.append({"area": "eap", "kind": "student", "href": "/eap#case/" + d["id"],
                            "title": "Write your reflection", "detail": "For your academic support plan", "urgent": True})
            elif left:
                out.append({"area": "eap", "kind": "student", "href": "/eap#case/" + d["id"],
                            "title": f"{len(left)} step{'s' if len(left) != 1 else ''} in your support plan",
                            "detail": left[0]["text"][:120], "urgent": False, "due": left[0].get("due", "")})
        session["eap"] = has_plan
        return out
    for d in store.query(CASES, "teacher_ids", "array-contains", me["id"]):
        mine = [v.get("name", "") for v in (d.get("input") or {}).values()
                if me["id"] in (v.get("teacher_ids") or []) and not v.get("text")]
        if mine and d.get("status") != "closed":
            out.append({"area": "eap", "kind": "teacher", "href": "/eap#case/" + d["id"],
                        "title": f"Your input on {d.get('student_name', '')}", "detail": ", ".join(mine), "urgent": True})
    from .planner import my_advisees

    mine = sorted(my_advisees(me["id"]))
    if mine and any(store.query(CASES, "student_id", "in", mine[i:i + 30]) for i in range(0, len(mine), 30)):
        session["eap"] = True
    if school_settings().eap_teachers_see and any(d.get("status") != "closed" for d in
                                                   store.query(CASES, "class_teacher_ids", "array-contains", me["id"])):
        session["eap"] = True
    if team():
        due = [d for d in store.all(CASES) if d.get("status") != "closed" and d.get("next_checkin") and d["next_checkin"] <= today]
        if due:
            out.append({"area": "eap", "kind": "team", "href": "/eap#all",
                        "title": f"{len(due)} support plan check-in{'s' if len(due) != 1 else ''} due",
                        "detail": ", ".join(d.get("student_name", "") for d in due[:4]), "urgent": True})
    if out or team():
        session["eap"] = True
    return out
