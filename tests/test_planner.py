"""4-year planner: credit from Canvas, requirements, plans, approval and records."""

from datetime import date, datetime, timezone

import pytest

from insights import planner
from insights.planner import classify, config, term_credits

from .fake_canvas import TEACHER_ID
from .test_curriculum import INSTRUCTOR_ROLE
from .test_desk import ADMIN_ROLE, DEVON, STUDENT_ROLE, FakeCalendar, Person

ADVISOR = 9
SECOND_ADVISOR = 19
OTHER_STUDENT = 1004
ALUM = 1005


def this_year():
    d = date.today()
    return d.year if d.month >= 7 else d.year - 1


def label(y):
    return f"{y}-{str(y + 1)[-2:]}"


def term(y, kind="year"):
    if kind == "fall":
        return {"name": f"Fall {y}", "start_at": f"{y}-09-03T08:00:00Z", "end_at": f"{y + 1}-01-20T08:00:00Z"}
    return {"name": f"{label(y)} School Year", "start_at": f"{y}-09-03T08:00:00Z", "end_at": f"{y + 1}-06-12T08:00:00Z"}


def course(cid, code, name, y, kind="year"):
    done = date.fromisoformat(term(y, kind)["end_at"][:10]) < date.today()
    return {"id": cid, "course_code": code, "name": name, "term": term(y, kind), "state": "completed" if done else "active"}


@pytest.fixture
def papp(make_app, fake):
    from insights import desk, school

    desk.forget_courses()
    school.forget_all()
    app = make_app()
    app.extensions["calendar"] = FakeCalendar()
    y = this_year()
    # Devon is in eleventh grade (class of this year + 2).
    fake.histories[DEVON] = [
        course(1, "E100", "English 9", y - 2), course(2, "L101", "Spanish 1", y - 2), course(3, "M100", "Algebra 1", y - 2),
        course(4, "S100", "Physics", y - 2), course(5, "A110", "Ceramics", y - 2, "fall"),
        course(6, "E200", "English 10", y - 1), course(7, "E250", "Poetry Workshop", y - 1, "fall"),
        course(8, "L201", "Spanish 2", y - 1), course(9, "S200", "Chemistry", y - 1),
        course(10, "L301", "Spanish 3", y), course(11, "M300", "Algebra 2", y),
        {"id": 12, "course_code": "SANDBOX", "name": "Sandbox", "term": {"name": "Default Term"}, "state": "active"},
    ]
    fake.students[:] = [{"id": DEVON, "name": "Devon Dogwood", "email": f"devon{str(y + 2)[-2:]}@school.test"},
                        {"id": OTHER_STUDENT, "name": "Ola Other", "email": f"ola{str(y + 3)[-2:]}@school.test"}]
    fake.histories[OTHER_STUDENT] = [course(20, "E100", "English 9", y)]
    # Graduated last spring: only finished courses.
    fake.students.append({"id": ALUM, "name": "Alex Alum", "email": f"alex{str(y)[-2:]}@school.test"})
    fake.histories[ALUM] = [course(30, "E410", "Senior Seminar", y - 1)]
    yield app
    desk.forget_courses()


def devon_email():
    return f"devon{str(this_year() + 2)[-2:]}@school.test"


@pytest.fixture
def student(papp, fake):
    return Person(papp, fake, DEVON, STUDENT_ROLE, devon_email(), "Devon Dogwood")


@pytest.fixture
def admin(papp, fake):
    return Person(papp, fake, TEACHER_ID, ADMIN_ROLE, "head@school.test", "Avery Admin")


@pytest.fixture
def advisor(papp, fake, admin):
    r = admin.post("/api/settings/advisors/editors", {"people": [{"id": ADVISOR, "name": "Riley Advisor"},
                                                                 {"id": SECOND_ADVISOR, "name": "Sam Rivera"}]})
    assert r.status_code == 200, r.get_json()
    from insights import settings_store

    with papp.app_context():
        settings_store.forget()
    return Person(papp, fake, ADVISOR, INSTRUCTOR_ROLE, "riley@school.test", "Riley Advisor")


