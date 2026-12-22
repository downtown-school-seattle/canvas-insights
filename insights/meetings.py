"""Support meetings: the student support team's weekly agenda, built for them.

The agenda gathers, from what Insights already keeps (nothing calls Canvas):

* attendance lines reached in the last week (Class attendance);
* academic support plans with a check-in due, and plans started since the
  last meeting;
* work recovery plans started since the last meeting;
* accommodations (differentiation tags) a student gained since the last
  meeting, from the last read of Student support;
* students two or more teachers raised concerns about in official notes in
  the last two weeks (notes.py), and the notes themselves beside each
  student;
* students a team member added by hand, with a note (from the page, or from
  a student's profile), and anyone not reached at the last meeting.

In the meeting, the team writes down what they decided for each student and
asks someone (a teacher, an advisor) to do something: the ask goes on that
person's Home and is sent to them like any notice, and they mark it done.
Closing the meeting keeps it, with its decisions and asks, and carries any
student not discussed to the next agenda.

The team is the people who keep Student support or Academic support (and
Insights admins). Meeting notes are only ever shown to the team; the person
asked sees their ask and the student's name.
"""

from __future__ import annotations

import secrets
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from flask import Blueprint, current_app, jsonify, request, session

from . import settings_store as ss
from .store import StoreError

bp = Blueprint("meetings", __name__)

MEETINGS = "support_meetings"
ASKS = "support_asks"
META = ("app_meta", "support_meetings")
MAX_TEXT = 4000
SOURCES = {"notes": "Official notes", "attendance": "Attendance", "eap": "Academic support", "recovery": "Work recovery", "tags": "Accommodations",
           "added": "Added", "carried": "From last time"}


def _store():
    return current_app.extensions["request_store"]


def _tz() -> ZoneInfo:
    return ZoneInfo(ss.school().timezone)


def _today() -> date:
    return datetime.now(_tz()).date()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _me() -> dict:
    u = session.get("user") or {}
    return {"id": ss.my_id(), "name": u.get("name", "")}


def team() -> bool:
    if not session.get("user") or session.get("student"):
        return False
    return ss.is_admin() or ss.can_edit("support") or ss.can_edit("eap")


def _text(v, n: int = MAX_TEXT) -> str:
    return str(v or "").strip()[:n]


def _meta() -> dict:
    return {"queue": [], "carry": [], "last_closed_at": "", "tags": {}, **(_store().get(*META) or {})}


def _names() -> dict[int, str]:
    from .profile import _everyone

    try:
        return {sid: p.get("name", "") for sid, p in _everyone().items()}
    except StoreError:
        return {}


# --- Gathering the agenda --------------------------------------------------------------------------


def _tags_now() -> tuple[dict, dict[str, str]]:
    from .accommodation_tags import CATALOG, COLLECTION, HOLDERS

    holders = (_store().get(COLLECTION, HOLDERS) or {}).get("students") or {}
    labels = {t["key"]: t.get("label", t["key"]) for t in (_store().get(COLLECTION, CATALOG) or {}).get("tags") or []}
    return holders, labels


