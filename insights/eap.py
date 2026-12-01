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
reads the plan and adds check-ins. A teacher sees a plan only when the team
asks for their input, and only to give it. The student sees their plan,
their reflection and the actions, but not the team's notes on causes, the
check-in notes or the family log.
"""

from __future__ import annotations

import time
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

from flask import Blueprint, current_app, jsonify, render_template, request, session, url_for

from . import settings_store
from .canvas import CanvasAuthError, CanvasClient, CanvasError, CanvasPermissionError
from .oauth import clear_token, current_token
from .settings_store import school as school_settings
from .store import StoreError, new_id

bp = Blueprint("eap", __name__)

CASES = "eap_cases"
MAX_TEXT = 4000
KINDS = {"eap": "Extra Accountability Procedures", "warning": "Academic Warning (with an EAP)",
         "dca": "Delayed Course Advancement"}
REASONS = {"attendance": "Excessive tardies or absences", "missing": "Two or more late or missing assignments",
           "low": "Multiple assignment grades of C- or lower", "warning": "Academic Warning grades",
           "dca": "Passed a course below C-", "other": "Something else"}
CAUSES = {"personal": "Personal issues", "skills": "Academic skills", "conduct": "Behavior contrary to Community Expectations"}
PROCEDURES = ["Mandatory peer tutoring", "Mandatory office hours", "Recommended outside tutoring or coaching"]
STATUSES = {"open": "Open", "monitoring": "Monitoring", "closed": "Closed"}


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
    return ""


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
               long_term=doc.get("long_term", ""), meeting=doc.get("meeting") or {},
               reflection=doc.get("reflection") or {}, confirmed_by=doc.get("confirmed_by", ""),
               confirmed_at=doc.get("confirmed_at", ""), actions=doc.get("actions") or [],
               course=doc.get("course", ""), conditions=doc.get("conditions", ""), period=doc.get("period", ""))
    if rel in ("team", "advisor"):
        out.update(causes=doc.get("causes") or [], causes_note=doc.get("causes_note", "") if rel == "team" else "",
                   checkins=list(reversed(doc.get("checkins") or [])),
                   input=[{"course_id": int(k), **v} for k, v in (doc.get("input") or {}).items()],
                   student_email=doc.get("student_email", ""), reason_note=doc.get("reason_note", ""))
    if rel == "team":
        out.update(family=list(reversed(doc.get("family") or [])), log=list(reversed(doc.get("log") or []))[:40],
                   shared_with_student=doc.get("shared_with_student", True))
    if rel == "teacher":
        out["input"] = [{"course_id": int(k), **v} for k, v in (doc.get("input") or {}).items()
                        if me in (v.get("teacher_ids") or [])]
        out["actions"] = [a for a in out["actions"] if a.get("owner") in ("teacher", "student")]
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

    return render_template("eap.html", school_name=school_settings().name, csrf=csrf_token())


@bp.route("/api/eap")
@_guard
def overview():
    me = _me()
    store = _store()
    out = {"me": {"id": me["id"], "name": me["name"], "team": team(), "student": bool(session.get("student"))},
           "kinds": KINDS, "reasons": REASONS, "causes": CAUSES, "procedures": PROCEDURES, "statuses": STATUSES,
           "cutoff": school_settings().eap_low_cutoff, "mine": [], "advising": [], "input": [], "all": None}
    out["mine"] = [summary(d) for d in store.query(CASES, "student_id", "==", me["id"])
                   if d.get("shared_with_student", True) and d.get("status") != "closed"]
    if not session.get("student"):
        from .planner import my_advisees

        ids = sorted(my_advisees(me["id"]))
        for i in range(0, len(ids), 30):
            out["advising"] += [summary(d) for d in store.query(CASES, "student_id", "in", ids[i:i + 30])]
        for d in store.query(CASES, "teacher_ids", "array-contains", me["id"]):
            mine = [v for v in (d.get("input") or {}).values() if me["id"] in (v.get("teacher_ids") or [])]
            if mine:
                out["input"].append({**summary(d), "courses": [v.get("name", "") for v in mine],
                                     "waiting": sum(1 for v in mine if not v.get("text"))})
    if team():
        out["all"] = sorted((summary(d) for d in store.all(CASES)), key=lambda r: r["opened_at"], reverse=True)
    return jsonify(out)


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
           "next_checkin": _date(body.get("next_checkin")), "shared_with_student": True,
           "log": [{"at": now, "by": me["name"], "what": "Started the plan"}]}
    if body.get("snapshot", True):
        try:
            doc["checkins"].append({"id": new_id(), "at": now, "by": me["name"], "note": "Where things stood when the plan started.",
                                    "snapshot": snapshot(_client(), sid)})
        except CanvasPermissionError:
            pass
    doc_id = _store().create(CASES, doc)
    current_app.logger.info("eap %s started by user %s", doc_id, me["id"])
    return jsonify({"id": doc_id}), 201


@bp.route("/api/eap/cases/<doc_id>")
@_guard
def case(doc_id):
    doc, rel = _case(doc_id)
    return jsonify(_payload(doc, rel))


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
            what.append("procedures")
        if "long_term" in body:
            d["long_term"] = _text(body.get("long_term"))
            what.append("the longer-term plan")
        if "conditions" in body:
            d["conditions"] = _text(body.get("conditions"))
        if "next_checkin" in body:
            d["next_checkin"] = _date(body.get("next_checkin"))
        if "shared_with_student" in body:
            d["shared_with_student"] = bool(body["shared_with_student"])
        if body.get("status") in STATUSES and body["status"] != d.get("status"):
            d["status"] = body["status"]
            what.append("status: " + STATUSES[body["status"]])
        if body.get("confirm"):
            d["confirmed_by"], d["confirmed_at"] = me["name"], now
            what.append("confirmed the plan")
        if what:
            _log(d, "Changed " + ", ".join(what))
        return d

    saved = _store().update(CASES, doc_id, change)
    saved["id"] = doc_id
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

    def change(d):
        d.setdefault("checkins", []).append({"id": new_id(), "at": now, "by": me["name"], "note": note, "snapshot": snap})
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

    return jsonify({"courses": [{"id": c["id"], "name": c["name"], "teachers": [t["name"] for t in c["teachers"]]}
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
    _store().delete(CASES, doc_id)
    current_app.logger.warning("eap %s deleted by user %s", doc_id, _me()["id"])
    return jsonify({"ok": True})


# --- Home --------------------------------------------------------------------------


def home_items() -> list[dict]:
    if not settings_store.feature_on("eap"):
        return []
    me = _me()
    store = _store()
    out = []
    today = str(_today())
    if session.get("student"):
        for d in store.query(CASES, "student_id", "==", me["id"]):
            if d.get("status") == "closed" or not d.get("shared_with_student", True):
                continue
            left = [a for a in d.get("actions") or [] if a.get("owner") == "student" and not a.get("done")]
            if not (d.get("reflection") or {}).get("text"):
                out.append({"area": "eap", "kind": "student", "href": "/eap#case/" + d["id"],
                            "title": "Write your reflection", "detail": "For your academic support plan", "urgent": True})
            elif left:
                out.append({"area": "eap", "kind": "student", "href": "/eap#case/" + d["id"],
                            "title": f"{len(left)} step{'s' if len(left) != 1 else ''} in your support plan",
                            "detail": left[0]["text"][:120], "urgent": False, "due": left[0].get("due", "")})
        if out:
            session["eap"] = True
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
    if team():
        due = [d for d in store.all(CASES) if d.get("status") != "closed" and d.get("next_checkin") and d["next_checkin"] <= today]
        if due:
            out.append({"area": "eap", "kind": "team", "href": "/eap#all",
                        "title": f"{len(due)} support plan check-in{'s' if len(due) != 1 else ''} due",
                        "detail": ", ".join(d.get("student_name", "") for d in due[:4]), "urgent": True})
    if out or team():
        session["eap"] = True
    return out