@pytest.fixture
def teacher(papp, fake):
    return Person(papp, fake, 8, INSTRUCTOR_ROLE, "sam@school.test", "Sam Teacher")


def req(plan, rid):
    return next(r for r in plan["requirements"] if r["id"] == rid)


# --- Rules -------------------------------------------------------------------------


def test_course_codes_and_terms(papp):
    with papp.test_request_context():
        cfg = config()
        assert classify("E300", "", cfg)["subject"] == "english"
        assert classify("L301", "", cfg) == {"subject": "language", "lab": False, "level": 3, "credits": None}
        assert classify("S200", "", cfg)["lab"] is True
        assert classify("SHW", "", cfg)["subject"] == "health"
        assert classify("W120", "", cfg)["subject"] == "health"
        assert classify("ID310", "", cfg)["subject"] == "interdisciplinary"
        assert classify("X210", "", cfg)["subject"] == "electives"
    assert term_credits("Fall 2025", None, None) == 0.5
    assert term_credits("2025-26 School Year", date(2025, 9, 3), date(2026, 6, 12)) == 1.0
    assert term_credits("Block A", date(2025, 9, 3), date(2026, 1, 20)) == 0.5


# --- A student's own plan ----------------------------------------------------------


def test_student_sees_their_courses_counted(student, fake):
    assert "4-year plan" in student.get("/requests").get_data(as_text=True)
    out = student.get("/api/planner").get_json()
    p = out["plan"]
    assert p["student"]["class_of"] == this_year() + 2
    assert [c["grade"] for c in p["columns"]] == [9, 10, 11, 12]
    assert p["columns"][2]["when"] == "now"
    names = [i["name"] for c in p["columns"] for i in c["items"]]
    assert "Sandbox" not in names  # undated default term
    english = req(p, "english")
    assert english["earned"] == 2.5  # English 9, English 10 and a semester of poetry
    poetry = next(i for c in p["columns"] for i in c["items"] if i["name"] == "Poetry Workshop")
    assert poetry["credits"] == 0.5
    spanish3 = next(i for c in p["columns"] for i in c["items"] if i["name"] == "Spanish 3")
    assert spanish3["counts_as"] == "electives"  # language is met; beyond it counts as electives
    assert req(p, "electives")["current"] == 1.0
    lang = req(p, "language")
    assert lang["earned"] == 2.0 and lang["checks"][0]["met"] and lang["checks"][0]["state"] == "current"
    sci = req(p, "science")
    assert sci["earned"] == 2.0 and sci["checks"][0]["state"] == "earned"
    assert req(p, "math")["current"] == 1.0
    assert p["can"] == {"plan": True, "approve": False, "record": False, "refresh": True, "note": True}
    assert not p["on_track"]
    calls = [c for c in fake.calls if "/users/self/courses" in c]
    student.get("/api/planner")
    assert [c for c in fake.calls if "/users/self/courses" in c] == calls  # not read again so soon


def test_students_and_teachers_cannot_see_others(student, teacher, papp):
    assert student.get("/api/planner/students").status_code == 403
    assert student.get(f"/api/planner/students/{OTHER_STUDENT}").status_code == 403
    student.get("/api/planner")
    assert teacher.get(f"/api/planner/students/{DEVON}").status_code == 403
    assert teacher.get("/api/planner").get_json()["plan"] is None
    assert "4-year plan" not in teacher.get("/requests").get_data(as_text=True)
    assert student.post(f"/api/planner/students/{DEVON}/records", {"kind": "pe", "hours": 30}).status_code == 403


