"""Curriculum map: who sees it, Canvas evidence, course pages, shared lists."""

from datetime import date

import pytest

from insights import curriculum
from insights.curriculum import course_key, repeats, school_year, summative_type

from .test_desk import ADMIN_ROLE, DEVON, STUDENT_ROLE, FakeCalendar, Person
from .fake_canvas import TEACHER_ID

INSTRUCTOR_ROLE = "http://purl.imsglobal.org/vocab/lis/v2/institution/person#Instructor"


@pytest.fixture
def cmap_app(make_app):
    from insights import desk, school

    desk.forget_courses()
    school.forget_all()
    app = make_app()
    app.extensions["calendar"] = FakeCalendar()
    yield app
    desk.forget_courses()


@pytest.fixture
def teacher(cmap_app, fake):
    return Person(cmap_app, fake, TEACHER_ID, INSTRUCTOR_ROLE, "taylor@school.test", "Taylor Teacher")


@pytest.fixture
def admin(cmap_app, fake):
    return Person(cmap_app, fake, TEACHER_ID, ADMIN_ROLE, "head@school.test", "Avery Admin")


@pytest.fixture
def student(cmap_app, fake):
    return Person(cmap_app, fake, DEVON, STUDENT_ROLE, "devon@school.test", "Devon Dogwood")


def year():
    return curriculum.school_year(date.today(), 7)


# --- Rules -----------------------------------------------------------------------


def test_summative_types_come_from_keyword_rules():
    assert summative_type("Flame Test Lab") == "lab"
    assert summative_type("Gatorade Project Installment 1: Flame Test") == "project"
    assert summative_type("Unit 2 test (in class)") == "test"
    assert summative_type("Final Draft: Crucible Essay") == "writing"
    assert summative_type("Socratic seminar") == "oral"
    assert summative_type("Contextual Research") == "other"


def test_school_years_and_keys():
    assert school_year(date(2026, 11, 25), 7) == "2026-27"
    assert school_year(date(2027, 3, 1), 7) == "2026-27"
    assert school_year(date(2027, 7, 1), 7) == "2027-28"
    assert course_key("SCI-CHEM") == "SCI-CHEM"
    assert course_key("Bio 1/2", 9) == "Bio-1-2"
    assert course_key("", 9) == "c9"


def test_repeats_skip_generic_titles():
    courses = [
        {"key": "E300", "summatives": [{"name": "From Close Reading to Thesis Statement"}, {"name": "Q1 Vocabulary Test"}]},
        {"key": "E400", "summatives": [{"name": "From close reading to thesis statement"}, {"name": "Q1 Vocabulary Test"}]},
    ]
    assert repeats(courses) == [{"title": "From Close Reading to Thesis Statement", "keys": ["E300", "E400"]}]


# --- Who sees it ------------------------------------------------------------------------


def test_students_never_see_the_map(student):
    assert student.get("/api/curriculum").status_code == 403
    assert student.get("/api/curriculum/courses/SCI-CHEM").status_code == 403
    assert student.post("/api/curriculum/courses/SCI-CHEM", {"units": []}).status_code == 403


def test_page_needs_a_canvas_launch(cmap_app):
    from .conftest import https_client

    assert https_client(cmap_app).get("/curriculum").status_code == 401


def test_teacher_sees_their_courses_with_summatives_from_canvas(teacher, fake):
    data = teacher.get("/api/curriculum").get_json()
    assert data["me"]["lead"] is False and data["me"]["keys"] == ["MATH-ALG1", "SCI-CHEM"]
    alg = next(c for c in data["courses"] if c["key"] == "MATH-ALG1")
    assert alg["can_edit"] and alg["mine"]
    names = [s["name"] for s in alg["summatives"]]
    assert names == ["Unit 2 test (in class)", "Systems of equations quiz"]  # "(S)" stripped, ordered by due date
    assert {s["type"] for s in alg["summatives"]} == {"test"}
    assert data["refreshed"]["courses"] == 2
    # Nothing about students is kept.
    stored = teacher.flow.client.application.extensions["request_store"].all(curriculum.EVIDENCE)
    assert all(set(it) == {"id", "name", "due_at", "type", "url"} for e in stored for it in e["summatives"])
    # Fresh evidence isn't read again on the next visit.
    calls = len(fake.calls)
    teacher.get("/api/curriculum")
    assert not any("/assignments" in c for c in fake.calls[calls:])


