"""Setup check: is this copy of Insights set up right? For Insights admins.

Each line says what was checked, whether it's working, and how to fix it if
not. Nothing here changes Canvas: calls that would change something (sending
a message, new due dates, managing tags) aren't tried, only listed.
"""

from __future__ import annotations

from datetime import datetime, timezone

from flask import Blueprint, current_app, jsonify, session

from . import __version__, mail, settings_store
from .canvas import CanvasAuthError, CanvasClient, CanvasError, CanvasPermissionError, CanvasScopeError
from .oauth import current_token
from .store import StoreError

bp = Blueprint("setup_check", __name__)

LAST_RUN = ("app_meta", "nightly")  # written by the nightly job (jobs.py)
NOTICES_RUN = ("app_meta", "notices")  # written by the notices job when it sends


def _line(key, label, status, detail="", fix=""):
    return {"key": key, "label": label, "status": status, "detail": detail, "fix": fix}


def _accounts_job(store) -> dict | None:
    """The accounts job, once something would use it (Account changes switched on, or a Ravenna key)."""
    try:
        from . import admits, lifecycle

        wanted = any(lifecycle.config()["automatic"].values()) or bool(admits.key())
        last = store.get("app_meta", "accounts_job") or {}
    except Exception:  # noqa: BLE001 - never takes the check down
        return None
    if not wanted:
        return None
    when = last.get("at", "")
    if not when:
        return _line("accounts_job", "Accounts job", "warn", "No run recorded yet.",
                     "Deploy the accounts job and its schedule (docs/SETUP.md, The accounts job).")
    age = (datetime.now(timezone.utc) - datetime.fromisoformat(when.replace("Z", "+00:00"))).total_seconds() / 3600
    ok = last.get("ok", True) and age < 50
    return _line("accounts_job", "Accounts job", "ok" if ok else "warn",
                 f"Last ran {when[:16].replace('T', ' ')} UTC" + ("" if last.get("ok", True) else ", with errors") + "."
                 + "".join(f" {name.capitalize()}: {err}" for name, err in (last.get("failed") or {}).items()),
                 "" if ok else "Check the job's logs in Cloud Run (Jobs → insights-accounts).")


def _storage() -> dict:
    store = current_app.extensions["request_store"]
    try:
        stamp = datetime.now(timezone.utc).isoformat()
        store.put("app_meta", "setup-check", {"at": stamp})
        ok = (store.get("app_meta", "setup-check") or {}).get("at") == stamp
        store.delete("app_meta", "setup-check")
    except StoreError as e:
        return _line("storage", "Storage (Firestore)", "fail", str(e),
                     "Create the Firestore database in Native mode, and give the service's account the "
                     "Cloud Datastore User role (docs/SETUP.md, Storage).")
    return _line("storage", "Storage (Firestore)", "ok" if ok else "fail",
                 "Saved and read back a test record." if ok else "A test record didn't read back.")


