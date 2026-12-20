"""Home: where Insights opens from Canvas's left-hand menu.

It answers "what's waiting for me?" from what Insights keeps, without
reading Canvas, so it opens at once: absence plans and test bookings to
deal with, work recovery parts to fill in, questionnaires and letter
requests, evaluations and course pages to review. Below that, a link to each part of
Insights the person can use.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from flask import Blueprint, current_app, jsonify, render_template, request, session

from . import settings_store
from .settings_store import school as school_settings
from .store import StoreError

bp = Blueprint("home", __name__)


def _store():
    return current_app.extensions["request_store"]


def _today() -> date:
    clock = current_app.extensions.get("clock")
    now = clock() if clock else datetime.now(timezone.utc)
    return now.astimezone(ZoneInfo(school_settings().timezone)).date()


def _me() -> dict:
    user = session.get("user") or {}
    uid = str(user.get("canvas_user_id") or "")
    return {"id": int(uid) if uid.isdigit() else 0, "name": user.get("name", "")}


@bp.route("/home")
def page():
    if not (session.get("user") and session.get("desk")):
        return render_template("message.html", title="Open Insights from Canvas",
                               message="Open Insights from the left-hand menu in Canvas."), 401
    from .desk import csrf_token

    return render_template("home.html", school_name=school_settings().name, csrf=csrf_token(),
                           first=(session.get("user") or {}).get("name", "").split(" ")[0])


def _requests(me: int, today: date) -> list[dict]:
    """Absence plans waiting for this teacher, and bookings that need a time."""
    from .desk import ABSENCES, BOOKINGS

    out = []
    store = _store()
    if settings_store.feature_on("absences"):
        waiting = []
        for a in store.query(ABSENCES, "teacher_ids", "array-contains", me):
            if a.get("status") == "cancelled" or (a.get("end") or "") < str(today):
                continue
            for c in (a.get("courses") or {}).values():
                if c.get("status") == "pending" and me in (c.get("teacher_ids") or []):
                    waiting.append(a.get("student_name", ""))
        from .watch import describe

        for a in store.query(ABSENCES, "teacher_ids", "array-contains", me):
            if a.get("status") == "cancelled":
                continue
            for c in (a.get("courses") or {}).values():
                if c.get("canvas_changes") and me in (c.get("teacher_ids") or []):
                    out.append({"area": "requests", "kind": "teacher", "href": "/requests#absence/" + a["id"],
                                "title": f"Canvas changed: {a.get('student_name', '')}'s planned absence",
                                "detail": f"{c.get('name', '')}: {describe(c['canvas_changes'])} since you approved it",
                                "urgent": True})
        if waiting:
            out.append({"area": "requests", "kind": "teacher", "href": "/requests#teaching",
                        "title": f"{len(waiting)} absence plan{'s' if len(waiting) != 1 else ''} to approve",
                        "detail": ", ".join(sorted(set(waiting))[:4]) + ("…" if len(set(waiting)) > 4 else ""), "urgent": True})
        mine = [a for a in store.query(ABSENCES, "student_id", "==", me)
                if a.get("status") == "active" and (a.get("end") or "") >= str(today)]
        for a in mine:
            changes = [c.get("name", "") for c in (a.get("courses") or {}).values() if c.get("status") == "changes"]
            if changes:
                out.append({"area": "requests", "kind": "student", "href": "/requests#absence/" + a["id"],
                            "title": "Changes asked for in your absence plan", "detail": ", ".join(changes), "urgent": True})
    if settings_store.feature_on("bookings"):
        need = 0
        for b in store.query(BOOKINGS, "status", "==", "needs_time"):
            if me in (b.get("teacher_ids") or []) and (b.get("date") or "") >= str(today):
                need += 1
        if need:
            out.append({"area": "requests", "kind": "teacher", "href": "/requests#teaching",
                        "title": f"{need} accommodated test{'s' if need != 1 else ''} need{'s' if need == 1 else ''} a time",
                        "detail": "Choose a time with the student", "urgent": True})
        soon = str(today + timedelta(days=7))
        for b in store.query(BOOKINGS, "student_id", "==", me):
            if b.get("status") == "scheduled" and str(today) <= (b.get("date") or "") <= soon:
                out.append({"area": "requests", "kind": "student", "href": "/requests#mine",
                            "title": f"Accommodated test: {b.get('course_name', '')}",
                            "detail": f"{b.get('date')} at {b.get('start')}", "urgent": False, "due": b.get("date", "")})
    return out


def _evals(me: int) -> list[dict]:
    if not settings_store.feature_on("evals"):
        return []
    from . import evals

    out = []
    try:
        if settings_store.is_reviewer():
            terms = [t for t in _store().all(evals.TERMS) if t.get("status") == "open"]
            waiting = 0
            for t in terms:
                for w in _store().query(evals.WINDOWS, "term", "==", t["id"]):
                    if (w.get("review") or {}).get("status") != "approved" and \
                            evals.window_state(w, evals._now()) == "closed":
                        waiting += 1
            if waiting:
                out.append({"area": "evals", "kind": "reviewer", "href": "/evals#review",
                            "title": f"{waiting} course evaluation{'s' if waiting != 1 else ''} to review",
                            "detail": "Closed and waiting for you to share the results", "urgent": False})
        elif session.get("student") and evals.any_open_term():
            now = evals._now()
            owed, until = 0, None
            for t in evals.open_terms():
                if not evals.catching_up(t, now):
                    continue
                for w in _store().query(evals.WINDOWS, "term", "==", t["id"]):
                    if evals.makeup_for(w, t, me, now, lookup=False) is not None and \
                            not _store().get(evals.RESPONSES, f"{w['id']}_{me}"):
                        owed += 1
                        until = evals.parse_time(t["catchup_until"])
            if owed:
                last = until.astimezone(evals._tz()) - timedelta(minutes=1)
                out.append({"area": "evals", "kind": "student", "href": "/evals",
                            "title": f"{owed} course evaluation{'s' if owed != 1 else ''} to finish",
                            "detail": f"You missed {'it' if owed == 1 else 'them'} in class. Answer by the end of "
                                      f"{last:%A}, {last:%B} {last.day}.", "urgent": True})
                return out
            out.append({"area": "evals", "kind": "student", "href": "/evals",
                        "title": "Course evaluations are open",
                        "detail": "When a teacher opens one in class, answer it here", "urgent": False})
    except StoreError:
        pass
    return out


def _planner(me: int) -> list[dict]:
    if not settings_store.feature_on("planner"):
        return []
    from . import planner

    if not session.get("student"):
        # An advisor: plans their own advisees have sent.
        waiting = []
        for sid in sorted(planner.my_advisees(me)):
            doc = _store().get(planner.STUDENTS, str(sid)) or {}
            if any(p.get("status") == "submitted" for p in (doc.get("plans") or {}).values()):
                waiting.append(doc.get("name", ""))
        if not waiting:
            return []
        return [{"area": "planner", "kind": "advisor", "href": "/planner#students",
                 "title": f"{len(waiting)} plan{'s' if len(waiting) != 1 else ''} from your advisees to approve",
                 "detail": ", ".join(waiting[:4]) + ("…" if len(waiting) > 4 else ""), "urgent": True}]

    doc = _store().get(planner.STUDENTS, str(me)) or {}
    out = []
    for label, plan in (doc.get("plans") or {}).items():
        if plan.get("status") == "changes":
            out.append({"area": "planner", "kind": "student", "href": "/planner",
                        "title": f"Your advisor asked for changes to your {label} plan",
                        "detail": plan.get("note", "")[:140], "urgent": True})
    return out


def tools() -> list[dict]:
    """The parts of Insights this person can open, in menu order."""
    on = settings_store.feature_on
    student = bool(session.get("student"))
    admin = settings_store.is_admin()
    canvas_admin = settings_store.canvas_admin()
    staff = bool(session.get("staff")) or canvas_admin
    out = []
    if on("absences") or on("bookings"):
        out.append({"key": "requests", "href": "/requests", "title": "Requests",
                    "text": "Plan an absence or book test accommodations." if student
                    else "Absence plans and accommodated tests in your classes."})
    if on("recovery") and (session.get("recovery") or settings_store.can_edit("recovery")):
        out.append({"key": "recovery", "href": "/recovery", "title": "Work recovery",
                    "text": "Your plan for catching up." if student else "Plans for students catching up after an absence or a mid-year start."})
    if on("eap") and (session.get("eap") or settings_store.can_edit("eap")):
        out.append({"key": "eap", "href": "/eap", "title": "Academic support",
                    "text": "Your plan with the academic support team." if student else "Extra Accountability Procedures: plans, check-ins and teacher input."})
    if admin and not student:
        out.append({"key": "usage", "href": "/usage", "title": "Usage",
                    "text": "How many people open each part each week, and whether it's working. Counts only, never who."})
    if session.get("profiles") and not student:
        out.append({"key": "students", "href": "/students", "title": "Students",
                    "text": "One student at a glance: absences, plans, support and counseling, as far as you can see them."})
    if on("support") and canvas_admin:
        out.append({"key": "support", "href": "/support", "title": "Student support",
                    "text": "Every student's grades, missing work and flags across their courses. Takes a minute to read from Canvas."})
    if on("curriculum") and (staff or admin):
        out.append({"key": "curriculum", "href": "/curriculum", "title": "Scope & sequence", "text": "What's taught in every course, side by side."})
    if on("planner") and (student or settings_store.can_edit("planner") or settings_store.my_id() in settings_store.editor_ids("advisors")):
        out.append({"key": "planner", "href": "/planner", "title": "4-year plan",
                    "text": "Plan your courses and track graduation requirements." if student else "Students' plans to approve and track."})
    try:
        from . import counseling

        if on("counseling") and counseling.sees_page():
            out.append({"key": "counseling", "href": "/counseling", "title": "College counseling",
                        "text": "Questionnaires, your college list and letters of recommendation." if student
                        else "Letter requests and every student's college process."})
    except Exception:  # noqa: BLE001
        pass
    if on("evals"):
        out.append({"key": "evals", "href": "/evals", "title": "Course evaluations",
                    "text": "Give feedback on your courses when they're open." if student else "Open evaluations in class and read your results."})
    try:
        from . import rosters

        if rosters.sees_page():
            from . import blackbaud

            text = ("Optional: connect Blackbaud, step by step, to check Canvas's courses and rosters "
                    "against it." if not blackbaud.ready()
                    else "Canvas courses and rosters checked against Blackbaud"
                         + (", planned absences recorded in its attendance," if rosters.can_record() else "")
                         + " and setup." if rosters.can_run()
                    else "Record planned absences in Blackbaud's attendance.")
            out.append({"key": "blackbaud", "href": "/blackbaud#setup" if not blackbaud.ready() else "/blackbaud",
                        "title": "Blackbaud", "text": text})
    except Exception:  # noqa: BLE001
        pass
    if settings_store.my_areas():
        out.append({"key": "settings", "href": "/settings", "title": "Settings", "text": "School settings and who can do what."})
    return out


@bp.route("/api/home")
def data():
    if not (session.get("user") and session.get("desk")):
        return jsonify({"error": "forbidden", "message": "Open Insights from Canvas first."}), 403
    me = _me()
    today = _today()
    items: list[dict] = []
    from . import canvas_tools, class_attendance, counseling, course_setup, rollover, curriculum, eap, getting_started, records, recovery, rosters, transitions

    for part in (lambda: _requests(me["id"], today), recovery.home_items, eap.home_items, counseling.home_items,
                 curriculum.home_items, rosters.home_items, getting_started.home_items, transitions.home_items, records.home_items, canvas_tools.home_items, class_attendance.home_items, rollover.home_items, course_setup.home_items,
                 lambda: _evals(me["id"]), lambda: _planner(me["id"])):
        try:
            items += part()
        except StoreError as e:  # one part failing never hides the rest
            current_app.logger.warning("home: %s", e)
    items.sort(key=lambda i: (not i.get("urgent"), i.get("due") or "9999"))
    from . import notify, profile

    try:
        session["profiles"] = profile.sees_page()
    except StoreError:
        pass
    summary = None
    if not session.get("student") and notify.digest_running():
        summary = (current_app.extensions["request_store"].get("people_prefs", str(me["id"])) or {}).get("digest") or "daily"
    prefs = current_app.extensions["request_store"].get("people_prefs", str(me["id"])) or {}
    return jsonify({"me": {"name": me["name"], "student": bool(session.get("student"))},
                    "today": str(today), "items": items, "tools": tools(), "summary": summary,
                    "guide": not prefs.get("guide_seen"), "attendance": _attendance_stale(), "workload": _workload_stale()})


def _workload_stale() -> bool:
    """Whether Home should read Canvas again for the test & project calendar."""
    from . import canvas_tools, workload

    try:
        return canvas_tools.can_use() and workload.stale()
    except Exception:  # noqa: BLE001
        return False


def _attendance_stale() -> bool:
    """Whether Home should ask for a fresh read of Blackbaud's attendance list."""
    from . import class_attendance

    try:
        if not class_attendance.can_use():
            return False
        last = class_attendance._parse(class_attendance.config()["last_read"].get("at"))
        return not last or (class_attendance._now() - last).total_seconds() >= class_attendance.REFRESH_HOURS * 3600
    except Exception:  # noqa: BLE001
        return False