def test_admin_reads_every_course(admin):
    data = admin.get("/api/curriculum").get_json()
    assert {c["key"] for c in data["courses"]} == {"MATH-ALG1", "SCI-CHEM"}
    assert data["me"]["admin"] and data["me"]["lead"]


# --- Course pages -------------------------------------------------------------------------


def unit(**kw):
    return {"title": "Unit 1: Linear equations", "sessions": 18, "description": "Solving and graphing.",
            "big_ideas": "How do we model change?", "skills": [{"id": "s1", "note": "Students reason <carefully>."}],
            "examples": [7], "materials": "Textbook ch. 1", "themes": [], "links": ["SCI-CHEM"], **kw}


def test_teacher_writes_their_course_page(teacher):
    teacher.get("/api/curriculum")
    resp = teacher.post("/api/curriculum/courses/MATH-ALG1",
                        {"description": "Algebra.", "units": [unit()], "status": "ready", "types": {"7": "project", "999": "lab"}})
    assert resp.status_code == 200, resp.data
    page = resp.get_json()["page"]
    assert page["status"] == "ready" and page["units"][0]["sessions"] == 18
    data = teacher.get("/api/curriculum").get_json()
    alg = next(c for c in data["courses"] if c["key"] == "MATH-ALG1")
    assert alg["page"]["units"][0]["skills"] == [{"id": "s1", "note": "Students reason <carefully>."}]
    assert next(s for s in alg["summatives"] if s["id"] == 7)["type"] == "project"  # the teacher's correction
    detail = teacher.get("/api/curriculum/courses/MATH-ALG1").get_json()
    assert detail["can_edit"] and detail["history"][0]["what"] == "Marked ready for department review"


def test_bad_units_are_refused(teacher):
    teacher.get("/api/curriculum")
    resp = teacher.post("/api/curriculum/courses/MATH-ALG1", {"units": [unit(sessions="lots")]})
    assert resp.status_code == 400 and "number" in resp.get_json()["message"]
    resp = teacher.post("/api/curriculum/courses/NOPE", {"units": []})
    assert resp.status_code == 404


def test_teachers_cannot_change_other_courses(teacher, cmap_app, fake):
    # Someone else's course, written by an admin earlier.
    store = cmap_app.extensions["request_store"]
    store.put(curriculum.EVIDENCE, "555", {"canvas_id": 555, "key": "H100", "code": "H100", "name": "World History",
                                          "term": "", "teachers": [], "year": year(), "summatives": [],
                                          "fetched_at": "2099-01-01T00:00:00Z"})
    teacher.get("/api/curriculum")
    resp = teacher.post("/api/curriculum/courses/H100", {"units": [unit()]})
    assert resp.status_code == 403
    data = teacher.get("/api/curriculum").get_json()
    assert next(c for c in data["courses"] if c["key"] == "H100")["can_edit"] is False
    # But anyone on staff can comment.
    resp = teacher.post("/api/curriculum/courses/H100/comments", {"text": "How does this connect to English?"})
    assert resp.status_code == 200 and resp.get_json()["comments"][0]["by"] == "Taylor Teacher"


