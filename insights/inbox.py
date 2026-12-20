"""Notifications: what Insights told each person, under the bell in the menu
bar, and "new since your last visit" marks on Home and student profiles.

Every notice Insights sends (an email or a Canvas message, see notify.py)
leaves a copy here for the person it went to: the subject, the first lines,
its link, who it came from and when. The bell shows how many are unread;
opening it marks them read. The last 60 are kept per person.
"""

from __future__ import annotations

from flask import Blueprint, current_app, jsonify, request, session

from .notify import INBOX
from .store import StoreError

bp = Blueprint("inbox", __name__)
KEEP = 60


def _me() -> int:
    uid = str((session.get("user") or {}).get("canvas_user_id") or "")
    return int(uid) if uid.isdigit() else 0


def _mine() -> list[dict]:
    me = _me()
    if not me:
        return []
    docs = current_app.extensions["request_store"].query(INBOX, "to_id", "==", me)
    return sorted(docs, key=lambda d: d.get("at", ""), reverse=True)


def unread() -> int:
    """For the bell's badge on every page (0 if anything goes wrong)."""
    try:
        return sum(1 for d in _mine() if not d.get("read"))
    except (StoreError, RuntimeError, KeyError):
        return 0


@bp.route("/api/inbox", methods=["GET", "POST"])
def api():
    from .desk import _csrf_ok

    if not (session.get("user") and session.get("desk")):
        return jsonify({"error": "forbidden", "message": "Open Insights from Canvas first."}), 403
    if request.method == "GET" and request.args.get("count"):
        return jsonify({"unread": unread()})   # the bell, kept current while a page is open
    store = current_app.extensions["request_store"]
    try:
        docs = _mine()
        if request.method == "POST":
            if not _csrf_ok():
                return jsonify({"error": "csrf", "message": "Reload the page and try again."}), 400
            for d in docs:
                if not d.get("read"):
                    store.update(INBOX, d["id"], lambda x: {**x, "read": True})
                    d["read"] = True
        for old in docs[KEEP:]:
            store.delete(INBOX, old["id"])
    except StoreError:
        return jsonify({"error": "store", "message": "Couldn't read your notifications just now."}), 503
    items = [{k: d.get(k) for k in ("id", "subject", "body", "link", "from", "at", "read")} for d in docs[:30]]
    return jsonify({"items": items, "unread": sum(1 for d in docs[:KEEP] if not d.get("read"))})
