"""Arrivals and exits: one checklist per student who joins or leaves partway
through the year, for the registrar (or whoever handles it).

A student arriving mid-year touches every part of the school: Canvas
classes from Blackbaud, an advisor, accommodations, transfer credit on the
4-year plan, a work recovery plan for what they missed, and teachers who
need to know. A student leaving touches the same parts in reverse. This
puts them in one place, in order, and works out from what Insights already
knows which steps are done:

* **Classes** (arrivals): this student's changes in the newest Courses &
  rosters compare, made from here with the same Apply (as the person, with
  their Canvas sign-in). (Exits): their active Canvas enrollments, made
  inactive from here, never deleted, after the person has seen the list.
* **Advisor**, **4-year plan**, **work recovery**, **academic support**,
  **requests** and **schedule changes**: read from those parts of Insights,
  each linking to where it's done.
* Anything Insights can't see (accommodations, records sent) is ticked by
  hand.

Who: Insights admins, and the people named for "Arrivals and exits" on the
Settings page (often the registrar and the academic dean). Stored in
``transitions``: the student's Canvas ID and name, the date, notes, and
which steps were ticked by whom. Never grades.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from flask import Blueprint, current_app, jsonify, render_template, request, session

from . import settings_store as ss
from .canvas import CanvasAuthError, CanvasClient, CanvasError, CanvasPermissionError
from .oauth import clear_token, current_token
from .store import StoreError, new_id

bp = Blueprint("transitions", __name__)

CASES = "transitions"
LIST = "transitions"     # the people list on the Settings page
MAX_TEXT = 2000


class Refusal(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def _store():
    return current_app.extensions["request_store"]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _today() -> date:
    return datetime.now(ZoneInfo(ss.school().timezone)).date()


def _me() -> dict:
    u = session.get("user") or {}
    uid = str(u.get("canvas_user_id") or "")
    return {"id": int(uid) if uid.isdigit() else 0, "name": u.get("name", "")}


def _text(v, limit=MAX_TEXT) -> str:
    return str(v or "").replace("\r\n", "\n").strip()[:limit]


def can_handle() -> bool:
    if not (session.get("user") and session.get("desk")) or session.get("student"):
        return False
    me = _me()["id"]
    return ss.is_admin() or (me > 0 and me in ss.editor_ids(LIST))


def _client() -> CanvasClient:
    token = current_token()
    if token is None:
        raise CanvasAuthError("no token", 401)
    s = current_app.config["SETTINGS"]
    return CanvasClient(s.canvas_base_url, token, current_app.extensions["http"],
                        sleep=current_app.extensions.get("sleep") or __import__("time").sleep)


def _guard(fn):
    def wrapper(*args, **kwargs):
        from .desk import _csrf_ok

        if not (session.get("user") and session.get("desk")):
            return jsonify({"error": "forbidden", "message": "Open Insights from Canvas first."}), 403
        if request.method != "GET" and not _csrf_ok():
            return jsonify({"error": "csrf", "message": "Reload the page and try again."}), 400
        if not can_handle():
            return jsonify({"error": "forbidden", "message": "Arrivals and exits are for the people named for them on the Settings page."}), 403
        try:
            return fn(*args, **kwargs)
        except Refusal as e:
            return jsonify({"error": "refused", "message": e.message}), e.status
        except CanvasAuthError:
            clear_token()
            from flask import url_for

            return jsonify({"error": "reauth", "message": "Canvas needs you to sign in again.",
                            "reauth_url": url_for("oauth.start", next="transitions")}), 401
        except CanvasPermissionError as e:
            return jsonify({"error": "forbidden", "message": "Canvas didn't allow that. " + str(e)}), 403
        except CanvasError:
            return jsonify({"error": "canvas", "message": "Canvas didn't respond as expected. Try again in a minute."}), 502
        except StoreError as e:
            current_app.logger.error("transitions: %s", e)
            return jsonify({"error": "store", "message": "Couldn't save or read just now. Try again in a minute."}), 503

    wrapper.__name__ = fn.__name__
    return wrapper


# --- What the rest of Insights knows about a student ------------------------------


def _safe(fn, default):
    try:
        return fn()
    except Exception as e:  # noqa: BLE001 - one part failing never hides the rest
        current_app.logger.warning("transitions: %s", e)
        return default


def _advisor(sid: int) -> dict | None:
    from . import planner

    return planner.advisor_of(sid) if sid else None


def _plan(sid: int) -> dict | None:
    from . import planner

    return _store().get(planner.STUDENTS, str(sid)) if sid else None


def _recovery(sid: int) -> list[dict]:
    from .recovery import PLANS

    return [d for d in _store().query(PLANS, "student_id", "==", sid) if d.get("status") != "draft"] if sid else []


def _eap(sid: int) -> list[dict]:
    from .eap import CASES as EAP

    return _store().query(EAP, "student_id", "==", sid) if sid else []


def _requests(sid: int, today: date) -> dict:
    from .desk import ABSENCES, BOOKINGS

    if not sid:
        return {"absences": [], "bookings": []}
    ab = [d for d in _store().query(ABSENCES, "student_id", "==", sid)
          if d.get("status") not in ("cancelled", "withdrawn") and (d.get("end") or "") >= str(today)]
    bk = [d for d in _store().query(BOOKINGS, "student_id", "==", sid)
          if d.get("status") not in ("cancelled",) and (d.get("date") or "") >= str(today)]
    return {"absences": ab, "bookings": bk}


def _changes(sid: int) -> list[dict]:
    from .changes import CHANGES

    if not sid:
        return []
    return [d for d in _store().query(CHANGES, "student_id", "==", sid)
            if d.get("status") not in ("done", "declined", "cancelled")]


def roster_rows(sid: int, name: str) -> dict | None:
    """This student's changes in the newest Courses & rosters compare (and
    the changes they need first, like a new section), with what's been made."""
    from . import blackbaud, rosters

    if not (blackbaud.on() and rosters.can_run()):
        return None
    runs = _store().all(rosters.RUNS)
    if not runs:
        return {"run_id": "", "at": "", "rows": []}
    run = max(runs, key=lambda r: r.get("stamp", 0))
    rows = run.get("rows") or []
    lname = (name or "").strip().lower()
    mine = [r for r in rows if r["kind"] in ("enroll", "reactivate", "drop", "account")
            and ((sid and r.get("user_id") == sid) or (not r.get("user_id") and lname and (r.get("name") or "").strip().lower() == lname))]
    by_id = {r["id"]: r for r in rows}
    need: list[str] = []
    todo = [n for r in mine for n in r.get("needs") or []]
    while todo:
        n = todo.pop()
        if n in need or n not in by_id:
            continue
        need.append(n)
        todo += by_id[n].get("needs") or []
    applied = run.get("applied") or {}
    picked = [by_id[n] for n in need] + mine
    order = {k: i for i, k in enumerate(rosters.ORDER)}
    picked.sort(key=lambda r: order.get(r["kind"], 99))
    return {"run_id": run["id"], "at": run.get("at", ""), "by": run.get("by", ""), "year": run.get("year", ""),
            "undone": bool(run.get("undone_at")),
            "rows": [{"id": r["id"], "kind": r["kind"], "label": r["label"], "group": r.get("group", ""),
                      "default": r.get("default", True), "for_student": r in mine,
                      "result": applied.get(r["id"])} for r in picked]}


