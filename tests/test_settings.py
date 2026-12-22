"""The Settings page: who can change what, checks, and that changes take effect."""

import re

import pytest

from .test_desk import ADMIN_ROLE, DEVON, STUDENT_ROLE, FakeCalendar, Person, book, school_day
from .fake_canvas import TEACHER_ID

INSTRUCTOR_ROLE = "http://purl.imsglobal.org/vocab/lis/v2/institution/person#Instructor"
NOOR = 2001


@pytest.fixture
def desk_app(make_app):
    from insights import desk, school

    desk.forget_courses()
    school.forget_all()
    app = make_app()
    app.extensions["calendar"] = FakeCalendar()
    yield app
    desk.forget_courses()


@pytest.fixture
def admin(desk_app, fake):
    return Person(desk_app, fake, TEACHER_ID, ADMIN_ROLE, "head@school.test", "Avery Admin")


@pytest.fixture
def noor(desk_app, fake):
    return Person(desk_app, fake, NOOR, INSTRUCTOR_ROLE, "noor@school.test", "Noor Support")


@pytest.fixture
def student(desk_app, fake):
    return Person(desk_app, fake, DEVON, STUDENT_ROLE, "devon@school.test", "Devon Dogwood")


def area(person, key):
    return next(a for a in person.get("/api/settings").get_json()["areas"] if a["key"] == key)


def test_only_admins_and_named_people_see_settings(admin, noor, student):
    assert student.get("/api/settings").status_code == 403
    assert student.get("/settings").status_code == 403
    assert noor.get("/api/settings").status_code == 403
    assert noor.get("/api/requests/me").get_json()["settings"] is False
    data = admin.get("/api/settings").get_json()
    assert [a["key"] for a in data["areas"]] == ["admins", "requests", "support", "curriculum", "planner", "evals",
                                                      "recovery", "counseling", "eap", "scheduler", "disclosures", "expected"]
    assert admin.get("/settings").status_code == 200
    # An admin names Noor for Requests only.
    found = admin.get("/api/people?q=noor").get_json()["people"]
    assert found == [{"id": NOOR, "name": "Noor Support", "detail": "noor@school.test"}]
    assert admin.post("/api/settings/requests/editors", {"people": found}).status_code == 200
    assert [a["key"] for a in noor.get("/api/settings").get_json()["areas"]] == ["requests"]
    assert noor.get("/api/requests/me").get_json()["settings"] is True
    assert noor.post("/api/settings/support", {"values": {"low_grade_threshold": 60}}).status_code == 403
    assert noor.post("/api/settings/requests/editors", {"people": []}).status_code == 403
    # Only Canvas accounts, by id: an email address alone isn't accepted.
    assert admin.post("/api/settings/requests/editors", {"people": ["noor@school.test"]}).status_code == 400


def test_changing_accommodations_takes_effect_without_a_redeploy(admin, student, desk_app):
    req = area(admin, "requests")["fields"]
    accs = req["accommodations"]["value"]
    renamed = ["Extended time (1.5x)" if a == "Time and a Half" else a for a in accs]
    resp = admin.post("/api/settings/requests", {"values": {
        "accommodations": renamed,
        "test_blocks": {"Extended time (1.5x)": [105], "Double Time": [70, 70], "Gone": [10]},
        "accommodation_notes": {"Extended time (1.5x)": "Ask your teacher first."},
        "absence_reasons": ["Family obligation", "College visit"],
        "test_start_times": [{"time": "11:00", "label": "11 AM"}, {"time": "08:30", "label": ""}],
    }})
    assert resp.status_code == 200, resp.data
    assert "Accommodations" in resp.get_json()["changed"]
    options = student.get("/api/requests/me").get_json()["options"]
    assert "Extended time (1.5x)" in options["accommodations"] and "Time and a Half" not in options["accommodations"]
    assert options["blocks"] == {"Extended time (1.5x)": [105], "Double Time": [70, 70]}  # "Gone" dropped
    assert options["reasons"] == ["Family obligation", "College visit"]
    assert [t["time"] for t in options["start_times"]] == ["08:30", "11:00"]
    resp = book(student, accommodations=["Extended time (1.5x)"])
    assert resp.status_code == 201, resp.data
    (event,) = desk_app.extensions["calendar"].events.values()
    assert event["end"]["dateTime"].startswith(f"{school_day(3)}T12:45")  # 105 minutes
    # The booking keeps its sitting length even if the settings change later.
    admin.post("/api/settings/requests", {"values": {"test_blocks": {"Extended time (1.5x)": [120]}}})
    (booking,) = desk_app.extensions["request_store"].all("bookings")
    assert booking["blocks"] == [105]
    history = admin.get("/api/settings").get_json()["history"]
    assert history[0]["by"] == "Avery Admin" and "Extended-time sittings" in history[0]["what"]


