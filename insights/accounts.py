"""Accounts check: Blackbaud's people against their Canvas and Google
Workspace accounts, so start-of-year (and mid-year) account work is a list
rather than a hunt.

Blackbaud is the list of who should have accounts: its current students,
and staff in the roles chosen here (Faculty, Staff and the like). Insights
reads Canvas's account users as the signed-in admin, and, once set up, the
Google Workspace directory, read-only, acting as a Workspace admin the
school names (the service account needs domain-wide delegation for the one
read-only scope shown on the page). People are matched by email, and
students also by the Blackbaud ID Canvas keeps as their SIS ID.

It reports, and changes nothing:

* in Blackbaud, with no Canvas account (or no Google account);
* in Blackbaud, with a suspended Google account;
* a Canvas account with an SIS ID (one made from the school's records), or
  an active Google account, for someone Blackbaud doesn't list (often
  someone who has left), filterable by Google organizational unit.

The last check is kept so the page opens at once; Check again reads afresh.
For Insights admins.
"""

from __future__ import annotations

from datetime import datetime, timezone

from flask import Blueprint, current_app, jsonify, request, session

from . import settings_store as ss
from .store import StoreError

bp = Blueprint("accounts", __name__)

CONFIG = ("app_meta", "accounts_check")
LAST = ("app_meta", "accounts_check_last")
SCOPE = "https://www.googleapis.com/auth/admin.directory.user.readonly"
DIRECTORY = "https://admin.googleapis.com/admin/directory/v1/users"
STAFF_ROLES = ("faculty", "staff", "teacher", "employee", "administrator")
FINDINGS = {"no_canvas": "No Canvas account", "no_google": "No Google account", "google_suspended": "Google account suspended",
            "left_canvas": "Canvas account, not in Blackbaud", "left_google": "Active Google account, not in Blackbaud"}


class CheckError(Exception):
    pass


def _store():
    return current_app.extensions["request_store"]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def config() -> dict:
    return {"google_admin": "", "staff_roles": list(STAFF_ROLES), **(_store().get(*CONFIG) or {})}


def _blackbaud() -> dict[str, dict]:
    from . import blackbaud as bb

    from . import sis

    if not sis.connected():
        raise CheckError(f"Connect {sis.name()} first ({sis.name()} → Setup): it's the list of who should have accounts.")
    p = sis.provider()
    people: dict[str, dict] = {}
    for uid, s in p.students().items():
        key = s["email"] or f"bb:{uid}"
        people[key] = {"name": s["name"], "email": s["email"], "kind": "student", "ids": {x for x in (str(uid), s["host_id"], s["student_id"]) if x}}
    for u in p.staff(config()["staff_roles"]):
        key = u["email"] or f"bb:{u['id']}"
        people.setdefault(key, {"name": u["name"], "email": u["email"], "kind": "staff", "ids": {u["id"]}})
    return people


def _canvas() -> list[dict]:
    from .desk import _client

    account = (session.get("desk") or {}).get("account_id")
    out = []
    for u in _client().get_all(f"/accounts/{account}/users", {"per_page": 100}):
        out.append({"id": u.get("id"), "name": u.get("name", ""), "email": str(u.get("login_id") or u.get("email") or "").lower(),
                    "sis": str(u.get("sis_user_id") or "")})
    return out


def _refused(resp, admin: str) -> str:
    """Why Google's directory refused, in Google's own words where it gave any, with the usual fix."""
    try:
        err = (resp.json() or {}).get("error") or {}
    except Exception:  # noqa: BLE001
        err = {}
    why = str(err.get("message") or "")[:300]
    reasons = " ".join(str(d.get("reason") or "") for d in err.get("errors") or [] if isinstance(d, dict))
    if "accessNotConfigured" in reasons or "SERVICE_DISABLED" in str(err) or "has not been used" in why or "is disabled" in why:
        return ("Google's directory said no: the Admin SDK API is off in Insights' Google Cloud project. Turn it on "
                "(gcloud services enable admin.googleapis.com), wait a minute, and check again.")
    return (f"Google's directory said no (HTTP {resp.status_code}){': ' + why if why else ''}. {admin} must be a "
            "Workspace admin who can see users, and the Admin SDK API must be on in Insights' Google Cloud project.")


def _google(admin: str) -> list[dict] | None:
    if not admin:
        return None
    from .google import GoogleAuth, GoogleError

    http = current_app.extensions["http"]
    try:
        token = GoogleAuth(http).delegated_token(admin, SCOPE)
    except GoogleError as e:
        raise CheckError(str(e)) from e
    out, page = [], None
    for _ in range(200):
        params = {"customer": "my_customer", "maxResults": 500, "projection": "basic", "viewType": "admin_view",
                  "fields": "nextPageToken,users(primaryEmail,name/fullName,suspended,archived,orgUnitPath,lastLoginTime)",
                  **({"pageToken": page} if page else {})}
        resp = http.get(DIRECTORY, params=params, headers={"Authorization": f"Bearer {token}"}, timeout=30)
        if resp.status_code != 200:
            raise CheckError(_refused(resp, admin))
        body = resp.json()
        for u in body.get("users") or []:
            out.append({"email": str(u.get("primaryEmail") or "").lower(), "name": (u.get("name") or {}).get("fullName", ""),
                        "suspended": bool(u.get("suspended") or u.get("archived")), "unit": u.get("orgUnitPath") or "/",
                        "last_login": u.get("lastLoginTime") or ""})
        page = body.get("nextPageToken")
        if not page:
            break
    return out