def test_earlier_years_are_read_only(teacher, cmap_app):
    teacher.get("/api/curriculum")
    last = curriculum._last_year(year())
    cmap_app.extensions["request_store"].put(curriculum.PAGES, f"{last}_MATH-ALG1", {
        "kind": "page", "key": "MATH-ALG1", "year": last, "code": "MATH-ALG1", "name": "Algebra 1",
        "description": "Last year.", "units": [unit(examples=[7])], "status": "ready"})
    old = teacher.get(f"/api/curriculum?year={last}").get_json()
    assert last in old["years"]
    assert all(not c["can_edit"] for c in old["courses"])
    detail = teacher.get("/api/curriculum/courses/MATH-ALG1").get_json()
    assert detail["last_year"] == {"year": last, "units": 1}
    resp = teacher.post("/api/curriculum/courses/MATH-ALG1/copy", {})
    assert resp.status_code == 200
    page = resp.get_json()["page"]
    assert page["units"][0]["title"] == "Unit 1: Linear equations" and page["units"][0]["examples"] == []
    assert teacher.post("/api/curriculum/courses/MATH-ALG1/copy", {}).status_code == 409


# --- Shared lists ---------------------------------------------------------------------------


def test_only_leads_change_the_shared_lists(teacher, admin):
    resp = teacher.post("/api/curriculum/lists", {"school_skills": [{"name": "Argument"}]})
    assert resp.status_code == 403
    resp = admin.post("/api/curriculum/lists", {
        "school_skills": [{"name": "Writing an argument", "description": "Claim, evidence, reasoning"}, {"name": " "}],
        "themes": [{"name": "Community and Belonging"}],
        "leads": ["Taylor@School.test", "not an email"],
        "big_idea_label": "Enduring understandings",
        "courses": {"SCI-CHEM": {"department": "Science", "grades": "10", "order": 2}},
        "manual": [{"name": "9th grade intensive", "department": "Intensives", "editors": ["taylor@school.test"]}],
    })
    assert resp.status_code == 200, resp.data
    data = admin.get("/api/curriculum").get_json()
    assert [s["name"] for s in data["lists"]["school_skills"]] == ["Writing an argument"]
    assert data["lists"]["leads"] == ["taylor@school.test"]
    assert data["lists"]["big_idea_label"] == "Enduring understandings"
    chem = next(c for c in data["courses"] if c["key"] == "SCI-CHEM")
    assert (chem["department"], chem["grades"]) == ("Science", "10")
    intensive = next(c for c in data["courses"] if c["source"] == "manual")
    assert intensive["department"] == "Intensives" and "Intensives" in data["departments"]
    # Taylor is a lead now (by email), so they can change the lists too.
    lead = teacher.get("/api/curriculum").get_json()
    assert lead["me"]["lead"] is True
    assert teacher.post("/api/curriculum/lists", {"themes": [{"name": "City as Campus"}]}).status_code == 200
    # Leads can't lock themselves out.
    assert teacher.post("/api/curriculum/lists", {"leads": []}).status_code == 400


def test_hidden_courses_only_show_to_leads(admin, teacher):
    admin.post("/api/curriculum/lists", {"courses": {"SCI-CHEM": {"hidden": True}}})
    assert "SCI-CHEM" not in {c["key"] for c in teacher.get("/api/curriculum").get_json()["courses"]}
    chem = next(c for c in admin.get("/api/curriculum").get_json()["courses"] if c["key"] == "SCI-CHEM")
    assert chem["hidden"] is True


def test_departments_come_from_course_codes(make_app, fake):
    from insights.config import SchoolSettings
    from insights.curriculum import department_of

    depts = (("Mathematics", r"^MATH"), ("Science", r"^SCI"), ("Broken", r"("))
    assert department_of("MATH-ALG1", depts) == "Mathematics"
    assert department_of("SCI-CHEM", depts) == "Science"
    assert department_of("ART", depts) == "Other"
    assert SchoolSettings.from_toml_text('[curriculum.departments]\nEnglish = "^E\\\\d"\n').departments == (("English", r"^E\d"),)


# --- Documents -----------------------------------------------------------------------------


