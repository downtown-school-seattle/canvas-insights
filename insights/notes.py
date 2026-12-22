"""Official notes from Blackbaud, read into the support meeting and students'
profiles. A read-only pilot: notes are written (and kudos sent to families)
in Blackbaud, as before.

The support team picks the Blackbaud advanced list that has the official
notes, Insights finds its columns (student, author, date, note type, subject,
text), and the team sorts Blackbaud's note types into academic concerns,
behavior, learning support and kudos. Medical notes are left out entirely:
never shown, never counted. Any other type can be left out too.

Note text is never stored: notes are read from Blackbaud when someone looks
(Blackbaud reads are cached for ten minutes). What Insights keeps is only
when each academic or behavioral concern was written and by whom, for the
last month, so the support meeting's agenda can add a student when two or
more teachers have raised concerns within two weeks.

Who sees which notes, in Insights:

* the student support team: all of them;
* the student's advisor: academic, behavior, learning support and kudos;
* the student's current teachers: academic, behavior and kudos.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from flask import Blueprint, current_app, jsonify, request, session

from . import settings_store as ss
from .store import StoreError

bp = Blueprint("notes", __name__)

CONFIG = ("app_meta", "official_notes")
COUNTS = ("app_meta", "official_notes_counts")
GROUPS = {"academic": "Academic concern", "behavioral": "Behavior", "learning": "Learning support", "kudos": "Kudos",
          "medical": "Medical (left out)", "ignore": "Left out"}
SHOWN = ("academic", "behavioral", "learning", "kudos")
CONCERNS = ("academic", "behavioral")
COLUMNS = {
    "email": ["studentemail", "email", "studentemailaddress"],
    "name": ["studentname", "student", "name"],
    "first": ["studentfirstname", "firstname", "first"],
    "last": ["studentlastname", "lastname", "last"],
    "author": ["author", "authorname", "from", "sender", "createdby", "enteredby", "faculty", "teacher"],
    "date": ["notedate", "date", "datecreated", "createddate", "entereddate", "sentdate"],
    "type": ["notetype", "type", "officialnotetype", "category", "notecategory"],
    "subject": ["subject", "title", "notesubject"],
    "text": ["note", "notetext", "text", "body", "comments", "comment", "description", "message"],
}
WINDOW_DAYS = 14        # concerns from different teachers within this many days put a student on the agenda
KEEP_DAYS = 31          # how long the dates of concerns are kept
REFRESH_HOURS = 3


def _store():
    return current_app.extensions["request_store"]


def _tz() -> ZoneInfo:
    return ZoneInfo(ss.school().timezone)


def _today() -> date:
    return datetime.now(_tz()).date()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def config() -> dict:
    return {"list_id": None, "name": "", "columns": {}, "groups": {}, **(_store().get(*CONFIG) or {})}


def on() -> bool:
    from . import blackbaud

    try:
        return bool(config().get("list_id")) and ss.feature_on("support") and blackbaud.on() and blackbaud.connection() is not None
    except StoreError:
        return False


def manager() -> bool:
    from .meetings import team

    return team()


def _key(name: str) -> str:
    return re.sub(r"[^a-z]", "", (name or "").lower())


def detect(names: list[str], chosen: dict | None = None) -> dict:
    """Which column holds what, from the column names (and any chosen by hand)."""
    chosen = chosen or {}
    keys = {n: _key(n) for n in names}
    out: dict[str, str] = {}
    for what, words in COLUMNS.items():
        if chosen.get(what) in names:
            out[what] = chosen[what]
            continue
        taken = set(out.values())
        exact = next((n for w in words for n in names if keys[n] == w and n not in taken), None)
        loose = None if exact else next((n for w in words for n in names if w in keys[n] and n not in taken
                                         and not (what in ("email", "name") and any(x in keys[n] for x in ("author", "teacher", "faculty", "parent")))), None)
        if exact or loose:
            out[what] = exact or loose
    return out


# Words that make a note type medical whatever Settings maps it to, so a
# mistaken mapping can never show a medical note.
MEDICAL_WORDS = ("medical", "medic", "health", "nurse", "medication", "diagnos", "allerg", "counsel", "therap", "psych", "wellness")


def always_medical(kind: str) -> bool:
    v = (kind or "").lower()
    return any(w in v for w in MEDICAL_WORDS)


def guess_group(value: str) -> str:
    v = (value or "").lower()
    for words, group in ((("medical", "health", "nurse", "medication"), "medical"), (("kudo", "praise", "commend", "shout"), "kudos"),
                         (("learning", "accommodat", "support plan", "lsp", "504", "iep"), "learning"),
                         (("behav", "conduct", "disciplin", "citizenship"), "behavioral"), (("academ", "concern", "progress"), "academic")):
        if any(w in v for w in words):
            return group
    return "ignore"


def _date(v) -> str:
    """Blackbaud lists give dates as 2026-12-14T10:30:00 or 12/14/2026 10:30 AM."""
    s = str(v or "").strip()
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        return m.group(0)
    m = re.match(r"(\d{1,2})/(\d{1,2})/(\d{4})", s)
    return f"{int(m.group(3)):04d}-{int(m.group(1)):02d}-{int(m.group(2)):02d}" if m else ""


def read() -> list[dict]:
    """Every note Insights may show, newest first: {sid, date, group, type, author, subject, text}.
    Medical and left-out types are dropped as they're read. Also brings the concerns' dates up to date."""
    from .records import _cell, _students, list_rows, match

    cfg = config()
    if not cfg["list_id"]:
        return []
    rows = list_rows(int(cfg["list_id"]))
    names = sorted({k for r in rows[:200] for k in r})
    cols = detect(names, cfg["columns"])
    if not (cols.get("email") or cols.get("name") or cols.get("last")):
        raise LookupError("The notes list needs the student's email (or name). Check its columns.")
    groups = cfg["groups"]
    by_student, _lost = match(rows, cols, _students())
    out = []
    for sid, rs in by_student.items():
        for r in rs:
            kind = _cell(r, cols, "type")
            group = "medical" if always_medical(kind) else groups.get(kind) or guess_group(kind)
            if group not in SHOWN:
                continue
            out.append({"sid": sid, "date": _date(_cell(r, cols, "date")), "group": group, "type": kind,
                        "author": _cell(r, cols, "author"), "subject": _cell(r, cols, "subject")[:300],
                        "text": _cell(r, cols, "text")[:6000]})
    out.sort(key=lambda n: n["date"], reverse=True)
    _keep_counts(out)
    return out


def _keep_counts(notes: list[dict]) -> None:
    since = (_today() - timedelta(days=KEEP_DAYS)).isoformat()
    counts: dict[str, list] = {}
    for n in notes:
        if n["group"] in CONCERNS and n["date"] >= since:
            counts.setdefault(str(n["sid"]), []).append([n["date"], n["group"], n["author"]])
    try:
        _store().put(*COUNTS, {"at": _now(), "students": counts})
    except StoreError:
        pass


def refresh_if_stale() -> None:
    """Before the agenda is gathered: read again when the kept dates are a few hours old."""
    if not on():
        return
    try:
        at = (_store().get(*COUNTS) or {}).get("at") or ""
        if at and (datetime.now(timezone.utc) - datetime.fromisoformat(at)).total_seconds() < REFRESH_HOURS * 3600:
            return
        read()
    except Exception as e:  # noqa: BLE001 - the agenda works without notes
        current_app.logger.info("official notes: %s", e)


def concerns_raised(on_day: date) -> dict[int, dict]:
    """Students with concerns from two or more teachers within two weeks: {sid: {"authors", "kinds"}}."""
    since = (on_day - timedelta(days=WINDOW_DAYS)).isoformat()
    out = {}
    for sid, rows in ((_store().get(*COUNTS) or {}).get("students") or {}).items():
        recent = [r for r in rows if r[0] >= since]
        authors = {r[2] for r in recent if r[2]}
        if len(authors) >= 2:
            out[int(sid)] = {"authors": sorted(authors), "kinds": sorted({GROUPS[r[1]].lower() for r in recent})}
    return out


# --- Who sees what ---------------------------------------------------------------------------------


def groups_for(sid: int) -> set[str]:
    if not session.get("user") or session.get("student"):
        return set()
    if manager():
        return set(SHOWN)
    me = ss.my_id()
    from .planner import advises

    if advises(me, sid):
        return {"academic", "behavioral", "learning", "kudos"}
    try:
        from .workload import COURSES

        if any(me in (c.get("teacher_ids") or []) and sid in (c.get("students") or []) for c in _store().all(COURSES)):
            return {"academic", "behavioral", "kudos"}
    except StoreError:
        pass
    return set()


def _view(n: dict) -> dict:
    return {**n, "label": GROUPS[n["group"]]}


# --- Routes ---------------------------------------------------------------------------------------


def _launched():
    if not (session.get("user") and session.get("desk")) or session.get("student"):
        return jsonify({"error": "forbidden", "message": "Open Insights from Canvas first."}), 403
    return None


@bp.route("/api/notes/student/<int:sid>")
def student(sid: int):
    refused = _launched()
    if refused:
        return refused
    # Not set up, or not this person's to see: an empty list, not an error (profiles ask every time).
    if not on():
        return jsonify({"notes": [], "on": False})
    allowed = groups_for(sid)
    if not allowed:
        return jsonify({"notes": [], "on": True, "allowed": False})
    try:
        notes = [_view(n) for n in read() if n["sid"] == sid and n["group"] in allowed]
    except Exception as e:  # noqa: BLE001 - Blackbaud said no
        current_app.logger.warning("official notes: %s", e)
        return jsonify({"error": "blackbaud", "message": "Couldn't read the notes from Blackbaud just now."}), 502
    return jsonify({"notes": notes, "groups": {k: GROUPS[k] for k in SHOWN if k in allowed}})


@bp.route("/api/notes/agenda")
def agenda():
    """Notes since a date for every student, for the support meeting (the team only)."""
    refused = _launched()
    if refused:
        return refused
    if not manager():
        return jsonify({"error": "forbidden", "message": "Only the student support team can do this."}), 403
    if not on():
        return jsonify({"notes": {}, "on": False})
    since = request.args.get("since") or (_today() - timedelta(days=WINDOW_DAYS)).isoformat()
    try:
        notes = read()
    except Exception as e:  # noqa: BLE001
        current_app.logger.warning("official notes: %s", e)
        return jsonify({"error": "blackbaud", "message": "Couldn't read the notes from Blackbaud just now."}), 502
    out: dict[str, list] = {}
    for n in notes:
        if n["date"] >= since[:10]:
            out.setdefault(str(n["sid"]), []).append(_view(n))
    return jsonify({"notes": out, "on": True, "since": since[:10]})


@bp.route("/api/notes/setup", methods=["GET", "POST"])
def setup():
    refused = _launched()
    if refused:
        return refused
    if not manager():
        return jsonify({"error": "forbidden", "message": "Only the student support team sets this up."}), 403
    from . import blackbaud
    from .desk import _csrf_ok

    if request.method == "POST":
        if not _csrf_ok():
            return jsonify({"error": "csrf", "message": "Reload the page and try again."}), 400
        body = request.get_json(silent=True) or {}
        cfg = config()
        if "list_id" in body:
            cfg["list_id"] = int(body["list_id"]) if str(body.get("list_id") or "").isdigit() else None
            cfg["name"] = str(body.get("name") or "")[:200]
        if "columns" in body:
            cfg["columns"] = {k: str(v) for k, v in (body.get("columns") or {}).items() if k in COLUMNS and v}
        if "groups" in body:
            cfg["groups"] = {str(k)[:200]: v for k, v in (body.get("groups") or {}).items() if v in GROUPS}
        _store().put(*CONFIG, {**cfg, "by": (session.get("user") or {}).get("name", ""), "at": _now()})
        return jsonify({"config": config()})
    ready = blackbaud.on() and blackbaud.connection() is not None
    out = {"config": config(), "ready": ready, "groups": GROUPS, "lists": []}
    if ready and request.args.get("lists"):
        from .records import lists_available

        try:
            out["lists"] = lists_available()
        except Exception as e:  # noqa: BLE001
            return jsonify({"error": "blackbaud", "message": f"Couldn't read Blackbaud's lists: {str(e)[:150]}"}), 502
    return jsonify(out)


@bp.route("/api/notes/setup/columns/<int:list_id>")
def columns(list_id: int):
    refused = _launched()
    if refused:
        return refused
    if not manager():
        return jsonify({"error": "forbidden", "message": "Only the student support team sets this up."}), 403
    from .records import _cell, list_rows

    try:
        rows = list_rows(list_id)[:2000]
    except Exception as e:  # noqa: BLE001
        return jsonify({"error": "blackbaud", "message": f"Couldn't read that list: {str(e)[:150]}"}), 502
    names = sorted({k for r in rows for k in r})
    found = detect(names, config()["columns"] if str(config().get("list_id")) == str(list_id) else {})
    kinds = sorted({_cell(r, found, "type") for r in rows}) if found.get("type") else []
    saved = config()["groups"]
    return jsonify({"columns": names, "found": found, "rows": len(rows),
                    "types": [{"value": k, "group": "medical" if always_medical(k) else saved.get(k) or guess_group(k),
                               "locked": always_medical(k)} for k in kinds][:80]})
