"""What's expected: saying the unsaid parts of an assignment.

Some students take instructions literally ("annotate everything" means every
line) or can't tell how much is enough, and asking feels risky. This puts the
missing parts in plain words, all of it written by people, none generated:

* **A card under the assignment** (the assignment_view placement, shared with
  AI use disclosures): about how long it should take, how much is enough,
  what done looks like, what can be skipped and an example, as the teacher
  wrote them. Teachers fill it in at the bottom of the assignment's Edit page.
* **The school's instruction words** (Settings → What's expected): what
  "annotate", "summarize" and the like mean at the school, written by student
  support. When the assignment's description uses one (matched word for word),
  its meaning shows on the card. A teacher can change a word's meaning for
  their course.
* **A second look for the teacher**: when the saved description uses a word
  from the school's list ("everything", "thoroughly"…), the Edit page asks
  the teacher whether they meant it literally, and can add what they meant to
  the card. Only that teacher sees it; nothing is counted.
* **"How much is enough?"**: a student asks one of four plain questions,
  privately. The course's teachers see it on Home and answer it on the
  Questions page; the answer goes to the student as a Canvas message from the
  teacher, and, if the teacher chooses, onto the card for the class without
  the student's name.

Both halves are off until an admin (or the area's editors) turns them on:
teachers' tools, and what students see. Teachers can fill in cards before
students see them.

Kept: each card (`wx_cards`: the teacher's words, which instruction words the
description used, answers shared with the class), each course's changed word
meanings (`wx_overrides`) and students' questions with their answers
(`wx_questions`). Never grades or submissions; the description is read from
Canvas each time and not kept.
"""

from __future__ import annotations

import html
import re
import uuid
from datetime import datetime, timedelta, timezone

from flask import Blueprint, current_app, jsonify, render_template, request, session

from . import disclosures as dis
from . import settings_store as ss
from .canvas import CanvasError, CanvasPermissionError
from .disclosures import Refusal
from .store import StoreError

bp = Blueprint("expected", __name__)

CARDS = "wx_cards"
OVERRIDES = "wx_overrides"
QUESTIONS = "wx_questions"
KINDS = {"enough": "How much is enough?", "time": "How long should it take?",
         "matter": "Which parts matter most?", "done": "What does done look like?"}
LIMITS = {"enough": 160, "done": 600, "skip": 300, "example": 300}
MAX_MINUTES = 600
MAX_SHARED = 20
MAX_OPEN_ASKS = 5         # a student's unanswered questions on one assignment
ANSWERED_DAYS = 30        # how long answered questions stay on the Questions page


def _store():
    return current_app.extensions["request_store"]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def teachers_on() -> bool:
    return bool(ss.school().expected_teachers)


def students_on() -> bool:
    return bool(ss.school().expected_students)


def any_on() -> bool:
    return teachers_on() or students_on()


# --- Words ------------------------------------------------------------------------------------


def plain_text(description: str) -> str:
    """An assignment description (HTML) as plain text."""
    text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", description or "", flags=re.S | re.I)
    text = re.sub(r"<br\s*/?>|</(p|div|li|h\d)>", ". ", text, flags=re.I)
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", text)).split())


def _found(phrase: str, text: str) -> re.Match | None:
    words = [re.escape(w) for w in phrase.lower().split()]
    if not words:
        return None
    return re.search(r"(?<![\w'])" + r"\s+".join(words) + r"(?![\w'])", text.lower())


def glossary(cid: int) -> list[dict]:
    """The school's instruction words, with this course's own meanings on top."""
    mine = {}
    try:
        for d in _store().query(OVERRIDES, "course_id", "==", cid):
            mine[str(d.get("word", "")).lower()] = d
    except StoreError:
        pass
    out = []
    for word, also, meaning in ss.school().expected_words:
        o = mine.get(word.lower())
        out.append({"word": word, "forms": [word, *also], "meaning": (o or {}).get("meaning") or meaning,
                    "school_meaning": meaning, "course": bool(o)})
    return out


def word_matches(text: str, cid: int) -> list[dict]:
    """The instruction words the description uses, in the order it uses them."""
    hits = []
    for g in glossary(cid):
        spots = [m.start() for m in (_found(f, text) for f in g["forms"]) if m]
        if spots:
            hits.append((min(spots), g))
    return [g for _, g in sorted(hits, key=lambda h: h[0])]