def _canvas() -> list[dict]:
    """Read-only calls covering each Canvas API scope Insights reads with."""
    token = current_token()
    if token is None:
        return [_line("canvas", "Canvas sign-in", "fail", "You aren't signed in to Canvas through Insights.",
                      "Open Insights from Canvas's left-hand menu, then run the check again.")]
    s = current_app.config["SETTINGS"]
    client = CanvasClient(s.canvas_base_url, token, current_app.extensions["http"], max_pages=1)
    me = (session.get("user") or {}).get("canvas_user_id", "self")
    account = (session.get("desk") or {}).get("account_id", "1")
    out = [_line("canvas", "Canvas sign-in", "ok", "Insights can read Canvas as you.")]
    refused, no_role = [], []

    def try_(label, path, params=None):
        try:
            return client.get(path, {"per_page": 1, **(params or {})})
        except (CanvasAuthError, CanvasScopeError):
            refused.append(label)
        except CanvasPermissionError:
            no_role.append(label)
        except CanvasError as e:
            no_role.append(f"{label} ({e})")
        return None

    try_("your courses", "/courses")
    courses = try_("every course in the account", f"/accounts/{account}/courses", {"with_enrollments": "true"})
    try_("people in the account", f"/accounts/{account}/users")
    try_("a person's courses", f"/users/{me}/courses")
    try_("a person's profile", f"/users/{me}/profile")
    course = (courses or [{}])[0].get("id") if isinstance(courses, list) else None
    if course:
        for label, path in (("a course", ""), ("sections", "/sections"), ("enrollments", "/enrollments"),
                            ("assignments", "/assignments"), ("assignment groups", "/assignment_groups"),
                            ("grading periods", "/grading_periods"), ("submissions", "/students/submissions"),
                            ("differentiation tags", "/group_categories"), ("groups", "/groups"),
                            ("modules", "/modules"), ("pages", "/pages")):
            got = try_(label, f"/courses/{course}{path}")
            if path == "/assignments" and isinstance(got, list) and got:
                try_("one assignment", f"/courses/{course}/assignments/{got[0].get('id')}")  # What's expected
        try_("a course's people", f"/courses/{course}/users")
    if refused:
        out.append(_line("scopes", "Canvas API scopes", "fail", "Canvas refused: " + ", ".join(refused) + ".",
                         "The API developer key enforces scopes and is missing some. Add the ones in "
                         "docs/SETUP.md (step 2), save the key, then sign in again."))
    elif course:
        out.append(_line("scopes", "Canvas API scopes", "ok", "Every read Insights makes is allowed."))
    else:
        out.append(_line("scopes", "Canvas API scopes", "warn", "Couldn't find a course to test course reads on.",
                         "Run the check again as a Canvas admin."))
    if no_role:
        out.append(_line("role", "Your Canvas role", "warn", "Your Canvas role can't read: " + ", ".join(no_role) + ".",
                         "Fine for most people. Run the check as a Canvas admin to test everything."))
    out.append(_line("writes", "Canvas changes", "skip",
                     "Not tried, since they'd change Canvas: Canvas messages, new due dates, excusing work, managing tags.",
                     "If one fails in use, check its scope in docs/SETUP.md."))
    return out


def _drive_line() -> dict:
    drive = current_app.extensions.get("drive")
    if not getattr(drive, "enabled", False):
        return _line("drive", "Drive titles", "skip", "Off. Documents linked from Canvas show the link's words.",
                     "Optional: docs/SETUP.md, Drive titles.")
    from .google import DRIVE_SCOPE, GoogleError

    email = ((session.get("user") or {}).get("email") or "").strip()
    if not email:
        return _line("drive", "Drive titles", "warn", "On, but Insights doesn't know your Google account to try it.",
                     "Open Insights from Canvas again, then run the check.")
    try:
        drive.auth.delegated_token(email, DRIVE_SCOPE)
    except GoogleError as e:
        return _line("drive", "Drive titles", "fail", str(e)[:300],
                     "Add the Drive metadata scope to the web app's domain-wide delegation (docs/SETUP.md, Drive titles).")
    return _line("drive", "Drive titles", "ok", f"Insights can read Drive titles as {email}.")


