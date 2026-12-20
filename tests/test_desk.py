"""Requests: planned absences and test accommodation bookings."""

import re
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from .conftest import Flow, https_client
from .fake_canvas import TEACHER_ID

CLAIM = "https://purl.imsglobal.org/spec/lti/claim/"
STUDENT_ROLE = "http://purl.imsglobal.org/vocab/lis/v2/institution/person#Student"
ADMIN_ROLE = "http://purl.imsglobal.org/vocab/lis/v2/institution/person#Administrator"
DEVON = 1003  # in Algebra 1 (101) and Chemistry (102)
TZ = ZoneInfo("America/Los_Angeles")


def menu_launch(user_id, role, email, name):
    return {
        CLAIM + "target_link_uri": "https://tool.test/lti/launch?view=support",
        CLAIM + "custom": {"canvas_course_id": "$Canvas.course.id", "canvas_user_id": str(user_id),
                           "canvas_root_account_id": "1"},
        CLAIM + "roles": [role],
        CLAIM + "context": None,
        "email": email,
        "name": name,
    }


class FakeCalendar:
    enabled = True

    def __init__(self):
        self.events: dict[str, dict] = {}
        self.cancelled: list[str] = []

    def create(self, event):
        event_id = f"ev{len(self.events) + 1}"
        self.events[event_id] = event
        return event_id

    def update(self, event_id, changes):
        self.events[event_id].update(changes)

    def cancel(self, event_id):
        self.cancelled.append(event_id)


@pytest.fixture
def desk_app(make_app):
    from insights import desk, school

    desk.forget_courses()
    school.forget_all()
    app = make_app()
    app.extensions["calendar"] = FakeCalendar()
    yield app
    desk.forget_courses()


def let_students_hear(app):
    """Turn on messages and calendar invites to students (off by default)."""
    from insights import settings_store

    store = app.extensions["request_store"]
    doc = store.get("app_settings", "school") or {}
    doc.setdefault("overrides", {})["student_messages"] = True
    store.put("app_settings", "school", doc)
    with app.app_context():
        settings_store.forget()


class Person:
    """One browser, signed in through Canvas's left-hand menu link."""

    def __init__(self, app, fake, user_id, role, email, name):
        self.flow = Flow(https_client(app), fake)
        self.fake = fake
        self.user_id = user_id
        fake.token_user = user_id
        resp = self.flow.launch(**menu_launch(user_id, role, email, name))
        assert resp.status_code == 200, resp.data
        target = re.search(rb'url=([^"]+)"', resp.data).group(1).decode()
        resp = self.flow.client.get(target)
        state = re.search(r"state=([^&]+)", resp.headers["Location"]).group(1)
        resp = self.flow.client.get(f"/oauth/callback?code=good-code&state={state}")
        self.landing = resp.headers["Location"]
        page = self.flow.client.get("/requests").get_data(as_text=True)
        self.csrf = re.search(r'name="csrf-token" content="([^"]+)"', page).group(1)

    def get(self, url):
        self.fake.token_user = self.user_id
        return self.flow.client.get(url)

    def post(self, url, body=None):
        self.fake.token_user = self.user_id
        return self.flow.client.post(url, json=body or {}, headers={"X-CSRF-Token": self.csrf})


@pytest.fixture
def student(desk_app, fake):
    return Person(desk_app, fake, DEVON, STUDENT_ROLE, "devon@school.test", "Devon Dogwood")


@pytest.fixture
def teacher(desk_app, fake):
    return Person(desk_app, fake, TEACHER_ID, ADMIN_ROLE, "taylor@school.test", "Taylor Teacher")


def future(days):
    return (datetime.now(TZ).date() + timedelta(days=days)).isoformat()


def school_day(at_least):
    """The first weekday at least this many days away."""
    d = datetime.now(TZ).date() + timedelta(days=at_least)
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return d.isoformat()


# --- Launch ---------------------------------------------------------------------


def test_everyone_lands_on_home(student, teacher):
    assert student.landing == "/home?launch=1"
    assert teacher.landing == "/home?launch=1"
    assert student.get("/support").status_code == 401  # not for students
    me = student.get("/api/requests/me").get_json()
    assert [c["name"] for c in me["student_courses"]] == ["Algebra 1", "Chemistry"]
    assert me["teacher_courses"] == [] and me["admin"] is False
    assert "Double Time" in me["options"]["accommodations"]


# --- Planned absences ---------------------------------------------------------------


def plan(student, **overrides):
    preview = student.get(f"/api/requests/absence-preview?start={future(8)}&end={future(10)}").get_json()
    alg = next(c for c in preview["courses"] if c["name"] == "Algebra 1")
    project = next(it for it in alg["items"] if it["name"] == "Quadratics project")  # due in 10 days
    body = {
        "start": future(8), "end": future(10), "reasons": ["College visit"],
        "courses": {str(alg["id"]): {"plans": {str(project["id"]): {"plan": "Finish early", "by": future(7)}}}},
        **overrides,
    }
    return student.post("/api/requests/absences", body), project


