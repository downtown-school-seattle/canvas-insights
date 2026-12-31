"""The school-year runbook: the jobs that come round every year, with who does
them and when.

Insights admins keep the list (each duty: what, a date in the school year,
who owns it, how many days ahead to start reminding, and a link to where in
Insights it's done). Each duty is marked done for the current school year,
so the same list carries over to the next one by itself. Owners see their
duties on Home as they come due, in the daily summary email, and on the
year ribbon; admins see every duty. A duty that's no longer needed is put
away (and can be brought back), never deleted. A duty added after its date
this year starts next year, so starting the runbook mid-year doesn't mark
everything before today overdue.

A starter list ties duties to the parts of Insights that need a yearly hand
(Courses & rosters, rollover, accommodations, course requests, the Scheduler
and so on); admins choose the owners.
"""

from __future__ import annotations

import calendar
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from flask import Blueprint, current_app, jsonify, request, session

from . import settings_store as ss
from .store import StoreError

bp = Blueprint("runbook", __name__)

DUTIES = "runbook_duties"
DONE = "runbook_done"
NOTIFIED = ("app_meta", "runbook_notified")

STARTER = [
    (8, 15, "Mark the year's breaks, exam weeks and events on the year ribbon", "/settings/school/sec-dates-on-the-year-ribbon"),
    (8, 20, "Check Canvas's courses and class lists against Blackbaud", "/blackbaud"),
    (8, 20, "Copy last year's content into the new courses", "/rollover"),
    (8, 25, "Set the course setup checklist and remind teachers", "/course-setup"),
    (9, 1, "Start a round of accommodations for teachers to read", "/accommodations"),
    (9, 5, "Bring in this year's advisors and advisees", "/settings/planner/advisees"),
    (12, 1, "Run the gradebook check before first-semester grades", "/support/reports"),
    (1, 10, "End of term: tidy Canvas and get next term's courses ready", "/blackbaud/term"),
    (1, 20, "Start a round of accommodations for the second semester", "/accommodations"),
    (2, 1, "Open the course request window for next year", "/records"),
    (3, 1, "Build next year's master schedule", "/scheduler"),
    (4, 15, "Open course evaluations", "/evals"),
    (5, 15, "Run the graduation audit", "/records"),
    (6, 10, "Run the gradebook check before end-of-year grades", "/support/reports"),
    (6, 20, "Download and clear former students' records", "/settings/former"),
    (3, 15, "Bring newly enrolled students from Ravenna into Blackbaud", "/admits"),
    (4, 15, "Pair next year's advisories", "/advisory"),
    (5, 1, "Start joining checklists for next year's new students", "/admits"),
    (7, 15, "Review what the school keeps against the retention policy", "/retention"),
    (7, 20, "Make next year's Canvas terms and choose them for Courses & rosters", "/blackbaud#setup"),
    (8, 1, "Start the new school year's guided run", "/summer"),
    (8, 10, "Account changes before the first day: new accounts, leavers, door and sign-in lists", "/lifecycle"),
]


def _missing_starter(have: list[dict]) -> list[tuple]:
    """Starter duties the runbook doesn't have yet (by title, or by the page they link to), so duties added to the
    starter list later can be offered to a runbook that already exists."""
    titles = {(d.get("title") or "").strip().lower() for d in have}
    links = {d.get("link") or "" for d in have}
    return [s for s in STARTER if s[2].lower() not in titles and s[3] not in links]


def _store():
    return current_app.extensions["request_store"]


def _today() -> date:
    return datetime.now(ZoneInfo(ss.school().timezone)).date()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def year_start(today: date) -> date:
    m = ss.school().year_start_month
    return date(today.year if today.month >= m else today.year - 1, m, 1)


def year_label(today: date) -> str:
    y = year_start(today).year
    return f"{y}-{str(y + 1)[-2:]}"


def due_in_year(month: int, day: int, today: date) -> date:
    start = year_start(today)
    y = start.year if month >= start.month else start.year + 1
    return date(y, month, min(day, calendar.monthrange(y, month)[1]))


def editor() -> bool:
    return bool(session.get("user")) and not session.get("student") and ss.is_admin()


def _text(v, n: int) -> str:
    return str(v or "").strip()[:n]