def _step(key, title, detail, state, href="", note="", manual=False, extra=None):
    return {"key": key, "title": title, "detail": detail, "state": state, "href": href, "note": note,
            "manual": manual, **(extra or {})}


def _planned(doc: dict) -> dict | None:
    from . import admits

    return admits.planned_advisory(str(doc["ravenna_id"]))


def _ravenna_row(doc: dict) -> dict | None:
    from . import admits

    rid = str(doc.get("ravenna_id"))
    return next((r for r in (_safe(lambda: _store().get(*admits.LAST), None) or {}).get("rows") or []
                 if str(r.get("ravenna_id")) == rid), None)


def _withdrawal_steps(doc: dict, first: str, ticked) -> list[dict]:
    """A student from Ravenna who withdrew after their joining began: what to undo, each step where Insights can see
    it. Their Blackbaud ID stays theirs; it's never given to anyone else."""
    from . import admits, lifecycle

    row = _ravenna_row(doc) or {}
    out = [_step("coming", "Withdrawn in Ravenna",
                 f"Ravenna stopped listing {first} as enrolling on {_md(str(doc['withdrew_at']))}. If that's a mistake, fix it in "
                 "Ravenna: the next check brings back their joining steps. Otherwise undo what was done below, then close the checklist.",
                 ticked("coming", "todo"), "/admits", manual=True)]
    hid = row.get("host_id") or ""
    if row.get("bb_id") or hid:
        out.append(_step("bb_record", "Blackbaud record",
                         f"Change {first}'s candidate status in Blackbaud (Insights doesn't change it)."
                         + (f" Their ID {hid} stays theirs and isn't given to anyone else." if hid else ""),
                         ticked("bb_record", "todo"), manual=True))
    else:
        out.append(_step("bb_record", "Blackbaud record", "They weren't in Blackbaud yet: nothing to change.", "done"))
    lc = _safe(lifecycle.config, {}) or {}
    if lc.get("google_on"):
        bb = str(row.get("bb_id") or "")
        person = next((d for d in _safe(lambda: _store().all(lifecycle.PEOPLE), []) if bb and str(d.get("bb_id")) == bb), None)
        plan = _safe(lambda: _store().get(*lifecycle.PLAN), None) or {}
        if not person:
            state, detail = "done", "No Google account was made."
        elif person.get("suspended_at"):
            state, detail = "done", f"{person['id']} is suspended."
        else:
            due = next((a.get("due") for a in plan.get("actions") or []
                        if a.get("email") == person["id"] and a.get("verb") == "suspend" and a.get("system") in ("google", "jumpcloud")), "")
            state, detail = "todo", (f"Account changes suspends {person['id']} after the grace days"
                                     + (f", on {_md(due)}." if due else "."))
        out.append(_step("google_off", "Google account", detail, ticked("google_off", state),
                         "/lifecycle" if ss.is_admin() else ""))
    canvas = _safe(lambda: _store().get(admits.CANVAS, str(doc["ravenna_id"])), None)
    if doc.get("student_id"):
        out.append(_step("classes", "Canvas enrollments",
                         f"Make {first}'s Canvas enrollments inactive. Nothing is deleted; their Canvas account stays "
                         "(delete it in Canvas if you want).", ticked("classes", "todo"), manual=True, extra={"canvas": True}))
    else:
        out.append(_step("classes", "Canvas enrollments",
                         "No Canvas account was made." if not canvas else "Their Canvas account isn't linked to this checklist.",
                         "done" if not canvas else ticked("classes", "todo"), manual=bool(canvas)))
    return out


