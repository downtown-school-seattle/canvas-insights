"""The student support view: pages and JSON, school-wide."""

from __future__ import annotations

import hmac
import secrets
import time
from datetime import datetime, timezone

from flask import Blueprint, current_app, jsonify, render_template, request, session, url_for

from . import school, tags
from .settings_store import school as school_settings
from .analytics import FLAG_LABELS
from .canvas import CanvasAuthError, CanvasClient, CanvasError, CanvasPermissionError
from .oauth import clear_token, current_token
from .store import StoreError

bp = Blueprint("support", __name__)


def _allowed() -> bool:
    # Opened from Canvas's left-hand menu; what it shows is limited by the
    # person's own Canvas permissions.
    return bool(session.get("user") and session.get("support"))


def _error(status: int, code: str, message: str, **extra):
    return jsonify({"error": code, "message": message, **extra}), status


@bp.route("/support")
def page():
    if not _allowed():
        return render_template(
            "message.html",
            title="Open Student support from Canvas",
            message="Open Student support from the left-hand menu in Canvas.",
        ), 401
    s = current_app.config["SETTINGS"]
    from . import spa

    return spa.page("support", "Student support") or render_template("support.html", school_name=school_settings().name, csrf=_csrf_token())


def _csrf_token() -> str:
    # The session cookie has to be SameSite=None to work inside Canvas, so
    # changes also need this token, which only our own page can read.
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(32)
    return session["csrf"]


def _csrf_ok() -> bool:
    sent = request.headers.get("X-CSRF-Token", "")
    return bool(session.get("csrf")) and hmac.compare_digest(sent, session["csrf"]) and request.is_json


def _school(fresh: bool):
    """The combined school data, or an error response."""
    token = current_token()
    if token is None:
        return None, _error(401, "reauth", "Canvas needs you to sign in again.", reauth_url=url_for("oauth.start", next="support"))
    s = current_app.config["SETTINGS"]
    http = current_app.extensions["http"]
    sleep = current_app.extensions.get("sleep") or time.sleep
    account_id = session["support"]["account_id"]

    def make_client():
        return CanvasClient(s.canvas_base_url, token, http, sleep=sleep)

    who = session["user"].get("name") or ""

    key = (session["user"]["canvas_user_id"], account_id)

    def build():
        data = school.build_school(make_client, account_id, school_settings(), datetime.now(timezone.utc),
                                   on_progress=lambda done, total: school.note_progress(key, done, total))
        # Students can't read their own differentiation tags, so the booking
        # form uses the ones read here (accommodation_tags.py).
        try:
            from . import accommodation_tags
            accommodation_tags.remember(current_app.extensions["request_store"], data, who)
        except Exception as e:  # never stops Student support
            current_app.logger.warning("couldn't write down differentiation tags: %s", e)
        return data

    try:
        return school.get_school(key, build, fresh=request.args.get("refresh") == "1", stale_ok=True), None
    except CanvasAuthError:
        clear_token()
        return None, _error(401, "reauth", "Canvas needs you to sign in again.", reauth_url=url_for("oauth.start", next="support"))
    except CanvasPermissionError as e:
        current_app.logger.warning("support view: %s", e)
        return None, _error(403, "forbidden", "Your Canvas account can't list the school's courses. "
                            "The student support view needs a role that can read all courses. " + str(e))
    except CanvasError as e:
        current_app.logger.warning("support view: %s", e)
        return None, _error(502, "canvas", "Canvas didn't respond as expected. Try again in a minute.")


def _meta(data: school.SchoolData) -> dict:
    s = current_app.config["SETTINGS"]
    return {
        "generated_at": datetime.fromtimestamp(data.fetched_at, timezone.utc).isoformat(),
        "stale": school.is_stale(data),
        "course_count": len(data.courses),
        "terms": school.terms(data),
        "skipped": data.skipped,
        "canvas_url": s.canvas_base_url,
        "school": {"name": school_settings().name, "timezone": school_settings().timezone},
    }