def gather(on_day: date) -> list[dict]:
    """Every student the agenda should hold, with why. Newest reasons first."""
    m = _meta()
    since = m.get("last_closed_at") or ""
    names = _names()
    items: dict[int, dict] = {}

    def add(sid, name, source, text, ref=""):
        if not str(sid or "").isdigit():
            return
        sid = int(sid)
        it = items.setdefault(sid, {"sid": sid, "name": name or names.get(sid, "") or f"Student {sid}", "reasons": []})
        if not it["name"] and name:
            it["name"] = name
        reason = {"source": source, "text": text, "ref": ref}
        if reason not in it["reasons"]:
            it["reasons"].append(reason)

    if ss.feature_on("blackbaud"):
        from . import class_attendance as ca

        now = datetime.now(timezone.utc)
        for d in _store().all(ca.COLL):
            for c in ca.flagged_lines(d, now):
                add(d.get("student_id") or d.get("id"), d.get("name", ""), "attendance", ca.describe(c), "/attendance")
    if ss.feature_on("eap"):
        from .eap import CASES, KINDS

        for d in _store().all(CASES):
            if d.get("status") == "closed":
                continue
            if since and (d.get("opened_at") or "") > since:
                add(d.get("student_id"), d.get("student_name"), "eap", f"New plan: {KINDS.get(d.get('kind'), 'Academic support')}",
                    f"/eap#{d['id']}")
            if d.get("next_checkin") and d["next_checkin"] <= on_day.isoformat():
                add(d.get("student_id"), d.get("student_name"), "eap", f"Check-in due {d['next_checkin']}", f"/eap#{d['id']}")
    if ss.feature_on("recovery"):
        from .recovery import PLANS

        for d in _store().all(PLANS):
            if d.get("status") != "closed" and since and (d.get("created_at") or "") > since:
                add(d.get("student_id"), d.get("student_name"), "recovery", "New work recovery plan", f"/recovery#{d['id']}")
    try:
        from . import notes

        if notes.on():
            for sid, c in notes.concerns_raised(on_day).items():
                add(sid, "", "notes", f"Concerns from {len(c['authors'])} teachers in two weeks ({', '.join(c['kinds'])}): "
                    + ", ".join(c["authors"]), f"/students/{sid}")
    except StoreError:
        pass
    holders, labels = _tags_now()
    before = m.get("tags") or {}
    if before:  # only once a meeting has been closed, so the first agenda isn't every tag in the school
        for sid, keys in holders.items():
            new = sorted(set(keys) - set(before.get(sid) or []))
            if new:
                add(sid, "", "tags", "New accommodation" + ("s" if len(new) > 1 else "") + ": "
                    + ", ".join(labels.get(k, k) for k in new), f"/students#{sid}")
    for q in m.get("carry") or []:
        add(q.get("sid"), q.get("name"), "carried", "Not reached last time" + (f": {q['note']}" if q.get("note") else ""))
    for q in m.get("queue") or []:
        add(q.get("sid"), q.get("name"), "added", f"{q.get('by') or 'Someone'}: {q.get('note') or 'added to the agenda'}")
    return sorted(items.values(), key=lambda it: (-len(it["reasons"]), it["name"].lower()))


def _people_for(sid: int) -> list[dict]:
    """Quick choices for an ask: the student's advisor and teachers."""
    out: list[dict] = []
    try:
        from .planner import advisor_of

        for a in (advisor_of(sid) or {}).get("people") or []:
            if str(a.get("id") or "").isdigit():
                out.append({"id": int(a["id"]), "name": a.get("name", ""), "role": "Advisor"})
        from .workload import COURSES

        for c in _store().all(COURSES):
            if sid in (c.get("students") or []):
                for t in c.get("teachers") or []:
                    if t.get("id") and not any(o["id"] == int(t["id"]) for o in out):
                        out.append({"id": int(t["id"]), "name": t.get("name", ""), "role": c.get("name", "")})
    except (StoreError, ValueError, TypeError):
        pass
    return out[:8]


@bp.route("/meetings")
def page():
    from flask import render_template

    from . import spa

    if not (session.get("user") and session.get("desk")) or session.get("student"):
        return render_template("message.html", title="Open Insights from Canvas",
                               message="Open Insights from the left-hand menu in Canvas."), 401
    return spa.page("meetings", "Support meetings") or render_template(
        "message.html", title="Support meetings", message="This page needs Insights' new look, which isn't built on this copy."), 200


# --- Views -----------------------------------------------------------------------------------------


def _ask_view(a: dict, mine: bool) -> dict:
    return {"id": a["id"], "sid": a.get("sid"), "student": a.get("student_name", ""), "to": a.get("to_name", ""),
            "to_id": a.get("to_id"), "text": a.get("text", ""), "due": a.get("due", ""), "status": a.get("status", "open"),
            "done_note": a.get("done_note", ""), "done_at": a.get("done_at", ""), "by": a.get("created_by", ""),
            "meeting_date": a.get("meeting_date", ""), "mine": mine}


def _meeting_view(doc: dict) -> dict:
    asks = [_ask_view(a, False) for a in _store().query(ASKS, "meeting_id", "==", doc["id"])]
    items = []
    for it in doc.get("items") or []:
        items.append({**it, "asks": [a for a in asks if a["sid"] == it["sid"]], "people": _people_for(it["sid"])})
    return {"id": doc["id"], "date": doc.get("date", ""), "status": doc.get("status", "open"), "items": items,
            "since": _meta().get("last_closed_at", "")[:10],
            "started_by": doc.get("started_by", ""), "closed_by": doc.get("closed_by", ""), "closed_at": doc.get("closed_at", "")}


def _open_meeting() -> dict | None:
    got = [d for d in _store().query(MEETINGS, "status", "==", "open")]
    return sorted(got, key=lambda d: d.get("date", ""))[-1] if got else None


