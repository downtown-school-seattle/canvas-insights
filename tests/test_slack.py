"""Slack: an admin connects the school's workspace; staff get notices as Slack
messages as well as email, or instead of it; students never do."""

import json

import requests

from insights import mail, slack

from .fake_canvas import TEACHER_ID
from .test_desk import ADMIN_ROLE, DEVON, STUDENT_ROLE, Person, desk_app, future, plan  # noqa: F401
from .test_notices import FakeNotices


class FakeSlack(requests.adapters.BaseAdapter):
    def __init__(self):
        super().__init__()
        self.people = {"taylor@school.test": "U1TAYLOR"}
        self.sent: list[dict] = []
        self.token = "xoxb-good"
        self.lookups = 0

    def send(self, request, **kwargs):
        method = request.url.rsplit("/", 1)[-1]
        body = json.loads(request.body or "{}")
        if request.headers.get("Authorization") != f"Bearer {self.token}":
            out = {"ok": False, "error": "invalid_auth"}
        elif method == "auth.test":
            out = {"ok": True, "team": "Demo School", "url": "https://demo.slack.com/", "user": "insights"}
        elif method == "users.lookupByEmail":
            self.lookups += 1
            uid = self.people.get(body["email"])
            out = {"ok": True, "user": {"id": uid}} if uid else {"ok": False, "error": "users_not_found"}
        elif method == "chat.postMessage":
            self.sent.append(body)
            out = {"ok": True}
        else:
            out = {"ok": False, "error": "unknown_method"}
        r = requests.Response()
        r.status_code, r.url, r.request = 200, request.url, request
        r._content = json.dumps(out).encode()
        return r

    def close(self):
        pass


def _wire(app):
    fake = FakeSlack()
    app.extensions["http"].mount(slack.API, fake)
    app.extensions["notices"] = FakeNotices()
    return fake


def test_an_admin_connects_slack_and_staff_hear_there_too(desk_app, fake):
    sl = _wire(desk_app)
    teacher = Person(desk_app, fake, TEACHER_ID, ADMIN_ROLE, "taylor@school.test", "Taylor Teacher")
    student = Person(desk_app, fake, DEVON, STUDENT_ROLE, "devon@school.test", "Devon Dogwood")
    view = teacher.get("/api/slack").get_json()
    assert view["connected"] is False and "users:read.email" in view["manifest"]
    assert teacher.post("/api/slack", {"token": "not-a-token"}).status_code == 400
    assert "didn't accept" in teacher.post("/api/slack", {"token": "xoxb-wrong"}).get_json()["message"]
    view = teacher.post("/api/slack", {"token": "xoxb-good"}).get_json()
    assert view["connected"] and view["team"] == "Demo School"
    stored = desk_app.extensions["request_store"].get(*slack.DOC)
    assert "xoxb-good" not in json.dumps(stored)          # sealed
    assert teacher.post("/api/slack", {"test": True}).get_json()["sent"]
    assert sl.sent[-1]["channel"] == "U1TAYLOR" and "A test from Insights" in sl.sent[-1]["text"]
    assert student.get("/api/slack/me").status_code == 404   # never for students

    # Slack and email (the default): both.
    me = teacher.get("/api/slack/me").get_json()
    assert me["choice"] == "both" and me["found"]
    sl.sent.clear()
    fake.messages.clear()
    assert plan(student)[0].status_code == 201
    assert [m["channel"] for m in sl.sent] == ["U1TAYLOR"] and "Planned absence: Devon Dogwood" in sl.sent[0]["text"]
    assert any(o["to"] == "taylor@school.test" for o in desk_app.extensions["request_store"].all(mail.OUTBOX))

    # Slack instead of email: Slack only.
    assert teacher.post("/api/slack/me", {"choice": "slack"}).get_json()["choice"] == "slack"
    for o in desk_app.extensions["request_store"].all(mail.OUTBOX):
        desk_app.extensions["request_store"].delete(mail.OUTBOX, o["id"])
    sl.sent.clear()
    assert plan(student, start=future(14), end=future(15))[0].status_code == 201
    assert len(sl.sent) == 1
    assert not desk_app.extensions["request_store"].all(mail.OUTBOX)
    assert not any(m["recipients"] == [str(TEACHER_ID)] for m in fake.messages)
    inbox = desk_app.extensions["request_store"].query("inbox", "to_id", "==", TEACHER_ID)
    assert len(inbox) == 2                                 # the bell still has both

    # No Slack.
    teacher.post("/api/slack/me", {"choice": "off"})
    sl.sent.clear()
    assert plan(student, start=future(20), end=future(21))[0].status_code == 201
    assert sl.sent == []


def test_someone_slack_cant_find_falls_back_and_a_revoked_token_stops_slack(desk_app, fake):
    sl = _wire(desk_app)
    teacher = Person(desk_app, fake, TEACHER_ID, ADMIN_ROLE, "taylor@school.test", "Taylor Teacher")
    student = Person(desk_app, fake, DEVON, STUDENT_ROLE, "devon@school.test", "Devon Dogwood")
    teacher.post("/api/slack", {"token": "xoxb-good"})
    teacher.post("/api/slack/me", {"choice": "slack"})
    sl.people = {}                                          # not in Slack by that email
    desk_app.extensions["request_store"].put("people", str(TEACHER_ID), {
        **desk_app.extensions["request_store"].get("people", str(TEACHER_ID)), "slack_id": "", "slack_email": ""})
    assert plan(student)[0].status_code == 201
    assert sl.sent == [] and any(o["to"] == "taylor@school.test" for o in desk_app.extensions["request_store"].all(mail.OUTBOX))
    looked = sl.lookups
    plan(student, start=future(14), end=future(15))
    assert sl.lookups == looked                             # not looked for again the same day

    sl.token = "xoxb-other"                                 # the app was uninstalled
    sl.people = {"taylor@school.test": "U1TAYLOR"}
    with desk_app.test_request_context():
        try:
            slack.call("chat.postMessage", {"channel": "U1TAYLOR", "text": "x"})
        except slack.SlackError as e:
            assert e.code == "invalid_auth"
        assert slack.on() is False
    assert "didn't accept" in teacher.get("/api/slack").get_json()["failing"]
