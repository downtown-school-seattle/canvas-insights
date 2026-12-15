"""Emails to teachers right away: queued by the app, sent by the notices job."""

import base64

import pytest

from insights import jobs, mail
from insights.google import GoogleError
from insights.store import MemoryStore

from .fake_canvas import TEACHER_ID
from .test_desk import ADMIN_ROLE, DEVON, STUDENT_ROLE, Person, desk_app, plan  # noqa: F401 - desk_app is a fixture


class FakeNotices:
    enabled = True
    sender = "forms@school.test"

    def __init__(self, ok=True):
        self.ok, self.starts = ok, 0

    def start(self):
        self.starts += 1
        return self.ok


@pytest.fixture
def notices(desk_app):
    n = FakeNotices()
    desk_app.extensions["notices"] = n
    return n


@pytest.fixture
def student(desk_app, fake):
    return Person(desk_app, fake, DEVON, STUDENT_ROLE, "devon@school.test", "Devon Dogwood")


@pytest.fixture
def teacher(desk_app, fake):
    return Person(desk_app, fake, TEACHER_ID, ADMIN_ROLE, "taylor@school.test", "Taylor Teacher")


def outbox(app):
    return app.extensions["request_store"].all(mail.OUTBOX)


def test_a_teacher_who_has_opened_insights_gets_an_email_not_a_canvas_message(teacher, student, notices, desk_app, fake):
    fake.messages.clear()
    resp, _ = plan(student)
    assert resp.status_code == 201, resp.data
    [queued] = outbox(desk_app)
    assert queued["to"] == "taylor@school.test" and queued["to_id"] == TEACHER_ID
    assert queued["subject"].startswith("Planned absence: Devon Dogwood")
    assert "approval" in queued["body"] and "Replies go to Devon Dogwood" in queued["body"]
    assert queued["reply_to"] == "devon@school.test"
    assert notices.starts == 1
    assert not any(m["recipients"] == [str(TEACHER_ID)] for m in fake.messages)


def test_a_teacher_insights_has_no_address_for_gets_a_canvas_message(student, notices, desk_app, fake):
    resp, _ = plan(student)  # the teacher has never opened Insights
    assert resp.status_code == 201
    assert outbox(desk_app) == [] and notices.starts == 0
    assert fake.messages[-1]["recipients"] == [str(TEACHER_ID)]


def test_if_the_job_cant_start_it_falls_back_to_canvas(teacher, student, desk_app, fake):
    desk_app.extensions["notices"] = FakeNotices(ok=False)
    resp, _ = plan(student)
    assert resp.status_code == 201
    assert outbox(desk_app) == []
    assert fake.messages[-1]["recipients"] == [str(TEACHER_ID)]


def test_without_a_sender_nothing_is_queued(teacher, student, desk_app, fake):
    assert not desk_app.extensions["notices"].enabled  # the test settings have no sender
    plan(student)
    assert outbox(desk_app) == [] and fake.messages[-1]["recipients"] == [str(TEACHER_ID)]


# --- Starting the job -----------------------------------------------------------------


class Resp:
    def __init__(self, status):
        self.status_code, self.text = status, ""


class Auth:
    def token(self):
        return "t"

    def project_id(self):
        return "proj"

    def region(self):
        return "us-west1"


class Http:
    def __init__(self, status):
        self.status, self.urls = status, []

    def post(self, url, json=None, headers=None, timeout=None):
        self.urls.append(url)
        return Resp(self.status)


class Settings:
    reminder_sender, calendar_organizer = "forms@school.test", ""


def test_starting_the_job():
    http = Http(200)
    n = mail.Notices(Settings(), http, Auth())
    assert n.enabled and n.start()
    assert http.urls == ["https://run.googleapis.com/v2/projects/proj/locations/us-west1/jobs/insights-notices:run"]


def test_a_job_that_isnt_there_is_left_alone_for_a_while():
    n = mail.Notices(Settings(), Http(404), Auth())
    assert not n.start()
    assert not n.enabled


# --- The job --------------------------------------------------------------------------


