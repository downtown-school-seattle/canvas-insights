"""Accommodations at the start of term: each teacher reads their students'
accommodations, class by class, and says so.

The people who keep Student support choose which Canvas differentiation tags
are accommodations (a school's tag list is often long) and start a round
("Fall 2026", read by a date). Each teacher then has, on Home and on the
Accommodations page, every class of theirs with a student holding one of
those tags, the students and their accommodations; they tick each class as
read. If a class's accommodations change afterwards (a student joins with
one, or gains one), that class asks to be read again.

Who holds which tag comes from the last read of Student support (the same
record the test-booking form uses); who's in each class comes from the Test
& project calendar's last read of Canvas. Nothing here calls Canvas, and
nothing is written to it. A teacher sees only their own classes; the
support team sees who has read what, and can remind those who haven't.
"""

from __future__ import annotations

import hashlib
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from flask import Blueprint, current_app, jsonify, request, session

from . import settings_store as ss
from .store import StoreError

bp = Blueprint("accommodations", __name__)

CONFIG = ("app_meta", "accommodations")
READS = "accommodation_reads"


def _store():
    return current_app.extensions["request_store"]


def _today() -> date:
    return datetime.now(ZoneInfo(ss.school().timezone)).date()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def manager() -> bool:
    return bool(session.get("user")) and not session.get("student") and (ss.is_admin() or ss.can_edit("support"))


def config() -> dict:
    return {"tags": [], "round": None, **(_store().get(*CONFIG) or {})}


def _tags() -> tuple[dict, dict[str, str], float | None]:
    from .accommodation_tags import CATALOG, COLLECTION, HOLDERS

    h = _store().get(COLLECTION, HOLDERS) or {}
    cat = _store().get(COLLECTION, CATALOG) or {}
    return h.get("students") or {}, {t["key"]: t.get("label", t["key"]) for t in cat.get("tags") or []}, h.get("read_at")


def _names() -> dict[int, str]:
    from .workload import _student_names

    out = {sid: v.get("name", "") for sid, v in _student_names().items()}
    try:
        for p in _store().all("people"):
            if p.get("student") and str(p.get("id", "")).isdigit():
                out.setdefault(int(p["id"]), p.get("name", ""))
    except StoreError:
        pass
    return out


def classes_for(teacher: int | None, cfg: dict | None = None) -> list[dict]:
    """Classes (of one teacher, or everyone's when None) with their accommodated students."""
    from .workload import COURSES

    cfg = cfg or config()
    chosen = set(cfg["tags"])
    if not chosen:
        return []
    holders, labels, _ = _tags()
    names = _names()
    out = []
    for c in _store().all(COURSES):
        if teacher is not None and teacher not in (c.get("teacher_ids") or []):
            continue
        rows = []
        for sid in c.get("students") or []:
            keys = sorted(set(holders.get(str(sid)) or []) & chosen)
            if keys:
                rows.append({"sid": sid, "name": names.get(sid, "") or f"Student {sid}", "tags": [labels.get(k, k) for k in keys],
                             "keys": keys})
        rows.sort(key=lambda r: r["name"].lower())
        sig = hashlib.sha256(repr([(r["sid"], r["keys"]) for r in rows]).encode()).hexdigest()[:16]
        out.append({"course_id": c.get("course_id"), "name": c.get("name", ""), "teacher_ids": c.get("teacher_ids") or [],
                    "teachers": c.get("teachers") or [], "students": rows, "sig": sig})
    return sorted(out, key=lambda c: c["name"].lower())


def _read_key(rid: str, teacher: int, course) -> str:
    return f"{rid}_{teacher}_{course}"


def _state(rid: str, teacher: int, c: dict) -> tuple[str, str]:
    if not c["students"]:
        return "none", ""
    got = _store().get(READS, _read_key(rid, teacher, c["course_id"]))
    if not got:
        return "unread", ""
    return ("read" if got.get("sig") == c["sig"] else "changed"), got.get("at", "")


