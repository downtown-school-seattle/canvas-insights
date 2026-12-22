"""Your settings: how Insights looks and behaves for one person.

Appearance (light, dark, or the device's; text size; compact or comfortable
lists) is kept in the person's `people_prefs` document and copied into their
session, so every page is drawn with it from the server and never flashes.
Light is the default because Insights usually sits inside Canvas, which is
light. The page also gathers the summary email and guides choices (whose own
routes live in home.py), so there's one place for all of them.
"""

from __future__ import annotations

from flask import Blueprint, current_app, jsonify, render_template, request, session

from .store import StoreError

bp = Blueprint("prefs", __name__)

DEFAULTS = {"theme": "light", "text": "normal", "density": "comfortable", "start": "/home", "look": "school", "surprises": "on"}
CHOICES = {"theme": ("light", "dark", "system"), "text": ("normal", "large", "larger"),
           "density": ("comfortable", "compact"),
           # The new look (React pages) or the classic one; "school" follows
           # the school's choice on Settings.
           "look": ("school", "new", "classic"),
           # Little surprises (milestones on the year strip, the odd playful line).
           "surprises": ("on", "off")}


def _pages() -> set[str]:
    """Insights' own pages (one word after the slash): what can be a start page."""
    import re

    return {r.rule for r in current_app.url_map.iter_rules()
            if "GET" in r.methods and not r.arguments and re.fullmatch(r"/[a-z-]+", r.rule)
            and not r.rule.startswith(("/api", "/lti", "/oauth", "/demo", "/school"))}


def _me() -> str:
    return str((session.get("user") or {}).get("canvas_user_id") or "")


def ui() -> dict:
    """This person's appearance, from the session (filled once from the store)."""
    got = session.get("ui")
    if isinstance(got, dict):
        return {**DEFAULTS, **got}
    me = _me()
    if not me:
        return dict(DEFAULTS)
    try:
        doc = current_app.extensions["request_store"].get("people_prefs", me) or {}
    except (StoreError, KeyError, RuntimeError):
        return dict(DEFAULTS)
    out = {k: doc.get(k, v) for k, v in DEFAULTS.items()}
    session["ui"] = out
    return out


def context() -> dict:
    try:
        return {"ui": ui()}
    except RuntimeError:
        return {"ui": dict(DEFAULTS)}


@bp.route("/me")
def page():
    if not (session.get("user") and session.get("desk")):
        return render_template("message.html", title="Open Insights from Canvas",
                               message="Open Insights from the left-hand menu in Canvas."), 401
    from . import settings_store as ss
    from .desk import csrf_token

    from . import spa

    return spa.page("me", "Your settings") or render_template("prefs.html", school_name=ss.school().name, csrf=csrf_token())


@bp.route("/api/prefs", methods=["GET", "POST"])
def api():
    from .desk import _csrf_ok

    me = _me()
    if not me or not session.get("desk"):
        return jsonify({"error": "forbidden", "message": "Open Insights from Canvas first."}), 403
    store = current_app.extensions["request_store"]
    try:
        doc = store.get("people_prefs", me) or {}
    except StoreError:
        doc = {}
    if request.method == "POST":
        if not _csrf_ok():
            return jsonify({"error": "csrf", "message": "Reload the page and try again."}), 400
        body = request.get_json(silent=True) or {}
        changes = {}
        for k, allowed in CHOICES.items():
            if k in body:
                if body[k] not in allowed:
                    return jsonify({"error": "bad", "message": f"Choose one of: {', '.join(allowed)}."}), 400
                changes[k] = body[k]
        if "start" in body:
            if body["start"] not in _pages():
                return jsonify({"error": "bad", "message": "Choose a page from the list."}), 400
            changes["start"] = body["start"]
        if "pins" in body:
            pins = [p for p in body.get("pins") or [] if isinstance(p, dict) and str(p.get("href", "")).startswith("/")]
            changes["pins"] = [{"href": str(p["href"])[:200], "text": str(p.get("text") or "")[:80]} for p in pins][:12]
        try:
            doc = {**doc, **changes}
            store.put("people_prefs", me, doc)
        except StoreError:
            return jsonify({"error": "store", "message": "Couldn't save just now. Try again in a minute."}), 503
        session["ui"] = {k: doc.get(k, v) for k, v in DEFAULTS.items()}
    return jsonify({**{k: doc.get(k, v) for k, v in DEFAULTS.items()}, "digest": doc.get("digest") or "daily",
                    "guides_off": bool(doc.get("guides_off")), "pins": doc.get("pins") or [],
                    "student": bool(session.get("student"))})