def _former_ids() -> set[int]:
    """Students the 4-year planner knows have left: marked as left by an
    admin, or in a class year that has already graduated. Canvas can keep
    them enrolled (a Health course nobody is taken out of), so Student
    support asks Insights rather than trusting enrollments alone."""
    from .planner import STUDENTS, _class_of, _today, config, year_of

    today = _today()
    graduated_by = year_of(today)
    try:
        docs = current_app.extensions["request_store"].all(STUDENTS)
        cfg = config()
    except StoreError:
        return set()
    out = set()
    for d in docs:
        sid = int(d.get("student_id") or d["id"])
        if d.get("left_on") and d["left_on"] <= today.isoformat():
            out.add(sid)
            continue
        cls = d.get("class_of") or _class_of(d.get("email", ""), cfg)
        if cls and int(cls) <= graduated_by:
            out.add(sid)
    return out


def current_only(recs) -> tuple[list[dict], int]:
    """Drop former students and the courses that don't make anyone current.

    - Courses an admin said don't count (Settings > Insights admins > Former
      students) are left out of each student's list.
    - Students the planner knows have graduated or left are left out.
    - While classes are running, a student whose only courses have ended is
      left out too (between terms, when every course has ended, nobody is)."""
    ignored = set(school_settings().not_current_courses)
    former = _former_ids()
    kept, hidden = [], 0
    for rec in recs:
        courses = [c for c in rec["courses"] if int(c.get("course_id") or 0) not in ignored]
        if not courses or rec["student_id"] in former:
            hidden += 1
            continue
        kept.append({**rec, "courses": courses} if len(courses) != len(rec["courses"]) else rec)
    if any(c.get("active", True) for r in kept for c in r["courses"]):
        still = [r for r in kept if any(c.get("active", True) for c in r["courses"])]
        hidden += len(kept) - len(still)
        kept = still
    return kept, hidden


@bp.route("/api/support/students")
def students():
    if not _allowed():
        return _error(403, "forbidden", "Open Student support from the left-hand menu in Canvas.")
    data, err = _school(fresh=request.args.get("refresh") == "1")
    if err:
        return err
    term = request.args.get("term") or None
    current, hidden = current_only(list(data.students.values()))
    picked = (school.in_term(rec, term) for rec in current)
    rows = [school.summary(rec) for rec in picked if rec]
    rows.sort(key=school.concern_order)
    s = school_settings()
    return jsonify(
        {
            **_meta(data),
            "students": rows,
            "former_hidden": hidden,
            "term": term,
            "term_course_count": sum(1 for c in data.courses if not term or c["term"] == term),
            "tags": sorted({t for r in rows for t in r["tags"]}, key=str.lower),
            "flag_labels": FLAG_LABELS,
            "thresholds": {
                "missing": s.missing_flag_threshold,
                "window_days": s.recent_window_days,
                "low_grade": s.low_grade_threshold,
                "low_summative": s.low_summative_threshold,
                "decline_points": s.decline_points,
                "decline_window": s.decline_window,
                "late": s.late_threshold,
            },
        }
    )


@bp.route("/api/support/progress")
def read_progress():
    """How far reading every course has got, for the page to show while it waits."""
    if not _allowed():
        return _error(403, "forbidden", "Open Student support from the left-hand menu in Canvas.")
    key = (session["user"]["canvas_user_id"], session["support"]["account_id"])
    return jsonify({"progress": school.progress(key)})


@bp.route("/api/support/students/<int:student_id>")
def student(student_id: int):
    if not _allowed():
        return _error(403, "forbidden", "Open Student support from the left-hand menu in Canvas.")
    data, err = _school(fresh=False)
    if err:
        return err
    rec = data.students.get(student_id)
    if rec is not None:
        ignored = set(school_settings().not_current_courses)
        courses = [c for c in rec["courses"] if int(c.get("course_id") or 0) not in ignored]
        rec = {**rec, "courses": courses} if courses else None
    if rec is None:
        return _error(404, "missing", "That student isn't in any current course.")
    s = school_settings()
    return jsonify({**_meta(data), "student": school.detail(rec), "low_grade": s.low_grade_threshold,
                    "tag_grid": tags.student_grid(data, student_id, school_settings())})