def _sentence(text: str, at: int, end: int) -> str:
    start = max(text.rfind(".", 0, at), text.rfind("?", 0, at), text.rfind("!", 0, at)) + 1
    stops = [i for i in (text.find(".", end), text.find("?", end), text.find("!", end)) if i != -1]
    stop = min(stops) + 1 if stops else len(text)
    s = text[start:stop].strip()
    return s if len(s) <= 220 else (s[:217].rstrip() + "…")


def second_looks(text: str, card: dict) -> list[dict]:
    """Words from the school's list in the description, with their sentence,
    minus those the teacher has already answered."""
    answered = set(card.get("literal") or []) | set((card.get("notes") or {}))
    out = []
    for phrase in ss.school().expected_checks:
        if phrase.lower() in answered:
            continue
        m = _found(phrase, text)
        if m:
            out.append({"word": phrase.lower(), "sentence": _sentence(text, m.start(), m.end()),
                        "at": m.start(), "len": m.end() - m.start()})
    return out


# --- Cards ------------------------------------------------------------------------------------


def _key(*parts) -> str:
    return "-".join(str(p) for p in parts)


def card(cid: int, aid: int) -> dict:
    return _store().get(CARDS, _key(cid, aid)) or {}


def has_content(c: dict) -> bool:
    return bool(c.get("minutes") or any(c.get(k) for k in LIMITS) or c.get("notes") or c.get("answers"))


def shown(c: dict) -> dict:
    """What anyone may see of a card."""
    return {"minutes": c.get("minutes") or 0, "stop_after": c.get("stop_after") or 0,
            **{k: c.get(k, "") for k in LIMITS},
            "notes": c.get("notes") or {}, "answers": c.get("answers") or [], "by": c.get("by", ""), "at": c.get("at", "")}


def _clean_card(body: dict) -> dict:
    def minutes(v):
        try:
            n = int(v or 0)
        except (TypeError, ValueError):
            raise Refusal(400, "About how long: a number of minutes.")
        if n < 0 or n > MAX_MINUTES:
            raise Refusal(400, f"About how long: up to {MAX_MINUTES} minutes.")
        return n

    out = {"minutes": minutes(body.get("minutes")), "stop_after": minutes(body.get("stop_after"))}
    if out["stop_after"] and out["stop_after"] <= out["minutes"]:
        raise Refusal(400, "“Stop after” should be longer than “about how long”.")
    for k, n in LIMITS.items():
        out[k] = " ".join(str(body.get(k) or "").split())[:n]
    return out


def _save(cid: int, aid: int, change: dict) -> dict:
    me = dis._me()
    d = card(cid, aid) or {"course_id": cid, "assignment_id": aid}
    d.pop("id", None)
    d.update(change, by_id=me["id"], by=me["name"], at=_now())
    _store().put(CARDS, _key(cid, aid), d)
    return d


def _assignment(client, cid: int, aid: int) -> dict:
    try:
        return client.get(f"/courses/{cid}/assignments/{aid}") or {}
    except CanvasPermissionError:
        return {}


# --- Next year's copy of a course ---------------------------------------------------------------

CARRIED = ("minutes", "stop_after", *LIMITS, "notes", "literal")   # not answers: those were for last year's class


def _same(name: str) -> str:
    return " ".join(str(name or "").lower().split())


