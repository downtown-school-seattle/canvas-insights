"""Term at a glance on student profiles: weekly counts and running grades
read from Canvas as the viewer, nothing kept."""

from datetime import date

from insights.term_strip import average, course_series, weeks_between

from .fake_canvas import COURSE_ID, TEACHER_ID
from .test_curriculum import INSTRUCTOR_ROLE
from .test_desk import DEVON, STUDENT_ROLE, Person
from .test_profile import OTHER, seed
from .test_recovery_counseling import admin, rapp  # noqa: F401


def sub(due, score=None, pts=10, missing=False, late=False, excused=False):
    return {"assignment": {"due_at": due + "T20:00:00Z", "points_possible": pts}, "score": score, "missing": missing, "late": late,
            "excused": excused, "workflow_state": "graded" if score is not None else "unsubmitted"}


def test_weeks_run_monday_to_monday_and_stop_at_twenty():
    w = weeks_between(date(2026, 9, 2), date(2026, 9, 20))
    assert [str(x) for x in w] == ["2026-08-31", "2026-09-07", "2026-09-14"]
    assert len(weeks_between(date(2025, 1, 1), date(2026, 9, 20))) == 20


def test_course_series_counts_by_due_week_and_runs_the_grade(rapp):  # noqa: F811
    weeks = weeks_between(date(2026, 9, 7), date(2026, 9, 27))   # Sep 7, 14, 21
    with rapp.app_context():
        s = course_series([sub("2026-09-08", 9), sub("2026-09-15", 5), sub("2026-09-16", missing=True),
                           sub("2026-09-17", 7, late=True), sub("2026-09-22", excused=True, missing=True)], weeks)
    assert s["missing"] == [0, 1, 0] and s["late"] == [0, 1, 0]
    assert s["pct"] == [90.0, 70.0, 70.0]          # 9/10, then 21/30, then nothing new
    assert s["week"] == [90.0, 60.0, None]          # that week's own graded work


def test_average_skips_courses_with_nothing_yet():
    assert average([[None, 80.0, 90.0], [None, None, 70.0]]) == [None, 80.0, 80.0]


def test_the_strip_reads_canvas_as_the_viewer_and_keeps_nothing(rapp, fake, admin, monkeypatch):  # noqa: F811
    from datetime import datetime, timezone

    from insights import term_strip

    monkeypatch.setattr(term_strip, "_now", lambda: datetime(2026, 12, 20, 18, tzinfo=timezone.utc))
    store = rapp.extensions["request_store"]
    seed(store)
    fake.histories[DEVON] = [{"id": COURSE_ID, "course_code": "M100", "name": "Algebra 1",
                              "term": {"name": "2026-27", "start_at": "2026-08-31T12:00:00Z"}}]
    before = {k: len(v) for k, v in store._data.items()}
    d = admin.get(f"/api/students/{DEVON}/term").get_json()
    assert d["weeks"][0] == "2026-08-31" and len(d["weeks"]) == len(d["missing"]) == len(d["average"])
    assert d["courses"][0]["name"] == "Algebra 1" and not d["canvas_note"]
    assert any(e["kind"] == "eap" for e in d["events"])           # the academic support plan, from Insights
    assert {k: len(v) for k, v in store._data.items()} == before   # nothing written down

    other = Person(rapp, fake, OTHER, INSTRUCTOR_ROLE, "o@school.test", "Olu Other")
    assert other.get(f"/api/students/{DEVON}/term").status_code == 403
    student = Person(rapp, fake, DEVON, STUDENT_ROLE, "devon@school.test", "Devon Dogwood")
    assert student.get(f"/api/students/{DEVON}/term").status_code == 403


def test_a_viewer_canvas_wont_answer_gets_a_note_not_an_error(rapp, fake, admin):  # noqa: F811
    seed(rapp.extensions["request_store"])
    teacher = Person(rapp, fake, 2004, INSTRUCTOR_ROLE, "ari@school.test", "Ari Advisor")   # the advisor
    d = teacher.get(f"/api/students/{DEVON}/term").get_json()
    assert "can't read" in d["canvas_note"] and d["weeks"]
