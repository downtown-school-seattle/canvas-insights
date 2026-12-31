"""The new look: pages drawn by the React front end (frontend/).

A page that has been rebuilt asks `page("scheduler", title)` first. When the
person (or, if they haven't chosen, the school) wants the new look and the
front end has been built, that returns the shell: one HTML page that loads
the built script and style, with what every page needs (who is signed in,
the menu bar's links, the look) as JSON in the page. Otherwise it returns
None and the route draws its classic page, so a school that switches the
new look off, a person who chooses the classic look, or a copy of Insights
whose front end isn't built all keep working as before.

The menu bar's links are worked out here, from the same `nav` the classic
pages use (templates/_appnav.html), so both looks show the same links to
the same people.

`?look=classic` or `?look=new` on a page's address overrides the choice for
that page, for checking one against the other.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from flask import Blueprint, current_app, g, redirect, render_template, request, session, url_for

bp = Blueprint("spa", __name__)

# The pages with a new look: their key, and the classic page's route. The
# front end draws a page for each of these keys (frontend/src/routes.tsx).
PAGES = {"scheduler": "scheduler.page", "home": "home.page", "requests": "desk.page", "course": "web.course", "students": "profile.page",
         "support": "support.page", "recovery": "recovery.page",
         "counseling": "counseling.page", "eap": "eap.page",
         "transitions": "transitions.page", "records": "records.page",
         "attendance": "class_attendance.page", "catalog": "catalog.editor", "workload": "workload.page",
         "rollover": "rollover.page", "course_setup": "course_setup.page",
         "evals": "evals.page", "planner": "planner.page", "curriculum": "curriculum.page",
         "me": "prefs.page", "usage": "usage.page", "canvas": "canvas_tools.page",
         "blackbaud": "rosters.page", "settings": "settings.page",
         "meetings": "meetings.page", "accommodations": "accommodations.page",
         "runbook": "runbook.page", "handover": "handover.page",
         "accounts": "accounts.page", "history": "outside.page", "patterns": "patterns.page",
         "expected": "expected.page", "lifecycle": "lifecycle.page", "admits": "admits.page", "retention": "retention.page", "advisory": "advisory.page",
         "admin_tools": "admin_tools.page", "summer": "summer.page", "signatures": "signatures.page",
         "class-calendars": "class_calendars.page", "signin": "signin.page"}
# Pages made after the classic look was frozen: drawn in the new look for everyone.
NEW_ONLY = {"meetings", "accommodations", "runbook", "handover", "accounts", "history", "patterns", "expected",
            "lifecycle", "admits", "retention", "admin_tools", "advisory", "summer", "signatures", "class-calendars", "signin"}

LINKS = [
    # key, group, endpoint, text, nav flag. Grouped by the work people come to
    # do: supporting students, their courses, the year's records and planning,
    # and keeping Insights and the school's systems in order.
    ("home", "", "home.page", "Home", "home"),
    ("requests", "", "desk.page", "Requests", "requests"),
    ("students", "", "profile.page", "Students", "students"),
    ("docket", "", "docket.page", "Docket", "docket_menu"),
    ("support", "support", "support.page", "Student support", "admin"),
    ("meetings", "support", "meetings.page", "Support meetings", "meetings"),
    ("patterns", "support", "patterns.page", "Patterns", "meetings_team"),
    ("eap", "support", "eap.page", "Academic support", "eap"),
    ("recovery", "support", "recovery.page", "Work recovery", "recovery"),
    ("accommodations", "support", "accommodations.page", "Accommodations", "accommodations"),
    ("attendance", "support", "class_attendance.page", "Class attendance", "attendance"),
    ("counseling", "support", "counseling.page", "College counseling", "counseling"),
    ("advisory", "support", "advisory.page", "Advisory planner", "advisory"),
    ("curriculum", "courses", "curriculum.page", "Scope & sequence", "staff"),
    ("workload", "courses", "workload.page", "Test & project calendar", "workload"),
    ("course_setup", "courses", "course_setup.page", "Course setup", "course_setup"),
    ("rollover", "courses", "rollover.page", "Course rollover", "rollover"),
    ("catalog", "courses", "catalog.editor", "Course catalog", "catalog"),
    ("evals", "courses", "evals.page", "Course evaluations", "evals"),
    ("expected", "courses", "expected.page", "Student questions", "expected"),
    ("canvas", "courses", "canvas_tools.page", "Canvas tools", "canvas_tools"),
    ("planner", "academics", "planner.page", "4-year plan", "planner"),
    ("records", "academics", "records.page", "Academic records", "records"),
    ("transitions", "academics", "transitions.page", "Arrivals & exits", "transitions"),
    ("signin", "academics", "signin.page", "Sign-in", "signin"),
    ("admits", "academics", "admits.page", "New students from Ravenna", "admits"),
    ("scheduler", "academics", "scheduler.page", "Scheduler", "scheduler"),
    ("blackbaud", "academics", "rosters.page", "Blackbaud", "blackbaud"),
    ("summer", "admin", "summer.page", "New school year", "insights_admin"),
    ("runbook", "admin", "runbook.page", "School-year runbook", "runbook"),
    ("handover", "admin", "handover.page", "Hand over work", "handover"),
    ("admin_tools", "admin", "admin_tools.page", "Admin tools", "admin_tools"),
    ("accounts", "admin", "accounts.page", "Accounts check", "insights_admin"),
    ("lifecycle", "admin", "lifecycle.page", "Account changes", "insights_admin"),
    ("signatures", "admin", "signatures.page", "Email signatures", "signatures"),
    ("class-calendars", "admin", "class_calendars.page", "Class calendars", "class_calendars"),
    ("retention", "admin", "retention.page", "Data retention", "insights_admin"),
    ("history", "admin", "outside.page", "Changes in Canvas & Blackbaud", "insights_admin"),
]
GROUPS = {"support": "Support", "courses": "Courses", "academics": "Records", "admin": "Admin"}


def _version() -> str:
    from . import __version__

    return __version__


def _app_name() -> str:
    """What the school calls Insights (the link's name in Canvas's menu)."""
    from . import settings_store

    try:
        return settings_store.school().menu_label or "Insights"
    except Exception:  # noqa: BLE001
        return "Insights"


def _manifest_path() -> Path:
    return Path(current_app.config.get("SPA_MANIFEST") or
                Path(current_app.static_folder) / "app" / ".vite" / "manifest.json")


@lru_cache(maxsize=4)
def _read_manifest(path: str, mtime: float) -> dict | None:
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return None


def assets() -> dict | None:
    """The built script and styles, or None when the front end isn't built."""
    path = _manifest_path()
    try:
        mtime = path.stat().st_mtime
    except OSError:
        return None
    m = _read_manifest(str(path), mtime)
    entry = (m or {}).get("src/main.tsx")
    if not entry or not entry.get("file"):
        return None
    base = "/static/app/"
    return {"script": base + entry["file"], "styles": [base + c for c in entry.get("css") or []],
            "preload": [base + m[i]["file"] for i in entry.get("imports") or [] if i in m and m[i].get("file")]}