def test_plan_submit_and_approve(student, advisor, admin):
    student.get("/api/planner")
    nxt = label(this_year() + 1)
    r = admin.post("/api/planner/config", {"catalog": [{"code": "E300", "name": "American Literature", "subject": "english", "credits": 1}]})
    assert r.status_code == 200
    cat = student.get("/api/planner").get_json()["catalog"]
    assert any(c["code"] == "E300" for c in cat)
    # Students can't plan years gone by, or for someone else.
    assert student.post(f"/api/planner/students/{DEVON}/plan", {"year": label(this_year() - 1), "courses": []}).status_code == 400
    assert advisor.post(f"/api/planner/students/{DEVON}/plan", {"year": nxt, "courses": []}).status_code == 403
    r = student.post(f"/api/planner/students/{DEVON}/plan", {"year": nxt, "courses": [
        {"code": "E300", "name": "ignored", "credits": 4},
        {"name": "GOA: Game Theory", "subject": "math", "credits": 0.5},
        {"name": "Sneaky", "subject": "not-a-requirement"}]})
    assert r.status_code == 200, r.get_json()
    p = r.get_json()
    col = next(c for c in p["columns"] if c["year"] == nxt)
    planned = {i["name"]: i for i in col["items"]}
    assert planned["American Literature"]["credits"] == 1.0  # from the course list, not the request
    assert planned["GOA: Game Theory"]["subject"] == "math"
    assert planned["Sneaky"]["subject"] == "electives"
    assert req(p, "english")["planned"] == 1.0
    assert col["plan"]["status"] == "draft"

    assert advisor.post(f"/api/planner/students/{DEVON}/plan/decision", {"year": nxt, "decision": "approve"}).status_code == 200
    r = student.post(f"/api/planner/students/{DEVON}/plan/submit", {"year": nxt})
    assert r.status_code == 200
    rows = advisor.get("/api/planner/students").get_json()["students"]
    devon = next(s for s in rows if s["id"] == DEVON)
    assert devon["awaiting"] == [nxt]
    assert student.post(f"/api/planner/students/{DEVON}/plan/decision", {"year": nxt, "decision": "approve"}).status_code == 403
    assert advisor.post(f"/api/planner/students/{DEVON}/plan/decision", {"year": nxt, "decision": "changes"}).status_code == 400
    r = advisor.post(f"/api/planner/students/{DEVON}/plan/decision", {"year": nxt, "decision": "changes", "note": "Add an art course."})
    col = next(c for c in r.get_json()["columns"] if c["year"] == nxt)
    assert col["plan"]["status"] == "changes" and col["plan"]["note"] == "Add an art course."
    r = advisor.post(f"/api/planner/students/{DEVON}/notes", {"text": "Ceramics fits."})
    assert r.get_json()["notes"][0]["from_student"] is False
    assert student.get("/api/planner").get_json()["plan"]["log"] == []  # only advisors see the history
    assert advisor.get(f"/api/planner/students/{DEVON}").get_json()["log"]


def test_records_and_overrides(student, admin, advisor):
    student.get("/api/planner")
    url = f"/api/planner/students/{DEVON}"
    # Advisors approve and write notes; only people named for the planner record credit.
    assert advisor.post(url + "/records", {"kind": "pe", "hours": 30}).status_code == 403
    r = admin.post(url + "/records", {"kind": "pe", "title": "Soccer", "hours": 45, "year": label(this_year() - 1)})
    assert r.status_code == 200, r.get_json()
    assert req(r.get_json(), "pe")["earned"] == 0.75
    r = admin.post(url + "/records", {"kind": "transfer", "title": "World History", "school": "Old School",
                                       "subject": "history", "credits": 1, "year": label(this_year() - 2)})
    assert req(r.get_json(), "history")["earned"] == 1.0
    assert admin.post(url + "/records", {"kind": "waiver", "subject": "art", "credits": 1}).status_code == 400  # needs a reason
    r = admin.post(url + "/records", {"kind": "waiver", "subject": "art", "credits": 0.5, "note": "Joined late"})
    assert req(r.get_json(), "art")["credits"] == 0.5 and req(r.get_json(), "art")["waived"] == 0.5
    r = admin.post(url + "/records", {"kind": "service", "title": "Food bank", "hours": 12})
    assert r.get_json()["service"]["done"] == 10  # capped at a year's hours
    rid = r.get_json()["records"][-1]["id"]
    r = admin.post(url + f"/records/{rid}/delete")
    assert r.get_json()["service"]["done"] == 0
    # Change how a course counts.
    r = admin.post(url + "/courses/1", {"no_credit": True, "note": "Repeated"})
    assert req(r.get_json(), "english")["earned"] == 1.5
    r = admin.post(url + "/courses/1", {})
    assert req(r.get_json(), "english")["earned"] == 2.5
    assert admin.post(url + "/courses/999", {"credits": 1}).status_code == 404
    # A transfer student who joined in tenth grade.
    r = admin.post(url + "/profile", {"entered_grade": 10})
    assert r.get_json()["columns"][0]["before_entry"] is True
    assert len(r.get_json()["service"]["years"]) == 3


