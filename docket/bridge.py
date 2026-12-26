"""Between Docket and Insights. Nothing else in this folder knows about Canvas.

Who may use Docket:

- **Faculty and staff only.** Decided when someone opens Insights or Docket
  from Canvas, from the roles Canvas signs into the launch: any admin role, or
  a teaching or staff role held by someone who isn't also a student. Students,
  observers (families) and anyone Canvas doesn't vouch for are refused.
- **Docket admins are the Insights admins named on the Settings page** (or in
  INSIGHTS_ADMINS). Holding an admin role in Canvas isn't enough: at some
  schools every member of staff does.
- People are known by the email Canvas has for them, tied to their Canvas
  user id the first time, so changing an email in Canvas can't turn one
  person into another.

The first visit puts someone on Docket's people list. An admin can take them
off it, and they stay off.
"""

from __future__ import annotations

import base64
import hmac
import json
import logging
import re
from pathlib import Path
from urllib.parse import parse_qs, quote, urlparse

from flask import Blueprint, current_app, g, redirect, render_template, request, session, url_for

from insights import settings_store
from insights.store import StoreError

from .docket import Docket, send_reminders
from .integrations import Calendar, Hooks, Slack, TokenBox
from .model import Forbidden, Invalid
from .school import GoogleGroups, NoGroups, User, audit
from .store import FirestoreStore, MemoryStore

log = logging.getLogger(__name__)
pages = Blueprint("docket", __name__, template_folder="templates")

TITLE = "Docket"
VIEW = "view=docket"             # in the launch address of Docket's item in Canvas's menu
LINK = ("app_meta", "docket_link")  # which installed tool that is, for links that open in Canvas
STAFF = ("#Administrator", "#SysAdmin", "#Instructor", "#Faculty", "#Staff")
ADMIN = ("#Administrator", "#SysAdmin")
STUDENT = ("#Student", "#Learner")
SAFE_PATH = re.compile(r"/docket(/[A-Za-z0-9_./-]*)?(\?[A-Za-z0-9_=&%.+-]*)?")


# --- Who's here ------------------------------------------------------------------------------


def is_staff(roles) -> bool:
    """Whether a Canvas launch's roles are a member of faculty or staff."""
    roles = [str(r) for r in roles or []]
    if any(r.endswith(ADMIN) for r in roles):
        return True
    return any(r.endswith(STAFF) for r in roles) and not any(r.endswith(STUDENT) for r in roles)


def remember_staff(roles) -> None:
    """Called on every launch from Canvas's left-hand menu (lti.py)."""
    session["docket_staff"] = is_staff(roles)


def on() -> bool:
    return bool(settings_store.school().docket_on)


def ready() -> bool:
    s = current_app.config["SETTINGS"]
    return bool(s.docket_database) or s.requests_store == "memory"


def signed_in() -> bool:
    return bool(session.get("user") and session.get("desk") and session.get("docket_staff") and not session.get("student"))


def in_menu() -> bool:
    """Whether Insights' own menu links to Docket for this person."""
    return on() and ready() and signed_in()


def is_admin() -> bool:
    """A named Insights admin. Unlike settings_store.is_admin(), never every
    Canvas admin when nobody has been named yet."""
    return settings_store.my_id() in settings_store.admin_ids()


# --- Docket's parts, made once per app ----------------------------------------------------------


def _part(name: str, make):
    parts = current_app.extensions.setdefault("docket", {})
    if name not in parts:
        parts[name] = make()
    return parts[name]


def _google_auth():
    from insights.google import GoogleAuth

    return _part("auth", lambda: GoogleAuth(current_app.extensions["http"]))


def store():
    s = current_app.config["SETTINGS"]

    def make():
        if s.requests_store == "memory":
            return MemoryStore()
        if not s.docket_database:
            raise StoreError("DOCKET_DATABASE isn't set")
        return FirestoreStore(current_app.extensions["http"], _google_auth(), s.gcp_project, s.docket_database)
    return _part("store", make)


def groups():
    if current_app.config["SETTINGS"].requests_store == "memory":
        return _part("groups", NoGroups)
    return _part("groups", lambda: GoogleGroups(current_app.extensions["http"], _google_auth().token))


def calendar() -> Calendar | None:
    """Each person's own Google connection, once IT has set its client."""
    s = current_app.config["SETTINGS"]
    if not (s.docket_google_client_id and s.docket_google_client_secret):
        return _part("calendar", lambda: None)
    from insights.security import _derive

    key = base64.b64encode(_derive(s.session_secret, b"docket-google")).decode()
    return _part("calendar", lambda: Calendar(store(), s.docket_google_client_id, s.docket_google_client_secret, TokenBox(key)))


