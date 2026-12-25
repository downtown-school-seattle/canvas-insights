"""Getting started: the steps that set up a school's copy of Insights, in
order, inside Insights itself.

Each step knows whether it's done from what's already set (the school's
name, admins named, departments...). A few are choices to look over (which
parts are on, how messages go out): an admin marks those done. Home shows
Insights admins "Finish setting up Insights" until every step that isn't
optional is done, or they hide it.
"""

from __future__ import annotations

from datetime import datetime, timezone

from flask import Blueprint, current_app, jsonify, request, session

from . import settings_store as ss
from .config import SchoolSettings
from .store import StoreError

bp = Blueprint("getting_started", __name__)

DOC = ("app_meta", "getting_started")


def _store():
    return current_app.extensions["request_store"]


def _state() -> dict:
    try:
        return _store().get(*DOC) or {}
    except StoreError:
        return {}


def _blackbaud() -> bool:
    try:
        from . import blackbaud

        return blackbaud.on() and blackbaud.connection() is not None
    except Exception:  # noqa: BLE001
        return False


def steps() -> list[dict]:
    s = ss.school()
    state = _state()
    marked = state.get("marked") or {}
    others = [a for a in ss.AREAS if a != "admins"]
    out = [
        {"key": "about", "title": "Tell Insights about your school",
         "detail": "Its name, time zone, when the school year starts, and what the link in Canvas is called.",
         "href": "/settings/school/sec-about-your-school", "done": s.name != SchoolSettings().name},
        {"key": "look", "title": "Add your logo and color", "optional": True,
         "detail": "Shown on every page, printed document and email.",
         "href": "/settings/school/sec-logo-and-color", "done": bool(s.logo_source or s.brand_color)},
        {"key": "admins", "title": "Name the Insights admins",
         "detail": "Until you do, every Canvas admin counts as one.",
         "href": "/settings/admins/people-admins", "done": bool(ss.admin_ids())},
        {"key": "parts", "title": "Choose what Insights does here",
         "detail": "Switch off anything your school doesn't use; it leaves the menu.",
         "href": "/settings/features/sec-what-insights-does-here", "done": bool(marked.get("parts")) or bool(s.features_off), "mark": True},
        {"key": "people", "title": "Name who runs each part",
         "detail": "The student support lead for Requests, curriculum leads for Scope & sequence, advisors, and so on.",
         "href": "/settings/requests/people-requests", "done": any(ss.editors(a) for a in others) or bool(ss.editors("advisors"))},
        {"key": "departments", "title": "Set departments from course codes",
         "detail": "Scope & sequence, course evaluations and the planner group courses by them.",
         "href": "/settings/curriculum", "done": bool(s.departments), "optional": not ss.feature_on("curriculum")},
        {"key": "messages", "title": "Decide how messages go out",
         "detail": "Whether students get messages yet, and whether teachers get a summary email.",
         "href": "/settings/messages/sec-messages-and-emails", "done": bool(marked.get("messages")), "mark": True},
        {"key": "blackbaud", "title": "Connect Blackbaud", "optional": True,
         "detail": "To keep Canvas's courses and class lists in step, and record planned absences.",
         "href": "/blackbaud/setup", "done": _blackbaud()},
        {"key": "check", "title": "Run the setup check",
         "detail": "Checks Canvas, storage, email and the nightly job, and says how to fix anything that isn't right.",
         "href": "/settings/admins/sec-setup-check", "done": bool(state.get("check_ok"))},
    ]
    for st in out:
        st["optional"] = bool(st.get("optional"))
        st["mark"] = bool(st.get("mark"))
        if st["key"] in marked and not st["done"]:
            st["done"] = True
    return out


def summary() -> dict:
    st = steps()
    needed = [x for x in st if not x["optional"]]
    return {"steps": st, "done": sum(1 for x in needed if x["done"]), "of": len(needed),
            "hidden": bool(_state().get("hidden"))}


def record_check(lines: list[dict]) -> None:
    """Remember whether the last setup check passed (no line failed)."""
    ok = not any(line.get("status") == "fail" for line in lines)
    try:
        if _store().get(*DOC) is None:
            _store().put(*DOC, {})
        _store().update(*DOC, lambda d: {**d, "check_ok": ok,
                                         "check_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")})
    except StoreError as e:
        current_app.logger.warning("getting started: %s", e)


def home_items() -> list[dict]:
    """For Insights admins: a nudge on Home until setup is finished."""
    if session.get("student") or not ss.is_admin():
        return []
    out = summary()
    if out["hidden"] or out["done"] >= out["of"]:
        return []
    return [{"area": "setup", "kind": "admin", "href": "/settings/admins/start", "title": "Finish setting up Insights",
             "detail": f"{out['done']} of {out['of']} steps done", "urgent": False}]


def _guard():
    from .desk import _csrf_ok

    if not (session.get("user") and session.get("desk")) or not ss.is_admin():
        return jsonify({"error": "forbidden", "message": "Only Insights admins set up Insights."}), 403
    if request.method != "GET" and not _csrf_ok():
        return jsonify({"error": "csrf", "message": "Reload the page and try again."}), 400
    return None


@bp.route("/api/setup/steps")
def read():
    return _guard() or jsonify(summary())


@bp.route("/api/setup/steps", methods=["POST"])
def mark():
    err = _guard()
    if err:
        return err
    body = request.get_json(silent=True) or {}
    key = str(body.get("key") or "")
    known = {s["key"] for s in steps() if s["mark"]}
    if key and key not in known and key != "hidden":
        return jsonify({"error": "missing", "message": "No such step."}), 404

    def change(d):
        d = dict(d)
        if key == "hidden" or body.get("hide") is not None:
            d["hidden"] = bool(body.get("hide", True))
        elif key:
            marked = dict(d.get("marked") or {})
            if body.get("done", True):
                marked[key] = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
            else:
                marked.pop(key, None)
            d["marked"] = marked
        return d

    try:
        if _store().get(*DOC) is None:
            _store().put(*DOC, {})
        _store().update(*DOC, change)
    except StoreError:
        return jsonify({"error": "store", "message": "Couldn't save just now. Try again in a minute."}), 503
    return jsonify(summary())