class Gmail:
    def __init__(self, fail=False):
        self.sent, self.fail = [], fail

    def post(self, url, json=None, headers=None, timeout=None):
        assert url == mail.GMAIL_SEND
        if self.fail:
            return type("R", (), {"status_code": 500, "text": "down"})()
        self.sent.append(base64.urlsafe_b64decode(json["raw"]).decode())
        return type("R", (), {"status_code": 200, "text": ""})()


class DelegatedAuth:
    def delegated_token(self, subject, scope):
        assert scope == mail.GMAIL_SCOPE
        return "mail"


class JobApp:
    def __init__(self, sender="forms@school.test"):
        self.config = {"SETTINGS": type("S", (), {"reminder_sender": sender, "calendar_organizer": ""})()}
        self.extensions = {"request_store": MemoryStore()}


def queue(app, **extra):
    return app.extensions["request_store"].create(mail.OUTBOX, {
        "to": "taylor@school.test", "to_id": 7, "subject": "Planned absence: Devon", "body": "Please approve.",
        "reply_to": "devon@school.test", "created_at": "2026-12-15T18:00:00Z", "tries": 0, **extra})


def test_the_job_sends_and_empties_the_outbox():
    app, gmail = JobApp(), Gmail()
    queue(app)
    assert jobs.send_notices(app, gmail, DelegatedAuth()) == 1
    [sent] = gmail.sent
    assert "To: taylor@school.test" in sent and "From: forms@school.test" in sent
    assert "Reply-To: devon@school.test" in sent and "Please approve." in sent
    assert app.extensions["request_store"].all(mail.OUTBOX) == []


def test_an_email_another_run_just_took_is_left_to_it():
    import time

    app, gmail = JobApp(), Gmail()
    queue(app, claimed=time.time())
    assert jobs.send_notices(app, gmail, DelegatedAuth()) == 0 and gmail.sent == []


def test_a_failed_email_is_retried_then_given_up_on():
    app, gmail = JobApp(), Gmail(fail=True)
    queue(app)
    for _ in range(2):
        with pytest.raises(GoogleError):
            jobs.send_notices(app, gmail, DelegatedAuth())
        [left] = app.extensions["request_store"].all(mail.OUTBOX)
        assert left["claimed"] == 0
    with pytest.raises(GoogleError):
        jobs.send_notices(app, gmail, DelegatedAuth())
    assert app.extensions["request_store"].all(mail.OUTBOX) == []


def test_the_nightly_job_also_sends_waiting_emails(monkeypatch):
    calls = []
    monkeypatch.setattr(jobs, "send_notices", lambda *a: calls.append("notices"))
    for name in ("send_reminders", "purge", "export_bigquery", "export_evals", "delete_evals", "import_eval_history"):
        monkeypatch.setattr(jobs, name, lambda *a: None)
    from flask import Flask

    app = Flask("t")
    app.extensions["request_store"] = MemoryStore()
    app.extensions["http"] = object()
    assert jobs.run(app, auth=object())
    assert calls == ["notices"]


# --- When Gmail fails -----------------------------------------------------------------


def test_a_gmail_failure_is_recorded_and_the_app_falls_back_to_canvas(teacher, student, notices, desk_app, fake):
    store = desk_app.extensions["request_store"]
    mail.record_gmail(store, ok=False, error="unauthorized_client")
    plan(student)
    assert outbox(desk_app) == [] and fake.messages[-1]["recipients"] == [str(TEACHER_ID)]
    mail.record_gmail(store, ok=True)
    assert mail.gmail_failing(store) == ""


def test_the_job_records_whether_gmail_worked():
    app = JobApp()
    queue(app)
    with pytest.raises(GoogleError):
        jobs.send_notices(app, Gmail(fail=True), DelegatedAuth())
    assert "HTTP 500" in mail.gmail_failing(app.extensions["request_store"])
    app.extensions["request_store"].update(mail.OUTBOX, app.extensions["request_store"].all(mail.OUTBOX)[0]["id"],
                                           lambda d: d.update(claimed=0))
    assert jobs.send_notices(app, Gmail(), DelegatedAuth()) == 1
    assert mail.gmail_failing(app.extensions["request_store"]) == ""
