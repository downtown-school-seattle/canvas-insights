"""The Settings page: change day-to-day school settings without a redeploy.

Canvas admins can change every area and choose who else can change each
one. People named for an area (picked from Canvas, matched on their Canvas
user id) can change that area only.
Everyone else gets a 403. See settings_store.py for what's stored.
"""

from __future__ import annotations

from flask import Blueprint, current_app, jsonify, render_template, request, session

from . import settings_store as ss
from .store import StoreError

bp = Blueprint("settings", __name__)


def _error(status: int, code: str, message: str):
    return jsonify({"error": code, "message": message}), status


def _launched() -> bool:
    return bool(session.get("user") and session.get("desk"))


def _who() -> str:
    return (session.get("user") or {}).get("name") or "Someone"


def _course_codes() -> list[str]:
    from .curriculum import EVIDENCE, current_year

    try:
        rows = current_app.extensions["request_store"].query(EVIDENCE, "year", "==", current_year())
    except StoreError:
        return []
    return sorted({r.get("code") for r in rows if r.get("code")})


def _area(key: str) -> dict:
    out = {"key": key, "label": ss.AREAS[key], "fields": ss.values(key), "editors": ss.editors(key)}
    if key == "curriculum":
        out["course_codes"] = _course_codes()
    if key == "requests":
        from . import accommodation_tags
        try:
            out["tag_catalog"] = accommodation_tags.catalog(current_app.extensions["request_store"])
        except StoreError:
            out["tag_catalog"] = {"tags": [], "read_at": None}
    for lst, area in ss.LIST_AREA.items():
        if area == key:
            out[lst] = ss.editors(lst)
    if key == "admins":
        known = {}
        try:
            for pid in ss.owner_ids():
                p = current_app.extensions["request_store"].get("people", str(pid)) or {}
                known[pid] = p.get("name") or f"Canvas user {pid}"
        except StoreError:
            pass
        out["owners"] = [{"id": pid, "name": known.get(pid, f"Canvas user {pid}")} for pid in sorted(ss.owner_ids())]
        from docket import bridge as docket

        out["docket_ready"] = docket.ready()
        out["docket_own_key"] = len(current_app.config["SETTINGS"].lti_client_ids) > 1
        out["features"] = [{"key": k, "label": v} for k, v in ss.FEATURES.items()]
    return out


def _history(areas: list[str]) -> list[dict]:
    # Changes to a people list show with its area's.
    return ss.history(areas + [lst for lst, area in ss.LIST_AREA.items() if area in areas])


@bp.route("/settings")
def page():
    if not _launched():
        return render_template("message.html", title="Open Settings from Canvas",
                               message="Open Insights from the left-hand menu in Canvas, then choose Settings."), 401
    if not ss.my_areas():
        extra = ""
        if ss.canvas_admin():
            extra = f" (Your Canvas user ID is {ss.my_id()}; an Insights admin can add you on the Settings page.)"
        return render_template("message.html", title="Settings",
                               message="You don't have any settings to change. An Insights admin can add you." + extra), 403
    from .desk import csrf_token

    from . import spa

    shown = spa.page("settings", "Settings")
    if shown:
        return shown
    return render_template("settings.html", school_name=current_app.config["SETTINGS"].school.name,
                           csrf=csrf_token(), admin=ss.is_admin())


@bp.route("/api/settings")
def read():
    if not _launched():
        return _error(403, "forbidden", "Open Insights from Canvas first.")
    areas = ss.my_areas()
    if not areas:
        return _error(403, "forbidden", "You don't have any settings to change.")
    return jsonify({"admin": ss.is_admin(), "areas": [_area(a) for a in areas], "history": _history(areas),
                    "me": ss.my_id(), "admins_listed": bool(ss.admin_ids()), "blackbaud": _blackbaud_connected()})


def _blackbaud_connected() -> bool:
    """Blackbaud is set up and connected, so the planner can read advisories."""
    try:
        from . import blackbaud

        return blackbaud.on() and blackbaud.connection() is not None
    except Exception:  # noqa: BLE001 - never breaks Settings
        return False