def test_bad_values_are_refused_with_a_reason(admin):
    resp = admin.post("/api/settings/requests", {"values": {"test_start_times": [{"time": "8am"}]}})
    assert resp.status_code == 400 and "isn't a time" in resp.get_json()["message"]
    resp = admin.post("/api/settings/requests", {"values": {"test_minutes": 5}})
    assert resp.status_code == 400 and "between 10 and 300" in resp.get_json()["message"]
    resp = admin.post("/api/settings/requests", {"values": {"accommodations": []}})
    assert resp.status_code == 400
    resp = admin.post("/api/settings/support", {"values": {"summative_pattern": "(S"}})
    assert resp.status_code == 400 and "valid pattern" in resp.get_json()["message"]
    resp = admin.post("/api/settings/support", {"values": {"section_label_pattern": "Block"}})
    assert resp.status_code == 400 and "brackets" in resp.get_json()["message"]
    resp = admin.post("/api/settings/curriculum", {"values": {"departments": [{"name": "English", "pattern": "["}]}})
    assert resp.status_code == 400


def test_setting_a_value_back_to_the_file_drops_the_override(admin, desk_app):
    admin.post("/api/settings/support", {"values": {"low_grade_threshold": 65}})
    f = area(admin, "support")["fields"]["low_grade_threshold"]
    assert f["value"] == 65 and f["changed"] is True and f["default"] == 70
    admin.post("/api/settings/support", {"values": {"low_grade_threshold": "70"}})
    f = area(admin, "support")["fields"]["low_grade_threshold"]
    assert f["value"] == 70 and f["changed"] is False
    assert desk_app.extensions["request_store"].get("app_settings", "school")["overrides"] == {}


def test_flags_follow_the_settings(admin):
    admin.post("/api/settings/support", {"values": {"low_grade_threshold": 99}})
    rows = admin.get("/api/support/students").get_json()["students"]
    assert all(any(f["key"] == "low_grade" for f in r["flags"]) for r in rows)


def test_departments_from_settings_reach_the_map(admin):
    admin.post("/api/settings/curriculum", {"values": {"departments": [
        {"name": "Mathematics", "pattern": "^MATH"}, {"name": "Science", "pattern": "^SCI"}]}})
    data = admin.get("/api/curriculum").get_json()
    assert {c["key"]: c["department"] for c in data["courses"]} == {"MATH-ALG1": "Mathematics", "SCI-CHEM": "Science"}
    codes = area(admin, "curriculum")["course_codes"]
    assert codes == ["MATH-ALG1", "SCI-CHEM"]


def test_a_broken_stored_value_falls_back_to_the_file(admin, desk_app):
    from insights import settings_store

    store = desk_app.extensions["request_store"]
    store.put("app_settings", "school", {"overrides": {"test_start_times": "garbage", "late_threshold": 4}})
    with desk_app.test_request_context():
        settings_store.forget()
        s = settings_store.school()
    assert s.late_threshold == 4
    assert s.test_start_times == desk_app.config["SETTINGS"].school.test_start_times


def test_settings_page_has_csrf(admin):
    page = admin.get("/settings").get_data(as_text=True)
    assert re.search(r'name="csrf-token" content="[^"]+"', page)
    resp = admin.flow.client.post("/api/settings/support", json={"values": {}})
    assert resp.status_code == 400


def test_pages_still_work_if_the_settings_store_fails(admin, desk_app):
    class Broken:
        def get(self, *a, **k):
            raise ConnectionError("no network")

    real = desk_app.extensions["request_store"]
    desk_app.extensions["request_store"] = Broken()
    desk_app.extensions.pop("settings_cache", None)
    try:
        with desk_app.test_request_context():
            from insights import settings_store

            assert settings_store.school() == desk_app.config["SETTINGS"].school
    finally:
        desk_app.extensions["request_store"] = real