def look() -> str:
    """"new" or "classic", for this request."""
    asked = request.args.get("look")
    if asked in ("new", "classic"):
        return asked
    from . import prefs

    mine = prefs.ui().get("look", "school")
    if mine in ("new", "classic"):
        return mine
    from . import settings_store

    try:
        return "new" if settings_store.school().new_look else "classic"
    except Exception:  # noqa: BLE001 - the look never takes a page down
        return "classic"


def nonce() -> str:
    """A fresh value each request, allowed by the page's style policy: the
    front end's dialogs add one small style sheet while open (to stop the
    page scrolling behind them), which needs it."""
    import secrets

    if "csp_nonce" not in g:
        g.csp_nonce = secrets.token_urlsafe(16)
    return g.csp_nonce


def _links(nav: dict, current: str) -> list[dict]:
    out = []
    for key, group, endpoint, text, flag in LINKS:
        if not (nav.get(flag) or current == key):
            continue
        try:
            href = url_for(endpoint)
        except Exception:  # noqa: BLE001 - a missing page just isn't linked
            continue
        out.append({"key": key, "group": group, "href": href, "text": text,
                    "spa": key in PAGES})
    return out


def _canvas_url() -> str:
    """Canvas's own address, for links that open Canvas itself (a course, a gradebook)."""
    try:
        return current_app.config["SETTINGS"].canvas_base_url.rstrip("/")
    except Exception:  # noqa: BLE001
        return ""


def _docket_href() -> str:
    try:
        return url_for("docket.page")
    except Exception:  # noqa: BLE001
        return ""