def _joining_systems(doc: dict, first: str, ticked) -> list[dict]:
    """For a student from Ravenna: whether Blackbaud has them yet (New students from Ravenna's last check) and
    whether their Google account is made (Account changes). Both tick themselves; nothing here changes either."""
    from . import admits, lifecycle

    out = []
    rid = str(doc.get("ravenna_id"))
    row = next((r for r in (_safe(lambda: _store().get(*admits.LAST), None) or {}).get("rows") or []
                if str(r.get("ravenna_id")) == rid), None)
    bb_id = (row or {}).get("bb_id") or ""
    if row and row["status"] == "in_blackbaud":
        out.append(_step("in_blackbaud", "In Blackbaud", f"Blackbaud has {first} (ID {row['host_id']}).", "done", "/admits"))
    elif row and row["status"] == "check":
        out.append(_step("in_blackbaud", "In Blackbaud", f"Blackbaud has someone with {first}'s name but another ID "
                         f"({row.get('blackbaud') or 'none'}). Check it on New students from Ravenna.", ticked("in_blackbaud", "todo"),
                         "/admits", manual=True))
    else:
        out.append(_step("in_blackbaud", "In Blackbaud", f"Not in Blackbaud yet. Import {first} with the files on New students "
                         "from Ravenna; this ticks itself at the next check.", ticked("in_blackbaud", "todo"), "/admits"))
    cfg = _safe(lifecycle.config, {}) or {}
    if not cfg.get("google_on"):
        return out
    plan = _safe(lambda: _store().get(*lifecycle.PLAN), None) or {}
    mine = [a for a in plan.get("actions") or [] if bb_id and str(a.get("bb_id")) == bb_id
            and a.get("system") == "google" and a.get("verb") == "create"]
    seen = bb_id and any(str(d.get("bb_id")) == bb_id for d in _safe(lambda: _store().all(lifecycle.PEOPLE), []))
    href = "/lifecycle" if ss.is_admin() else ""
    if not cfg.get("create_students"):
        out.append(_step("google", "Google account", f"Make {first}'s Google account (Account changes doesn't make students').",
                         ticked("google", "todo"), href, manual=True))
        return out
    md = cfg.get("incoming_from") or ""
    if mine and mine[0].get("done"):
        state, detail = "done", f"Made: {mine[0]['email']}."
    elif mine:
        state, detail = "todo", f"Account changes has {mine[0]['email']} ready to make."
    elif seen and plan:
        state, detail = "done", "Account changes found their Google account."
    elif not (row and row["status"] == "in_blackbaud"):
        state, detail = "todo", "Account changes makes it once Blackbaud has them."
    elif md:
        state, detail = "todo", f"Account changes makes it from {_md(f'2000-{md}')}, while Blackbaud lists them as enrolled."
    else:
        state, detail = "todo", "Account changes makes it once Blackbaud lists them as a student."
    out.append(_step("google", "Google account", detail, ticked("google", state), href))
    c = _safe(lambda: _store().get(admits.CANVAS, rid), None)
    out.append(_step("canvas", "Canvas account", (f"{'Made' if c.get('made') else 'Found'} in Canvas." if c else
                     "Made on New students from Ravenna once their Google account is there (from "
                     f"{_md(f'2000-{md}')})." if md else "Made on New students from Ravenna once their Google account is there."),
                     "done" if c else ticked("canvas", "todo"), "/admits"))
    return out