def test_people_are_matched_on_canvas_id_not_email(admin, desk_app, fake):
    # Someone who sets their Canvas email to Noor's isn't Noor.
    admin.post("/api/settings/requests/editors", {"people": [{"id": NOOR, "name": "Noor Support"}]})
    impostor = Person(desk_app, fake, 2002, INSTRUCTOR_ROLE, "noor@school.test", "Not Noor")
    assert impostor.get("/api/settings").status_code == 403


def test_people_search_leaves_out_students_and_needs_permission(admin, noor, student):
    assert [p["name"] for p in admin.get("/api/people?q=school").get_json()["people"]] == ["Avery Admin", "Noor Support"]
    assert student.get("/api/people?q=dev").status_code == 403
    assert noor.get("/api/people?q=dev").status_code == 403


def test_patterns_that_could_freeze_insights_are_refused(admin):
    for bad in ["(a+)+$", "(\\w*)*x", "(a|ab)+", "(x)\\1", "a" * 201]:
        resp = admin.post("/api/settings/support", {"values": {"summative_pattern": bad}})
        assert resp.status_code == 400, bad
    assert admin.post("/api/settings/support", {"values": {"section_label_pattern": "(Block|Period) ?(\\d+)"}}).status_code == 400
    assert admin.post("/api/settings/support", {"values": {"summative_pattern": "\\(S\\)|summative|\\[S\\]"}}).status_code == 200


