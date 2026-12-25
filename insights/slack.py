"""Slack: what reaches a person's notification bell can reach them in Slack too.

An Insights admin connects the school's Slack workspace once (Settings →
Messages and links → Slack) by making a small Slack app from the manifest
Insights gives them and pasting its bot token. The token is sealed before
it's stored. Insights then finds each staff member in Slack by the email
Canvas has for them and sends notices as direct messages from the app.

Each person chooses on Your settings: Slack and email (the default), Slack
instead of email, or no Slack. Students are never sent Slack messages.
Best effort, like every notice: what a message is about is always in
Insights, and a Slack failure never stops the work that caused it.
"""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from flask import Blueprint, current_app, jsonify, request, session

from . import settings_store as ss
from .security import TokenBox
from .store import StoreError

bp = Blueprint("slack", __name__)

DOC = ("app_meta", "slack")
API = "https://slack.com/api/"
CHOICES = ("both", "slack", "off")
SCOPES = ["chat:write", "users:read", "users:read.email"]
GONE = {"invalid_auth", "account_inactive", "token_revoked", "not_authed", "missing_scope"}
RETRY_LOOKUP = timedelta(days=1)   # someone not found by email is looked for again after a day


class SlackError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _store():
    return current_app.extensions["request_store"]


def _box() -> TokenBox:
    return TokenBox(current_app.config["SETTINGS"].session_secret, b"slack-token")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def manifest() -> dict:
    name = (ss.school().menu_label or "Insights")[:35]
    return {"display_information": {"name": name, "description": f"Notifications from {name} in Canvas"},
            "features": {"bot_user": {"display_name": name, "always_online": False},
                         "app_home": {"home_tab_enabled": False, "messages_tab_enabled": True,
                                      "messages_tab_read_only_enabled": True}},
            "oauth_config": {"scopes": {"bot": SCOPES}},
            "settings": {"org_deploy_enabled": False, "socket_mode_enabled": False, "token_rotation_enabled": False}}


def connection() -> dict | None:
    try:
        doc = _store().get(*DOC)
    except StoreError:
        return None
    return doc if doc and doc.get("sealed") else None


def on() -> bool:
    c = connection()
    return bool(c and not c.get("failing"))


def _token(c: dict | None = None) -> str:
    got = _box().open((c or connection() or {}).get("sealed"))
    return (got or {}).get("token", "")


def call(method: str, data: dict, token: str = "") -> dict:
    token = token or _token()
    if not token:
        raise SlackError("not_connected")
    try:
        r = current_app.extensions["http"].post(API + method, data=json.dumps(data), timeout=6, headers={
            "Authorization": f"Bearer {token}", "Content-Type": "application/json; charset=utf-8"})
        body = r.json()
    except Exception as e:  # noqa: BLE001 - network or a non-JSON answer
        raise SlackError("unreachable") from e
    if not body.get("ok"):
        code = str(body.get("error") or "unknown")
        if code in GONE:
            _mark_failing(code)
        raise SlackError(code)
    return body


def _mark_failing(code: str) -> None:
    try:
        c = connection()
        if c and not c.get("failing"):
            _store().put(*DOC, {**c, "failing": code, "failing_at": _now()})
    except StoreError:
        pass


def connect(token: str, by: str) -> dict:
    token = (token or "").strip()
    if not token.startswith("xoxb-"):
        raise SlackError("not_a_bot_token")
    me = call("auth.test", {}, token)
    doc = {"sealed": _box().seal({"token": token}), "team": me.get("team", ""), "team_url": me.get("url", ""),
           "bot": me.get("user", ""), "connected_by": by, "connected_at": _now(), "failing": ""}
    _store().put(*DOC, doc)
    return doc


def disconnect() -> None:
    _store().delete(*DOC)


# --- People ---------------------------------------------------------------------------------------


def choice(pid) -> str:
    try:
        got = (_store().get("people_prefs", str(pid)) or {}).get("slack")
    except StoreError:
        return "both"
    return got if got in CHOICES else "both"


def _person(pid) -> dict:
    try:
        return _store().get("people", str(pid)) or {}
    except StoreError:
        return {}


def slack_id(pid) -> str:
    """The person's Slack user, found by their email (and remembered)."""
    p = _person(pid)
    if not p or p.get("student") or not p.get("email"):
        return ""
    if p.get("slack_id") and p.get("slack_email") == p["email"]:
        return p["slack_id"]
    missed = p.get("slack_missed_at")
    if missed and p.get("slack_email") == p["email"]:
        try:
            if datetime.now(timezone.utc) - datetime.fromisoformat(missed) < RETRY_LOOKUP:
                return ""
        except ValueError:
            pass
    try:
        user = call("users.lookupByEmail", {"email": p["email"]}).get("user") or {}
        found = "" if user.get("deleted") or user.get("is_bot") else str(user.get("id") or "")
    except SlackError as e:
        if e.code not in ("users_not_found",):
            return ""
        found = ""
    try:
        _store().put("people", str(pid), {**p, "slack_id": found, "slack_email": p["email"],
                                          "slack_missed_at": "" if found else _now()})
    except StoreError:
        pass
    return found


def reachable(pid) -> bool:
    return on() and bool(slack_id(pid))


def _text(subject: str, body: str) -> str:
    from .notify import _link

    body = (body or "").strip()
    label = ss.school().menu_label or "Insights"
    return f"*{subject.strip()}*\n{body}\n\n<{_link()}|Open {label}>"


