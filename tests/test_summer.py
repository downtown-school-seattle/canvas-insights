"""New school year: each step's state from what Insights keeps, the order they depend on, and who may see it."""

from datetime import date

from insights import summer

from .fake_canvas import TEACHER_ID
from .test_blackbaud import admin, bbapp  # noqa: F401
from .test_curriculum import INSTRUCTOR_ROLE
from .test_desk import Person


def test_the_year_is_the_one_starting_this_fall():
    assert summer.years(date(2027, 3, 1)) == ["2027-28", "2026-27"]
    assert summer.years(date(2027, 8, 20)) == ["2027-28", "2026-27"]
    assert summer.years(date(2027, 10, 1)) == ["2028-29", "2027-28"]


def test_steps_wait_for_the_ones_they_depend_on_and_tick_from_what_is_kept(bbapp, fake, admin):  # noqa: F811
    from insights import lifecycle

    year = admin.get("/api/summer").get_json()["year"]
    steps = {s["key"]: s for s in admin.get(f"/api/summer?year={year}").get_json()["steps"]}
    assert list(steps) == ["terms", "courses", "content", "advisories", "accounts", "dates", "course_setup"]
    assert steps["terms"]["state"] == "ready" and steps["courses"]["state"] == "waiting"
    assert steps["courses"]["waiting_for"] == ["terms"] and steps["content"]["state"] == "waiting"
    # Terms matched: the compare is next.
    admin.post("/api/blackbaud/config", {"changes": {"terms": {year: {"Full year": 77}}}})
    store = bbapp.extensions["request_store"]
    store.put(*lifecycle.PLAN, {"at": "2027-08-02T08:00:00+00:00", "actions": [
        {"id": "a1", "system": "google", "verb": "create", "email": "new@school.test"},
        {"id": "a2", "system": "google", "verb": "create", "email": "done@school.test", "done": {"at": "x"}}]})
    steps = {s["key"]: s for s in admin.get(f"/api/summer?year={year}").get_json()["steps"]}
    assert steps["terms"]["state"] == "done" and steps["courses"]["state"] == "ready"
    assert steps["accounts"]["state"] == "ready" and steps["accounts"]["ready"] == ["a1"]
    assert admin.get("/api/summer?year=1999-00").status_code == 400


def test_only_insights_admins(bbapp, fake, admin):  # noqa: F811
    teacher = Person(bbapp, fake, TEACHER_ID, INSTRUCTOR_ROLE, "tara@school.test", "Tara Teacher")
    assert teacher.get("/api/summer").status_code == 403


def test_the_years_dates_count_only_inside_that_year():
    from types import SimpleNamespace
    from unittest import mock

    marks = [("Winter break", "break", "2027-12-20", "2028-01-02"), ("Last year's", "break", "2027-03-01", "2027-03-05")]
    with mock.patch.object(summer.ss, "school", lambda: SimpleNamespace(year_marks=marks)):
        assert summer._dates("2027-28")["state"] == "done" and "1 break" in summer._dates("2027-28")["detail"]
        assert summer._dates("2028-29")["state"] == "ready"
