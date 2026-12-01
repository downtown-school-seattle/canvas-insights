"""The nightly job: reminders, clean-up and the BigQuery copy."""

import base64
import json
from datetime import date, timedelta

import pytest

from insights import jobs, settings_store


class FakeGoogle:
    """Stands in for Gmail, BigQuery and the service account."""

    def __init__(self):
        self.mail, self.loads, self.fail = [], {}, set()

    # GoogleAuth
    def token(self):
        return "sa-token"

    def delegated_token(self, subject, scope):
        assert scope == jobs.GMAIL_SCOPE
        return "mail-token"

    def project_id(self):
        return "proj"

    # requests.Session-ish
    def post(self, url, json=None, data=None, headers=None, timeout=None):
        if "gmail" in url:
            if "gmail" in self.fail:
                return Resp(403, {"error": "nope"})
            self.mail.append(base64.urlsafe_b64decode(json["raw"]).decode())
            return Resp(200, {})
        if "bigquery" in url:
            meta, body = data.decode().split("Content-Type: application/octet-stream\r\n\r\n")
            config = __import__("json").loads(meta.split("\r\n\r\n", 1)[1].rsplit("\r\n--", 1)[0])
            table = config["configuration"]["load"]["destinationTable"]["tableId"]
            self.loads[table] = [__import__("json").loads(x) for x in body.rsplit("\r\n--", 1)[0].split("\n") if x]
            return Resp(200, {"jobReference": {"jobId": table, "location": "US"}})
        raise AssertionError(url)

    def get(self, url, params=None, headers=None, timeout=None):
        return Resp(200, {"status": {"state": "DONE"}})


class Resp:
    def __init__(self, status, body):
        self.status_code, self._body, self.text = status, body, json.dumps(body)

    def json(self):
        return self._body


@pytest.fixture
def job_app(make_app):
    app = make_app(calendar_organizer="forms@school.test", bigquery_dataset="insights")
    store = app.extensions["request_store"]
    today = date.today()
    soon, past, long_ago = today + timedelta(days=3), today - timedelta(days=3), today - timedelta(days=400)
    store.put("people", "7", {"name": "Taylor Teacher", "email": "taylor@school.test"})
    store.put("absences", "a1", {"student_id": 1003, "student_name": "Devon Dogwood", "student_email": "d@s.test",
                                 "start": str(soon), "end": str(soon), "reasons": ["College visit"], "status": "active",
                                 "courses": {"101": {"name": "Algebra 1", "teacher_ids": [7], "teacher_names": ["Taylor Teacher"],
                                                     "status": "pending", "new_due": {}},
                                             "102": {"name": "Chemistry", "teacher_ids": [8], "teacher_names": ["Sam"],
                                                     "status": "approved", "decided_by": "Sam", "decided_at": "2026-11-01T00:00:00Z",
                                                     "new_due": {"5": "x"}}},
                                 "created_at": "2026-11-01T00:00:00Z", "updated_at": "2026-11-01T00:00:00Z"})
    store.put("absences", "a2", {"student_name": "Old", "start": str(past), "end": str(past), "status": "active",
                                 "courses": {"101": {"name": "Algebra 1", "teacher_ids": [7], "status": "pending"}}})
    store.put("absences", "a3", {"student_name": "Ancient", "start": str(long_ago), "end": str(long_ago), "status": "active", "courses": {}})
    store.put("bookings", "b1", {"student_id": 1003, "student_name": "Devon Dogwood", "course_id": 101, "course_name": "Algebra 1",
                                 "teacher_ids": [7], "teacher_names": ["Taylor Teacher"], "assessment": {"name": "Unit 3 test"},
                                 "date": str(soon), "start": "", "accommodations": ["Double Time"], "blocks": [70, 70],
                                 "status": "needs_time", "created_at": "2026-11-02T00:00:00Z"})
    return app


def test_teachers_get_one_reminder_about_what_is_waiting(job_app):
    g = FakeGoogle()
    assert jobs.run(job_app, http=g, auth=g)
    (mail,) = g.mail  # teacher 8 has nothing waiting; the past absence is left out
    assert "To: taylor@school.test" in mail and "From: forms@school.test" in mail
    assert "2 things waiting for you" in mail and "[new]" in mail
    assert "Devon Dogwood, Algebra 1" in mail and "Unit 3 test" in mail and "Old" not in mail


