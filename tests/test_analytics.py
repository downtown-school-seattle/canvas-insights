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
    out = build_insights(course_from_fake(), SETTINGS, NOW)["views"]["all"]["all"]["feedback"]
    rows = out["assignments"]
    draft = by_name(rows, "Graphing project draft")
    assert draft["awaiting"] == 10  # i=6..17 minus i=7 and i=11 (missing)
    assert draft["oldest_wait_days"] == 2.7
    assert rows[0]["name"] == "Graphing project draft"  # most awaiting first
    first = by_name(rows, "Linear equations practice")
    assert first["median_turnaround_days"] == 2.1
    assert first["graded"] == 17 and first["awaiting"] == 0
    # How the class did: each graded score as a percentage, sorted, no names.
    assert len(first["spread"]) == 17 and first["spread"] == sorted(first["spread"])
    assert all(0 <= v <= 150 for v in first["spread"]) and first["median_pct"] == sorted(first["spread"])[8]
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
    out = build_insights(course_from_fake(), SETTINGS, NOW)["views"]["all"]["all"]["missing"]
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
    out = build_insights(course_from_fake(), SETTINGS, NOW)["views"]["all"]["all"]["blind_spots"]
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
    b2 = result["views"]["501"]["all"]["missing"]
    assert b2["summary"]["students"] == 9
    assert {r["name"] for r in b2["students"] if r["flagged"]} == {"Casey Cedar", "Devon Dogwood"}
    assert result["views"]["502"]["all"]["feedback"]["summary"]["awaiting"] == 8
    assert result["views"]["501"]["all"]["feedback"]["summary"]["awaiting"] == 2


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
    row = build_insights(data, strict, NOW)["views"]["all"]["all"]["missing"]["students"][0]
    assert row["recent_missing"] == 2 and row["flagged"]
    loose = SchoolSettings(missing_flag_threshold=2, recent_window_days=7)
    row = build_insights(data, loose, NOW)["views"]["all"]["all"]["missing"]["students"][0]
    assert row["recent_missing"] == 1 and not row["flagged"]


# --- Tags -------------------------------------------------------------------


def test_tags_from_titles_and_group_names():
    result = build_insights(course_from_fake(), SETTINGS, NOW)
    tags = {t["key"]: (t["label"], t["count"]) for t in result["tags"]}
    assert tags["all"][1] == 9
    assert tags["kind:S"] == ("Summative", 2)  # "(S)" title, and the "Assessments (S)" group
    assert tags["kind:F"] == ("Formative", 2)  # "(F)" titles
    assert tags["group:21"] == ("Homework", 5)
    # Titles lose their "(S)"/"(F)" prefix; the kind travels separately.
    rows = result["views"]["all"]["all"]["feedback"]["assignments"]
    slope = by_name(rows, "Slope investigation")
    assert slope["kind"] == "F"


def test_views_filter_by_tag():
    views = build_insights(course_from_fake(), SETTINGS, NOW)["views"]["all"]
    summative = [r["name"] for r in views["kind:S"]["feedback"]["assignments"]]
    assert sorted(summative) == ["Systems of equations quiz", "Unit 2 test (in class)"]
    # Missing work counts only that tag's assignments.
    devon = by_name(views["kind:S"]["missing"]["students"], "Devon Dogwood")
    assert devon["missing"] == 2
    homework_blind = [r["name"] for r in views["group:21"]["blind_spots"]["assignments"]]
    assert sorted(homework_blind) == ["Exit tickets", "Factoring worksheet (paper)"]


def test_kind_patterns_follow_settings():
    from insights.analytics import assignment_kind

    assert assignment_kind("(S) Test", "", SETTINGS) == "S"
    assert assignment_kind("Lab", "Formative work", SETTINGS) == "F"
    assert assignment_kind("Essay", "Major", SETTINGS) is None
    custom = SchoolSettings(summative_pattern=r"\bmajor\b", formative_pattern=r"\bminor\b")
    assert assignment_kind("Essay", "Major", custom) == "S"


# --- Students -----------------------------------------------------------------


