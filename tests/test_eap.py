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

    # The student's teachers read the whole plan (not the family log or the team's own notes)...
    t = teacher.get(f"/api/eap/cases/{cid}").get_json()
    assert t["relation"] == "teacher" and t["causes"] == ["skills"] and t["causes_note"] == ""
    assert "family" not in t and t["checkins"] and len(t["actions"]) == 2 and t["student_email"] == ""
    assert teacher.get("/api/eap").get_json()["teaching"][0]["id"] == cid
    # ...and leave quick notes, which the student never sees.
    assert teacher.post(f"/api/eap/cases/{cid}/notes", {"kind": "note"}).status_code == 400
    r = teacher.post(f"/api/eap/cases/{cid}/notes", {"kind": "office_hours", "text": "Worked on factoring"})
    assert r.status_code == 200 and r.get_json()["notes"][0]["kind"] == "office_hours"
    nid = r.get_json()["notes"][0]["id"]
    assert advisor.get(f"/api/eap/cases/{cid}").get_json()["notes"][0]["text"] == "Worked on factoring"
    assert advisor.post(f"/api/eap/cases/{cid}/notes/{nid}/delete").status_code == 403  # not theirs

    # With that off, a teacher sees nothing until asked, then only their own part.
    admin.post("/api/settings/eap", {"values": {"eap_teachers_see": False}})
    from insights import settings_store

    with rapp.app_context():
        settings_store.forget()
    assert teacher.get(f"/api/eap/cases/{cid}").status_code == 403
    assert teacher.post(f"/api/eap/cases/{cid}/notes", {"kind": "office_hours"}).status_code == 403
    courses = admin.get(f"/api/eap/cases/{cid}/courses").get_json()["courses"]
    assert courses[0]["id"] == COURSE_ID and courses[0]["teachers"] == ["Taylor Teacher"]
    r = admin.post(f"/api/eap/cases/{cid}/input", {"course_ids": [COURSE_ID]})
    assert r.get_json()["messaged"] == 1
    assert teacher.get("/api/eap").get_json()["input"][0]["waiting"] == 1
    t = teacher.get(f"/api/eap/cases/{cid}").get_json()
    assert t["relation"] == "teacher" and "causes" not in t and "family" not in t and "checkins" not in t
    assert teacher.post(f"/api/eap/cases/{cid}/input/{COURSE_ID}", {"text": "Quiet in class"}).status_code == 200
    assert teacher.post(f"/api/eap/cases/{cid}", {"status": "closed"}).status_code == 403
    admin.post("/api/settings/eap", {"values": {"eap_teachers_see": True}})
    with rapp.app_context():
        settings_store.forget()

    # The advisor reads it and checks in, but sees no family log or team note.
    a = advisor.get(f"/api/eap/cases/{cid}").get_json()
    assert a["relation"] == "advisor" and a["causes"] == ["skills"] and a["causes_note"] == "" and "family" not in a
    assert advisor.get("/api/eap").get_json()["advising"][0]["id"] == cid
    mine = next(x for x in a["actions"] if x["owner"] == "advisor")
    assert advisor.post(f"/api/eap/cases/{cid}/actions/{mine['id']}", {"done": True}).status_code == 200
    assert advisor.post(f"/api/eap/cases/{cid}/checkins", {"note": "Better week", "snapshot": False}).status_code == 200

    # Hidden from the student until the team shares it (after the meeting).
    assert student.get(f"/api/eap/cases/{cid}").status_code == 403
    assert not [i for i in student.get("/api/home").get_json()["items"] if i["area"] == "eap"]
    admin.post(f"/api/eap/cases/{cid}", {"shared_with_student": True})

    # The student sees their plan, writes a reflection, ticks their step.
    home = student.get("/api/home").get_json()["items"]
    assert any(i["area"] == "eap" and "reflection" in i["title"] for i in home)
    s = student.get(f"/api/eap/cases/{cid}").get_json()
    assert s["relation"] == "student" and "causes" not in s and "input" not in s and "notes" not in s
    assert "meeting" not in s  # the meeting's notes are the team's record
    # Check-ins within reason: the counts, never the team's notes.
    assert s["checkins"] and all("note" not in c for c in s["checkins"])
    assert set(next(c for c in s["checkins"] if c["snapshot"])["snapshot"]) == {"missing", "late", "low", "at"}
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


