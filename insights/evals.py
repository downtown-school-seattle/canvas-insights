"""Course evaluations: students evaluate their courses inside Canvas.

How it works:

* Reviewers (named on the Settings page; being a Canvas admin isn't
  enough) start a term ("2026-2027 Fall"), which fixes that term's
  questions. They can change the questions for future terms.
* Teachers open the evaluation for one of their courses when they choose:
  now, for the next so many minutes (in class), or at a set time. Students
  in that course see it in Insights while it's open, and answer once.
* Responses are confidential, not anonymous: each keeps the student's name
  and email (as the school's form always has), for reviewers and for
  BigQuery. In Insights, reviewers see responses without names and can
  reveal one when they need to follow up; each reveal is logged.
* Teachers see nothing until a reviewer approves that course's results.
  Then they see their numbers and comments, never names, compared with
  their own earlier terms. Reviewers can hide a comment first. Comments are
  shuffled per question, so a teacher can't line up one student's answers.
* The nightly job appends responses to the school's BigQuery table in the
  same columns as before (EVALS_BIGQUERY_TABLE), plus one row per answer to
  `course_eval_answers` in the Insights dataset.

Firestore: evals_meta (the question set, and how teachers and courses are
named in BigQuery), evals_terms, evals_windows (one per course and teacher
in a term: when it's open, and its review), evals_responses.
"""

from __future__ import annotations

import copy
import hashlib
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
from .store import StoreError

bp = Blueprint("evals", __name__)

META = "evals_meta"
TERMS = "evals_terms"
WINDOWS = "evals_windows"
RESPONSES = "evals_responses"
HISTORY = "evals_history"
MAX_COMMENT = 4000
MAX_MINUTES = 60 * 24 * 14
SMALL_CLASS = 5

DEFAULT_SCALE = ["Strongly Disagree", "Disagree", "Neutral", "Agree", "Strongly Agree"]

# A starting form; reviewers change it on the Questions tab. Keys are the BigQuery column names.
DEFAULT_FORM = {
    "intro": ("Thank you for taking the time to answer honestly: your feedback helps your teachers and the "
              "school. Your answers are confidential, but not anonymous. Teachers never see who wrote what, and "
              "only see results after a reviewer has read them. The school can look at results across groups of "
              "students, to make sure every student is served well."),
    "scale": DEFAULT_SCALE,
    "sections": [
        {"key": "balance", "title": "Balance", "comment_key": "balance_comment",
         "comment_label": "Comments on balance?", "questions": [
             {"key": "balance_1", "text": "The amount of homework aligns with the learning goals of this course."},
             {"key": "balance_2", "text": "The difficulty of the class challenges me in a way that supports learning."},
             {"key": "balance_3", "text": "The pace of the class allows me to learn and apply new concepts effectively."},
             {"key": "balance_4", "text": "The teacher's explanations and discussions are balanced with student input and participation."}]},
        {"key": "classroom", "title": "Classroom Environment", "comment_key": "classroom_comment",
         "comment_label": "Comments on classroom environment?", "questions": [
             {"key": "classroom_1", "text": "Students in this class stay focused and actively participate during lessons."},
             {"key": "classroom_2", "text": "Students consistently demonstrate respect for one another in class."},
             {"key": "classroom_3", "text": "The teacher ensures that classroom expectations for respect and behavior are upheld."},
             {"key": "classroom_4", "text": "The teacher encourages participation by responding thoughtfully to student contributions."}]},
        {"key": "methods_content", "title": "Instructional Methods & Content", "comment_key": "methods_content_comment",
         "comment_label": "Comments on instructional methods and content?", "questions": [
             {"key": "methods_content_1", "text": "The homework assignments clearly connect to what we learn in class."},
             {"key": "methods_content_2", "text": "The activities in class are designed to help us understand and apply the material."},
             {"key": "methods_content_3", "text": "The teacher uses class time effectively to cover important concepts and skills."},
             {"key": "methods_content_4", "text": "The teacher provides instruction that builds the skills and knowledge needed for success in this class."},
             {"key": "methods_content_5", "text": "The teacher presents ideas and concepts in a clear and structured way."},
             {"key": "methods_content_6", "text": "The resources provided (e.g., Canvas materials, handouts) are well-organized and support learning."}]},
        {"key": "expertise", "title": "Teacher Expertise & Preparation", "comment_key": "expertise_comment",
         "comment_label": "Comments on teacher expertise & preparation?", "questions": [
             {"key": "expertise_1", "text": "The teacher demonstrates deep knowledge of the subject through clear explanations and examples."},
             {"key": "expertise_2", "text": "The teacher designs lessons that build on previous concepts and prepare us for upcoming material."},
             {"key": "expertise_3", "text": "The teacher arrives prepared with all necessary materials and plans for class."}]},
        {"key": "support", "title": "Supportive Relationships", "comment_key": "support_comment",
         "comment_label": "Comments on supportive relationships?", "questions": [
             {"key": "support_1", "text": "The teacher creates an environment where students are encouraged to ask questions and seek help."},
             {"key": "support_2", "text": "The teacher provides individual support when I need clarification or assistance."},
             {"key": "support_3", "text": "The teacher applies classroom policies consistently and fairly."},
             {"key": "support_4", "text": "The teacher recognizes when students need additional explanation or practice and adjusts accordingly."}]},
        {"key": "competencies", "title": "Core Competencies", "comment_key": "competencies_comment",
         "comment_label": "Comments on core competencies?", "questions": [
             {"key": "competencies_1", "text": "The class activities help me practice and improve my independent learning skills."},
             {"key": "competencies_2", "text": "The class challenges me to think critically and apply what I’ve learned to new situations."},
             {"key": "competencies_3", "text": "The class provides opportunities for me to generate creative solutions or ideas."},
             {"key": "competencies_4", "text": "The class includes structured opportunities for me to share and refine my communication skills."},
             {"key": "competencies_5", "text": "The class activities involve working with others in ways that help develop my collaboration skills."}]},
        {"key": "grading_feedback", "title": "Grading & Feedback", "comment_key": "grading_feedback_comment",
         "comment_label": "Comments on grading and feedback?", "questions": [
             {"key": "grading_feedback_1", "text": "The teacher provides feedback on my work that is specific and helps me understand how to improve."},
             {"key": "grading_feedback_2", "text": "The grading criteria for assignments are clear and explained before we start."},
             {"key": "grading_feedback_3", "text": "Large projects are broken into smaller, manageable steps with clear instructions."},
             {"key": "grading_feedback_4", "text": "The teacher’s feedback focuses on specific areas for improvement and supports my growth."},
             {"key": "grading_feedback_5", "text": "Grading in this class follows clear and consistently applied standards."}]},
    ],
    # A section's comment is required when any answer in it is one of the
    # two lowest on the scale (as on the old form).
    "comment_required_at_or_below": 2,
    "open": [
        {"key": "stength_comment", "label": "In your opinion, what are your teacher's strengths?", "required": True},
        {"key": "growth_comment", "label": "If you were to have a candid conversation with your teacher about their "
         "areas for growth, what would you share? Please keep in mind that direct, actionable feedback is the most helpful.",
         "required": True},
        {"key": "anything_else_comment", "label": "Is there anything else you would like us to know?", "required": False},
    ],
}
KEY = re.compile(r"^[a-z][a-z0-9_]{0,59}$")
RESERVED = {"name", "email", "teacher", "course", "date_submitted", "school_year", "semester", "response_id"}


class Refusal(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


# --- Plumbing -----------------------------------------------------------------------


def _store():
    return current_app.extensions["request_store"]


def _now() -> datetime:
    clock = current_app.extensions.get("clock")
    return clock() if clock else datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _tz() -> ZoneInfo:
    return ZoneInfo(school_settings().timezone)


def _me() -> dict:
    user = session.get("user") or {}
    uid = str(user.get("canvas_user_id") or "")
    return {"id": int(uid) if uid.isdigit() else 0, "name": user.get("name", ""),
            "email": (user.get("email") or "").lower()}


def _client() -> CanvasClient:
    token = current_token()
    if token is None:
        raise CanvasAuthError("no token", 401)
    s = current_app.config["SETTINGS"]
    return CanvasClient(s.canvas_base_url, token, current_app.extensions["http"],
                        sleep=current_app.extensions.get("sleep") or time.sleep)


def _text(value, limit: int) -> str:
    return str(value or "").replace("\r\n", "\n").strip()[:limit]


def _error(status: int, code: str, message: str, **extra):
    return jsonify({"error": code, "message": message, **extra}), status


def reviewer() -> bool:
    return settings_store.is_reviewer()


def _guard(fn):
    def wrapper(*args, **kwargs):
        if not (session.get("user") and session.get("desk")):
            return _error(403, "forbidden", "Open Insights from Canvas first.")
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
                          reauth_url=url_for("oauth.start", next="evals"))
        except CanvasPermissionError as e:
            current_app.logger.warning("evals: %s", e)
            return _error(403, "forbidden", "Canvas didn't allow that. " + str(e))
        except CanvasError as e:
            current_app.logger.warning("evals: %s", e)
            return _error(502, "canvas", "Canvas didn't respond as expected. Try again in a minute.")
        except StoreError as e:
            current_app.logger.error("evals store: %s", e)
            return _error(503, "store", "Couldn't save or read evaluations just now. Try again in a minute.")

    wrapper.__name__ = fn.__name__
    return wrapper


def _need_reviewer():
    if not reviewer():
        raise Refusal(403, "Only course evaluation reviewers can see this.")


# --- The questions ------------------------------------------------------------------------


def current_form() -> dict:
    doc = _store().get(META, "form")
    if doc and doc.get("form"):
        return copy.deepcopy(doc["form"])
    form = copy.deepcopy(DEFAULT_FORM)
    if school_settings().evals_intro:
        form["intro"] = school_settings().evals_intro
    return form


def question_keys(form: dict) -> list[str]:
    keys = []
    for s in form["sections"]:
        keys += [q["key"] for q in s["questions"]]
        if s.get("comment_key"):
            keys.append(s["comment_key"])
    keys += [o["key"] for o in form.get("open") or []]
    return keys