def carry_over(client, target_id: int) -> int:
    """When a course was copied from last year's (course rollover, or Courses &
    rosters), give its assignments last year's cards, matched by assignment
    name, and the course's changed word meanings. Once per copy, and never over
    a card a teacher has already started. Returns how many cards came over."""
    from . import rollover

    store = _store()
    copy = store.get(rollover.COPIES, str(target_id)) or {}
    if copy.get("state") not in rollover.DONE or copy.get("wx_carried") or not copy.get("source_id"):
        return 0
    source_id = int(copy["source_id"])
    old = [c for c in store.query(CARDS, "course_id", "==", source_id) if has_content({k: c.get(k) for k in CARRIED})]
    names = {int(c.get("assignment_id") or 0): c.get("name", "") for c in old}
    if any(not n for n in names.values()):
        try:
            for a in client.get_all(f"/courses/{source_id}/assignments"):
                if str(a.get("id", "")).isdigit() and not names.get(int(a["id"]), "x"):
                    names[int(a["id"])] = a.get("name", "")
        except (CanvasError, CanvasPermissionError):
            pass
    try:
        targets = client.get_all(f"/courses/{target_id}/assignments")
    except (CanvasError, CanvasPermissionError):
        return 0      # try again next time
    by_name: dict[str, int] = {}
    for a in targets:
        if str(a.get("id", "")).isdigit():
            by_name.setdefault(_same(a.get("name")), int(a["id"]))
    have = {int(c.get("assignment_id") or 0) for c in store.query(CARDS, "course_id", "==", target_id)}
    came = 0
    for c in old:
        aid = by_name.get(_same(names.get(int(c.get("assignment_id") or 0), "")))
        if not aid or aid in have:
            continue
        doc = {k: c[k] for k in CARRIED if c.get(k) not in (None, "", [], {})}
        doc.update(course_id=target_id, assignment_id=aid, name=names.get(int(c["assignment_id"]), ""),
                   by=c.get("by", ""), by_id=c.get("by_id"), at=_now(), carried_from=f"{source_id}-{c['assignment_id']}")
        store.put(CARDS, _key(target_id, aid), doc)
        have.add(aid)
        came += 1
    for o in store.query(OVERRIDES, "course_id", "==", source_id):
        key = _key(target_id, str(o.get("word", "")).lower())
        if o.get("word") and not store.get(OVERRIDES, key):
            o = {k: v for k, v in o.items() if k != "id"}
            store.put(OVERRIDES, key, {**o, "course_id": target_id, "at": _now()})
    store.update(rollover.COPIES, str(target_id), lambda x: {**x, "wx_carried": True, "wx_cards": came})
    return came


# --- The assignment's page in Canvas -----------------------------------------------------------


def _students_with_support(client, cid: int) -> int:
    """How many of the class have a tag the school chose as needing clear,
    explicit directions (from the tags Student support last read)."""
    from .accommodation_tags import COLLECTION, HOLDERS

    chosen = set(ss.school().expected_tags)
    if not chosen:
        return 0
    try:
        holders = (_store().get(COLLECTION, HOLDERS) or {}).get("students") or {}
    except StoreError:
        return 0
    if not holders:
        return 0
    try:
        roster = dis._roster(client, cid)
    except (CanvasError, CanvasPermissionError):
        return 0
    return sum(1 for p in roster if chosen & set(holders.get(str(p["id"])) or []))


def _coming_up(client, cid: int, aid: int) -> list[dict]:
    try:
        found = client.get_all(f"/courses/{cid}/assignments", {"bucket": "upcoming", "order_by": "due_at"})
    except (CanvasError, CanvasPermissionError):
        return []
    cards = {int(d.get("assignment_id") or 0): d for d in _store().query(CARDS, "course_id", "==", cid)}
    out = []
    for a in found:
        if not a.get("published", True) or not str(a.get("id", "")).isdigit():
            continue
        c = cards.get(int(a["id"])) or {}
        state = "ready" if c.get("minutes") else ("no_time" if has_content(c) else "none")
        out.append({"id": int(a["id"]), "name": a.get("name", ""), "due_at": a.get("due_at"), "state": state,
                    "this": int(a["id"]) == aid})
        if len(out) >= 8:
            break
    return out