def post(pid, subject: str, body: str) -> bool:
    uid = slack_id(pid)
    if not uid:
        return False
    try:
        call("chat.postMessage", {"channel": uid, "text": _text(subject, body), "unfurl_links": False,
                                  "unfurl_media": False})
        return True
    except SlackError as e:
        current_app.logger.info("slack: couldn't message %s: %s", pid, e.code)
        return False


def send_many(msgs: list[tuple[int, str, str]]) -> set[int]:
    """Send each (person, subject, body) at once, side by side; returns who got one."""
    msgs = [m for m in msgs if str(m[0]).isdigit()]
    if not msgs or not on():
        return set()
    app = current_app._get_current_object()

    def one(m):
        with app.app_context():
            return m[0] if post(*m) else None

    # Look people up in this thread (it may save), then post side by side.
    for pid, *_ in msgs:
        slack_id(pid)
    with ThreadPoolExecutor(max_workers=6) as pool:
        return {p for p in pool.map(one, msgs) if p is not None}


def also(people, subject: str, body: str) -> None:
    """Called for every notice kept for the bell: people who chose Slack and
    email get it in Slack as well (those who chose Slack instead got it already)."""
    if not on():
        return
    try:
        ids = [int(p) for p in people if str(p or "").isdigit()]
        send_many([(p, subject, body) for p in ids if choice(p) == "both" and not _person(p).get("student")])
    except Exception as e:  # noqa: BLE001 - Slack never stops the work that caused a notice
        current_app.logger.info("slack: %s", e)


# --- Routes ---------------------------------------------------------------------------------------


def _launched():
    if not (session.get("user") and session.get("desk")):
        return jsonify({"error": "forbidden", "message": "Open Insights from Canvas first."}), 403
    from .desk import _csrf_ok

    if request.method != "GET" and not _csrf_ok():
        return jsonify({"error": "csrf", "message": "Reload the page and try again."}), 400
    return None


MESSAGES = {"not_a_bot_token": "That isn't a bot token. Paste the one that starts with xoxb-, from OAuth & Permissions.",
            "invalid_auth": "Slack didn't accept that token. Copy it again from OAuth & Permissions.",
            "unreachable": "Couldn't reach Slack just now. Try again in a minute.",
            "users_not_found": "Slack has no one with your email address.",
            "missing_scope": "The app is missing a permission. Make it from the manifest below, then reinstall it."}


def _say(code: str) -> str:
    return MESSAGES.get(code, f"Slack said: {code}.")


def _admin_view() -> dict:
    c = connection()
    return {"connected": bool(c), "team": (c or {}).get("team", ""), "team_url": (c or {}).get("team_url", ""),
            "by": (c or {}).get("connected_by", ""), "at": (c or {}).get("connected_at", ""),
            "failing": _say(c["failing"]) if c and c.get("failing") else "",
            "manifest": json.dumps(manifest(), indent=2), "scopes": SCOPES}


@bp.route("/api/slack", methods=["GET", "POST"])
def admin():
    refused = _launched()
    if refused:
        return refused
    if not ss.is_admin():
        return jsonify({"error": "forbidden", "message": "Only Insights admins connect Slack."}), 403
    if request.method == "GET":
        return jsonify(_admin_view())
    body = request.get_json(silent=True) or {}
    me = session.get("user") or {}
    try:
        if body.get("disconnect"):
            disconnect()
            return jsonify(_admin_view())
        if body.get("token"):
            connect(body["token"], me.get("name", ""))
            return jsonify(_admin_view())
        if body.get("test"):
            from .canvas_tools import _me

            pid = _me()["id"]
            if not slack_id(pid):
                return jsonify({"error": "slack", "message": f"Couldn't find you in Slack by your email "
                                f"({_person(pid).get('email') or 'not known yet'})."}), 409
            if not post(pid, "A test from Insights", "Slack messages are working. People can choose Slack on Your settings."):
                return jsonify({"error": "slack", "message": "Slack didn't take the message. Check the app is installed."}), 502
            return jsonify({**_admin_view(), "sent": True})
    except SlackError as e:
        return jsonify({"error": "slack", "message": _say(e.code)}), 400
    except StoreError:
        return jsonify({"error": "store", "message": "Couldn't save just now. Try again in a minute."}), 503
    return jsonify({"error": "bad", "message": "Connect, test or disconnect?"}), 400


@bp.route("/api/slack/me", methods=["GET", "POST"])
def mine():
    refused = _launched()
    if refused:
        return refused
    if session.get("student") or not on():
        return jsonify({"error": "off", "message": "Slack isn't connected."}), 404
    pid = str((session.get("user") or {}).get("canvas_user_id") or "")
    if request.method == "POST":
        pick = (request.get_json(silent=True) or {}).get("choice")
        if pick not in CHOICES:
            return jsonify({"error": "bad", "message": "Choose one of the options."}), 400
        try:
            prefs = _store().get("people_prefs", pid) or {}
            _store().put("people_prefs", pid, {**prefs, "slack": pick})
        except StoreError:
            return jsonify({"error": "store", "message": "Couldn't save just now. Try again in a minute."}), 503
    c = connection() or {}
    return jsonify({"choice": choice(pid), "found": bool(slack_id(pid)), "email": _person(pid).get("email", ""),
                    "team": c.get("team", "")})