def test_setup_is_checked(admin, teacher, student):
    assert teacher.post("/api/planner/config", {"rules": {}}).status_code == 403
    assert admin.post("/api/planner/config", {"requirements": [{"name": "English", "credits": 4}]}).status_code == 400
    assert admin.post("/api/planner/config", {"rules": {"class_year_pattern": "(a+)+"}}).status_code == 400
    r = admin.post("/api/planner/config", {"requirements": [{"id": "english", "name": "English", "credits": 3},
                                                            {"id": "electives", "name": "Electives", "credits": 2}]})
    assert r.status_code == 200
    p = student.get("/api/planner").get_json()["plan"]
    assert [r["id"] for r in p["requirements"]] == ["english", "electives"]
    assert req(p, "english")["credits"] == 3
    # Subjects from course codes, for a school whose codes are different.
    assert admin.post("/api/planner/config", {"rules": {"subjects": [{"pattern": "(a+)+", "subject": "english"}]}}).status_code == 400
    assert admin.post("/api/planner/config", {"rules": {"subjects": [{"pattern": "^ENG", "subject": "nope"}]}}).status_code == 400
    assert admin.post("/api/planner/config", {"rules": {"subjects": [{"pattern": "^ENG", "subject": "english"},
                                                                     {"pattern": "", "subject": "english"}]}}).status_code == 200
    assert admin.get("/api/planner").get_json()["rules"]["subjects"] == [{"pattern": "^ENG", "subject": "english"}]


def test_admin_reads_every_student(admin, papp):
    r = admin.post("/api/planner/refresh")
    assert r.get_json() == {"students": 2, "skipped": [], "not_current": 1}
    rows = admin.get("/api/planner/students").get_json()["students"]
    assert {s["name"] for s in rows} == {"Devon Dogwood", "Ola Other"}
    assert admin.post(f"/api/planner/students/{OTHER_STUDENT}/refresh").status_code == 200
    # A stored plan for someone who's since left isn't listed, but still opens.
    assert admin.post(f"/api/planner/students/{ALUM}/refresh").status_code == 200
    out = admin.get("/api/planner/students").get_json()
    assert ALUM not in {s["id"] for s in out["students"]} and out["not_current"] == 1
    assert admin.get(f"/api/planner/students/{ALUM}").status_code == 200


def test_current_means_in_an_active_course():
    today = date(2026, 11, 26)
    year_course = {"start": "2026-09-03", "end": "2027-06-12", "completed": False}
    assert planner.active_course(year_course, today)
    assert not planner.active_course({**year_course, "completed": True}, today)
    # A fall course in a year-long term, by its own dates.
    assert not planner.active_course({**year_course, "course_start": "2026-09-03", "course_end": "2026-11-20"}, today)
    assert not planner.active_course({**year_course, "course_start": "2027-01-27"}, today)
    assert not planner.is_current({"history": [{"start": "2025-09-03", "end": "2026-06-12", "completed": False}]}, today)


def test_only_admins_name_advisors(advisor, papp, fake):
    r = advisor.post("/api/settings/advisors/editors", {"people": [{"id": 5, "name": "x"}]})
    assert r.status_code in (403,)
    assert advisor.post("/api/planner/refresh").status_code == 403


# --- Advisees ----------------------------------------------------------------------


