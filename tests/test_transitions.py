"""Arrivals & exits: one checklist per student joining or leaving mid-year."""

from .test_curriculum import admin, cmap_app, teacher  # noqa: F401
from .test_desk import DEVON
from .fake_canvas import COURSE_ID

TODAY = "2026-12-01"


def start(person, **kw):
    body = {"kind": "arrival", "student_id": DEVON, "student_name": "Devon Dogwood", "date": "2027-01-05", **kw}
    return person.post("/api/transitions", body)


def test_only_the_people_named_handle_them(teacher, admin):
    assert teacher.get("/api/transitions").status_code == 403
    assert start(teacher).status_code == 403
    assert admin.get("/api/transitions").status_code == 200


def test_an_arrival_checklist_works_out_what_is_done(admin, cmap_app):
    resp = start(admin, note="From Lincoln High")
    assert resp.status_code == 201, resp.data
    case = resp.get_json()
    keys = [s["key"] for s in case["steps"]]
    assert keys == ["classes", "advisor", "accommodations", "plan", "records_in", "recovery", "welcome"]
    assert all(s["state"] == "todo" for s in case["steps"])
    # One open checklist per student and kind.
    assert start(admin).status_code == 409
    # An advisor set in the planner ticks that step off by itself.
    store = cmap_app.extensions["request_store"]
    store.put("planner_meta", "advisees", {"map": {str(DEVON): [{"id": 7, "name": "Riley Advisor"}]}})
    case = admin.get(f"/api/transitions/{case['id']}").get_json()
    advisor = next(s for s in case["steps"] if s["key"] == "advisor")
    assert advisor["state"] == "done" and "Riley Advisor" in advisor["detail"]
    # Steps Insights can't see are ticked by hand, with who and when.
    out = admin.post(f"/api/transitions/{case['id']}", {"tick": "accommodations"}).get_json()
    acc = next(s for s in out["steps"] if s["key"] == "accommodations")
    assert acc["state"] == "done" and acc["ticked_by"]
    assert admin.post(f"/api/transitions/{case['id']}", {"tick": "nope"}).status_code == 404
    # Home lists it for the people who handle it.
    items = admin.get("/api/home").get_json()["items"]
    assert any(i["area"] == "transitions" and "Devon Dogwood" in i["title"] for i in items)
    # Closing it takes it off Home.
    admin.post(f"/api/transitions/{case['id']}", {"status": "closed"})
    assert not any(i["area"] == "transitions" for i in admin.get("/api/home").get_json()["items"])


def test_an_exit_makes_enrollments_inactive_after_a_look(admin, fake, cmap_app):
    course = fake.courses[COURSE_ID]
    course["enrollments"].append({"id": 9001, "user_id": DEVON, "type": "StudentEnrollment", "course_section_id": 501,
                                  "enrollment_state": "active", "user": {"id": DEVON, "name": "Devon Dogwood"}})
    fake.histories[DEVON] = [{**course["course"], "term": {"name": "Full year"}}]
    case = start(admin, kind="exit", date="2026-12-18").get_json()
    assert [s["key"] for s in case["steps"]] == ["classes", "plans", "requests", "advisor", "records"]
    listed = admin.get(f"/api/transitions/{case['id']}/enrollments").get_json()["enrollments"]
    assert [e["enrollment_id"] for e in listed] == [9001]
    out = admin.post(f"/api/transitions/{case['id']}/enrollments/inactivate", {"enrollments": [9001]}).get_json()
    assert out["results"][0]["ok"]
    assert next(e for e in course["enrollments"] if e.get("id") == 9001)["enrollment_state"] == "inactive"
    assert next(s for s in out["case"]["steps"] if s["key"] == "classes")["state"] == "done"
    assert any("Made inactive" in h["what"] for h in out["case"]["history"])
    # An exit needs a student from the list, so their classes can be found.
    assert start(admin, kind="exit", student_id=0, student_name="Someone").status_code == 400


def test_an_exit_lists_open_plans_and_upcoming_requests(admin, cmap_app):
    store = cmap_app.extensions["request_store"]
    store.put("recovery_plans", "r1", {"student_id": DEVON, "status": "open", "courses": {}})
    store.put("absences", "a1", {"student_id": DEVON, "status": "active", "start": "2099-01-01", "end": "2099-01-02"})
    case = start(admin, kind="exit", date="2026-12-18").get_json()
    by = {s["key"]: s for s in case["steps"]}
    assert by["plans"]["state"] == "todo" and by["plans"]["links"][0]["href"] == "/recovery#plan/r1"
    assert by["requests"]["state"] == "todo" and "1 upcoming absence" in by["requests"]["detail"]


def test_named_people_can_handle_them(admin, teacher):
    from .fake_canvas import TEACHER_ID

    assert admin.post("/api/settings/transitions/editors", {"people": [{"id": TEACHER_ID, "name": "Taylor Teacher"}]}).status_code == 200