def duties(today: date, me: int | None = None, archived: bool = False) -> list[dict]:
    """Every duty (or one person's), with this school year's due date and state."""
    label = year_label(today)
    done = {d.get("duty_id"): d for d in _store().query(DONE, "year", "==", label)}
    out = []
    for d in _store().all(DUTIES):
        if bool(d.get("archived")) != archived:
            continue
        owners = d.get("owners") or []
        if me is not None and not any(o.get("id") == me for o in owners):
            continue
        due = due_in_year(int(d.get("month") or 1), int(d.get("day") or 1), today)
        lead = int(d.get("lead_days") or 7)
        got = done.get(d["id"])
        # A duty added after this year's date starts next year: it isn't overdue now.
        added = str(d.get("created_at") or "")[:10]
        state = ("done" if got else "next_year" if added and due.isoformat() < added and due < today
                 else "overdue" if due < today else "soon" if due <= today + timedelta(days=lead) else "later")
        out.append({"id": d["id"], "title": d.get("title", ""), "notes": d.get("notes", ""), "month": d.get("month"), "day": d.get("day"),
                    "owners": owners, "lead_days": lead, "link": d.get("link", ""), "due": due.isoformat(), "state": state,
                    "done": {"by": got.get("by", ""), "at": got.get("at", ""), "note": got.get("note", "")} if got else None,
                    "mine": me is not None or any(o.get("id") == ss.my_id() for o in owners)})
    return sorted(out, key=lambda x: (x["due"], x["title"].lower()))


def _link_ok(link: str) -> str:
    link = _text(link, 300)
    return link if link.startswith("/") and not link.startswith("//") else ""


# --- Routes ---------------------------------------------------------------------------------------


@bp.route("/runbook")
def page():
    from flask import render_template

    from . import spa

    if not (session.get("user") and session.get("desk")) or session.get("student"):
        return render_template("message.html", title="Open Insights from Canvas",
                               message="Open Insights from the left-hand menu in Canvas."), 401
    return spa.page("runbook", "School-year runbook") or render_template(
        "message.html", title="School-year runbook", message="This page needs Insights' new look, which isn't built on this copy."), 200


@bp.route("/api/runbook")
def overview():
    if not (session.get("user") and session.get("desk")) or session.get("student"):
        return jsonify({"error": "forbidden", "message": "Open Insights from Canvas first."}), 403
    today = _today()
    try:
        if editor():
            out = {"editor": True, "duties": duties(today), "archived": duties(today, archived=True)}
        else:
            mine = duties(today, ss.my_id())
            if not mine:
                return jsonify({"error": "forbidden", "message": "The runbook is kept by Insights admins."}), 403
            out = {"editor": False, "duties": mine, "archived": []}
    except StoreError:
        return jsonify({"error": "store", "message": "Couldn't read just now. Try again in a minute."}), 503
    missing = _missing_starter(_store().all(DUTIES)) if out["editor"] else []
    out.update({"year": year_label(today), "today": today.isoformat(), "start": year_start(today).isoformat(),
                "starter": [{"month": m, "day": d, "title": t, "link": link} for m, d, t, link in missing],
                "starter_newer": bool(out["duties"] or out["archived"])})
    return jsonify(out)


def _guard(edit: bool = True):
    from .desk import _csrf_ok

    if not (session.get("user") and session.get("desk")) or session.get("student"):
        return jsonify({"error": "forbidden", "message": "Open Insights from Canvas first."}), 403
    if not _csrf_ok():
        return jsonify({"error": "csrf", "message": "Reload the page and try again."}), 400
    if edit and not editor():
        return jsonify({"error": "forbidden", "message": "Only Insights admins change the runbook."}), 403
    return None


def _clean(body: dict) -> dict:
    title = _text(body.get("title"), 200)
    if not title:
        raise ValueError("Say what the job is.")
    try:
        month, day = int(body.get("month")), int(body.get("day"))
        date(2001 if month != 2 else 2000, month, day)   # a real day (Feb 29 allowed)
    except (TypeError, ValueError):
        raise ValueError("Choose the month and day it's due.") from None
    owners = []
    for p in body.get("owners") or []:
        if isinstance(p, dict) and str(p.get("id", "")).isdigit():
            owners.append({"id": int(p["id"]), "name": _text(p.get("name"), 120)})
    try:
        lead = max(0, min(60, int(body.get("lead_days", 7))))
    except (TypeError, ValueError):
        lead = 7
    return {"title": title, "notes": _text(body.get("notes"), 2000), "month": month, "day": day, "owners": owners[:6],
            "lead_days": lead, "link": _link_ok(body.get("link"))}