def steps(doc: dict) -> list[dict]:
    """The checklist for one student, each step worked out where Insights can."""
    sid, name = int(doc.get("student_id") or 0), doc.get("student_name", "")
    ticks = doc.get("ticks") or {}
    today = _today()
    first = name.split(" ")[0] if name else "the student"

    def ticked(key, state):
        t = ticks.get(key)
        if t and t.get("done"):
            return "done"
        return state

    out = []
    advisor = _safe(lambda: _advisor(sid), None)
    plan = _safe(lambda: _plan(sid), None)
    recs = _safe(lambda: _recovery(sid), [])
    eaps = _safe(lambda: _eap(sid), [])
    reqs = _safe(lambda: _requests(sid, today), {"absences": [], "bookings": []})
    chg = _safe(lambda: _changes(sid), [])
    rows = _safe(lambda: roster_rows(sid, name), None)

    if doc["kind"] == "staff":
        out = _staff_steps(doc, ticked, today)
    elif doc["kind"] == "arrival" and doc.get("withdrew_at"):
        out = _withdrawal_steps(doc, first, ticked)
    elif doc["kind"] == "arrival":
        if doc.get("ravenna_id"):
            out += _joining_systems(doc, first, ticked)
        if rows is not None:
            mine = [r for r in rows["rows"] if r["for_student"]]
            made = [r for r in mine if (r.get("result") or {}).get("ok")]
            state = "done" if mine and len(made) == len(mine) else "todo"
            detail = (f"{len(mine)} change{'s' if len(mine) != 1 else ''} for {first} in the compare of {rows['at'][:10]}"
                      + (f", {len(made)} made" if made else "") + "." if mine
                      else ("No changes for them in the newest compare. Compare again once they're in Blackbaud's classes."
                            if rows["run_id"] else "No Courses & rosters compare yet. Compare once they're in Blackbaud's classes."))
            out.append(_step("classes", "Canvas classes from Blackbaud", detail, ticked("classes", state),
                             "/blackbaud#rosters", extra={"rosters": rows}))
        else:
            out.append(_step("classes", "Canvas classes", "Add them to their classes in Canvas (Courses & rosters does this once Blackbaud is connected).",
                             ticked("classes", "todo"), manual=True))
        planned = None if advisor or not doc.get("ravenna_id") else _safe(lambda: _planned(doc), None)
        if planned:
            out.append(_step("advisor", "An advisor", f"Placed in {planned['section']}"
                             + (f" with {' and '.join(planned['advisors'])}" if planned["advisors"] else "")
                             + " in the advisory planner.", "done", "/advisory"))
        else:
            out.append(_step("advisor", "An advisor",
                             f"{advisor['name']} is {first}'s advisor." if advisor else "No advisor yet. Place them in the advisory planner, read advisories from Blackbaud, or set one on Settings → 4-year planner.",
                             "done" if advisor else ticked("advisor", "todo"), "/advisory" if doc.get("ravenna_id") else "/settings#planner/advisees",
                             manual=not advisor))
        out.append(_step("accommodations", "Accommodations",
                         "If they have a learning plan, add their differentiation tags in Canvas so tests and Student support know.",
                         ticked("accommodations", "todo"), "/support", manual=True, extra={"optional": True}))
        credit = bool(plan and any(r.get("kind") == "transfer" for r in plan.get("records") or []))
        out.append(_step("plan", "4-year plan and transfer credit",
                         "Transfer credit is on their plan." if credit else "Record credit from their last school on their 4-year plan, so requirements add up.",
                         "done" if credit else ticked("plan", "todo"), f"/planner#student/{sid}" if sid else "/planner", manual=not credit))
        school = doc.get("from_school") or ""
        out.append(_step("records_in", f"Records from {school}" if school else "Records from their last school",
                         "Ask their last school for a transcript and records (attendance, any learning plan), and keep them "
                         "where your school keeps student records.", ticked("records_in", "todo"), manual=True))
        open_recs = [r for r in recs if r.get("status") != "closed"]
        if not doc.get("start_of_year"):     # someone starting with everyone else has nothing to catch up on
            out.append(_step("recovery", "Work recovery for what they missed",
                             f"A work recovery plan is {'open' if open_recs else 'closed'}." if recs else "Start a work recovery plan (Joining mid-year) if teachers need to agree what they catch up on.",
                             "done" if recs else ticked("recovery", "todo"), f"/recovery#plan/{recs[0]['id']}" if recs else "/recovery#new",
                             manual=not recs, extra={"optional": True}))
        out.append(_step("welcome", "Teachers and advisor know",
                         "Courses & rosters can message teachers about new courses; for a new student in an existing class, let teachers know.",
                         ticked("welcome", "todo"), manual=True))
    else:
        out.append(_step("classes", "Canvas enrollments made inactive",
                         f"Make {first}'s active enrollments inactive from the last day. Nothing is deleted; it can be switched back on in Canvas.",
                         ticked("classes", "todo"), extra={"canvas": True}))
        open_recs = [r for r in recs if r.get("status") not in ("closed",)]
        open_eaps = [e for e in eaps if e.get("status") != "closed"]
        out.append(_step("plans", "Open plans closed",
                         "No open work recovery or academic support plans." if not (open_recs or open_eaps)
                         else f"{len(open_recs)} work recovery and {len(open_eaps)} academic support plan(s) still open.",
                         "done" if not (open_recs or open_eaps) else ticked("plans", "todo"),
                         (f"/recovery#plan/{open_recs[0]['id']}" if open_recs else f"/eap#case/{open_eaps[0]['id']}") if (open_recs or open_eaps) else "",
                         extra={"links": [{"text": "Work recovery plan", "href": f"/recovery#plan/{r['id']}"} for r in open_recs]
                                + [{"text": "Academic support plan", "href": f"/eap#case/{e['id']}"} for e in open_eaps]}))
        waiting = len(reqs["absences"]) + len(reqs["bookings"]) + len(chg)
        out.append(_step("requests", "Upcoming requests cancelled",
                         "No upcoming absences, test bookings or schedule changes." if not waiting
                         else f"{len(reqs['absences'])} upcoming absence(s), {len(reqs['bookings'])} test booking(s) and {len(chg)} schedule change(s) still open: cancel them, so teachers aren't asked.",
                         "done" if not waiting else ticked("requests", "todo"), "/requests#all" if waiting else ""))
        out.append(_step("advisor", "Advisor and teachers know",
                         (f"Let {advisor['name']} (advisor) and their teachers know." if advisor else "Let their advisor and teachers know."),
                         ticked("advisor", "todo"), manual=True))
        out += _safe(lambda: _leaving_accounts(doc, first, ticked), [])
        grad = doc.get("reason") == "Graduated"
        out.append(_step("records", "Final transcript sent" if grad else "Records sent",
                         ("Their final transcript, to the college or wherever they've asked, from your student information system."
                          if grad else "Transcript and records to the new school, from your student information system.")
                         + " Insights keeps their 4-year plan and history; they move to Former students once they're in no active course."
                         + " Their Blackbaud ID stays theirs and is never given to anyone else.",
                         ticked("records", "todo"), "/settings/former", manual=True))
    for st in out:
        t = ticks.get(st["key"])
        if t:
            st["ticked_by"], st["ticked_at"] = t.get("by", ""), t.get("at", "")
    return out


