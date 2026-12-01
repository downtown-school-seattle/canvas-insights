"""Former students: those who've graduated or left, and what Insights still
keeps about them. Insights admins download it and delete it for good.

Who counts, from the 4-year planner's last read of Canvas:
- Graduated: their class year has already graduated.
- No longer enrolled: in no active course while other students are. Between
  terms (summer), when nobody is in an active course, only graduates are
  listed, so nobody current is ever offered for deletion by accident.

Students Insights has never read from Canvas aren't listed: there's no way
to tell whether they're still here. Read every student from Canvas on the
4-year planner first.

Deleting removes, for each chosen part: the 4-year plan and courses
(planner_students), the student's Insights profile (people), advisee
entries, planned absences and test bookings, work recovery plans,
academic support plans, and college counseling records. Course evaluation
answers are anonymous and aren't tied to anyone, so they're untouched.
"""

from __future__ import annotations

from datetime import datetime, timezone

from flask import Blueprint, current_app, jsonify, request, session

from . import settings_store
from .store import StoreError

bp = Blueprint("cleanup", __name__)

PARTS = {"planner": "4-year plan", "requests": "Planned absences and test bookings", "recovery": "Work recovery plans",
         "eap": "Academic support plans", "counseling": "College counseling (questionnaires, college list, letters)"}


def _store():
    return current_app.extensions["request_store"]


def _refuse(status: int, message: str):
    return jsonify({"error": "refused", "message": message}), status


def _admin() -> bool:
    return bool(session.get("user") and session.get("desk")) and settings_store.is_admin()


def _records(sid: int) -> dict[str, list[tuple[str, str]]]:
    """(collection, id) of what Insights keeps about one student, by part."""
    store = _store()
    out: dict[str, list[tuple[str, str]]] = {k: [] for k in PARTS}
    if store.get("planner_students", str(sid)) is not None:
        out["planner"].append(("planner_students", str(sid)))
    for coll, part in (("absences", "requests"), ("bookings", "requests"), ("recovery_plans", "recovery"),
                       ("eap_cases", "eap")):
        for d in store.query(coll, "student_id", "==", sid):
            out[part].append((coll, d["id"]))
    if store.get("counsel_students", str(sid)) is not None:
        out["counseling"].append(("counsel_students", str(sid)))
    return out


def former() -> tuple[list[dict], dict]:
    from .planner import STUDENTS, _class_of, _today, advisees, config, is_current, year_of

    today = _today()
    docs = [d for d in _store().all(STUDENTS) if d.get("history") or d.get("records")]
    current = [d for d in docs if is_current(d, today)]
    in_session = bool(current)
    graduated_by = year_of(today)  # the class of this year's seniors is year_of + 1
    adv = advisees()
    cfg = config()
    out = []
    for d in docs:
        if is_current(d, today):
            continue
        cls = d.get("class_of") or _class_of(d.get("email", ""), cfg)
        if cls and int(cls) <= graduated_by:
            why = f"Graduated (class of {cls})"
        elif in_session:
            why = "Not in any active course"
        else:
            continue
        sid = int(d.get("student_id") or d["id"])
        ends = sorted(c.get("end") or c.get("course_end") or "" for c in d.get("history") or [])
        recs = _records(sid)
        out.append({"id": sid, "name": d.get("name", ""), "email": d.get("email", ""), "class_of": cls, "why": why,
                    "last_course_end": next((e for e in reversed(ends) if e), ""),
                    "holds": {k: len(v) for k, v in recs.items()}, "advisors": len(adv.get(str(sid)) or [])})
    # Graduates whose plan is already gone but whose counseling records were kept.
    seen = {r["id"] for r in out} | {int(d.get("student_id") or d["id"]) for d in docs}
    for c in _store().all("counsel_students"):
        sid = int(c.get("student_id") or c["id"])
        cls = c.get("class_of")
        if sid in seen or not cls or int(cls) > graduated_by:
            continue
        out.append({"id": sid, "name": c.get("name", ""), "email": c.get("email", ""), "class_of": cls,
                    "why": f"Graduated (class of {cls})", "last_course_end": "",
                    "holds": {k: len(v) for k, v in _records(sid).items()}, "advisors": len(adv.get(str(sid)) or [])})
    out.sort(key=lambda r: (r["class_of"] or 0, (r["name"] or "").lower()))
    read = max((d.get("fetched_at") or "" for d in docs), default="")
    return out, {"in_session": in_session, "current": len(current), "read_at": read}


@bp.route("/api/cleanup/former")
def list_former():
    if not _admin():
        return _refuse(403, "Only Insights admins clean up former students.")
    try:
        rows, info = former()
    except StoreError:
        return _refuse(503, "Couldn't read just now. Try again in a minute.")
    return jsonify({"students": rows, "parts": PARTS, **info})


def _chosen():
    body = request.get_json(silent=True) or {}
    ids = {int(i) for i in body.get("ids") or [] if str(i).isdigit()}
    allowed = {r["id"] for r in former()[0]}
    if not ids:
        raise ValueError("Choose at least one student.")
    if ids - allowed:
        raise ValueError("Only students who've graduated or left can be cleaned up. Read every student from Canvas "
                         "on the 4-year planner if someone is missing.")
    parts = [p for p in body.get("parts") or list(PARTS) if p in PARTS]
    return ids, parts, body


@bp.route("/api/cleanup/former/export", methods=["POST"])
def export_former():
    """Everything Insights keeps about the chosen students, as JSON, to keep
    somewhere before deleting."""
    from .desk import _csrf_ok

    if not _admin():
        return _refuse(403, "Only Insights admins clean up former students.")
    if not _csrf_ok():
        return _refuse(400, "Reload the page and try again.")
    try:
        ids, parts, _ = _chosen()
    except ValueError as e:
        return _refuse(400, str(e))
    store = _store()
    out = []
    for sid in sorted(ids):
        recs = _records(sid)
        person = store.get("people", str(sid))
        out.append({"student_id": sid, "profile": person,
                    **{p: [store.get(c, i) for c, i in recs[p]] for p in parts}})
    return jsonify({"exported_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "students": out})


@bp.route("/api/cleanup/former/delete", methods=["POST"])
def delete_former():
    from .desk import _csrf_ok
    from .planner import META, _save_advisees

    if not _admin():
        return _refuse(403, "Only Insights admins clean up former students.")
    if not _csrf_ok():
        return _refuse(400, "Reload the page and try again.")
    try:
        ids, parts, body = _chosen()
    except ValueError as e:
        return _refuse(400, str(e))
    if body.get("confirm") is not True:
        return _refuse(400, "Confirm to delete for good.")
    store = _store()
    deleted = 0
    try:
        for sid in ids:
            for p in parts:
                for coll, doc_id in _records(sid)[p]:
                    store.delete(coll, doc_id)
                    deleted += 1
            if "planner" in parts:
                store.delete("people", str(sid))
        if "planner" in parts and store.get(META, "advisees") is not None:
            _save_advisees({str(sid): None for sid in ids})
    except StoreError:
        return _refuse(503, f"Stopped partway ({deleted} records deleted). Try again to finish.")
    settings_store.record("admins", f"Deleted Insights records for {len(ids)} former student{'s' if len(ids) != 1 else ''}"
                                    f" ({', '.join(PARTS[p].split(' (')[0].lower() for p in parts)})")
    rows, info = former()
    return jsonify({"deleted": deleted, "students": rows, "parts": PARTS, **info})
