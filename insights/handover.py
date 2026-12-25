"""Hand over someone's work: when a colleague leaves or changes roles, move
what Insights has them down for to someone else, on one page.

Pick who it's from and who it goes to, and Insights lists everything tied to
the first person: advisees, the Settings areas and lists they're named on,
academic support plans they advise or were asked for input on, work
recovery plans and planned absences still waiting on their classes,
accommodated tests in their classes, letter requests, asks from the support
meeting, runbook duties, their open Docket tasks (only ones the person doing
this could change in Docket; the rest are just counted, see
docket/together.py), and their current Canvas courses. Each is ticked
(letter requests aren't: a letter is personal, so move one only if the
student agrees). Applying moves the ticked ones and keeps a record of what
each looked like before, so the whole handover can be undone.

Canvas courses are changed as the signed-in person (who needs a Canvas admin
role): the new person is added as a teacher in each section the old one
teaches, and, if chosen, the old person's enrollment is made inactive, which
keeps everything and can be switched back. Nothing is deleted.

For Insights admins and the people who handle Arrivals and exits.
"""

from __future__ import annotations

import copy
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

from flask import Blueprint, current_app, jsonify, request, session

from . import settings_store as ss
from .store import StoreError

bp = Blueprint("handover", __name__)

HANDOVERS = "handovers"
GROUPS = [("advisees", "Advisees"), ("lists", "Named in Settings"), ("eap", "Academic support plans"),
          ("recovery", "Work recovery plans"), ("absences", "Planned absences waiting on them"),
          ("bookings", "Accommodated tests in their classes"), ("asks", "Asks from the support meeting"),
          ("duties", "Runbook duties"), ("docket", "Docket tasks"), ("letters", "Letter requests"), ("courses", "Canvas courses they teach")]


def _store():
    return current_app.extensions["request_store"]


def _today() -> date:
    return datetime.now(ZoneInfo(ss.school().timezone)).date()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def can_use() -> bool:
    from .transitions import can_handle

    return can_handle()


def _swap(ids, old: int, new: int) -> list:
    out = []
    for i in ids or []:
        i = new if i == old else i
        if i not in out:
            out.append(i)
    return out


def _swap_people(people, old: int, new: dict) -> list[dict]:
    out = []
    for p in people or []:
        p = {"id": new["id"], "name": new["name"]} if isinstance(p, dict) and p.get("id") == old else p
        if not any(isinstance(q, dict) and q.get("id") == (p or {}).get("id") for q in out):
            out.append(p)
    return out


# --- What a person has -----------------------------------------------------------------------------