def test_preview_lists_canvas_work_during_and_after_the_absence(student):
    preview = student.get(f"/api/requests/absence-preview?start={future(8)}&end={future(10)}").get_json()
    alg = next(c for c in preview["courses"] if c["name"] == "Algebra 1")
    assert [it["name"] for it in alg["items"]] == ["Quadratics project"]
    assert alg["teachers"] == [{"id": TEACHER_ID, "name": "Taylor Teacher"}]


def test_planning_an_absence_tells_the_teacher(student, fake):
    resp, _ = plan(student)
    assert resp.status_code == 201, resp.data
    msg = fake.messages[-1]
    assert msg["from"] == DEVON and msg["recipients"] == [str(TEACHER_ID)]
    assert msg["context_code"] == "course_101" and "College visit".lower() in msg["body"].lower()


def test_teacher_approves_and_sets_a_new_due_date_in_canvas(student, teacher, fake, desk_app):
    let_students_hear(desk_app)
    resp, project = plan(student)
    doc_id = resp.get_json()["id"]
    teaching = teacher.get("/api/requests").get_json()["teaching"]
    assert [a["id"] for a in teaching["absences"]] == [doc_id]
    assert teaching["absences"][0]["courses"][0]["status"] == "pending"

    detail = teacher.get(f"/api/requests/absences/{doc_id}").get_json()
    assert detail["relation"] == "teacher" and detail["courses"][0]["can_decide"]
    assert detail["courses"][0]["due_time"] == "23:59"  # Canvas's default when the course hasn't another
    assert detail["courses"][0]["items"][0]["plan"] == {"plan": "Finish early", "by": future(7)}

    new_due = f"{future(14)}T23:59:00-08:00"
    resp = teacher.post(f"/api/requests/absences/{doc_id}/courses/101/decision",
                        {"decision": "approve", "new_due": {str(project["id"]): new_due}, "apply_in_canvas": True})
    assert resp.status_code == 200, resp.data
    assert resp.get_json()["new_due"][str(project["id"])]["applied"]
    assert fake.overrides[(101, project["id"], str(DEVON))].startswith(future(15))  # stored in UTC
    assert fake.messages[-1]["recipients"] == [str(DEVON)] and "approved" in fake.messages[-1]["body"]

    mine = student.get("/api/requests").get_json()["mine"]["absences"][0]
    assert mine["courses"][0]["status"] == "approved"


def test_work_added_after_planning_shows_up_as_new(student, teacher, fake):
    resp, _ = plan(student)
    doc_id = resp.get_json()["id"]
    later = (datetime.now(timezone.utc) + timedelta(seconds=5)).isoformat()
    fake.courses[101]["assignments"].append({
        "id": 99, "name": "(S) Chapter 4 quiz", "assignment_group_id": 22,
        "due_at": f"{future(9)}T17:00:00Z", "points_possible": 20, "created_at": later,
        "html_url": "https://canvas.test/courses/101/assignments/99",
    })
    detail = student.get(f"/api/requests/absences/{doc_id}").get_json()
    alg = detail["courses"][0]
    quiz = next(it for it in alg["items"] if it["id"] == 99)
    assert quiz["new"] and quiz["kind"] == "S"
    assert not next(it for it in alg["items"] if it["name"] == "Quadratics project")["new"]


def test_student_updates_plan_after_approval_and_teacher_is_told(student, teacher, fake):
    resp, project = plan(student)
    doc_id = resp.get_json()["id"]
    teacher.post(f"/api/requests/absences/{doc_id}/courses/101/decision", {"decision": "approve"})
    resp = student.post(f"/api/requests/absences/{doc_id}/courses/101/plan",
                        {"plans": {str(project["id"]): {"plan": "Turn it in Monday", "by": ""}}})
    assert resp.status_code == 200
    course = student.get(f"/api/requests/absences/{doc_id}").get_json()["courses"][0]
    assert course["status"] == "approved" and course["updated_after_decision"]
    assert fake.messages[-1]["recipients"] == [str(TEACHER_ID)]


def test_teacher_asks_for_changes_then_student_resubmits(student, teacher):
    resp, _ = plan(student)
    doc_id = resp.get_json()["id"]
    assert teacher.post(f"/api/requests/absences/{doc_id}/courses/101/decision",
                        {"decision": "changes"}).status_code == 400  # needs a note
    teacher.post(f"/api/requests/absences/{doc_id}/courses/101/decision",
                 {"decision": "changes", "note": "Add a plan for the lab"})
    student.post(f"/api/requests/absences/{doc_id}/courses/101/plan", {"extra": "Make up the lab Tuesday"})
    course = student.get(f"/api/requests/absences/{doc_id}").get_json()["courses"][0]
    assert course["status"] == "pending" and course["extra"][-1]["text"] == "Make up the lab Tuesday"