def clean_form(raw: dict, previous: dict) -> dict:
    """Check an edited question set. Keys are BigQuery column names: an
    edited question keeps its key (a wording fix keeps its history); a new
    question gets a new one; a removed question's key isn't reused."""
    if not isinstance(raw, dict):
        raise Refusal(400, "Send the questions.")
    used = set(question_keys(previous)) | set(previous.get("retired") or [])
    seen: set[str] = set()

    def new_key(base: str) -> str:
        base = re.sub(r"[^a-z0-9]+", "_", base.lower()).strip("_")[:40] or "q"
        if not base[0].isalpha():
            base = "q_" + base
        n = 1
        while f"{base}_{n}" in used or f"{base}_{n}" in seen:
            n += 1
        return f"{base}_{n}"

    def key_for(value, base):
        k = str(value or "").strip()
        if k and (not KEY.fullmatch(k) or k in RESERVED):
            raise Refusal(400, f"“{k}” can't be used as a column name.")
        k = k or new_key(base)
        if k in seen:
            raise Refusal(400, f"Two questions share the column “{k}”.")
        seen.add(k)
        return k

    scale = [_text(x, 40) for x in (raw.get("scale") or previous["scale"])]
    if len(scale) < 2 or len(scale) > 7 or not all(scale) or len(set(scale)) != len(scale):
        raise Refusal(400, "The scale needs 2 to 7 different labels, lowest first.")
    sections = []
    skeys: set[str] = set()
    for s in raw.get("sections") or []:
        title = _text(s.get("title"), 120)
        if not title:
            continue
        skey = re.sub(r"[^a-z0-9]+", "_", str(s.get("key") or title).lower()).strip("_")[:40] or "section"
        if skey in skeys:
            raise Refusal(400, f"Two sections share the name “{title}”.")
        skeys.add(skey)
        qs = []
        for q in s.get("questions") or []:
            text = _text(q.get("text"), 400)
            if text:
                qs.append({"key": key_for(q.get("key"), skey), "text": text})
        if not qs:
            raise Refusal(400, f"“{title}” needs at least one statement.")
        sec = {"key": skey, "title": title, "questions": qs}
        if s.get("comment_label") is not None and _text(s.get("comment_label"), 300):
            sec["comment_key"] = key_for(s.get("comment_key"), skey + "_comment")
            sec["comment_label"] = _text(s.get("comment_label"), 300)
        sections.append(sec)
    if not sections:
        raise Refusal(400, "Keep at least one section.")
    opens = []
    for o in raw.get("open") or []:
        label = _text(o.get("label"), 400)
        if label:
            opens.append({"key": key_for(o.get("key"), "open_comment"), "label": label, "required": bool(o.get("required"))})
    try:
        floor = int(raw.get("comment_required_at_or_below", previous.get("comment_required_at_or_below", 2)))
    except (TypeError, ValueError):
        floor = 2
    form = {"intro": _text(raw.get("intro"), 3000), "scale": scale, "sections": sections, "open": opens,
            "comment_required_at_or_below": max(0, min(len(scale), floor))}
    form["retired"] = sorted((used - set(question_keys(form))) | set(previous.get("retired") or []))
    return form


# --- Terms, windows, labels ---------------------------------------------------------------