def test_times_go_on_the_students_calendars(rapp, fake, admin):  # noqa: F811
    from insights import settings_store

    fake.histories[DEVON] = [{"id": COURSE_ID, "course_code": "M100", "name": "Algebra 1", "term": {"name": "2026-27"},
                              "teachers": [{"id": TEACHER_ID, "display_name": "Taylor Teacher"}]}]
    student = Person(rapp, fake, DEVON, STUDENT_ROLE, "devon@school.test", "Devon Dogwood")
    teacher = Person(rapp, fake, TEACHER_ID, INSTRUCTOR_ROLE, "taylor@school.test", "Taylor Teacher")
    teacher.get("/api/eap")  # Insights knows Taylor's email once they've opened it
    cid = admin.post("/api/eap/cases", {"student_id": DEVON, "student_name": "Devon Dogwood",
                                        "student_email": "devon@school.test", "reasons": ["missing"],
                                        "snapshot": False}).get_json()["id"]
    admin.post(f"/api/eap/cases/{cid}", {"procedures": ["Mandatory office hours"],
                                         "procedure_details": {"Mandatory office hours": "Taylor: Tue & Thu 3:15, Room 204",
                                                               "Not chosen": "x"}})
    day = str(today() + timedelta(days=3))
    assert admin.post(f"/api/eap/cases/{cid}/times", {"kind": "office_hours", "date": day, "start": "15:15"}).status_code == 400
    r = admin.post(f"/api/eap/cases/{cid}/times", {"kind": "office_hours", "with_id": TEACHER_ID, "with_name": "Taylor Teacher",
                                                   "date": day, "start": "15:15", "minutes": 30, "where": "Room 204",
                                                   "weekly_until": str(today() + timedelta(days=24))})
    plan = r.get_json()
    assert r.status_code == 200 and plan["procedure_details"] == {"Mandatory office hours": "Taylor: Tue & Thu 3:15, Room 204"}
    office = plan["times"][0]
    # Not shared yet: nothing on the student's Canvas Calendar.
    assert not office["in_canvas"] and not fake.calendar_events
    admin.post(f"/api/eap/cases/{cid}/times", {"kind": "checkin", "date": day, "start": "08:10", "with_me": True})
    assert admin.get(f"/api/eap/cases/{cid}").get_json()["next_checkin"] == day

    # Google Calendar: whoever set it and the teacher are invited; the student once it's shared
    # (and messages to students are on). The event never says it's a support plan.
    cal = rapp.extensions["calendar"]
    g = next(iter(cal.events.values()))
    assert {a["email"] for a in g["attendees"]} == {"head@school.test", "taylor@school.test"}
    assert g["recurrence"][0].startswith("RRULE:FREQ=WEEKLY;UNTIL=") and g["location"] == "Room 204"
    from .test_desk import let_students_hear

    let_students_hear(rapp)
    # Shared: the team's Canvas sign-in can't add to a student's calendar, so it waits for the student's own.
    shared = admin.post(f"/api/eap/cases/{cid}", {"shared_with_student": True}).get_json()
    assert "devon@school.test" in {a["email"] for a in g["attendees"]}
    assert not any(t["in_canvas"] for t in shared["times"]) and not fake.calendar_events
    student.get("/api/home")
    mine = student.get(f"/api/eap/cases/{cid}").get_json()
    assert all(t["in_canvas"] for t in mine["times"])
    events = list(fake.calendar_events.values())
    assert len(events) == 4 + 1  # three more weeks of office hours, and the check-in
    assert events[0]["calendar_event[title]"] == "Office hours with Taylor Teacher"
    assert events[0]["calendar_event[location_name]"] == "Room 204"
    assert "support" not in " ".join(e["calendar_event[title]"].lower() for e in events)

    # Cancelling one takes it off when Canvas allows (here, on the student's next visit).
    office_id = mine["times"][0]["id"]
    admin.post(f"/api/eap/cases/{cid}/times/{office_id}/cancel")
    student.get("/api/eap")
    assert len(fake.calendar_events) == 1
    with rapp.app_context():
        settings_store.forget()


