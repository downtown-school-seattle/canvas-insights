"""Insights for Canvas: an LTI 1.3 tool that puts what teachers, advisors,
counselors and support teams piece together from Canvas in one place.

It reads Canvas as the signed-in person and stores only what it needs (see
README.md, "How it handles student data", and store.py).
"""

from __future__ import annotations

__version__ = "1.3.0"  # keep in step with CHANGELOG.md

from datetime import timedelta

import requests
from flask import Flask, g, render_template, request, session
from werkzeug.middleware.proxy_fix import ProxyFix

from . import (api, attendance, blackbaud, veracross, branding, canvas_tools, changes, class_attendance, course_setup, rollover, workload, catalog, prefs, inbox, term_strip, disclosures, expected, schedule_adjust, spa, year, periods, feed, slack, meetings, accommodations, runbook, handover, accounts, lifecycle, admits, retention, admin_tools, advisory, summer, signatures, class_calendars, signin, tasks, outside, notes, patterns, ahead, cleanup, counseling, curriculum, desk, eap, evals, home, lti, oauth, planner,
               getting_started, profile, records, recovery, rosters, schedule_versions, scheduler, settings_page, setup_check, support, term_end, transitions, usage,
               watch, web)
from .google import make_calendar, make_drive
from .mail import make_notices
from .store import make_store
from .config import Settings
from .lti import PlatformKeys, tool_public_jwk
from .security import StateSigner, TokenBox, flask_secret
from .sources import LiveCanvasSource


SESSION_COOKIE = "__Host-insights"
LEGACY_COOKIES = ("insights_session",)


