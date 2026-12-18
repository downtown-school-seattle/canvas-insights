"""Schedule changes (drop/add): asked for in Insights, made in Blackbaud.

A student asks to drop classes they're in (from their Canvas courses) and/or
add courses (from the school's course list, or typed). The teachers of each
class they'd drop approve their part, and so does their advisor (if they have
one, from Settings → advisors). Once every part is approved, it goes to the
registrar: the people on Settings → Requests → "Processes schedule changes",
who make the change in Blackbaud (Blackbaud stays the source of truth) and
mark it done here. Courses & rosters then picks it up in Canvas at its next
compare. A declined part, or the registrar, can turn it down; the student can
cancel until it's done.

Nothing here changes Canvas or Blackbaud. It's on once at least one
registrar is named.
"""

from __future__ import annotations

from flask import Blueprint, jsonify, request

from . import settings_store
from .desk import Refusal, _guard, _client, _iso, _is_admin, _me, _message, _now, _store, _tell_student, _text, my_courses

bp = Blueprint("changes", __name__)

CHANGES = "schedule_changes"
LIST = "change_processors"
MAX_ITEMS = 6


def registrar_ids() -> set[int]:
    return set(settings_store.editor_ids(LIST))


def is_registrar() -> bool:
    me = settings_store.my_id()
    return _is_admin() or (me > 0 and me in registrar_ids())


def turned_on() -> bool:
    return bool(registrar_ids())


def _status(doc: dict) -> str:
    if doc["status"] in ("done", "declined", "cancelled"):
        return doc["status"]
    parts = doc["approvals"].values()
    if any(p["status"] == "declined" for p in parts):
        return "declined"
    return "ready" if all(p["status"] == "approved" for p in parts) else "waiting"


def relation(doc: dict, me_id: int) -> set[str]:
    """How the signed-in person is part of a request: "student", "part:<key>"
    for each approval they can give, "registrar"."""
    out = set()
    if doc["student_id"] == me_id:
        out.add("student")
    for key, p in doc["approvals"].items():
        if me_id in p["ids"]:
            out.add("part:" + key)
    if is_registrar():
        out.add("registrar")
    return out


def summary(doc: dict, me_id: int | None = None) -> dict:
    keep = ("id", "student_id", "student_name", "drops", "adds", "reason", "note", "approvals", "status",
            "done_by", "done_at", "registrar_note", "created_at", "updated_at")
    out = {k: doc.get(k) for k in keep}
    if me_id is not None:
        out["relation"] = sorted(relation(doc, me_id))
    return out


def _catalog() -> list[dict]:
    try:
        from .planner import catalog, config

        return sorted(({"code": c["code"], "name": c["name"]} for c in catalog(config())), key=lambda c: c["name"].lower())
    except Exception:  # no planner set up: typed names only
        return []


@bp.route("/api/requests/changes/options")
@_guard
def options():
    if not turned_on():
        raise Refusal(404, "Schedule change requests aren't set up. An Insights admin names who processes them in Settings → Requests.")
    from .planner import advisor_of

    client = _client()
    adv = advisor_of(_me()["id"])
    return jsonify({"courses": [{"id": c["id"], "name": c["name"], "teachers": [t["name"] for t in c["teachers"]]}
                                for c in my_courses(client, "student")],
                    "catalog": _catalog(), "advisor": adv["name"] if adv else ""})