def test_students_see_academic_support_in_the_menu_once_shared(rapp, fake, admin):  # noqa: F811
    student = Person(rapp, fake, DEVON, STUDENT_ROLE, "devon@school.test", "Devon Dogwood")
    cid = admin.post("/api/eap/cases", {"student_id": DEVON, "student_name": "Devon Dogwood",
                                        "student_email": "devon@school.test", "reasons": ["missing"],
                                        "snapshot": False}).get_json()["id"]
    student.get("/api/home")
    assert 'href="/eap"' not in student.get("/home").get_data(as_text=True)  # not shared yet
    admin.post(f"/api/eap/cases/{cid}", {"shared_with_student": True})
    student.post(f"/api/eap/cases/{cid}/reflection", {"text": "Done."})
    # Nothing left to do, but the plan is still theirs to see.
    items = student.get("/api/home").get_json()["items"]
    assert not [i for i in items if i["area"] == "eap"]
    assert 'href="/eap"' in student.get("/home").get_data(as_text=True)
    # A time in the coming week shows on Home.
    day = str(today() + timedelta(days=2))
    admin.post(f"/api/eap/cases/{cid}/times", {"kind": "checkin", "date": day, "start": "08:10", "with_me": True, "where": "Dean's office"})
    item = next(i for i in student.get("/api/home").get_json()["items"] if i["area"] == "eap")
    assert item["title"] == "Check-in with Avery Admin" and "8:10 AM" in item["detail"] and item["due"] == day


def test_advisors_give_input_including_for_a_class_they_teach(rapp, fake, admin):  # noqa: F811
    fake.histories[DEVON] = [{"id": COURSE_ID, "course_code": "M100", "name": "Algebra 1", "term": {"name": "2026-27"},
                              "teachers": [{"id": TEACHER_ID, "display_name": "Taylor Teacher"}]}]
    store = rapp.extensions["request_store"]
    # Taylor teaches Devon's Algebra class and is also Devon's advisor.
    store.put("planner_meta", "advisees", {"map": {str(DEVON): {"id": TEACHER_ID, "name": "Taylor Teacher"}}})
    both = Person(rapp, fake, TEACHER_ID, INSTRUCTOR_ROLE, "taylor@school.test", "Taylor Teacher")
    other = Person(rapp, fake, ADVISOR, INSTRUCTOR_ROLE, "ari@school.test", "Ari Advisor")
    student = Person(rapp, fake, DEVON, STUDENT_ROLE, "devon@school.test", "Devon Dogwood")
    cid = admin.post("/api/eap/cases", {"student_id": DEVON, "student_name": "Devon Dogwood", "kind": "warning",
                                        "reasons": ["missing"], "snapshot": False}).get_json()["id"]
    admin.post(f"/api/eap/cases/{cid}/input", {"course_ids": [COURSE_ID]})

    # Their list puts what's asked of them first: their advisor input and their class's.
    assert both.get("/api/eap").get_json()["advising"][0]["for_me"] == ["Your advisor input", "Your input on Algebra 1"]

    # Seen as the advisor, Taylor can still give input for the class they teach.
    a = both.get(f"/api/eap/cases/{cid}").get_json()
    assert a["relation"] == "advisor" and a["my_input"] == [COURSE_ID]
    assert both.post(f"/api/eap/cases/{cid}/input/{COURSE_ID}", {"text": "Quiet in class"}).status_code == 200

    # The advisor's own input, without being asked; the team sees it, the student doesn't.
    assert both.post(f"/api/eap/cases/{cid}/advisor-input", {"text": " "}).status_code == 400
    r = both.post(f"/api/eap/cases/{cid}/advisor-input", {"text": "Tired in advisory; working evenings."})
    assert r.status_code == 200 and r.get_json()["advisor_input"]["by"] == "Taylor Teacher"
    assert admin.get(f"/api/eap/cases/{cid}").get_json()["advisor_input"]["text"].startswith("Tired")
    assert other.post(f"/api/eap/cases/{cid}/advisor-input", {"text": "Not mine"}).status_code == 403
    admin.post(f"/api/eap/cases/{cid}", {"shared_with_student": True})
    assert "advisor_input" not in student.get(f"/api/eap/cases/{cid}").get_json()
    assert student.post(f"/api/eap/cases/{cid}/advisor-input", {"text": "x"}).status_code == 403
    assert both.get("/api/eap").get_json()["advising"][0]["for_me"] == []