@bp.route("/api/home/guide", methods=["POST"])
def guide_seen():
    """The first-visit guide, once dismissed, stays gone on every device."""
    from .desk import _csrf_ok

    if not (session.get("user") and session.get("desk")):
        return jsonify({"error": "forbidden", "message": "Open Insights from Canvas first."}), 403
    if not _csrf_ok():
        return jsonify({"error": "csrf", "message": "Reload the page and try again."}), 400
    store, key = current_app.extensions["request_store"], str(_me()["id"])
    try:
        store.put("people_prefs", key, {**(store.get("people_prefs", key) or {}), "guide_seen": True})
    except StoreError:
        return jsonify({"error": "store", "message": "Couldn't save just now."}), 503
    return jsonify({"ok": True})


@bp.route("/api/home/summary", methods=["POST"])
def summary_choice():
    """Each staff member chooses how often the summary email comes."""
    from .desk import _csrf_ok

    if not (session.get("user") and session.get("desk")) or session.get("student"):
        return jsonify({"error": "forbidden", "message": "Open Insights from Canvas first."}), 403
    if not _csrf_ok():
        return jsonify({"error": "csrf", "message": "Reload the page and try again."}), 400
    choice = (request.get_json(silent=True) or {}).get("digest")
    if choice not in ("daily", "weekly", "off"):
        return jsonify({"error": "bad", "message": "Choose daily, weekly or off."}), 400
    me = _me()
    try:
        store = current_app.extensions["request_store"]
        store.put("people_prefs", str(me["id"]), {**(store.get("people_prefs", str(me["id"])) or {}), "digest": choice})
    except StoreError:
        return jsonify({"error": "store", "message": "Couldn't save just now. Try again in a minute."}), 503
    return jsonify({"digest": choice})