@bp.route("/api/requests/changes", methods=["POST"])
@_guard
def create():
    if not turned_on():
        raise Refusal(404, "Schedule change requests aren't set up.")
    from .planner import advisor_of

    body = request.get_json(silent=True) or {}
    client = _client()
    me = _me()
    mine = {c["id"]: c for c in my_courses(client, "student")}
    drop_ids = [int(x) for x in body.get("drops") or [] if str(x).isdigit()]
    if any(i not in mine for i in drop_ids):
        raise Refusal(400, "You can only drop classes you're in.")
    adds = []
    for a in body.get("adds") or []:
        name = _text((a or {}).get("name"), 120) if isinstance(a, dict) else _text(a, 120)
        if name and name.lower() not in {x["name"].lower() for x in adds}:
            adds.append({"name": name, "code": _text((a or {}).get("code"), 40) if isinstance(a, dict) else ""})
    if not drop_ids and not adds:
        raise Refusal(400, "Choose a class to drop or a course to add.")
    if len(drop_ids) > MAX_ITEMS or len(adds) > MAX_ITEMS:
        raise Refusal(400, f"Ask for up to {MAX_ITEMS} drops and {MAX_ITEMS} adds at once.")
    reason = _text(body.get("reason"))
    if not reason:
        raise Refusal(400, "Say why you'd like the change.")
    approvals = {}
    adv = advisor_of(me["id"])
    if adv:
        approvals["advisor"] = {"label": "Advisor", "ids": adv["ids"], "names": adv["name"], "status": "waiting"}
    drops = []
    for i in drop_ids:
        c = mine[i]
        ids = [t["id"] for t in c["teachers"]]
        drops.append({"course_id": i, "name": c["name"], "teacher_names": [t["name"] for t in c["teachers"]]})
        if ids:
            approvals[f"course:{i}"] = {"label": c["name"], "ids": ids, "names": ", ".join(t["name"] for t in c["teachers"]),
                                        "status": "waiting"}
    now = _iso(_now())
    doc = {"student_id": me["id"], "student_name": me["name"], "student_email": me.get("email", ""),
           "drops": drops, "adds": adds, "reason": reason, "note": _text(body.get("note")),
           "approvals": approvals, "status": "waiting", "created_at": now, "updated_at": now,
           "approver_ids": sorted({i for p in approvals.values() for i in p["ids"]})}
    doc["status"] = _status(doc)
    doc_id = _store().create(CHANGES, doc)
    what = _what(doc)
    from . import notify

    # A first ask: a school can leave these to the daily summary.
    for key, p in (approvals.items() if notify.first_right_away() else ()):
        role = "their advisor" if key == "advisor" else "their " + p["label"] + " teacher"
        _message(client, p["ids"], f"Schedule change: {me['name']}",
                 f"{me['name']} asked to {what}. As {role}, approve or decline in Requests in Canvas.\n\nWhy: {reason}",
                 drops[0]["course_id"] if drops else None)
    if doc["status"] == "ready":
        _tell_registrar(client, doc)
    return jsonify({"id": doc_id, "status": doc["status"]}), 201


def _what(doc: dict) -> str:
    bits = []
    if doc["drops"]:
        bits.append("drop " + ", ".join(d["name"] for d in doc["drops"]))
    if doc["adds"]:
        bits.append("add " + ", ".join(a["name"] for a in doc["adds"]))
    return " and ".join(bits)


def _tell_registrar(client, doc: dict) -> None:
    _message(client, sorted(registrar_ids()), f"Schedule change ready: {doc['student_name']}",
             f"Every approval is in: {doc['student_name']} asked to {_what(doc)}. Make the change in Blackbaud, then "
             "mark it done in Requests in Canvas.", doc["drops"][0]["course_id"] if doc["drops"] else None)


def _load(doc_id: str) -> tuple[dict, set[str]]:
    doc = _store().get(CHANGES, doc_id)
    if doc is None:
        raise Refusal(404, "That request isn't there any more.")
    rel = relation(doc, _me()["id"])
    if not rel:
        raise Refusal(403, "That request isn't yours to see.")
    return doc, rel


@bp.route("/api/requests/changes/<doc_id>")
@_guard
def detail(doc_id: str):
    doc, _ = _load(doc_id)
    return jsonify(summary(doc, _me()["id"]))


@bp.route("/api/requests/changes/<doc_id>/decision", methods=["POST"])
@_guard
def decide(doc_id: str):
    body = request.get_json(silent=True) or {}
    part, decision, note = str(body.get("part") or ""), body.get("decision"), _text(body.get("note"))
    doc, rel = _load(doc_id)
    if "part:" + part not in rel:
        raise Refusal(403, "That approval isn't yours to give.")
    if decision not in ("approve", "decline"):
        raise Refusal(400, "Approve or decline.")
    if decision == "decline" and not note:
        raise Refusal(400, "Say why, so the student knows what to do next.")
    if _status(doc) not in ("waiting", "ready"):
        raise Refusal(409, "This request is already " + _status(doc) + ".")
    me, now = _me(), _iso(_now())

    def change(d):
        d["approvals"][part].update(status="approved" if decision == "approve" else "declined",
                                    by=me["name"], at=now, note=note)
        d["status"] = _status(d)
        d["updated_at"] = now

    doc = _store().update(CHANGES, doc_id, change)
    client = _client()
    p = doc["approvals"][part]
    verb = "approved" if decision == "approve" else "declined"
    _tell_student(client, doc["student_id"], "Your schedule change request",
             f"{me['name']} ({'advisor' if part == 'advisor' else p['label']}) {verb} your request to {_what(doc)}."
             + (f"\n\n{note}" if note else "")
             + ("\n\nEvery approval is in: the registrar will make the change." if doc["status"] == "ready" else ""), None)
    if doc["status"] == "ready":
        _tell_registrar(client, doc)
    return jsonify(summary(doc, me["id"]))


