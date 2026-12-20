"""Course setup: the school's checklist, inside each course and across them."""

import re
from datetime import date, timedelta

from insights import course_setup as cs

from .fake_canvas import FakeCanvas, TEACHER_ID
from .test_blackbaud import admin, bbapp, ready  # noqa: F401
from .test_curriculum import INSTRUCTOR_ROLE
from .test_desk import Person


def _csrf(client, cid=101):
    page = client.get(f"/courses/{cid}")
    assert page.status_code == 200
    return re.search(rb'name="csrf-token" content="([^"]+)"', page.data).group(1).decode()


def test_a_teacher_works_through_the_checklist_in_their_course(flow, client, fake):
    flow.full()
    course = fake.courses[101]["course"]
    course.update({"syllabus_body": "<p>Welcome to the course</p>", "default_view": "modules", "workflow_state": "unpublished"})
    fake.courses[101]["modules"] = [{"id": 1, "name": "Week 1", "published": True}]
    p = client.get("/api/course-setup/101").get_json()
    state = {i["id"]: i["done"] for i in p["items"]}
    assert state == {"syllabus": True, "home": False, "modules": True, "grading": False, "roster": False, "publish": False}
    assert (p["done"], p["total"]) == (2, 6) and p["focus"]           # no date set: open while items are left
    home = next(i for i in p["items"] if i["id"] == "home")
    assert home["link"].endswith("/courses/101/pages")

    token = _csrf(client)
    h = {"X-CSRF-Token": token}
    assert client.post("/api/course-setup/101/tick", json={"item": "roster", "done": True}).status_code == 400  # no token
    r = client.post("/api/course-setup/101/tick", json={"item": "roster", "done": True}, headers=h)
    assert r.status_code == 200 and r.get_json()["done"] == 3
    assert client.post("/api/course-setup/101/tick", json={"item": "syllabus", "done": False}, headers=h).status_code == 400
    # Canvas changes show the next time it's read.
    course.update({"default_view": "wiki", "grading_standard_id": 5, "workflow_state": "available"})
    assert client.get("/api/course-setup/101").get_json()["done"] == 6
    # Another course this person didn't open Insights in.
    assert client.get("/api/course-setup/999").status_code == 401


def test_admins_write_the_checklist_follow_courses_and_remind_teachers(bbapp, fake, admin):
    y = ready(bbapp, fake, admin)
    fake.courses[501] = FakeCanvas.blank_course({"id": 501, "name": "Biology", "course_code": "BIO", "enrollment_term_id": 77,
                                                 "workflow_state": "unpublished", "syllabus_body": "",
                                                 "teachers": [{"id": TEACHER_ID, "display_name": "Taylor Teacher"}]})
    bad = admin.post("/api/course-setup/config", {"items": [{"title": "Odd", "auto": "nonsense"}]})
    assert bad.status_code == 400
    assert admin.post("/api/course-setup/config", {"items": [{"title": "X", "link": "javascript:alert(1)"}]}).status_code == 400
    due = str(date.today() + timedelta(days=10))
    items = [{"id": "syllabus", "title": "Post your syllabus", "auto": "syllabus"},
             {"id": "hours", "title": "Share your office hours", "auto": ""},
             {"id": "extra", "title": "Something nice", "auto": "", "required": False}]
    assert admin.post("/api/course-setup/config", {"items": items, "due": due, "on": True}).status_code == 200

    page = admin.get(f"/api/course-setup?year={y}").get_json()
    bio = next(c for c in page["courses"] if c["id"] == 501)
    assert bio["done"] is None and bio["total"] == 2           # not read yet; the optional one doesn't count
    out = admin.post("/api/course-setup/check", {"course_ids": [501]}).get_json()
    assert out == {"checked": 1, "failed": 0}
    bio = next(c for c in admin.get(f"/api/course-setup?year={y}").get_json()["courses"] if c["id"] == 501)
    assert (bio["done"], bio["left"]) == (0, ["Post your syllabus", "Share your office hours"])

    preview = admin.post("/api/course-setup/remind", {"course_ids": [501]}).get_json()["messages"]
    assert [m["teacher_id"] for m in preview] == [TEACHER_ID] and "Share your office hours" in preview[0]["body"]
    before = len(fake.messages)
    assert admin.post("/api/course-setup/remind", {"course_ids": [501], "confirm": True}).get_json() == {"sent": 1, "of": 1}
    assert len(fake.messages) == before + 1

    teacher = Person(bbapp, fake, TEACHER_ID, INSTRUCTOR_ROLE, "t@school.test", "Taylor Teacher")
    items = teacher.get("/api/home").get_json()["items"]
    assert any(i["area"] == "setup_course" and "Biology" in i["title"] for i in items)
    assert teacher.post("/api/course-setup/config", {"items": items}).status_code == 403
    store = bbapp.extensions["request_store"]
    assert store.get(cs.COLL, "501")["teacher_ids"] == [TEACHER_ID]
