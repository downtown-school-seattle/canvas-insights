from __future__ import annotations

from flask import Blueprint, current_app, render_template, session

from .desk import csrf_token
from . import settings_store

bp = Blueprint("web", __name__)


@bp.route("/")
def home():
    return render_template(
        "message.html",
        title="Insights for Canvas",
        message="Open Insights from a course's navigation in Canvas.",
    )


# Not /healthz: Cloud Run reserves paths ending in "z".
@bp.route("/health")
def health():
    """Up, and which copy of Insights this is (from its own address, which isn't secret): the setup check
    asks the public address for this, to tell that it reaches this Insights."""
    import hashlib

    me = hashlib.sha256(current_app.config["SETTINGS"].tool_base_url.encode()).hexdigest()[:12]
    return {"ok": True, "insights": me}


@bp.route("/courses/<int:course_id>")
def course(course_id: int):
    launched = session.get("courses", {}).get(str(course_id))
    if not session.get("user") or launched is None:
        return render_template(
            "message.html",
            title="Open Insights from Canvas",
            message="Open Insights from this course's navigation in Canvas.",
        ), 401
    s = current_app.config["SETTINGS"]
    from . import spa

    # Inside Canvas, the course's own menu is the navigation: no menu bar.
    new = spa.page("course", launched.get("title") or "Course", {"chrome": "bare", "course": {
        "id": course_id, "title": launched.get("title") or "Course", "canvas_url": f"{s.canvas_base_url}/courses/{course_id}",
        "disclosures_on": settings_store.feature_on("disclosures")}})
    if new:
        return new
    return render_template(
        "app.html",
        course_id=course_id,
        course_title=launched.get("title") or "Course",
        canvas_course_url=f"{s.canvas_base_url}/courses/{course_id}",
        school_name=s.school.name,
        csrf=csrf_token(),
        disclosures_on=settings_store.feature_on("disclosures"),
    )