def test_advisees_are_set_pasted_and_followed(papp, fake, admin, advisor, student):
    from insights import settings_store

    assert admin.post("/api/planner/refresh").status_code == 200
    d = admin.get("/api/planner/advisees").get_json()
    assert [s["name"] for s in d["students"]] == ["Devon Dogwood", "Ola Other"]  # current students only
    assert d["advisors"] == [{"id": ADVISOR, "name": "Riley Advisor"}, {"id": SECOND_ADVISOR, "name": "Sam Rivera"}]
    assert advisor.get("/api/planner/advisees").status_code == 403  # advisors don't assign

    # A paste from the school's system: a "Last, First" name, an unknown advisor, a header.
    text = "Student,Advisor\nDogwood, Devon, Riley Advisor\nola" + "@nowhere.test,Riley Advisor\nOther, Ola, Pat Nobody\n"
    out = admin.post("/api/planner/advisees/import", {"text": text}).get_json()
    assert [m["student"] for m in out["matched"]] == ["Devon Dogwood"] and not out["applied"]
    assert [p["line"] for p in out["problems"]] == [3, 4]
    assert admin.post("/api/planner/advisees/import", {"text": text, "apply": True}).get_json()["applied"]
    assert advisor.get("/api/planner/students").get_json()["mine"] == [DEVON]

    # One at a time, and checked against the Advisors list.
    assert admin.post("/api/planner/advisees", {"set": {str(OTHER_STUDENT): 777}}).status_code == 400
    d = admin.post("/api/planner/advisees", {"set": {str(OTHER_STUDENT): ADVISOR}}).get_json()
    assert {s["id"]: s["advisor_ids"] for s in d["students"]} == {DEVON: [ADVISOR], OTHER_STUDENT: [ADVISOR]}
    admin.post("/api/planner/advisees", {"set": {str(OTHER_STUDENT): None}})

    # Students can have more than one advisor: added, removed, or pasted on two lines or in two columns.
    d = admin.post("/api/planner/advisees", {"add": {str(DEVON): SECOND_ADVISOR}}).get_json()
    assert next(s for s in d["students"] if s["id"] == DEVON)["advisor_ids"] == [ADVISOR, SECOND_ADVISOR]
    d = admin.post("/api/planner/advisees", {"remove": {str(DEVON): SECOND_ADVISOR}}).get_json()
    assert next(s for s in d["students"] if s["id"] == DEVON)["advisor_ids"] == [ADVISOR]
    two = "Dogwood, Devon, Riley Advisor, Sam Rivera\nOther, Ola, Rivera, Sam\nOther, Ola, Riley Advisor\n"
    out = admin.post("/api/planner/advisees/import", {"text": two, "apply": True}).get_json()
    assert {m["student"]: m["advisor"] for m in out["matched"]} == {"Devon Dogwood": "Riley Advisor and Sam Rivera",
                                                                     "Ola Other": "Sam Rivera and Riley Advisor"}, out
    sam = Person(papp, fake, SECOND_ADVISOR, INSTRUCTOR_ROLE, "sam@school.test", "Sam Rivera")
    assert sam.get("/api/planner/students").get_json()["mine"] == [DEVON, OTHER_STUDENT]
    admin.post("/api/planner/advisees", {"set": {str(DEVON): [ADVISOR, SECOND_ADVISOR], str(OTHER_STUDENT): []}})

    # A sent plan goes to the student's own advisor, and shows on their Home.
    y = this_year()
    student.post(f"/api/planner/students/{DEVON}/plan", {"year": label(y + 1), "courses": [{"name": "Robotics", "subject": "electives", "credits": 1}]})
    fake.messages.clear()
    student.post(f"/api/planner/students/{DEVON}/plan/submit", {"year": label(y + 1)})
    assert fake.messages[-1]["recipients"] == [str(ADVISOR), str(SECOND_ADVISOR)]  # both advisors
    assert any(i["area"] == "planner" for i in advisor.get("/api/home").get_json()["items"])
    assert any(i["area"] == "planner" for i in sam.get("/api/home").get_json()["items"])
    assert advisor.get(f"/api/planner/students/{DEVON}").get_json()["advisor"]["name"] == "Riley Advisor and Sam Rivera"

    # Limited to their own advisees.
    r = admin.post("/api/settings/planner", {"values": {"advisors_see_all": False}})
    assert r.status_code == 200, r.get_json()
    with papp.app_context():
        settings_store.forget()
    assert [s["id"] for s in advisor.get("/api/planner/students").get_json()["students"]] == [DEVON]
    assert advisor.get(f"/api/planner/students/{OTHER_STUDENT}").status_code == 403
    assert advisor.post(f"/api/planner/students/{DEVON}/plan/decision", {"year": label(y + 1), "decision": "approve"}).status_code == 200