@bp.route("/api/runbook/duties", methods=["POST"])
def save():
    """Add a duty, change one ({"id"}), put one away ({"id", "archive": true}) or bring it back."""
    refused = _guard()
    if refused:
        return refused
    body = request.get_json(silent=True) or {}
    me = (session.get("user") or {}).get("name", "")
    try:
        if body.get("starter"):
            missing = _missing_starter(_store().all(DUTIES))
            for m, d, t, link in missing:
                _store().create(DUTIES, {"title": t, "notes": "", "month": m, "day": d, "owners": [], "lead_days": 7,
                                         "link": link, "created_by": me, "created_at": _now()})
            return jsonify({"added": len(missing)})
        did = body.get("id")
        if did and ("archive" in body):
            doc = _store().get(DUTIES, did)
            if not doc:
                return jsonify({"error": "missing", "message": "That duty isn't here."}), 404
            _store().put(DUTIES, did, {**doc, "archived": bool(body["archive"]), "changed_by": me, "changed_at": _now()})
            return jsonify({"ok": True})
        clean = _clean(body)
        if did:
            doc = _store().get(DUTIES, did)
            if not doc:
                return jsonify({"error": "missing", "message": "That duty isn't here."}), 404
            _store().put(DUTIES, did, {**doc, **clean, "changed_by": me, "changed_at": _now()})
        else:
            did = _store().create(DUTIES, {**clean, "created_by": me, "created_at": _now()})
        return jsonify({"id": did})
    except ValueError as e:
        return jsonify({"error": "bad", "message": str(e)}), 400
    except StoreError:
        return jsonify({"error": "store", "message": "Couldn't save just now. Try again in a minute."}), 503


@bp.route("/api/runbook/<did>/done", methods=["POST"])
def mark(did: str):
    refused = _guard(edit=False)
    if refused:
        return refused
    doc = _store().get(DUTIES, did)
    me = session.get("user") or {}
    if not doc or not (editor() or any(o.get("id") == ss.my_id() for o in doc.get("owners") or [])):
        return jsonify({"error": "missing", "message": "That duty isn't here."}), 404
    body = request.get_json(silent=True) or {}
    label = year_label(_today())
    key = f"{did}_{label}"
    if body.get("done", True):
        _store().put(DONE, key, {"duty_id": did, "year": label, "by": me.get("name", ""), "at": _now(),
                                 "note": _text(body.get("note"), 1000)})
    else:
        _store().delete(DONE, key)
    return jsonify({"ok": True})


# --- Home, the summary email and the year ribbon ------------------------------------------------------


def home_items() -> list[dict]:
    if not (session.get("user") and session.get("desk")) or session.get("student"):
        return []
    today = _today()
    out = []
    for d in duties(today, ss.my_id()):
        if d["state"] in ("soon", "overdue"):
            out.append({"area": "runbook", "kind": "duty", "href": d["link"] or "/runbook",
                        "title": d["title"], "detail": ("Overdue: was due " if d["state"] == "overdue" else "Due ") + d["due"]
                        + ". From the school-year runbook; mark it done there.", "due": d["due"],
                        "urgent": d["state"] == "overdue"})
    return out


def summary_items(store, today: date) -> list[tuple[int, dict]]:
    """For the nightly summary email: (owner, item) for duties coming due or overdue."""
    label = year_label(today)
    done = {d.get("duty_id") for d in store.query(DONE, "year", "==", label)}
    out = []
    for d in store.all(DUTIES):
        if d.get("archived") or d["id"] in done:
            continue
        due = due_in_year(int(d.get("month") or 1), int(d.get("day") or 1), today)
        if due < today and due.isoformat() < str(d.get("created_at") or "")[:10]:
            continue  # added after this year's date: from next year
        if due <= today + timedelta(days=int(d.get("lead_days") or 7)):
            for o in d.get("owners") or []:
                out.append((o.get("id"), {"key": f"duty:{d['id']}:{label}", "area": "runbook", "due": due, "line": d.get("title", "")}))
    return out


def ribbon(today: date, me: int) -> list[dict]:
    """Duties on the year ribbon: every one for admins, a person's own otherwise."""
    try:
        rows = duties(today) if editor() else duties(today, me)
    except StoreError:
        return []
    return [{"name": d["title"], "date": d["due"], "state": d["state"]} for d in rows]