def test_the_nightly_job_runs_without_the_apps_secrets(monkeypatch):
    from insights import jobs

    for name in ("SESSION_SECRET", "TOOL_PRIVATE_KEY", "API_CLIENT_SECRET", "TOOL_BASE_URL", "LTI_CLIENT_ID", "API_CLIENT_ID"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("CANVAS_BASE_URL", "https://canvas.test")
    monkeypatch.setenv("REQUESTS_STORE", "memory")
    app = jobs.job_app()
    assert app.config["SETTINGS"].session_secret == ""

    class NoGoogle:
        def token(self):
            raise AssertionError("not needed")

    assert jobs.run(app, http=object(), auth=NoGoogle())  # nothing set up, nothing to do


def test_only_listed_insights_admins_get_admin_powers(make_app, fake):
    """A custom Canvas admin role (an advisor) isn't an Insights admin once
    INSIGHTS_ADMINS lists who is."""
    from insights import desk, school

    from .fake_canvas import TEACHER_ID
    from .test_desk import ADMIN_ROLE, FakeCalendar, Person

    desk.forget_courses()
    school.forget_all()
    app = make_app(insights_admins=(12345,))
    app.extensions["calendar"] = FakeCalendar()
    advisor = Person(app, fake, TEACHER_ID, ADMIN_ROLE, "advisor@school.test", "Avery Advisor")
    assert advisor.get("/api/settings").status_code == 403
    assert advisor.get("/settings").status_code == 403
    assert "Canvas user ID is 7" in advisor.get("/settings").get_data(as_text=True)
    assert advisor.post("/api/settings/evals/editors", {"people": [{"id": TEACHER_ID, "name": "x"}]}).status_code == 403
    assert advisor.get("/api/requests?scope=all").get_json().get("all") is None
    assert advisor.get("/api/requests/me").get_json()["admin"] is False
    desk.forget_courses()
    app2 = make_app(insights_admins=(TEACHER_ID,))
    app2.extensions["calendar"] = FakeCalendar()
    me = Person(app2, fake, TEACHER_ID, ADMIN_ROLE, "head@school.test", "Avery Admin")
    assert me.get("/api/settings").status_code == 200
    assert me.get("/api/requests?scope=all").get_json().get("all") is not None


def test_admins_are_named_on_the_settings_page(make_app, fake):
    from insights import desk, school, settings_store

    from .fake_canvas import TEACHER_ID
    from .test_curriculum import INSTRUCTOR_ROLE
    from .test_desk import ADMIN_ROLE, FakeCalendar, Person

    desk.forget_courses()
    school.forget_all()
    app = make_app()
    app.extensions["calendar"] = FakeCalendar()
    head = Person(app, fake, TEACHER_ID, ADMIN_ROLE, "head@school.test", "Avery Admin")
    advisor = Person(app, fake, 8, ADMIN_ROLE, "advisor@school.test", "Sam Advisor")
    # Nobody named yet: every Canvas admin counts, and is warned.
    assert advisor.get("/api/settings").get_json()["admins_listed"] is False
    assert head.post("/api/settings/admins/editors", {"people": []}).status_code == 400  # keep one
    assert head.post("/api/settings/admins/editors", {"people": [{"id": TEACHER_ID, "name": "Avery Admin"}]}).status_code == 200
    with app.app_context():
        settings_store.forget()
    assert advisor.get("/api/settings").status_code == 403
    assert advisor.post("/api/settings/admins/editors", {"people": [{"id": 8, "name": "Sam"}]}).status_code == 403
    assert head.get("/api/settings").get_json()["admin"] is True
    # A named admin needn't hold a Canvas admin role.
    head.post("/api/settings/admins/editors", {"people": [{"id": TEACHER_ID, "name": "Avery"}, {"id": 9, "name": "Riley"}]})
    with app.app_context():
        settings_store.forget()
    riley = Person(app, fake, 9, INSTRUCTOR_ROLE, "riley@school.test", "Riley Teacher")
    assert riley.get("/api/settings").get_json()["admin"] is True


def test_named_people_see_every_request_read_only(make_app, fake):
    from insights import desk, school, settings_store

    from .fake_canvas import COURSE_ID, TEACHER_ID
    from .test_curriculum import INSTRUCTOR_ROLE
    from .test_desk import ADMIN_ROLE, DEVON, STUDENT_ROLE, FakeCalendar, Person

    desk.forget_courses()
    school.forget_all()
    app = make_app(insights_admins=(TEACHER_ID,))
    app.extensions["calendar"] = FakeCalendar()
    head = Person(app, fake, TEACHER_ID, ADMIN_ROLE, "head@school.test", "Avery Admin")
    noor = Person(app, fake, 31, INSTRUCTOR_ROLE, "noor@school.test", "Noor Support")
    store = app.extensions["request_store"]
    store.put("absences", "a1", {"student_id": DEVON, "student_name": "Devon", "start": "2099-01-05", "end": "2099-01-06",
                                         "reasons": ["Family"], "status": "active", "created_at": "2098-12-01T00:00:00Z",
                                         "course_ids": [COURSE_ID], "note": "", "courses": {}})
    store.put("bookings", "b1", {"student_id": DEVON, "student_name": "Devon", "course_id": COURSE_ID, "course_name": "Algebra",
                                         "date": "2099-01-07", "start": "09:00", "status": "scheduled", "event_ids": [],
                                         "accommodations": ["Extended time"], "created_at": "2098-12-01T00:00:00Z"})
    assert noor.get("/api/requests?scope=all").get_json().get("all") is None
    assert noor.get("/api/requests/absences/a1").status_code == 404
    assert noor.post("/api/settings/absence_viewers/editors", {"people": [{"id": 31, "name": "Noor"}]}).status_code == 403
    assert head.post("/api/settings/absence_viewers/editors", {"people": [{"id": 31, "name": "Noor Support"}]}).status_code == 200
    with app.app_context():
        settings_store.forget()
    me = noor.get("/api/requests/me").get_json()
    assert me["sees_all"] == {"absences": True, "bookings": False} and me["admin"] is False
    all_ = noor.get("/api/requests?scope=all").get_json()["all"]
    assert [a["id"] for a in all_["absences"]] == ["a1"] and "bookings" not in all_
    assert noor.get("/api/requests/absences/a1").get_json()["relation"] == "viewer"
    assert noor.post("/api/requests/absences/a1/cancel", {}).status_code == 403
    assert noor.get("/api/settings").status_code == 403  # seeing requests isn't changing settings
    head.post("/api/settings/booking_viewers/editors", {"people": [{"id": 31, "name": "Noor Support"}]})
    with app.app_context():
        settings_store.forget()
    assert [b["id"] for b in noor.get("/api/requests?scope=all").get_json()["all"]["bookings"]] == ["b1"]
    assert noor.post("/api/requests/bookings/b1/cancel", {}).status_code == 403
