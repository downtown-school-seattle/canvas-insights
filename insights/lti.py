"""LTI 1.3 launch: OIDC login initiation, id_token validation, and the two
documents Canvas reads to configure the tool (its public key set and its JSON
configuration).

Flow (https://www.imsglobal.org/spec/security/v1p0/#openid_connect_launch_flow):

1. Canvas sends the browser to /lti/login.
2. We send it back to Canvas's authorize endpoint with a signed ``state`` and a
   ``nonce``, and set a cookie that ties ``state`` to this browser.
3. Canvas form-posts a signed ``id_token`` to /lti/launch.
4. We verify the signature against Canvas's published keys, the audience,
   issuer, expiry, nonce, deployment and message type, then start a session.
"""

from __future__ import annotations

import base64
import hashlib
import json
import time
from urllib.parse import urlencode, urlparse

import jwt
import requests
from cryptography.hazmat.primitives import serialization
from flask import (
    Blueprint,
    Response,
    abort,
    current_app,
    jsonify,
    make_response,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from .oauth import current_token
from .security import random_token

bp = Blueprint("lti", __name__, url_prefix="/lti")

STATE_COOKIE = "lti_state"
STATE_MAX_AGE = 600  # seconds between login and launch

CLAIM = "https://purl.imsglobal.org/spec/lti/claim/"
TEACHING_ROLES = (
    "http://purl.imsglobal.org/vocab/lis/v2/membership#Instructor",
    "http://purl.imsglobal.org/vocab/lis/v2/membership/Instructor#TeachingAssistant",
    "http://purl.imsglobal.org/vocab/lis/v2/institution/person#Administrator",
    "http://purl.imsglobal.org/vocab/lis/v2/system/person#SysAdmin",
)

ADMIN_ROLES = (
    "http://purl.imsglobal.org/vocab/lis/v2/institution/person#Administrator",
    "http://purl.imsglobal.org/vocab/lis/v2/system/person#SysAdmin",
)

CUSTOM_FIELDS = {
    "canvas_course_id": "$Canvas.course.id",
    "canvas_user_id": "$Canvas.user.id",
    "canvas_root_account_id": "$Canvas.root_account.id",
    "canvas_api_domain": "$Canvas.api.domain",
    # Which installed tool this is, to build links to Insights pages that
    # open in Canvas (share.py).
    "canvas_tool_id": "$Canvas.externalTool.global_id",
    # Only filled in on an assignment's pages (AI use disclosures).
    "canvas_assignment_id": "$Canvas.assignment.id",
}
# The support view launches with this in its target link.
SUPPORT_VIEW = "view=support"
# Admin tools: a second left-hand menu item, shown by Canvas only to account
# admins and opened by Insights only for its own admins (admin_tools.py).
ADMIN_VIEW = "view=admin-tools"
# AI use disclosures: the student's form at the bottom of an assignment, and
# the teacher's switch at the bottom of its edit page.
DISCLOSURE_VIEW = "view=disclosure"
DISCLOSURE_EDIT = "view=disclosure-edit"
# Two people, on Canvas's 64x64 global navigation grid (also in
# static/support-icon.svg).
SUPPORT_ICON_PATH = (
    "M13.5 20a10.5 10.5 0 1 0 21 0a10.5 10.5 0 1 0-21 0ZM17.7 20a6.3 6.3 0 1 1 12.6 0a6.3 6.3 0 1 1-12.6 0ZM4 57V54C4 43.5 13 36 24 36S44 43.5 44 54V57H39.8V54C39.8 45.7 32.7 40.2 24 40.2S8.2 45.7 8.2 54V57ZM38 23a8 8 0 1 0 16 0a8 8 0 1 0-16 0ZM42.2 23a3.8 3.8 0 1 1 7.6 0a3.8 3.8 0 1 1-7.6 0ZM46.5 37.2C54.2 37.4 60 43.3 60 51V57H55.8V51C55.8 45.6 51.7 41.6 46.4 41.4Z"
)

# Three sliders, on the same 64x64 grid (also in static/admin-icon.svg).
ADMIN_ICON_PATH = (
    "M6 14H13V18H6ZM31 14H58V18H31ZM15 16a7 7 0 1 0 14 0a7 7 0 1 0-14 0Z"
    "M6 30H33V34H6ZM51 30H58V34H51ZM35 32a7 7 0 1 0 14 0a7 7 0 1 0-14 0Z"
    "M6 46H17V50H6ZM35 46H58V50H35ZM19 48a7 7 0 1 0 14 0a7 7 0 1 0-14 0Z"
)


class LaunchError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


class PlatformKeys:
    """Canvas's public signing keys, fetched on demand and cached briefly.

    Canvas rotates keys monthly; an unknown ``kid`` forces one refetch.
    """

    def __init__(self, url: str, http: requests.Session | None = None, ttl: int = 3600):
        self.url = url
        self.http = http or requests.Session()
        self.ttl = ttl
        self._keys: dict[str, object] = {}
        self._fetched = 0.0

    def _refresh(self) -> None:
        resp = self.http.get(self.url, timeout=10)
        resp.raise_for_status()
        keys = {}
        for jwk in resp.json().get("keys", []):
            kid = jwk.get("kid")
            if kid and jwk.get("kty") == "RSA":
                keys[kid] = jwt.algorithms.RSAAlgorithm.from_jwk(json.dumps(jwk))
        self._keys = keys
        self._fetched = time.time()

    def get(self, kid: str):
        stale = time.time() - self._fetched > self.ttl
        # An unknown kid triggers a refetch, but at most once a minute, so
        # forged launches can't make us hammer Canvas.
        unknown = kid not in self._keys and time.time() - self._fetched > 60
        if stale or unknown:
            self._refresh()
        if kid not in self._keys:
            raise LaunchError("Launch was signed with a key Canvas does not publish", 401)
        return self._keys[kid]


def _settings():
    return current_app.config["SETTINGS"]


# --- Step 1-2: login initiation -------------------------------------------


@bp.route("/login", methods=["GET", "POST"])
def login():
    s = _settings()
    params = request.values
    if params.get("iss", "").rstrip("/") != s.lti_issuer:
        abort(400, "Unknown platform issuer")
    client_id = params.get("client_id") or s.lti_client_ids[0]
    if client_id not in s.lti_client_ids:
        current_app.logger.warning("login from unknown LTI client ID %s; add it to LTI_CLIENT_ID", client_id)
        return render_template(
            "message.html",
            title="Insights doesn't recognize this Canvas installation",
            message=f"Canvas launched Insights with client ID {client_id}, which isn't in this "
            "deployment's settings. Add it to LTI_CLIENT_ID (see the setup guide) and redeploy.",
        ), 400
    if not params.get("login_hint"):
        abort(400, "Missing login_hint")

    nonce = random_token()
    binding = random_token()
    state = current_app.extensions["state_signer"].dumps({"n": nonce, "b": binding, "c": client_id})

    query = {
        "scope": "openid",
        "response_type": "id_token",
        "response_mode": "form_post",
        "prompt": "none",
        "client_id": client_id,
        "redirect_uri": s.launch_url,
        "login_hint": params["login_hint"],
        "state": state,
        "nonce": nonce,
    }
    if params.get("lti_message_hint"):
        query["lti_message_hint"] = params["lti_message_hint"]

    resp = redirect(f"{s.lti_auth_endpoint}?{urlencode(query)}", code=302)
    # SameSite=None so the cookie comes back on Canvas's cross-site form post.
    resp.set_cookie(
        STATE_COOKIE,
        binding,
        max_age=STATE_MAX_AGE,
        secure=True,
        httponly=True,
        samesite="None",
        partitioned=True,
        path="/lti/",
    )
    return resp


# --- Step 3-4: launch -----------------------------------------------------


def validate_launch(id_token: str, state: str, binding_cookie: str | None) -> dict:
    """Return the verified id_token claims or raise LaunchError."""
    s = _settings()
    if not id_token or not state:
        raise LaunchError("Missing id_token or state")

    st = current_app.extensions["state_signer"].loads(state, max_age=STATE_MAX_AGE)
    if st is None:
        raise LaunchError("Launch state is invalid or expired; open the tool again from Canvas", 401)
    if not binding_cookie or binding_cookie != st.get("b"):
        raise LaunchError(
            "This browser did not start the launch (the launch cookie is missing). "
            "If cookies are blocked for this site, allow them and open the tool again.",
            401,
        )

    try:
        kid = jwt.get_unverified_header(id_token).get("kid")
    except jwt.PyJWTError as e:
        raise LaunchError(f"Malformed id_token: {e}", 401)
    if not kid:
        raise LaunchError("id_token has no key ID", 401)
    key = current_app.extensions["platform_keys"].get(kid)

    try:
        claims = jwt.decode(
            id_token,
            key=key,
            algorithms=["RS256"],
            audience=st.get("c") or s.lti_client_ids[0],
            issuer=s.lti_issuer,
            leeway=60,
            options={"require": ["exp", "iat", "iss", "aud", "sub", "nonce"]},
        )
    except jwt.PyJWTError as e:
        raise LaunchError(f"id_token failed verification: {e}", 401)

    aud = claims["aud"]
    if isinstance(aud, list) and len(aud) > 1 and claims.get("azp") != (st.get("c") or s.lti_client_ids[0]):
        raise LaunchError("id_token azp does not match this tool", 401)
    if claims["nonce"] != st.get("n"):
        raise LaunchError("id_token nonce does not match the launch", 401)
    if claims.get(CLAIM + "version") != "1.3.0":
        raise LaunchError("Unsupported LTI version")
    if claims.get(CLAIM + "message_type") != "LtiResourceLinkRequest":
        raise LaunchError("Unsupported LTI message type")
    deployment = claims.get(CLAIM + "deployment_id")
    if not deployment:
        raise LaunchError("Missing deployment ID")
    if s.lti_deployment_ids and deployment not in s.lti_deployment_ids:
        raise LaunchError("This Canvas deployment is not allowed to use this tool", 403)
    return claims


def is_teaching_role(roles: list[str]) -> bool:
    return any(r in TEACHING_ROLES for r in roles)


@bp.route("/launch", methods=["POST"])
def launch():
    try:
        claims = validate_launch(
            request.form.get("id_token", ""),
            request.form.get("state", ""),
            request.cookies.get(STATE_COOKIE),
        )
    except LaunchError as e:
        current_app.logger.warning("launch rejected: %s", e)
        return render_template("message.html", title="Couldn't open Insights", message=str(e)), e.status

    custom = claims.get(CLAIM + "custom") or {}
    canvas_user_id = str(custom.get("canvas_user_id", "")).strip()
    target_link = claims.get(CLAIM + "target_link_uri") or ""
    from docket import bridge as docket

    if docket.is_docket_launch(target_link):
        return docket.launch(claims, custom, canvas_user_id)
    if ADMIN_VIEW in target_link:
        return _support_launch(claims, custom, canvas_user_id, admin_tools=True)
    if SUPPORT_VIEW in target_link:
        return _support_launch(claims, custom, canvas_user_id)
    if DISCLOSURE_VIEW in target_link:   # both disclosure views
        return _disclosure_launch(claims, custom, canvas_user_id, edit=DISCLOSURE_EDIT in target_link)

    course_id = str(custom.get("canvas_course_id", "")).strip()
    if not course_id.isdigit() or not canvas_user_id.isdigit():
        return (
            render_template(
                "message.html",
                title="Tool is not configured for course launches",
                message="The launch did not include the Canvas course and user IDs. "
                "Check the developer key's custom fields (see the setup guide).",
            ),
            400,
        )

    roles = claims.get(CLAIM + "roles") or []
    if not is_teaching_role(roles):
        return (
            render_template(
                "message.html",
                title="Insights is for teachers",
                message="This tool shows course-wide information, so it opens only for teachers and administrators.",
            ),
            403,
        )

    _start_session(canvas_user_id, claims)
    from .desk import remember_person

    remember_person(canvas_user_id, claims.get("name", ""), claims.get("email", ""))
    courses = dict(session.get("courses", {}))
    context = claims.get(CLAIM + "context") or {}
    courses[course_id] = {"title": context.get("title", ""), "label": context.get("label", "")}
    # Keep the cookie small: remember the five most recent courses.
    session["courses"] = dict(list(courses.items())[-5:])

    target = url_for("web.course", course_id=course_id)
    if current_token() is None:
        target = url_for("oauth.start", course=course_id)
    return _continue(target)


def _start_session(canvas_user_id: str, claims: dict) -> None:
    # A different person in the same browser starts fresh.
    if session.get("user", {}).get("canvas_user_id") != canvas_user_id:
        session.clear()
    session.permanent = True
    session["user"] = {
        "canvas_user_id": canvas_user_id,
        "name": claims.get("name", ""),
        "email": (claims.get("email") or "").lower(),
    }


def _continue(target: str):
    # Continue with a same-site navigation from our own page, so the session
    # cookie is sent on the next request in every browser.
    resp = make_response(render_template("continue.html", target=target))
    resp.delete_cookie(STATE_COOKIE, path="/lti/", secure=True, samesite="None", partitioned=True)
    return resp


def _support_launch(claims: dict, custom: dict, canvas_user_id: str, admin_tools: bool = False):
    """Canvas's left-hand menu link: Student support for admins, Requests
    (test accommodations, planned absences) for everyone. With admin_tools,
    the Admin tools menu item instead, which lands on that page and turns
    away anyone who isn't an Insights admin (or on the Ravenna list).

    Everything is read as the signed-in person, so each person sees only
    what their Canvas role can see."""
    account_id = str(custom.get("canvas_root_account_id", "")).strip()
    if not canvas_user_id.isdigit() or not account_id.isdigit():
        return (
            render_template(
                "message.html",
                title="Tool is not configured for the support view",
                message="The launch did not include the Canvas user and account IDs. "
                "Update the LTI key's configuration (see the setup guide).",
            ),
            400,
        )
    _start_session(canvas_user_id, claims)
    roles = claims.get(CLAIM + "roles") or []
    admin = any(r in ADMIN_ROLES for r in roles)
    session["desk"] = {"account_id": account_id, "admin": admin}
    session.pop("support", None)
    if admin:
        session["support"] = {"account_id": account_id}
    from .desk import remember_person

    student = any(r.endswith(("#Student", "#Learner")) for r in roles) and not admin \
        and not any(r.endswith(("#Instructor", "#Faculty", "#Staff", "#TeachingAssistant")) for r in roles)
    remember_person(canvas_user_id, claims.get("name", ""), claims.get("email", ""), student=student)
    session["student"] = student
    from docket import bridge as docket

    docket.remember_staff(roles)   # who may open Docket, from Insights' menu or its own
    from . import share

    share.remember_tool(custom)
    if admin_tools:
        from . import admin_tools as tools

        if not tools.allowed():
            return tools.refused()
        target = url_for("admin_tools.page")
        if current_token() is None:
            session["go"] = target
            return _continue(url_for("oauth.start", next="go"))
        return _continue(target)
    go = share.destination(claims.get(CLAIM + "target_link_uri") or "")
    if go:  # a link someone shared to a page in Insights
        if current_token() is None:
            session["go"] = go
            return _continue(url_for("oauth.start", next="go"))
        return _continue(go)
    # Everyone lands on Home: quick, and it points to whatever is waiting.
    # launch=1 lets Home take someone back to the page they were just on when
    # Canvas reloads (see common.js).
    target = url_for("home.page", launch=1)
    if current_token() is None:
        target = url_for("oauth.start", next="home")
    return _continue(target)


def _disclosure_launch(claims: dict, custom: dict, canvas_user_id: str, edit: bool):
    """An assignment's page in Canvas: the student's AI use disclosure form,
    or (on the edit page) the teacher's switch to require it."""
    from . import disclosures
    from .desk import remember_person

    course_id = str(custom.get("canvas_course_id", "")).strip()
    assignment_id = str(custom.get("canvas_assignment_id", "")).strip()
    if not course_id.isdigit() or not canvas_user_id.isdigit():
        return render_template("message.html", title="Tool is not configured for assignments",
                               message="The launch did not include the Canvas course and user IDs. "
                               "Update the LTI key's configuration (see the setup guide)."), 400
    roles = claims.get(CLAIM + "roles") or []
    teacher = is_teaching_role(roles)
    if not assignment_id.isdigit():   # a new assignment, not saved yet
        # (or an ungraded discussion or page, which has no assignment)
        from . import expected

        return render_template("ai_disclosure.html", off=not disclosures.is_on(), wx=expected.teachers_on(), unsaved=True, csrf="",
                               cid=int(course_id), aid=0, role="teacher" if teacher else "student", edit=edit)
    _start_session(canvas_user_id, claims)
    student = not teacher and any(r.endswith(("#Student", "#Learner")) for r in roles)
    session["student"] = student
    remember_person(canvas_user_id, claims.get("name", ""), claims.get("email", ""), student=student)
    disclosures.remember_launch(int(course_id), int(assignment_id), teacher)
    account_id = str(custom.get("canvas_root_account_id", "")).strip()
    if not session.get("desk") and account_id.isdigit():   # signing in to Canvas returns here
        session["desk"] = {"account_id": account_id, "admin": any(r in ADMIN_ROLES for r in roles)}
    target = url_for("disclosures.page", cid=int(course_id), aid=int(assignment_id), edit="1" if edit else None)
    if current_token() is None:
        session["go"] = target
        return _continue(url_for("oauth.start", next="go"))
    return _continue(target)


# --- What Canvas reads to configure the tool -------------------------------


def tool_public_jwk(private_key_pem: str) -> dict:
    private_key = serialization.load_pem_private_key(private_key_pem.encode(), password=None)
    jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(private_key.public_key()))
    thumb_src = json.dumps({"e": jwk["e"], "kty": "RSA", "n": jwk["n"]}, separators=(",", ":"), sort_keys=True)
    jwk["kid"] = base64.urlsafe_b64encode(hashlib.sha256(thumb_src.encode()).digest()).rstrip(b"=").decode()
    jwk["alg"] = "RS256"
    jwk["use"] = "sig"
    return jwk