def term_id(school_year: str, semester: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", f"{school_year} {semester}".lower()).strip("-")


def open_terms() -> list[dict]:
    return [t for t in _store().all(TERMS) if t.get("status") == "open"]


def any_open_term() -> bool:
    """For the nav bar: cached briefly so pages don't each read Firestore."""
    cache = current_app.extensions.setdefault("evals_nav", {"at": 0.0, "open": False})
    if time.time() - cache["at"] > 60:
        try:
            cache.update(at=time.time(), open=bool(open_terms()))
        except StoreError:
            cache.update(at=time.time(), open=False)
    return cache["open"]


def _forget_nav():
    current_app.extensions.setdefault("evals_nav", {}).update(at=0.0)


def default_teacher_label(name: str) -> str:
    return (name or "").split()[0] if (name or "").split() else ""


def default_course_label(name: str) -> str:
    """"Calculus (Block 3) 2026-27" -> "Calculus"."""
    n = re.sub(r"\([^)]*\)", " ", name or "")
    n = re.sub(r"\b(20\d\d)(\s*[-/–]\s*(20)?\d\d)?\b", " ", n)
    n = re.sub(r"\b(fall|spring|semester|s[12]|block\s*\w+|section\s*\w+)\b", " ", n, flags=re.I)
    n = re.sub(r"\s*[-–:|]\s*$", "", " ".join(n.split()))
    return n or (name or "").strip()


def labels() -> dict:
    doc = _store().get(META, "labels") or {}
    return {"teachers": doc.get("teachers") or {}, "courses": doc.get("courses") or {}}


def teacher_label_for(teacher_id: int, name: str, lab: dict | None = None) -> str:
    """How a Canvas teacher is named in BigQuery: as matched by a reviewer,
    otherwise their first name, unless that name already belongs to
    someone else (then first name and last initial, so histories don't mix)."""
    lab = lab or labels()
    if lab["teachers"].get(str(teacher_id)):
        return lab["teachers"][str(teacher_id)]
    first = default_teacher_label(name)
    taken = {v.lower() for k, v in lab["teachers"].items() if k != str(teacher_id)}
    if first.lower() in taken:
        parts = (name or "").split()
        return f"{first} {parts[-1][0]}." if len(parts) > 1 else first
    return first


def _remember_labels(teacher_id: int, teacher_label: str, course_key: str, course_label: str):
    store = _store()
    if store.get(META, "labels") is None:
        store.put(META, "labels", {"teachers": {}, "courses": {}})

    def change(d):
        d.setdefault("teachers", {})[str(teacher_id)] = teacher_label
        d.setdefault("courses", {})[course_key] = course_label
        return d

    store.update(META, "labels", change)


def window_id(term: str, course_id: int, teacher_id: int) -> str:
    return f"{term}_{course_id}_{teacher_id}"


def _times_state(t: dict, now: datetime) -> str:
    opens, closes = parse_time(t.get("opens_at")), parse_time(t.get("closes_at"))
    if not opens:
        return "not_opened"
    if now < opens:
        return "scheduled"
    if closes and now >= closes:
        return "closed"
    return "open"


def window_state(w: dict, now: datetime) -> str:
    """Open while the course, or any section it was opened for, is open."""
    sections = w.get("sections") or {}
    if sections:
        states = {_times_state(t, now) for t in sections.values()}
        for state in ("open", "scheduled", "closed"):
            if state in states:
                return state
        return "not_opened"
    opens, closes = parse_time(w.get("opens_at")), parse_time(w.get("closes_at"))
    if not opens:
        return "not_opened"
    if now < opens:
        return "scheduled"
    if closes and now >= closes:
        return "closed"
    return "open"


def _responses(wid: str) -> list[dict]:
    return _store().query(RESPONSES, "window_id", "==", wid)


def _student_sections(w: dict, student_id: int) -> set[str]:
    """The sections of the course a student is in: from the roster kept when
    it was opened, else (they joined since) from Canvas."""
    for p in w.get("roster") or []:
        if p["id"] == student_id and p.get("sections"):
            return set(p["sections"])
    try:
        rows = _client().get_all(f"/courses/{w['course_id']}/enrollments",
                                 {"user_id": "self", "type[]": ["StudentEnrollment"], "per_page": 50})
    except CanvasError:
        return set()
    return {str(e["course_section_id"]) for e in rows
            if e.get("course_section_id") and int(e.get("user_id") or 0) == student_id}


def catching_up(term: dict, now: datetime) -> bool:
    until = parse_time(term.get("catchup_until"))
    return bool(until and now < until and term.get("status") == "open")


def _asked(w: dict, student_id: int) -> str | None:
    """Was this student asked, in class? Their section ("" for a whole-course
    evaluation) if they're on the class list for what was opened."""
    p = next((p for p in w.get("roster") or [] if p["id"] == student_id), None)
    if not p:
        return None
    sections = w.get("sections") or {}
    if not sections:
        return ""
    return next((sid for sid in p.get("sections") or [] if sid in sections), None)


def makeup_for(w: dict, term: dict, student_id: int, now: datetime, lookup: bool = True) -> str | None:
    """During a make-up period, a student who hasn't answered can still answer
    a closed course, even once its results are shared: they join the results
    the teacher sees, who can't tell who answered late or when."""
    if not catching_up(term, now):
        return None
    # Only students on the class list kept when it was opened (so Home, this
    # page and reviewers' lists agree; another section's own Canvas course has
    # its own list).
    entry = next((p for p in w.get("roster") or [] if p["id"] == student_id), None)
    if entry is None:
        return None
    sections = w.get("sections") or {}
    if not sections:
        return "" if window_state(w, now) == "closed" else None
    closed = [sid for sid, t in sections.items() if _times_state(t, now) == "closed"]
    if not closed:
        return None
    # Their own section has closed, even if another is still open. Which section
    # they're in comes from the class list kept when it was opened; class lists
    # kept before sections were recorded don't say, so ask Canvas (as the
    # student), or, for a reviewer's list, count any closed section.
    mine = set((entry or {}).get("sections") or [])
    if not mine and lookup:
        mine = _student_sections(w, student_id)
    if not mine:
        return None if lookup else closed[0]
    return next((sid for sid in closed if sid in mine), None)


def open_for(w: dict, student_id: int, now: datetime, term: dict | None = None) -> str | None:
    """Whether this student can answer now: "" for a whole-course
    evaluation, the section's id for one opened by section, None if not.
    With the term, a make-up period counts too."""
    sections = w.get("sections") or {}
    if not sections and window_state(w, now) == "open":
        return ""
    if sections:
        mine = _student_sections(w, student_id)
        sid = next((sid for sid, t in sections.items() if sid in mine and _times_state(t, now) == "open"), None)
        if sid is not None:
            return sid
    return makeup_for(w, term, student_id, now) if term else None


def _window_summary(w: dict, now: datetime, with_counts: bool = True) -> dict:
    review = w.get("review") or {}
    out = {"id": w["id"], "term": w["term"], "course_id": w["course_id"], "course_name": w.get("course_name", ""),
           "teacher_id": w["teacher_id"], "teacher_name": w.get("teacher_name", ""),
           "teacher_label": w.get("teacher_label", ""), "course_label": w.get("course_label", ""),
           "opens_at": w.get("opens_at", ""), "closes_at": w.get("closes_at", ""), "state": window_state(w, now),
           "enrolled": w.get("enrolled"), "approved": review.get("status") == "approved",
           "approved_by": review.get("by", ""), "approved_at": review.get("at", "")}
    rows = _responses(w["id"]) if with_counts else []
    if with_counts:
        out["responses"] = len(rows)
    sections = w.get("sections") or {}
    out["sections"] = sorted(({"id": sid, "name": t.get("name", ""), "state": _times_state(t, now),
                               "opens_at": t.get("opens_at", ""), "closes_at": t.get("closes_at", ""),
                               "enrolled": t.get("enrolled"),
                               "responses": sum(1 for r in rows if r.get("section_id") == sid)}
                              for sid, t in sections.items()), key=lambda x: x["name"].lower())
    return out


# --- Results ------------------------------------------------------------------------------


def _shuffled(items: list, salt: str) -> list:
    """A fixed order that doesn't follow who answered."""
    return sorted(items, key=lambda x: hashlib.sha256((salt + str(x[0])).encode()).hexdigest())


def results(w: dict, form: dict, rows: list[dict], for_teacher: bool) -> dict:
    """Numbers per question and section, and comments. For a teacher,
    comments leave out the hidden ones and each list is shuffled on its own,
    so a student's answers can't be lined up across questions."""
    scale = form["scale"]
    hidden = set((w.get("review") or {}).get("hidden") or [])
    sections = []
    for s in form["sections"]:
        qs, all_vals = [], []
        for q in s["questions"]:
            counts = [0] * len(scale)
            for r in rows:
                v = (r.get("answers") or {}).get(q["key"])
                if v in scale:
                    counts[scale.index(v)] += 1
            n = sum(counts)
            vals = [i + 1 for i, c in enumerate(counts) for _ in range(c)]
            all_vals += vals
            qs.append({"key": q["key"], "text": q["text"], "counts": counts, "n": n,
                       "mean": round(sum(vals) / n, 2) if n else None})
        comments = []
        if s.get("comment_key"):
            comments = _comment_list(rows, s["comment_key"], hidden, for_teacher, w["id"])
        sections.append({"key": s["key"], "title": s["title"], "questions": qs, "comment_label": s.get("comment_label", ""),
                         "comment_key": s.get("comment_key", ""), "comments": comments,
                         "mean": round(sum(all_vals) / len(all_vals), 2) if all_vals else None})
    opens = [{"key": o["key"], "label": o["label"],
              "comments": _comment_list(rows, o["key"], hidden, for_teacher, w["id"])} for o in form.get("open") or []]
    return {"scale": scale, "n": len(rows), "sections": sections, "open": opens}


def _comment_list(rows, key, hidden, for_teacher, salt):
    out = []
    for r in rows:
        text = ((r.get("comments") or {}).get(key) or "").strip()
        if not text:
            continue
        hid = f"{r['id']}:{key}" in hidden
        if for_teacher and hid:
            continue
        out.append((r["id"], text, hid))
    if for_teacher:
        return [{"text": t} for _, t, _ in _shuffled(out, salt + key)]
    return [{"response": _alias(r_id), "text": t, "hidden": hid} for r_id, t, hid in out]


def _alias(response_id: str) -> str:
    """What reviewers see instead of a name, stable per response."""
    return "r" + hashlib.sha256(response_id.encode()).hexdigest()[:8]


def section_means(form: dict, rows: list[dict]) -> dict:
    scale = form["scale"]
    out = {}
    for s in form["sections"]:
        vals = [scale.index(v) + 1 for r in rows for q in s["questions"]
                if (v := (r.get("answers") or {}).get(q["key"])) in scale]
        if vals:
            out[s["key"]] = round(sum(vals) / len(vals), 2)
    return out


def teacher_history(w: dict, form: dict) -> list[dict]:
    """This teacher's earlier terms: approved results here, and the school's
    older results from BigQuery (copied in by the nightly job)."""
    out = []
    for other in _store().query(WINDOWS, "teacher_id", "==", w["teacher_id"]):
        if other["id"] == w["id"] or (other.get("review") or {}).get("status") != "approved":
            continue
        term = _store().get(TERMS, other["term"]) or {}
        rows = _responses(other["id"])
        out.append({"school_year": term.get("school_year", ""), "semester": term.get("semester", ""),
                    "course": other.get("course_label") or other.get("course_name", ""), "n": len(rows),
                    "sections": section_means(term.get("form") or form, rows)})
    label = w.get("teacher_label") or ""
    if label:
        for h in _store().query(HISTORY, "teacher", "==", label):
            if any(o["school_year"] == h.get("school_year") and o["semester"] == h.get("semester")
                   and o["course"] == h.get("course") for o in out):
                continue
            means = {}
            for s in form["sections"]:
                vals = []
                for q in s["questions"]:
                    for i, c in enumerate((h.get("counts") or {}).get(q["key"]) or []):
                        vals += [i + 1] * int(c)
                if vals:
                    means[s["key"]] = round(sum(vals) / len(vals), 2)
            out.append({"school_year": h.get("school_year", ""), "semester": h.get("semester", ""),
                        "course": h.get("course", ""), "n": h.get("n", 0), "sections": means})
    order = {"Fall": 0, "Spring": 1}
    out.sort(key=lambda x: (x["school_year"], order.get(x["semester"], 2), x["course"]))
    return out


# --- Pages --------------------------------------------------------------------------------


@bp.route("/evals")
def page():
    if not (session.get("user") and session.get("desk")):
        return render_template("message.html", title="Open Insights from Canvas",
                               message="Open Insights from the left-hand menu in Canvas, then choose Course evaluations."), 401
    from .desk import csrf_token

    from . import spa

    return spa.page("evals", "Course evaluations") or render_template("evals.html", school_name=school_settings().name, csrf=csrf_token())


@bp.route("/api/evals")
@_guard
def overview():
    """What this person can do: answer (students), open their courses and
    read approved results (teachers), review (reviewers)."""
    from .desk import my_courses

    now = _now()
    client = _client()
    me = _me()
    terms = sorted(_store().all(TERMS), key=lambda t: t.get("created_at", ""), reverse=True)
    live = [t for t in terms if t.get("status") == "open"]
    out = {"me": {"id": me["id"], "name": me["name"], "reviewer": reviewer()}, "timezone": school_settings().timezone,
           "terms": [{"id": t["id"], "label": f"{t['school_year']} {t['semester']}", "status": t.get("status")} for t in terms],
           "to_answer": [], "answered": [], "teaching": [], "results": []}

    student_courses = {c["id"]: c for c in my_courses(client, "student")}
    if student_courses and live:
        live_ids = {t["id"] for t in live}
        for cid, c in student_courses.items():
            for w in _store().query(WINDOWS, "course_id", "==", cid):
                if w["term"] not in live_ids:
                    continue
                term = next(t for t in live if t["id"] == w["term"])
                section = open_for(w, me["id"], now)
                makeup = makeup_for(w, term, me["id"], now) if section is None else None
                if section is None and makeup is None:
                    continue
                done = _store().get(RESPONSES, f"{w['id']}_{me['id']}") is not None
                closes = (w.get("sections") or {}).get(section, {}).get("closes_at") or w.get("closes_at", "")
                row = {"window": w["id"], "course": c["name"], "teacher": w.get("teacher_name", ""),
                       "closes_at": closes if section is not None else term["catchup_until"],
                       "makeup": section is None}
                (out["answered"] if done else out["to_answer"]).append(row)

    teaching = my_courses(client, "teacher")
    if teaching:
        session["staff"] = True
        term = live[0] if live else None
        for c in teaching:
            row = {"course_id": c["id"], "course": c["name"], "window": None}
            if term:
                w = _store().get(WINDOWS, window_id(term["id"], c["id"], me["id"]))
                if w:
                    row["window"] = _window_summary({**w, "id": window_id(term["id"], c["id"], me["id"])}, now)
            out["teaching"].append(row)
        out["term"] = {"id": term["id"], "label": f"{term['school_year']} {term['semester']}"} if term else None
    for w in _store().query(WINDOWS, "teacher_id", "==", me["id"]):
        if (w.get("review") or {}).get("status") == "approved":
            t = _store().get(TERMS, w["term"]) or {}
            out["results"].append({"window": w["id"], "course": w.get("course_name", ""),
                                   "term": f"{t.get('school_year', '')} {t.get('semester', '')}".strip(),
                                   "approved_at": (w.get("review") or {}).get("at", "")})
    for h in _store().query(HISTORY, "shared_with", "==", me["id"]):
        out["results"].append({"history": h["id"], "course": h.get("course", ""),
                               "term": f"{h.get('school_year', '')} {h.get('semester', '')}".strip(),
                               "approved_at": h.get("shared_at", ""), "earlier": True})
    order = {"Fall": "0", "Spring": "1"}
    out["results"].sort(key=lambda r: (r["term"][:9], order.get(r["term"][10:], "2"), r["course"]), reverse=True)
    return jsonify(out)


# --- Students -----------------------------------------------------------------------------


def _open_window_for_student(wid: str) -> tuple[dict, dict]:
    from .desk import my_courses

    w = _store().get(WINDOWS, wid)
    if not w:
        raise Refusal(404, "That evaluation isn't open.")
    term = _store().get(TERMS, w["term"]) or {}
    if term.get("status") != "open":
        raise Refusal(400, "That evaluation isn't open right now.")
    if w["course_id"] not in {c["id"] for c in my_courses(_client(), "student")}:
        raise Refusal(403, "That evaluation is for a course you're not in.")
    section = open_for(w, _me()["id"], _now(), term)
    if section is None:
        raise Refusal(400, "That evaluation isn't open for your section right now.")
    return {**w, "answering_section": section}, term


@bp.route("/api/evals/windows/<wid>/form")
@_guard
def student_form(wid):
    w, term = _open_window_for_student(wid)
    form = term["form"]
    if _store().get(RESPONSES, f"{wid}_{_me()['id']}"):
        raise Refusal(409, "You've already evaluated this course. Thank you!")
    return jsonify({"window": wid, "course": w.get("course_name", ""), "teacher": w.get("teacher_name", ""),
                    "closes_at": w.get("closes_at", ""), "form": {k: form[k] for k in ("intro", "scale", "sections", "open",
                                                                                       "comment_required_at_or_below")}})


def check_answers(form: dict, body: dict) -> tuple[dict, dict]:
    scale = form["scale"]
    floor = int(form.get("comment_required_at_or_below") or 0)
    answers, comments, missing = {}, {}, []
    raw_a = body.get("answers") or {}
    raw_c = body.get("comments") or {}
    if not isinstance(raw_a, dict) or not isinstance(raw_c, dict):
        raise Refusal(400, "Send your answers.")
    for s in form["sections"]:
        low = False
        for q in s["questions"]:
            v = raw_a.get(q["key"])
            if v not in scale:
                missing.append(s["title"])
                break
            answers[q["key"]] = v
            low = low or scale.index(v) + 1 <= floor
        if s.get("comment_key"):
            text = _text(raw_c.get(s["comment_key"]), MAX_COMMENT)
            if low and not text:
                raise Refusal(400, f"{s['title']}: you disagreed with something here, so say a little about why.")
            if text:
                comments[s["comment_key"]] = text
    if missing:
        raise Refusal(400, "Answer every statement in: " + ", ".join(dict.fromkeys(missing)) + ".")
    for o in form.get("open") or []:
        text = _text(raw_c.get(o["key"]), MAX_COMMENT)
        if o.get("required") and not text:
            raise Refusal(400, f"Answer “{o['label'][:80]}”.")
        if text:
            comments[o["key"]] = text
    return answers, comments


@bp.route("/api/evals/windows/<wid>/responses", methods=["POST"])
@_guard
def submit(wid):
    w, term = _open_window_for_student(wid)
    me = _me()
    rid = f"{wid}_{me['id']}"
    if _store().get(RESPONSES, rid):
        raise Refusal(409, "You've already evaluated this course. Thank you!")
    answers, comments = check_answers(term["form"], request.get_json(silent=True) or {})
    _store().put(RESPONSES, rid, {
        "window_id": wid, "term": w["term"], "course_id": w["course_id"], "teacher_id": w["teacher_id"],
        "student_id": me["id"], "student_name": me["name"], "student_email": me["email"],
        "section_id": w.get("answering_section", ""),
        "answers": answers, "comments": comments, "submitted_at": _iso(_now()), "exported_at": ""})
    current_app.logger.info("course evaluation submitted for window %s", wid)
    return jsonify({"ok": True})


# --- Teachers: opening a course ---------------------------------------------------------------


def _teacher_course(course_id: int) -> dict:
    from .desk import my_courses

    c = next((c for c in my_courses(_client(), "teacher") if c["id"] == course_id), None)
    if not c:
        raise Refusal(403, "You can only open evaluations for courses you teach.")
    return c


def _live_term() -> dict:
    live = sorted(open_terms(), key=lambda t: t.get("created_at", ""), reverse=True)
    if not live:
        raise Refusal(400, "Course evaluations haven't started for this term yet.")
    return live[0]


def _when(body: dict) -> tuple[datetime, datetime]:
    now = _now()
    try:
        minutes = int(body.get("minutes") or 0)
    except (TypeError, ValueError):
        raise Refusal(400, "Choose how long it stays open.")
    if not 5 <= minutes <= MAX_MINUTES:
        raise Refusal(400, "Keep it open between 5 minutes and two weeks.")
    if body.get("start"):
        try:
            start = datetime.fromisoformat(str(body["start"])).replace(tzinfo=_tz())
        except ValueError:
            raise Refusal(400, "Choose a date and time to open it.")
        if start < now - timedelta(minutes=5):
            raise Refusal(400, "Choose a time that hasn't passed.")
    else:
        start = now
    return start, start + timedelta(minutes=minutes)


@bp.route("/api/evals/courses/<int:course_id>/open", methods=["POST"])
@_guard
def open_course(course_id):
    """Open (or schedule) a course's evaluation. Teachers open their own;
    reviewers can open any course for any of its teachers."""
    body = request.get_json(silent=True) or {}
    term = _live_term()
    me = _me()
    if body.get("teacher_id") and int(body["teacher_id"]) != me["id"]:
        _need_reviewer()
        teacher = {"id": int(body["teacher_id"]), "name": _text(body.get("teacher_name"), 120)}
        course = {"id": course_id, "name": _text(body.get("course_name"), 200)}
    else:
        course = _teacher_course(course_id)
        teacher = {"id": me["id"], "name": me["name"]}
    start, end = _when(body)
    wid = window_id(term["id"], course_id, teacher["id"])
    store = _store()
    existing = store.get(WINDOWS, wid)
    if existing and (existing.get("review") or {}).get("status") == "approved":
        raise Refusal(400, "These results are already approved. Ask a reviewer to reopen it.")
    enrolled = None
    try:
        info = _client().get(f"/courses/{course_id}", {"include[]": ["total_students"]}) or {}
        enrolled = info.get("total_students")
        course_code = info.get("course_code") or ""
    except CanvasError:
        course_code = ""
    roster = _roster(course_id) or (existing or {}).get("roster") or []
    if roster:
        enrolled = len(roster)
    section_ids = [str(x) for x in body.get("section_ids") or []]
    sections = {}
    if section_ids:
        known = {str(x["id"]): x for x in _sections(course_id)}
        if any(sid not in known for sid in section_ids):
            raise Refusal(400, "Choose sections of this course.")
        # Keep every other section as it is (open, closed or scheduled); only the
        # chosen section's time changes, so Block 2 and Block 5 can both be scheduled.
        others = {sid: t for sid, t in ((existing or {}).get("sections") or {}).items() if sid not in section_ids}
        sections = {**others, **{sid: {"name": known[sid]["name"], "opens_at": _iso(start), "closes_at": _iso(end),
                                     "enrolled": sum(1 for p in roster if sid in (p.get("sections") or []))
                                     or known[sid].get("students")} for sid in section_ids}}
        times = [t for t in sections.values() if t.get("opens_at")]
        start = min(parse_time(t["opens_at"]) for t in times)
        end = max(parse_time(t["closes_at"]) for t in times)
    lab = labels()
    ckey = course_code or course["name"]
    doc = {**(existing or {}), "roster": roster, "term": term["id"], "course_id": course_id, "course_name": course["name"],
           "course_code": course_code, "teacher_id": teacher["id"], "teacher_name": teacher["name"],
           "teacher_label": (existing or {}).get("teacher_label") or teacher_label_for(teacher["id"], teacher["name"], lab),
           "course_label": (existing or {}).get("course_label") or lab["courses"].get(ckey) or default_course_label(course["name"]),
           "opens_at": _iso(start), "closes_at": _iso(end), "opened_by": me["name"], "enrolled": enrolled,
           "sections": sections,
           "review": (existing or {}).get("review") or {"status": "pending"}}
    doc.pop("id", None)
    store.put(WINDOWS, wid, doc)
    current_app.logger.info("evaluation %s opened by user %s until %s", wid, me["id"], doc["closes_at"])
    return jsonify(_window_summary({**doc, "id": wid}, _now()))


def _sections(course_id: int) -> list[dict]:
    """A course's Canvas sections with students in them."""
    try:
        rows = _client().get_all(f"/courses/{course_id}/sections", {"include[]": ["total_students"], "per_page": 100})
    except CanvasError as e:
        current_app.logger.info("evaluation sections for %s: %s", course_id, e)
        return []
    out = [{"id": int(x["id"]), "name": x.get("name") or f"Section {x['id']}", "students": x.get("total_students")}
           for x in rows]
    return [x for x in out if x["students"] is None or x["students"] > 0]


@bp.route("/api/evals/courses/<int:course_id>/sections")
@_guard
def course_sections(course_id):
    """Sections a teacher can open an evaluation for, one at a time. Only
    useful when a Canvas course holds more than one."""
    if not reviewer():
        _teacher_course(course_id)
    return jsonify({"sections": _sections(course_id)})


def _roster(course_id: int) -> list[dict]:
    """The course's students when it's opened, so reviewers can see who
    hasn't answered. Kept with the course's evaluation; never shown to
    teachers. Empty if Canvas won't list them for this person."""
    try:
        rows = _client().get_all(f"/courses/{course_id}/enrollments",
                                 {"type[]": ["StudentEnrollment"], "state[]": ["active"], "per_page": 100})
    except CanvasError as e:
        current_app.logger.info("evaluation roster for %s: %s", course_id, e)
        return []
    out: dict[int, dict] = {}
    for e in rows:
        u = e.get("user") or {}
        p = out.setdefault(int(e["user_id"]), {"id": int(e["user_id"]), "name": u.get("name") or f"Student {e['user_id']}",
                                               "sortable": u.get("sortable_name") or u.get("name") or "",
                                               "email": (u.get("login_id") or u.get("email") or "").lower(),
                                               "sections": []})
        if e.get("course_section_id") and str(e["course_section_id"]) not in p["sections"]:
            p["sections"].append(str(e["course_section_id"]))
    return list(out.values())


@bp.route("/api/evals/windows/<wid>/close", methods=["POST"])
@_guard
def close_window(wid):
    w = _store().get(WINDOWS, wid)
    if not w:
        raise Refusal(404, "No such evaluation.")
    if w["teacher_id"] != _me()["id"]:
        _need_reviewer()
    now = _now()
    only = str((request.get_json(silent=True) or {}).get("section_id") or "")
    if w.get("sections"):
        def change_sections(d):
            for sid, t in (d.get("sections") or {}).items():
                if only and sid != only:
                    continue
                state = _times_state(t, now)
                if state == "scheduled":
                    t["opens_at"] = t["closes_at"] = ""
                elif state == "open":
                    t["closes_at"] = _iso(now)
            d["sections"] = {sid: t for sid, t in d["sections"].items() if t.get("opens_at")}
            times = list(d["sections"].values())
            d["opens_at"] = min((t["opens_at"] for t in times), default="")
            d["closes_at"] = max((t["closes_at"] for t in times), default="")
            return d
        w = _store().update(WINDOWS, wid, change_sections)
    elif window_state(w, now) in ("open", "scheduled"):
        def change(d):
            if window_state(d, now) == "scheduled":
                d["opens_at"] = ""
                d["closes_at"] = ""
            else:
                d["closes_at"] = _iso(now)
            return d
        w = _store().update(WINDOWS, wid, change)
    return jsonify(_window_summary({**w, "id": wid}, now))


def _forget_window(wid: str) -> int:
    """Delete a course's evaluation and its responses. Responses already
    copied to BigQuery are listed so the nightly job deletes them there too."""
    store = _store()
    gone, exported = 0, []
    for r in _responses(wid):
        if r.get("exported_at"):
            exported.append(r["id"])
        store.delete(RESPONSES, r["id"])
        gone += 1
    store.delete(WINDOWS, wid)
    if exported:
        def change(d):
            d = d or {}
            d["response_ids"] = sorted(set(d.get("response_ids") or []) | set(exported))
            return d
        if store.get(META, "deleted") is None:
            store.put(META, "deleted", {"response_ids": []})
        store.update(META, "deleted", change)
    return gone


@bp.route("/api/evals/windows/<wid>/cancel", methods=["POST"])
@_guard
def cancel_window(wid):
    """A teacher takes back an evaluation opened by mistake, before anyone
    has answered."""
    w = _store().get(WINDOWS, wid)
    if not w:
        raise Refusal(404, "No such evaluation.")
    if w["teacher_id"] != _me()["id"]:
        _need_reviewer()
    if _responses(wid):
        raise Refusal(400, "Students have already answered, so a reviewer has to delete it.")
    _forget_window(wid)
    current_app.logger.info("evaluation %s cancelled by user %s", wid, _me()["id"])
    return jsonify({"ok": True})


@bp.route("/api/evals/review/windows/<wid>/delete", methods=["POST"])
@_guard
def delete_window(wid):
    """Reviewers: delete a course's evaluation and every response (a test
    run, a course opened by mistake). Also removed from BigQuery overnight."""
    _need_reviewer()
    if not _store().get(WINDOWS, wid):
        raise Refusal(404, "No such evaluation.")
    n = _forget_window(wid)
    current_app.logger.warning("evaluation %s and %s responses deleted by user %s", wid, n, _me()["id"])
    return jsonify({"ok": True, "responses": n})


@bp.route("/api/evals/terms/<tid>/delete", methods=["POST"])
@_guard
def delete_term(tid):
    """Reviewers: delete a whole term, every course in it and every response."""
    _need_reviewer()
    if not _store().get(TERMS, tid):
        raise Refusal(404, "No such term.")
    n = 0
    for w in _store().query(WINDOWS, "term", "==", tid):
        n += _forget_window(w["id"])
    _store().delete(TERMS, tid)
    current_app.logger.warning("evaluation term %s and %s responses deleted by user %s", tid, n, _me()["id"])
    return jsonify({"ok": True, "responses": n})


@bp.route("/api/evals/results/<wid>")
@_guard
def teacher_results(wid):
    w = _store().get(WINDOWS, wid)
    if not w or w["teacher_id"] != _me()["id"] or (w.get("review") or {}).get("status") != "approved":
        raise Refusal(404, "These results haven't been shared with you yet.")
    w["id"] = wid
    term = _store().get(TERMS, w["term"]) or {}
    form = term.get("form") or current_form()
    out = results(w, form, _responses(wid), for_teacher=True)
    out.update(course=w.get("course_name", ""), term=f"{term.get('school_year', '')} {term.get('semester', '')}",
               note=(w.get("review") or {}).get("note", ""), enrolled=w.get("enrolled"),
               history=teacher_history(w, form))
    return jsonify(out)


# --- Reviewers ------------------------------------------------------------------------------


@bp.route("/api/evals/review")
@_guard
def review_overview():
    _need_reviewer()
    terms = sorted(_store().all(TERMS), key=lambda t: t.get("created_at", ""), reverse=True)
    tid = request.args.get("term") or (terms[0]["id"] if terms else "")
    now = _now()
    windows = [w for w in _store().query(WINDOWS, "term", "==", tid)] if tid else []
    counts: dict[str, int] = {}
    for r in (_store().query(RESPONSES, "term", "==", tid) if tid else []):
        counts[r["window_id"]] = counts.get(r["window_id"], 0) + 1
    rows = []
    for w in windows:
        s = _window_summary(w, now, with_counts=False)
        s["responses"] = counts.get(w["id"], 0)
        rows.append(s)
    rows.sort(key=lambda r: (r["teacher_name"].lower(), r["course_name"].lower()))
    term = next((t for t in terms if t["id"] == tid), None)
    return jsonify({"terms": [{"id": t["id"], "label": f"{t['school_year']} {t['semester']}", "status": t.get("status"),
                               "created_by": t.get("created_by", ""), "created_at": t.get("created_at", "")} for t in terms],
                    "term": tid, "term_status": (term or {}).get("status"), "windows": rows,
                    "small_class": SMALL_CLASS})


@bp.route("/api/evals/review/windows/<wid>")
@_guard
def review_window(wid):
    _need_reviewer()
    w = _store().get(WINDOWS, wid)
    if not w:
        raise Refusal(404, "No such evaluation.")
    w["id"] = wid
    term = _store().get(TERMS, w["term"]) or {}
    form = term.get("form") or current_form()
    rows = sorted(_responses(wid), key=lambda r: r.get("submitted_at", ""))
    out = results(w, form, rows, for_teacher=False)
    hidden = set((w.get("review") or {}).get("hidden") or [])
    out["responses"] = [{"response": _alias(r["id"]), "submitted_at": r.get("submitted_at", ""),
                         "answers": r.get("answers") or {},
                         "comments": {k: {"text": v, "hidden": f"{r['id']}:{k}" in hidden} for k, v in (r.get("comments") or {}).items()}}
                        for r in rows]
    out["window"] = _window_summary(w, _now(), with_counts=False)
    out["window"]["responses"] = len(rows)
    out["review"] = {k: v for k, v in (w.get("review") or {}).items() if k != "hidden"}
    out["term"] = f"{term.get('school_year', '')} {term.get('semester', '')}"
    out["catchup_until"] = term.get("catchup_until", "") if catching_up(term, _now()) else ""
    out["form"] = {"sections": form["sections"], "open": form.get("open") or [], "scale": form["scale"]}
    out["history"] = teacher_history(w, form)
    out["reveals"] = list(reversed(w.get("reveals") or []))[:20]
    return jsonify(out)


def _response_by_alias(wid: str, alias: str) -> dict:
    r = next((r for r in _responses(wid) if _alias(r["id"]) == alias), None)
    if not r:
        raise Refusal(404, "No such response.")
    return r


@bp.route("/api/evals/review/windows/<wid>/reveal", methods=["POST"])
@_guard
def reveal(wid):
    """A student's name, for following up. Logged on the course's record."""
    _need_reviewer()
    body = request.get_json(silent=True) or {}
    reason = _text(body.get("reason"), 300)
    if not reason:
        raise Refusal(400, "Say why you need the name; it's kept with the record.")
    r = _response_by_alias(wid, str(body.get("response") or ""))
    me = _me()

    def change(d):
        log = list(d.get("reveals") or [])
        log.append({"at": _iso(_now()), "by": me["name"], "response": _alias(r["id"]), "reason": reason})
        d["reveals"] = log[-200:]
        return d

    _store().update(WINDOWS, wid, change)
    current_app.logger.warning("evaluation response %s in %s revealed by user %s: %s", _alias(r["id"]), wid, me["id"], reason)
    return jsonify({"name": r.get("student_name", ""), "email": r.get("student_email", "")})


@bp.route("/api/evals/review/windows/<wid>/hide", methods=["POST"])
@_guard
def hide(wid):
    """Keep one comment from the teacher (it stays in BigQuery)."""
    _need_reviewer()
    body = request.get_json(silent=True) or {}
    r = _response_by_alias(wid, str(body.get("response") or ""))
    key = str(body.get("key") or "")
    if key not in (r.get("comments") or {}):
        raise Refusal(404, "No such comment.")
    tag = f"{r['id']}:{key}"

    def change(d):
        review = dict(d.get("review") or {"status": "pending"})
        hidden = set(review.get("hidden") or [])
        hidden.add(tag) if body.get("hidden", True) else hidden.discard(tag)
        review["hidden"] = sorted(hidden)
        d["review"] = review
        return d

    _store().update(WINDOWS, wid, change)
    return jsonify({"ok": True, "hidden": bool(body.get("hidden", True))})


@bp.route("/api/evals/review/windows/<wid>/decision", methods=["POST"])
@_guard
def decide(wid):
    _need_reviewer()
    body = request.get_json(silent=True) or {}
    w = _store().get(WINDOWS, wid)
    if not w:
        raise Refusal(404, "No such evaluation.")
    approve = bool(body.get("approve"))
    if approve and window_state(w, _now()) in ("open", "scheduled"):
        raise Refusal(400, "Close the evaluation before sharing results.")
    me = _me()

    def change(d):
        review = dict(d.get("review") or {})
        review.update(status="approved" if approve else "pending", by=me["name"] if approve else "",
                      at=_iso(_now()) if approve else "", note=_text(body.get("note"), 2000) if approve else review.get("note", ""))
        d["review"] = review
        return d

    _store().update(WINDOWS, wid, change)
    current_app.logger.info("evaluation %s %s by user %s", wid, "approved" if approve else "unapproved", me["id"])
    return jsonify({"ok": True})


@bp.route("/api/evals/review/windows/<wid>/labels", methods=["POST"])
@_guard
def set_labels(wid):
    """How this teacher and course are named in BigQuery (as in past years),
    remembered for next time."""
    _need_reviewer()
    body = request.get_json(silent=True) or {}
    tl, cl = _text(body.get("teacher_label"), 80), _text(body.get("course_label"), 120)
    if not tl or not cl:
        raise Refusal(400, "Give both a teacher and a course name.")
    w = _store().get(WINDOWS, wid)
    if not w:
        raise Refusal(404, "No such evaluation.")
    _store().update(WINDOWS, wid, lambda d: {**d, "teacher_label": tl, "course_label": cl})
    _remember_labels(w["teacher_id"], tl, w.get("course_code") or w.get("course_name", ""), cl)
    return jsonify({"ok": True})


@bp.route("/api/evals/review/comments")
@_guard
def all_comments():
    """Every comment in a term, newest first, without names."""
    _need_reviewer()
    tid = request.args.get("term", "")
    term = _store().get(TERMS, tid)
    if not term:
        raise Refusal(404, "No such term.")
    form = term["form"]
    labels_by_key = {s["comment_key"]: s["title"] for s in form["sections"] if s.get("comment_key")}
    labels_by_key.update({o["key"]: o["label"] for o in form.get("open") or []})
    windows = {w["id"]: w for w in _store().query(WINDOWS, "term", "==", tid)}
    out = []
    for r in _store().query(RESPONSES, "term", "==", tid):
        w = windows.get(r["window_id"]) or {}
        hidden = set((w.get("review") or {}).get("hidden") or [])
        for k, text in (r.get("comments") or {}).items():
            out.append({"window": r["window_id"], "teacher": w.get("teacher_name", ""), "course": w.get("course_name", ""),
                        "question": labels_by_key.get(k, k), "key": k, "text": text, "response": _alias(r["id"]),
                        "hidden": f"{r['id']}:{k}" in hidden, "submitted_at": r.get("submitted_at", "")})
    out.sort(key=lambda c: c["submitted_at"], reverse=True)
    return jsonify({"comments": out, "questions": labels_by_key})


@bp.route("/api/evals/form")
@_guard
def get_form():
    _need_reviewer()
    default = copy.deepcopy(DEFAULT_FORM)
    if school_settings().evals_intro:
        default["intro"] = school_settings().evals_intro
    return jsonify({"form": current_form(), "default": default})


@bp.route("/api/evals/form", methods=["POST"])
@_guard
def save_form():
    """The questions for terms started from now on. Terms already started
    keep the questions they started with."""
    _need_reviewer()
    form = clean_form((request.get_json(silent=True) or {}).get("form"), current_form())
    me = _me()
    store = _store()
    store.put(META, "form", {"form": form, "updated_by": me["name"], "updated_at": _iso(_now())})
    current_app.logger.info("evaluation questions changed by user %s", me["id"])
    return jsonify({"form": form})


@bp.route("/api/evals/terms", methods=["POST"])
@_guard
def start_term():
    _need_reviewer()
    body = request.get_json(silent=True) or {}
    year = _text(body.get("school_year"), 9)
    semester = _text(body.get("semester"), 20)
    if not re.fullmatch(r"\d{4}-\d{4}", year) or int(year[5:]) != int(year[:4]) + 1:
        raise Refusal(400, "Write the school year like 2026-2027.")
    if not semester:
        raise Refusal(400, "Choose the semester.")
    tid = term_id(year, semester)
    if _store().get(TERMS, tid):
        raise Refusal(400, f"{year} {semester} has already started.")
    me = _me()
    _store().put(TERMS, tid, {"school_year": year, "semester": semester, "form": current_form(), "status": "open",
                              "created_by": me["name"], "created_at": _iso(_now())})
    _forget_nav()
    return jsonify({"id": tid})


@bp.route("/api/evals/terms/<tid>/status", methods=["POST"])
@_guard
def term_status(tid):
    """Close a term (no more opening or answering), or reopen it."""
    _need_reviewer()
    status = (request.get_json(silent=True) or {}).get("status")
    if status not in ("open", "closed"):
        raise Refusal(400, "Open or close the term.")
    if not _store().get(TERMS, tid):
        raise Refusal(404, "No such term.")
    _store().update(TERMS, tid, lambda d: {**d, "status": status})
    _forget_nav()
    return jsonify({"ok": True})


def suggested_term(today: date | None = None) -> dict:
    today = today or date.today()
    first = today.year if today.month >= 7 else today.year - 1
    return {"school_year": f"{first}-{first + 1}", "semester": "Fall" if today.month >= 7 else "Spring"}


@bp.route("/api/evals/review/courses")
@_guard
def school_courses():
    """Every current course and its teachers, for a reviewer to open one
    on a teacher's behalf."""
    _need_reviewer()
    from . import school

    account = (session.get("desk") or {}).get("account_id")
    if not account:
        raise Refusal(400, "Open Insights from the left-hand menu in Canvas.")
    client = _client()
    out = []
    for c in school.current_courses(client, account, _now()):
        try:
            teachers = client.get_all(f"/courses/{c['id']}/enrollments", {"type[]": ["TeacherEnrollment"], "per_page": 50})
        except CanvasPermissionError:
            continue
        out.append({"id": c["id"], "name": c["name"],
                    "teachers": [{"id": e["user_id"], "name": (e.get("user") or {}).get("name", "")} for e in teachers
                                 if e.get("type", "TeacherEnrollment") == "TeacherEnrollment"]})
    return jsonify({"courses": out, "suggested_term": suggested_term()})


# --- Earlier terms (from BigQuery), shared by reviewers ------------------------------------
# The nightly job copies each earlier term's counts and comments (no names)
# into evals_history. Teachers see the counts with their results; a
# reviewer chooses whether a term's comments go to a teacher, and to which
# Canvas user (never matched by first name alone), and can hide comments.


def _cid(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:12]


def history_results(h: dict, form: dict, for_teacher: bool) -> dict:
    scale = form["scale"]
    hidden = set(h.get("hidden") or [])
    counts = h.get("counts") or {}
    comments = h.get("comments") or {}

    def clist(key):
        items = [{"id": _cid(t), "text": t, "hidden": _cid(t) in hidden} for t in comments.get(key) or []]
        if for_teacher:
            visible = [(c["id"], c["text"]) for c in items if not c["hidden"]]
            return [{"text": text} for _, text in _shuffled(visible, h.get("id", "") + key)]
        return items

    sections = []
    for s in form["sections"]:
        qs, all_vals = [], []
        for q in s["questions"]:
            c = list(counts.get(q["key"]) or [0] * len(scale))[:len(scale)]
            vals = [i + 1 for i, x in enumerate(c) for _ in range(int(x))]
            all_vals += vals
            qs.append({"key": q["key"], "text": q["text"], "counts": c, "n": len(vals),
                       "mean": round(sum(vals) / len(vals), 2) if vals else None})
        sections.append({"key": s["key"], "title": s["title"], "questions": qs, "comment_label": s.get("comment_label", ""),
                         "comment_key": s.get("comment_key", ""), "comments": clist(s.get("comment_key", "")) if s.get("comment_key") else [],
                         "mean": round(sum(all_vals) / len(all_vals), 2) if all_vals else None})
    opens = [{"key": o["key"], "label": o["label"], "comments": clist(o["key"])} for o in form.get("open") or []]
    return {"scale": scale, "n": h.get("n", 0), "sections": sections, "open": opens,
            "course": h.get("course", ""), "term": f"{h.get('school_year', '')} {h.get('semester', '')}".strip(),
            "note": h.get("note", "")}


def _history_doc(hid: str) -> dict:
    h = _store().get(HISTORY, hid)
    if not h:
        raise Refusal(404, "No such earlier term.")
    h["id"] = hid
    return h


@bp.route("/api/evals/review/history")
@_guard
def review_history():
    _need_reviewer()
    rows = []
    for h in _store().all(HISTORY):
        n_comments = sum(len(v) for v in (h.get("comments") or {}).values())
        rows.append({"id": h["id"], "teacher": h.get("teacher", ""), "course": h.get("course", ""),
                     "school_year": h.get("school_year", ""), "semester": h.get("semester", ""), "n": h.get("n", 0),
                     "comments": n_comments, "shared_with_name": h.get("shared_with_name", ""),
                     "shared_at": h.get("shared_at", "")})
    order = {"Fall": 0, "Spring": 1}
    rows.sort(key=lambda r: (r["teacher"].lower(), r["school_year"], order.get(r["semester"], 2), r["course"]))
    return jsonify({"history": rows})


def _teacher_choices(label: str) -> list[dict]:
    """Canvas teachers a reviewer can match or share with: everyone seen
    teaching an evaluated course, staff who've opened Insights, and (for
    Canvas admins) every teacher in the account. Ones already named this
    way for BigQuery come first."""
    found: dict[int, dict] = {}
    names = labels()["teachers"]

    def add(pid, name):
        if pid and pid not in found:
            found[pid] = {"id": pid, "name": name or "", "label": names.get(str(pid)) or ""}

    for w in _store().all(WINDOWS):
        add(int(w["teacher_id"]), w.get("teacher_name", ""))
    for p in _store().all("people"):
        if not p.get("student") and str(p.get("id", "")).isdigit():
            add(int(p["id"]), p.get("name", ""))
    if settings_store.is_admin() and (session.get("desk") or {}).get("account_id"):
        try:
            for u in _client().get_all(f"/accounts/{session['desk']['account_id']}/users",
                                       {"enrollment_type": "teacher", "per_page": 100}):
                add(int(u["id"]), u.get("name", ""))
        except (CanvasError, KeyError, ValueError) as e:
            current_app.logger.info("teacher list from Canvas: %s", e)
    for r in found.values():
        r["label"] = r["label"] or default_teacher_label(r["name"])
    return sorted(found.values(), key=lambda r: (r["label"].lower() != label.lower(), r["name"].lower()))


@bp.route("/api/evals/review/teacher-names")
@_guard
def teacher_names():
    """Every teacher name in BigQuery (earlier terms and this year's), and
    the Canvas teacher each belongs to."""
    _need_reviewer()
    lab = labels()["teachers"]
    by_label: dict[str, dict] = {}
    for h in _store().all(HISTORY):
        if h.get("teacher"):
            r = by_label.setdefault(h["teacher"], {"label": h["teacher"], "terms": set(), "courses": set(), "shared": 0, "earlier": 0})
            r["terms"].add(f"{h.get('school_year', '')} {h.get('semester', '')}")
            r["courses"].add(h.get("course", ""))
            r["earlier"] += 1
            r["shared"] += 1 if h.get("shared_with") else 0
    for w in _store().all(WINDOWS):
        if w.get("teacher_label"):
            r = by_label.setdefault(w["teacher_label"], {"label": w["teacher_label"], "terms": set(), "courses": set(), "shared": 0, "earlier": 0})
            r["courses"].add(w.get("course_label") or w.get("course_name", ""))
    choices = _teacher_choices("")
    names = {c["id"]: c["name"] for c in choices}
    rows = []
    for label, r in sorted(by_label.items(), key=lambda kv: kv[0].lower()):
        mapped = [int(k) for k, v in lab.items() if v.lower() == label.lower()]
        rows.append({"label": label, "terms": sorted(r["terms"]), "courses": sorted(c for c in r["courses"] if c),
                     "earlier": r["earlier"], "shared": r["shared"],
                     "teacher": {"id": mapped[0], "name": names.get(mapped[0], f"Canvas user {mapped[0]}")} if mapped else None,
                     "suggested": [c["id"] for c in choices if default_teacher_label(c["name"]).lower() == label.lower()][:3]})
    return jsonify({"names": rows, "choices": [{"id": c["id"], "name": c["name"]} for c in choices]})


@bp.route("/api/evals/review/teacher-names", methods=["POST"])
@_guard
def set_teacher_name():
    """Match a BigQuery teacher name to a Canvas teacher (or clear it).
    Their evaluations from now on use this name, so their history lines up."""
    _need_reviewer()
    body = request.get_json(silent=True) or {}
    label = _text(body.get("label"), 80)
    if not label:
        raise Refusal(400, "Choose a name.")
    tid = body.get("teacher_id")
    store = _store()
    if store.get(META, "labels") is None:
        store.put(META, "labels", {"teachers": {}, "courses": {}})
    if tid in (None, "", 0):
        store.update(META, "labels", lambda d: {**d, "teachers": {k: v for k, v in (d.get("teachers") or {}).items()
                                                                if v.lower() != label.lower()}})
        return jsonify({"ok": True})
    try:
        tid = int(tid)
    except (TypeError, ValueError):
        raise Refusal(400, "Choose a teacher.")
    if not any(c["id"] == tid for c in _teacher_choices(label)):
        raise Refusal(400, "Choose a teacher from the list.")

    def change(d):
        t = {k: v for k, v in (d.get("teachers") or {}).items() if v.lower() != label.lower() and k != str(tid)}
        t[str(tid)] = label
        d["teachers"] = t
        return d

    store.update(META, "labels", change)
    # This year's evaluations not yet copied to BigQuery take the name too.
    for w in store.query(WINDOWS, "teacher_id", "==", tid):
        if w.get("teacher_label") != label:
            store.update(WINDOWS, w["id"], lambda d: {**d, "teacher_label": label})
    current_app.logger.info("BigQuery teacher name %r matched to user %s by user %s", label, tid, _me()["id"])
    return jsonify({"ok": True})


@bp.route("/api/evals/review/history/<hid>")
@_guard
def review_history_one(hid):
    _need_reviewer()
    h = _history_doc(hid)
    form = current_form()
    out = history_results(h, form, for_teacher=False)
    out.update(id=hid, teacher=h.get("teacher", ""), shared_with=h.get("shared_with"),
               shared_with_name=h.get("shared_with_name", ""), shared_by=h.get("shared_by", ""),
               shared_at=h.get("shared_at", ""), choices=_teacher_choices(h.get("teacher", "")))
    return jsonify(out)


@bp.route("/api/evals/review/history/<hid>/hide", methods=["POST"])
@_guard
def review_history_hide(hid):
    _need_reviewer()
    body = request.get_json(silent=True) or {}
    h = _history_doc(hid)
    cid = str(body.get("id") or "")
    if not any(_cid(t) == cid for v in (h.get("comments") or {}).values() for t in v):
        raise Refusal(404, "No such comment.")

    def change(d):
        hidden = set(d.get("hidden") or [])
        hidden.add(cid) if body.get("hidden", True) else hidden.discard(cid)
        d["hidden"] = sorted(hidden)
        return d

    _store().update(HISTORY, hid, change)
    return jsonify({"ok": True})


@bp.route("/api/evals/review/history/<hid>/share", methods=["POST"])
@_guard
def review_history_share(hid):
    """Share an earlier term's results with one Canvas teacher, or stop."""
    _need_reviewer()
    body = request.get_json(silent=True) or {}
    h = _history_doc(hid)
    me = _me()
    tid = body.get("teacher_id")
    if tid in (None, "", 0):
        _store().update(HISTORY, hid, lambda d: {**d, "shared_with": None, "shared_with_name": "", "shared_at": "", "shared_by": ""})
        current_app.logger.info("earlier evaluation %s unshared by user %s", hid, me["id"])
        return jsonify({"ok": True})
    try:
        tid = int(tid)
    except (TypeError, ValueError):
        raise Refusal(400, "Choose a teacher.")
    choice = next((c for c in _teacher_choices(h.get("teacher", "")) if c["id"] == tid), None)
    if not choice:
        raise Refusal(400, "Choose a teacher from the list.")
    _store().update(HISTORY, hid, lambda d: {**d, "shared_with": tid, "shared_with_name": choice["name"],
                                             "shared_by": me["name"], "shared_at": _iso(_now()),
                                             "note": _text(body.get("note"), 2000)})
    current_app.logger.info("earlier evaluation %s shared with user %s by user %s", hid, tid, me["id"])
    return jsonify({"ok": True})


@bp.route("/api/evals/results/history/<hid>")
@_guard
def teacher_history_results(hid):
    h = _store().get(HISTORY, hid)
    if not h or h.get("shared_with") != _me()["id"]:
        raise Refusal(404, "These results haven't been shared with you.")
    h["id"] = hid
    return jsonify(history_results(h, current_form(), for_teacher=True))


# --- Reviewers: one teacher, every course and term -------------------------------------------


def _overall(means: dict) -> float | None:
    vals = [v for v in means.values() if v is not None]
    return round(sum(vals) / len(vals), 2) if vals else None


def _teacher_rows(label: str) -> tuple[list[dict], list[dict]]:
    """Every evaluated course for this BigQuery teacher name: Insights
    terms and earlier ones, each with its section averages."""
    form = current_form()
    terms = {t["id"]: t for t in _store().all(TERMS)}
    windows = [w for w in _store().all(WINDOWS) if (w.get("teacher_label") or "").lower() == label.lower()]
    rows = []
    for w in windows:
        t = terms.get(w["term"]) or {}
        rs = _responses(w["id"])
        means = section_means(t.get("form") or form, rs)
        rows.append({"source": "insights", "id": w["id"], "school_year": t.get("school_year", ""), "semester": t.get("semester", ""),
                     "term_id": w["term"], "course": w.get("course_label") or w.get("course_name", ""),
                     "course_name": w.get("course_name", ""), "teacher_name": w.get("teacher_name", ""), "n": len(rs),
                     "enrolled": w.get("enrolled"), "sections": means, "overall": _overall(means),
                     "state": window_state(w, _now()), "shared": (w.get("review") or {}).get("status") == "approved"})
    for h in _store().query(HISTORY, "teacher", "==", label):
        means = {}
        for s in form["sections"]:
            vals = [i + 1 for q in s["questions"] for i, c in enumerate((h.get("counts") or {}).get(q["key"]) or []) for _ in range(int(c))]
            if vals:
                means[s["key"]] = round(sum(vals) / len(vals), 2)
        rows.append({"source": "earlier", "id": h["id"], "school_year": h.get("school_year", ""), "semester": h.get("semester", ""),
                     "term_id": "", "course": h.get("course", ""), "course_name": h.get("course", ""), "teacher_name": "",
                     "n": h.get("n", 0), "enrolled": None, "sections": means, "overall": _overall(means), "state": "closed",
                     "shared": bool(h.get("shared_with"))})
    order = {"Fall": 0, "Spring": 1}
    rows.sort(key=lambda r: (r["school_year"], order.get(r["semester"], 2), r["course"]))
    return rows, windows


@bp.route("/api/evals/review/teachers")
@_guard
def review_teachers():
    """Every teacher with evaluations, with their latest and previous terms."""
    _need_reviewer()
    labels_seen: dict[str, str] = {}
    for w in _store().all(WINDOWS):
        if w.get("teacher_label"):
            labels_seen.setdefault(w["teacher_label"], w.get("teacher_name", ""))
    for h in _store().all(HISTORY):
        if h.get("teacher"):
            labels_seen.setdefault(h["teacher"], "")
    out = []
    for label, name in labels_seen.items():
        rows, _ = _teacher_rows(label)
        by_term: dict[tuple, list] = {}
        for r in rows:
            by_term.setdefault((r["school_year"], r["semester"]), []).append(r)
        order = {"Fall": 0, "Spring": 1}
        keys = sorted(by_term, key=lambda k: (k[0], order.get(k[1], 2)))

        def term_avg(k):
            rs = [r for r in by_term[k] if r["overall"] is not None and r["n"]]
            n = sum(r["n"] for r in rs)
            return round(sum(r["overall"] * r["n"] for r in rs) / n, 2) if n else None

        latest = keys[-1] if keys else None
        prev = keys[-2] if len(keys) > 1 else None
        out.append({"label": label, "name": name, "terms": len(keys),
                    "latest": f"{latest[0]} {latest[1]}" if latest else "", "latest_avg": term_avg(latest) if latest else None,
                    "previous": f"{prev[0]} {prev[1]}" if prev else "", "previous_avg": term_avg(prev) if prev else None,
                    "latest_n": sum(r["n"] for r in by_term[latest]) if latest else 0,
                    "courses": sorted({r["course"] for r in by_term[latest]}) if latest else [],
                    "trend": [{"term": f"{k[0]} {k[1]}", "avg": term_avg(k)} for k in keys],
                    "waiting": sum(1 for r in rows if r["source"] == "insights" and r["state"] == "closed" and not r["shared"])})
    out.sort(key=lambda r: (r["name"] or r["label"]).lower())
    return jsonify({"teachers": out})


@bp.route("/api/evals/review/teachers/<label>")
@_guard
def review_teacher(label):
    """One teacher across every course and term: averages over time, and
    the latest term's results across all their courses together."""
    _need_reviewer()
    rows, windows = _teacher_rows(label)
    if not rows:
        raise Refusal(404, "No evaluations for that teacher.")
    form = current_form()
    out = {"label": label, "name": next((r["teacher_name"] for r in rows if r["teacher_name"]), ""), "rows": rows,
           "sections": [{"key": s["key"], "title": s["title"]} for s in form["sections"]], "latest": None}
    # The latest Insights term, all courses together, as the teacher would
    # see it (hidden comments left out, shuffled).
    insight_terms = [r for r in rows if r["source"] == "insights"]
    if insight_terms:
        last = insight_terms[-1]
        term = _store().get(TERMS, last["term_id"]) or {}
        tw = [w for w in windows if w["term"] == last["term_id"]]
        hidden = sorted({h for w in tw for h in ((w.get("review") or {}).get("hidden") or [])})
        responses = [r for w in tw for r in _responses(w["id"])]
        combined = results({"id": f"{label}-{last['term_id']}", "review": {"hidden": hidden}}, term.get("form") or form,
                           responses, for_teacher=True)
        combined.update(term=f"{term.get('school_year', '')} {term.get('semester', '')}",
                        courses=[{"id": w["id"], "name": w.get("course_name", ""), "n": len(_responses(w["id"])),
                                  "state": window_state(w, _now()), "shared": (w.get("review") or {}).get("status") == "approved"}
                                 for w in tw])
        out["latest"] = combined
    return jsonify(out)


# --- Reviewers: the whole faculty ------------------------------------------------------------


def course_departments() -> dict[str, str]:
    """Departments reviewers chose for course names, lowercased name ->
    department. Earlier terms (from the form used before Insights, via BigQuery) may only have
    a course's name, not its Canvas code, so code patterns can't place them."""
    return {k: v for k, v in ((_store().get(META, "labels") or {}).get("course_departments") or {}).items() if v}


@bp.route("/api/evals/review/course-departments")
@_guard
def list_course_departments():
    """Every course name in the results, with the department it lands in and
    whether that came from its code or a reviewer's choice."""
    _need_reviewer()
    from .curriculum import department_of

    depts = school_settings().departments
    chosen = course_departments()
    lab = labels()
    code_of_label = {v.lower(): k for k, v in lab["courses"].items()}
    found: dict[str, dict] = {}

    def add(name: str, code: str, n: int, earlier: bool):
        name = (name or "").strip()
        if not name:
            return
        r = found.setdefault(name.lower(), {"course": name, "code": code or "", "responses": 0, "earlier": False, "now": False})
        r["code"] = r["code"] or code or ""
        r["responses"] += n
        r["earlier" if earlier else "now"] = True

    counts: dict[str, int] = {}
    for r in _store().all(RESPONSES):
        counts[r["window_id"]] = counts.get(r["window_id"], 0) + 1
    for w in _store().all(WINDOWS):
        name = w.get("course_label") or w.get("course_name", "")
        add(name, w.get("course_code") or code_of_label.get(name.lower(), ""), counts.get(w["id"], 0), False)
    for h in _store().all(HISTORY):
        add(h.get("course", ""), code_of_label.get((h.get("course") or "").lower(), ""), int(h.get("n") or 0), True)
    rows = []
    for key, r in found.items():
        by_code = department_of(r["code"], depts) if r["code"] else ""
        by_code = "" if by_code == "Other" else by_code
        rows.append({**r, "from_code": by_code, "chosen": chosen.get(key, ""), "department": chosen.get(key) or by_code or ""})
    rows.sort(key=lambda r: (bool(r["department"]), r["course"].lower()))
    names = [n for n, _ in depts] + sorted({v for v in chosen.values()} - {n for n, _ in depts})
    return jsonify({"courses": rows, "departments": names})


@bp.route("/api/evals/review/course-departments", methods=["POST"])
@_guard
def set_course_department():
    """{"courses": [names], "department": name or ""}: put these course names
    in a department for the Faculty view (empty goes back to the code's)."""
    _need_reviewer()
    body = request.get_json(silent=True) or {}
    names = [n for n in (_text(x, 160).strip() for x in (body.get("courses") or [])[:300]) if n]
    if not names:
        raise Refusal(400, "Choose a course.")
    dept = _text(body.get("department"), 80).strip()
    store = _store()
    if store.get(META, "labels") is None:
        store.put(META, "labels", {"teachers": {}, "courses": {}})

    def change(d):
        cd = dict(d.get("course_departments") or {})
        for n in names:
            if dept:
                cd[n.lower()] = dept
            else:
                cd.pop(n.lower(), None)
        d["course_departments"] = cd
        return d

    store.update(META, "labels", change)
    return jsonify({"ok": True})


@bp.route("/api/evals/review/faculty")
@_guard
def faculty():
    """Counts per statement for every teacher, course and term (Insights and
    earlier terms), with department, for reviewers to slice in the page.
    Counts only: no names, no comments."""
    _need_reviewer()
    from .curriculum import department_of

    form = current_form()
    scale = form["scale"]
    keys = [q["key"] for s in form["sections"] for q in s["questions"]]
    depts = school_settings().departments
    terms = {t["id"]: t for t in _store().all(TERMS)}
    lab = labels()
    code_of_label = {v.lower(): k for k, v in lab["courses"].items()}
    windows = _store().all(WINDOWS)
    for w in windows:
        if w.get("course_code"):
            code_of_label.setdefault((w.get("course_label") or "").lower(), w["course_code"])

    chosen = course_departments()

    def dept(code: str, course: str = "") -> str:
        return chosen.get((course or "").strip().lower()) or (department_of(code, depts) if code else "") or "Not set"

    rows = []
    counts_by_window: dict[str, dict] = {}
    for r in _store().all(RESPONSES):
        c = counts_by_window.setdefault(r["window_id"], {"n": 0, "counts": {k: [0] * len(scale) for k in keys}})
        c["n"] += 1
        for k, v in (r.get("answers") or {}).items():
            if k in c["counts"] and v in scale:
                c["counts"][k][scale.index(v)] += 1
    for w in windows:
        c = counts_by_window.get(w["id"])
        if not c:
            continue
        t = terms.get(w["term"]) or {}
        rows.append({"source": "insights", "id": w["id"], "school_year": t.get("school_year", ""), "semester": t.get("semester", ""),
                     "teacher": w.get("teacher_label") or default_teacher_label(w.get("teacher_name", "")),
                     "course": w.get("course_label") or w.get("course_name", ""),
                     "department": dept(w.get("course_code") or code_of_label.get((w.get("course_label") or "").lower(), ""),
                                        w.get("course_label") or w.get("course_name", "")),
                     "n": c["n"], "counts": c["counts"]})
    for h in _store().all(HISTORY):
        rows.append({"source": "earlier", "id": h["id"], "school_year": h.get("school_year", ""), "semester": h.get("semester", ""),
                     "teacher": h.get("teacher", ""), "course": h.get("course", ""),
                     "department": dept(code_of_label.get((h.get("course") or "").lower(), ""), h.get("course", "")),
                     "n": h.get("n", 0), "counts": {k: (h.get("counts") or {}).get(k) or [0] * len(scale) for k in keys}})
    return jsonify({"scale": scale, "sections": [{"key": s["key"], "title": s["title"],
                                                  "questions": [{"key": q["key"], "text": q["text"]} for q in s["questions"]]}
                                                 for s in form["sections"]],
                    "rows": rows, "departments_set": bool(depts)})


# --- Reviewers: who hasn't answered ----------------------------------------------------------


def _missing(tid: str, now: datetime, term: dict | None = None) -> tuple[list[dict], list[str]]:
    done: dict[str, set] = {}
    for r in _store().query(RESPONSES, "term", "==", tid):
        done.setdefault(r["window_id"], set()).add(int(r["student_id"]))
    courses, no_roster = [], []
    for w in _store().query(WINDOWS, "term", "==", tid):
        state = window_state(w, now)
        if state == "not_opened":
            continue
        roster = w.get("roster") or []
        if not roster:
            no_roster.append(w.get("course_name", ""))
            continue
        if w.get("sections"):  # opened by section: only those sections' students were asked
            asked = set(w["sections"])
            roster = [p for p in roster if asked & set(p.get("sections") or [])] or roster
        left = [p for p in roster if p["id"] not in done.get(w["id"], set())]
        for p in left:
            p["makeup"] = bool(term) and makeup_for(w, term, p["id"], now, lookup=False) is not None
        courses.append({"window": w["id"], "course": w.get("course_name", ""), "teacher": w.get("teacher_name", ""),
                        "state": state, "opens_at": w.get("opens_at", ""), "closes_at": w.get("closes_at", ""),
                        "shared": (w.get("review") or {}).get("status") == "approved",
                        "enrolled": len(roster), "answered": len(roster) - len(left),
                        "missing": sorted(left, key=lambda p: p.get("sortable", "").lower())})
    courses.sort(key=lambda c: (c["teacher"].lower(), c["course"].lower()))
    return courses, sorted(set(no_roster))


@bp.route("/api/evals/review/missing")
@_guard
def missing():
    """Students who haven't evaluated a course that was opened for them this
    term, for reminding. Who hasn't answered says nothing about what anyone
    answered; teachers don't see this."""
    from .notify import students_on

    _need_reviewer()
    tid = request.args.get("term", "")
    term = _store().get(TERMS, tid)
    if not term:
        raise Refusal(404, "No such term.")
    now = _now()
    courses, no_roster = _missing(tid, now, term)
    return jsonify({"courses": courses, "no_roster": no_roster, "term_open": term.get("status") == "open",
                    "catchup_until": term.get("catchup_until", "") if catching_up(term, now) else "",
                    "reminded_at": term.get("reminded_at", ""), "reminded_ids": term.get("reminded_ids") or [],
                    "messages_on": students_on()})


MAX_CATCHUP_DAYS = 30


@bp.route("/api/evals/terms/<tid>/catchup", methods=["POST"])
@_guard
def set_catchup(tid):
    """Let students who missed an evaluation in class answer on their own,
    until the end of a chosen day. An empty date ends it."""
    _need_reviewer()
    term = _store().get(TERMS, tid)
    if not term:
        raise Refusal(404, "No such term.")
    raw = str((request.get_json(silent=True) or {}).get("until") or "")
    until = ""
    if raw:
        if term.get("status") != "open":
            raise Refusal(400, "Reopen the term first.")
        try:
            day = date.fromisoformat(raw)
        except ValueError:
            raise Refusal(400, "Choose the last day.")
        today = _now().astimezone(_tz()).date()
        if not today <= day <= today + timedelta(days=MAX_CATCHUP_DAYS):
            raise Refusal(400, f"Choose a day from today to {MAX_CATCHUP_DAYS} days ahead.")
        until = _iso(datetime.combine(day + timedelta(days=1), datetime.min.time(), tzinfo=_tz()))
    _store().update(TERMS, tid, lambda d: {**d, "catchup_until": until})
    _forget_nav()
    current_app.logger.info("evaluation make-up for %s until %s by user %s", tid, until or "(ended)", _me()["id"])
    return jsonify({"catchup_until": until})


@bp.route("/api/evals/terms/<tid>/remind", methods=["POST"])
@_guard
def remind(tid):
    """A Canvas message to each student who still has one to answer during
    the make-up period. Sent from the reviewer's Canvas account."""
    from .notify import send, students_on

    _need_reviewer()
    term = _store().get(TERMS, tid)
    if not term:
        raise Refusal(404, "No such term.")
    now = _now()
    if not catching_up(term, now):
        raise Refusal(400, "Start a make-up period first, so students can answer when they get the message.")
    if not students_on():
        raise Refusal(400, "Messages to students are turned off (Settings → Messages and links). Copy their email addresses instead.")
    courses, _ = _missing(tid, now, term)
    ids = sorted({p["id"] for c in courses for p in c["missing"] if p.get("makeup")})
    if (request.get_json(silent=True) or {}).get("only_new"):
        before = set(term.get("reminded_ids") or [])
        ids = [i for i in ids if i not in before]
    if not ids:
        return jsonify({"sent": 0, "reminded_at": term.get("reminded_at", ""), "reminded_ids": term.get("reminded_ids") or []})
    until = parse_time(term["catchup_until"]).astimezone(_tz()) - timedelta(minutes=1)
    body = ("You still have a course evaluation to finish. Your answers are confidential and help your teachers. "
            f"Open Insights in Canvas, choose Course evaluations, and answer by the end of {until:%A, %B} {until.day}.")
    sent = 0
    client = _client()
    for i in range(0, len(ids), 50):  # one message to each, not a group conversation
        chunk = ids[i:i + 50]
        if send(client, chunk, "Course evaluation to finish", body, bulk=True):
            sent += len(chunk)
    saved = _store().update(TERMS, tid, lambda d: {**d, "reminded_at": _iso(now),
                                                   "reminded_ids": sorted(set(d.get("reminded_ids") or []) | set(ids))})
    current_app.logger.info("evaluation make-up reminder for %s to %d students by user %s", tid, sent, _me()["id"])
    return jsonify({"sent": sent, "reminded_at": _iso(now), "reminded_ids": saved["reminded_ids"]})