def gather(pid: int) -> list[dict]:
    """Everything tied to one person, as items to tick: {key, group, text, detail, ticked}."""
    store, today = _store(), _today().isoformat()
    items: list[dict] = []

    def add(group, key, text, detail="", ticked=True):
        items.append({"key": f"{group}:{key}", "group": group, "text": text, "detail": detail, "ticked": ticked})

    from .planner import advisees

    names = _student_names()
    for sid, people in advisees().items():
        if any(a["id"] == pid for a in people):
            add("advisees", sid, names.get(int(sid), "") or f"Student {sid}")
    for area, label in {**ss.AREAS, **ss.PEOPLE_LISTS}.items():
        if pid in ss.editor_ids(area):
            add("lists", area, label)
    for d in store.all("eap_cases"):
        if d.get("status") == "closed":
            continue
        if d.get("advisor_id") == pid:
            add("eap", f"{d['id']}|advisor", d.get("student_name", ""), "As advisor")
        for cid, v in (d.get("input") or {}).items():
            if pid in (v.get("teacher_ids") or []) and not v.get("text"):
                add("eap", f"{d['id']}|{cid}", d.get("student_name", ""), f"Input asked for on {v.get('name', '')}")
    for d in store.query("recovery_plans", "teacher_ids", "array-contains", pid):
        if d.get("status") == "closed":
            continue
        for cid, c in (d.get("courses") or {}).items():
            if pid in (c.get("teacher_ids") or []) and c.get("status") not in ("done", "filled"):
                add("recovery", f"{d['id']}|{cid}", d.get("student_name", ""), c.get("name", ""))
    for d in store.query("absences", "teacher_ids", "array-contains", pid):
        if d.get("status") == "cancelled" or (d.get("end") or "") < today:
            continue
        for cid, c in (d.get("courses") or {}).items():
            if pid in (c.get("teacher_ids") or []) and c.get("status") == "pending":
                add("absences", f"{d['id']}|{cid}", d.get("student_name", ""), f"{c.get('name', '')}, from {d.get('start', '')}")
    for d in store.query("bookings", "teacher_ids", "array-contains", pid):
        if d.get("status") in ("scheduled", "needs_time") and (d.get("date") or "") >= today:
            add("bookings", d["id"], d.get("student_name", ""), f"{d.get('course_name', '')}, {d.get('date', '')}")
    try:
        from .meetings import ASKS

        for a in store.query(ASKS, "to_id", "==", pid):
            if a.get("status") == "open":
                add("asks", a["id"], a.get("student_name", ""), a.get("text", "")[:120])
    except StoreError:
        pass
    from .runbook import DUTIES

    for d in store.all(DUTIES):
        if not d.get("archived") and any(o.get("id") == pid for o in d.get("owners") or []):
            add("duties", d["id"], d.get("title", ""))
    for t in _docket_tasks(pid)[0]:
        add("docket", t["key"], t["title"], ", ".join(x for x in (t["key"], t["project"], t["due"] and f"due {t['due']}") if x))
    for d in store.query("counsel_students", "rec_teacher_ids", "array-contains", pid):
        for r in d.get("recs") or []:
            if r.get("teacher_id") == pid and r.get("status") in ("requested", "accepted"):
                add("letters", f"{d['id']}|{r['id']}", d.get("name", ""), f"Letter {r.get('status')}", ticked=False)
    from .workload import COURSES

    for c in store.all(COURSES):
        if pid in (c.get("teacher_ids") or []):
            add("courses", str(c.get("course_id")), c.get("name", ""), c.get("code", ""))
    return items


def _docket_tasks(pid: int) -> tuple[list[dict], str]:
    from docket import together

    return together.their_tasks(pid)


def _student_names() -> dict[int, str]:
    from .profile import _everyone

    try:
        return {sid: p.get("name", "") for sid, p in _everyone().items()}
    except StoreError:
        return {}


# --- Moving each kind ------------------------------------------------------------------------------


def _edit(coll: str, doc_id: str, change, log: list) -> None:
    """Change one document, keeping a copy of it before, for undo."""
    doc = _store().get(coll, doc_id)
    if doc is None:
        raise LookupError("It's gone.")
    before = copy.deepcopy(doc)
    after = change(copy.deepcopy(doc))
    _store().put(coll, doc_id, after)
    changed = {k: before.get(k) for k in set(before) | set(after) if before.get(k) != after.get(k)}
    log.append({"coll": coll, "id": doc_id, "before": changed, "after": {k: after.get(k) for k in changed}})


def _person_email(pid: int) -> str:
    return ((_store().get("people", str(pid)) or {}).get("email") or "").lower()