def _deployment() -> list[dict]:
    s = current_app.config["SETTINGS"]
    out = []
    from .share import link_parts

    out.append(_line("link", "Canvas link to Insights", "ok", "Copy link works.") if link_parts() else
               _line("link", "Canvas link to Insights", "warn", "Copy link is hidden: Insights doesn't know its Canvas link yet.",
                     "Re-save the LTI developer key in Canvas so it sends canvas_tool_id, open Insights from the "
                     "left-hand menu, or paste the link under Links to pages."))
    cal = bool(getattr(current_app.extensions.get("calendar"), "enabled", False))
    out.append(_line("calendar", "Calendar invites", "ok" if cal else "skip",
                     "Test bookings send Google Calendar invites." if cal else "Off. Test bookings work without invites.",
                     "" if cal else "Optional: docs/SETUP.md, Calendar invites."))
    out.append(_drive_line())
    store = current_app.extensions["request_store"]
    sender = s.reminder_sender or s.calendar_organizer
    who = (f"{s.reminder_sender}" if s.reminder_sender
           else f"{s.calendar_organizer} (the calendar organizer, since REMINDER_SENDER isn't set)")
    gmail_error = mail.gmail_failing(store)
    if not sender:
        out.append(_line("email", "Summary email", "skip", "Off: no sender set.",
                         "Optional: set REMINDER_SENDER (docs/SETUP.md, Nightly job)."))
    elif not settings_store.school().teacher_reminders:
        out.append(_line("email", "Summary email", "skip", "Off in Settings → Messages and emails."))
    else:
        out.append(_line("email", "Summary email", "ok", f"Sent from {who}."))
    if sender and gmail_error:
        out.append(_line("gmail", "Sending email", "fail",
                         f"The last email from {sender} didn't go out: {gmail_error}",
                         "Usually Gmail delegation: in the Google Admin console (Security → API controls → "
                         "Manage domain-wide delegation), the nightly job's account needs "
                         "https://www.googleapis.com/auth/gmail.send, and the sender must be a real user with "
                         "Gmail. Until then teachers get Canvas messages. docs/SETUP.md, Nightly job."))
    try:
        ran = (store.get(*NOTICES_RUN) or {}).get("at", "")
    except StoreError:
        ran = ""
    if not sender:
        out.append(_line("notices", "Emails to teachers", "skip", "Off: no sender set, so teachers get Canvas messages.",
                         "Optional: set REMINDER_SENDER (docs/SETUP.md, Nightly job)."))
    elif ran:
        out.append(_line("notices", "Emails to teachers", "ok",
                         f"Teachers get an email right away. The notices job last ran {ran[:16].replace('T', ' ')} UTC."))
    else:
        out.append(_line("notices", "Emails to teachers", "warn",
                         "No emails sent yet, so teachers may be getting Canvas messages instead.",
                         "Add the notices job: python3 scripts/setup.py notices (docs/SETUP.md, Nightly job). "
                         "If it's there, this clears after the first email."))
    try:
        last = store.get(*LAST_RUN) or {}
    except StoreError:
        last = {}
    when = last.get("at", "")
    if not when:
        out.append(_line("nightly", "Nightly job", "warn", "No run recorded yet.",
                         "Deploy the nightly job and its schedule (docs/SETUP.md, Nightly job). Ignore this the day you set it up."))
    else:
        age = (datetime.now(timezone.utc) - datetime.fromisoformat(when.replace("Z", "+00:00"))).total_seconds() / 3600
        ok = last.get("ok", True) and age < 50
        failed = last.get("failed") or {}
        out.append(_line("nightly", "Nightly job", "ok" if ok else "warn",
                         f"Last ran {when[:16].replace('T', ' ')} UTC" + ("" if last.get("ok", True) else ", with errors") + "."
                         + "".join(f" {name.capitalize()}: {err}" for name, err in failed.items()),
                         "" if ok else "Check the job's logs in Cloud Run (Jobs → insights-nightly)."))
    out.append(_blackbaud())
    accounts_job = _accounts_job(store)
    if accounts_job:
        out.append(accounts_job)
    out += _optional()
    pending = settings_store.deployment_choices()
    out.append(_line("choices", "School choices kept in Insights", "warn" if pending else "ok",
                     ("Only in the deployment's settings: " + ", ".join(c["label"] for c in pending) + "."
                      ) if pending else "Every choice is kept in Insights, so a redeploy can't lose one.",
                     "Choose Keep in Insights, then you can remove SCHOOL_PROFILE (and choices in SCHOOL_SETTINGS) "
                     "from deploy/env.yaml." if pending else ""))
    return out