def _merge(items: list[dict], gathered: list[dict]) -> list[dict]:
    by = {it["sid"]: it for it in items}
    for g in gathered:
        it = by.get(g["sid"])
        if it is None:
            by[g["sid"]] = {**g, "decision": "", "discussed": False}
            continue
        for r in g["reasons"]:
            if r not in it["reasons"]:
                it["reasons"].append(r)
    return list(by.values())


@bp.route("/api/meetings")
def overview():
    if not (session.get("user") and session.get("desk")) or session.get("student"):
        return jsonify({"error": "forbidden", "message": "Open Insights from Canvas first."}), 403
    me = _me()
    try:
        mine = [_ask_view(a, True) for a in _store().query(ASKS, "to_id", "==", me["id"])]
        mine.sort(key=lambda a: (a["status"] != "open", a["due"] or "9999"))
        if not team():
            if not mine:
                return jsonify({"error": "forbidden", "message": "Support meetings are for the student support team."}), 403
            return jsonify({"team": False, "mine": mine})
        from . import notes

        notes.refresh_if_stale()
        open_ = _open_meeting()
        past = sorted((d for d in _store().query(MEETINGS, "status", "==", "closed")), key=lambda d: d.get("date", ""), reverse=True)
        asks = [_ask_view(a, a.get("to_id") == me["id"]) for a in _store().query(ASKS, "status", "==", "open")]
        out = {"team": True, "mine": mine, "asks": sorted(asks, key=lambda a: a["due"] or "9999"),
               "meeting": _meeting_view(open_) if open_ else None,
               "preview": None if open_ else gather(_today() + timedelta(days=7)),
               "past": [{"id": d["id"], "date": d.get("date", ""), "students": len(d.get("items") or []),
                         "discussed": sum(1 for it in d.get("items") or [] if it.get("discussed"))} for d in past[:20]],
               "today": _today().isoformat()}
        return jsonify(out)
    except StoreError:
        return jsonify({"error": "store", "message": "Couldn't read just now. Try again in a minute."}), 503


@bp.route("/api/meetings/<mid>")
def one(mid: str):
    if not team():
        return jsonify({"error": "forbidden", "message": "Support meetings are for the student support team."}), 403
    doc = _store().get(MEETINGS, mid)
    if not doc:
        return jsonify({"error": "missing", "message": "That meeting isn't here."}), 404
    return jsonify(_meeting_view({**doc, "id": mid}))


# --- Changes ---------------------------------------------------------------------------------------


def _guard(team_only: bool = True):
    from .desk import _csrf_ok

    if not (session.get("user") and session.get("desk")) or session.get("student"):
        return jsonify({"error": "forbidden", "message": "Open Insights from Canvas first."}), 403
    if not _csrf_ok():
        return jsonify({"error": "csrf", "message": "Reload the page and try again."}), 400
    if team_only and not team():
        return jsonify({"error": "forbidden", "message": "Only the student support team can do this."}), 403
    return None


def _body() -> dict:
    return request.get_json(silent=True) or {}


@bp.route("/api/meetings/start", methods=["POST"])
def start():
    refused = _guard()
    if refused:
        return refused
    if _open_meeting():
        return jsonify({"error": "open", "message": "A meeting is already open. Close it first."}), 409
    try:
        day = date.fromisoformat(str(_body().get("date") or _today().isoformat()))
    except ValueError:
        return jsonify({"error": "bad", "message": "Choose the meeting's date."}), 400
    from . import notes

    notes.refresh_if_stale()
    items = [{**g, "decision": "", "discussed": False} for g in gather(day)]
    doc = {"date": day.isoformat(), "status": "open", "items": items, "started_by": _me()["name"], "started_at": _now()}
    mid = _store().create(MEETINGS, doc)
    m = _meta()
    _store().put(*META, {**m, "queue": [], "carry": []})
    return jsonify(_meeting_view({**doc, "id": mid})), 201