def slack() -> Slack | None:
    """The Slack app Insights is connected to (Settings, Messages and links, Slack)."""
    from insights import slack as insights_slack

    if not insights_slack.on():
        return None
    token = insights_slack._token()
    if not token:
        return None
    parts = current_app.extensions.setdefault("docket", {})
    if parts.get("slack_token") != token:
        parts["slack"], parts["slack_token"] = Slack(token), token
    return parts["slack"]


class Mail:
    """Notification emails, handed to Insights' own outbox and sent by its
    notices job from the school's address (insights/mail.py). Docket never
    gets permission to send email itself."""

    title = TITLE

    def __init__(self, app):
        self._notices, self._store = app.extensions["notices"], app.extensions["request_store"]

    def status(self) -> dict | None:
        from insights.mail import gmail_failing

        if not self._notices.enabled or gmail_failing(self._store):
            return None
        return {"address": self._notices.sender}

    def queue(self, to: str, subject: str, body: str) -> str | None:
        from insights.mail import OUTBOX, now_iso

        if not self._notices.enabled:
            return None
        return self._store.create(OUTBOX, {"to": to, "to_id": 0, "subject": " ".join(subject.split())[:180], "body": body[:8000],
                                           "reply_to": "", "created_at": now_iso(), "tries": 0})

    def flush(self, ids: list[str]) -> None:
        if ids:
            self._notices.start()  # if it can't start, the nightly job empties the outbox


def mailer() -> Mail:
    return _part("mail", lambda: Mail(current_app._get_current_object()))


# --- Docket for this person ----------------------------------------------------------------------


def base_url() -> str:
    return current_app.config["SETTINGS"].tool_base_url + "/docket"


def insights_name() -> str:
    return settings_store.school().menu_label or "Insights"


def logo() -> str:
    """The school's logo, from Insights' Settings ("" when there's none)."""
    from insights import branding

    return branding.context()["logo"]


def look() -> dict:
    """This person's appearance, chosen on Insights' Your settings."""
    from insights import prefs

    return prefs.ui()


def set_theme(value) -> None:
    """Light, dark or the device's: one choice for all of Insights, Docket included."""
    from insights import prefs

    if value not in prefs.CHOICES["theme"]:
        raise Invalid("Choose light, dark or match my device.")
    me, meta = str(session["user"]["canvas_user_id"]), current_app.extensions["request_store"]
    meta.put("people_prefs", me, {**(meta.get("people_prefs", me) or {}), "theme": value})
    session["ui"] = {**look(), "theme": value}


def school_dates() -> list[dict]:
    """The breaks, exam weeks and events an Insights admin marked on the year
    ribbon, for Docket's calendar and timeline."""
    return [{"name": n, "kind": k, "start": a, "end": b} for n, k, a, b in sorted(settings_store.school().year_marks, key=lambda m: m[2])]


def google_return() -> str:
    return base_url() + "/google/callback"


def domains(me: str) -> frozenset[str]:
    """The school's email domains: DOCKET_DOMAINS, and the person's own."""
    named = current_app.config["SETTINGS"].docket_domains
    return frozenset(named) | {me.rsplit("@", 1)[1]}


def _docket_for(address: str, admin: bool = False) -> Docket:
    roles = frozenset({"admin", "staff"} if admin else {"staff"})
    d = Docket(store(), User(address, roles), groups(), domains=domains(address))
    d.hooks = Hooks(slack(), calendar(), base_url(), d.full_name, mailer=mailer(), people=lambda a: d.people().get(a))
    return d


def docket() -> Docket:
    """Docket for the signed-in person. Call refusal() first."""
    if "docket" in g:
        return g.docket
    user = session["user"]
    me, canvas_id = user["email"].strip().lower(), str(user["canvas_user_id"])
    d = _docket_for(me, admin=is_admin())
    person = d.people().get(me)
    if person and person.get("canvas_id") not in (None, canvas_id):
        audit(me, "refused: this email belongs to another Canvas user", canvas_id)
        raise Forbidden("Docket already knows this email address as a different Canvas account. "
                        "Ask an Insights admin to check your email address in Canvas.")
    if person is None or not person.get("canvas_id"):
        d.seen()
        # On the list from the first visit, unless an admin has taken them off it.
        fresh = {"canvas_id": canvas_id, "member": (person or {}).get("member", True)}
        if user.get("name") and not (person or {}).get("name"):
            fresh["name"] = user["name"][:80]
        d.store.update("people", me, fresh)
        d._people = None
    g.docket = d
    return d


