from datetime import datetime, timedelta, timezone

from insights.analytics import build_insights, section_labels
from insights.config import SchoolSettings
from insights.sources import Assignment, CourseData, Section, Student, Submission

from .fake_canvas import FakeCanvas, fake_session

NOW = datetime(2026, 11, 20, 18, 0, tzinfo=timezone.utc)
SETTINGS = SchoolSettings(section_label_pattern=r"(Block ?\d+)")


def course_from_fake():
    from insights.canvas import CanvasClient
    from insights.sources import LiveCanvasSource

    fake = FakeCanvas(now=NOW)
    client = CanvasClient("https://canvas.test", fake.access_token, fake_session(fake), sleep=lambda s: None)
    return LiveCanvasSource(client).fetch_course(101)


def by_name(rows, name):
    return next(r for r in rows if r["name"] == name)


def test_section_labels_use_pattern_then_name():
    secs = [Section(1, "Algebra (Block 2)", "2026-ALG-Block 2"), Section(2, "Advisory", None)]
    assert section_labels(secs, r"(Block ?\d+)") == {1: "Block 2", 2: "Advisory"}
    assert section_labels(secs, "") == {1: "Algebra (Block 2)", 2: "Advisory"}


def test_feedback_view():
    out = build_insights(course_from_fake(), SETTINGS, NOW)["views"]["all"]["feedback"]
    rows = out["assignments"]
    draft = by_name(rows, "Graphing project draft")
    assert draft["awaiting"] == 10  # i=6..17 minus i=7 and i=11 (missing)
    assert draft["oldest_wait_days"] == 2.7
    assert rows[0]["name"] == "Graphing project draft"  # most awaiting first
    first = by_name(rows, "Linear equations practice")
    assert first["median_turnaround_days"] == 2.1
    assert first["graded"] == 17 and first["awaiting"] == 0
    # Paper work graded with no submission time: no turnaround, still counted.
    paper = by_name(rows, "Unit 2 test (in class)")
    assert paper["graded"] == 16 and paper["median_turnaround_days"] is None
    names = {r["name"] for r in rows}
    assert "Class survey" not in names  # not graded
    assert "Polynomials reflection" not in names  # unpublished
    assert "Quadratics project" not in names  # nothing submitted yet
    assert out["summary"]["awaiting"] == 10
    assert 0 < out["summary"]["comment_rate"] < 1


def test_missing_view_flags_recent_missing_work():
    out = build_insights(course_from_fake(), SETTINGS, NOW)["views"]["all"]["missing"]
    flagged = [r["name"] for r in out["students"] if r["flagged"]]
    assert set(flagged) == {"Casey Cedar", "Devon Dogwood", "Logan Larch"}
    assert out["students"][0]["flagged"]
    devon = by_name(out["students"], "Devon Dogwood")
    # 1 (20 days ago, outside window), 2, 3, 4, 5, and paper test 7 marked by hand
    assert devon["missing"] == 6 and devon["recent_missing"] == 5
    assert devon["sections"] == ["Block 2"]
    assert devon["missing_items"][0]["name"] == "Graphing project draft"  # newest first
    harper = by_name(out["students"], "Harper Hazel")  # i=7: one missing
    assert harper["missing"] == 1 and not harper["flagged"]
    finley = by_name(out["students"], "Finley Fir")  # i=5: one late
    assert finley["late"] == 1
    reese = by_name(out["students"], "Reese Rowan")  # excused on #2
    assert reese["missing"] == 0
    assert out["summary"]["threshold"] == 3


def test_blind_spot_view():
    out = build_insights(course_from_fake(), SETTINGS, NOW)["views"]["all"]["blind_spots"]
    reasons = {r["name"]: r["reason"] for r in out["assignments"]}
    assert reasons == {
        "Factoring worksheet (paper)": "untracked_type",
        "Exit tickets": "no_due_date",
        "Polynomials reflection": "unpublished_past_due",
    }
    worksheet = by_name(out["assignments"], "Factoring worksheet (paper)")
    assert worksheet["students_without_score"] == 9
    # Section-specific due dates are not a missing due date.
    assert "Inequalities homework" not in reasons
    # Paper work with absences marked by hand is tracked.
    assert "Unit 2 test (in class)" not in reasons
    assert out["summary"]["graded_assignments"] == 9
    assert out["summary"]["tracked_share"] == round(1 - 2 / 9, 3)


def test_views_per_section():
    result = build_insights(course_from_fake(), SETTINGS, NOW)
    b2 = result["views"]["501"]["missing"]
    assert b2["summary"]["students"] == 9
    assert {r["name"] for r in b2["students"] if r["flagged"]} == {"Casey Cedar", "Devon Dogwood"}
    assert result["views"]["502"]["feedback"]["summary"]["awaiting"] == 8
    assert result["views"]["501"]["feedback"]["summary"]["awaiting"] == 2


def test_single_section_course_has_no_section_picker():
    student = Student(1, "A B", "B, A", (10,))
    data = CourseData(1, "C", "C", sections=[Section(10, "Only", None)], students=[student])
    assert [g["key"] for g in build_insights(data, SETTINGS, NOW)["groups"]] == ["all"]


def test_missing_window_and_threshold_follow_settings():
    a = Assignment(1, "HW", NOW - timedelta(days=20), 10, ("online_upload",), True, "points")
    b = Assignment(2, "HW2", NOW - timedelta(days=2), 10, ("online_upload",), True, "points")
    student = Student(1, "A B", "B, A", ())
    subs = [
        Submission(1, 1, "unsubmitted", None, None, None, False, True, None, False, 0, a.due_at),
        Submission(2, 1, "unsubmitted", None, None, None, False, True, None, False, 0, b.due_at),
    ]
    data = CourseData(1, "C", "C", students=[student], assignments=[a, b], submissions=subs)
    strict = SchoolSettings(missing_flag_threshold=2, recent_window_days=30)
    row = build_insights(data, strict, NOW)["views"]["all"]["missing"]["students"][0]
    assert row["recent_missing"] == 2 and row["flagged"]
    loose = SchoolSettings(missing_flag_threshold=2, recent_window_days=7)
    row = build_insights(data, loose, NOW)["views"]["all"]["missing"]["students"][0]
    assert row["recent_missing"] == 1 and not row["flagged"]
