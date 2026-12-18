"""End of term: close courses whose own end date has passed, and check next
term's are ready. Each change is ticked, made in Canvas, and undoable."""

from datetime import date, datetime, timedelta, timezone

from .fake_canvas import FakeCanvas
from .test_blackbaud import admin, bbapp  # noqa: F401  (fake comes from conftest)


def day(n):
    return (date.today() + timedelta(days=n)).isoformat()


def setup(fake):
    fake.terms = [{"id": 71, "name": "2026-27", "start_at": day(-100) + "T08:00:00Z", "end_at": day(170) + "T08:00:00Z"},
                  {"id": 72, "name": "Spring 2027", "start_at": day(20) + "T08:00:00Z", "end_at": day(170) + "T08:00:00Z"}]
    fall = FakeCanvas.blank_course({"id": 801, "name": "Fall Chemistry", "course_code": "CHEM-F", "enrollment_term_id": 71,
                                    "workflow_state": "available", "end_at": day(-5) + "T23:00:00Z",
                                    "restrict_enrollments_to_course_dates": False})
    fall["enrollments"] = [{"user_id": 1}]
    kept = FakeCanvas.blank_course({"id": 802, "name": "Fall Art", "course_code": "ART-F", "enrollment_term_id": 71,
                                    "workflow_state": "available", "end_at": day(-5) + "T23:00:00Z",
                                    "restrict_enrollments_to_course_dates": True})
    ready = FakeCanvas.blank_course({"id": 803, "name": "Spring Physics", "course_code": "PHYS-S", "enrollment_term_id": 72,
                                     "workflow_state": "claimed"})
    ready["enrollments"] = [{"user_id": 1}]
    ready["modules"] = [{"id": 1, "name": "Unit 1"}]
    empty = FakeCanvas.blank_course({"id": 804, "name": "Spring Ceramics", "course_code": "ART-S", "enrollment_term_id": 72,
                                     "workflow_state": "available"})
    for c in (fall, kept, ready, empty):
        c["term"] = next({"name": t["name"], "start_at": t["start_at"]} for t in fake.terms if t["id"] == c["course"]["enrollment_term_id"])

    fake.courses.update({801: fall, 802: kept, 803: ready, 804: empty})


def test_check_close_publish_and_undo(bbapp, fake, admin):
    setup(fake)
    resp = admin.post("/api/term-end/check")
    run = resp.get_json()
    assert resp.status_code == 200, run
    assert [r["name"] for r in run["ended"]] == ["Fall Chemistry"]            # Fall Art already keeps to its dates
    assert run["ended"][0]["default"] and "read-only" in run["ended"][0]["label"]
    starting = {r["name"]: r for r in run["starting"]}
    assert starting["Spring Physics"]["kind"] == "publish" and starting["Spring Physics"]["default"]
    assert starting["Spring Ceramics"]["kind"] == "starting"
    assert set(starting["Spring Ceramics"]["problems"]) == {"no students", "nothing in it yet"}
    assert run["terms"]["soon"] == ["Spring 2027"]

    ids = [run["ended"][0]["id"], starting["Spring Physics"]["id"], starting["Spring Ceramics"]["id"]]
    out = admin.post(f"/api/term-end/runs/{run['id']}/apply", {"ids": ids}).get_json()
    assert out["left"] == 0 and len(out["applied"]) == 2                     # Ceramics has nothing to make
    assert fake.courses[801]["course"]["restrict_enrollments_to_course_dates"] is True
    assert fake.courses[803]["course"]["workflow_state"] == "available"
    assert admin.post(f"/api/term-end/runs/{run['id']}/apply", {"ids": ids}).status_code == 400   # nothing left to make

    undone = admin.post(f"/api/term-end/runs/{run['id']}/undo").get_json()
    assert undone["undone"] == 2 and undone["failed"] == 0
    assert fake.courses[801]["course"]["restrict_enrollments_to_course_dates"] is False
    assert fake.courses[803]["course"]["workflow_state"] == "claimed"


def test_only_courses_and_rosters_people(bbapp, fake):
    from .test_blackbaud import INSTRUCTOR_ROLE, Person

    setup(fake)
    teacher = Person(bbapp, fake, 2009, INSTRUCTOR_ROLE, "t@school.test", "Terry Teacher")
    assert teacher.post("/api/term-end/check").status_code == 403
