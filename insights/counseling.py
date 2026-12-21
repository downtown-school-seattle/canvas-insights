"""College counseling: questionnaires, college lists and recommendation
letters, in one place instead of a form per task.

Counselors (named on the Settings page) build questionnaires for a class
year: the activities reflection for the counselor letter, conference prep,
feedback after a conference, the senior checklist. Students answer in
Insights, can save and come back, and see what's due. Counselors see who
hasn't answered (with their emails, to remind them), every answer, and
summaries of the multiple-choice questions.

Students keep their college list here (each application's plan, deadline
and result), so counselors see every deadline coming up and, in spring, the
class's results by college. Students ask teachers for recommendation
letters from the teachers Canvas says they've had, answering the questions
teachers want for a letter once per teacher; teachers see the requests and
the answers, accept or decline, and mark each letter sent. Counselors see
who's writing for whom and how many letters each teacher has.

Who sees what: counselors (and Insights admins) see everything, including
private notes on each student. A student sees their own. A teacher sees only
the letter requests sent to them.
"""

from __future__ import annotations

import re
import time
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from flask import Blueprint, current_app, jsonify, render_template, request, session, url_for

from . import settings_store
from .canvas import CanvasAuthError, CanvasClient, CanvasError, CanvasPermissionError
from .oauth import clear_token, current_token
from .settings_store import school as school_settings
from .sources import parse_time
from .store import StoreError, new_id

bp = Blueprint("counseling", __name__)

META = "counsel_meta"
STUDENTS = "counsel_students"
MAX_TEXT = 6000
TEACHERS_STALE = 6 * 3600

QUESTION_TYPES = {"short": "Short answer", "long": "Paragraph", "choice": "One choice", "multi": "Checkboxes",
                  "scale": "Scale 1 to 5", "date": "Date", "number": "Number"}
PLANS = ["Early Decision", "Early Decision II", "Early Action", "Restrictive Early Action", "Regular Decision",
         "Rolling", "Other"]
STAGES = ["Considering", "Applying", "Submitted", "Admitted", "Waitlisted", "Deferred", "Denied", "Withdrawn",
          "Enrolling"]
REC_STATES = {"requested": "Asked", "accepted": "Writing", "declined": "Declined", "submitted": "Sent",
              "withdrawn": "Withdrawn"}


def _q(qid, kind, label, help_text="", required=True, options=None):
    out = {"id": qid, "type": kind, "label": label, "help": help_text, "required": required}
    if options:
        out["options"] = options
    return out


# Starting points, from the forms the counseling office used before. A
# counselor copies one, changes it, and opens it for a class year.
TEMPLATES = [
    {"key": "activities", "title": "Activities in context",
     "intro": "For your counselor letter. Write for your counselor, not an admissions office, in your own voice: "
              "your words help the letter about you be accurate and real. An activity is anything you do in a "
              "structured, steady way outside class: a club, a job, a sport, service, or a personal pursuit like "
              "art or reading. Context is how, where and with whom, and most of all why.",
     "questions": [
         _q("a1", "long", "Activity 1", "Name it, where it happens, what you do (assume your counselor doesn't know it) "
            "and the grade you started. Then what gives it power: what you get from it, what you'd lose if you "
            "stopped, and what it's taught you about yourself."),
         _q("a2", "long", "Activity 2", "The same, for another activity."),
         _q("a3", "long", "Activity 3", "The same, for a third.", required=False),
         _q("other", "long", "Anything else that would help me describe your experience here",
            "Challenges, academic or personal, that you didn't mention before.", required=False),
     ]},
    {"key": "conference", "title": "After your college conference",
     "intro": "Thank you for taking a few minutes: your feedback keeps these conferences useful.",
     "questions": [
         _q("heard", "choice", "Did you feel your thoughts, concerns and questions were heard?",
            options=["Yes, completely", "Mostly", "Somewhat", "No, not really"]),
         _q("knew", "choice", "Did your counselor know you well and prepare the conference for you?",
            options=["Yes, completely", "Mostly", "Somewhat", "No, not really"]),
         _q("clear", "choice", "Was the information clear and helpful?",
            options=["Yes, very clear", "Mostly clear", "Somewhat unclear", "Not clear at all"]),
         _q("confident", "choice", "How confident are you about the next step: researching colleges?",
            options=["Very confident", "Somewhat confident", "Neutral", "Uncertain"]),
         _q("family", "choice", "Did it help you and your family talk about the process?",
            options=["Yes, definitely", "Somewhat", "Not really", "No, it didn't change anything"]),
         _q("feel", "choice", "How do you feel about your college search now?",
            options=["More at ease and confident", "About the same as before", "More concerned or unsure"]),
         _q("value", "scale", "How valuable was the conference in preparing you for what's next?",
            "1 is not valuable, 5 is extremely valuable."),
         _q("better", "long", "What could have made it more useful for you?", required=False),
         _q("else", "long", "Anything else you'd like to share?", required=False),
     ]},
    {"key": "checklist", "title": "Senior checklist",
     "intro": "Everything the school needs from you this fall, in one place.",
     "questions": [
         _q("legal", "short", "Your full legal name, for your diploma and transcript",
            "Exactly as on your birth certificate or passport (or a court order changing your name)."),
         _q("sweatshirt", "choice", "Senior sweatshirt size", required=False, options=["XS", "S", "M", "L", "XL", "2XL"]),
         _q("custom", "short", "Sweatshirt customization", required=False),
         _q("height", "short", "Height, for your cap and gown", required=False),
         _q("gown", "choice", "Gown size", "If you're under the weights listed for your height, choose Standard.",
            options=["Standard", "Weight * 1", "Weight * 2"], required=False),
         _q("songs", "long", "Two songs from the soundtrack of your life"),
         _q("quote", "long", "Your senior quote for the yearbook"),
     ]},
]