# --- Guides: step-by-step help on involved pages (static/guides.js) -------------


@bp.route("/api/guides", methods=["GET", "POST"])
def guides():
    """Each person's guides: whether they start by themselves on pages
    someone hasn't been through yet, and which they've finished."""
    if not (session.get("user") and session.get("desk")):
        return jsonify({"error": "forbidden", "message": "Open Insights from Canvas first."}), 403
    store, key = current_app.extensions["request_store"], str(_me()["id"])
    try:
        prefs = store.get("people_prefs", key) or {}
    except StoreError:
        prefs = {}
    if request.method == "POST":
        from .desk import _csrf_ok

        if not _csrf_ok():
            return jsonify({"error": "csrf", "message": "Reload the page and try again."}), 400
        body = request.get_json(silent=True) or {}
        prefs = dict(prefs)
        if "on" in body:
            prefs["guides_off"] = not bool(body["on"])
        done = str(body.get("done") or "")[:60]
        if done and re.fullmatch(r"[a-z0-9_-]+", done):
            finished = dict(prefs.get("guides_done") or {})
            if len(finished) < 200:
                finished[done] = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
            prefs["guides_done"] = finished
        if body.get("again"):
            prefs["guides_done"] = {}
        try:
            store.put("people_prefs", key, prefs)
        except StoreError:
            return jsonify({"error": "store", "message": "Couldn't save just now."}), 503
    return jsonify({"on": not prefs.get("guides_off"), "done": prefs.get("guides_done") or {}})