def test_students_view_has_all_feedback_in_one_place():
    students = build_insights(course_from_fake(), SETTINGS, NOW)["students"]
    blake = by_name(students["students"], "Blake Birch")
    slope = next(r for r in blake["feedback"] if r["name"] == "Slope investigation")
    assert slope["pct"] == 85.0 and slope["kind"] == "F"
    assert set(slope["tags"]) == {"all", "kind:F", "group:21"}
    assert slope["comments"][0]["text"] and slope["comments"][0]["author"] == "Taylor Teacher"
    assert [m["criterion"] for m in slope["rubric"]] == ["Reasoning", "Communication"]
    assert slope["rubric"][1]["comments"] == "Label your axes"
    assert blake["comment_count"] >= 3
    assert blake["current_score"] == 84.0
    # Newest first.
    dues = [r["due_at"] for r in blake["feedback"] if r["due_at"]]
    assert dues == sorted(dues, reverse=True)


def test_support_flags():
    students = build_insights(course_from_fake(), SETTINGS, NOW)["students"]
    devon = by_name(students["students"], "Devon Dogwood")
    assert {f["key"] for f in devon["flags"]} == {"missing", "low_grade", "inactive"}
    assert next(f["detail"] for f in devon["flags"] if f["key"] == "low_grade") == "Current grade 59%"
    assert students["students"][0]["flags"]  # flagged students first
    assert students["summary"]["by_flag"]["low_grade"] == 3
    strict = SchoolSettings(low_summative_threshold=85)
    flagged = build_insights(course_from_fake(), strict, NOW)["students"]["summary"]["by_flag"]["low_summative"]
    assert flagged > 0


def _student_with_scores(pcts_oldest_first, late=()):
    student = Student(1, "A B", "B, A", ())
    assignments, subs = [], []
    for i, pct in enumerate(pcts_oldest_first):
        due = NOW - timedelta(days=len(pcts_oldest_first) - i)
        assignments.append(Assignment(i + 1, f"A{i}", due, 100, ("online_upload",), True, "points"))
        subs.append(Submission(i + 1, 1, "graded", due, due, pct, i in late, False, None, False, 0, due))
    return CourseData(1, "C", "C", students=[student], assignments=assignments, submissions=subs)


def test_declining_scores_flag():
    data = _student_with_scores([90, 88, 92, 86, 70, 72, 68, 74])
    flags = build_insights(data, SchoolSettings(), NOW)["students"]["students"][0]["flags"]
    decline = next(f for f in flags if f["key"] == "declining")
    assert "71%" in decline["detail"] and "89%" in decline["detail"]
    steady = _student_with_scores([80, 82, 79, 81, 80, 78, 82, 80])
    assert not build_insights(steady, SchoolSettings(), NOW)["students"]["students"][0]["flags"]


def test_often_late_flag():
    data = _student_with_scores([90, 90, 90, 90], late=(0, 1, 2))
    keys = {f["key"] for f in build_insights(data, SchoolSettings(), NOW)["students"]["students"][0]["flags"]}
    assert keys == {"often_late"}


def test_graded_work_counts_as_turned_in():
    """Work scored without an online submission (common in math) must not
    trigger "nothing turned in lately"."""
    student = Student(1, "A B", "B, A", ())
    assignments, subs = [], []
    for i in range(3):
        due = NOW - timedelta(days=3 + i)
        assignments.append(Assignment(i + 1, f"P{i}", due, 1, ("online_upload",), True, "points"))
        subs.append(Submission(i + 1, 1, "graded", None, due, 1, False, False, None, False, 0, due))
    data = CourseData(1, "C", "C", students=[student], assignments=assignments, submissions=subs)
    assert build_insights(data, SchoolSettings(), NOW)["students"]["students"][0]["flags"] == []


def test_ungraded_paper_work_does_not_count_against_students():
    student = Student(1, "A B", "B, A", ())
    assignments = [Assignment(i + 1, f"W{i}", NOW - timedelta(days=2 + i), 10, ("on_paper",), True, "points") for i in range(3)]
    subs = [Submission(a.id, 1, "unsubmitted", None, None, None, False, False, None, False, 0, a.due_at) for a in assignments]
    data = CourseData(1, "C", "C", students=[student], assignments=assignments, submissions=subs)
    assert build_insights(data, SchoolSettings(), NOW)["students"]["students"][0]["flags"] == []


