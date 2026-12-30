"""The school-year runbook, and handing someone's work over to a colleague."""

from datetime import date, timedelta

from insights import runbook
from insights.workload import COURSES

from .fake_canvas import TEACHER_ID
from .test_curriculum import INSTRUCTOR_ROLE
from .test_desk import Person
from .test_recovery_counseling import admin, name_people, rapp, today  # noqa: F401

DEAN, ADVISOR, DEVON = 2003, 2004, 1003


def test_the_runbook_carries_over_and_reminds_owners(rapp, fake, admin):  # noqa: F811
    advisor = Person(rapp, fake, ADVISOR, INSTRUCTOR_ROLE, "ari@school.test", "Ari Advisor")
    assert advisor.get("/api/runbook").status_code == 403
    d = admin.get("/api/runbook").get_json()
    assert d["editor"] and len(d["starter"]) == len(runbook.STARTER)
    assert admin.post("/api/runbook/duties", {"starter": True}).get_json()["added"] == len(runbook.STARTER)
    # Once added, there's nothing more to offer; a duty added to the starter list later is offered on its own.
    assert admin.post("/api/runbook/duties", {"starter": True}).get_json()["added"] == 0
    assert admin.get("/api/runbook").get_json()["starter"] == []
    soon = today() + timedelta(days=3)
    assert admin.post("/api/runbook/duties", {"title": "", "month": 2, "day": 1}).status_code == 400
    assert admin.post("/api/runbook/duties", {"title": "x", "month": 2, "day": 31}).status_code == 400
    r = admin.post("/api/runbook/duties", {"title": "Open the course request window", "month": soon.month, "day": soon.day,
                                           "owners": [{"id": ADVISOR, "name": "Ari Advisor"}], "lead_days": 7, "link": "/records"})
    did = r.get_json()["id"]
    assert advisor.post("/api/runbook/duties", {"id": did, "archive": True}).status_code == 403

    mine = advisor.get("/api/runbook").get_json()
    assert not mine["editor"] and [x["title"] for x in mine["duties"]] == ["Open the course request window"]
    assert mine["duties"][0]["state"] == "soon"
    card = next(i for i in advisor.get("/api/home").get_json()["items"] if i["area"] == "runbook")
    assert card["href"] == "/records" and card["title"] == "Open the course request window"
    assert any(x["name"] == "Open the course request window" for x in advisor.get("/api/year").get_json()["duties"])
    with rapp.app_context():
        from insights.jobs import waiting_by_teacher

        assert any(i["area"] == "runbook" for i in waiting_by_teacher(rapp.extensions["request_store"], today()).get(ADVISOR, []))

    assert advisor.post(f"/api/runbook/{did}/done", {"note": "Opened it"}).get_json()["ok"]
    assert advisor.get("/api/runbook").get_json()["duties"][0]["state"] == "done"
    assert not any(i["area"] == "runbook" for i in advisor.get("/api/home").get_json()["items"])
    with rapp.test_request_context():   # next school year: the same duty, not done yet
        nxt = runbook.year_start(today()).replace(year=runbook.year_start(today()).year + 1) + timedelta(days=40)
        assert runbook.year_label(nxt) != runbook.year_label(today())

    # The starter's dates already past this year start next year, rather than all being overdue.
    states = {x["title"]: x["state"] for x in admin.get("/api/runbook").get_json()["duties"]}
    assert "overdue" not in states.values()
    past = [t for m, dd, t, _ in runbook.STARTER if date(today().year, m, min(dd, 28)) < today() and m >= 1]
    assert not past or any(states[t] == "next_year" for t in past)

    admin.post("/api/runbook/duties", {"id": did, "archive": True})
    d = admin.get("/api/runbook").get_json()
    assert did in [x["id"] for x in d["archived"]] and did not in [x["id"] for x in d["duties"]]
    admin.post("/api/runbook/duties", {"id": did, "archive": False})
    assert did in [x["id"] for x in admin.get("/api/runbook").get_json()["duties"]]


def _seed(app):
    st = app.extensions["request_store"]
    future = str(today() + timedelta(days=10))
    st.put("planner_meta", "advisees", {"map": {str(DEVON): {"id": ADVISOR, "name": "Ari Advisor"}}})
    st.put("eap_cases", "c1", {"student_id": DEVON, "student_name": "Devon Dogwood", "status": "open", "advisor_id": ADVISOR,
                               "advisor_name": "Ari Advisor", "input": {}, "teacher_ids": []})
    st.put("recovery_plans", "r1", {"student_id": DEVON, "student_name": "Devon Dogwood", "status": "open", "teacher_ids": [ADVISOR],
                                    "courses": {"101": {"name": "Algebra 1", "teacher_ids": [ADVISOR], "status": "waiting"}}})
    st.put("absences", "a1", {"student_id": DEVON, "student_name": "Devon Dogwood", "start": future, "end": future, "status": "pending",
                              "teacher_ids": [ADVISOR], "courses": {"101": {"name": "Algebra 1", "teacher_ids": [ADVISOR], "status": "pending"}}})
    st.put("bookings", "b1", {"student_id": DEVON, "student_name": "Devon Dogwood", "date": future, "status": "scheduled",
                              "teacher_ids": [ADVISOR], "teacher_names": ["Ari Advisor"], "teacher_emails": ["ari@school.test"], "course_name": "Algebra 1"})
    st.put("support_asks", "k1", {"to_id": ADVISOR, "to_name": "Ari Advisor", "status": "open", "student_name": "Devon Dogwood", "text": "Call home"})
    st.put("counsel_students", str(DEVON), {"name": "Devon Dogwood", "rec_teacher_ids": [ADVISOR],
                                            "recs": [{"id": "rec1", "teacher_id": ADVISOR, "teacher_name": "Ari Advisor", "status": "requested"}]})
    st.put(COURSES, "101", {"course_id": 101, "name": "Algebra 1", "teacher_ids": [ADVISOR], "teachers": [{"id": ADVISOR, "name": "Ari Advisor"}],
                            "students": [DEVON], "items": []})


