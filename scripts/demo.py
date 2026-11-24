"""Run Insights locally against a fake Canvas with invented students.

    python scripts/demo.py        # then open http://localhost:8000/demo
                                  # or /demo/support for Student support

Skips the Canvas launch (covered by the tests) and signs you straight in as a
teacher of the sample course. For trying the pages, never for production.
"""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from flask import redirect, session  # noqa: E402

from insights import create_app  # noqa: E402
from insights.config import SchoolSettings, Settings  # noqa: E402
from tests.fake_canvas import ACCOUNT_ID, API_CLIENT_ID, CANVAS, CLIENT_ID, COURSE_ID, TEACHER_ID, FakeCanvas, fake_session, make_key, pem  # noqa: E402

fake = FakeCanvas()
app = create_app(
    Settings(
        tool_base_url="http://localhost:8000",
        canvas_base_url=CANVAS,
        lti_client_id=CLIENT_ID,
        api_client_id=API_CLIENT_ID,
        api_client_secret="api-secret",
        session_secret="demo-only-" + "x" * 40,
        tool_private_key_pem=pem(make_key()),
        school=SchoolSettings(name="Demo School", section_label_pattern=r"(Block ?\d+)"),
        support_team=("taylor@school.test",),
    ),
    http=fake_session(fake),
)


@app.route("/demo")
def demo():
    session.clear()
    session["user"] = {"canvas_user_id": str(TEACHER_ID), "name": "Taylor Teacher"}
    session["courses"] = {str(COURSE_ID): {"title": "Algebra 1"}}
    session["tok"] = app.extensions["token_box"].seal(
        {"canvas_user_id": str(TEACHER_ID), "access_token": fake.access_token, "refresh_token": None,
         "expires_at": time.time() + 3600}
    )
    return redirect(f"/courses/{COURSE_ID}")


@app.route("/demo/support")
def demo_support():
    demo()
    session["support"] = {"account_id": str(ACCOUNT_ID), "email": "taylor@school.test"}
    return redirect("/support")


if __name__ == "__main__":
    app.run(port=8000)