def boot(current: str, title: str, extra: dict | None = None) -> dict:
    """What every new-look page needs, before it asks the API for anything."""
    from . import settings_store
    from .desk import csrf_token

    ctx: dict = {}
    current_app.update_template_context(ctx)
    nav = ctx.get("nav") or {}
    ui = ctx.get("ui") or {}
    brand = ctx.get("brand") or {}
    user = session.get("user") or {}
    name = user.get("name") or ""
    parts = name.split()
    try:
        school = settings_store.school().name
    except Exception:  # noqa: BLE001
        school = ""
    pages = {}
    for key, endpoint in PAGES.items():
        try:
            pages[key] = url_for(endpoint)
        except Exception:  # noqa: BLE001 - a page whose address has a part (a course's id)
            pass
    pages["course"] = "/courses"
    return {
        "page": current, "title": title, "school": school, "csrf": csrf_token(),
        "user": {"id": str(user.get("canvas_user_id") or ""), "name": name,
                 "initials": ((parts[0][:1] if parts else "?") + (parts[-1][:1] if len(parts) > 1 else "")).upper(),
                 "student": bool(session.get("student")), "staff": bool(session.get("staff")),
                 "admin": bool((session.get("desk") or {}).get("admin"))},
        "nav": {"links": _links(nav, current), "groups": GROUPS, "unread": nav.get("unread") or 0,
                "students": bool(nav.get("students")), "settings": bool(nav.get("settings")),
                "share": nav.get("share"), "requests": bool(nav.get("requests")),
                "docket": _docket_href() if nav.get("docket") else ""},
        "ui": ui, "brand": {"logo": brand.get("logo") or "", "name": brand.get("name") or _app_name()},
        "pages": pages, "version": _version(), "canvas_url": _canvas_url(),
        **(extra or {}),
    }


def page(current: str, title: str, extra: dict | None = None):
    """The new-look page for `current`, or None to draw the classic one."""
    if current not in PAGES or (look() != "new" and current not in NEW_ONLY):
        return None
    built = assets()
    if not built:
        return None
    data = boot(current, title, extra)
    return render_template("spa.html", boot=json.dumps(data).replace("</", "<\\/"), assets=built,
                           title=title, nonce=nonce(), school_name=data["school"], app_name=data["brand"]["name"])


# --- A view's own address (/requests/teaching) ---------------------------------------------
# The new look draws it with the page's own route (which checks who may see
# it); the classic page shows the same view after a #, and an open panel
# (?panel=absence:abc) as #absence/abc.


def _deep(key: str, rest: str):
    if look() == "new" and assets():
        return current_app.view_functions[PAGES[key]]()
    from urllib.parse import urlencode

    panel = request.args.get("panel", "")
    query = urlencode([(k, v) for k, v in request.args.items(multi=True) if k != "panel"])
    target = panel.replace(":", "/", 1) if ":" in panel else rest
    if key == "support" and panel.startswith("student:"):   # the classic page's own form
        target = "student=" + panel.split(":", 1)[1]
    return redirect(url_for(PAGES[key]) + ("?" + query if query else "") + "#" + target)


@bp.route("/requests/<path:rest>")
def requests_view(rest):
    return _deep("requests", rest)


@bp.route("/planner/<path:rest>")
def planner_view(rest):
    return _deep("planner", rest)


@bp.route("/curriculum/<path:rest>")
def curriculum_view(rest):
    return _deep("curriculum", rest)


@bp.route("/canvas/<path:rest>")
def canvas_view(rest):
    return _deep("canvas", rest)


@bp.route("/blackbaud/<path:rest>")
def blackbaud_view(rest):
    return _deep("blackbaud", rest)


@bp.route("/settings/<path:rest>")
def settings_view(rest):
    return _deep("settings", rest)


@bp.route("/evals/<path:rest>")
def evals_view(rest):
    return _deep("evals", rest)


@bp.route("/rollover/<path:rest>")
def rollover_view(rest):
    return _deep("rollover", rest)


@bp.route("/course-setup/<path:rest>")
def course_setup_view(rest):
    return _deep("course_setup", rest)


@bp.route("/attendance/<path:rest>")
def attendance_view(rest):
    return _deep("attendance", rest)


@bp.route("/records/<path:rest>")
def records_view(rest):
    return _deep("records", rest)


@bp.route("/transitions/<path:rest>")
def transitions_view(rest):
    return _deep("transitions", rest)


@bp.route("/eap/<path:rest>")
def eap_view(rest):
    return _deep("eap", rest)


@bp.route("/counseling/<path:rest>")
def counseling_view(rest):
    return _deep("counseling", rest)


@bp.route("/recovery/<path:rest>")
def recovery_view(rest):
    return _deep("recovery", rest)


@bp.route("/support/<path:rest>")
def support_view(rest):
    return _deep("support", rest)


@bp.route("/students/<path:rest>")
def students_view(rest):
    return _deep("students", rest)


@bp.route("/courses/<int:course_id>/<path:rest>")
def course_view(course_id, rest):
    if look() == "new" and assets():
        return current_app.view_functions["web.course"](course_id=course_id)
    return redirect(f"/courses/{course_id}#{rest}")