def create_app(settings: Settings | None = None, http: requests.Session | None = None) -> Flask:
    settings = settings or Settings.from_env()
    if http is None:
        http = requests.Session()
        # Student support reads many courses at once, several reads each: keep enough connections to Canvas
        # open that none has to be made afresh (a new TLS handshake every time).
        adapter = requests.adapters.HTTPAdapter(pool_connections=8, pool_maxsize=48)
        http.mount("https://", adapter)
        http.mount("http://", adapter)
    http.headers["User-Agent"] = "canvas-insights"

    app = Flask(__name__)
    # /scheduler/ and /scheduler are the same page: a reload of an address the
    # new look wrote with a trailing slash shouldn't land on Page not found.
    app.url_map.strict_slashes = False
    # Cloud Run (and most hosts) terminate HTTPS in front of the app.
    app.wsgi_app = ProxyFix(app.wsgi_app, x_proto=1, x_host=1)
    # Registered first, so it runs last: compression sees the final response.
    from . import speed

    speed.init(app)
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
        drive=make_drive(settings, http),
        notices=make_notices(settings, http),
    )

    for bp in (lti.bp, oauth.bp, api.bp, home.bp, support.bp, desk.bp, curriculum.bp, evals.bp, planner.bp,
               recovery.bp, counseling.bp, eap.bp, profile.bp, settings_page.bp, setup_check.bp, usage.bp, cleanup.bp, web.bp,
               watch.bp, scheduler.bp, schedule_versions.bp, blackbaud.bp, rosters.bp, attendance.bp, changes.bp,
               term_end.bp, branding.bp, getting_started.bp, transitions.bp, records.bp, canvas_tools.bp, class_attendance.bp, rollover.bp, course_setup.bp, workload.bp, catalog.bp, prefs.bp, inbox.bp, term_strip.bp, disclosures.bp, expected.bp, schedule_adjust.bp, year.bp, periods.bp, feed.bp, slack.bp, meetings.bp, accommodations.bp, runbook.bp, handover.bp, accounts.bp, lifecycle.bp, admits.bp, retention.bp, admin_tools.bp, advisory.bp, summer.bp, signatures.bp, class_calendars.bp, signin.bp, tasks.bp, outside.bp, notes.bp, patterns.bp, ahead.bp, veracross.bp, spa.bp):
        app.register_blueprint(bp)

    # Docket (team tasks for staff) keeps to its own folder, docket/.
    import docket

    docket.init_app(app)

    # A switched-off part of Insights: its pages say so and its API refuses.
    feature_paths = (
        ("/api/requests/absence", "absences"), ("/api/requests/bookings", "bookings"),
        ("/api/requests/assessments", "bookings"),
        ("/support", "support"), ("/api/support", "support"), ("/curriculum", "curriculum"),
        ("/api/curriculum", "curriculum"), ("/planner", "planner"), ("/api/planner", "planner"),
        ("/evals", "evals"), ("/api/evals", "evals"), ("/recovery", "recovery"), ("/api/recovery", "recovery"),
        ("/counseling", "counseling"), ("/api/counseling", "counseling"), ("/eap", "eap"), ("/api/eap", "eap"),
        ("/scheduler", "scheduler"), ("/api/scheduler", "scheduler"),
        ("/blackbaud", "blackbaud"), ("/api/blackbaud", "blackbaud"), ("/api/rosters", "blackbaud"),
        ("/api/attendance", "blackbaud"), ("/api/term-end", "blackbaud"),
        ("/feed", "calendar_feed"), ("/api/feed", "calendar_feed"),
        ("/meetings", "support"), ("/api/meetings", "support"),
        ("/accommodations", "support"), ("/api/accommodations", "support"), ("/api/notes", "support"), ("/patterns", "support"), ("/api/patterns", "support"),
    )

    @app.before_request
    def feature_switch():
        from flask import jsonify, render_template

        from . import settings_store

        path = request.path
        for prefix, name in feature_paths:
            if path == prefix or path.startswith(prefix + "/") or (prefix.endswith("absence") and path.startswith(prefix)):
                if settings_store.feature_on(name):
                    return None
                label = settings_store.FEATURES[name]
                if path.startswith("/api/"):
                    return jsonify({"error": "off", "message": f"{label} is switched off for the school."}), 404
                return render_template("message.html", title=label,
                                       message=f"{label} is switched off. An Insights admin can switch it on in Settings."), 404
        return None

    app.context_processor(prefs.context)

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

        def sees_recovery():
            # Coordinators, and anyone Home found a plan for.
            try:
                from . import settings_store

                return bool(session.get("recovery")) or settings_store.can_edit("recovery")
            except Exception:  # noqa: BLE001
                return False

        def sees_profiles():
            try:
                if session.get("student"):
                    return False
                from . import profile as prof

                return bool(session.get("profiles")) or prof._broad(prof.viewer())
            except Exception:  # noqa: BLE001
                return False

        def sees_meetings():
            try:
                from . import meetings

                if session.get("student"):
                    return False
                if meetings.team():
                    return True
                store = app.extensions["request_store"]
                return any(a.get("status") == "open" for a in store.query(meetings.ASKS, "to_id", "==", settings_store.my_id()))
            except Exception:  # noqa: BLE001
                return False

        def sees_accommodations():
            try:
                from . import accommodations

                return not session.get("student") and accommodations.sees_page()
            except Exception:  # noqa: BLE001
                return False

        def sees_team():
            try:
                from . import meetings

                return meetings.team()
            except Exception:  # noqa: BLE001
                return False

        def sees_runbook():
            try:
                from . import runbook

                if session.get("student"):
                    return False
                if runbook.editor():
                    return True
                return any(any(o.get("id") == settings_store.my_id() for o in d.get("owners") or [])
                           for d in app.extensions["request_store"].all(runbook.DUTIES) if not d.get("archived"))
            except Exception:  # noqa: BLE001
                return False

        def sees_handover():
            try:
                from . import handover

                return handover.can_use()
            except Exception:  # noqa: BLE001
                return False

        def sees_eap():
            try:
                from . import settings_store

                return bool(session.get("eap")) or settings_store.can_edit("eap")
            except Exception:  # noqa: BLE001
                return False

        def sees_counseling():
            # Counselors; students in the class years counseling works with
            # (decided by the page, which hides itself if there's nothing);
            # teachers asked for recommendation letters.
            try:
                from . import counseling

                return counseling.sees_page()
            except Exception:  # noqa: BLE001
                return False

        def sees_evals():
            # Reviewers always; teachers (their results live there); students
            # while evaluations are running.
            try:
                if not (session.get("user") and session.get("desk")):
                    return False
                if settings_store.is_reviewer() or session.get("staff") or not session.get("student"):
                    return True
                from . import evals as ev

                return ev.any_open_term()
            except Exception:  # noqa: BLE001
                return False

        def on(name):
            from . import settings_store

            try:
                return settings_store.feature_on(name)
            except Exception:  # noqa: BLE001
                return True

        def share():
            try:
                from . import share as sh

                staff = session.get("user") and session.get("desk") and not session.get("student")
                return sh.link_parts() if staff else None
            except Exception:  # noqa: BLE001
                return None

        def sees_scheduler():
            try:
                from . import scheduler

                return scheduler.can_schedule()
            except Exception:  # noqa: BLE001
                return False

        def sees_blackbaud():
            try:
                from . import rosters

                return rosters.sees_page()
            except Exception:  # noqa: BLE001
                return False

        def sees_docket():
            try:
                from docket import bridge

                return bridge.in_menu()
            except Exception:  # noqa: BLE001
                return False

        def docket_in_menu():
            """Docket in Insights' menu: always while it has no Canvas item of its own (one key)."""
            try:
                return len(current_app.config["SETTINGS"].lti_client_ids) < 2 or settings_store.school().docket_in_menu
            except Exception:  # noqa: BLE001
                return True

        launched = bool(session.get("user") and session.get("desk"))
        admin = bool((session.get("desk") or {}).get("admin"))
        try:
            brand = branding.context()
        except Exception:  # noqa: BLE001 - the look must never take a page down
            brand = {"logo": "", "color": "", "theme": ""}
        def sees_transitions():
            try:
                from . import transitions

                return transitions.can_handle()
            except Exception:  # noqa: BLE001
                return False

        def sees_advisory():
            try:
                return advisory.can_use()
            except Exception:  # noqa: BLE001
                return False

        def sees_admits():
            try:
                return admits.can_use()
            except Exception:  # noqa: BLE001
                return False

        def sees_records():
            try:
                from . import records

                return records.can_use()
            except Exception:  # noqa: BLE001
                return False

        def sees_catalog():
            try:
                return catalog.can_edit()
            except Exception:  # noqa: BLE001
                return False

        def sees_rollover():
            try:
                return rollover.sees_nav()
            except Exception:  # noqa: BLE001
                return False

        def sees_attendance():
            try:
                return class_attendance.can_use()
            except Exception:  # noqa: BLE001
                return False

        def sees_canvas_tools():
            try:
                return canvas_tools.can_use()
            except Exception:  # noqa: BLE001
                return False

        return {"brand": brand, "nav": {"transitions": launched and sees_transitions(), "records": launched and sees_records(),
                        "canvas_tools": launched and sees_canvas_tools(), "attendance": launched and on("blackbaud") and sees_attendance(), "rollover": launched and sees_rollover(), "unread": inbox.unread() if launched else 0, "course_setup": launched and sees_canvas_tools(), "workload": launched and not session.get("student"), "catalog": launched and sees_catalog(), "admin": admin and on("support"), "staff": (admin or bool(session.get("staff"))) and on("curriculum"),
                        "settings": can_change_settings(), "planner": sees_planner() and on("planner"),
                        "evals": sees_evals() and on("evals"), "home": launched,
                        "requests": on("absences") or on("bookings"),
                        "recovery": launched and on("recovery") and sees_recovery(),
                        "counseling": launched and on("counseling") and sees_counseling(),
                        "eap": launched and on("eap") and sees_eap(),
                        "students": launched and sees_profiles(), "share": share(),
                        "scheduler": launched and on("scheduler") and sees_scheduler(),
                        "blackbaud": launched and sees_blackbaud(),
                        "meetings": launched and on("support") and sees_meetings(),
                        "accommodations": launched and on("support") and sees_accommodations(),
                        "runbook": launched and sees_runbook(), "handover": launched and sees_handover(),
                        "expected": launched and not session.get("student") and settings_store.school().expected_teachers,
                        "docket": launched and sees_docket(),
                        "docket_menu": launched and sees_docket() and docket_in_menu(),
                        "insights_admin": launched and not session.get("student") and settings_store.is_admin(),
                        "admits": launched and sees_admits(),
                        "advisory": launched and sees_advisory(),
                        "signatures": launched and not session.get("student") and signatures.can_manage(),
                        "class_calendars": launched and not session.get("student") and class_calendars.can_manage(),
                        "signin": launched and not session.get("student") and signin.can_see(),
                        "admin_tools": launched and not session.get("student") and (settings_store.is_admin() or sees_admits()),
                        "meetings_team": launched and on("support") and sees_team()}}

    @app.after_request
    def count_page_opens(resp):
        if request.method == "GET" and resp.status_code == 200 and not request.path.startswith("/api/"):
            usage.record(request.path)
        return resp

    @app.after_request
    def security_headers(resp):
        # A new-look page (spa.py) allows one style sheet, by its nonce.
        style_nonce = f" 'nonce-{g.csp_nonce}'" if g.get("csp_nonce") else ""
        resp.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data:; "
            f"style-src 'self'{style_nonce}; script-src 'self'; "
            "base-uri 'none'; form-action 'self'; "
            f"frame-ancestors 'self' {settings.canvas_base_url}",
        )
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("Referrer-Policy", "no-referrer")
        for name in LEGACY_COOKIES:
            if name in request.cookies:
                resp.delete_cookie(name, secure=True, samesite="Lax")
                resp.delete_cookie(name, secure=True, samesite="None", partitioned=True)
        # Every page and answer holds someone's data or a sign-in token, so none is kept by the
        # browser, except the files meant to be shared or cached (which set their own rule).
        if not request.path.startswith(("/static/", "/school/", "/feed/", "/lti/jwks", "/lti/config.json", "/health",
                                         "/signature-assets/")) \
                and not request.path.startswith("/catalog/p/"):
            resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.errorhandler(404)
    def not_found(e):
        """A page that isn't there: a friendly word and the way home (an API
        call or a file still gets a plain 404)."""
        path = request.path
        if path.startswith(("/api/", "/static/", "/school/", "/feed/", "/docket/api/")) or not request.accept_mimetypes.accept_html:
            return e
        try:
            fun = (prefs.ui().get("surprises") != "off") and not session.get("student")
        except Exception:  # noqa: BLE001 - the 404 must never fail
            fun = False
        title = "This page is out sick today" if fun else "Page not found"
        message = "There's nothing at this address. It may have moved, or the link may be missing a part."
        return render_template("message.html", title=title, message=message, action_url="/home", action_text="Back to Home"), 404

    return app