def test_handing_over_moves_what_was_ticked_and_can_be_undone(rapp, fake, admin):  # noqa: F811
    _seed(rapp)
    name_people(rapp, admin, "eap", [{"id": ADVISOR, "name": "Ari Advisor"}])
    fake.courses[101]["sections"] = [{"id": 501, "name": "Algebra 1 - 2"}]
    fake.courses[101]["enrollments"].append({"id": 8801, "user_id": ADVISOR, "type": "TeacherEnrollment", "course_section_id": 501,
                                             "enrollment_state": "active", "user": {"id": ADVISOR, "name": "Ari Advisor"}})
    teacher = Person(rapp, fake, ADVISOR, INSTRUCTOR_ROLE, "ari@school.test", "Ari Advisor")
    assert teacher.get("/api/handover").status_code == 403

    items = admin.get(f"/api/handover/preview?from={ADVISOR}").get_json()["items"]
    groups = {i["group"] for i in items}
    assert groups == {"advisees", "lists", "eap", "recovery", "absences", "bookings", "asks", "letters", "courses"}
    assert next(i for i in items if i["group"] == "letters")["ticked"] is False
    keys = [i["key"] for i in items if i["ticked"]]
    me, them = {"id": ADVISOR, "name": "Ari Advisor"}, {"id": DEAN, "name": "Dana Dean"}
    assert admin.post("/api/handover/apply", {"from": me, "to": me, "keys": keys}).status_code == 400
    assert admin.post("/api/handover/apply", {"from": me, "to": them, "keys": ["advisees:999"]}).status_code == 400
    r = admin.post("/api/handover/apply", {"from": me, "to": them, "keys": keys, "inactivate": True})
    out = r.get_json()
    assert r.status_code == 200 and not out["failed"], out
    st = rapp.extensions["request_store"]
    assert st.get("planner_meta", "advisees")["map"][str(DEVON)] == [{"id": DEAN, "name": "Dana Dean"}]
    assert st.get("eap_cases", "c1")["advisor_id"] == DEAN
    assert st.get("recovery_plans", "r1")["courses"]["101"]["teacher_ids"] == [DEAN]
    assert st.get("absences", "a1")["teacher_ids"] == [DEAN]
    assert st.get("bookings", "b1")["teacher_ids"] == [DEAN] and st.get("bookings", "b1")["teacher_names"] == ["Dana Dean"]
    assert st.get("support_asks", "k1")["to_id"] == DEAN
    assert st.get("counsel_students", str(DEVON))["recs"][0]["teacher_id"] == ADVISOR    # not ticked: stays
    with rapp.test_request_context():
        from insights import settings_store

        settings_store.forget()
        assert settings_store.editor_ids("eap") == {DEAN}
    enr = fake.courses[101]["enrollments"]
    assert any(e.get("user_id") == DEAN and e.get("type") == "TeacherEnrollment" and e.get("course_section_id") == 501 for e in enr)
    assert next(e for e in enr if e.get("id") == 8801)["enrollment_state"] == "inactive"

    # Something changes after the handover: undo leaves that, and puts the rest back.
    plan = st.get("recovery_plans", "r1")
    plan["courses"]["101"]["status"] = "filled"
    st.put("recovery_plans", "r1", plan)
    hid = out["id"]
    undo = admin.post(f"/api/handover/{hid}/undo").get_json()
    assert undo["undone"] and any("recovery plans r1" in p for p in undo["problems"])
    assert st.get("planner_meta", "advisees")["map"][str(DEVON)] == {"id": ADVISOR, "name": "Ari Advisor"}
    assert st.get("eap_cases", "c1")["advisor_id"] == ADVISOR and st.get("support_asks", "k1")["to_id"] == ADVISOR
    with rapp.test_request_context():
        settings_store.forget()
        assert settings_store.editor_ids("eap") == {ADVISOR}
    assert st.get("recovery_plans", "r1")["courses"]["101"]["status"] == "filled"
    assert next(e for e in enr if e.get("id") == 8801)["enrollment_state"] == "active"
    assert next(e for e in enr if e.get("user_id") == DEAN)["enrollment_state"] == "inactive"
    assert admin.post(f"/api/handover/{hid}/undo").status_code == 409
    past = admin.get("/api/handover").get_json()["past"]
    assert past[0]["undone"] and past[0]["from"] == "Ari Advisor"


def test_newer_starter_duties_are_offered_to_a_runbook_that_has_some(admin, monkeypatch):  # noqa: F811
    monkeypatch.setattr(runbook, "STARTER", runbook.STARTER[:3])
    admin.post("/api/runbook/duties", {"starter": True})
    assert admin.get("/api/runbook").get_json()["starter"] == []
    monkeypatch.setattr(runbook, "STARTER", runbook.STARTER + [(3, 15, "Bring newly enrolled students into Blackbaud", "/admits")])
    d = admin.get("/api/runbook").get_json()
    assert [s["title"] for s in d["starter"]] == ["Bring newly enrolled students into Blackbaud"] and d["starter_newer"]
    assert admin.post("/api/runbook/duties", {"starter": True}).get_json()["added"] == 1