def test_the_summary_comes_when_something_is_new_or_due_soon(job_app):
    store = job_app.extensions["request_store"]
    tue = date(2026, 12, 1)
    items = [{"key": "a", "area": "absences", "line": "x", "due": tue + timedelta(days=5)}]
    assert jobs.should_send(items, {}, tue, "daily")  # new
    assert not jobs.should_send(items, {"a": "2026-11-30"}, tue, "daily")  # nothing new, not due soon
    assert jobs.should_send(items, {"a": "2026-11-30"}, tue + timedelta(days=3), "daily")  # due in two days
    assert jobs.should_send(items, {"a": "2026-11-30"}, date(2026, 12, 7), "daily")  # Monday roundup
    assert not jobs.should_send(items, {}, tue, "weekly") and jobs.should_send(items, {}, date(2026, 12, 7), "weekly")
    assert not jobs.should_send(items, {}, date(2026, 12, 7), "off") and not jobs.should_send([], {}, date(2026, 12, 7), "daily")

    # Everything that waits on a teacher is in it: recovery, plan input, letters, advisees' plans.
    store.put("recovery_plans", "r1", {"student_name": "Ana", "status": "open", "respond_by": "",
                                       "courses": {"101": {"name": "Algebra 1", "status": "waiting", "teacher_ids": [7]}}})
    store.put("eap_cases", "e1", {"student_name": "Ben", "status": "open",
                                  "input": {"101": {"name": "Algebra 1", "text": "", "teacher_ids": [7]}}})
    store.put("counsel_students", "5", {"name": "Cy", "recs": [{"id": "x", "teacher_id": 7, "status": "requested"}]})
    store.put("planner_meta", "advisees", {"map": {"6": {"id": 7, "name": "Taylor Teacher"}}})
    store.put("planner_students", "6", {"student_id": 6, "name": "Di", "plans": {"2027-28": {"status": "submitted"}}})
    store.put("people", "1003", {"name": "Devon", "email": "d@s.test", "student": True})
    todo = jobs.waiting_by_teacher(store, date.today())
    assert {i["area"] for i in todo[7]} == {"absences", "bookings", "recovery", "eap", "letters", "plans"}

    # Someone who chose no summary gets none.
    store.put("people_prefs", "7", {"digest": "off"})
    g = FakeGoogle()
    jobs.run(job_app, http=g, auth=g)
    assert g.mail == []


def test_reminders_can_be_turned_off(job_app):
    with job_app.test_request_context():
        job_app.extensions["request_store"].put("app_settings", "school", {"overrides": {"teacher_reminders": False}})
        settings_store.forget()
    g = FakeGoogle()
    jobs.run(job_app, http=g, auth=g)
    assert g.mail == []


def test_old_requests_are_deleted_only_when_a_limit_is_set(job_app):
    store = job_app.extensions["request_store"]
    g = FakeGoogle()
    jobs.run(job_app, http=g, auth=g)
    assert len(store.all("absences")) == 3  # 0 keeps everything
    store.put("app_settings", "school", {"overrides": {"requests_keep_days": 365}})
    job_app.extensions.pop("settings_cache", None)
    jobs.run(job_app, http=g, auth=g)
    assert {a["id"] for a in store.all("absences")} == {"a1", "a2"}


def test_dashboard_copy_has_no_student_emails(job_app):
    g = FakeGoogle()
    jobs.run(job_app, http=g, auth=g)
    assert set(g.loads) == {"requests_absences", "requests_absence_courses", "requests_bookings", "insights_usage", "insights_outcomes"}
    a1 = next(r for r in g.loads["requests_absences"] if r["id"] == "a1")
    assert a1["approved_count"] == 1 and a1["course_count"] == 2 and "student_email" not in a1
    assert "d@s.test" not in json.dumps(g.loads)
    chem = next(r for r in g.loads["requests_absence_courses"] if r["course_id"] == 102)
    assert chem["new_due_dates"] == 1 and chem["status"] == "approved"
    (b,) = g.loads["requests_bookings"]
    assert b["minutes"] == 140 and b["accommodations"] == "Double Time"


def test_one_failing_step_does_not_stop_the_others(job_app):
    g = FakeGoogle()
    g.fail.add("gmail")
    assert jobs.run(job_app, http=g, auth=g) is False
    assert g.loads  # the BigQuery copy still ran