def test_people_only_see_absences_they_are_part_of(student, teacher, desk_app, fake):
    resp, _ = plan(student)
    doc_id = resp.get_json()["id"]
    other = Person(desk_app, fake, 1006, STUDENT_ROLE, "gray@school.test", "Gray Ginkgo")
    assert other.get(f"/api/requests/absences/{doc_id}").status_code == 404
    assert other.post(f"/api/requests/absences/{doc_id}/courses/101/decision",
                      {"decision": "approve"}).status_code == 404
    # The student can't approve their own plan.
    assert student.post(f"/api/requests/absences/{doc_id}/courses/101/decision",
                        {"decision": "approve"}).status_code == 403


def test_students_hear_nothing_until_switched_on(student, teacher, fake, desk_app):
    resp, _ = plan(student)
    doc_id = resp.get_json()["id"]
    teacher.post(f"/api/requests/absences/{doc_id}/courses/101/decision", {"decision": "approve"})
    assert not any(m["recipients"] == [str(DEVON)] for m in fake.messages)
    assert book(student).status_code == 201
    event = list(desk_app.extensions["calendar"].events.values())[-1]
    assert {a["email"] for a in event["attendees"]} == {"taylor@school.test"}


def test_absence_checks(student):
    resp, _ = plan(student, reasons=[])
    assert resp.status_code == 400
    resp, _ = plan(student, courses={"424242": {}})
    assert resp.status_code == 400
    resp, _ = plan(student, start=future(10), end=future(8))
    assert resp.status_code == 400
    assert student.flow.client.post("/api/requests/absences", json={}).status_code == 400  # no CSRF token


# --- Test accommodation bookings ---------------------------------------------------------


def book(student, **overrides):
    body = {"course_id": 101, "assessment_id": 11, "assessment_name": "Quadratics project",
            "date": school_day(3), "start": "11:00", "accommodations": ["Time and a Half"], **overrides}
    return student.post("/api/requests/bookings", body)


def test_booking_creates_a_calendar_invite_for_student_and_teacher(student, teacher, desk_app):
    let_students_hear(desk_app)
    resp = book(student)
    assert resp.status_code == 201, resp.data
    assert resp.get_json()["invited"]
    (event,) = desk_app.extensions["calendar"].events.values()
    assert {a["email"] for a in event["attendees"]} == {"devon@school.test", "taylor@school.test"}
    assert event["start"]["dateTime"].startswith(f"{school_day(3)}T11:00")
    assert event["end"]["dateTime"].startswith(f"{school_day(3)}T12:50")  # 110 minutes
    assert event["visibility"] == "private" and "conferenceData" not in event

    teaching = teacher.get("/api/requests").get_json()["teaching"]["bookings"]
    assert teaching[0]["student_name"] == "Devon Dogwood" and teaching[0]["status"] == "scheduled"


def test_double_time_is_two_sittings(student, desk_app):
    assert book(student, accommodations=["Double Time"]).status_code == 400  # second sitting missing
    assert book(student, accommodations=["Double Time"], second_start="11:00").status_code == 400
    resp = book(student, accommodations=["Double Time"], start="08:25", second_start="11:00")
    assert resp.status_code == 201, resp.data
    events = list(desk_app.extensions["calendar"].events.values())
    assert len(events) == 2 and "sitting 2 of 2" in events[1]["summary"]


def test_booking_needs_a_days_notice_on_a_school_day(student, desk_app):
    # A fixed morning (a Wednesday at 7), so it doesn't depend on the day the tests run.
    from datetime import time as clock_time, timezone as tz

    wed = datetime.now(TZ).date() + timedelta(days=(2 - datetime.now(TZ).weekday()) % 7 + 7)
    desk_app.extensions["clock"] = lambda: datetime.combine(wed, clock_time(7, 0), TZ).astimezone(tz.utc)
    today_early = book(student, date=wed.isoformat(), start="08:25")
    assert today_early.status_code == 400 and "24 hours" in today_early.get_json()["message"]
    saturday = wed + timedelta(days=3)
    assert book(student, date=saturday.isoformat()).get_json()["message"] == "Choose a school day."


def test_no_standard_time_goes_to_the_teacher(student, teacher, desk_app, fake):
    resp = book(student, start="", custom_request="I have a doctor's appointment until 10")
    assert resp.get_json()["status"] == "needs_time"
    assert desk_app.extensions["calendar"].events == {}
    assert "needs a time" in fake.messages[-1]["subject"]
    doc_id = resp.get_json()["id"]
    resp = teacher.post(f"/api/requests/bookings/{doc_id}/schedule", {"start": "10:30"})
    assert resp.status_code == 200, resp.data
    (event,) = desk_app.extensions["calendar"].events.values()
    assert event["start"]["dateTime"].startswith(f"{school_day(3)}T10:30")