def _leaving_accounts(doc: dict, first: str, ticked) -> list[dict]:
    """A leaver's accounts, as Account changes has them: their Google account (suspended, or an alumni unit for a
    while for a graduate), their Drive files, their door access. Each ticks itself as Account changes makes it."""
    from . import lifecycle
    from .planner import STUDENTS

    lc = lifecycle.config()
    if not (lc.get("google_on") or lc.get("unifi_on")):
        return []
    href = "/lifecycle" if ss.is_admin() else ""
    email = str((_store().get(STUDENTS, str(doc.get("student_id") or 0)) or {}).get("email") or "").lower()
    if not email:
        return [_step("accounts", "Accounts closed", f"Insights doesn't know {first}'s school email: check Account changes.",
                      ticked("accounts", "todo"), href, manual=True)]
    person = _store().get(lifecycle.PEOPLE, email) or {}
    plan = _store().get(*lifecycle.PLAN) or {}
    mine = [a for a in plan.get("actions") or [] if a.get("email") == email]
    pending = [a for a in mine if not a.get("done")]

    def due(a):
        return f" on {_md(a['due'])}" if a.get("due") else ""

    out = []
    if lc.get("google_on"):
        sus = next((a for a in pending if a["system"] == "google" and a["verb"] == "suspend"), None)
        move = next((a for a in mine if a["system"] == "google" and a["verb"] == "move" and a.get("auto") == "google_graduates"), None)
        if person.get("suspended_at"):
            state, detail = "done", f"{email} is suspended."
        elif move and move.get("done"):
            state, detail = "done", f"{email} is in {move['target']}" + (
                f" until {_md(sus['due'])}, then suspended." if sus and sus.get("due") else ", kept as an alumni account.")
        elif move or sus:
            a = move or sus
            state, detail = "todo", f"Account changes {'moves it to ' + a['target'] if a is move else 'suspends ' + email}{due(a)}."
        elif not person:
            state, detail = "done", "No Google account here."
        else:
            state, detail = "todo", f"Account changes suspends {email} after the grace days, once Blackbaud no longer lists {first}."
        out.append(_step("google_leave", "Google account", detail, ticked("google_leave", state), href))
        if lc.get("handover_to") and "student" in (lc.get("handover_kinds") or []):
            t = next((a for a in pending if a["verb"] == "transfer"), None)
            out.append(_step("drive_leave", "Drive files",
                             f"Handed to {person.get('transferred_to')}." if person.get("transferred_at") else
                             f"Account changes hands them to {lc['handover_to']}{due(t) if t else ' after the grace days'}.",
                             "done" if person.get("transferred_at") else ticked("drive_leave", "todo"), href))
        elif doc.get("reason") == "Graduated":
            out.append(_step("drive_leave", "Their files",
                             f"Remind {first} to download what they want to keep (Google Takeout) before their account is suspended.",
                             ticked("drive_leave", "todo"), manual=True, extra={"optional": True}))
    if lc.get("unifi_on") and "student" in (lc.get("unifi_kinds") or []):
        off = next((a for a in mine if a["system"] == "unifi" and a["verb"] == "deactivate"), None)
        out.append(_step("door_leave", "Door access",
                         "Turned off." if off and off.get("done") else
                         f"Account changes turns it off{due(off)}." if off else "Account changes turns it off after the grace days.",
                         "done" if off and off.get("done") else ticked("door_leave", "todo"), href))
    return out


def _graduating(day: date) -> tuple[int, list[dict]]:
    """The class graduating on a last day, and its students with no open exit checklist."""
    from .planner import STUDENTS

    start_month = ss.school().year_start_month
    year = day.year + (1 if day.month >= start_month else 0)
    open_exits = {d.get("student_id") for d in _store().all(CASES) if d.get("kind") == "exit" and d.get("status") != "closed"}
    from .planner import _class_of, config as planner_config

    cfg = planner_config()

    def class_of(d):        # kept on the record, or worked out from their email the way the 4-year planner does
        return d.get("class_of") or _class_of(d.get("email", ""), cfg)

    out = [{"id": int(d["student_id"]), "name": d.get("name", "")} for d in _store().all(STUDENTS)
           if str(class_of(d) or "") == str(year) and d.get("student_id") and int(d["student_id"]) not in open_exits]
    return year, sorted(out, key=lambda s: s["name"].split(" ")[-1].lower())


@bp.route("/api/transitions/graduates", methods=["GET", "POST"])
@_guard
def graduates():
    """The graduating class: everyone in it, then an exit checklist each (reason Graduated), after a yes."""
    body = (request.get_json(silent=True) or {}) if request.method == "POST" else request.args
    try:
        day = date.fromisoformat(str(body.get("date") or ""))
    except ValueError:
        raise Refusal(400, "Give their last day.")
    year, students = _graduating(day)
    if request.method == "GET":
        return jsonify({"year": year, "students": students})
    if body.get("confirm") is not True:
        raise Refusal(400, "Confirm first.")
    me = _me()
    for s in students:
        doc = {"kind": "exit", "student_id": s["id"], "student_name": s["name"], "date": str(day), "note": "",
               "reason": "Graduated", "grade": 12, "status": "open", "ticks": {}, "created_at": _now(),
               "created_by": me["name"], "created_by_id": me["id"]}
        doc["history"] = _log(doc, f"Started the exit checklist for the class of {year}")
        _store().create(CASES, doc)
    ss.record("transitions", f"Started exit checklists for {len(students)} graduating students (class of {year})")
    return jsonify({"year": year, "made": len(students)})


CHECKINS = (30, 60, 90)