def test_exports_are_plain_documents(admin):
    admin.get("/api/curriculum")
    admin.post("/api/curriculum/lists", {"school_skills": [{"id": "s1", "name": "Reasoning"}],
                                         "themes": [{"id": "t1", "name": "Community and Belonging"}]})
    admin.post("/api/curriculum/courses/MATH-ALG1", {"description": "Algebra <b>one</b>.",
                                                     "units": [unit(themes=[{"id": "t1", "note": "Group work norms"}])]})
    resp = admin.get("/api/curriculum/export/sequence")
    assert resp.status_code == 200 and "attachment" in resp.headers["Content-Disposition"]
    body = resp.get_data(as_text=True)
    assert "Unit 1: Linear equations" in body and "Unit 2 test (in class)" in body
    assert "<b>one</b>" not in body and "&lt;b&gt;one&lt;/b&gt;" in body
    assert "Reasoning" in body and "Chemistry" in body  # skill name, and the linked course
    themes = admin.get("/api/curriculum/export/themes").get_data(as_text=True)
    assert "Group work norms" in themes
    assert admin.get("/api/curriculum/export/other").status_code == 404


# --- Who sees drafts, comments and documents ------------------------------------------------


@pytest.fixture
def dept_app(make_app):
    from insights import desk, school
    from insights.config import SchoolSettings

    desk.forget_courses()
    school.forget_all()
    app = make_app(school=SchoolSettings(name="Test School", departments=(
        ("Mathematics", r"^MATH"), ("Science", r"^SCI"), ("History", r"^H\d"))))
    app.extensions["calendar"] = FakeCalendar()
    yield app
    desk.forget_courses()


def test_drafts_and_comments_stay_in_the_department(dept_app, fake):
    store = dept_app.extensions["request_store"]
    store.put(curriculum.EVIDENCE, "555", {"canvas_id": 555, "key": "H100", "code": "H100", "name": "World History",
                                          "term": "", "teachers": [], "year": year(), "summatives": [],
                                          "fetched_at": "2099-01-01T00:00:00Z"})
    store.put(curriculum.PAGES, f"{year()}_H100", {
        "kind": "page", "key": "H100", "year": year(), "code": "H100", "name": "World History",
        "description": "Draft thoughts.", "units": [unit(title="Empires")], "status": "draft",
        "comments": [{"id": "x", "at": "", "by": "Casey", "by_id": 1, "text": "Shall we cut this?"}], "history": []})
    teacher = Person(dept_app, fake, TEACHER_ID, INSTRUCTOR_ROLE, "taylor@school.test", "Taylor Teacher")
    data = teacher.get("/api/curriculum").get_json()
    hist = next(c for c in data["courses"] if c["key"] == "H100")
    assert hist["in_department"] is False
    assert hist["page"]["private"] is True and hist["page"]["units"] == [] and hist["page"]["description"] == ""
    detail = teacher.get("/api/curriculum/courses/H100").get_json()
    assert detail["comments"] is None and detail["can_comment"] is False and detail["history"] == []
    assert teacher.post("/api/curriculum/courses/H100/comments", {"text": "Hi"}).status_code == 403
    # Their own department's drafts are open to them.
    assert next(c for c in data["courses"] if c["key"] == "SCI-CHEM")["in_department"] is True
    # Once it's ready, everyone can read it; comments stay with the department.
    store.update(curriculum.PAGES, f"{year()}_H100", lambda d: {**d, "status": "ready"})
    hist = next(c for c in teacher.get("/api/curriculum").get_json()["courses"] if c["key"] == "H100")
    assert hist["page"]["units"][0]["title"] == "Empires"
    assert teacher.get("/api/curriculum/courses/H100").get_json()["comments"] is None
    # Leads see everything; the self-study documents are theirs.
    assert teacher.get("/api/curriculum/export/guide").status_code == 403
    admin = Person(dept_app, fake, TEACHER_ID, ADMIN_ROLE, "head@school.test", "Avery Admin")
    assert admin.get("/api/curriculum/courses/H100").get_json()["comments"][0]["text"] == "Shall we cut this?"
    assert admin.get("/api/curriculum/export/guide").status_code == 200