@bp.route("/api/expected/<int:cid>/<int:aid>")
@dis._guard_any
def view(cid, aid):
    role = dis._role(cid, aid)
    if not role:
        raise Refusal(401, "Reload the assignment page in Canvas.")
    if role == "teacher":
        if not teachers_on():
            return jsonify({"show": False})
        client = dis._client()
        try:
            carry_over(client, cid)   # this course was just copied from last year's
        except StoreError:
            pass
    c = card(cid, aid)
    if role == "teacher":
        a = _assignment(client, cid, aid)
        text = plain_text(a.get("description") or "")
        words = word_matches(text, cid)
        if c and sorted(c.get("words") or []) != sorted(w["word"] for w in words):
            c = _save(cid, aid, {"words": [w["word"] for w in words], "name": a.get("name", c.get("name", ""))})
        edit = request.args.get("edit") == "1"
        out = {"show": True, "role": "teacher", "edit": edit, "card": shown(c), "words": words,
               "students_on": students_on(), "name": a.get("name", ""),
               "open_questions": sum(1 for q in _store().query(QUESTIONS, "assignment_id", "==", aid)
                                     if q.get("course_id") == cid and not q.get("answer"))}
        if edit:
            out["second_looks"] = second_looks(text, c)
            out["support_count"] = _students_with_support(client, cid)
            out["coming_up"] = _coming_up(client, cid, aid)
        return jsonify(out)
    # A student.
    if not students_on():
        return jsonify({"show": False})
    client = dis._client()
    a = _assignment(client, cid, aid)
    words = word_matches(plain_text(a.get("description") or ""), cid)
    me = dis._me()["id"]
    mine = [_question_for_student(q) for q in _store().query(QUESTIONS, "student_id", "==", me)
            if q.get("course_id") == cid and q.get("assignment_id") == aid]
    if not has_content(c) and not words and not mine:
        # Nothing to say yet, but the student can still ask.
        return jsonify({"show": True, "role": "student", "empty": True, "kinds": KINDS, "mine": []})
    return jsonify({"show": True, "role": "student", "card": shown(c), "words": words, "kinds": KINDS,
                    "mine": sorted(mine, key=lambda q: q["at"]), "teacher": c.get("by", "")})


@bp.route("/api/expected/<int:cid>/<int:aid>", methods=["POST"])
@dis._guard_any
def save(cid, aid):
    if not teachers_on():
        raise Refusal(404, "What's expected is switched off for teachers.")
    if dis._role(cid, aid) != "teacher":
        raise Refusal(403, "Only the course's teachers can change this.")
    body = request.get_json(silent=True) or {}
    d = _save(cid, aid, {**_clean_card(body), "name": str(body.get("name") or card(cid, aid).get("name") or "")[:200]})
    return jsonify({"card": shown(d)})


@bp.route("/api/expected/<int:cid>/<int:aid>/word", methods=["POST"])
@dis._guard_any
def word(cid, aid):
    """The teacher's answer to a second look: what they meant, or that they
    meant it literally."""
    if not teachers_on():
        raise Refusal(404, "What's expected is switched off for teachers.")
    if dis._role(cid, aid) != "teacher":
        raise Refusal(403, "Only the course's teachers can change this.")
    body = request.get_json(silent=True) or {}
    w = " ".join(str(body.get("word") or "").lower().split())[:60]
    if not w:
        raise Refusal(400, "Which word?")
    c = card(cid, aid)
    notes = dict(c.get("notes") or {})
    literal = [x for x in (c.get("literal") or []) if x != w]
    meaning = " ".join(str(body.get("meaning") or "").split())[:200]
    if body.get("literal"):
        notes.pop(w, None)
        literal.append(w)
    elif meaning:
        notes[w] = meaning
    else:
        notes.pop(w, None)
    d = _save(cid, aid, {"notes": notes, "literal": literal})
    return jsonify({"card": shown(d)})


@bp.route("/api/expected/<int:cid>/<int:aid>/meaning", methods=["POST"])
@dis._guard_any
def course_meaning(cid, aid):
    """A teacher changes what an instruction word means in their course
    (empty: back to the school's meaning)."""
    if not teachers_on():
        raise Refusal(404, "What's expected is switched off for teachers.")
    if dis._role(cid, aid) != "teacher":
        raise Refusal(403, "Only the course's teachers can change this.")
    body = request.get_json(silent=True) or {}
    w = str(body.get("word") or "")
    entry = next((g for g in glossary(cid) if g["word"].lower() == w.lower()), None)
    if not entry:
        raise Refusal(400, "That word isn't in the school's list.")
    meaning = " ".join(str(body.get("meaning") or "").split())[:300]
    key = _key(cid, entry["word"].lower())
    if not meaning or meaning == entry["school_meaning"]:
        try:
            _store().delete(OVERRIDES, key)
        except StoreError:
            pass
    else:
        me = dis._me()
        try:
            course = (dis._client().get(f"/courses/{cid}") or {}).get("name", "")
        except (CanvasError, CanvasPermissionError):
            course = ""
        _store().put(OVERRIDES, key, {"course_id": cid, "word": entry["word"], "meaning": meaning, "course": course[:200],
                                      "by_id": me["id"], "by": me["name"], "at": _now()})
    return jsonify({"words": [g for g in glossary(cid) if g["word"].lower() == entry["word"].lower()]})


# --- Questions --------------------------------------------------------------------------------


