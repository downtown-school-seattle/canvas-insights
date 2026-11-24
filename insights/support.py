"""The student support view: pages and JSON for the support team."""

from __future__ import annotations

import time
from datetime import datetime, timezone

from flask import Blueprint, current_app, jsonify, render_template, request, session, url_for

from . import school
from .analytics import FLAG_LABELS
from .canvas import CanvasAuthError, CanvasClient, CanvasError, CanvasPermissionError
from .lti import on_support_team
from .oauth import clear_token, current_token

bp = Blueprint("support", __name__)


def _allowed() -> bool:
    user = session.get("user") or {}
    sup = session.get("support") or {}
    # Checked on every request, so removing someone from the team takes
    # effect without waiting for their session to end.
    return bool(user and sup) and on_support_team(user.get("canvas_user_id", ""), sup.get("email", ""))


def _error(status: int, code: str, message: str, **extra):
    return jsonify({"error": code, "message": message, **extra}), status


@bp.route("/support")
def page():
    if not _allowed():
        return render_template(
            "message.html",
            title="Open Student support from Canvas",
            message="Open Student support from the left-hand menu in Canvas. It's for the student support team.",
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
        "skipped": data.skipped,
        "canvas_url": s.canvas_base_url,
        "school": {"name": s.school.name, "timezone": s.school.timezone},
    }


@bp.route("/api/support/students")
def students():
    if not _allowed():
        return _error(403, "forbidden", "Student support is for the student support team.")
    data, err = _school(fresh=request.args.get("refresh") == "1")
    if err:
        return err
    rows = [school.summary(rec) for rec in data.students.values()]
    rows.sort(key=lambda r: (-r["flagged_courses"], -r["flag_count"], r["sortable_name"].lower()))
    s = current_app.config["SETTINGS"].school
    return jsonify(
        {
            **_meta(data),
            "students": rows,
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
        return _error(403, "forbidden", "Student support is for the student support team.")
    data, err = _school(fresh=False)
    if err:
        return err
    rec = data.students.get(student_id)
    if rec is None:
        return _error(404, "missing", "That student isn't in any current course.")
    s = current_app.config["SETTINGS"].school
    return jsonify({**_meta(data), "student": school.detail(rec), "low_grade": s.low_grade_threshold})