def _optional() -> list[dict]:
    """The parts a school may or may not use: each is skipped until it's turned on."""
    out = []
    from . import sis, slack

    if sis.choice() == "veracross":
        out.append(_line("veracross", "Veracross", "ok", "Connected; student records come from Veracross.")
                   if sis.connected() else
                   _line("veracross", "Veracross", "warn", "Chosen for student records, but not connected yet.",
                         "Settings → What Insights does → Student records: add the OAuth application's client ID and "
                         "secret, then Check the connection (docs/VERACROSS.md)."))
    c = slack.connection()
    if not c:
        out.append(_line("slack", "Slack", "skip", "Not connected (optional). Notices go by email and the bell.",
                         "Settings → Messages and links → Slack: make the app from the manifest shown there and paste its bot token."))
    elif c.get("failing"):
        out.append(_line("slack", "Slack", "fail", f"Messages to {c.get('team') or 'Slack'} stopped: {slack._say(c['failing'])}",
                         "Settings → Messages and links → Slack: reinstall the app to the workspace and paste the new bot token."))
    else:
        out.append(_line("slack", "Slack", "ok", f"Connected to {c.get('team') or 'the workspace'}."))
    out.append(_accounts_line())
    out.append(_docket_line())
    out.append(_public_line())
    for line in (_jumpcloud_line(), _ravenna_line(), _unifi_line(), _workspace_line(), _class_calendars_line(), _signin_line()):
        if line:
            out.append(line)
    return out


def _public_line() -> dict:
    """The school's public address, if there is one: it should reach this Insights, and only its public pages."""
    import hashlib

    s = current_app.config["SETTINGS"]
    if not s.public_base_url:
        return _line("public", "Public address", "skip", f"Links opened outside Canvas (the catalog for families, calendar links) use {s.tool_base_url}.",
                     "Optional: a school address for them, through a small Cloudflare Worker (docs/PUBLIC-ADDRESS.md).")
    http = current_app.extensions["http"]
    me = hashlib.sha256(s.tool_base_url.encode()).hexdigest()[:12]
    try:
        r = http.get(f"{s.public_base_url}/health", timeout=10)
        reached = r.status_code == 200 and (r.json() or {}).get("insights") == me
    except Exception:  # noqa: BLE001 - the network, or something else answering
        reached = False
    if not reached:
        return _line("public", "Public address", "fail", f"{s.public_base_url} doesn't reach this Insights, so the catalog and calendar links don't work.",
                     "Check the Worker's INSIGHTS_ORIGIN and its custom domain in Cloudflare (docs/PUBLIC-ADDRESS.md), or remove PUBLIC_BASE_URL.")
    try:
        closed = http.get(f"{s.public_base_url}/home", timeout=10, allow_redirects=False).status_code in (403, 404)
    except Exception:  # noqa: BLE001
        closed = False
    if not closed:
        return _line("public", "Public address", "warn", f"{s.public_base_url} reaches Insights, but also passes on pages meant to be opened from Canvas.",
                     "Use the Worker in deploy/cloudflare/, which passes on only the public pages (docs/PUBLIC-ADDRESS.md).")
    return _line("public", "Public address", "ok", f"The catalog and calendar links use {s.public_base_url}.")


def _accounts_line() -> dict:
    from . import accounts
    from .google import GoogleAuth, GoogleError

    try:
        admin = accounts.config().get("google_admin") or ""
    except StoreError:
        admin = ""
    if not admin:
        return _line("accounts", "Accounts check: Google", "skip", "No Google admin chosen, so it compares Canvas only.",
                     "Optional: Admin → Accounts check → Setup.")
    try:
        GoogleAuth(current_app.extensions["http"]).delegated_token(admin, accounts.SCOPE)
    except Exception as e:  # noqa: BLE001 - GoogleError, or Google not reachable at all
        e = e if isinstance(e, GoogleError) else GoogleError(f"Couldn't reach Google: {type(e).__name__}")
        return _line("accounts", "Accounts check: Google", "fail", str(e)[:300],
                     f"In the Google Admin console (Security → API controls → Manage domain-wide delegation), give the "
                     f"web app's client ID {accounts.SCOPE}, and check {admin} is a Workspace admin.")
    return _line("accounts", "Accounts check: Google", "ok", f"Insights can read the user list as {admin}.")