def _checked_post(area: str, lists: bool = False):
    from .desk import _csrf_ok

    if not _launched():
        return _error(403, "forbidden", "Open Insights from Canvas first.")
    if not _csrf_ok():
        return _error(400, "csrf", "Reload the page and try again.")
    if area not in ss.AREAS and not (lists and area in ss.PEOPLE_LISTS):
        return _error(404, "missing", "No such settings.")
    return None


@bp.route("/api/settings/<area>", methods=["POST"])
def save(area: str):
    err = _checked_post(area)
    if err:
        return err
    if not ss.can_edit(area):
        return _error(403, "forbidden", "You can't change these settings.")
    body = request.get_json(silent=True) or {}
    try:
        changed = ss.save(area, body.get("values") or {}, _who())
    except ss.Invalid as e:
        return _error(400, "invalid", str(e))
    except StoreError as e:
        current_app.logger.error("settings: %s", e)
        return _error(503, "store", "Couldn't save just now. Try again in a minute.")
    current_app.logger.info("settings %s changed by user %s: %s", area,
                            (session.get("user") or {}).get("canvas_user_id"), changed)
    return jsonify({"changed": changed, "area": _area(area), "history": _history(ss.my_areas())})


@bp.route("/api/people")
def people():
    """Find staff to name as editors: Canvas admins search the whole Canvas
    account; curriculum leads search people who've opened Insights (not as
    students). Returns Canvas user ids and names."""
    if not _launched():
        return _error(403, "forbidden", "Open Insights from Canvas first.")
    from .canvas_tools import can_use as canvas_tools_user

    from .transitions import can_handle as handles_transitions

    tools = canvas_tools_user() or handles_transitions()
    if not (ss.is_admin() or ss.can_edit("curriculum") or tools):
        return _error(403, "forbidden", "Only admins and curriculum leads can look people up.")
    q = (request.args.get("q") or "").strip()[:60]
    if len(q) < 2:
        return jsonify({"people": []})
    found: dict[int, dict] = {}
    try:
        for p in current_app.extensions["request_store"].all("people"):
            if p.get("student") or not str(p.get("id", "")).isdigit():
                continue
            if q.lower() in (p.get("name") or "").lower() or q.lower() in (p.get("email") or "").lower():
                found[int(p["id"])] = {"id": int(p["id"]), "name": p.get("name") or "", "detail": p.get("email") or ""}
    except StoreError as e:
        current_app.logger.warning("people search: %s", e)
    if ss.is_admin() or tools:
        from .canvas import CanvasError
        from .desk import _client

        try:
            account = session["desk"]["account_id"]
            for u in _client().get(f"/accounts/{account}/users", {"search_term": q, "per_page": 15}) or []:
                found.setdefault(int(u["id"]), {"id": int(u["id"]), "name": u.get("name") or "",
                                                "detail": u.get("login_id") or u.get("email") or ""})
        except (CanvasError, KeyError, ValueError) as e:
            current_app.logger.info("people search in Canvas: %s", e)
    rows = sorted(found.values(), key=lambda p: p["name"].lower())[:15]
    return jsonify({"people": rows})


@bp.route("/api/settings/<area>/editors", methods=["POST"])
def save_editors(area: str):
    err = _checked_post(area, lists=True)
    if err:
        return err
    if not ss.is_admin():
        return _error(403, "forbidden", "Only Insights admins choose who can change settings.")
    people = (request.get_json(silent=True) or {}).get("people")
    if area == "admins" and not people and not ss.owner_ids():
        # An empty list would hand admin back to every Canvas admin role.
        return _error(400, "invalid", "Keep at least one Insights admin.")
    try:
        ss.save_editors(area, people, _who())
    except ss.Invalid as e:
        return _error(400, "invalid", str(e))
    except StoreError as e:
        current_app.logger.error("settings: %s", e)
        return _error(503, "store", "Couldn't save just now. Try again in a minute.")
    return jsonify({"area": _area(ss.LIST_AREA.get(area, area)), "history": _history(ss.my_areas())})