def _question_for_student(q: dict) -> dict:
    return {"id": q.get("id", ""), "kind": q.get("kind", ""), "label": KINDS.get(q.get("kind", ""), ""),
            "note": q.get("note", ""), "at": q.get("at", ""), "answer": q.get("answer", ""),
            "answered_by": q.get("answered_by", ""), "answered_at": q.get("answered_at", "")}


def _teachers(client, cid: int) -> list[dict]:
    try:
        people = client.get_all(f"/courses/{cid}/users", {"enrollment_type[]": ["teacher"]})
    except (CanvasError, CanvasPermissionError):
        return []
    return [{"id": int(p["id"]), "name": p.get("name", "")} for p in people if str(p.get("id", "")).isdigit()]


@bp.route("/api/expected/<int:cid>/<int:aid>/ask", methods=["POST"])
@dis._guard_any
def ask(cid, aid):
    if not students_on():
        raise Refusal(404, "What's expected is switched off.")
    if dis._role(cid, aid) != "student":
        raise Refusal(403, "Questions here are for the class's students.")
    body = request.get_json(silent=True) or {}
    kind = str(body.get("kind") or "")
    if kind not in KINDS:
        raise Refusal(400, "Choose what would help.")
    me = dis._me()
    open_now = [q for q in _store().query(QUESTIONS, "student_id", "==", me["id"])
                if q.get("assignment_id") == aid and q.get("course_id") == cid and not q.get("answer")]
    if len(open_now) >= MAX_OPEN_ASKS:
        raise Refusal(429, "Your teacher hasn't answered your last questions yet. Give them a little time.")
    client = dis._client()
    teachers = _teachers(client, cid)
    c = card(cid, aid)
    if not teachers and c.get("by_id"):
        teachers = [{"id": int(c["by_id"]), "name": c.get("by", "")}]
    a = _assignment(client, cid, aid)
    qid = uuid.uuid4().hex[:20]
    q = {"course_id": cid, "assignment_id": aid, "assignment": a.get("name") or c.get("name", ""),
         "student_id": me["id"], "student_name": me["name"], "kind": kind,
         "note": " ".join(str(body.get("note") or "").split())[:500], "at": _now(),
         "teacher_ids": [t["id"] for t in teachers], "teachers": [t["name"] for t in teachers]}
    _store().put(QUESTIONS, qid, q)
    return jsonify({"question": _question_for_student({**q, "id": qid}),
                    "to": ", ".join(t["name"] for t in teachers) or "your teacher"})


def _for_teacher(q: dict) -> dict:
    return {"id": q.get("id", ""), "course_id": q.get("course_id"), "assignment_id": q.get("assignment_id"),
            "assignment": q.get("assignment", ""), "student_id": q.get("student_id"), "student": q.get("student_name", ""),
            "kind": q.get("kind", ""), "label": KINDS.get(q.get("kind", ""), ""), "note": q.get("note", ""),
            "at": q.get("at", ""), "answer": q.get("answer", ""), "answered_by": q.get("answered_by", ""),
            "answered_at": q.get("answered_at", ""), "shared": bool(q.get("shared")), "messaged": bool(q.get("messaged")),
            "link": dis._canvas_link(int(q.get("course_id") or 0), int(q.get("assignment_id") or 0))}


def my_questions(me: int) -> list[dict]:
    try:
        return [{**q} for q in _store().query(QUESTIONS, "teacher_ids", "array-contains", me)]
    except StoreError:
        return []


@bp.route("/expected")
def page():
    from . import spa

    if not session.get("user") or session.get("student"):
        return render_template("message.html", title="Open Insights from Canvas",
                               message="Open Insights from the left-hand menu in Canvas."), 401
    return spa.page("expected", "Questions about assignments") or render_template(
        "message.html", title="Questions about assignments", message="Switch to the new look in Your settings to see this page.")


@bp.route("/api/expected/questions")
def questions():
    if not session.get("user") or session.get("student"):
        return jsonify({"error": "auth", "message": "Open Insights from Canvas first."}), 401
    me = ss.my_id()
    since = (datetime.now(timezone.utc) - timedelta(days=ANSWERED_DAYS)).isoformat()
    qs = [q for q in my_questions(me) if not q.get("answer") or (q.get("answered_at") or "") >= since]
    rows = sorted((_for_teacher(q) for q in qs), key=lambda q: q["at"], reverse=True)
    return jsonify({"on": teachers_on() or students_on(), "open": [q for q in rows if not q["answer"]],
                    "answered": [q for q in rows if q["answer"]]})