def move(key: str, old: dict, new: dict, log: list, canvas: dict) -> str:
    group, _, ident = key.partition(":")
    o, n = old["id"], new["id"]
    if group == "advisees":
        from .planner import META

        def ch(d):
            m = d.get("map") or {}
            v = m.get(ident)
            m[ident] = _swap_people(v if isinstance(v, list) else [v], o, new)
            return {**d, "map": m}
        _edit(META, "advisees", ch, log)
        return "moved"
    if group == "lists":
        before = ss.editors(ident)
        ss.save_editors(ident, _swap_people(before, o, new), (session.get("user") or {}).get("name", ""))
        log.append({"editors": ident, "before": before})
        return "moved"
    if group == "eap":
        cid_, _, part = ident.partition("|")

        def ch(d):
            if part == "advisor":
                d["advisor_id"], d["advisor_name"] = n, new["name"]
            else:
                v = (d.get("input") or {}).get(part) or {}
                v["teacher_ids"] = _swap(v.get("teacher_ids"), o, n)
            d["teacher_ids"] = _swap(d.get("teacher_ids"), o, n)
            return d
        _edit("eap_cases", cid_, ch, log)
        return "moved"
    if group in ("recovery", "absences"):
        coll = "recovery_plans" if group == "recovery" else "absences"
        did, _, cid = ident.partition("|")

        def ch(d):
            c = (d.get("courses") or {}).get(cid) or {}
            c["teacher_ids"] = _swap(c.get("teacher_ids"), o, n)
            if "teachers" in c:
                c["teachers"] = _swap_people(c.get("teachers"), o, new)
            d["teacher_ids"] = sorted({t for cc in (d.get("courses") or {}).values() for t in cc.get("teacher_ids") or []})
            return d
        _edit(coll, did, ch, log)
        return "moved"
    if group == "bookings":
        def ch(d):
            ids = d.get("teacher_ids") or []
            names = d.get("teacher_names") or []
            emails = d.get("teacher_emails") or []
            if o in ids:
                i = ids.index(o)
                ids = list(ids)
                ids[i] = n
                if i < len(names):
                    names = list(names)
                    names[i] = new["name"]
            emails = [e for e in emails if e != _person_email(o)] + ([_person_email(n)] if _person_email(n) else [])
            return {**d, "teacher_ids": ids, "teacher_names": names, "teacher_emails": emails}
        _edit("bookings", ident, ch, log)
        return "moved"
    if group == "asks":
        from .meetings import ASKS

        _edit(ASKS, ident, lambda d: {**d, "to_id": n, "to_name": new["name"]}, log)
        return "moved"
    if group == "duties":
        from .runbook import DUTIES

        _edit(DUTIES, ident, lambda d: {**d, "owners": _swap_people(d.get("owners"), o, new)}, log)
        return "moved"
    if group == "letters":
        sid, _, rid = ident.partition("|")

        def ch(d):
            for r in d.get("recs") or []:
                if r.get("id") == rid and r.get("teacher_id") == o:
                    r["teacher_id"], r["teacher_name"] = n, new["name"]
            d["rec_teacher_ids"] = sorted({r["teacher_id"] for r in d.get("recs") or [] if r.get("status") != "withdrawn"})
            return d
        _edit("counsel_students", sid, ch, log)
        return "moved"
    if group == "docket":
        from docket import together

        log.append(together.move(ident, o, n))
        return "moved"
    if group == "courses":
        return _move_course(int(ident), old, new, log, canvas)
    raise LookupError("Unknown item.")


