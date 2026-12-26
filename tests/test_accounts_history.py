"""The accounts check (Blackbaud against Canvas and Google Workspace) and the
one history of changes Insights made in Canvas and Blackbaud."""

import json

import requests

from insights import accounts, outside

from .fake_canvas import TEACHER_ID
from .test_blackbaud import admin, bbapp, connect  # noqa: F401
from .test_curriculum import INSTRUCTOR_ROLE
from .test_desk import Person


class FakeDirectory(requests.adapters.BaseAdapter):
    def __init__(self, users):
        super().__init__()
        self.users, self.auth = users, []

    def send(self, request, **kwargs):
        self.auth.append(request.headers.get("Authorization"))
        r = requests.Response()
        r.status_code, r.url, r.request = 200, request.url, request
        r._content = json.dumps({"users": self.users}).encode()
        return r

    def close(self):
        pass


def test_the_accounts_check_lists_whats_missing_and_who_has_left(bbapp, fake, admin, monkeypatch):  # noqa: F811
    assert connect(bbapp, admin).status_code == 200
    sky = bbapp.extensions["sky"]
    sky.students = [{"id": 5001, "first_name": "Ana", "last_name": "Aspen", "email": "ana@school.test", "host_id": "H1", "student_id": "S1"},
                    {"id": 5002, "first_name": "Ben", "last_name": "Birch", "email": "ben@school.test", "host_id": "H2", "student_id": "S2"},
                    {"id": 5003, "first_name": "Cy", "last_name": "Cedar", "email": "cy.new@school.test", "host_id": "H3", "student_id": "S3"}]
    sky.staff = [{"id": 6001, "first_name": "Avery", "last_name": "Admin", "email": "head@school.test"}]
    fake.account_users = [{"id": 1, "name": "Ana Aspen", "login_id": "ana@school.test", "sis_user_id": "H1"},
                          {"id": 3, "name": "Cy Cedar", "login_id": "cy@school.test", "sis_user_id": "S3"},       # matched by SIS ID
                          {"id": 4, "name": "Dee Gone", "login_id": "dee@school.test", "sis_user_id": "H9"},
                          {"id": TEACHER_ID, "name": "Avery Admin", "login_id": "head@school.test"}]
    teacher = Person(bbapp, fake, 2004, INSTRUCTOR_ROLE, "ari@school.test", "Ari Advisor")
    assert teacher.get("/api/accounts").status_code == 403

    # Without Google: Canvas only.
    last = admin.post("/api/accounts", {"check": True}).get_json()["last"]
    found = {r["email"]: r["findings"] for r in last["rows"]}
    assert found == {"ben@school.test": ["no_canvas"], "dee@school.test": ["left_canvas"]}
    assert last["google"] is None and last["people"] == 4

    # With Google, read as a Workspace admin.
    monkeypatch.setattr("insights.google.GoogleAuth.delegated_token", lambda self, subject, scope: f"tok-{subject}")
    d = FakeDirectory([{"primaryEmail": "ana@school.test", "suspended": True, "orgUnitPath": "/Students"},
                       {"primaryEmail": "head@school.test", "orgUnitPath": "/Staff"},
                       {"primaryEmail": "dee@school.test", "orgUnitPath": "/Students"},
                       {"primaryEmail": "old.teacher@school.test", "name": {"fullName": "Old Teacher"}, "orgUnitPath": "/Staff"},
                       {"primaryEmail": "gone@school.test", "suspended": True, "orgUnitPath": "/Former"}])
    bbapp.extensions["http"].mount(accounts.DIRECTORY, d)
    assert admin.post("/api/accounts", {"google_admin": "not-an-email"}).status_code == 400
    last = admin.post("/api/accounts", {"google_admin": "it@school.test", "check": True}).get_json()["last"]
    found = {r["email"]: r["findings"] for r in last["rows"]}
    assert found["ana@school.test"] == ["google_suspended"]
    assert found["ben@school.test"] == ["no_canvas", "no_google"] and found["cy.new@school.test"] == ["no_google"]
    assert found["dee@school.test"] == ["left_canvas", "left_google"]
    assert found["old.teacher@school.test"] == ["left_google"] and "gone@school.test" not in found
    assert last["counts"]["left_google"] == 2 and d.auth[0] == "Bearer tok-it@school.test"
    assert admin.get("/api/accounts").get_json()["last"]["at"] == last["at"]   # kept for next time


def test_every_canvas_change_is_in_one_history(bbapp, fake, admin):  # noqa: F811
    teacher = Person(bbapp, fake, 2004, INSTRUCTOR_ROLE, "ari@school.test", "Ari Advisor")
    with bbapp.test_request_context("/api/handover/apply"):
        from flask import session

        session["user"] = {"canvas_user_id": TEACHER_ID, "name": "Avery Admin"}
        from insights.canvas import CanvasClient

        c = CanvasClient("https://canvas.test", fake.access_token, bbapp.extensions["http"], sleep=lambda s: None)
        fake.courses[101]["sections"] = [{"id": 501, "name": "Algebra 1 - 2"}]
        c.post("/sections/501/enrollments", {"enrollment[user_id]": 2004, "enrollment[type]": "TeacherEnrollment"})
        c.post("/conversations", {"recipients[]": ["7"], "subject": "hi", "body": "x"})   # a message: not listed
    rows = bbapp.extensions["request_store"].all(outside.LOG)
    assert len(rows) == 1
    assert rows[0]["what"].startswith("Enrolled") and "as a teacher (section 501)" in rows[0]["what"]
    assert rows[0]["by"] == "Avery Admin" and rows[0]["area"] == "Hand over work" and rows[0]["href"] == "/handover"

    with bbapp.app_context():
        assert outside.describe("canvas", "DELETE", "/courses/9/enrollments/3", {"task": "inactivate"}) == "Made an enrollment inactive in course 9"
        assert outside.describe("canvas", "PUT", "/courses/9/enrollments/3/reactivate", {}) == "Switched an enrollment back on in course 9"
        assert outside.describe("blackbaud", "POST", "/v1/attendance", {}).startswith("Recorded a planned absence")
        outside.record("canvas", "POST", "/calendar_events", {})            # no request: the nightly job
    assert any(r["by"] == "Nightly job" for r in bbapp.extensions["request_store"].all(outside.LOG))

    assert teacher.get("/api/history").status_code == 403
    got = admin.get("/api/history").get_json()
    assert got["total"] == 2 and got["changes"][0]["what"] in ("Added a Canvas calendar event", rows[0]["what"])


def test_a_refusal_from_google_says_why():
    class R:
        def __init__(self, status, body):
            self.status_code, self._body = status, body

        def json(self):
            return self._body

    off = R(403, {"error": {"code": 403, "message": "Admin SDK API has not been used in project 123 before or it is disabled.",
                            "errors": [{"reason": "accessNotConfigured"}]}})
    assert "gcloud services enable admin.googleapis.com" in accounts._refused(off, "it@school.test")
    denied = R(403, {"error": {"code": 403, "message": "Not Authorized to access this resource/api", "errors": [{"reason": "forbidden"}]}})
    said = accounts._refused(denied, "it@school.test")
    assert "Not Authorized to access this resource/api" in said and "it@school.test" in said
    assert "HTTP 500" in accounts._refused(R(500, "not json"), "it@school.test")