@bp.route("/api/support/readiness")
def report_cards():
    """Report card readiness for every current course, for one grading
    period (by title), from the same read as the student list."""
    if not _allowed():
        return _error(403, "forbidden", "Open Student support from the left-hand menu in Canvas.")
    data, err = _school(fresh=False)
    if err:
        return err
    from collections import Counter

    from . import readiness

    seen: list[str] = []
    for c in data.courses:
        for label in c.get("readiness") or {}:
            if label not in seen:
                seen.append(label)
    seen.sort(key=lambda label: label == "All year")
    likely = Counter(c.get("report_period") for c in data.courses if c.get("report_period"))
    period = request.args.get("period")
    if period not in seen:
        period = likely.most_common(1)[0][0] if likely else (seen[0] if seen else "All year")
    base = current_app.config["SETTINGS"].canvas_base_url
    rows = []
    for c in data.courses:
        r = (c.get("readiness") or {}).get(period)
        if r is None:
            continue
        rows.append({"course_id": c["id"], "name": c["name"], "code": c.get("code", ""), "term": c.get("term", ""),
                     "teachers": c.get("teachers") or [], "active": c.get("active", True),
                     "gradebook": f"{base}/courses/{c['id']}/gradebook", **r})
    return jsonify({**_meta(data), "period": period, "periods": seen, "rows": rows,
                    "labels": readiness.LABELS, "fix": list(readiness.FIX), "look": list(readiness.LOOK),
                    "not_in_period": sum(1 for c in data.courses if period not in (c.get("readiness") or {}))})


@bp.route("/api/support/tags")
def tag_catalog():
    if not _allowed():
        return _error(403, "forbidden", "Open Student support from the left-hand menu in Canvas.")
    data, err = _school(fresh=False)
    if err:
        return err
    return jsonify(_catalog_payload(data))


def _catalog_payload(data) -> dict:
    s = school_settings()
    need = tags.needs_tags(data, s)
    courses = {c["id"]: c["name"] for c in data.courses}
    return {**_meta(data), "tags": tags.catalog(data, need),
            "course_names": {str(k): v for k, v in courses.items()},
            "courses_needing_tags": len(need),
            "courses_not_needing": [{"course_id": c["id"], "name": c["name"], "why": tags.why_not_needed(data, s, c["id"])}
                                    for c in data.courses if c["id"] not in need],
            "active_only": s.diff_tags_active_only, "skip_pattern": s.diff_tags_skip_pattern}


@bp.route("/api/support/students/<int:student_id>/tags", methods=["POST"])
def change_tags(student_id: int):
    """Give a student a tag in some of their courses, or take it away."""
    if not _allowed():
        return _error(403, "forbidden", "Open Student support from the left-hand menu in Canvas.")
    if not _csrf_ok():
        return _error(400, "csrf", "Reload Student support and try again.")
    data, err = _school(fresh=False)
    if err:
        return err
    rec = data.students.get(student_id)
    if rec is None:
        return _error(404, "missing", "That student isn't in any current course.")
    body = request.get_json(silent=True) or {}
    name = tags.clean_name(body.get("name"))
    set_name = tags.clean_name(body.get("set"))
    if not name:
        return _error(400, "invalid", "Give the tag a name.")
    theirs = {c["course_id"] for c in rec["courses"]}

    def ids(field):
        try:
            return [int(c) for c in body.get(field) or []]
        except (TypeError, ValueError):
            return None

    add, remove = ids("add"), ids("remove")
    if add is None or remove is None or not set(add + remove) <= theirs or set(add) & set(remove):
        return _error(400, "invalid", "Those courses don't match this student's current courses.")

    s = current_app.config["SETTINGS"]
    client = CanvasClient(s.canvas_base_url, current_token(), current_app.extensions["http"],
                          sleep=current_app.extensions.get("sleep") or time.sleep)
    try:
        with data.lock:
            results = tags.change(client, data, student_id, set_name, name, add, remove)
    except CanvasAuthError:
        clear_token()
        return _error(401, "reauth", "Canvas needs you to sign in again.", reauth_url=url_for("oauth.start", next="support"))
    current_app.logger.info("tags changed for student %s by user %s: %s",
                            student_id, session["user"]["canvas_user_id"],
                            [(r["course_id"], r["action"], r["ok"]) for r in results])
    return jsonify({"results": results, "tag_grid": tags.student_grid(data, student_id, school_settings()),
                    "tags": sorted(rec["tags"], key=str.lower)})