def _move_course(course_id: int, old: dict, new: dict, log: list, canvas: dict) -> str:
    from .desk import _client
    from .workload import COURSES

    client = _client()
    rows = [e for e in client.get_all(f"/courses/{course_id}/enrollments", {"state[]": ["active", "invited"], "per_page": 100})
            if e.get("type") == "TeacherEnrollment" and e.get("enrollment_state", "active") in ("active", "invited")]
    mine = [e for e in rows if e.get("user_id") == old["id"] and e.get("id")]
    theirs = {e.get("course_section_id") for e in rows if e.get("user_id") == new["id"]}
    if not mine:
        raise LookupError("They don't teach it in Canvas any more.")
    added, dropped = [], []
    for e in mine:
        sec = e.get("course_section_id")
        if sec and sec not in theirs:
            got = client.post(f"/sections/{sec}/enrollments", {"enrollment[user_id]": new["id"], "enrollment[type]": "TeacherEnrollment",
                                                               "enrollment[enrollment_state]": "active", "enrollment[notify]": "false"})
            added.append({"course_id": course_id, "enrollment_id": got.get("id")})
            theirs.add(sec)
        if canvas.get("inactivate"):
            client.delete(f"/courses/{course_id}/enrollments/{e['id']}", {"task": "inactivate"})
            dropped.append({"course_id": course_id, "enrollment_id": e["id"]})
    log.append({"canvas": {"added": added, "dropped": dropped}})
    try:  # Insights' own copy of who teaches it, until the next read of Canvas
        _edit(COURSES, str(course_id), lambda d: {**d, "teacher_ids": _swap(d.get("teacher_ids"), old["id"], new["id"])
                                                   if canvas.get("inactivate") else sorted(set(d.get("teacher_ids") or []) | {new["id"]}),
                                                   "teachers": _swap_people(d.get("teachers"), old["id"], new) if canvas.get("inactivate")
                                                   else [*(d.get("teachers") or []), {"id": new["id"], "name": new["name"]}]}, log)
    except LookupError:
        pass
    return "added" + (", the old enrollment made inactive" if dropped else "")


def _undo(log: list) -> list[str]:
    problems = []
    for entry in reversed(log):
        try:
            if "editors" in entry:
                ss.save_editors(entry["editors"], entry["before"], (session.get("user") or {}).get("name", ""))
            elif "docket" in entry:
                from docket import together

                problems += [p for p in [together.put_back(entry)] if p]
            elif "canvas" in entry:
                from .desk import _client

                client = _client()
                for a in entry["canvas"]["added"]:
                    if a.get("enrollment_id"):
                        client.delete(f"/courses/{a['course_id']}/enrollments/{a['enrollment_id']}", {"task": "inactivate"})
                for d in entry["canvas"]["dropped"]:
                    client.put(f"/courses/{d['course_id']}/enrollments/{d['enrollment_id']}/reactivate")
            else:
                # Only what the handover changed, and only where nobody has changed it since.
                cur = _store().get(entry["coll"], entry["id"])
                if cur is None:
                    continue
                later = [k for k in entry["before"] if cur.get(k) != entry["after"].get(k)]
                for k, v in entry["before"].items():
                    if k not in later:
                        cur[k] = v
                _store().put(entry["coll"], entry["id"], cur)
                if later:
                    problems.append(f"Changed since, so left as it is now: {entry['coll'].replace('_', ' ')} {entry['id']}")
        except Exception as e:  # noqa: BLE001 - undo as much as can be undone, and say what couldn't
            problems.append(str(e)[:200])
    return problems


# --- Routes ---------------------------------------------------------------------------------------


@bp.route("/handover")
def page():
    from flask import render_template

    from . import spa

    if not can_use():
        return render_template("message.html", title="Hand over work",
                               message="For Insights admins and the people who handle arrivals and exits."), 403
    return spa.page("handover", "Hand over work") or render_template(
        "message.html", title="Hand over work", message="This page needs Insights' new look, which isn't built on this copy."), 200


def _guard(write: bool = False):
    from .desk import _csrf_ok

    if not can_use():
        return jsonify({"error": "forbidden", "message": "For Insights admins and the people who handle arrivals and exits."}), 403
    if write and not _csrf_ok():
        return jsonify({"error": "csrf", "message": "Reload the page and try again."}), 400
    return None


@bp.route("/api/handover")
def overview():
    refused = _guard()
    if refused:
        return refused
    rows = sorted(_store().all(HANDOVERS), key=lambda d: d.get("at", ""), reverse=True)[:20]
    return jsonify({"groups": [{"key": k, "label": v} for k, v in GROUPS], "canvas_admin": ss.canvas_admin(),
                    "past": [{"id": d["id"], "at": d.get("at", ""), "by": d.get("by", ""), "from": d.get("from", {}).get("name", ""),
                              "to": d.get("to", {}).get("name", ""), "moved": len(d.get("done") or []), "undone": d.get("undone_at", ""),
                              "problems": d.get("problems") or []} for d in rows]})