def _mine(me: int, cfg: dict) -> list[dict]:
    r = cfg.get("round")
    if not r:
        return []
    out = []
    for c in classes_for(me, cfg):
        state, at = _state(r["id"], me, c)
        out.append({"course_id": c["course_id"], "name": c["name"], "students": c["students"], "sig": c["sig"],
                    "state": state, "read_at": at})
    return out


def _progress(cfg: dict) -> list[dict]:
    r = cfg.get("round")
    if not r:
        return []
    people: dict[int, dict] = {}
    try:
        known = {int(p["id"]): p.get("name", "") for p in _store().all("people") if str(p.get("id", "")).isdigit()}
    except StoreError:
        known = {}
    for c in classes_for(None, cfg):
        if not c["students"]:
            continue
        names = {int(t["id"]): t.get("name", "") for t in c["teachers"] if str(t.get("id", "")).isdigit()}
        for tid in c["teacher_ids"]:
            p = people.setdefault(int(tid), {"id": int(tid), "name": names.get(int(tid), "") or known.get(int(tid), "") or f"Teacher {tid}",
                                             "classes": []})
            state, at = _state(r["id"], int(tid), c)
            p["classes"].append({"name": c["name"], "state": state, "students": len(c["students"]), "read_at": at})
    rows = list(people.values())
    for p in rows:
        p["left"] = sum(1 for c in p["classes"] if c["state"] in ("unread", "changed"))
    return sorted(rows, key=lambda p: (-p["left"], p["name"].lower()))


@bp.route("/accommodations")
def page():
    from flask import render_template

    from . import spa

    if not (session.get("user") and session.get("desk")) or session.get("student"):
        return render_template("message.html", title="Open Insights from Canvas",
                               message="Open Insights from the left-hand menu in Canvas."), 401
    return spa.page("accommodations", "Accommodations") or render_template(
        "message.html", title="Accommodations", message="This page needs Insights' new look, which isn't built on this copy."), 200


@bp.route("/api/accommodations")
def overview():
    if not (session.get("user") and session.get("desk")) or session.get("student"):
        return jsonify({"error": "forbidden", "message": "Open Insights from Canvas first."}), 403
    try:
        cfg = config()
        me = ss.my_id()
        _, labels, read_at = _tags()
        out = {"round": cfg.get("round"), "classes": _mine(me, cfg), "manager": manager(),
               "tags_read_at": datetime.fromtimestamp(read_at, timezone.utc).isoformat() if read_at else ""}
        if manager():
            out["tags"] = [{"key": k, "label": v, "chosen": k in cfg["tags"]} for k, v in sorted(labels.items(), key=lambda kv: kv[1].lower())]
            out["progress"] = _progress(cfg)
        elif not out["classes"]:
            return jsonify({"error": "forbidden", "message": "There's nothing here for you yet."}), 403
        return jsonify(out)
    except StoreError:
        return jsonify({"error": "store", "message": "Couldn't read just now. Try again in a minute."}), 503


def _guard(manage: bool = False):
    from .desk import _csrf_ok

    if not (session.get("user") and session.get("desk")) or session.get("student"):
        return jsonify({"error": "forbidden", "message": "Open Insights from Canvas first."}), 403
    if not _csrf_ok():
        return jsonify({"error": "csrf", "message": "Reload the page and try again."}), 400
    if manage and not manager():
        return jsonify({"error": "forbidden", "message": "Only the people who keep Student support can do this."}), 403
    return None


@bp.route("/api/accommodations/read", methods=["POST"])
def read():
    refused = _guard()
    if refused:
        return refused
    body = request.get_json(silent=True) or {}
    cfg = config()
    r = cfg.get("round")
    if not r:
        return jsonify({"error": "none", "message": "There's nothing to read right now."}), 409
    me = ss.my_id()
    c = next((x for x in classes_for(me, cfg) if str(x["course_id"]) == str(body.get("course_id"))), None)
    if c is None:
        return jsonify({"error": "missing", "message": "That isn't one of your classes."}), 404
    if body.get("sig") != c["sig"]:
        return jsonify({"error": "changed", "message": "This class's accommodations just changed. Read them again."}), 409
    _store().put(READS, _read_key(r["id"], me, c["course_id"]), {"round": r["id"], "teacher_id": me, "course_id": c["course_id"],
                                                                 "sig": c["sig"], "at": _now()})
    return jsonify({"classes": _mine(me, cfg)})