# --- Changing a tag in every course ------------------------------------------------


def _central(action: str, work):
    """Run a school-wide tag change as the signed-in person, and log it."""
    if not _allowed():
        return _error(403, "forbidden", "Open Student support from the left-hand menu in Canvas.")
    if not _csrf_ok():
        return _error(400, "csrf", "Reload Student support and try again.")
    data, err = _school(fresh=False)
    if err:
        return err
    body = request.get_json(silent=True) or {}
    s = current_app.config["SETTINGS"]
    client = CanvasClient(s.canvas_base_url, current_token(), current_app.extensions["http"],
                          sleep=current_app.extensions.get("sleep") or time.sleep)
    try:
        with data.lock:
            out = work(client, data, body)
    except ValueError as e:
        return _error(400, "invalid", str(e))
    except CanvasAuthError:
        clear_token()
        return _error(401, "reauth", "Canvas needs you to sign in again.", reauth_url=url_for("oauth.start", next="support"))
    current_app.logger.info("tag %s by user %s: %s %s", action, session["user"]["canvas_user_id"],
                            {k: v for k, v in body.items() if k != "confirm"},
                            [(r["course_id"], r["ok"]) for r in out])
    return jsonify({"results": out, **_catalog_payload(data)})


def _known(data, key) -> list:
    where = [t for entries in data.course_tags.values() for t in entries if tags.tag_key(t["set"], t["name"]) == key]
    if not where:
        raise ValueError("That tag isn't in any current course. Refresh and try again.")
    return where


@bp.route("/api/support/tags/rename", methods=["POST"])
def rename_tag():
    def work(client, data, body):
        _known(data, str(body.get("key") or ""))
        name = tags.clean_name(body.get("name"))
        if not name:
            raise ValueError("Give the tag a name.")
        return tags.rename(client, data, body["key"], name)
    return _central("rename", work)


@bp.route("/api/support/tags/rename-set", methods=["POST"])
def rename_set():
    def work(client, data, body):
        old, new = tags.clean_name(body.get("set")), tags.clean_name(body.get("new_set"))
        if not old or not new:
            raise ValueError("Give the tag set a name.")
        results = tags.rename_set(client, data, old, new)
        if not results:
            raise ValueError("That tag set isn't in any current course.")
        return results
    return _central("set renamed", work)


@bp.route("/api/support/tags/delete", methods=["POST"])
def delete_tag():
    def work(client, data, body):
        where = _known(data, str(body.get("key") or ""))
        # The page says how many courses it will delete from; if that's
        # changed since (someone added it elsewhere), ask again.
        if body.get("confirm") != len(where):
            raise ValueError(f"That tag is now in {len(where)} courses. Reload and check before deleting.")
        return tags.delete(client, data, body["key"])
    return _central("deleted", work)


@bp.route("/api/support/tags/create", methods=["POST"])
def create_tag():
    def work(client, data, body):
        name = tags.clean_name(body.get("name"))
        set_name = tags.clean_name(body.get("set"))
        if not name:
            raise ValueError("Give the tag a name.")
        need = tags.needs_tags(data, school_settings())
        missing = [c["id"] for c in data.courses if c["id"] in need
                   and tags._find(data, c["id"], tags.tag_key(set_name, name)) is None]
        if not missing:
            raise ValueError("Every course that needs tags already has that one.")
        return tags.create(client, data, set_name, name, missing)
    return _central("created", work)