def test_a_year_can_hold_several_courses_from_one_subject(papp, fake, student):
    assert student.get("/api/planner").status_code == 200  # the plan starts the first time they open it
    y = this_year()
    two = [{"name": "Biology", "code": "S300", "subject": "science", "credits": 1},
           {"name": "Advanced Biology", "code": "S400", "subject": "science", "credits": 1}]
    r = student.post(f"/api/planner/students/{DEVON}/plan", {"year": label(y + 1), "courses": two})
    assert r.status_code == 200, r.get_json()
    col = next(c for c in r.get_json()["columns"] if c["year"] == label(y + 1))
    assert sorted(i["code"] for i in col["items"] if i["source"] == "plan") == ["S300", "S400"]


def test_global_online_academy_courses(papp, fake, admin, student):
    from insights import settings_store

    assert student.get("/api/planner").get_json()["goa"] is False  # off unless the school uses GOA
    assert admin.post("/api/settings/planner", {"values": {"planner_goa": True}}).status_code == 200
    with papp.app_context():
        settings_store.forget()
    # GOA's courses on the list, marked GOA.
    r = admin.post("/api/planner/config", {"catalog": [{"code": "GOA-ASTRO", "name": "Astronomy", "subject": "science",
                                                        "credits": 0.5, "provider": "goa"}]})
    assert r.status_code == 200, r.get_json()
    base = student.get("/api/planner").get_json()
    assert base["goa"] is True
    assert next(c for c in base["catalog"] if c["code"] == "GOA-ASTRO")["provider"] == "goa"
    # Planned from the list, and one typed in.
    y = this_year()
    r = student.post(f"/api/planner/students/{DEVON}/plan", {"year": label(y + 1), "courses": [
        {"code": "GOA-ASTRO"}, {"name": "Game Theory", "subject": "math", "credits": 0.5, "provider": "goa"}]})
    assert r.status_code == 200, r.get_json()
    col = next(c for c in r.get_json()["columns"] if c["year"] == label(y + 1))
    assert {i["name"]: i["provider"] for i in col["items"] if i["source"] == "plan"} == {"Astronomy": "goa", "Game Theory": "goa"}
    # Credit once it's done: GOA runs its own Canvas, so it's recorded.
    r = admin.post(f"/api/planner/students/{DEVON}/records", {"kind": "goa", "title": "Medical Problem Solving",
                                                             "subject": "science", "credits": 0.5, "year": label(y - 1)})
    assert r.status_code == 200, r.get_json()
    rec = next(i for c in r.get_json()["columns"] for i in c["items"] if i.get("kind") == "goa")
    assert rec["provider"] == "goa" and rec["status"] == "earned"


def test_a_course_over_the_summer_for_credit(papp, fake, admin, student):
    assert student.get("/api/planner").status_code == 200
    y = this_year()
    r = student.post(f"/api/planner/students/{DEVON}/plan", {"year": label(y + 1), "courses": [
        {"name": "Algebra 2", "code": "", "subject": "math", "credits": 1, "summer": True, "where": "Summer school"},
        {"name": "Precalculus", "code": "", "subject": "math", "credits": 1}]})
    assert r.status_code == 200, r.get_json()
    col = next(c for c in r.get_json()["columns"] if c["year"] == label(y + 1))
    planned = [i for i in col["items"] if i["source"] == "plan"]
    assert [(i["name"], i["summer"], i["where"]) for i in planned] == [("Algebra 2", True, "Summer school"),
                                                                       ("Precalculus", False, "")]  # summer first
    # Done: recorded as summer credit.
    r = admin.post(f"/api/planner/students/{DEVON}/records", {"kind": "summer", "title": "Algebra 2", "school": "Summer school",
                                                             "subject": "math", "credits": 1, "year": label(y)})
    assert r.status_code == 200, r.get_json()
    assert any(i.get("kind") == "summer" for c in r.get_json()["columns"] for i in c["items"])