def test_cancelling_a_booking_cancels_the_invite(student, desk_app):
    doc_id = book(student).get_json()["id"]
    assert student.post(f"/api/requests/bookings/{doc_id}/cancel").status_code == 200
    assert desk_app.extensions["calendar"].cancelled == ["ev1"]
    assert student.get("/api/requests").get_json()["mine"]["bookings"][0]["status"] == "cancelled"


def test_only_listed_accommodations_and_own_courses(student):
    assert book(student, accommodations=["Extra recess"]).status_code == 400
    assert book(student, course_id=424242).status_code == 400
    assert book(student, start="09:13").status_code == 400


def use_tags(app, mapping, holders=None):
    """Settings → Requests: these tags count as these accommodations; and,
    unless holders is None, Student support has read who has which tags."""
    from insights import accommodation_tags, settings_store

    with app.app_context():
        settings_store.save("requests", {"accommodation_tags": [{"key": k, "label": k, "as": a} for k, a in mapping.items()]}, "test")
        if holders is not None:
            app.extensions["request_store"].put(accommodation_tags.COLLECTION, accommodation_tags.HOLDERS,
                                                {"students": {str(k): v for k, v in holders.items()}, "read_at": 1})


def test_accommodations_come_from_differentiation_tags(student, desk_app):
    use_tags(desk_app, {"accommodations › extended time": "Time and a Half", "accommodations › split test": "Double Time",
                        "accommodations › cue tool": "Cue Tool"},
             {DEVON: ["accommodations › extended time", "accommodations › cue tool", "reading group"]})
    mine = student.get("/api/requests/me").get_json()["options"]["mine"]
    # Only Devon's, in the school's order; tags that aren't chosen never show.
    assert mine == {"state": "tags", "accommodations": ["Time and a Half", "Cue Tool"], "read_at": 1}
    assert book(student, accommodations=["Double Time"], start="08:25", second_start="11:00").status_code == 400
    resp = book(student, accommodations=["Time and a Half", "Cue Tool"])
    assert resp.status_code == 201, resp.data
    doc = desk_app.extensions["request_store"].get("bookings", resp.get_json()["id"])
    assert doc["accommodations"] == ["Time and a Half", "Cue Tool"] and doc["accommodations_from"] == "tags"


def test_no_tags_on_file_means_no_booking(student, desk_app):
    use_tags(desk_app, {"accommodations › extended time": "Time and a Half"}, {12345: ["accommodations › extended time"]})
    assert student.get("/api/requests/me").get_json()["options"]["mine"]["accommodations"] == []
    resp = book(student)
    assert resp.status_code == 400 and "no test accommodations on file" in resp.get_json()["message"]


def test_before_tags_are_read_the_teacher_checks(student, teacher, desk_app):
    use_tags(desk_app, {"accommodations › extended time": "Time and a Half", "accommodations › split test": "Double Time"})
    mine = student.get("/api/requests/me").get_json()["options"]["mine"]
    assert mine["state"] == "unread" and mine["accommodations"] == ["Time and a Half", "Double Time"]
    assert book(student).status_code == 201
    assert teacher.get("/api/requests").get_json()["teaching"]["bookings"][0]["accommodations_from"] == "unread"


def test_a_tag_must_count_as_a_listed_accommodation(desk_app):
    from insights import settings_store

    with desk_app.app_context():
        with pytest.raises(settings_store.Invalid, match="isn't on the list"):
            settings_store.save("requests", {"accommodation_tags": [{"key": "x", "label": "X", "as": "Extra recess"}]}, "test")
        with pytest.raises(settings_store.Invalid, match="isn't on the list"):
            settings_store.save("requests", {"accommodations": ["Double Time"],
                                             "accommodation_tags": [{"key": "x", "label": "X", "as": "Time and a Half"}]}, "test")


def test_assessments_lists_summatives_first(student):
    items = student.get("/api/requests/assessments?course=101").get_json()["items"]
    assert items[0]["name"] == "Quadratics project"
    assert student.get("/api/requests/assessments?course=102").status_code == 200
    assert student.get("/api/requests/assessments?course=999").status_code == 400


def test_admin_can_see_everything_on_request(student, teacher):
    plan(student)
    book(student)
    everything = teacher.get("/api/requests?scope=all").get_json()["all"]
    assert len(everything["absences"]) == 1 and len(everything["bookings"]) == 1
    assert "all" not in student.get("/api/requests?scope=all").get_json()
