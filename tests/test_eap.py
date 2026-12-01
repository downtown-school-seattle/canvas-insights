"""Academic support plans (EAP): started only by the team, by hand."""

from datetime import timedelta

from .fake_canvas import COURSE_ID, TEACHER_ID
from .test_curriculum import INSTRUCTOR_ROLE
from .test_desk import DEVON, STUDENT_ROLE, Person
from .test_recovery_counseling import admin, name_people, rapp, today  # noqa: F401

DEAN = 2003
ADVISOR = 2004


def test_only_the_team_starts_a_plan_and_everyone_sees_their_part(rapp, fake, admin):  # noqa: F811
    fake.histories[DEVON] = [{"id": COURSE_ID, "course_code": "M100", "name": "Algebra 1", "term": {"name": "2026-27"},
                              "teachers": [{"id": TEACHER_ID, "display_name": "Taylor Teacher"}]}]
    name_people(rapp, admin, "eap", [{"id": DEAN, "name": "Dana Dean"}])
    rapp.extensions["request_store"].put("planner_meta", "advisees", {"map": {str(DEVON): {"id": ADVISOR, "name": "Ari Advisor"}}})
    dean = Person(rapp, fake, DEAN, INSTRUCTOR_ROLE, "dean@school.test", "Dana Dean")
    teacher = Person(rapp, fake, TEACHER_ID, INSTRUCTOR_ROLE, "taylor@school.test", "Taylor Teacher")
    advisor = Person(rapp, fake, ADVISOR, INSTRUCTOR_ROLE, "ari@school.test", "Ari Advisor")
    student = Person(rapp, fake, DEVON, STUDENT_ROLE, "devon@school.test", "Devon Dogwood")

    # Nobody else starts one, and nothing is started on its own.
    body = {"student_id": DEVON, "student_name": "Devon Dogwood", "student_email": "devon@school.test",
            "kind": "warning", "reasons": ["missing", "low"], "period": "Fall quarter",
            "next_checkin": str(today() + timedelta(days=14))}
    for p in (teacher, advisor, student):
        assert p.post("/api/eap/cases", body).status_code == 403
        assert p.get("/api/eap/students?q=dev").status_code == 403
    assert admin.get("/api/eap").get_json()["all"] == []
    assert teacher.get("/api/eap").get_json()["all"] is None

    assert dean.post("/api/eap/cases", {**body, "reasons": []}).status_code == 400
    r = dean.post("/api/eap/cases", {**body, "snapshot": False})
    assert r.status_code == 201, r.get_json()
    cid = r.get_json()["id"]

    # The team writes the plan; a Canvas snapshot comes with a check-in.
    r = admin.post(f"/api/eap/cases/{cid}", {"meeting": {"date": str(today()), "attendees": "Devon, Ari", "notes": "Talked."},
                                             "causes": ["skills"], "causes_note": "Private note",
                                             "actions": [{"text": "Turn in two labs", "owner": "student"},
                                                         {"text": "Weekly check with Devon", "owner": "advisor"}],
                                             "procedures": ["Mandatory office hours", "Made up"], "long_term": "Study skills"})
    plan = r.get_json()
    assert plan["procedures"] == ["Mandatory office hours"] and len(plan["actions"]) == 2
    r = admin.post(f"/api/eap/cases/{cid}/checkins", {"note": "First week"})
    assert r.status_code == 200, r.get_json()
    snap = r.get_json()["checkins"][0]["snapshot"]
    assert [c["name"] for c in snap["courses"]] == ["Algebra 1"]
    assert admin.post(f"/api/eap/cases/{cid}/family", {"note": "Emailed parents"}).status_code == 200
    assert admin.post(f"/api/eap/cases/{cid}", {"confirm": True}).get_json()["confirmed_by"] == "Avery Admin"

    # The teacher sees nothing until asked, then only their own part.
    assert teacher.get(f"/api/eap/cases/{cid}").status_code == 403
    courses = admin.get(f"/api/eap/cases/{cid}/courses").get_json()["courses"]
    assert courses[0]["id"] == COURSE_ID and courses[0]["teachers"] == ["Taylor Teacher"]
    r = admin.post(f"/api/eap/cases/{cid}/input", {"course_ids": [COURSE_ID]})
    assert r.get_json()["messaged"] == 1
    assert teacher.get("/api/eap").get_json()["input"][0]["waiting"] == 1
    t = teacher.get(f"/api/eap/cases/{cid}").get_json()
    assert t["relation"] == "teacher" and "causes" not in t and "family" not in t and "checkins" not in t
    assert teacher.post(f"/api/eap/cases/{cid}/input/{COURSE_ID}", {"text": "Quiet in class"}).status_code == 200
    assert teacher.post(f"/api/eap/cases/{cid}", {"status": "closed"}).status_code == 403

    # The advisor reads it and checks in, but sees no family log or team note.
    a = advisor.get(f"/api/eap/cases/{cid}").get_json()
    assert a["relation"] == "advisor" and a["causes"] == ["skills"] and a["causes_note"] == "" and "family" not in a
    assert advisor.get("/api/eap").get_json()["advising"][0]["id"] == cid
    mine = next(x for x in a["actions"] if x["owner"] == "advisor")
    assert advisor.post(f"/api/eap/cases/{cid}/actions/{mine['id']}", {"done": True}).status_code == 200
    assert advisor.post(f"/api/eap/cases/{cid}/checkins", {"note": "Better week", "snapshot": False}).status_code == 200

    # The student sees their plan, writes a reflection, ticks their step.
    home = student.get("/api/home").get_json()["items"]
    assert any(i["area"] == "eap" and "reflection" in i["title"] for i in home)
    s = student.get(f"/api/eap/cases/{cid}").get_json()
    assert s["relation"] == "student" and "causes" not in s and "checkins" not in s and "input" not in s
    assert student.post(f"/api/eap/cases/{cid}/reflection", {"text": "I'll use office hours."}).status_code == 200
    step = next(x for x in s["actions"] if x["owner"] == "student")
    assert student.post(f"/api/eap/cases/{cid}/actions/{step['id']}", {"done": True}).status_code == 200
    assert student.post(f"/api/eap/cases/{cid}/actions/{mine['id']}", {"done": False}).status_code == 403

    # Hidden from the student; closed; deleted by the team only.
    admin.post(f"/api/eap/cases/{cid}", {"shared_with_student": False})
    assert student.get(f"/api/eap/cases/{cid}").status_code == 403
    assert admin.post(f"/api/eap/cases/{cid}", {"status": "closed"}).get_json()["status"] == "closed"
    assert advisor.post(f"/api/eap/cases/{cid}/delete").status_code == 403
    assert dean.post(f"/api/eap/cases/{cid}/delete").status_code == 200
    assert admin.get("/api/eap").get_json()["all"] == []


def test_eap_can_be_switched_off(rapp, fake, admin):  # noqa: F811
    from insights import settings_store

    admin.post("/api/settings/admins", {"values": {"features_off": ["eap"]}})
    with rapp.app_context():
        settings_store.forget()
    assert admin.get("/api/eap").status_code == 404
    assert "/eap" not in admin.get("/home").get_data(as_text=True)