@bp.route("/api/meetings/add", methods=["POST"])
def add_student():
    """Add a student to the open meeting, or to the next one if none is open."""
    refused = _guard()
    if refused:
        return refused
    b = _body()
    sid = b.get("sid")
    if not str(sid or "").isdigit():
        return jsonify({"error": "bad", "message": "Choose a student."}), 400
    sid = int(sid)
    name = _text(b.get("name"), 200) or _names().get(sid, "") or f"Student {sid}"
    note = _text(b.get("note"), 500)
    me = _me()
    open_ = _open_meeting()
    if open_:
        reason = {"source": "added", "text": f"{me['name']}: {note or 'added to the agenda'}", "ref": ""}
        items = _merge(open_.get("items") or [], [{"sid": sid, "name": name, "reasons": [reason]}])
        _store().put(MEETINGS, open_["id"], {**open_, "items": items})
        return jsonify({"added": "meeting", "date": open_.get("date", "")})
    m = _meta()
    queue = [q for q in m["queue"] if q.get("sid") != sid] + [{"sid": sid, "name": name, "note": note, "by": me["name"], "at": _now()}]
    _store().put(*META, {**m, "queue": queue})
    return jsonify({"added": "next"})


@bp.route("/api/meetings/<mid>/item", methods=["POST"])
def item(mid: str):
    refused = _guard()
    if refused:
        return refused
    doc = _store().get(MEETINGS, mid)
    if not doc or doc.get("status") != "open":
        return jsonify({"error": "closed", "message": "That meeting is closed."}), 409
    b = _body()
    sid = int(b["sid"]) if str(b.get("sid") or "").isdigit() else None
    items = doc.get("items") or []
    found = next((it for it in items if it["sid"] == sid), None)
    if found is None:
        return jsonify({"error": "missing", "message": "That student isn't on the agenda."}), 404
    if b.get("remove"):
        items = [it for it in items if it["sid"] != sid]
    else:
        if "decision" in b:
            found["decision"] = _text(b["decision"])
        if "discussed" in b:
            found["discussed"] = bool(b["discussed"])
    _store().put(MEETINGS, mid, {**doc, "items": items})
    return jsonify(_meeting_view({**doc, "items": items, "id": mid}))


@bp.route("/api/meetings/<mid>/gather", methods=["POST"])
def gather_again(mid: str):
    refused = _guard()
    if refused:
        return refused
    doc = _store().get(MEETINGS, mid)
    if not doc or doc.get("status") != "open":
        return jsonify({"error": "closed", "message": "That meeting is closed."}), 409
    items = _merge(doc.get("items") or [], gather(date.fromisoformat(doc["date"])))
    _store().put(MEETINGS, mid, {**doc, "items": items})
    return jsonify(_meeting_view({**doc, "items": items, "id": mid}))


@bp.route("/api/meetings/<mid>/ask", methods=["POST"])
def ask(mid: str):
    """Ask someone to do something about a student: it goes on their Home and they're told."""
    refused = _guard()
    if refused:
        return refused
    doc = _store().get(MEETINGS, mid)
    if not doc:
        return jsonify({"error": "missing", "message": "That meeting isn't here."}), 404
    b = _body()
    sid = int(b["sid"]) if str(b.get("sid") or "").isdigit() else None
    it = next((x for x in doc.get("items") or [] if x["sid"] == sid), None)
    to = b.get("to") or {}
    text = _text(b.get("text"), 1000)
    if it is None:
        return jsonify({"error": "missing", "message": "That student isn't on the agenda."}), 404
    if not str(to.get("id") or "").isdigit():
        return jsonify({"error": "bad", "message": "Choose who to ask."}), 400
    if not text:
        return jsonify({"error": "bad", "message": "Say what you're asking them to do."}), 400
    due = ""
    if b.get("due"):
        try:
            due = date.fromisoformat(str(b["due"])).isoformat()
        except ValueError:
            return jsonify({"error": "bad", "message": "That date isn't right."}), 400
    me = _me()
    a = {"meeting_id": mid, "meeting_date": doc.get("date", ""), "sid": sid, "student_name": it["name"],
         "to_id": int(to["id"]), "to_name": _text(to.get("name"), 200), "text": text, "due": due, "status": "open",
         "created_by": me["name"], "created_by_id": me["id"], "created_at": _now(), "token": secrets.token_hex(4)}
    aid = _store().create(ASKS, a)
    _tell(int(to["id"]), f"Asked of you: {it['name']}",
          f"{me['name']} asked, after the student support meeting: {text}" + (f"\n\nBy {due}." if due else ""))
    return jsonify(_meeting_view({**doc, "id": mid})), 201


def _tell(pid: int, subject: str, body: str) -> None:
    from . import notify

    try:
        from .desk import _client

        notify.to_staff(_client(), [pid], subject, body)
    except Exception as e:  # noqa: BLE001 - the ask is saved and on their Home either way
        current_app.logger.info("meetings: couldn't send the ask: %s", e)
        notify.log([pid], subject, body)


