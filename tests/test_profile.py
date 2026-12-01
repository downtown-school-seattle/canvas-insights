"""Student profiles: one student at a glance, each part only for those who'd see it."""

from .fake_canvas import TEACHER_ID
from .test_curriculum import INSTRUCTOR_ROLE
from .test_desk import DEVON, STUDENT_ROLE, Person
from .test_recovery_counseling import admin, rapp  # noqa: F401

ADVISOR, OTHER = 2004, 2009


def seed(store):
    store.put("planner_meta", "advisees", {"map": {str(DEVON): {"id": ADVISOR, "name": "Ari Advisor"}}})
    store.put("planner_students", str(DEVON), {"student_id": DEVON, "name": "Devon Dogwood", "email": "devon@school.test",
                                               "history": [], "plans": {"2027-28": {"status": "submitted", "courses": [1, 2]}}})
    store.put("absences", "a1", {"student_id": DEVON, "student_name": "Devon Dogwood", "start": "2030-01-10", "end": "2030-01-11",
                                 "status": "active", "reasons": ["College visit"], "teacher_ids": [TEACHER_ID, 77],
                                 "courses": {"101": {"name": "Algebra 1", "teacher_ids": [TEACHER_ID], "status": "pending"},
                                             "102": {"name": "Chemistry", "teacher_ids": [77], "status": "approved"}}})
    store.put("absences", "a2", {"student_id": DEVON, "student_name": "Devon Dogwood", "start": "2030-02-10", "end": "2030-02-10",
                                 "status": "active", "reasons": ["Sick"], "teacher_ids": [77],
                                 "courses": {"102": {"name": "Chemistry", "teacher_ids": [77], "status": "pending"}}})
    store.put("eap_cases", "e1", {"student_id": DEVON, "student_name": "Devon Dogwood", "kind": "warning", "status": "open",
                                  "reasons": ["missing"], "opened_at": "2026-11-01T00:00:00Z", "input": {}, "teacher_ids": [],
                                  "checkins": [{"snapshot": {"missing": 4, "late": 1}}, {"snapshot": {"missing": 1, "late": 0}}]})
    store.put("counsel_meta", "config", {"questionnaires": [{"id": "q1", "title": "Activities", "status": "open", "class_of": [],
                                                            "questions": [{"id": "a", "label": "What do you do after school?", "type": "long"},
                                                                          {"id": "b", "label": "Interests", "type": "choices"}]}]})
    store.put("counsel_students", str(DEVON), {"student_id": DEVON, "name": "Devon Dogwood", "colleges": [{"name": "Reed", "stage": "Admitted"}],
                                               "answers": {"q1": {"status": "submitted", "submitted_at": "2026-11-20T10:00:00Z",
                                                                  "answers": {"a": "Robotics team", "b": ["Math", "Art"]}}},
                                               "recs": [{"id": "r", "teacher_id": 77, "teacher_name": "Sam", "status": "requested"}],
                                               "rec_teacher_ids": [77]})


def keys(d):
    return [s["key"] for s in d["sections"]]


def test_each_person_sees_their_part(rapp, fake, admin):  # noqa: F811
    seed(rapp.extensions["request_store"])
    teacher = Person(rapp, fake, TEACHER_ID, INSTRUCTOR_ROLE, "taylor@school.test", "Taylor Teacher")
    advisor = Person(rapp, fake, ADVISOR, INSTRUCTOR_ROLE, "ari@school.test", "Ari Advisor")
    other = Person(rapp, fake, OTHER, INSTRUCTOR_ROLE, "o@school.test", "Olu Other")
    student = Person(rapp, fake, DEVON, STUDENT_ROLE, "devon@school.test", "Devon Dogwood")

    calls = len(fake.calls)
    a = admin.get(f"/api/students/{DEVON}").get_json()
    assert len(fake.calls) == calls  # never reads Canvas
    assert keys(a) == ["requests", "recovery", "eap", "planner", "counseling"]
    assert a["student"]["advisor"] == "Ari Advisor" and a["links"]
    assert len(next(s for s in a["sections"] if s["key"] == "requests")["rows"]) == 2
    form = next(r for r in next(s for s in a["sections"] if s["key"] == "counseling")["rows"] if r["text"] == "Activities")
    assert form["answers"] == [{"label": "What do you do after school?", "value": "Robotics team"}, {"label": "Interests", "value": "Math, Art"}]
    eap = next(s for s in a["sections"] if s["key"] == "eap")["rows"][0]
    assert "5 → 1" in eap["detail"]

    t = teacher.get(f"/api/students/{DEVON}").get_json()
    assert keys(t) == ["requests"] and t["student"]["email"] == ""
    (row,) = t["sections"][0]["rows"]
    assert "Algebra 1" in row["detail"] and "Chemistry" not in row["detail"]
    assert [s["id"] for s in teacher.get("/api/students").get_json()["students"]] == [DEVON]

    v = advisor.get(f"/api/students/{DEVON}").get_json()
    assert v["you"] == "advisor" and keys(v) == ["requests", "recovery", "eap", "planner"]  # not counseling
    assert advisor.get("/api/students").get_json()["students"][0]["mine"]

    assert other.get(f"/api/students/{DEVON}").status_code == 403
    assert other.get("/api/students").get_json()["students"] == []
    assert student.get(f"/api/students/{DEVON}").status_code == 403
    assert student.get("/students").status_code == 403
    assert teacher.get("/students").status_code == 200


def test_switched_off_parts_leave_the_profile(rapp, fake, admin):  # noqa: F811
    from insights import settings_store

    seed(rapp.extensions["request_store"])
    admin.post("/api/settings/admins", {"values": {"features_off": ["eap", "counseling"]}})
    with rapp.app_context():
        settings_store.forget()
    assert keys(admin.get(f"/api/students/{DEVON}").get_json()) == ["requests", "recovery", "planner"]