@bp.route("/api/accommodations/setup", methods=["POST"])
def setup():
    """Choose the tags; start a round (which tells the teachers) or end it."""
    refused = _guard(manage=True)
    if refused:
        return refused
    body = request.get_json(silent=True) or {}
    cfg = config()
    _, labels, _ = _tags()
    if "tags" in body:
        cfg["tags"] = sorted({str(t) for t in body.get("tags") or [] if str(t) in labels or str(t) in cfg["tags"]})
    told = 0
    if body.get("start"):
        if not cfg["tags"]:
            return jsonify({"error": "bad", "message": "Choose which tags are accommodations first."}), 400
        name = str(body.get("name") or "").strip()[:80]
        if not name:
            return jsonify({"error": "bad", "message": "Name the round, like Fall 2026."}), 400
        due = ""
        if body.get("due"):
            try:
                due = date.fromisoformat(str(body["due"])).isoformat()
            except ValueError:
                return jsonify({"error": "bad", "message": "That date isn't right."}), 400
        me = session.get("user") or {}
        cfg["round"] = {"id": hashlib.sha256(f"{name}{_now()}".encode()).hexdigest()[:10], "name": name, "due": due,
                        "started_at": _now(), "by": me.get("name", "")}
        _store().put(*CONFIG, cfg)
        told = _tell([p["id"] for p in _progress(cfg) if p["left"]], cfg["round"])
    elif body.get("end"):
        cfg["round"] = None
    _store().put(*CONFIG, cfg)
    return jsonify({"round": cfg.get("round"), "told": told, "progress": _progress(cfg),
                    "tags": [{"key": k, "label": v, "chosen": k in cfg["tags"]} for k, v in sorted(labels.items(), key=lambda kv: kv[1].lower())]})


@bp.route("/api/accommodations/remind", methods=["POST"])
def remind():
    refused = _guard(manage=True)
    if refused:
        return refused
    cfg = config()
    if not cfg.get("round"):
        return jsonify({"error": "none", "message": "Start a round first."}), 409
    ids = [p["id"] for p in _progress(cfg) if p["left"]]
    return jsonify({"told": _tell(ids, cfg["round"], again=True)})


def _tell(ids: list[int], r: dict, again: bool = False) -> int:
    from . import notify

    if not ids:
        return 0
    label = ss.school().menu_label or "Insights"
    subject = ("Reminder: " if again else "") + "Read your students' accommodations"
    body = (f"Before {r['name']} gets going, please read the accommodations of the students in your classes and tick "
            f"each class as read, on Accommodations in {label}." + (f" By {r['due']}." if r.get("due") else ""))
    try:
        from .desk import _client

        return len(notify.deliver(_client(), [(i, subject, body, None) for i in ids]))
    except Exception as e:  # noqa: BLE001 - it's on their Home either way
        current_app.logger.info("accommodations: couldn't tell teachers: %s", e)
        notify.log(ids, subject, body)
        return len(ids)


def home_items() -> list[dict]:
    if not (session.get("user") and session.get("desk")) or session.get("student"):
        return []
    cfg = config()
    r = cfg.get("round")
    if not r:
        return []
    left = [c for c in _mine(ss.my_id(), cfg) if c["state"] in ("unread", "changed")]
    if not left:
        return []
    changed = any(c["state"] == "changed" for c in left)
    soon = bool(r.get("due") and r["due"] <= (_today() + timedelta(days=2)).isoformat())
    return [{"area": "accommodations", "kind": "teacher", "href": "/accommodations",
             "title": "Read your students' accommodations" if not changed else "A class's accommodations changed",
             "detail": ", ".join(c["name"] for c in left[:3]) + (f" and {len(left) - 3} more" if len(left) > 3 else "")
                       + (f". By {r['due']}." if r.get("due") else "."),
             "due": r.get("due") or None, "urgent": soon or changed}]


def sees_page() -> bool:
    try:
        return manager() or bool(config().get("round") and any(c["students"] for c in classes_for(ss.my_id())))
    except StoreError:
        return False