@bp.route("/api/meetings/asks/<aid>", methods=["POST"])
def ask_done(aid: str):
    refused = _guard(team_only=False)
    if refused:
        return refused
    a = _store().get(ASKS, aid)
    me = _me()
    if not a or not (a.get("to_id") == me["id"] or team()):
        return jsonify({"error": "missing", "message": "That ask isn't here."}), 404
    b = _body()
    done = bool(b.get("done", True))
    a = {**a, "status": "done" if done else "open", "done_note": _text(b.get("note"), 1000) if done else "",
         "done_at": _now() if done else "", "done_by": me["name"] if done else ""}
    _store().put(ASKS, aid, a)
    if done and a.get("created_by_id") and a["created_by_id"] != me["id"]:
        from . import notify

        notify.log([a["created_by_id"]], f"Done: {a.get('student_name', '')}",
                   f"{me['name']} did what the support meeting asked: {a.get('text', '')}"
                   + (f"\n\n{a['done_note']}" if a.get("done_note") else ""))
    return jsonify(_ask_view({**a, "id": aid}, a.get("to_id") == me["id"]))


@bp.route("/api/meetings/<mid>/close", methods=["POST"])
def close(mid: str):
    refused = _guard()
    if refused:
        return refused
    doc = _store().get(MEETINGS, mid)
    if not doc or doc.get("status") != "open":
        return jsonify({"error": "closed", "message": "That meeting is already closed."}), 409
    me = _me()
    left = [{"sid": it["sid"], "name": it["name"], "note": it.get("decision", "")} for it in doc.get("items") or [] if not it.get("discussed")]
    _store().put(MEETINGS, mid, {**doc, "status": "closed", "closed_by": me["name"], "closed_at": _now()})
    holders, _labels = _tags_now()
    m = _meta()
    _store().put(*META, {**m, "carry": left, "last_closed_at": _now(), "tags": holders})
    return jsonify({"closed": True, "carried": len(left)})


# --- Students and people to choose from ---------------------------------------------------------------


@bp.route("/api/meetings/students")
def students():
    if not team():
        return jsonify({"error": "forbidden", "message": "Only the student support team can do this."}), 403
    q = (request.args.get("q") or "").strip().lower()
    if len(q) < 2:
        return jsonify({"students": []})
    from .profile import _everyone

    found = [{"id": p["id"], "name": p.get("name", ""), "detail": f"Class of {p['class_of']}" if p.get("class_of") else ""}
             for p in _everyone().values() if q in (p.get("name") or "").lower()]
    return jsonify({"students": sorted(found, key=lambda p: p["name"].lower())[:15]})


@bp.route("/api/meetings/people")
def people():
    """Staff who've opened Insights, for asks beyond the student's own advisor and teachers."""
    if not team():
        return jsonify({"error": "forbidden", "message": "Only the student support team can do this."}), 403
    q = (request.args.get("q") or "").strip().lower()
    if len(q) < 2:
        return jsonify({"people": []})
    found = []
    for p in _store().all("people"):
        if p.get("student") or not str(p.get("id", "")).isdigit():
            continue
        if q in (p.get("name") or "").lower() or q in (p.get("email") or "").lower():
            found.append({"id": int(p["id"]), "name": p.get("name", ""), "detail": p.get("email", "")})
    return jsonify({"people": sorted(found, key=lambda p: p["name"].lower())[:15]})


# --- Home ----------------------------------------------------------------------------------------------


def home_items() -> list[dict]:
    if not (session.get("user") and session.get("desk")) or session.get("student"):
        return []
    me = _me()
    out = []
    soon = (_today() + timedelta(days=2)).isoformat()
    for a in _store().query(ASKS, "to_id", "==", me["id"]):
        if a.get("status") != "open":
            continue
        out.append({"area": "meetings", "kind": "ask", "href": f"/meetings#ask-{a['id']}",
                    "title": f"{a.get('student_name', 'A student')}: asked of you",
                    "detail": a.get("text", "")[:140] + (f" By {a['due']}." if a.get("due") else ""),
                    "due": a.get("due") or None, "urgent": bool(a.get("due") and a["due"] <= soon)})
    if team():
        open_ = _open_meeting()
        if open_:
            n = len(open_.get("items") or [])
            out.append({"area": "meetings", "kind": "team", "href": "/meetings",
                        "title": f"Support meeting, {open_.get('date', '')}: {n} student{'s' if n != 1 else ''}",
                        "detail": "Decisions and asks are kept as you go. Close it when you're done.", "urgent": False})
    return out