def check(by: str) -> dict:
    cfg = config()
    people = _blackbaud()
    canvas = _canvas()
    google = _google(cfg["google_admin"])
    canvas_by_email = {c["email"]: c for c in canvas if c["email"]}
    canvas_by_sis = {c["sis"]: c for c in canvas if c["sis"]}
    google_by_email = {g["email"]: g for g in google or []}
    rows, matched_canvas, matched_google = [], set(), set()
    for key, p in people.items():
        c = canvas_by_email.get(p["email"]) or next((canvas_by_sis[i] for i in p["ids"] if i in canvas_by_sis), None)
        g = google_by_email.get(p["email"]) if p["email"] else None
        if c:
            matched_canvas.add(c["id"])
        if g:
            matched_google.add(g["email"])
        found = []
        if not c:
            found.append("no_canvas")
        if google is not None and not g:
            found.append("no_google")
        if g and g["suspended"]:
            found.append("google_suspended")
        if found:
            rows.append({"name": p["name"], "email": p["email"], "kind": p["kind"], "findings": found,
                         "canvas": bool(c), "google": ("suspended" if g["suspended"] else "active") if g else ("none" if google is not None else ""),
                         "unit": (g or {}).get("unit", "")})
    for c in canvas:
        # Only accounts the school made from its records (an SIS ID): not test, observer or admin-made ones.
        if c["id"] not in matched_canvas and c["email"] and c["sis"]:
            g = google_by_email.get(c["email"])
            rows.append({"name": c["name"], "email": c["email"], "kind": "", "findings": ["left_canvas"], "canvas": True,
                         "google": ("suspended" if g["suspended"] else "active") if g else ("none" if google is not None else ""),
                         "unit": (g or {}).get("unit", "")})
            if g:
                matched_google.add(g["email"])
                if not g["suspended"]:
                    rows[-1]["findings"].append("left_google")
    for g in google or []:
        if g["email"] not in matched_google and not g["suspended"]:
            rows.append({"name": g["name"], "email": g["email"], "kind": "", "findings": ["left_google"], "canvas": False,
                         "google": "active", "unit": g["unit"], "last_login": g["last_login"]})
    counts = {k: sum(1 for r in rows if k in r["findings"]) for k in FINDINGS}
    # Calendar links of people whose Google account is suspended or who left the
    # school's records stop working (they show students' tests).
    links_off = 0
    from . import feed

    for r in rows:
        if r["email"] and {"google_suspended", "left_canvas"} & set(r["findings"]):
            try:
                links_off += feed.turn_off(email=r["email"])
            except Exception as e:  # noqa: BLE001 - never stops the check
                current_app.logger.warning("accounts: calendar link: %s", e)
    out = {"at": _now(), "by": by, "rows": sorted(rows, key=lambda r: (r["findings"][0], r["name"].lower())), "counts": counts,
           "people": len(people), "canvas": len(canvas), "google": None if google is None else len(google),
           "calendar_links_off": links_off}
    _store().put(*LAST, out)
    return out


# --- Routes ---------------------------------------------------------------------------------------


def _admin_only(write: bool = False):
    from .desk import _csrf_ok

    if not (session.get("user") and session.get("desk")) or not ss.is_admin():
        return jsonify({"error": "forbidden", "message": "For Insights admins."}), 403
    if write and not _csrf_ok():
        return jsonify({"error": "csrf", "message": "Reload the page and try again."}), 400
    return None


@bp.route("/accounts")
def page():
    from flask import render_template

    from . import spa

    if not (session.get("user") and session.get("desk")) or not ss.is_admin():
        return render_template("message.html", title="Accounts check", message="For Insights admins."), 403
    return spa.page("accounts", "Accounts check") or render_template(
        "message.html", title="Accounts check", message="This page needs Insights' new look, which isn't built on this copy."), 200


def _service_account() -> str:
    try:
        from .google import GoogleAuth

        return GoogleAuth(current_app.extensions["http"]).email()
    except Exception:  # noqa: BLE001 - only off Google Cloud (and in tests)
        return ""


@bp.route("/api/accounts", methods=["GET", "POST"])
def api():
    refused = _admin_only(write=request.method == "POST")
    if refused:
        return refused
    if request.method == "POST":
        body = request.get_json(silent=True) or {}
        cfg = config()
        if "google_admin" in body:
            v = str(body.get("google_admin") or "").strip().lower()[:200]
            if v and "@" not in v:
                return jsonify({"error": "bad", "message": "That should be an email address."}), 400
            cfg["google_admin"] = v
        if "staff_roles" in body:
            cfg["staff_roles"] = [str(x).strip()[:60] for x in body.get("staff_roles") or [] if str(x).strip()][:12]
        try:
            _store().put(*CONFIG, cfg)
            if body.get("check"):
                return jsonify({"config": cfg, "last": check((session.get("user") or {}).get("name", ""))})
        except CheckError as e:
            return jsonify({"error": "check", "message": str(e)}), 409
        except StoreError:
            return jsonify({"error": "store", "message": "Couldn't save just now. Try again in a minute."}), 503
        except Exception as e:  # noqa: BLE001 - Canvas or Blackbaud said no
            current_app.logger.warning("accounts check: %s", e)
            return jsonify({"error": "check", "message": f"The check couldn't finish: {str(e)[:200]}"}), 502
        return jsonify({"config": cfg, "last": _store().get(*LAST)})
    cfg = config()
    return jsonify({"config": cfg, "last": _store().get(*LAST), "findings": FINDINGS, "scope": SCOPE,
                    "service_account": _service_account() if cfg.get("google_admin") or request.args.get("setup") else ""})
