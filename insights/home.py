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

    from . import spa

    return spa.page("home", "Home") or render_template("home.html", school_name=school_settings().name, csrf=csrf_token(),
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
                        "slot": "absences", "title": f"{len(waiting)} absence plan{'s' if len(waiting) != 1 else ''} to approve",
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
                        "slot": "tests", "title": f"{need} accommodated test{'s' if need != 1 else ''} need{'s' if need == 1 else ''} a time",
                        "detail": "Choose a time with the student", "urgent": True})
        soon = str(today + timedelta(days=7))
        for b in store.query(BOOKINGS, "student_id", "==", me):
            if b.get("status") == "scheduled" and str(today) <= (b.get("date") or "") <= soon:
                out.append({"area": "requests", "kind": "student", "href": "/requests#mine",
                            "title": f"Accommodated test: {b.get('course_name', '')}",
                            "detail": f"{b.get('date')} at {b.get('start')}", "urgent": False, "due": b.get("date", "")})
    return out


def day_sheet(me: int, today: date, student: bool, email: str = "") -> dict:
    """Today, as a day sheet: who's away from your classes, accommodated tests
    at their times, summatives due, and anything marked on the year ribbon.
    Only what Insights already keeps; nothing here calls Canvas."""
    from .desk import ABSENCES, BOOKINGS

    store = _store()
    t = str(today)
    away, tests, due = [], [], []
    if settings_store.feature_on("absences"):
        rows = store.query(ABSENCES, "student_id", "==", me) if student else store.query(ABSENCES, "teacher_ids", "array-contains", me)
        for a in rows:
            if a.get("status") == "cancelled" or not ((a.get("start") or "") <= t <= (a.get("end") or "")):
                continue
            classes = sorted({c.get("name", "") for c in (a.get("courses") or {}).values() if student or me in (c.get("teacher_ids") or [])} - {""})
            away.append({"name": a.get("student_name", ""), "classes": classes, "until": a.get("end", ""), "href": "/requests#absence/" + a["id"]})
    if settings_store.feature_on("bookings"):
        rows = store.query(BOOKINGS, "student_id", "==", me) if student else store.query(BOOKINGS, "date", "==", t)
        for b in rows:
            if b.get("date") != t or b.get("status") not in ("scheduled", "needs_time"):
                continue
            if not student and me not in (b.get("teacher_ids") or []):
                continue
            for n, at in enumerate([b.get("start") or "", b.get("second_start") or ""]):
                if n and not at:
                    continue
                tests.append({"time": at, "name": b.get("student_name", ""), "course": b.get("course_name", ""),
                              "what": (b.get("assessment") or {}).get("name") or "", "second": bool(n), "href": "/requests#teaching"})
        tests.sort(key=lambda x: x["time"] or "99")
    try:
        from .workload import COURSES

        for c in store.all(COURSES):
            if not (me in (c.get("students") or []) if student else me in (c.get("teacher_ids") or [])):
                continue
            for it in c.get("items") or []:
                if it.get("due") == t:
                    due.append({"name": it.get("name", ""), "course": c.get("name", "")})
    except StoreError:
        pass
    marks = [{"name": n, "kind": k} for n, k, a, b in settings_store.school().year_marks if a <= t <= b]
    out = {"away": sorted(away, key=lambda x: x["name"]), "tests": tests, "due": due, "marks": marks}
    out.update(_class_times(email, today, out, student))
    return out