@bp.route("/api/expected/questions/<qid>/answer", methods=["POST"])
def answer(qid):
    from .desk import _csrf_ok
    from .notify import send

    if not session.get("user") or session.get("student"):
        return jsonify({"error": "auth", "message": "Open Insights from Canvas first."}), 401
    if not _csrf_ok():
        return jsonify({"error": "csrf", "message": "Reload the page and try again."}), 400
    q = _store().get(QUESTIONS, qid)
    me = dis._me()
    if not q or me["id"] not in (q.get("teacher_ids") or []):
        return jsonify({"error": "missing", "message": "That question isn't one of yours."}), 404
    body = request.get_json(silent=True) or {}
    text = str(body.get("answer") or "").strip()[:1500]
    if not text:
        return jsonify({"error": "empty", "message": "Write an answer first."}), 400
    q.pop("id", None)
    q.update(answer=text, answered_by=me["name"], answered_by_id=me["id"], answered_at=_now())
    cid, aid = int(q["course_id"]), int(q["assignment_id"])
    if body.get("share"):
        c = card(cid, aid)
        shared = [x for x in (c.get("answers") or []) if x.get("qid") != qid]
        shared.append({"qid": qid, "q": q.get("note") or KINDS.get(q.get("kind", ""), ""), "a": text, "at": _now()})
        c.pop("id", None)
        c.update(course_id=cid, assignment_id=aid, answers=shared[-MAX_SHARED:])
        c.setdefault("by", me["name"])
        c.setdefault("by_id", me["id"])
        _store().put(CARDS, _key(cid, aid), c)
        q["shared"] = True
    if body.get("message", True):
        try:
            asked = q.get("note") or KINDS.get(q.get("kind", ""), "")
            link = dis._canvas_link(cid, aid)
            q["messaged"] = bool(send(dis._client(), [str(q["student_id"])], f"Your question about {q.get('assignment') or 'an assignment'}"[:200],
                                      f"You asked: {asked}\n\n{text}\n\n{link}\n\n{me['name']}", course_id=cid))
        except Exception as e:   # the answer still stands on the card; say so
            current_app.logger.warning("expected answer message %s: %s", qid, e)
            q["messaged"] = False
    _store().put(QUESTIONS, qid, q)
    return jsonify({"question": _for_teacher({**q, "id": qid})})


def home_items() -> list[dict]:
    """Teachers: students' questions waiting for an answer."""
    if not any_on() or session.get("student"):
        return []
    me = ss.my_id()
    waiting = [q for q in my_questions(me) if not q.get("answer")]
    if not waiting:
        return []
    names = sorted({q.get("assignment") or "an assignment" for q in waiting})
    return [{"area": "expected", "kind": "teacher", "href": "/expected",
             "title": f"Answer {len(waiting)} question{'s' if len(waiting) != 1 else ''} about assignments",
             "detail": "; ".join(names[:3]) + (f" and {len(names) - 3} more" if len(names) > 3 else ""), "urgent": False}]


# --- For the Settings area -------------------------------------------------------------------


@bp.route("/api/expected/words")
def words_in_use():
    """How many cards use each word, and every course's changed meanings."""
    if not ss.can_edit("expected"):
        return jsonify({"error": "auth", "message": "Only the people named for What's expected see this."}), 403
    counts: dict[str, int] = {}
    try:
        for c in _store().all(CARDS):
            for w in c.get("words") or []:
                counts[w.lower()] = counts.get(w.lower(), 0) + 1
        changed = [{"word": d.get("word", ""), "meaning": d.get("meaning", ""), "course_id": d.get("course_id"),
                    "course": d.get("course", ""), "by": d.get("by", ""), "at": d.get("at", "")}
                   for d in _store().all(OVERRIDES)]
    except StoreError:
        changed = []
    from .accommodation_tags import catalog

    try:
        tags = catalog(_store()).get("tags") or []
    except StoreError:
        tags = []
    return jsonify({"counts": counts, "changed": sorted(changed, key=lambda d: (d["word"].lower(), d["course"])),
                    "tags": [{"key": t["key"], "label": t["label"], "students": t.get("students", 0)} for t in tags]})
