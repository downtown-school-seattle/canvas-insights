"""Patterns: who's changing, whether support helped, courses and support,
and accommodations used. Grades are only ever worked out in memory."""

import json
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace as NS
from zoneinfo import ZoneInfo

from insights import patterns

from .fake_canvas import TEACHER_ID
from .test_curriculum import INSTRUCTOR_ROLE
from .test_desk import Person
from .test_recovery_counseling import admin, rapp, today  # noqa: F401

TZ = ZoneInfo("America/Los_Angeles")
ANA, BEN = 3001, 3002


def _at(d: date):
    return datetime(d.year, d.month, d.day, 23, 0, tzinfo=TZ)


def _course(weeks, plan):
    """plan: {student: [(week index, score out of 10 or None, missing)]}."""
    assignments, subs, n = [], [], 0
    for uid, rows in plan.items():
        for wk, score, missing in rows:
            n += 1
            due = _at(weeks[wk] + timedelta(days=2))
            assignments.append(NS(id=n, points_possible=10, due_at=due))
            subs.append(NS(assignment_id=n, user_id=uid, excused=False, due_at=due, missing=missing, score=score,
                           workflow_state="graded" if score is not None else "unsubmitted", graded_at=due))
    return NS(assignments=assignments, submissions=subs)


def test_weeks_are_worked_out_per_student():
    weeks = patterns.weeks_to(date(2026, 12, 21), 6)
    assert weeks[-1] == date(2026, 12, 21) and weeks[0] == date(2026, 11, 16)
    got = patterns.course_weeks(_course(weeks, {ANA: [(0, 9, False), (1, 7, False), (2, None, True)]}), weeks, TZ)
    assert got[ANA]["missing"] == [0, 0, 1, 0, 0, 0]
    assert got[ANA]["week"][:2] == [90.0, 70.0] and got[ANA]["pct"][1] == 80.0


def _school(weeks, plan):
    data = patterns.course_weeks(_course(weeks, plan), weeks, TZ)
    students = {sid: {"name": name, "courses": [{"name": "Algebra 1", "weekly": data.get(sid)}]}
                for sid, name in ((ANA, "Ana Aspen"), (BEN, "Ben Birch"))}
    return NS(students=students, weeks=weeks, fetched_at=0, skipped=[])


def test_who_is_changing_and_did_the_support_help(rapp, admin, monkeypatch):  # noqa: F811
    t = today()
    weeks = patterns.weeks_to(t, 20)
    ana = [(i, 9, False) for i in range(14, 18)] + [(18, 5, False), (19, 4, False), (18, None, True), (19, None, True), (19, None, True)]
    ben = [(i, 5, i < 14) for i in range(10, 14)] + [(i, 9, False) for i in range(14, 20)]
    school = _school(weeks, {ANA: ana, BEN: ben})
    with rapp.test_request_context():
        got = {r["name"]: r for r in patterns.changes(school, t)}
        assert got["Ana Aspen"]["way"] == "down" and any("missing" in x for x in got["Ana Aspen"]["reasons"])
        assert any("Graded work" in x for x in got["Ana Aspen"]["reasons"])
        assert "Ben Birch" not in got or got["Ben Birch"]["way"] == "up"

    # Ben's work recovery plan started in week 14: worse before, better after.
    st = rapp.extensions["request_store"]
    st.put("recovery_plans", "r1", {"student_id": BEN, "student_name": "Ben Birch", "created_at": weeks[14].isoformat() + "T12:00:00Z",
                                    "status": "open", "courses": {}})
    st.put("recovery_plans", "r2", {"student_id": ANA, "student_name": "Ana Aspen", "created_at": weeks[19].isoformat() + "T12:00:00Z",
                                    "status": "open", "courses": {}})
    with rapp.test_request_context():
        rows = patterns.supports(school, t)
        ben = next(r for r in rows if r["sid"] == BEN)
        assert ben["missing_before"] > ben["missing_after"] and ben["graded_after"] > ben["graded_before"] and ben["way"] == "better"
        assert next(r for r in rows if r["sid"] == ANA).get("too_soon")
        s = patterns.summary(rows)[0]
        assert s["kind"] == "recovery" and s["n"] == 1 and s["better"] == 1 and s["waiting"] == 1 and s["missing_change"] < 0

    # Through the page: only the team; read with Student support's access; nothing written down.
    from insights import support

    monkeypatch.setattr(support, "_allowed", lambda: True)
    monkeypatch.setattr(support, "_school", lambda fresh=False: (school, None))
    before = {c: len(st.all(c)) for c in ("recovery_plans", "people")}
    got = admin.get("/api/patterns/changes").get_json()
    assert [r["name"] for r in got["students"]][0] == "Ana Aspen"
    assert admin.get("/api/patterns/support").get_json()["summary"][0]["better"] == 1
    assert {c: len(st.all(c)) for c in before} == before
    assert "pct" not in json.dumps(st.get("app_meta", "official_notes_counts") or {})


def test_courses_and_support_and_accommodations_used(rapp, fake, admin):  # noqa: F811
    from insights.accommodation_tags import COLLECTION, HOLDERS
    from insights.workload import COURSES

    st = rapp.extensions["request_store"]
    t = today()
    st.put(COURSES, "1", {"course_id": 1, "name": "Algebra 1 - 2", "students": [ANA, BEN] + list(range(4000, 4008)), "teacher_ids": [TEACHER_ID],
                          "items": [{"id": i, "name": f"Test {i}", "due": str(t - timedelta(days=7 * i))} for i in range(1, 4)]})
    st.put(COURSES, "2", {"course_id": 2, "name": "Art", "students": list(range(4000, 4020)), "items": []})
    st.put("recovery_plans", "r1", {"student_id": ANA, "courses": {"1": {"name": "Algebra 1"}}})
    st.put("eap_cases", "c1", {"student_id": BEN, "course": "Algebra 1 - 5", "input": {}})
    st.put("bookings", "b1", {"student_id": BEN, "course_name": "Algebra 1", "date": str(t - timedelta(days=3)), "status": "scheduled",
                              "created_at": (datetime.now(timezone.utc) - timedelta(days=10)).isoformat()})
    st.put(COLLECTION, HOLDERS, {"students": {str(ANA): ["ext"], str(BEN): ["ext"]}})
    st.put("planner_students", str(ANA), {"student_id": ANA, "name": "Ana Aspen", "email": "ana@school.test"})
    teacher = Person(rapp, fake, 2004, INSTRUCTOR_ROLE, "ari@school.test", "Ari Advisor")
    assert teacher.get("/api/patterns/courses").status_code == 403

    rows = admin.get("/api/patterns/courses").get_json()["courses"]
    alg = rows[0]
    assert alg["course"] == "Algebra 1" and alg["recovery"] == 1 and alg["eap"] == 1 and alg["tests"] == 1
    assert alg["students"] == 10 and alg["per10"] == 2.0 and not any(r["course"] == "Art" for r in rows)
    assert "teacher" not in json.dumps(rows).lower()

    assert admin.get("/api/patterns/accommodations").get_json() == {"students": [], "mapped": False}
    with rapp.test_request_context():
        from insights import settings_store

        acc = settings_store.school().accommodations[0]
        settings_store.save("requests", {"accommodation_tags": [{"key": "ext", "label": "Extended time", "as": acc}]}, "Test")
        settings_store.forget()
    got = admin.get("/api/patterns/accommodations").get_json()["students"]
    assert [(r["name"], r["booked"]) for r in got] == [("Ana Aspen", 0)]      # Ben booked, with notice
