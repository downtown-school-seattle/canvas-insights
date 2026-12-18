"""JSON endpoint behind the teacher page. Reads Canvas as the teacher; keeps
the result in memory for two minutes so filters are instant; writes nothing."""

from __future__ import annotations

import threading
import time
from collections import OrderedDict
from datetime import datetime, timezone

from flask import Blueprint, current_app, jsonify, request, session, url_for

from .settings_store import school as school_settings
from . import readiness
from .analytics import build_insights
from .canvas import CanvasAuthError, CanvasClient, CanvasError, CanvasPermissionError
from .oauth import clear_token, current_token

bp = Blueprint("api", __name__, url_prefix="/api")


def _error(status: int, code: str, message: str, **extra):
    return jsonify({"error": code, "message": message, **extra}), status


# A teacher's course, as last read from Canvas, kept in this server's memory
# for a short time so that changing a filter doesn't re-read the whole course.
# Nothing is written to disk; Refresh always reads Canvas again.
CACHE_SECONDS = 120
CACHE_MAX = 200
_cache: "OrderedDict[tuple[str, int], tuple[float, object]]" = OrderedDict()
_cache_lock = threading.Lock()


def _cached(key):
    with _cache_lock:
        hit = _cache.get(key)
        if hit and time.time() - hit[0] < CACHE_SECONDS:
            return hit
        _cache.pop(key, None)
        return None


def _remember(key, data) -> float:
    at = time.time()
    with _cache_lock:
        _cache[key] = (at, data)
        _cache.move_to_end(key)
        while len(_cache) > CACHE_MAX:
            _cache.popitem(last=False)
    return at


def forget_all() -> None:
    with _cache_lock:
        _cache.clear()


@bp.route("/courses/<int:course_id>/insights")
def insights(course_id: int):
    if not session.get("user") or str(course_id) not in session.get("courses", {}):
        return _error(401, "launch", "Open Insights from this course's navigation in Canvas.")

    token = current_token()
    if token is None:
        return _error(401, "reauth", "Canvas needs you to sign in again.", reauth_url=url_for("oauth.start", course=course_id))

    s = current_app.config["SETTINGS"]
    key = (session["user"]["canvas_user_id"], course_id)
    hit = None if request.args.get("refresh") == "1" else _cached(key)
    requests_made = 0
    if hit:
        fetched_at, data = hit
    else:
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
            # A token that was just issued and is already rejected won't be fixed
            # by signing in again; stop instead of looping through Canvas.
            if time.time() - session.get("authed_at", 0) < 120:
                current_app.logger.warning("Canvas rejected a token issued moments ago")
                return _error(502, "canvas", "Canvas rejected the sign-in it just issued. Check the API developer key "
                              "(it must be on, and its scopes must include the ones in the setup guide).")
            return _error(401, "reauth", "Canvas needs you to sign in again.", reauth_url=url_for("oauth.start", course=course_id))
        except CanvasPermissionError as e:
            current_app.logger.warning("course %s: %s", course_id, e)
            return _error(403, "forbidden", "Canvas didn't let your account read part of this course. " + str(e))
        except CanvasError as e:
            current_app.logger.warning("Canvas error for course %s: %s", course_id, e)
            return _error(502, "canvas", "Canvas didn't respond as expected. Try again in a minute.")
        if data.diff_tags_note:
            current_app.logger.warning("course %s: %s", course_id, data.diff_tags_note)
        fetched_at = _remember(key, data)
        requests_made = client.requests_made

    result = build_insights(
        data,
        school_settings(),
        datetime.now(timezone.utc),
        group=request.args.get("group") or "all",
        tag=request.args.get("tag") or "all",
        period=request.args.get("period") or None,  # None: the period in progress
    )
    # Report card readiness, for its own choice of period: by default the one
    # report cards are most likely about (one just ended, or in progress).
    result["readiness"] = readiness.check(data, request.args.get("readiness_period") or None, datetime.now(timezone.utc))
    result["generated_at"] = datetime.fromtimestamp(fetched_at, timezone.utc).isoformat()
    result["diff_tags_note"] = data.diff_tags_note
    result["school"] = {"name": school_settings().name, "timezone": school_settings().timezone}
    result["canvas_url"] = s.canvas_base_url
    result["canvas_requests"] = requests_made
    return jsonify(result)