def test_group_matching_a_kind_is_not_a_second_chip():
    from insights.sources import AssignmentGroup

    a1 = Assignment(1, "Quiz", NOW, 10, ("online_quiz",), True, "points", group_id=5)
    a2 = Assignment(2, "HW", NOW, 10, ("online_upload",), True, "points", group_id=6)
    data = CourseData(1, "C", "C", assignments=[a1, a2],
                      groups=[AssignmentGroup(5, "Summative Assignments (S)"), AssignmentGroup(6, "Homework")])
    keys = [t["key"] for t in build_insights(data, SchoolSettings(), NOW)["tags"]]
    assert keys == ["all", "kind:S", "group:6"]



# --- Differentiation tags -------------------------------------------------------


def test_differentiation_tags_on_students_and_as_groups():
    result = build_insights(course_from_fake(), SETTINGS, NOW)
    students = result["students"]["students"]
    casey = by_name(students, "Casey Cedar")  # 1002
    assert casey["diff_tags"] == ["tag:901", "tag:902"]
    level1 = next(g for g in result["groups"] if g["key"] == "tag:902")
    assert (level1["label"], level1["short"], level1["set"]) == ("Reading support: Level 1", "Level 1", "Reading support")
    ext_group = next(g for g in result["groups"] if g["key"] == "tag:901")
    assert (ext_group["short"], ext_group["set"]) == ("Extended time", "")
    assert "tag:901" in casey["group_keys"] and "501" in casey["group_keys"]
    assert by_name(students, "Avery Ash")["diff_tags"] == []  # only in a collaborative group
    ext = next(g for g in result["groups"] if g["label"] == "Extended time")
    assert ext["students"] == 3 and ext["type"] == "tag"
    missing = result["views"][ext["key"]]["all"]["missing"]
    assert {r["name"] for r in missing["students"]} == {"Casey Cedar", "Devon Dogwood", "Logan Larch"}
    assert by_name(missing["students"], "Devon Dogwood")["diff_tags"] == ["tag:901"]



# --- Grading periods ----------------------------------------------------------


def test_grading_periods_default_to_the_current_one_and_filter_by_due_date():
    data = course_from_fake()
    full = build_insights(data, SETTINGS, NOW)
    assert [p["label"] for p in full["periods"]] == ["All year", "Q1", "Q2"]
    assert [p["current"] for p in full["periods"]] == [False, False, True]

    q2 = build_insights(data, SETTINGS, NOW, group="all", tag="all", period=None)
    assert q2["selected"]["period"] == "32"
    names = {r["name"] for r in q2["views"]["all"]["all"]["feedback"]["assignments"]}
    # Due in the last 10 days, or later; nothing from Q1, nothing undated.
    assert "Graphing project draft" in names and "Systems of equations quiz" in names
    assert "Linear equations practice" not in names and "Unit 2 test (in class)" not in names
    assert "Exit tickets" not in names
    q1 = build_insights(data, SETTINGS, NOW, group="all", tag="all", period="31")
    q1_names = {r["name"] for r in q1["views"]["all"]["all"]["feedback"]["assignments"]}
    assert "Linear equations practice" in q1_names and "Graphing project draft" not in q1_names
    # Student feedback follows the period too.
    blake = by_name(q1["students"]["students"], "Blake Birch")
    assert all(r["name"] != "Graphing project draft" for r in blake["feedback"])


def test_unknown_period_falls_back_to_all_year():
    result = build_insights(course_from_fake(), SETTINGS, NOW, group="all", tag="all", period="999")
    assert result["selected"]["period"] == "all"


def test_course_without_grading_periods():
    data = CourseData(1, "C", "C")
    result = build_insights(data, SETTINGS, NOW, group="all", tag="all", period=None)
    assert result["periods"] == [{"key": "all", "label": "All year", "current": False}]
    assert result["selected"]["period"] == "all"
