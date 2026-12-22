"""Recording planned absences in Blackbaud's attendance.

Off unless an Insights admin turns it on (Blackbaud → Setup, step 10): a
planned absence in Insights is for teachers to plan around, and families
still report absences to Blackbaud the usual way. While it's off, nobody can
reach these routes (rosters.can_record).

The one change Insights can make in Blackbaud (blackbaud.ALLOWED_WRITES). The
people who record attendance (Insights admins, the people who run Requests,
and those who can see every planned absence) see the planned absences and,
for each, choose **Record in Blackbaud**: Insights shows exactly what it
will send, and only on **Confirm** sends one attendance record covering the
absence's days, with the person's own Blackbaud sign-in (they need the
Attendance Manager role there). The absence then says who recorded it and
when, and can't be sent twice. Changing or removing a record afterwards is
done in Blackbaud.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from flask import Blueprint, current_app, jsonify, request

from . import blackbaud as bb
from . import rosters, settings_store, sis
from .rosters import Refusal, _guard

bp = Blueprint("attendance", __name__)

SHOWN_DAYS = 45   # absences that ended up to this many days ago are listed


def _store():
    return current_app.extensions["request_store"]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _approval(doc: dict) -> str:
    states = [c.get("status") for c in (doc.get("courses") or {}).values()]
    if states and all(s == "approved" for s in states):
        return "approved"
    if any(s == "changes" for s in states):
        return "changes"
    return "waiting"


def _row(doc: dict) -> dict:
    rec = doc.get("blackbaud") or {}
    return {"id": doc["id"], "student": doc.get("student_name", ""), "email": doc.get("student_email", ""),
            "start": doc.get("start"), "end": doc.get("end"), "reasons": doc.get("reasons") or [],
            "status": doc.get("status"), "approval": _approval(doc), "classes": len(doc.get("courses") or {}),
            "recorded": {k: rec.get(k) for k in ("at", "by", "excuse", "begin", "end")} if rec.get("at") else None,
            "recording": bool(doc.get("blackbaud_pending")),
            "changed_after": bool(rec.get("at") and (doc.get("status") == "cancelled"
                                  or rec.get("begin") != doc.get("start") or rec.get("end") != doc.get("end")))}


def _blackbaud_student(email: str) -> dict | None:
    """The student in Blackbaud, by school email, from this year's class
    rosters (read with the school's connection, cached)."""
    from .planner import year_of

    p = sis.provider()
    today = rosters._today()
    first = year_of(today)
    label = p.year_label(f"{first}-{str(first + 1)[-2:]}")
    for sec in p.academic_rosters(label, rosters.config()["levels"]):
        for s in sec["students"]:
            if s["email"] and s["email"] == (email or "").lower():
                return s
    return None


def _excuses() -> list[dict]:
    if not sis.supports("excuses"):
        return []
    try:
        return sis.provider().excuse_types()
    except bb.BlackbaudError:
        w = bb.my_writer()
        return bb.excuse_types(w) if w else []


@bp.route("/api/attendance")
@_guard("record")
def overview():
    from .desk import ABSENCES

    since = str(rosters._today() - timedelta(days=SHOWN_DAYS))
    rows = [_row(d) for d in _store().all(ABSENCES) if (d.get("end") or "") >= since
            and (d.get("status") != "cancelled" or (d.get("blackbaud") or {}).get("at"))]
    rows.sort(key=lambda r: (r["recorded"] is not None, r["start"] or ""))
    try:
        excuses = _excuses()
        problem = ""
    except sis.SisError as e:
        excuses, problem = [], e.message
    cfg = rosters.config()
    return jsonify({"absences": rows, "me": bb.my_signin(), "excuses": excuses, "problem": problem,
                    "excuse_type_id": cfg["excuse_type_id"], "excuse_comment": cfg["excuse_comment"]})


@bp.route("/api/attendance/<doc_id>", methods=["POST"])
@_guard("record")
def record(doc_id: str):
    """Without "confirm": exactly what would be sent. With it: send it."""
    from .desk import ABSENCES

    body = request.get_json(silent=True) or {}
    doc = _store().get(ABSENCES, doc_id)
    if not doc:
        raise Refusal(404, "That absence is gone.")
    if (doc.get("blackbaud") or {}).get("at"):
        raise Refusal(409, f"Already recorded in Blackbaud by {doc['blackbaud'].get('by', 'someone')}. "
                           "Change it in Blackbaud if it needs changing.")
    if doc.get("status") == "cancelled":
        raise Refusal(409, "This absence was cancelled, so there's nothing to record.")
    writer = bb.my_writer()
    if writer is None:
        raise Refusal(409, "Sign in to Blackbaud first (it's good for an hour).")
    cfg = rosters.config()
    excuse_id = int(body.get("excuse_type_id") or cfg["excuse_type_id"] or 0)
    excuses = {e["id"]: e for e in _excuses()}
    if excuse_id not in excuses:
        raise Refusal(400, "Choose the excuse to record it with.")
    student = _blackbaud_student(doc.get("student_email", ""))
    if not student:
        raise Refusal(404, f"Couldn't find {doc.get('student_name', 'the student')} in Blackbaud's class rosters "
                           f"by their email ({doc.get('student_email', '')}). Record this one in Blackbaud.")
    start, end = date.fromisoformat(doc["start"]), date.fromisoformat(doc["end"])
    comment = " ".join(x for x in (cfg["excuse_comment"], "· " + ", ".join(doc.get("reasons") or [])
                                   if doc.get("reasons") else "") if x)[:250]
    payload = {"student_user_id": student["id"], "begin_date": f"{start}T00:00:00", "end_date": f"{end}T00:00:00",
               "excuse_type_id": excuse_id, "excuse_comment": comment}
    preview = {"student": student["name"], "blackbaud_id": student["id"], "begin": str(start), "end": str(end),
               "days": (end - start).days + 1, "excuse": excuses[excuse_id]["name"], "comment": comment,
               "as": (bb.my_signin() or {}).get("name", "")}
    if not body.get("confirm"):
        return jsonify({"preview": preview})

    me = rosters._me()

    def claim(d):
        if (d.get("blackbaud") or {}).get("at") or d.get("blackbaud_pending"):
            raise Refusal(409, "Someone is recording this absence right now, or already has.")
        d["blackbaud_pending"] = {"by": me["name"], "at": _now()}
        return d

    _store().update(ABSENCES, doc_id, claim)
    try:
        writer.create("/v1/attendance", payload)
    except bb.BlackbaudError:
        _store().update(ABSENCES, doc_id, lambda d: {k: v for k, v in d.items() if k != "blackbaud_pending"})
        raise
    rec = {"at": _now(), "by": me["name"], "by_blackbaud": preview["as"], "excuse_type_id": excuse_id,
           "excuse": preview["excuse"], "begin": str(start), "end": str(end), "blackbaud_student": student["id"]}

    def done(d):
        d.pop("blackbaud_pending", None)
        d["blackbaud"] = rec
        return d

    doc = _store().update(ABSENCES, doc_id, done)
    settings_store.record("requests", f"Recorded a planned absence in Blackbaud ({doc.get('student_name', '')})")
    return jsonify({"absence": _row(doc)})