def _docket_line() -> dict:
    s = current_app.config["SETTINGS"]
    if not settings_store.school().docket_on:
        return _line("docket", "Docket", "skip", "Off (optional): team tasks and projects for faculty and staff.",
                     "To use it: python3 scripts/setup.py docket, then turn it on in Settings → What Insights does (docs/DOCKET.md).")
    if not (s.docket_database or s.requests_store == "memory"):
        return _line("docket", "Docket", "fail", "On, but it has no database, so it shows a 'not ready' page.",
                     "python3 scripts/setup.py docket makes it (docs/DOCKET.md).")
    try:
        from docket import bridge

        bridge.store().find("teams")
    except Exception as e:  # noqa: BLE001 - any failure to read is the answer
        return _line("docket", "Docket", "fail", f"On, but its database can't be read: {str(e)[:200]}",
                     "Give the service's account the Cloud Datastore User role, or run python3 scripts/setup.py docket again.")
    return _line("docket", "Docket", "ok", "On, and its database answers.")


def _blackbaud() -> dict:
    """Blackbaud is optional: off until its keys are set; then connected and
    renewing, or a step to finish on the Blackbaud page's Setup."""
    from . import blackbaud

    if not blackbaud.ready():
        return _line("blackbaud", "Blackbaud", "skip", "Not set up (optional).",
                     "To check Canvas against Blackbaud and record planned absences there, open "
                     "Academics → Blackbaud → Setup in Insights' menu (Insights admins), or see docs/BLACKBAUD.md.")
    try:
        conn = blackbaud.connection()
    except StoreError:
        conn = None
    if not conn:
        return _line("blackbaud", "Blackbaud", "warn", "The keys are set, but nobody has connected Blackbaud yet.",
                     "An Insights admin connects it on the Blackbaud page, Setup, step 6.")
    expires = conn.get("refresh_expires_at") or ""
    soon = False
    if expires:
        left = (datetime.fromisoformat(expires.replace("Z", "+00:00")) - datetime.now(timezone.utc)).days
        soon = left < 30
    return _line("blackbaud", "Blackbaud", "warn" if soon else "ok",
                 f"Connected as {(conn.get('user') or {}).get('name', '?')}"
                 + (f" ({conn['environment']})" if conn.get("environment") else "")
                 + (f"; the connection lapses on {expires[:10]} unless it's used before then." if expires else "."),
                 "Connect again on the Blackbaud page, Setup, before it lapses." if soon else "")


@bp.route("/api/setup/check")
def check():
    if not (session.get("user") and session.get("desk")) or not settings_store.is_admin():
        return jsonify({"error": "forbidden", "message": "Only Insights admins can run the setup check."}), 403
    lines = [_line("version", "Version", "ok", f"Insights {__version__}.", "")] + [_storage()] + _canvas() + _deployment()
    from . import getting_started

    getting_started.record_check(lines)
    return jsonify({"lines": lines, "pending": settings_store.deployment_choices()})


@bp.route("/api/setup/keep", methods=["POST"])
def keep():
    from .desk import _csrf_ok

    if not (session.get("user") and session.get("desk")) or not settings_store.is_admin():
        return jsonify({"error": "forbidden", "message": "Only Insights admins can do this."}), 403
    if not _csrf_ok():
        return jsonify({"error": "csrf", "message": "Reload the page and try again."}), 400
    who = (session.get("user") or {}).get("name", "")
    return jsonify({"kept": settings_store.keep_in_insights(who)})


