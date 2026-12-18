"""Report card readiness: one of each problem, and what doesn't count."""

from datetime import datetime, timedelta, timezone

from insights import readiness
from insights.sources import Assignment, CourseData, GradingPeriod, Student, Submission

NOW = datetime(2026, 12, 18, 17, 0, tzinfo=timezone.utc)
FALL = GradingPeriod(7, "Semester 1", NOW - timedelta(days=110), NOW - timedelta(days=3))
SPRING = GradingPeriod(8, "Semester 2", NOW - timedelta(days=2), NOW + timedelta(days=150))


def a(aid, name, due_days, **kw):
    base = dict(id=aid, name=name, due_at=NOW + timedelta(days=due_days) if due_days is not None else None, points_possible=10, submission_types=("online_upload",),
                published=True, grading_type="points", html_url=f"https://canvas/a/{aid}")
    return Assignment(**{**base, **kw})


def sub(aid, uid, state="graded", score=8.0, excused=False, posted=True, graded_days=None):
    return Submission(assignment_id=aid, user_id=uid, workflow_state=state, submitted_at=None,
                      graded_at=NOW + timedelta(days=graded_days) if graded_days is not None else None, score=score,
                      late=False, missing=False, late_policy_status=None, excused=excused, teacher_comment_count=0,
                      posted=posted)


def course():
    students = [Student(1, "Avery Ash", "Ash, Avery", ()), Student(2, "Blair Birch", "Birch, Blair", ())]
    assignments = [
        a(10, "Essay", -20),                                  # ungraded for Avery
        a(11, "Quiz 3", -10),                                  # blank for Blair
        a(12, "Lab report", -8),                               # graded, hidden for both
        a(13, "Final project", -5, published=False),            # unpublished, in the period
        a(14, "Reading log", -30),                             # excused / fine
        a(15, "Participation", None, due_at=None),             # no due date
        a(16, "Practice set", -12, counts=False),              # doesn't count: ignored
        a(17, "Survey", -12, grading_type="not_graded", points_possible=0),  # ignored
        a(18, "Next unit quiz", 5),                            # next period: ignored
    ]
    subs = [
        sub(10, 1, state="submitted", score=None), sub(10, 2),
        sub(11, 1), sub(11, 2, state="unsubmitted", score=None),
        sub(12, 1, posted=False), sub(12, 2, posted=False, graded_days=-1),
        sub(14, 1, excused=True, score=None), sub(14, 2),
        sub(16, 1, state="unsubmitted", score=None), sub(17, 2, state="unsubmitted", score=None),
        sub(18, 1, state="unsubmitted", score=None),
        sub(99, 1, state="submitted", score=None),            # an assignment that isn't listed
    ]
    return CourseData(1, "Biology", "BIO", students=students, assignments=assignments, submissions=subs, periods=[FALL, SPRING])


def names(r, kind):
    return {(i["assignment"], tuple(i["students"])) for i in r["items"][kind]}


def test_one_of_each_problem_in_the_period_that_just_ended():
    r = readiness.check(course(), None, NOW)
    assert r["period"]["label"] == "Semester 1"   # ended 3 days ago: report card season
    assert names(r, "ungraded") == {("Essay", ("Avery Ash",))}
    assert names(r, "blank") == {("Quiz 3", ("Blair Birch",))}
    assert names(r, "hidden") == {("Lab report", ("Avery Ash", "Blair Birch"))}
    assert names(r, "unpublished") == {("Final project", ())}
    assert names(r, "after") == {("Lab report", ("Blair Birch",))}   # graded yesterday, after the period ended
    assert names(r, "undated") == {("Participation", ())}
    assert r["counts"] == {"ungraded": 1, "blank": 1, "hidden": 2, "unpublished": 1, "after": 1, "undated": 1}
    assert r["ready"] is False and r["checked"] == 7   # practice set and survey don't count


def test_ready_when_only_things_worth_a_look_remain():
    c = course()
    c.submissions = [s for s in c.submissions if s.assignment_id not in (10, 11, 12)]
    c.assignments = [x for x in c.assignments if x.id != 13]
    r = readiness.check(c, "7", NOW)
    assert r["ready"] is True and r["counts"]["undated"] == 1


def test_the_period_in_progress_only_counts_work_already_due():
    r = readiness.check(course(), "8", NOW)
    assert r["period"]["label"] == "Semester 2"
    assert sum(r["counts"][k] for k in readiness.FIX) == 0   # the next-unit quiz isn't due yet
    assert r["counts"]["after"] == 0                          # the period hasn't ended


def test_long_after_a_period_ends_the_default_is_the_one_in_progress():
    later = NOW + timedelta(days=40)
    assert readiness.check(course(), None, later)["period"]["label"] == "Semester 2"
    no_periods = course()
    no_periods.periods = []
    assert readiness.check(no_periods, None, NOW)["period"]["key"] == "all"
