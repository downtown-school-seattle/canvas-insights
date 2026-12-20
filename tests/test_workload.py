"""Test & project calendar: major work by day, heavy days, and trying a date."""

from datetime import datetime, timedelta, timezone

from insights import curriculum, workload

from .fake_canvas import COURSE_ID, SECOND_COURSE_ID, TEACHER_ID
from .test_blackbaud import admin, bbapp  # noqa: F401
from .test_curriculum import INSTRUCTOR_ROLE
from .test_desk import Person


def test_heavy_days_and_trying_a_date(bbapp, fake, admin, monkeypatch):
    rows = [{"id": COURSE_ID, "name": "Algebra 1", "code": "ALG1", "teacher_ids": [TEACHER_ID], "teachers": ["Taylor Teacher"]},
            {"id": SECOND_COURSE_ID, "name": "Biology", "code": "BIO", "teacher_ids": [999], "teachers": ["Someone Else"]}]
    monkeypatch.setattr(curriculum, "_all_courses", lambda client, year: rows)
    soon = datetime.now(timezone.utc).replace(hour=20, minute=0, second=0, microsecond=0) + timedelta(days=2)
    while soon.weekday() >= 5:
        soon += timedelta(days=1)
    due = soon.isoformat().replace("+00:00", "Z")
    with bbapp.app_context():
        day = str(soon.astimezone(workload._tz()).date())
    fake.courses[COURSE_ID]["assignments"] = [{"id": 1, "name": "(S) Unit 3 test", "due_at": due, "published": True},
                                              {"id": 2, "name": "(F) Practice", "due_at": due, "published": True}]
    fake.courses[SECOND_COURSE_ID]["assignments"] = [{"id": 3, "name": "(S) Cell lab report", "due_at": due, "published": True},
                                                     {"id": 4, "name": "(S) Draft, unpublished", "due_at": due, "published": False}]
    e = lambda uid: {"user_id": uid, "type": "StudentEnrollment", "enrollment_state": "active"}  # noqa: E731
    fake.courses[COURSE_ID]["enrollments"] = [e(1003), e(1001)]
    fake.courses[SECOND_COURSE_ID]["enrollments"] = [e(1003), e(1006)]
    store = bbapp.extensions["request_store"]
    store.put("planner_students", "1003", {"student_id": 1003, "name": "Sam Both", "class_of": 2028})

    teacher = Person(bbapp, fake, TEACHER_ID, INSTRUCTOR_ROLE, "t@school.test", "Taylor Teacher")
    assert teacher.post("/api/workload/read", {}).status_code == 403        # reading every course takes an account sign-in
    m = admin.post("/api/workload/read", {}).get_json()
    assert m["read"] and m["courses"] == 2
    kept = store.get(workload.COURSES, str(COURSE_ID))
    assert [i["name"] for i in kept["items"]] == ["Unit 3 test"] and "grade" not in str(kept)
    assert admin.post("/api/workload/read", {"if_stale": True}).get_json() == {"read": False}

    assert admin.post("/api/workload/settings", {"limit": 2}).status_code == 200
    page = teacher.get("/api/workload").get_json()
    g = page["grid"][day]
    assert len(g["items"]) == 2 and g["years"]["2028"]["heavy"] == 1          # Sam has both
    assert [s["name"] for s in g["mine"]["heavy"]] == ["Sam Both"]
    assert [c["name"] for c in page["mine"]] == ["Algebra 1"]

    tried = teacher.get(f"/api/workload/try?course={COURSE_ID}&day={day}").get_json()
    assert tried["already"] == 1 and [s["name"] for s in tried["over"]] == ["Sam Both"] and tried["own"] == ["Unit 3 test"]
    assert teacher.get(f"/api/workload/try?course={SECOND_COURSE_ID}&day={day}").status_code == 403
    assert teacher.post("/api/workload/settings", {"limit": 4}).status_code == 403