def _jumpcloud_line() -> dict | None:
    """JumpCloud, once Account changes uses it for staff: the key answers, and new staff land in a group."""
    try:
        from . import lifecycle
        from .directory import DirectoryError, JumpCloud, jumpcloud_key

        cfg = lifecycle.config()
    except Exception:  # noqa: BLE001 - never takes the check down
        return None
    if not cfg.get("jumpcloud_on"):
        return None
    if not jumpcloud_key():
        return _line("jumpcloud", "JumpCloud", "fail", "Staff accounts start in JumpCloud, but there's no JumpCloud key.",
                     "In JumpCloud: Settings → Service Accounts → New, with a role that can create and suspend users. "
                     "Paste its API key on Account changes → Setup.")
    try:
        n = len(JumpCloud().users())
    except DirectoryError as e:
        return _line("jumpcloud", "JumpCloud", "fail", e.message,
                     "Check the key on Account changes → Setup: a service account's API key, with a role that can manage users.")
    except Exception as e:  # noqa: BLE001
        return _line("jumpcloud", "JumpCloud", "fail", f"Couldn't reach JumpCloud ({type(e).__name__}).", "Try again in a minute.")
    if not cfg.get("jumpcloud_groups"):
        return _line("jumpcloud", "JumpCloud", "warn", f"The key works ({n} people in JumpCloud), but new staff aren't put in a group.",
                     "Name the group that's bound to your Google Workspace directory on Account changes → Setup, so new "
                     "staff get their Google account from JumpCloud.")
    return _line("jumpcloud", "JumpCloud", "ok", f"The key works ({n} people in JumpCloud). New staff start there and JumpCloud "
                 "makes and suspends their Google accounts.")


def _unifi_line() -> dict | None:
    """UniFi Access, once Account changes keeps door access in step: the address and token answer."""
    try:
        from . import lifecycle
        from .directory import DirectoryError, UniFi, unifi_key

        cfg = lifecycle.config()
    except Exception:  # noqa: BLE001 - never takes the check down
        return None
    if not cfg.get("unifi_on"):
        return None
    if not cfg.get("unifi_url") or not unifi_key():
        return _line("unifi", "UniFi Access", "fail", "Door access is on, but its address or API token is missing.",
                     "On Account changes → Setup: UniFi Access's address (a Cloudflare Tunnel to the console's port 12445, say) "
                     "and an API token (UniFi Access → Settings → General → Advanced → API Token) that can view and edit users.")
    try:
        n = len(UniFi(cfg["unifi_url"]).users())
    except DirectoryError as e:
        return _line("unifi", "UniFi Access", "fail", e.message, "Check the address and token on Account changes → Setup.")
    except Exception as e:  # noqa: BLE001
        return _line("unifi", "UniFi Access", "fail", f"Couldn't reach UniFi Access at {cfg['unifi_url']} ({type(e).__name__}).",
                     "Insights runs outside the school's network: the console's API needs an address it can reach, like a Cloudflare Tunnel.")
    return _line("unifi", "UniFi Access", "ok", f"Reached ({n} door access users). People who join get one; leavers' are turned off.")


def _workspace_line() -> dict | None:
    """Signatures, calendars and class drives: each one's Google permission, tried with the Workspace admin."""
    try:
        from . import lifecycle
        from .directory import SCOPES

        cfg = lifecycle.config()
    except Exception:  # noqa: BLE001
        return None
    wanted = [(k, label) for k, label, on in (
        ("gmail", "signatures", cfg.get("signatures_on")),
        ("calendar", "school calendars", cfg.get("staff_calendars") or cfg.get("student_calendars")),
        ("drive", "class shared drives", cfg.get("drives_on")),
        ("transfer", "leavers' Drive handover", cfg.get("handover_to"))) if on]
    if not wanted or not cfg.get("google_on") or not cfg.get("google_admin"):
        return None
    from .google import GoogleAuth

    missing = []
    for k, label in wanted:
        try:
            GoogleAuth(current_app.extensions["http"]).delegated_token(cfg["google_admin"], SCOPES[k])
        except Exception:  # noqa: BLE001 - a refusal names the scope below
            missing.append((label, SCOPES[k]))
    if missing:
        return _line("workspace", "Signatures, calendars and drives", "fail",
                     "Google refused: " + ", ".join(label for label, _ in missing) + ".",
                     "In the Google Admin console, add to Insights' domain-wide delegation: " + ", ".join(s for _, s in missing))
    return _line("workspace", "Signatures, calendars and drives", "ok",
                 "Google allows " + ", ".join(label for _, label in wanted) + ".")