@bp.route("/jwks")
def jwks():
    return jsonify({"keys": [current_app.extensions["tool_jwk"]]})


def build_canvas_config(tool_base_url: str, default: str = "enabled", new_tab: bool = False,
                        menu_label: str = "Insights") -> dict:
    """The LTI developer key configuration Canvas needs for this tool."""
    base = tool_base_url.rstrip("/")
    launch_url = f"{base}/lti/launch"
    placement = {
        "placement": "course_navigation",
        "message_type": "LtiResourceLinkRequest",
        "target_link_uri": launch_url,
        "text": "Insights",
        # Teachers, TAs, designers and admins only; students never see the tab.
        "visibility": "admins",
        # "enabled" shows the tab in every course where the app is installed;
        # "disabled" leaves it hidden until a teacher turns it on.
        "default": "disabled" if default == "disabled" else "enabled",
    }
    if new_tab:
        # Optional: open outside Canvas, for browsers that block cookies in
        # frames entirely. By default it opens inside Canvas.
        placement["windowTarget"] = "_blank"
    # Student support: the school-wide view, in Canvas's left-hand menu for
    # admins. It shows what the person's Canvas role can read.
    support = {
        "placement": "global_navigation",
        "message_type": "LtiResourceLinkRequest",
        "target_link_uri": f"{launch_url}?{SUPPORT_VIEW}",
        "text": menu_label,
        "visibility": "members",
        "icon_url": f"{base}/static/support-icon.svg",
        # Drawn inline by Canvas in its own menu color and size, like its
        # built-in icons (icon_url alone shows as a fixed-color image).
        "icon_svg_path_64": SUPPORT_ICON_PATH,
    }
    # Admin tools (Account changes, new students from Ravenna, data
    # retention): a second menu item that Canvas shows only to account admins.
    # Insights decides who of them gets in (admin_tools.py).
    admin_tools = {
        "placement": "global_navigation",
        "message_type": "LtiResourceLinkRequest",
        "target_link_uri": f"{launch_url}?{ADMIN_VIEW}",
        "text": "Admin tools",
        "visibility": "admins",
        "icon_url": f"{base}/static/admin-icon.svg",
        "icon_svg_path_64": ADMIN_ICON_PATH,
    }
    # AI use disclosures: at the bottom of each assignment (and quiz and
    # discussion) page for the class, and of its edit page for teachers. Pages
    # that don't ask for one shrink the space to nothing.
    disclosure_view = {
        "placement": "assignment_view",
        "message_type": "LtiResourceLinkRequest",
        "target_link_uri": f"{launch_url}?{DISCLOSURE_VIEW}",
        "text": "AI use disclosure",
        "visibility": "members",
        "launch_height": 80,
    }
    disclosure_edit = {
        "placement": "assignment_edit",
        "message_type": "LtiResourceLinkRequest",
        "target_link_uri": f"{launch_url}?{DISCLOSURE_EDIT}",
        "text": "AI use disclosure",
        "launch_height": 120,
    }
    return {
        "title": "Insights",
        "description": "Grading, feedback, missing work and Canvas blind spots for each course. "
        "Reads Canvas as the signed-in person. Stores requests, curriculum pages and 4-year plans; never grades.",
        "oidc_initiation_url": f"{base}/lti/login",
        "target_link_uri": launch_url,
        "public_jwk_url": f"{base}/lti/jwks",
        "scopes": [],
        "custom_fields": CUSTOM_FIELDS,
        "extensions": [
            {
                "platform": "canvas.instructure.com",
                "domain": urlparse(base).netloc,
                "privacy_level": "public",
                "settings": {"placements": [placement, support, admin_tools, disclosure_view, disclosure_edit]},
            }
        ],
    }


@bp.route("/config.json")
def canvas_config():
    """Paste this URL into a Canvas LTI developer key ("Enter URL")."""
    config = build_canvas_config(
        _settings().tool_base_url, request.args.get("default", "enabled"), request.args.get("new_tab") == "1",
        menu_label=_settings().school.menu_label,
    )
    return Response(json.dumps(config, indent=2), mimetype="application/json")
