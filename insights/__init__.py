"""Insights for Canvas: an LTI 1.3 tool that shows teachers grading and
feedback status, missing work and Canvas blind spots for their course.

It reads Canvas as the signed-in person. The only things it stores are
requests (test accommodation bookings and planned absences), the
curriculum map, and settings changed on the Settings page (see store.py,
curriculum.py and settings_store.py).
"""

from __future__ import annotations

from datetime import timedelta

import requests
from flask import Flask, request
from werkzeug.middleware.proxy_fix import ProxyFix

from . import api, curriculum, desk, evals, lti, oauth, planner, settings_page, support, web
from .google import make_calendar
from .store import make_store
from .config import Settings
from .lti import PlatformKeys, tool_public_jwk
from .security import StateSigner, TokenBox, flask_secret
from .sources import LiveCanvasSource


SESSION_COOKIE = "__Host-insights"
LEGACY_COOKIES = ("insights_session",)


def create_app(settings: Settings | None = None, http: requests.Session | None = None) -> Flask:
    settings = settings or Settings.from_env()
    http = http or requests.Session()
    http.headers["User-Agent"] = "canvas-insights"

    app = Flask(__name__)
    # Cloud Run (and most hosts) terminate HTTPS in front of the app.
    app.wsgi_app = ProxyFix(app.wsgi_app, x_proto=1, x_host=1)
    app.config.update(
        SETTINGS=settings,
        SECRET_KEY=flask_secret(settings.session_secret),
        # A new name, so a cookie left by an older version (stored differently)
        # can't shadow this one. "__Host-" also ties it to this exact host.
        SESSION_COOKIE_NAME=SESSION_COOKIE,
        SESSION_COOKIE_SECURE=True,
        SESSION_COOKIE_HTTPONLY=True,
        # Canvas may show the tool inside a frame (even when it opens a new
        # tab), where browsers only send SameSite=None cookies. Partitioned
        # keeps the cookie working where third-party cookies are restricted.
        SESSION_COOKIE_SAMESITE="None",
        SESSION_COOKIE_PARTITIONED=True,
        PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
    )
    app.json.sort_keys = False  # keep views in the order they're built
    app.extensions.update(
        http=http,
        state_signer=StateSigner(settings.session_secret),
        token_box=TokenBox(settings.session_secret),
        platform_keys=PlatformKeys(settings.lti_platform_jwks_url, http),
        tool_jwk=tool_public_jwk(settings.tool_private_key_pem),
        source_factory=LiveCanvasSource,
        request_store=make_store(settings, http),
        calendar=make_calendar(settings, http),
    )

    for bp in (lti.bp, oauth.bp, api.bp, support.bp, desk.bp, curriculum.bp, evals.bp, planner.bp, settings_page.bp, web.bp):
        app.register_blueprint(bp)

    @app.context_processor
    def app_nav():
        # The links in the bar at the top of every page (templates/_appnav.html).
        from flask import session

        from . import settings_store

        def can_change_settings():
            try:
                return bool(session.get("user") and session.get("desk") and settings_store.my_areas())
            except Exception:  # noqa: BLE001 - the nav never breaks a page
                return False

        def sees_planner():
            # Students (their own plan) and the people named for it.
            try:
                if not (session.get("user") and session.get("desk")):
                    return False
                if session.get("student"):
                    return True
                return bool(settings_store.can_edit("planner") or
                            settings_store.my_id() in settings_store.editor_ids("advisors"))
            except Exception:  # noqa: BLE001
                return False

        def sees_evals():
            # Reviewers always; teachers (their results live there); students
            # while evaluations are running.
            try:
                if not (session.get("user") and session.get("desk")):
                    return False
                if settings_store.is_reviewer() or session.get("staff"):
                    return True
                from . import evals as ev

                return bool(session.get("student")) and ev.any_open_term()
            except Exception:  # noqa: BLE001
                return False

        admin = bool((session.get("desk") or {}).get("admin"))
        return {"nav": {"admin": admin, "staff": admin or bool(session.get("staff")),
                        "settings": can_change_settings(), "planner": sees_planner(), "evals": sees_evals()}}

    @app.after_request
    def security_headers(resp):
        resp.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; "
            "base-uri 'none'; form-action 'self'; "
            f"frame-ancestors 'self' {settings.canvas_base_url}",
        )
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("Referrer-Policy", "no-referrer")
        for name in LEGACY_COOKIES:
            if name in request.cookies:
                resp.delete_cookie(name, secure=True, samesite="Lax")
                resp.delete_cookie(name, secure=True, samesite="None", partitioned=True)
        if request.path.startswith(("/api/", "/courses/", "/support", "/requests", "/curriculum", "/evals", "/planner", "/settings", "/lti/launch", "/oauth/")):
            resp.headers["Cache-Control"] = "no-store"
        return resp

    return app