def _staff_steps(doc: dict, ticked, today: date) -> list[dict]:
    """A new teacher or staff member: what Insights can see in Canvas, and the rest."""
    uid, name = int(doc.get("student_id") or 0), doc.get("student_name", "")
    first = name.split(" ")[0] if name else "them"
    mentor = doc.get("mentor") or {}
    out = [_step("account", "A Canvas account",
                 f"{first} is in Canvas." if uid else "Not in Canvas yet: your accounts process (or Courses & rosters, for teachers) makes it. Then start a new checklist with them chosen, or tick this.",
                 "done" if uid else ticked("account", "todo"), manual=not uid)]

    def teaching():
        client = _client()
        return [c for c in client.get_all(f"/users/{uid}/courses", {"enrollment_state": "active", "include[]": ["term"],
                                                                   "state[]": ["available", "unpublished"]})
                if any(e.get("type") in ("teacher", "ta", "designer") for e in c.get("enrollments") or [])]

    courses = _safe(teaching, None) if uid else None
    if courses is None:
        out.append(_step("courses", "Their Canvas courses", "Teachers get their courses from Courses & rosters once Blackbaud has them in sections. Insights couldn't check Canvas for them.",
                         ticked("courses", "todo"), "/blackbaud#rosters", manual=True))
    else:
        out.append(_step("courses", "Their Canvas courses",
                         (f"Teaching {len(courses)} course{'s' if len(courses) != 1 else ''} in Canvas: " + ", ".join(c.get("name", "") for c in courses[:5]) + ".")
                         if courses else "No courses in Canvas yet. Compare in Courses & rosters once Blackbaud has them in sections (or tick this for staff who don't teach).",
                         "done" if courses else ticked("courses", "todo"), "/blackbaud#rosters", manual=not courses))
    grants = _safe(lambda: [g for g in _store().query("course_access", "teacher_id", "==", uid) if g.get("status") == "active"], []) if uid else []
    out.append(_step("earlier", "Earlier courses to learn from",
                     f"Access to {len(grants)} earlier course{'s' if len(grants) != 1 else ''}." if grants else "Give them last year's courses for what they'll teach (Canvas tools), so they can look and copy.",
                     "done" if grants else ticked("earlier", "todo"), "/canvas#access", manual=not grants, extra={"optional": True}))
    setup = _safe(lambda: _store().query("course_setup", "teacher_ids", "array-contains", uid), []) if uid else []
    if setup:
        ready = [d for d in setup if d.get("total") and d.get("done", 0) >= d.get("total", 0)]
        out.append(_step("setup", "Their courses set up",
                         f"{len(ready)} of {len(setup)} course{'s' if len(setup) != 1 else ''} through the school's checklist (Setup, in each course).",
                         "done" if len(ready) == len(setup) else ticked("setup", "todo"), "/course-setup", manual=len(ready) != len(setup)))
    out.append(_step("mentor", "A mentor",
                     f"{mentor.get('name')} is {first}'s mentor; they're reminded before each check-in." if mentor.get("name") else "Choose a colleague to mentor them.",
                     "done" if mentor.get("name") else "todo", extra={"mentor": True}))
    out.append(_step("handbook", "Handbook and policies", "Faculty handbook, and anything they sign: acceptable use, safeguarding training, emergency procedures.",
                     ticked("handbook", "todo"), manual=True))
    out.append(_step("insights", "Insights and other tools", "Name them in any Insights lists their role needs (Settings), and walk them through Home.",
                     ticked("insights", "todo"), "/settings/access", manual=True, extra={"optional": True}))
    try:
        start = date.fromisoformat(doc.get("date") or "")
    except ValueError:
        start = today
    for days in CHECKINS:
        due = start + timedelta(days=days)
        state = ticked(f"check{days}", "later" if today < due - timedelta(days=7) else "todo")
        out.append(_step(f"check{days}", f"{days}-day check-in",
                         f"Around {due:%B} {due.day}: how it's going, with {mentor.get('name') or 'their mentor or supervisor'}.",
                         state, manual=True, extra={"due": str(due)}))
    return out


def _public(doc: dict, full: bool = False) -> dict:
    out = {k: doc.get(k) for k in ("id", "kind", "student_id", "student_name", "date", "note", "status", "mentor",
                                   "created_at", "created_by", "closed_at", "closed_by", "reason", "grade",
                                   "from_school", "withdrew_at", "start_of_year")}
    out["reasons"] = REASONS.get(doc.get("kind", ""), [])
    if full:
        out["steps"] = steps(doc)
        out["history"] = list(reversed(doc.get("history") or []))[:40]
    return out


def _log(doc: dict, what: str) -> list[dict]:
    h = list(doc.get("history") or [])
    h.append({"at": _now(), "by": _me()["name"], "what": what})
    return h[-200:]


# --- Pages and API ------------------------------------------------------------------


@bp.route("/transitions")
def page():
    if not (session.get("user") and session.get("desk")):
        return render_template("message.html", title="Open Insights from Canvas",
                               message="Open Insights from the left-hand menu in Canvas."), 401
    if not can_handle():
        return render_template("message.html", title="Arrivals and exits",
                               message="Arrivals and exits are for the people named for them on the Settings page."), 403
    from .desk import csrf_token

    from . import spa

    return spa.page("transitions", "Arrivals & exits") or render_template("transitions.html", school_name=ss.school().name, csrf=csrf_token())


@bp.route("/api/transitions")
@_guard
def list_cases():
    docs = _store().all(CASES)
    docs.sort(key=lambda d: (d.get("status") == "closed", d.get("date") or ""), reverse=False)
    out = []
    for d in docs:
        row = _public(d)
        if d.get("status") != "closed":
            st = steps(d)
            row["done"] = sum(1 for s in st if s["state"] == "done")
            row["of"] = len(st)
        out.append(row)
    return jsonify({"cases": out, "blackbaud": _safe(_bb_on, False), "reasons": REASONS})


def _bb_on() -> bool:
    from . import blackbaud, rosters

    return blackbaud.on() and rosters.can_run()


@bp.route("/api/transitions/students")
@_guard
def find_students():
    """Find a student by name: from the 4-year planner's list, people who've
    opened Insights, and Canvas."""
    q = _text(request.args.get("q"), 60).lower()
    if len(q) < 2:
        return jsonify({"students": []})
    found: dict[int, dict] = {}
    from .planner import STUDENTS

    for d in _store().all(STUDENTS):
        if q in (d.get("name") or "").lower() or q in (d.get("email") or "").lower():
            found[int(d["student_id"])] = {"id": int(d["student_id"]), "name": d.get("name", ""), "email": d.get("email", "")}
    for p in _store().all("people"):
        if p.get("student") and str(p.get("id", "")).isdigit() and (q in (p.get("name") or "").lower()):
            found.setdefault(int(p["id"]), {"id": int(p["id"]), "name": p.get("name", ""), "email": p.get("email", "")})
    account = (session.get("desk") or {}).get("account_id")
    if account and len(found) < 10:
        try:
            for u in _client().get(f"/accounts/{account}/users", {"search_term": q, "enrollment_type": "student", "per_page": 15}) or []:
                found.setdefault(int(u["id"]), {"id": int(u["id"]), "name": u.get("name", ""),
                                                "email": (u.get("login_id") or u.get("email") or "").lower()})
        except CanvasError:
            pass
    return jsonify({"students": sorted(found.values(), key=lambda p: p["name"].lower())[:15]})