def refusal() -> tuple[str, str, int] | None:
    """Why this visit can't go ahead: (code, message, status). None when it can."""
    if not session.get("user") or not session.get("desk") or "docket_staff" not in session:
        return "signed_out", "Your sign-in has run out. Open Docket again from the left-hand menu in Canvas.", 401
    if not signed_in():
        return "staff_only", "Docket is for faculty and staff.", 403
    if not on():
        return "off", "Docket is switched off. An Insights admin can switch it on in Settings.", 404
    if not ready():
        return "not_ready", "Docket has no database yet. Whoever looks after Insights can make it (docs/DOCKET.md).", 503
    if "@" not in (session["user"].get("email") or ""):
        return "no_email", "Canvas has no email address for you, and Docket needs one. Add it in Canvas under Account, Settings.", 403
    return None


def csrf_ok() -> bool:
    sent = request.headers.get("X-CSRF-Token", "")
    return bool(session.get("csrf")) and hmac.compare_digest(sent, session["csrf"])


def daily_jobs(d: Docket) -> None:
    """The day's due-date reminders, on the first visit of the day."""
    parts = current_app.extensions.setdefault("docket", {})
    if parts.get("reminded_on") == d.today:
        return
    try:
        send_reminders(d.store, d.hooks, d.today, d.domains, d.groups)
        parts["reminded_on"] = d.today
    except Exception:  # noqa: BLE001 - reminders never stop a page
        log.exception("docket: daily jobs failed")


def send_queued_email() -> None:
    d = g.get("docket")
    try:
        mailer().flush(list(getattr(d.hooks, "queued", [])) if d is not None else [])
    except Exception:  # noqa: BLE001
        log.exception("docket: email failed")


# --- Links that open inside Canvas -------------------------------------------------------------------


def safe_path(path: str) -> str:
    """A page in Docket, or "" for anything else (another site, the API...)."""
    path = (path or "")[:500]
    if not SAFE_PATH.fullmatch(path) or "//" in path or ".." in path or path.startswith(("/docket/api", "/docket/google")):
        return ""
    return path


def canvas_link(path: str = "/docket") -> str:
    """An address in Canvas that opens this page of Docket, or "" if Canvas
    has never opened Docket or Insights from its menu."""
    from insights import share

    s = current_app.config["SETTINGS"]
    try:
        ids = current_app.extensions["request_store"].get(*LINK)
    except StoreError:
        ids = None
    if ids:
        canvas = (f"{s.canvas_base_url}/accounts/{ids['account_id']}/external_tools/{ids['tool_id']}"
                  "?launch_type=global_navigation&launch_url=")
    else:
        parts = share.link_parts()
        if not parts:
            return ""
        canvas = parts["canvas"]
    return canvas + quote(f"{s.launch_url}?{VIEW}&go={quote(path, safe='')}", safe="")


def is_docket_launch(target_link_uri: str) -> bool:
    try:
        return parse_qs(urlparse(target_link_uri).query).get("view") == ["docket"]
    except ValueError:
        return False


def launch(claims: dict, custom: dict, canvas_user_id: str):
    """Docket's own item in Canvas's left-hand menu (and links to its pages)."""
    from insights import lti
    from insights.desk import remember_person

    account = str(custom.get("canvas_root_account_id", "")).strip()
    if not canvas_user_id.isdigit() or not account.isdigit():
        return render_template("message.html", title="Docket isn't set up in Canvas yet",
                               message="Canvas didn't say who you are. Check the custom fields on Docket's "
                               "developer key (docs/DOCKET.md)."), 400
    roles = claims.get(lti.CLAIM + "roles") or []
    lti._start_session(canvas_user_id, claims)
    staff = is_staff(roles)
    session["student"] = not staff and any(str(r).endswith(STUDENT) for r in roles)
    session["desk"] = {"account_id": account, "admin": any(r in lti.ADMIN_ROLES for r in roles)}
    remember_staff(roles)
    if not staff:
        return render_template("message.html", title="Docket is for faculty and staff",
                               message="There's nothing here for students or families."), 403
    remember_person(canvas_user_id, claims.get("name", ""), claims.get("email", ""), student=False)
    raw = str(custom.get("canvas_tool_id") or "").strip()
    target = claims.get(lti.CLAIM + "target_link_uri") or ""
    go = safe_path((parse_qs(urlparse(target).query).get("go") or [""])[0])
    if raw.isdigit() and not go:
        found = {"account_id": account, "tool_id": str(int(raw) % 10**13)}  # global id -> this Canvas's own
        try:
            meta = current_app.extensions["request_store"]
            if (meta.get(*LINK) or {}) != found:
                meta.put(*LINK, found)
        except StoreError:
            pass
    return lti._continue(go or "/docket")


# --- Pages -----------------------------------------------------------------------------------------------

DIST = "docket"  # in insights/static


def bundle() -> dict | None:
    """The built screens' file names (each carries a fingerprint)."""
    try:
        return json.loads((Path(current_app.static_folder) / DIST / "manifest.json").read_text())
    except (OSError, ValueError):
        return None