def _signin_line() -> dict | None:
    """Sign-in, once switched on: the job has run lately, and how it went."""
    try:
        from datetime import datetime, timezone

        from . import signin

        if not signin.config().get("on"):
            return None
        st = current_app.extensions["request_store"].get(*signin.STATUS) or {}
    except Exception:  # noqa: BLE001
        return None
    fix = "IT sets up the insights-signin job with  python3 scripts/setup.py signin  (docs/SETUP.md)."
    if not st.get("at"):
        return _line("signin", "Sign-in", "fail", "Switched on, but the sign-in job hasn't run yet.", fix)
    try:
        hours = (datetime.now(timezone.utc) - datetime.fromisoformat(st["at"])).total_seconds() / 3600
    except ValueError:
        hours = 0
    if st.get("error"):
        return _line("signin", "Sign-in", "fail", f"The last run stopped: {st['error']}",
                     "Check Records → Sign-in → Setup (Sign In App's key, site and groups; the Slack channel).")
    if hours > 80:
        return _line("signin", "Sign-in", "fail", f"The sign-in job last ran {int(hours)} hours ago.", fix)
    return _line("signin", "Sign-in", "ok", f"Last run ({st.get('kind', '')}) worked out {st.get('day', '')}.")


def _class_calendars_line() -> dict | None:
    """Class calendars, once switched on: the job has run lately, and how it went."""
    try:
        from datetime import datetime, timezone

        from . import class_calendars as cc

        if not cc.config().get("on"):
            return None
        st = cc.status()
    except Exception:  # noqa: BLE001
        return None
    fix = "IT sets up the insights-calendars job with  python3 scripts/setup.py calendars  (docs/SETUP.md)."
    if not st.get("at"):
        return _line("class_calendars", "Class calendars", "fail", "Switched on, but the calendars job hasn't run yet.", fix)
    try:
        hours = (datetime.now(timezone.utc) - datetime.fromisoformat(st["at"].replace("Z", "+00:00"))).total_seconds() / 3600
    except ValueError:
        hours = 0
    if hours > 30:
        return _line("class_calendars", "Class calendars", "fail", f"The calendars job last ran {int(hours)} hours ago.",
                     "Check the insights-calendars job and its schedule in Google Cloud. " + fix)
    if st.get("error") or st.get("error_count"):
        what = st.get("error") or f"{st['error_count']} people's calendars couldn't be changed, like {st['errors'][0]['email']}: {st['errors'][0]['error']}"
        return _line("class_calendars", "Class calendars", "fail", what,
                     "Most often the web app's domain-wide delegation is missing https://www.googleapis.com/auth/calendar.events.")
    return _line("class_calendars", "Class calendars", "ok",
                 f"Last run {st.get('mode', '')} took {st.get('seconds', '?')} seconds, with no problems.")


def _ravenna_line() -> dict | None:
    """Ravenna, once a key is saved: it still answers."""
    try:
        from . import admits

        if not admits.key():
            return None
        admits.Ravenna().read("/applicants", {"per_page": 1, "fieldList": "id"})
    except Exception as e:  # noqa: BLE001 - a refused key, or Ravenna down
        msg = getattr(e, "message", "") or type(e).__name__
        return _line("ravenna", "Ravenna", "fail", f"Ravenna didn't answer with the saved key: {msg}",
                     "Make a new key in Ravenna (Setup → API tokens) from an account the school owns, and paste it on "
                     "New students from Ravenna → Setup.")
    return _line("ravenna", "Ravenna", "ok", "The saved key reads Ravenna.")