def test_advisors_approve_several_plans_at_once(papp, fake, admin, advisor, student):
    assert student.get("/api/planner").status_code == 200
    y = this_year()
    student.post(f"/api/planner/students/{DEVON}/plan", {"year": label(y + 1), "courses": [{"name": "Art", "subject": "art", "credits": 1}]})
    assert student.post(f"/api/planner/students/{DEVON}/plan/submit", {"year": label(y + 1)}).status_code == 200
    assert student.post("/api/planner/plans/approve", {"plans": [{"student_id": DEVON, "year": label(y + 1)}]}).status_code == 403
    out = advisor.post("/api/planner/plans/approve", {"plans": [{"student_id": DEVON, "year": label(y + 1)},
                                                                {"student_id": DEVON, "year": label(y + 2)}]}).get_json()
    assert out["approved"] == [DEVON] and out["skipped"] == [DEVON]  # no plan for the second year
    col = next(c for c in advisor.get(f"/api/planner/students/{DEVON}").get_json()["columns"] if c["year"] == label(y + 1))
    assert col["plan"]["status"] == "approved"


def test_the_academic_core_shows_apart_from_art_pe_and_health(papp, fake, admin, student):
    p = student.get("/api/planner").get_json()["plan"]
    core = [r["id"] for r in p["requirements"] if r["core"]]
    assert core == ["english", "language", "math", "science", "history"]
    assert not req(p, "art")["core"] and not req(p, "pe")["core"] and not req(p, "health")["core"]
    # Within a year, the core comes first: Ceramics (art) after the four core courses.
    ninth = [i["name"] for i in p["columns"][0]["items"]]
    assert ninth[-1] == "Ceramics" and all(i["core"] for i in p["columns"][0]["items"][:-1])
    # Requirements saved before the core was marked keep the usual core subjects.
    base = admin.get("/api/planner").get_json()
    reqs = [{k: v for k, v in r.items() if k != "core"} for r in base["requirements"]]
    assert admin.post("/api/planner/config", {"requirements": reqs}).status_code == 200
    assert [r["id"] for r in admin.get("/api/planner").get_json()["requirements"] if r["core"]] == core
    # Setup changes what's core.
    reqs = [{**r, "core": r["id"] in ("english", "math")} for r in base["requirements"]]
    assert admin.post("/api/planner/config", {"requirements": reqs}).status_code == 200
    p = student.get(f"/api/planner/students/{DEVON}").get_json()
    assert [r["id"] for r in p["requirements"] if r["core"]] == ["english", "math"]


def test_courses_taken_before_joining_are_never_offered(papp, fake, admin, student):
    r = admin.post("/api/planner/config", {"catalog": [
        {"code": "M090", "name": "Algebra 1", "subject": "math", "before_entry": True},
        {"code": "M200", "name": "Geometry", "subject": "math", "after": "M090"},
    ]})
    assert r.status_code == 200, r.get_json()
    base = student.get("/api/planner").get_json()
    codes = [c["code"] for c in base["catalog"]]
    assert "M200" in codes and "M090" not in codes  # not offered
    assert base["before_entry"] == [{"code": "M090", "name": "Algebra 1", "subject": "math"}]
    assert next(c for c in admin.get("/api/planner").get_json()["own_catalog"] if c["code"] == "M090")["before_entry"] is True
    # No credit for it, either.
    p = base["plan"]
    assert not any(i["code"] == "M090" for c in p["columns"] for i in c["items"])


