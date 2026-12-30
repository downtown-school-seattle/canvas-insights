"""Admin tools: the page behind the "Admin tools" item in Canvas's left-hand menu.

Canvas shows that menu item only to people with an account admin role (the
placement's visibility is "admins"). Insights then lets in only its own
admins (Settings, or INSIGHTS_ADMINS), plus the people on the "New students
from Ravenna" list, who see just that tool. Anyone else gets a short
explanation, so a Canvas admin role alone is not enough once a school has
named its Insights admins.

The page says where each tool stands from what Insights already stored (the
last check of each); it reads nothing from Google, Blackbaud or Ravenna, so
it opens instantly.
"""

from __future__ import annotations

from datetime import date

from flask import Blueprint, current_app, jsonify, redirect, render_template, session, url_for

from . import settings_store as ss
from .store import StoreError

bp = Blueprint("admin_tools", __name__)

TITLE = "Admin tools"
JOB = ("app_meta", "accounts_job")


def _store():
    return current_app.extensions["request_store"]


def _get(doc: tuple[str, str]) -> dict:
    try:
        return _store().get(*doc) or {}
    except StoreError:
        return {}


def _plural(n: int, one: str, many: str | None = None) -> str:
    return f"{n} {one if n == 1 else (many or one + 's')}"


def can_use_admits() -> bool:
    from . import admits

    return admits.can_use()


def allowed() -> bool:
    """Signed in from Canvas, and an Insights admin or on the Ravenna list."""
    if not (session.get("user") and session.get("desk")) or session.get("student"):
        return False
    return ss.is_admin() or can_use_admits()


def _lifecycle() -> dict:
    from . import lifecycle

    plan = _get(lifecycle.PLAN)
    out = {"key": "lifecycle", "title": "Account changes", "href": url_for("lifecycle.page"),
           "blurb": "Google, JumpCloud and Blackbaud accounts for people arriving and leaving, and the door and sign-in lists."}
    if not plan:
        return {**out, "tone": "quiet", "status": "Not checked yet."}
    if plan.get("halted"):
        return {**out, "tone": "warn", "status": "Stopped: the school's records changed sharply. Look before anything is done.",
                "at": plan.get("at", "")}
    today = date.today()
    left = [a for a in plan.get("actions") or [] if not a.get("done")]
    ready = sum(1 for a in left if lifecycle.status(a, today) == "ready")
    later = sum(1 for a in left if lifecycle.status(a, today) in ("waiting", "held"))
    if not left:
        return {**out, "tone": "ok", "status": "Nothing to change.", "at": plan.get("at", "")}
    bits = [_plural(ready, "change") + " ready"] if ready else []
    if later:
        bits.append(f"{later} waiting or on hold")
    return {**out, "tone": "todo" if ready else "ok", "status": ", ".join(bits) + ".", "at": plan.get("at", "")}


def _admits() -> dict:
    from . import admits

    out = {"key": "admits", "title": "New students from Ravenna", "href": url_for("admits.page"),
           "blurb": "Matriculating students in Ravenna who aren't in Blackbaud yet, and the import files to add them."}
    try:
        has_key = bool(admits.key())
    except Exception:  # noqa: BLE001 - a key that won't open counts as none
        has_key = False
    if not has_key:
        return {**out, "tone": "quiet", "status": "Needs the school's Ravenna API key."}
    last = _get(admits.LAST)
    if not last:
        return {**out, "tone": "quiet", "status": "Not checked yet."}
    c = last.get("counts") or {}
    bits = []
    if c.get("new"):
        bits.append(_plural(c["new"], "student") + " to add to Blackbaud")
    if c.get("check"):
        bits.append(_plural(c["check"], "name") + " to check")
    if c.get("withdrew"):
        bits.append(f"{c['withdrew']} withdrew")
    if not bits:
        return {**out, "tone": "ok", "status": "Everyone is in Blackbaud.", "at": last.get("at", "")}
    return {**out, "tone": "todo", "status": _sentence(bits), "at": last.get("at", "")}


def _sentence(bits: list[str]) -> str:
    """Parts joined into one sentence. Only the first letter is raised: str.capitalize() would turn
    "Blackbaud" into "blackbaud"."""
    text = "; ".join(bits)
    return text[:1].upper() + text[1:] + "."


def _retention() -> dict:
    from . import retention

    out = {"key": "retention", "title": "Data retention", "href": url_for("retention.page"),
           "blurb": "The school's retention policy, what's past it, and the clean-up to do."}
    last = _get(retention.LAST)
    if not last:
        return {**out, "tone": "quiet", "status": "Not checked yet."}
    c = last.get("counts") or {}
    bits = []
    if c.get("act"):
        bits.append(_plural(c["act"], "part") + " to act on")
    if c.get("review"):
        bits.append(_plural(c["review"], "part") + " to review")
    if not bits:
        return {**out, "tone": "ok", "status": "Everything is within the policy.", "at": last.get("at", "")}
    return {**out, "tone": "todo" if c.get("act") else "ok", "status": _sentence(bits), "at": last.get("at", "")}


def _links() -> list[dict]:
    return [
        {"key": "accounts", "title": "Accounts check", "href": url_for("accounts.page"),
         "blurb": "Who is missing an account, or has one they shouldn't, in each system."},
        {"key": "history", "title": "Changes in Canvas & Blackbaud", "href": url_for("outside.page"),
         "blurb": "Every change Insights made outside itself, by whom."},
        {"key": "settings", "title": "Settings", "href": url_for("settings.page"),
         "blurb": "Who handles what, including who can open these tools."},
    ]


def view() -> dict:
    admin = ss.is_admin()
    tools = []
    if admin:
        tools.append(_lifecycle())
    if admin or can_use_admits():
        tools.append(_admits())
    if admin:
        tools.append(_retention())
    job = _get(JOB) if admin else {}
    return {"admin": admin, "tools": tools, "links": _links() if admin else [],
            "job": {"at": job.get("at", ""), "ok": bool(job.get("ok")), "failed": sorted((job.get("failed") or {}).keys())} if job else None}


def refused():
    return render_template(
        "message.html", title=TITLE,
        message="These tools open only for the people the school chose as Insights admins (Settings → Who handles what). "
        "If you need them, ask one of them to add you."), 403


@bp.route("/admin-tools")
def page():
    from . import spa

    if not allowed():
        return refused()
    shell = spa.page("admin_tools", TITLE)
    if shell:
        return shell
    # No new look on this copy: go straight to the first tool the person can use.
    return redirect(view()["tools"][0]["href"])


@bp.route("/api/admin-tools")
def api():
    if not allowed():
        return jsonify({"error": "forbidden", "message": "For Insights admins."}), 403
    return jsonify(view())
