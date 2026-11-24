"""JSON endpoint behind the teacher page. Reads Canvas per request; stores nothing."""

from __future__ import annotations

import time
from datetime import datetime, timezone

from flask import Blueprint, current_app, jsonify, session, url_for

from .analytics import build_insights
from .canvas import CanvasAuthError, CanvasClient, CanvasError, CanvasPermissionError
from .oauth import clear_token, current_token

bp = Blueprint("api", __name__, url_prefix="/api")


def _error(status: int, code: str, message: str, **extra):
    return jsonify({"error": code, "message": message, **extra}), status


@bp.route("/courses/<int:course_id>/insights")
def insights(course_id: int):
    if not session.get("user") or str(course_id) not in session.get("courses", {}):
        return _error(401, "launch", "Open Insights from this course's navigation in Canvas.")

    token = current_token()
    if token is None:
        return _error(401, "reauth", "Canvas needs you to sign in again.", reauth_url=url_for("oauth.start", course=course_id))

    s = current_app.config["SETTINGS"]
    client = CanvasClient(
        s.canvas_base_url,
        token,
        current_app.extensions["http"],
        sleep=current_app.extensions.get("sleep") or time.sleep,
    )
    source = current_app.extensions["source_factory"](client)
    try:
        data = source.fetch_course(course_id)
    except CanvasAuthError:
        clear_token()
        return _error(401, "reauth", "Canvas needs you to sign in again.", reauth_url=url_for("oauth.start", course=course_id))
    except CanvasPermissionError:
        return _error(403, "forbidden", "Your Canvas account can't read this course's grades and submissions.")
    except CanvasError as e:
        current_app.logger.warning("Canvas error for course %s: %s", course_id, e)
        return _error(502, "canvas", "Canvas didn't respond as expected. Try again in a minute.")

    result = build_insights(data, s.school, datetime.now(timezone.utc))
    result["school"] = {"name": s.school.name, "timezone": s.school.timezone}
    result["canvas_requests"] = client.requests_made
    return jsonify(result)