def test_sample_plans_for_families(papp, fake, student, advisor, admin, teacher):
    student.get("/api/planner")
    nxt = label(this_year() + 1)
    # Only advisors make and see samples; a name is needed.
    assert teacher.post("/api/planner/samples", {"name": "x", "class_of": this_year() + 3}).status_code == 403
    assert student.get("/api/planner/samples").status_code == 403
    assert advisor.post("/api/planner/samples", {"name": "", "class_of": this_year() + 3}).status_code == 400
    r = advisor.post("/api/planner/samples", {"name": "Transfer into 10th grade", "class_of": this_year() + 3,
                                              "entered_grade": 10})
    assert r.status_code == 201, r.get_json()
    sid = r.get_json()["id"]
    assert sid < 0
    url = f"/api/planner/students/{sid}"
    p = advisor.get(url).get_json()
    assert p["can"] == {"plan": True, "approve": False, "record": True, "refresh": False, "note": True, "sample": True}
    assert p["student"]["name"] == "Transfer into 10th grade" and p["columns"][0]["before_entry"] is True
    assert student.get(url).status_code == 403 and teacher.get(url).status_code == 403

    # Advisors plan it and record what was taken elsewhere, like a student and the planner people would.
    r = advisor.post(url + "/records", {"kind": "transfer", "title": "Biology", "school": "Old School",
                                        "subject": "science", "credits": 1, "year": label(this_year())})
    assert r.status_code == 200, r.get_json()
    assert req(r.get_json(), "science")["earned"] == 1.0
    r = advisor.post(url + "/plan", {"year": nxt, "courses": [{"name": "Chemistry", "subject": "science", "credits": 1}]})
    assert r.status_code == 200, r.get_json()
    assert req(r.get_json(), "science")["planned"] == 1.0
    assert advisor.post(url + "/notes", {"text": "Family likes robotics."}).status_code == 200
    assert advisor.post(url + "/profile", {"entered_grade": 11}).status_code == 200
    # It's never sent, approved, read from Canvas, or counted with students.
    assert advisor.post(url + "/plan/submit", {"year": nxt}).status_code == 403
    assert advisor.post(url + "/plan/decision", {"year": nxt, "decision": "approve"}).status_code == 403
    assert admin.post(url + "/refresh").status_code == 400
    assert all(s["id"] != sid for s in advisor.get("/api/planner/students").get_json()["students"])
    assert papp.extensions["request_store"].get(planner.STUDENTS, str(sid)) is None
    rows = admin.get("/api/planner/samples").get_json()["samples"]
    assert rows[0]["id"] == sid and rows[0]["entered_grade"] == 11

    assert student.post(f"/api/planner/samples/{sid}/delete").status_code == 403
    assert advisor.post(f"/api/planner/samples/{DEVON}/delete").status_code == 403  # only samples
    assert advisor.post(f"/api/planner/samples/{sid}/delete").get_json() == {"ok": True}
    assert advisor.get(url).status_code == 404


def test_sample_plans_keep_suggestions_and_what_not_to_suggest(papp, fake, student, advisor, admin):
    student.get("/api/planner")
    admin.post("/api/planner/config", {"catalog": [
        {"code": "E100", "name": "English 9", "subject": "english", "credits": 1},
        {"code": "E200", "name": "English 10", "subject": "english", "credits": 1}]})
    sid = advisor.post("/api/planner/samples", {"name": "Transfer", "class_of": this_year() + 3,
                                                "entered_grade": 10}).get_json()["id"]
    url = f"/api/planner/students/{sid}"
    # Transfer credit can name the same course of ours, so what comes next follows from it.
    assert advisor.post(url + "/records", {"kind": "transfer", "code": "Z999", "subject": "english",
                                           "credits": 1}).status_code == 400
    r = advisor.post(url + "/records", {"kind": "transfer", "code": "E100", "subject": "english", "credits": 1,
                                        "year": label(this_year())})
    rec = next(i for c in r.get_json()["columns"] for i in c["items"] if i.get("kind") == "transfer")
    assert rec["code"] == "E100" and rec["name"] == "English 9"
    # A suggested course is kept as one; a removed suggestion is remembered for that year.
    nxt = label(this_year() + 1)
    r = advisor.post(url + "/plan", {"year": nxt, "courses": [{"code": "E200", "auto": True}], "no_flow": ["math", "nope"]})
    col = next(c for c in r.get_json()["columns"] if c["year"] == nxt)
    assert col["items"][0]["auto"] is True and col["plan"]["no_flow"] == ["math"]
    r = advisor.post(url + "/plan", {"year": nxt, "courses": [{"code": "E200"}]})
    col = next(c for c in r.get_json()["columns"] if c["year"] == nxt)
    assert col["items"][0]["auto"] is False and col["plan"]["no_flow"] == ["math"]  # kept when not sent
