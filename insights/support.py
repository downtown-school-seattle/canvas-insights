"""The student support view: pages and JSON, school-wide."""

from __future__ import annotations

import time
from datetime import datetime, timezone

from flask import Blueprint, current_app, jsonify, render_template, request, session, url_for

from . import school
from .analytics import FLAG_LABELS
from .canvas import CanvasAuthError, CanvasClient, CanvasError, CanvasPermissionError
from .oauth import clear_token, current_token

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
    return render_template("support.html", school_name=s.school.name)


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

    def build():
        return school.build_school(make_client, account_id, s.school, datetime.now(timezone.utc))

    key = (session["user"]["canvas_user_id"], account_id)
    try:
        return school.get_school(key, build, fresh=request.args.get("refresh") == "1"), None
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
        "course_count": len(data.courses),
        "terms": school.terms(data),
        "skipped": data.skipped,
        "canvas_url": s.canvas_base_url,
        "school": {"name": s.school.name, "timezone": s.school.timezone},
    }


@bp.route("/api/support/students")
def students():
    if not _allowed():
        return _error(403, "forbidden", "Open Student support from the left-hand menu in Canvas.")
    data, err = _school(fresh=request.args.get("refresh") == "1")
    if err:
        return err
    term = request.args.get("term") or None
    picked = (school.in_term(rec, term) for rec in data.students.values())
    rows = [school.summary(rec) for rec in picked if rec]
    rows.sort(key=school.concern_order)
    s = current_app.config["SETTINGS"].school
    return jsonify(
        {
            **_meta(data),
            "students": rows,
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


@bp.route("/api/support/students/<int:student_id>")
def student(student_id: int):
    if not _allowed():
        return _error(403, "forbidden", "Open Student support from the left-hand menu in Canvas.")
    data, err = _school(fresh=False)
    if err:
        return err
    rec = data.students.get(student_id)
    if rec is None:
        return _error(404, "missing", "That student isn't in any current course.")
    s = current_app.config["SETTINGS"].school
    return jsonify({**_meta(data), "student": school.detail(rec), "low_grade": s.low_grade_threshold})