@bp.route("/api/handover/preview")
def preview():
    refused = _guard()
    if refused:
        return refused
    pid = request.args.get("from", "")
    if not pid.isdigit():
        return jsonify({"error": "bad", "message": "Choose who it's from."}), 400
    try:
        return jsonify({"items": gather(int(pid)), "docket_note": _docket_tasks(int(pid))[1]})
    except StoreError:
        return jsonify({"error": "store", "message": "Couldn't read just now. Try again in a minute."}), 503


@bp.route("/api/handover/apply", methods=["POST"])
def apply():
    refused = _guard(write=True)
    if refused:
        return refused
    body = request.get_json(silent=True) or {}
    old, new = body.get("from") or {}, body.get("to") or {}
    if not (str(old.get("id", "")).isdigit() and str(new.get("id", "")).isdigit()):
        return jsonify({"error": "bad", "message": "Choose who it's from and who it goes to."}), 400
    old = {"id": int(old["id"]), "name": str(old.get("name") or "")[:120]}
    new = {"id": int(new["id"]), "name": str(new.get("name") or "")[:120]}
    if old["id"] == new["id"]:
        return jsonify({"error": "bad", "message": "Choose two different people."}), 400
    keys = [str(k) for k in body.get("keys") or []]
    known = {i["key"] for i in gather(old["id"])}
    if not keys or any(k not in known for k in keys):
        return jsonify({"error": "bad", "message": "Tick what to move (the list may have changed: look again)."}), 400
    if any(k.startswith("courses:") for k in keys) and not ss.canvas_admin():
        return jsonify({"error": "forbidden", "message": "Moving Canvas courses needs a Canvas admin role."}), 403
    canvas = {"inactivate": bool(body.get("inactivate"))}
    log: list = []
    done, failed = [], []
    from docket import together

    with together.bulk():
        for k in keys:
            try:
                done.append({"key": k, "result": move(k, old, new, log, canvas)})
            except Exception as e:  # noqa: BLE001 - one item failing never stops the rest
                current_app.logger.warning("handover %s: %s", k, e)
                failed.append({"key": k, "message": str(e)[:200] or "Couldn't move it."})
    together.send_email()
    # Someone handing over their work (leaving, or away) stops sharing a calendar of it.
    from . import feed

    try:
        links_off = feed.turn_off(user=str(old["id"]))
    except Exception as e:  # noqa: BLE001 - never stops the handover
        current_app.logger.warning("handover: calendar link: %s", e)
        links_off = 0
    me = session.get("user") or {}
    hid = _store().create(HANDOVERS, {"at": _now(), "by": me.get("name", ""), "from": old, "to": new, "done": done,
                                      "failed": failed, "log": log, "inactivate": canvas["inactivate"]})
    ss.record("admins", f"Handed over {len(done)} item{'s' if len(done) != 1 else ''} from {old['name']} to {new['name']}")
    return jsonify({"id": hid, "done": done, "failed": failed, "calendar_links_off": links_off})


@bp.route("/api/handover/<hid>/undo", methods=["POST"])
def undo(hid: str):
    refused = _guard(write=True)
    if refused:
        return refused
    doc = _store().get(HANDOVERS, hid)
    if not doc:
        return jsonify({"error": "missing", "message": "That handover isn't here."}), 404
    if doc.get("undone_at"):
        return jsonify({"error": "done", "message": "That handover was already undone."}), 409
    from docket import together

    with together.bulk():
        problems = _undo(doc.get("log") or [])
    together.send_email()
    me = session.get("user") or {}
    _store().put(HANDOVERS, hid, {**doc, "undone_at": _now(), "undone_by": me.get("name", ""), "problems": problems})
    return jsonify({"undone": True, "problems": problems})