# What a teacher asks before writing a letter (answered once per teacher).
DEFAULT_REC_QUESTIONS = [
    _q("adjectives", "long", "Two or three adjectives that describe you in this class, and how they relate to "
       "your biggest area of growth"),
    _q("topic", "long", "Your favorite topic, and how your connection to it showed in your work",
       "If you mention a paper or project, say its topic or your role."),
    _q("challenge", "long", "A challenge you had in this class, and the steps you took to meet it"),
    _q("proud", "long", "The project or collaboration you're proudest of: your part, why it matters to you, "
       "and how your strengths showed"),
    _q("deeper", "long", "Something that made you dig deeper, or that helped you outside school", required=False),
]


class Refusal(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


# --- Plumbing ---------------------------------------------------------------------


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


def counselor() -> bool:
    return settings_store.can_edit("counseling")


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
            return _error(401, "reauth", "Canvas needs you to sign in again.",
                          reauth_url=url_for("oauth.start", next="counseling"))
        except CanvasPermissionError as e:
            current_app.logger.warning("counseling: %s", e)
            return _error(403, "forbidden", "Canvas didn't allow that. " + str(e))
        except CanvasError as e:
            current_app.logger.warning("counseling: %s", e)
            return _error(502, "canvas", "Canvas didn't respond as expected. Try again in a minute.")
        except StoreError as e:
            current_app.logger.error("counseling store: %s", e)
            return _error(503, "store", "Couldn't save or read just now. Try again in a minute.")

    wrapper.__name__ = fn.__name__
    return wrapper


# --- Class years ------------------------------------------------------------------


def school_year() -> int:
    from .planner import year_of

    return year_of(_today())


def class_of(email: str) -> int | None:
    from .planner import _class_of, config as planner_config

    try:
        return _class_of(email or "", planner_config())
    except Exception:  # noqa: BLE001
        return None


def grade_of(cls: int | None) -> int | None:
    if not cls:
        return None
    return 12 - (cls - (school_year() + 1))


def senior_class() -> int:
    return school_year() + 1


def sees_page() -> bool:
    """Counselors, anyone with a letter request, students in the grades the
    counselors chose (juniors and seniors unless changed), and any class
    with an open questionnaire."""
    if not (session.get("user") and session.get("desk")):
        return False
    if counselor():
        return True
    if session.get("student"):
        cls = class_of((session.get("user") or {}).get("email", ""))
        if grade_of(cls) in school_settings().counseling_grades and any(part_on(p) for p in ("questionnaires", "lists", "letters")):
            return True
        return part_on("questionnaires") and any(q.get("status") == "open" and cls in (q.get("class_of") or [])
                                                 for q in config()["questionnaires"])
    return bool(session.get("counseling")) and part_on("letters")


# --- Stored data ------------------------------------------------------------------


def config() -> dict:
    doc = _store().get(META, "config") or {}
    return {"questionnaires": doc.get("questionnaires") or [],
            "rec_questions": doc.get("rec_questions") or [dict(q) for q in DEFAULT_REC_QUESTIONS],
            "rec_max": int(doc.get("rec_max") or 3), "rec_due": doc.get("rec_due", ""),
            "rec_note": doc.get("rec_note", ""), "rec_classes": doc.get("rec_classes") or [senior_class()]}


def _save_config(change) -> dict:
    store = _store()
    if store.get(META, "config") is None:
        store.put(META, "config", {})

    def fn(d):
        change(d)
        d["updated_by"] = _me()["name"]
        d["updated_at"] = _iso(_now())
        return d

    store.update(META, "config", fn)
    return config()


def _student_doc(student_id: int, name: str = "", email: str = "", create: bool = False) -> dict:
    store = _store()
    doc = store.get(STUDENTS, str(student_id))
    if doc is None:
        if not create:
            return {"student_id": student_id, "name": name, "email": email, "answers": {}, "colleges": [],
                    "recs": [], "notes": [], "class_of": class_of(email)}
        doc = {"student_id": student_id, "name": name, "email": email, "class_of": class_of(email), "answers": {},
               "colleges": [], "recs": [], "rec_teacher_ids": [], "notes": []}
        store.put(STUDENTS, str(student_id), doc)
    return doc


def _update_student(student_id: int, change) -> dict:
    me = _me()
    if _store().get(STUDENTS, str(student_id)) is None:
        if student_id == me["id"]:
            _student_doc(student_id, me["name"], me["email"], create=True)
        else:
            from .planner import STUDENTS as PLANNER

            p = _store().get(PLANNER, str(student_id)) or {}
            _student_doc(student_id, p.get("name", ""), p.get("email", ""), create=True)

    def fn(d):
        change(d)
        d["rec_teacher_ids"] = sorted({r["teacher_id"] for r in d.get("recs") or [] if r.get("status") != "withdrawn"})
        d["updated_at"] = _iso(_now())
        return d

    return _store().update(STUDENTS, str(student_id), fn)


def _for_class(q: dict, cls: int | None) -> bool:
    years = q.get("class_of") or []
    return not years or (cls is not None and cls in years)


def _q_open(q: dict) -> bool:
    return q.get("status") == "open"


def _clean_questions(raw) -> list[dict]:
    out, seen = [], set()
    for q in (raw or [])[:60]:
        if not isinstance(q, dict):
            continue
        kind = q.get("type") if q.get("type") in QUESTION_TYPES else "short"
        label = _text(q.get("label"), 500)
        if not label:
            continue
        qid = re.sub(r"[^a-z0-9_]", "", str(q.get("id") or "").lower())[:30] or new_id()[:10]
        while qid in seen:
            qid += "x"
        seen.add(qid)
        item = {"id": qid, "type": kind, "label": label, "help": _text(q.get("help"), 1000),
                "required": bool(q.get("required"))}
        if kind in ("choice", "multi"):
            opts = [_text(o, 200) for o in (q.get("options") or []) if _text(o, 200)][:20]
            if len(opts) < 2:
                raise Refusal(400, f"“{label[:60]}” needs at least two choices.")
            item["options"] = opts
        out.append(item)
    if not out:
        raise Refusal(400, "Add at least one question.")
    return out


def _clean_answers(questions: list[dict], raw: dict, submit: bool) -> dict:
    raw = raw if isinstance(raw, dict) else {}
    out, missing = {}, []
    for q in questions:
        v = raw.get(q["id"])
        if q["type"] == "multi":
            v = [o for o in (v or []) if o in q.get("options", [])] if isinstance(v, list) else []
        elif q["type"] == "choice":
            v = v if v in q.get("options", []) else ""
        elif q["type"] == "scale":
            v = str(v) if str(v) in ("1", "2", "3", "4", "5") else ""
        elif q["type"] == "date":
            v = _date(v)
        elif q["type"] == "number":
            v = str(v).strip()[:20] if v not in (None, "") else ""
            if v and not re.fullmatch(r"-?\d+(\.\d+)?", v):
                raise Refusal(400, f"“{q['label'][:60]}” should be a number.")
        else:
            v = _text(v, MAX_TEXT if q["type"] == "long" else 500)
        if v not in ("", [], None):
            out[q["id"]] = v
        elif q.get("required"):
            missing.append(q["label"])
    if submit and missing:
        raise Refusal(400, "Answer every required question: " + "; ".join(m[:60] for m in missing[:4])
                      + (" and more." if len(missing) > 4 else "."))
    return out


# --- Students' teachers, for letter requests ---------------------------------------


def my_teachers(force: bool = False) -> list[dict]:
    """Every teacher the signed-in student has had in Canvas, with the
    classes. Kept with their counseling record and read again after a while."""
    me = _me()
    doc = _store().get(STUDENTS, str(me["id"])) or {}
    fetched = parse_time(doc.get("teachers_at"))
    if doc.get("teachers") and fetched and not force and (_now() - fetched).total_seconds() < TEACHERS_STALE:
        return doc["teachers"]
    client = _client()
    teachers: dict[int, dict] = {}
    for state in ("active", "completed"):
        try:
            rows = client.get_all("/users/self/courses", {"enrollment_state": state, "include[]": ["teachers", "term"],
                                                          "per_page": 100})
        except CanvasPermissionError:
            continue
        for c in rows:
            if not any(e.get("type") in ("student", "StudentEnrollment") for e in c.get("enrollments") or []):
                continue
            term = (c.get("term") or {}).get("name") or ""
            for t in c.get("teachers") or []:
                row = teachers.setdefault(int(t["id"]), {"id": int(t["id"]), "name": t.get("display_name") or "", "courses": []})
                label = c.get("name") or ""
                if label and label not in row["courses"]:
                    row["courses"].append(label)
                    row.setdefault("terms", []).append(term)
    out = sorted(teachers.values(), key=lambda t: t["name"].lower())
    _update_student(me["id"], lambda d: d.update(teachers=out, teachers_at=_iso(_now())))
    return out


# --- Shapes for the page ------------------------------------------------------------------


def _q_public(q: dict) -> dict:
    return {k: q.get(k) for k in ("id", "title", "intro", "due", "status", "class_of", "questions", "kind")}


def _progress(doc: dict, cfg: dict) -> dict:
    cls = doc.get("class_of")
    qs = [q for q in cfg["questionnaires"] if _q_open(q) and _for_class(q, cls)]
    answers = doc.get("answers") or {}
    done = sum(1 for q in qs if (answers.get(q["id"]) or {}).get("status") == "submitted")
    recs = [r for r in doc.get("recs") or [] if r.get("status") != "withdrawn"]
    colleges = doc.get("colleges") or []
    today = str(_today())
    upcoming = sorted(c["deadline"] for c in colleges if c.get("deadline") and c["deadline"] >= today
                      and c.get("stage") in ("Considering", "Applying"))
    return {"forms_open": len(qs), "forms_done": done,
            "recs": len(recs), "recs_writing": sum(1 for r in recs if r.get("status") in ("accepted", "submitted")),
            "recs_sent": sum(1 for r in recs if r.get("status") == "submitted"),
            "colleges": len(colleges), "submitted": sum(1 for c in colleges if c.get("stage") not in ("Considering", "Applying", "Withdrawn")),
            "admitted": sum(1 for c in colleges if c.get("stage") in ("Admitted", "Enrolling")),
            "enrolling": next((c["name"] for c in colleges if c.get("stage") == "Enrolling"), ""),
            "next_deadline": upcoming[0] if upcoming else ""}


def _student_payload(doc: dict, cfg: dict, viewer: str) -> dict:
    cls = doc.get("class_of")
    forms = []
    for q in cfg["questionnaires"]:
        a = (doc.get("answers") or {}).get(q["id"])
        if viewer == "student" and not (_q_open(q) or a) or not _for_class(q, cls):
            continue
        if viewer == "student" and q.get("status") == "draft":
            continue
        forms.append({**_q_public(q), "mine": a or {"status": "none", "answers": {}}})
    lists = part_on("lists")
    out = {"student_id": doc.get("student_id"), "name": doc.get("name", ""), "email": doc.get("email", ""),
           "class_of": cls, "grade": grade_of(cls), "forms": forms if part_on("questionnaires") else [],
           "colleges": (doc.get("colleges") or []) if lists else [],
           "recs": (doc.get("recs") or []) if part_on("letters") else [],
           "keeps_list": lists and (grade_of(cls) in school_settings().counseling_grades or bool(doc.get("colleges"))),
           "progress": _progress(doc, cfg)}
    if viewer == "counselor" and part_on("notes"):
        out["notes"] = list(reversed(doc.get("notes") or []))
    return out


# --- Pages ---------------------------------------------------------------------------


@bp.route("/counseling")
def page():
    if not (session.get("user") and session.get("desk")):
        return render_template("message.html", title="Open Insights from Canvas",
                               message="Open Insights from the left-hand menu in Canvas, then choose College counseling."), 401
    from .desk import csrf_token

    from . import spa

    return spa.page("counseling", "College counseling") or render_template("counseling.html", school_name=school_settings().name, csrf=csrf_token())


@bp.route("/api/counseling")
@_guard
def overview():
    me = _me()
    cfg = config()
    is_counselor = counselor()
    out = {"me": {"id": me["id"], "name": me["name"], "counselor": is_counselor, "student": bool(session.get("student"))},
           "plans": PLANS, "stages": STAGES, "rec_states": REC_STATES, "types": QUESTION_TYPES,
           "senior_class": senior_class(), "today": str(_today()),
           "rec": {"questions": cfg["rec_questions"], "max": cfg["rec_max"], "due": cfg["rec_due"], "note": cfg["rec_note"],
                   "classes": cfg["rec_classes"]},
           "student": None, "letters": [], "parts": [p for p in PARTS if part_on(p)]}
    if session.get("student"):
        doc = _store().get(STUDENTS, str(me["id"])) or _student_doc(me["id"], me["name"], me["email"])
        if not doc.get("class_of"):
            doc["class_of"] = class_of(me["email"])
        out["student"] = _student_payload(doc, cfg, "student")
        out["student"]["can_request"] = part_on("letters") and doc.get("class_of") in cfg["rec_classes"]
    elif part_on("letters"):
        rows = []
        shared = [q for q in cfg["questionnaires"] if q.get("share_with_letters")] if part_on("questionnaires") else []
        for d in _store().query(STUDENTS, "rec_teacher_ids", "array-contains", me["id"]):
            for r in d.get("recs") or []:
                if r.get("teacher_id") == me["id"] and r.get("status") != "withdrawn":
                    rows.append({**r, "student_id": d["student_id"], "student_name": d.get("name", ""),
                                 "class_of": d.get("class_of"), "colleges": len(d.get("colleges") or []),
                                 "first_deadline": _progress(d, cfg)["next_deadline"],
                                 "shared": _shared_answers(d, shared)})
        out["letters"] = sorted(rows, key=lambda r: (r.get("status") != "requested", r.get("requested_at", "")))
        if rows:
            session["counseling"] = True
    if is_counselor:
        out["questionnaires"] = cfg["questionnaires"]
        out["templates"] = TEMPLATES
    return jsonify(out)


# --- Students: answers, colleges, letter requests -----------------------------------------


@bp.route("/api/counseling/answers/<qid>", methods=["POST"])
@_guard
def answer(qid):
    _need_part("questionnaires")
    me = _me()
    if not session.get("student"):
        raise Refusal(403, "Questionnaires are for students.")
    cfg = config()
    q = next((x for x in cfg["questionnaires"] if x["id"] == qid), None)
    cls = class_of(me["email"])
    if not q or not _for_class(q, cls) or q.get("status") == "draft":
        raise Refusal(404, "No such questionnaire.")
    if q.get("status") != "open":
        raise Refusal(400, "This questionnaire is closed. Ask your counselor if you need to change something.")
    body = request.get_json(silent=True) or {}
    submit = bool(body.get("submit"))
    answers = _clean_answers(q["questions"], body.get("answers") or {}, submit)
    now = _iso(_now())

    def change(d):
        old = (d.get("answers") or {}).get(qid) or {}
        d.setdefault("answers", {})[qid] = {
            "answers": answers, "status": "submitted" if submit or old.get("status") == "submitted" else "draft",
            "saved_at": now, "submitted_at": now if submit else old.get("submitted_at", "")}
        d["class_of"] = d.get("class_of") or cls
        d["name"], d["email"] = me["name"] or d.get("name", ""), me["email"] or d.get("email", "")

    saved = _update_student(me["id"], change)
    return jsonify(_student_payload(saved, cfg, "student"))


def _clean_colleges(raw) -> list[dict]:
    out = []
    for c in (raw or [])[:60]:
        if not isinstance(c, dict):
            continue
        name = _text(c.get("name"), 160)
        if not name:
            continue
        out.append({"id": _text(c.get("id"), 40) or new_id(), "name": name,
                    "plan": c.get("plan") if c.get("plan") in PLANS else "Regular Decision",
                    "deadline": _date(c.get("deadline")), "stage": c.get("stage") if c.get("stage") in STAGES else "Considering",
                    "note": _text(c.get("note"), 500), "updated_at": _text(c.get("updated_at"), 40)})
    return out


@bp.route("/api/counseling/students/<int:student_id>/colleges", methods=["POST"])
@_guard
def save_colleges(student_id):
    _need_part("lists")
    me = _me()
    if student_id != me["id"] and not counselor():
        raise Refusal(403, "You can only change your own list.")
    colleges = _clean_colleges((request.get_json(silent=True) or {}).get("colleges"))
    now = _iso(_now())

    def change(d):
        old = {c["id"]: c for c in d.get("colleges") or []}
        for c in colleges:
            prev = old.get(c["id"])
            c["updated_at"] = now if not prev or any(prev.get(k) != c.get(k) for k in ("name", "plan", "deadline", "stage", "note")) else prev.get("updated_at", "")
        d["colleges"] = colleges

    saved = _update_student(student_id, change)
    return jsonify(_student_payload(saved, config(), "counselor" if counselor() and student_id != me["id"] else "student"))


@bp.route("/api/counseling/teachers")
@_guard
def teachers():
    _need_part("letters")
    if not session.get("student"):
        raise Refusal(403, "For students asking for letters.")
    return jsonify({"teachers": my_teachers(force=request.args.get("fresh") == "1")})


@bp.route("/api/counseling/recs", methods=["POST"])
@_guard
def request_letter():
    _need_part("letters")
    me = _me()
    if not session.get("student"):
        raise Refusal(403, "Students ask for letters.")
    cfg = config()
    cls = class_of(me["email"])
    if cls not in cfg["rec_classes"]:
        raise Refusal(400, "Letter requests aren't open for your class year yet.")
    body = request.get_json(silent=True) or {}
    try:
        tid = int(body.get("teacher_id"))
    except (TypeError, ValueError):
        raise Refusal(400, "Choose a teacher.")
    known = {t["id"]: t for t in my_teachers()}
    if tid not in known:
        raise Refusal(400, "Choose one of your teachers.")
    answers = _clean_answers(cfg["rec_questions"], body.get("answers") or {}, True)
    doc = _store().get(STUDENTS, str(me["id"])) or {}
    active = [r for r in doc.get("recs") or [] if r.get("status") in ("requested", "accepted", "submitted")]
    if any(r["teacher_id"] == tid for r in active):
        raise Refusal(400, "You've already asked this teacher.")
    if len(active) >= cfg["rec_max"]:
        raise Refusal(400, f"You can ask up to {cfg['rec_max']} teachers.")
    now = _iso(_now())
    rec = {"id": new_id(), "teacher_id": tid, "teacher_name": known[tid]["name"],
           "course": _text(body.get("course"), 200) or ", ".join(known[tid].get("courses", [])[:3]),
           "answers": answers, "questions": cfg["rec_questions"], "status": "requested", "requested_at": now,
           "decided_at": "", "teacher_note": "", "sent_at": ""}

    def change(d):
        d.setdefault("recs", []).append(rec)
        d["class_of"] = d.get("class_of") or cls

    saved = _update_student(me["id"], change)
    from . import notify

    if notify.first_right_away():
        notify.to_staff(_client(), [tid], f"Recommendation letter request: {me['name']}",
                    f"{me['name']} has asked you for a college recommendation letter"
                    + (f" (due {cfg['rec_due']})" if cfg["rec_due"] else "")
                    + f". Their answers to your questions are in {school_settings().menu_label} > College counseling, "
                      "where you can accept or decline.")
    return jsonify(_student_payload(saved, cfg, "student")), 201


@bp.route("/api/counseling/recs/<rid>/withdraw", methods=["POST"])
@_guard
def withdraw_letter(rid):
    _need_part("letters")
    me = _me()

    def change(d):
        for r in d.get("recs") or []:
            if r["id"] == rid and r.get("status") in ("requested", "accepted"):
                r["status"] = "withdrawn"
                r["decided_at"] = _iso(_now())

    saved = _update_student(me["id"], change)
    return jsonify(_student_payload(saved, config(), "student"))


@bp.route("/api/counseling/students/<int:student_id>/recs/<rid>", methods=["POST"])
@_guard
def letter_decision(student_id, rid):
    """The teacher answers: writing it, can't, or sent."""
    _need_part("letters")
    me = _me()
    body = request.get_json(silent=True) or {}
    new = body.get("status")
    if new not in ("accepted", "declined", "submitted", "requested"):
        raise Refusal(400, "Accept, decline or mark sent.")
    doc = _store().get(STUDENTS, str(student_id))
    rec = next((r for r in (doc or {}).get("recs") or [] if r["id"] == rid), None)
    if not rec:
        raise Refusal(404, "No such request.")
    if rec["teacher_id"] != me["id"] and not counselor():
        raise Refusal(403, "Only the teacher asked can answer.")
    if new == "declined" and not _text(body.get("note"), 1000):
        raise Refusal(400, "Add a short note for the student when you decline.")
    now = _iso(_now())

    def change(d):
        for r in d.get("recs") or []:
            if r["id"] == rid:
                r["status"] = new
                if new in ("accepted", "declined"):
                    r["decided_at"] = now
                if new == "submitted":
                    r["sent_at"] = now
                if "note" in body:
                    r["teacher_note"] = _text(body.get("note"), 1000)

    _update_student(student_id, change)
    return overview()


# --- Counselors -------------------------------------------------------------------------


PARTS = {"questionnaires": "Questionnaires", "lists": "College lists, deadlines and results",
         "letters": "Letter requests to teachers", "notes": "Counselor notes on each student"}


def part_on(name: str) -> bool:
    """Counselors switch parts on and off (Settings > College counseling), so
    a school using Scoir or Naviance for lists and letters can keep just the
    questionnaires. Data stays put when a part is off."""
    return name in school_settings().counseling_parts


def _need_part(name: str):
    if not part_on(name):
        raise Refusal(404, f"{PARTS[name]} are switched off for College counseling.")


def _need_counselor():
    if not counselor():
        raise Refusal(403, "Only counselors can see this. An Insights admin can add counselors on the Settings page.")


def roster(cls: int | None = None) -> list[dict]:
    """Current students (from the 4-year planner's list and counseling
    records), each with their counseling progress."""
    from .planner import STUDENTS as PLANNER, is_current

    today = _today()
    cfg = config()
    docs = {str(d["student_id"]): d for d in _store().all(STUDENTS) if d.get("student_id")}
    rows = {}
    for p in _store().all(PLANNER):
        if not p.get("student_id") or not is_current(p, today):
            continue
        sid = str(p["student_id"])
        d = docs.get(sid) or {"student_id": p["student_id"], "name": p.get("name", ""), "email": p.get("email", ""),
                              "class_of": p.get("class_of") or class_of(p.get("email", "")), "answers": {}, "colleges": [], "recs": []}
        rows[sid] = d
    for sid, d in docs.items():
        rows.setdefault(sid, d)
    out = []
    for d in rows.values():
        c = d.get("class_of") or class_of(d.get("email", ""))
        d["class_of"] = c
        if cls and c != cls:
            continue
        out.append({"student_id": d["student_id"], "name": d.get("name", ""), "email": d.get("email", ""),
                    "class_of": c, "progress": _progress(d, cfg)})
    return sorted(out, key=lambda r: (r["name"] or "").lower())


@bp.route("/api/counseling/caseload")
@_guard
def caseload():
    _need_counselor()
    cls = request.args.get("class_of")
    cls = int(cls) if cls and cls.isdigit() else None
    rows = roster(None)
    years = sorted({r["class_of"] for r in rows if r["class_of"]})
    return jsonify({"years": years, "students": [r for r in rows if not cls or r["class_of"] == cls]})


@bp.route("/api/counseling/students/<int:student_id>")
@_guard
def student(student_id):
    me = _me()
    if student_id != me["id"]:
        _need_counselor()
    doc = _store().get(STUDENTS, str(student_id))
    if doc is None:
        from .planner import STUDENTS as PLANNER

        p = _store().get(PLANNER, str(student_id)) or {}
        if not p and student_id != me["id"]:
            raise Refusal(404, "No such student.")
        doc = _student_doc(student_id, p.get("name", ""), p.get("email", ""))
    return jsonify(_student_payload(doc, config(), "counselor" if counselor() and student_id != me["id"] else "student"))


@bp.route("/api/counseling/students/<int:student_id>/notes", methods=["POST"])
@_guard
def add_note(student_id):
    _need_part("notes")
    _need_counselor()
    text = _text((request.get_json(silent=True) or {}).get("text"), 4000)
    if not text:
        raise Refusal(400, "Write something first.")
    me = _me()
    kind = (request.get_json(silent=True) or {}).get("kind")
    kind = kind if kind in ("note", "meeting", "family") else "note"

    def change(d):
        d.setdefault("notes", []).append({"id": new_id(), "at": _iso(_now()), "by": me["name"], "text": text, "kind": kind})
        d["notes"] = d["notes"][-300:]

    saved = _update_student(student_id, change)
    return jsonify(_student_payload(saved, config(), "counselor"))


def _shared_answers(doc: dict, shared: list[dict]) -> list[dict]:
    """The questionnaires counselors share with letter writers, as this
    student sent them (drafts stay private)."""
    out = []
    for q in shared:
        a = (doc.get("answers") or {}).get(q["id"]) or {}
        if a.get("status") == "submitted":
            out.append({"title": q.get("title", ""), "questions": q.get("questions") or [],
                        "answers": a.get("answers") or {}, "submitted_at": a.get("submitted_at", "")})
    return out


@bp.route("/api/counseling/questionnaires", methods=["POST"])
@_guard
def save_questionnaire():
    _need_part("questionnaires")
    _need_counselor()
    body = request.get_json(silent=True) or {}
    qid = _text(body.get("id"), 40)
    title = _text(body.get("title"), 200)
    if not title:
        raise Refusal(400, "Give it a title.")
    years = sorted({int(y) for y in body.get("class_of") or [] if str(y).isdigit()})
    item = {"title": title, "intro": _text(body.get("intro"), 4000), "due": _date(body.get("due")),
            "status": body.get("status") if body.get("status") in ("draft", "open", "closed") else "draft",
            "class_of": years, "questions": _clean_questions(body.get("questions")),
            # Teachers a student asks for a letter see the answers (an activities list, say).
            "share_with_letters": bool(body.get("share_with_letters"))}
    now = _iso(_now())

    def change(d):
        qs = list(d.get("questionnaires") or [])
        hit = next((q for q in qs if q["id"] == qid), None) if qid else None
        if hit:
            hit.update(item, updated_at=now)
        else:
            qs.append({"id": new_id()[:12], **item, "created_at": now, "created_by": _me()["name"]})
        d["questionnaires"] = qs

    cfg = _save_config(change)
    return jsonify({"questionnaires": cfg["questionnaires"]})


@bp.route("/api/counseling/questionnaires/<qid>/delete", methods=["POST"])
@_guard
def delete_questionnaire(qid):
    """Delete a questionnaire; students' answers to it are deleted too."""
    _need_part("questionnaires")
    _need_counselor()
    _save_config(lambda d: d.update(questionnaires=[q for q in d.get("questionnaires") or [] if q["id"] != qid]))
    def drop(x):
        (x.get("answers") or {}).pop(qid, None)
        return x

    for d in _store().all(STUDENTS):
        if qid in (d.get("answers") or {}):
            _store().update(STUDENTS, str(d["student_id"]), drop)
    return jsonify({"questionnaires": config()["questionnaires"]})


@bp.route("/api/counseling/questionnaires/<qid>/responses")
@_guard
def responses(qid):
    """Every answer, who hasn't answered (with emails), and counts for the
    multiple-choice questions."""
    _need_part("questionnaires")
    _need_counselor()
    cfg = config()
    q = next((x for x in cfg["questionnaires"] if x["id"] == qid), None)
    if not q:
        raise Refusal(404, "No such questionnaire.")
    docs = {str(d["student_id"]): d for d in _store().all(STUDENTS) if d.get("student_id")}
    rows, waiting = [], []
    for r in roster(None):
        if not _for_class(q, r["class_of"]):
            continue
        a = ((docs.get(str(r["student_id"])) or {}).get("answers") or {}).get(qid)
        if a and a.get("status") == "submitted":
            rows.append({"student_id": r["student_id"], "name": r["name"], "class_of": r["class_of"],
                         "submitted_at": a.get("submitted_at", ""), "answers": a.get("answers") or {}})
        else:
            waiting.append({"student_id": r["student_id"], "name": r["name"], "email": r["email"],
                            "class_of": r["class_of"], "started": bool(a)})
    summary = {}
    for item in q["questions"]:
        if item["type"] in ("choice", "multi", "scale"):
            opts = item.get("options") or ["1", "2", "3", "4", "5"]
            counts = {o: 0 for o in opts}
            for r in rows:
                v = r["answers"].get(item["id"])
                for x in (v if isinstance(v, list) else [v] if v else []):
                    if x in counts:
                        counts[x] += 1
            summary[item["id"]] = counts
    return jsonify({"questionnaire": q, "responses": sorted(rows, key=lambda r: r["name"].lower()),
                    "waiting": sorted(waiting, key=lambda r: r["name"].lower()), "summary": summary})


@bp.route("/api/counseling/letters")
@_guard
def letters():
    """Every letter request, and each teacher's load."""
    _need_part("letters")
    _need_counselor()
    rows, load = [], {}
    for d in _store().all(STUDENTS):
        for r in d.get("recs") or []:
            if r.get("status") == "withdrawn":
                continue
            rows.append({"student_id": d["student_id"], "student_name": d.get("name", ""), "class_of": d.get("class_of"),
                         **{k: r.get(k) for k in ("id", "teacher_id", "teacher_name", "course", "status", "requested_at",
                                                  "decided_at", "sent_at", "teacher_note")}})
            t = load.setdefault(r["teacher_id"], {"teacher_id": r["teacher_id"], "teacher_name": r.get("teacher_name", ""),
                                                  "requested": 0, "accepted": 0, "declined": 0, "submitted": 0})
            t[r["status"]] = t.get(r["status"], 0) + 1
    cfg = config()
    students = [r for r in roster(None) if r["class_of"] in cfg["rec_classes"]]
    short = [{"student_id": s["student_id"], "name": s["name"], "email": s["email"], "writing": s["progress"]["recs_writing"],
              "asked": s["progress"]["recs"]} for s in students if s["progress"]["recs_writing"] < 2]
    return jsonify({"letters": sorted(rows, key=lambda r: (r["student_name"] or "").lower()),
                    "teachers": sorted(load.values(), key=lambda t: -(t["requested"] + t["accepted"] + t["submitted"])),
                    "short": short, "settings": {k: cfg[k] for k in ("rec_max", "rec_due", "rec_note", "rec_classes", "rec_questions")}})


@bp.route("/api/counseling/letters/settings", methods=["POST"])
@_guard
def letter_settings():
    _need_part("letters")
    _need_counselor()
    body = request.get_json(silent=True) or {}
    try:
        mx = int(body.get("rec_max") or 3)
    except (TypeError, ValueError):
        raise Refusal(400, "How many teachers should be a number.")
    if not 1 <= mx <= 6:
        raise Refusal(400, "Between 1 and 6 teachers.")
    qs = _clean_questions(body.get("rec_questions")) if body.get("rec_questions") else None
    years = sorted({int(y) for y in body.get("rec_classes") or [] if str(y).isdigit()})

    def change(d):
        d["rec_max"] = mx
        d["rec_due"] = _date(body.get("rec_due"))
        d["rec_note"] = _text(body.get("rec_note"), 2000)
        d["rec_classes"] = years
        if qs:
            d["rec_questions"] = qs

    _save_config(change)
    return letters()


@bp.route("/api/counseling/deadlines")
@_guard
def deadlines():
    """Applications due soon (and overdue ones still not submitted)."""
    _need_part("lists")
    _need_counselor()
    days = int(request.args.get("days") or 30)
    today = _today()
    until = str(today + timedelta(days=days))
    rows = []
    for d in _store().all(STUDENTS):
        for c in d.get("colleges") or []:
            if not c.get("deadline") or c["deadline"] > until or c.get("stage") == "Withdrawn":
                continue
            if c.get("stage") not in ("Considering", "Applying"):
                continue  # already sent
            late = c["deadline"] < str(today)
            rows.append({"student_id": d["student_id"], "student_name": d.get("name", ""), "class_of": d.get("class_of"),
                         **{k: c.get(k) for k in ("name", "plan", "deadline", "stage")}, "late": late})
    return jsonify({"deadlines": sorted(rows, key=lambda r: (r["deadline"], r["student_name"]))})


@bp.route("/api/counseling/results")
@_guard
def results():
    """A class's applications and results, by college."""
    _need_part("lists")
    _need_counselor()
    cls = request.args.get("class_of")
    cls = int(cls) if cls and cls.isdigit() else senior_class()
    by_college: dict[str, dict] = {}
    by_plan: dict[str, dict] = {}
    students = 0
    for d in _store().all(STUDENTS):
        if (d.get("class_of") or class_of(d.get("email", ""))) != cls:
            continue
        apps = [c for c in d.get("colleges") or [] if c.get("stage") not in ("Considering", "Withdrawn")]
        if apps:
            students += 1
        for c in apps:
            key = c["name"].strip()
            row = by_college.setdefault(key.lower(), {"name": key, "applied": 0, "admitted": 0, "waitlisted": 0,
                                                       "denied": 0, "deferred": 0, "enrolling": 0, "pending": 0})
            plan = by_plan.setdefault(c.get("plan") or "Other", {"plan": c.get("plan") or "Other", "applied": 0, "admitted": 0})
            stage = c.get("stage")
            if stage == "Applying":
                continue
            row["applied"] += 1
            plan["applied"] += 1
            if stage in ("Admitted", "Enrolling"):
                row["admitted"] += 1
                plan["admitted"] += 1
            if stage == "Enrolling":
                row["enrolling"] += 1
            if stage == "Waitlisted":
                row["waitlisted"] += 1
            if stage == "Denied":
                row["denied"] += 1
            if stage == "Deferred":
                row["deferred"] += 1
            if stage == "Submitted":
                row["pending"] += 1
    colleges = sorted((r for r in by_college.values() if r["applied"]), key=lambda r: (-r["applied"], r["name"].lower()))
    return jsonify({"class_of": cls, "students": students, "colleges": colleges,
                    "plans": sorted(by_plan.values(), key=lambda r: -r["applied"])})


# --- Home -----------------------------------------------------------------------------


def home_items() -> list[dict]:
    if not settings_store.feature_on("counseling"):
        return []
    me = _me()
    out = []
    store = _store()
    if session.get("student"):
        cls = class_of(me["email"])
        if not sees_page():
            return out
        cfg = config()
        doc = store.get(STUDENTS, str(me["id"])) or {}
        for q in cfg["questionnaires"] if part_on("questionnaires") else []:
            if not _q_open(q) or not _for_class(q, cls):
                continue
            a = (doc.get("answers") or {}).get(q["id"]) or {}
            if a.get("status") == "submitted":
                continue
            out.append({"area": "counseling", "kind": "student", "href": "/counseling#form/" + q["id"],
                        "title": q["title"], "detail": ("Started; finish and send it" if a else "For your counselor")
                        + (f", due {q['due']}" if q.get("due") else ""), "urgent": bool(q.get("due")), "due": q.get("due", "")})
        for r in doc.get("recs") or [] if part_on("letters") else []:
            if r.get("status") == "declined" and not r.get("seen"):
                out.append({"area": "counseling", "kind": "student", "href": "/counseling#letters",
                            "title": f"{r.get('teacher_name', '')} can't write your letter",
                            "detail": "Ask someone else", "urgent": True})
        return out
    asked = 0
    for d in store.query(STUDENTS, "rec_teacher_ids", "array-contains", me["id"]) if part_on("letters") else []:
        for r in d.get("recs") or []:
            if r.get("teacher_id") == me["id"] and r.get("status") == "requested":
                asked += 1
    if asked:
        out.append({"area": "counseling", "kind": "teacher", "href": "/counseling#letters",
                    "title": f"{asked} recommendation letter request{'s' if asked != 1 else ''}",
                    "detail": "Read their answers, then accept or decline", "urgent": True})
        session["counseling"] = True
    if counselor():
        session["counseling"] = True
        cfg = config()
        open_forms = [q for q in cfg["questionnaires"] if _q_open(q)] if part_on("questionnaires") else []
        if open_forms:
            out.append({"area": "counseling", "kind": "counselor", "href": "/counseling#forms",
                        "title": f"{len(open_forms)} questionnaire{'s' if len(open_forms) != 1 else ''} open",
                        "detail": ", ".join(q["title"] for q in open_forms[:3]), "urgent": False})
    return out