def _message(title: str, text: str, status: int, **more):
    return render_template("message.html", title=title, message=text, **more), status


@pages.errorhandler(Forbidden)
def _forbidden(e):
    return _message("Docket can't open", str(e), 403)


@pages.errorhandler(StoreError)
def _no_store(e):
    log.error("docket store: %s", e)
    return _message("Docket can't open", "Docket couldn't reach its data just now. Try again in a minute.", 503)


@pages.get("/docket")
@pages.get("/docket/<path:path>")
def page(path=""):
    if path == "api" or path.startswith("api/"):
        return {"error": "Not found."}, 404
    no = refusal()
    if no and no[0] == "signed_out":
        # A link from an email or Slack: sign in through Canvas, then come back to it. Never from
        # inside a frame, where Canvas can't open and a browser that blocks cookies would go in circles.
        wanted = safe_path(request.full_path.rstrip("?")) or "/docket"
        to = canvas_link(wanted) if request.headers.get("Sec-Fetch-Dest") != "iframe" else ""
        return redirect(to) if to else _message("Open Docket from Canvas", "Open Docket from the left-hand menu in Canvas.", 401)
    if no:
        return _message("Docket", no[1], no[2])
    docket()
    from insights.desk import csrf_token

    return render_template("docket/app.html", bundle=bundle(), title=TITLE, csrf=csrf_token())


@pages.get("/docket/google/callback")
def google_callback():
    """Google sends people back here, in a tab of its own that has no Insights
    sign-in (Docket's is inside Canvas). So who it's for comes from the
    one-time state Docket kept, and the Google account must be that person's:
    nobody can connect someone else's account to themselves."""
    cal = calendar()
    if not cal:
        return _message("Google isn't set up", "Google isn't set up for Docket.", 404)
    if request.args.get("error"):
        return _message("Google wasn't connected", "Nothing changed. You can close this tab.", 200)
    try:
        who = cal.finish(request.args.get("state", ""), request.args.get("code", ""))
    except Invalid as e:
        return _message("Google wasn't connected", str(e), 400)
    audit(who, "connected Google")
    d = _docket_for(who)
    for t in d.my_tasks("assigned"):  # put what's already assigned on the new calendar
        if t.get("due") and t["status"] != "done":
            d.hooks.on("task_changed", before=t, task=t, project=t["project"], actor=who)
    return _message("Google is connected", "You can close this tab and go back to Docket.", 200)


# --- What Canvas reads to add Docket to its menu -----------------------------------------------------------

# A ticked circle, on Canvas's 64x64 menu grid.
ICON = ("M32 4C16.5 4 4 16.5 4 32s12.500 28 28 28 28-12.500 28-28S47.500 4 32 4Zm0 51.800C18.900 55.800 8.200 45.100 8.200 32"
        "S18.900 8.200 32 8.200 55.800 18.900 55.800 32 45.100 55.800 32 55.800ZM28.200 38.100 19.800 29.700l-3 3L28.200 44.100 47.600 24.700l-3-3Z")


def canvas_config(tool_base_url: str) -> dict:
    """The LTI developer key for Docket's own item in Canvas's left-hand menu.
    A key can add only one item there, and Insights uses its own."""
    from insights.lti import CUSTOM_FIELDS

    base = tool_base_url.rstrip("/")
    return {
        "title": TITLE,
        "description": "Team tasks and projects for faculty and staff.",
        "oidc_initiation_url": f"{base}/lti/login",
        "target_link_uri": f"{base}/lti/launch?{VIEW}",
        "public_jwk_url": f"{base}/lti/jwks",
        "scopes": [],
        "custom_fields": {k: v for k, v in CUSTOM_FIELDS.items()
                          if k in ("canvas_user_id", "canvas_root_account_id", "canvas_api_domain", "canvas_tool_id")},
        "extensions": [{
            "platform": "canvas.instructure.com",
            "domain": urlparse(base).netloc,
            "privacy_level": "public",
            "settings": {"placements": [{
                "placement": "global_navigation",
                "message_type": "LtiResourceLinkRequest",
                "target_link_uri": f"{base}/lti/launch?{VIEW}",
                "text": TITLE,
                # "admins" here means anyone who can manage at least one course, or course content for
                # the whole account. Students and families don't see it (and are refused if they get here).
                "visibility": "admins",
                "icon_url": f"{base}{url_for('static', filename='docket-icon.svg')}",
                "icon_svg_path_64": ICON,
            }]},
        }],
    }


@pages.get("/lti/docket.json")
def canvas_config_json():
    return canvas_config(current_app.config["SETTINGS"].tool_base_url)