def _class_times(email: str, today: date, day: dict, student: bool) -> dict:
    """The day's classes from Blackbaud, with each away student, accommodated
    test and summative due set under the class it belongs to (by course name).
    Whatever doesn't match a class stays in its own list."""
    from . import periods

    if not periods.on():
        return {"periods": [], "times": None}
    m = periods.meta()
    times = {"read_at": m.get("read_at", ""), "error": m.get("error", ""), "stale": periods.stale(),
             "known": periods.known_day(today)}
    rows = []
    for p in periods.meetings_for(email, today):
        if student and p["teaching"]:
            continue
        row = {"start": p["start"], "end": p["end"], "block": p["block"], "room": p["room"], "course": p["course"],
               "teaching": p["teaching"], "away": [], "tests": [], "due": []}
        rows.append(row)
    # Each item under the first class of its course; a course that meets twice gets it once.
    for kind in ("tests", "due"):
        left = []
        for it in day[kind]:
            row = next((r for r in rows if periods.same_course(r["course"], it.get("course", ""))), None)
            (row[kind] if row else left).append(it)
        day[kind] = left
    if not student:
        for a in list(day["away"]):
            placed = False
            for r in rows:
                if any(periods.same_course(r["course"], c) for c in a["classes"]):
                    r["away"].append({"name": a["name"], "href": a["href"]})
                    placed = True
            if placed and all(any(periods.same_course(r["course"], c) for r in rows) for c in a["classes"]):
                day["away"].remove(a)
    return {"periods": rows, "times": times}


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
    from . import accommodations, canvas_tools, class_attendance, counseling, course_setup, disclosures, expected, meetings, rollover, runbook, curriculum, eap, getting_started, records, recovery, rosters, transitions

    for part in (lambda: _requests(me["id"], today), recovery.home_items, eap.home_items, counseling.home_items,
                 curriculum.home_items, rosters.home_items, getting_started.home_items, transitions.home_items, records.home_items, canvas_tools.home_items, class_attendance.home_items, rollover.home_items, course_setup.home_items, disclosures.home_items, expected.home_items, meetings.home_items, accommodations.home_items, runbook.home_items,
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
    items, put_away = triage(items, prefs.get("home_hidden") or {}, today)
    # New since the last visit: cards this person hasn't been shown before.
    seen = prefs.get("home_seen")
    if seen is not None:
        for i in items:
            i["new"] = i["sig"] not in seen
    now_seen = list(dict.fromkeys([i["sig"] for i in items] + list(seen or [])))[:300]
    if now_seen != (seen or []):
        try:
            current_app.extensions["request_store"].put("people_prefs", str(me["id"]), {**prefs, "home_seen": now_seen})
        except StoreError:
            pass
    news = whats_new()
    return jsonify({"me": {"name": me["name"], "student": bool(session.get("student"))},
                    "today": str(today), "items": items, "tools": tools(), "summary": summary,
                    "put_away": put_away, "pins": prefs.get("pins") or [],
                    "news": news if news and news["sig"] != prefs.get("news_seen") and not session.get("student") else None,
                    "guide": not prefs.get("guide_seen"), "attendance": _attendance_stale(), "workload": _workload_stale(),
                    "day": _safe_day(me["id"], today)})


def _safe_day(me: int, today) -> dict | None:
    try:
        return day_sheet(me, today, bool(session.get("student")), (session.get("user") or {}).get("email", ""))
    except StoreError as e:
        current_app.logger.warning("home day sheet: %s", e)
        return None


# --- Triage: done, snoozed, or not mine -----------------------------------------

def item_key(i: dict) -> str:
    # "slot" tells apart two cards that go to the same page (absences and tests both open Teaching).
    return f"{i.get('area', '')}|{i.get('kind', '')}|{i.get('href', '')}" + (f"|{i['slot']}" if i.get("slot") else "")


def item_sig(i: dict) -> str:
    import hashlib

    return hashlib.sha1(f"{i.get('title', '')}|{i.get('detail', '')}".encode()).hexdigest()[:10]


def triage(items: list[dict], hidden: dict, today) -> tuple[list[dict], list[dict]]:
    """Items put away by this person stay away: snoozed ones until their
    date, done or not-mine ones until they change (a new count or detail)."""
    shown, away = [], []
    for i in items:
        k, sig = item_key(i), item_sig(i)
        i = {**i, "key": k, "sig": sig}
        h = hidden.get(k)
        gone = bool(h) and ((h.get("why") == "snooze" and h.get("until", "") > str(today))
                            or (h.get("why") in ("done", "not_mine") and h.get("sig") == sig))
        (away if gone else shown).append({**i, "away": h} if gone else i)
    return shown, away


@bp.route("/api/home/triage", methods=["POST"])
def put_away():
    from .desk import _csrf_ok

    if not (session.get("user") and session.get("desk")):
        return jsonify({"error": "forbidden", "message": "Open Insights from Canvas first."}), 403
    if not _csrf_ok():
        return jsonify({"error": "csrf", "message": "Reload the page and try again."}), 400
    body = request.get_json(silent=True) or {}
    store, key = current_app.extensions["request_store"], str(_me()["id"])
    try:
        prefs = store.get("people_prefs", key) or {}
        hidden = dict(prefs.get("home_hidden") or {})
        if body.get("restore"):
            hidden.pop(str(body["restore"]), None)
        elif body.get("restore_all"):
            hidden = {}
        else:
            why = body.get("why")
            if why not in ("done", "snooze", "not_mine"):
                return jsonify({"error": "bad", "message": "Choose done, snooze or not mine."}), 400
            entry = {"why": why, "sig": str(body.get("sig") or "")[:20], "at": str(_today())}
            if why == "snooze":
                days = 7 if body.get("for") == "week" else 1
                entry["until"] = str(_today() + timedelta(days=days))
            hidden[str(body.get("key") or "")[:300]] = entry
        if len(hidden) > 300:
            hidden = dict(list(hidden.items())[-300:])
        store.put("people_prefs", key, {**prefs, "home_hidden": hidden})
    except StoreError:
        return jsonify({"error": "store", "message": "Couldn't save just now. Try again in a minute."}), 503
    return jsonify({"ok": True})


# --- What's new: the changelog's latest entries ------------------------------------

def whats_new(limit: int = 5) -> dict | None:
    """The newest changelog entries (their bold titles and first sentence)."""
    import hashlib
    import re
    from pathlib import Path

    cache = current_app.extensions.setdefault("whats_new", {})
    if "value" in cache:
        return cache["value"]
    out = None
    for path in (Path(current_app.root_path).parent / "CHANGELOG.md", Path("CHANGELOG.md")):
        if path.exists():
            text = path.read_text(encoding="utf-8")
            entries = []
            # The newest section with changes in it (Unreleased is empty just
            # after a release), leaving out its Upgrading steps.
            for section in re.split(r"(?m)^## ", text)[1:]:
                section = re.sub(r"(?ms)^### Upgrading.*?(?=^### |\Z)", "", section)
                if re.search(r"(?m)^- \*\*", section):
                    break
            else:
                section = ""
            for m in re.finditer(r"^- \*\*(.+?)\*\*(.*?)(?=^- \*\*|^#{2,3} |\Z)", section, re.M | re.S):
                raw = " ".join(m.group(2).split()).split("**Upgrading:**")[0]
                raw = re.sub(r"^\s*\(.*?\)\s*", "", raw).lstrip(": ")   # "(Academics menu):" says where, not what
                rest = re.sub(r"\*\(.+?\)\*|\*\*|`", "", raw).strip()
                first = re.split(r"(?<=[.!?])\s", rest)[0] if rest else ""
                entries.append({"title": m.group(1).strip(" ."), "text": first.strip()})
                if len(entries) >= limit:
                    break
            if entries:
                out = {"entries": entries, "sig": hashlib.sha1(repr(entries).encode()).hexdigest()[:10]}
            break
    cache["value"] = out
    return out


@bp.route("/api/home/news", methods=["POST"])
def news_seen():
    from .desk import _csrf_ok

    if not (session.get("user") and session.get("desk")) or not _csrf_ok():
        return jsonify({"error": "forbidden", "message": "Reload the page and try again."}), 403
    store, key = current_app.extensions["request_store"], str(_me()["id"])
    try:
        store.put("people_prefs", key, {**(store.get("people_prefs", key) or {}),
                                        "news_seen": str((request.get_json(silent=True) or {}).get("sig") or "")[:20]})
    except StoreError:
        return jsonify({"error": "store", "message": "Couldn't save just now."}), 503
    return jsonify({"ok": True})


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