# Why a student joins or leaves mid-year (optional), for Over the years.
REASONS = {"exit": ["Graduated", "Moving away", "Another school", "Cost", "Academic fit", "Social or emotional fit", "Health", "Other"],
           "arrival": ["Moving here", "From another school", "Academic fit", "Social or emotional fit", "Other"]}


def _grade_on(sid: int, day: date) -> int | None:
    """The student's grade on a day, from their class year (if Insights knows it)."""
    from .planner import STUDENTS

    try:
        cls = (_store().get(STUDENTS, str(sid)) or {}).get("class_of")
    except StoreError:
        cls = None
    if not cls:
        return None
    start_month = ss.school().year_start_month
    spring = day.year + (1 if day.month >= start_month else 0)
    g = 12 - (int(cls) - spring)
    return g if 6 <= g <= 12 else None


def _reason(kind: str, value) -> str:
    v = _text(value, 60)
    if v and v not in REASONS.get(kind, []):
        raise Refusal(400, "Choose one of the reasons.")
    return v


@bp.route("/api/transitions", methods=["POST"])
@_guard
def create():
    body = request.get_json(silent=True) or {}
    kind = body.get("kind")
    if kind not in ("arrival", "exit", "staff"):
        raise Refusal(400, "Choose arriving, leaving, or new staff.")
    name = _text(body.get("student_name"), 120)
    try:
        sid = int(body.get("student_id") or 0)
    except (TypeError, ValueError):
        sid = 0
    if not name:
        raise Refusal(400, "Choose the person." if kind == "staff" else "Choose the student.")
    if kind == "exit" and not sid:
        raise Refusal(400, "Choose the student from the list, so Insights can find their classes.")
    try:
        day = date.fromisoformat(str(body.get("date") or ""))
    except ValueError:
        raise Refusal(400, "Give the " + ("first day" if kind in ("arrival", "staff") else "last day") + ".")
    for d in _store().all(CASES):
        if d.get("status") != "closed" and d.get("kind") == kind and sid and d.get("student_id") == sid:
            raise Refusal(409, f"{name} already has an open {({'arrival': 'arrival', 'exit': 'exit'}).get(kind, 'onboarding')} checklist.")
    me = _me()
    doc = {"kind": kind, "student_id": sid, "student_name": name, "date": str(day), "note": _text(body.get("note")),
           "reason": _reason(kind, body.get("reason")), "grade": _grade_on(sid, day) if sid and kind != "staff" else None,
           "status": "open", "ticks": {}, "created_at": _now(), "created_by": me["name"], "created_by_id": me["id"]}
    doc["history"] = _log(doc, "Started the " + ({"arrival": "arrival", "exit": "exit"}).get(kind, "new staff") + " checklist")
    cid = _store().create(CASES, doc)
    return jsonify(_public({**doc, "id": cid}, full=True)), 201


def _case(cid: str) -> dict:
    doc = _store().get(CASES, cid)
    if not doc:
        raise Refusal(404, "That checklist is gone.")
    return doc


@bp.route("/api/transitions/years")
@_guard
def over_the_years():
    """Students joining and leaving mid-year, by school year, grade and reason (not staff)."""
    from .planner import year_label, year_of

    years: dict[int, dict] = {}
    for d in _store().all(CASES):
        if d.get("kind") not in ("arrival", "exit") or not d.get("date"):
            continue
        try:
            day = date.fromisoformat(d["date"])
        except ValueError:
            continue
        y = year_of(day)
        row = years.setdefault(y, {"year": year_label(y), "arrival": 0, "exit": 0, "grades": {}, "reasons": {"arrival": {}, "exit": {}}})
        row[d["kind"]] += 1
        g = d.get("grade") or (_grade_on(int(d.get("student_id") or 0), day) if d.get("student_id") else None)
        key = str(g) if g else "?"
        row["grades"].setdefault(key, {"arrival": 0, "exit": 0})[d["kind"]] += 1
        r = d.get("reason") or "Not given"
        row["reasons"][d["kind"]][r] = row["reasons"][d["kind"]].get(r, 0) + 1
    return jsonify({"years": [years[y] for y in sorted(years, reverse=True)], "reasons": REASONS})


@bp.route("/api/transitions/<cid>")
@_guard
def read(cid):
    return jsonify(_public(_case(cid), full=True))


@bp.route("/api/transitions/<cid>", methods=["POST"])
@_guard
def update(cid):
    """Tick a step by hand, change the date or notes, or close/reopen."""
    body = request.get_json(silent=True) or {}
    doc = _case(cid)
    me = _me()
    known = {s["key"] for s in steps(doc)}

    def change(d):
        d = dict(d)
        what = []
        if "tick" in body:
            key = str(body["tick"])
            if key not in known:
                raise Refusal(404, "No such step.")
            ticks = dict(d.get("ticks") or {})
            if body.get("done", True):
                ticks[key] = {"done": True, "by": me["name"], "at": _now(), "note": _text(body.get("note"), 300)}
                what.append(f"Ticked “{key}”")
            else:
                ticks.pop(key, None)
                what.append(f"Unticked “{key}”")
            d["ticks"] = ticks
        if "mentor" in body:
            m = body.get("mentor") or {}
            try:
                mid = int(m.get("id") or 0)
            except (TypeError, ValueError):
                mid = 0
            d["mentor"] = {"id": mid, "name": _text(m.get("name"), 120)} if m.get("name") else {}
            d["mentor_id"] = mid if m.get("name") else 0
            what.append(f"Mentor: {d['mentor'].get('name') or 'none'}")
        if "note" in body and "tick" not in body:
            d["note"] = _text(body.get("note"))
            what.append("Changed the notes")
        if "reason" in body:
            d["reason"] = _reason(d.get("kind", ""), body.get("reason"))
            what.append(f"Reason: {d['reason'] or 'none'}")
        if body.get("date"):
            try:
                d["date"] = str(date.fromisoformat(str(body["date"])))
            except ValueError:
                raise Refusal(400, "That isn't a date.")
            what.append("Changed the date")
        if body.get("status") in ("open", "closed"):
            d["status"] = body["status"]
            if body["status"] == "closed":
                d["closed_at"], d["closed_by"] = _now(), me["name"]
            what.append("Closed the checklist" if body["status"] == "closed" else "Reopened the checklist")
        if what:
            d["history"] = _log(d, "; ".join(what))
        return d

    doc = _store().update(CASES, cid, change)
    return jsonify(_public(doc, full=True))


