"""Canvas tools: earlier courses for teachers, and the Canvas check-up."""

from datetime import date, timedelta

from .test_curriculum import admin, cmap_app, teacher  # noqa: F401
from .fake_canvas import COURSE_ID, FakeCanvas, TEACHER_ID

NEW_TEACHER = 4242


def old_course(fake, cid=901, code="MATH-ALG1"):
    then = date.today() - timedelta(days=400)
    c = FakeCanvas.blank_course({"id": cid, "name": "Algebra 1 (two years ago)", "course_code": code,
                                 "workflow_state": "available", "end_at": str(then + timedelta(days=270)) + "T00:00:00Z"})
    c["term"] = {"name": "Long ago", "start_at": str(then) + "T00:00:00Z", "end_at": str(then + timedelta(days=280)) + "T00:00:00Z"}
    c["enrollments"] = [{"id": 77001, "user_id": 3001, "type": "StudentEnrollment", "user": {"id": 3001, "name": "Old Student"}}]
    fake.courses[cid] = c
    return c


def test_only_canvas_tools_people_use_them(teacher, admin):
    assert teacher.get("/api/canvas/access").status_code == 403
    assert teacher.post("/api/canvas/checkup", {}).status_code == 403
    assert admin.get("/api/canvas/access").status_code == 200


def test_a_teacher_gets_their_own_section_in_an_earlier_course(admin, fake):
    old = old_course(fake)
    fake.students.append({"id": NEW_TEACHER, "name": "Nia Newteacher", "email": "nia@school.test"})
    out = admin.post("/api/canvas/access", {"teacher_id": NEW_TEACHER, "courses": [901], "role": "DesignerEnrollment",
                                            "until": str(date.today() + timedelta(days=90))})
    assert out.status_code == 200, out.data
    res = out.get_json()["results"][0]
    assert res["ok"], res
    sec = next(s for s in old["sections"] if s["name"].startswith("Access: Nia Newteacher"))
    enr = next(e for e in old["enrollments"] if e.get("user_id") == NEW_TEACHER)
    assert enr["type"] == "DesignerEnrollment" and enr["course_section_id"] == sec["id"]
    # The section's dates are what end it; the course's own dates are as they were.
    form = next(f for m, p, f in fake.writes if m == "POST" and p == "/api/v1/courses/901/sections")
    assert form["course_section[restrict_enrollments_to_section_dates]"] == "true" and form["course_section[end_at]"].startswith(str(date.today() + timedelta(days=90)))
    grants = admin.get("/api/canvas/access").get_json()["grants"]
    g = next(g for g in grants if g["course_id"] == 901)
    assert g["status"] == "active" and g["teacher_name"] == "Nia Newteacher"
    # Removing it takes the enrollment away.
    assert admin.post(f"/api/canvas/access/{g['id']}/remove", {}).status_code == 200
    assert any(m == "DELETE" and p == f"/api/v1/courses/901/enrollments/{enr['id']}" for m, p, f in fake.writes)
    # Dates must be in the next year and a half.
    bad = admin.post("/api/canvas/access", {"teacher_id": NEW_TEACHER, "courses": [901], "until": str(date.today() - timedelta(days=2))})
    assert bad.status_code == 400


def test_teachers_ask_and_it_shows_on_home(teacher, admin, fake):
    assert teacher.post("/api/canvas/access/requests", {"courses": [901], "names": ["Algebra 1, 2024-25"]}).get_json()["ok"]
    assert teacher.post("/api/canvas/access/requests", {"courses": [901]}).get_json()["already"]
    items = admin.get("/api/home").get_json()["items"]
    assert any(i["area"] == "canvas" and "earlier courses" in i["title"] for i in items)
    asks = admin.get("/api/canvas/access").get_json()["requests"]
    assert asks[0]["courses"] == [901] and asks[0]["teacher_name"] == "Taylor Teacher"
    assert admin.post(f"/api/canvas/access/requests/{asks[0]['id']}/decline", {}).status_code == 200
    assert admin.get("/api/canvas/access").get_json()["requests"] == []


def test_checkup_finds_and_fixes_with_undo(admin, fake):
    made = str(date.today() - timedelta(days=200)) + "T00:00:00Z"
    empty = FakeCanvas.blank_course({"id": 950, "name": "Sandbox: test course", "course_code": "SBX",
                                     "workflow_state": "available", "created_at": made})
    fake.courses[950] = empty
    unpub = FakeCanvas.blank_course({"id": 951, "name": "Biology", "course_code": "S100", "workflow_state": "unpublished",
                                     "created_at": made, "enrollment_term_id": 1})
    unpub["enrollments"] = [{"id": 88001, "user_id": 3002, "type": "StudentEnrollment", "user": {"id": 3002, "name": "A Student"}}]
    fake.courses[951] = unpub
    fake.terms = [{"id": 1, "name": "This year", "start_at": str(date.today() - timedelta(days=60)) + "T00:00:00Z",
                   "end_at": str(date.today() + timedelta(days=200)) + "T00:00:00Z"}]
    run = admin.post("/api/canvas/checkup", {}).get_json()
    kinds = {r["id"]: r for r in run["rows"]}
    assert "publish:951" in kinds and kinds["publish:951"]["default"]
    assert "empty:950" in kinds and not kinds["empty:950"]["default"]  # deleting is never ticked for you
    out = admin.post(f"/api/canvas/checkup/{run['id']}/apply", {"ids": ["publish:951", "empty:950"]}).get_json()
    assert out["applied"]["publish:951"]["ok"] and out["applied"]["empty:950"]["ok"]
    assert fake.courses[951]["course"]["workflow_state"] == "available"
    assert fake.courses[950]["course"]["workflow_state"] == "deleted"
    undone = admin.post(f"/api/canvas/checkup/{run['id']}/undo", {}).get_json()
    assert undone["undone"] == 2
    assert fake.courses[951]["course"]["workflow_state"] == "claimed" and fake.courses[950]["course"]["workflow_state"] == "claimed"
    # Something Insights doesn't fix can't be "applied".
    info = [r["id"] for r in run["rows"] if not r["fix"]]
    if info:
        assert admin.post(f"/api/canvas/checkup/{run['id']}/apply", {"ids": info[:1]}).status_code == 400