@bp.route("/api/requests/changes/<doc_id>/finish", methods=["POST"])
@_guard
def finish(doc_id: str):
    """The registrar: made in Blackbaud ("done"), or turned down ("declined")."""
    body = request.get_json(silent=True) or {}
    outcome, note = body.get("outcome"), _text(body.get("note"))
    doc, rel = _load(doc_id)
    if "registrar" not in rel:
        raise Refusal(403, "Only the people who process schedule changes can do that.")
    if outcome not in ("done", "declined"):
        raise Refusal(400, "Mark it done, or decline it.")
    if outcome == "declined" and not note:
        raise Refusal(400, "Say why, so the student knows.")
    if _status(doc) in ("done", "declined", "cancelled"):
        raise Refusal(409, "This request is already " + _status(doc) + ".")
    if outcome == "done" and _status(doc) != "ready" and not body.get("anyway"):
        raise Refusal(409, "Not every approval is in yet. Mark it done anyway only if it was settled another way.")
    me, now = _me(), _iso(_now())

    def change(d):
        d.update(status=outcome, done_by=me["name"], done_at=now, registrar_note=note, updated_at=now)

    doc = _store().update(CHANGES, doc_id, change)
    client = _client()
    text = (f"Your schedule change is done: {_what(doc)}. It's made in Blackbaud; Canvas follows within a few days."
            if outcome == "done" else f"Your request to {_what(doc)} was declined by {me['name']}.")
    _tell_student(client, doc["student_id"], "Your schedule change request", text + (f"\n\n{note}" if note else ""), None)
    approvers = sorted({i for p in doc["approvals"].values() for i in p["ids"]})
    if approvers and outcome == "done":
        _message(client, approvers, f"Schedule change done: {doc['student_name']}",
                 f"{doc['student_name']}'s change is made in Blackbaud: {_what(doc)}.", None)
    return jsonify(summary(doc, me["id"]))


@bp.route("/api/requests/changes/<doc_id>/cancel", methods=["POST"])
@_guard
def cancel(doc_id: str):
    doc, rel = _load(doc_id)
    if "student" not in rel:
        raise Refusal(403, "Only the student can cancel their request.")
    if _status(doc) in ("done", "declined", "cancelled"):
        raise Refusal(409, "This request is already " + _status(doc) + ".")
    now = _iso(_now())
    doc = _store().update(CHANGES, doc_id, lambda d: d.update(status="cancelled", updated_at=now))
    return jsonify(summary(doc, _me()["id"]))


def lists(me_id: int) -> dict:
    """For the Requests overview: the student's own, those waiting on this
    person's approval, and (for the registrar) every open one."""
    store = _store()
    mine = [summary(d, me_id) for d in store.query(CHANGES, "student_id", "==", me_id)]
    mine.sort(key=lambda d: d["created_at"], reverse=True)
    out = {"on": turned_on(), "mine": mine[:20]}
    approving = [summary(d, me_id) for d in store.query(CHANGES, "approver_ids", "array-contains", me_id)]
    out["approving"] = sorted([d for d in approving if d["status"] in ("waiting", "ready") or d["updated_at"] >= _recent()],
                              key=lambda d: d["created_at"], reverse=True)
    if is_registrar():
        every = [summary(d, me_id) for d in store.all(CHANGES)]
        out["registrar"] = sorted([d for d in every if d["status"] in ("waiting", "ready") or d["updated_at"] >= _recent()],
                                  key=lambda d: (d["status"] != "ready", d["created_at"]))
    return out


def _recent() -> str:
    from datetime import timedelta

    return _iso(_now() - timedelta(days=14))