# --- Exits: the student's Canvas enrollments --------------------------------------


def _active_enrollments(client: CanvasClient, sid: int) -> list[dict]:
    out = []
    for c in client.get_all(f"/users/{sid}/courses", {"enrollment_state": "active", "state[]": ["available"],
                                                       "include[]": ["term"]}):
        for e in client.get_all(f"/courses/{c['id']}/enrollments", {"user_id": sid, "state[]": ["active", "invited"]}):
            if e.get("type") != "StudentEnrollment" or (e.get("user_id") and int(e["user_id"]) != sid):
                continue
            out.append({"enrollment_id": e["id"], "course_id": c["id"], "course": c.get("name", ""),
                        "section_id": e.get("course_section_id"), "term": (c.get("term") or {}).get("name", "")})
    out.sort(key=lambda e: e["course"].lower())
    return out


@bp.route("/api/transitions/<cid>/enrollments")
@_guard
def enrollments(cid):
    doc = _case(cid)
    if not doc.get("student_id"):
        return jsonify({"enrollments": []})
    return jsonify({"enrollments": _active_enrollments(_client(), int(doc["student_id"]))})


@bp.route("/api/transitions/<cid>/enrollments/inactivate", methods=["POST"])
@_guard
def inactivate(cid):
    """Make the chosen enrollments inactive, as the signed-in person (Canvas
    checks they may). Inactive, never deleted: it can be switched back on."""
    doc = _case(cid)
    if doc.get("kind") != "exit" and not (doc.get("kind") == "arrival" and doc.get("withdrew_at")):
        raise Refusal(409, "Only an exit, or a new student who withdrew, makes enrollments inactive.")
    body = request.get_json(silent=True) or {}
    wanted = {int(x) for x in body.get("enrollments") or [] if str(x).isdigit()}
    if not wanted:
        raise Refusal(400, "Tick the enrollments to make inactive.")
    client = _client()
    current = {e["enrollment_id"]: e for e in _active_enrollments(client, int(doc["student_id"]))}
    results = []
    for eid in sorted(wanted):
        e = current.get(eid)
        if not e:
            results.append({"enrollment_id": eid, "ok": False, "message": "Not an active enrollment of this student any more."})
            continue
        try:
            client.delete(f"/courses/{e['course_id']}/enrollments/{eid}", {"task": "inactivate"})
            results.append({"enrollment_id": eid, "course": e["course"], "ok": True})
        except CanvasAuthError:
            raise
        except CanvasError as err:
            results.append({"enrollment_id": eid, "course": e["course"], "ok": False, "message": str(err)})
    made = [r["course"] for r in results if r["ok"]]
    if made:
        me = _me()

        def change(d):
            d = dict(d)
            d["history"] = _log(d, "Made inactive in Canvas: " + ", ".join(made))
            if len(made) == len(current):
                ticks = dict(d.get("ticks") or {})
                ticks["classes"] = {"done": True, "by": me["name"], "at": _now(), "note": "Every active enrollment made inactive"}
                d["ticks"] = ticks
            return d

        _store().update(CASES, cid, change)
    return jsonify({"results": results, "case": _public(_case(cid), full=True)})


def mentor_items() -> list[dict]:
    """For a mentor: a check-in coming up (or missed) with the person they mentor."""
    if not (session.get("user") and session.get("desk")) or session.get("student"):
        return []
    me = _me()["id"]
    if not me:
        return []
    out = []
    for d in _store().query(CASES, "mentor_id", "==", me):
        if d.get("status") == "closed" or d.get("kind") != "staff":
            continue
        for st in steps(d):
            if st["key"].startswith("check") and st["state"] == "todo":
                out.append({"area": "transitions", "kind": "mentor", "href": "",
                            "title": f"{st['title']} with {d.get('student_name', '')}",
                            "detail": f"You're their mentor. Around {st['due']}.", "urgent": st["due"] <= str(_today())})
                break
    return out


def _md(iso: str) -> str:
    """'2026-11-24' as 'Nov 24', for a card's small print."""
    try:
        d = date.fromisoformat(iso[:10])
    except ValueError:
        return iso
    return f"{d:%b} {d.day}"


def home_items() -> list[dict]:
    """For the people who handle them: open checklists with steps left."""
    out = mentor_items()
    if not can_handle():
        return out
    for d in _store().all(CASES):
        if d.get("status") == "closed":
            continue
        st = steps(d)
        left = sum(1 for s in st if s["state"] == "todo" and not s.get("optional"))
        if not left:
            continue
        label = {"arrival": "Arriving", "exit": "Leaving"}.get(d["kind"], "New staff")
        out.append({"area": "transitions", "kind": "registrar", "href": f"/transitions#case/{d['id']}",
                    "title": f"{label}: {d.get('student_name', '')}",
                    "detail": f"{left} step{'s' if left != 1 else ''} left" + (f" · {'last' if d['kind'] == 'exit' else 'first'} day {_md(d['date'])}" if d.get("date") else ""),
                    "urgent": d.get("date", "") <= str(_today() + timedelta(days=3)), "due": d.get("date", "")})
    return out
