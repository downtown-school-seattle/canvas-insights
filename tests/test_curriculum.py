"""Scope & sequence: who sees it, Canvas evidence, course pages, shared lists."""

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
            "big_ideas": "How do we model change?", "checks": {"skills": [{"id": "s1", "note": "Students reason <carefully>."}]},
            "examples": [7], "materials": "Textbook ch. 1", "links": ["SCI-CHEM"], **kw}


def test_teacher_writes_their_course_page(teacher):
    teacher.get("/api/curriculum")
    resp = teacher.post("/api/curriculum/courses/MATH-ALG1",
                        {"description": "Algebra.", "units": [unit()], "status": "ready", "types": {"7": "project", "999": "lab"}})
    assert resp.status_code == 200, resp.data
    page = resp.get_json()["page"]
    assert page["status"] == "ready" and page["units"][0]["sessions"] == 18
    data = teacher.get("/api/curriculum").get_json()
    alg = next(c for c in data["courses"] if c["key"] == "MATH-ALG1")
    assert alg["page"]["units"][0]["checks"] == {"skills": [{"id": "s1", "note": "Students reason <carefully>."}]}
    assert next(s for s in alg["summatives"] if s["id"] == 7)["type"] == "project"  # the teacher's correction
    detail = teacher.get("/api/curriculum/courses/MATH-ALG1").get_json()
    assert detail["can_edit"] and detail["history"][0]["what"] == "Marked ready for review"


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
    assert page["units"][0]["title"] == "Unit 1: Linear equations" and page["units"][0]["examples"] == [7]  # still shown from last year
    assert teacher.post("/api/curriculum/courses/MATH-ALG1/copy", {}).status_code == 409


# --- Shared lists ---------------------------------------------------------------------------


def make_lead(admin, user_id=TEACHER_ID):
    resp = admin.post("/api/settings/curriculum/editors", {"people": [{"id": user_id, "name": "Taylor Teacher"}]})
    assert resp.status_code == 200, resp.data


def test_only_leads_change_the_shared_lists(teacher, admin):
    resp = teacher.post("/api/curriculum/lists", {"items": [{"kind": "skills", "name": "Argument"}]})
    assert resp.status_code == 403
    resp = admin.post("/api/curriculum/lists", {
        "items": [{"kind": "skills", "name": "Writing an argument", "description": "Claim, evidence, reasoning"},
                  {"kind": "skills", "name": " "}, {"kind": "nope", "name": "Lost"},
                  {"kind": "themes", "name": "Community and Belonging"}],
        "big_idea_label": "Enduring understandings",
        "courses": {"SCI-CHEM": {"department": "Science", "grades": "10", "order": 2}},
        "manual": [{"name": "9th grade intensive", "department": "Intensives", "editors": [{"id": 2001, "name": "Pat"}]}],
    })
    assert resp.status_code == 200, resp.data
    data = admin.get("/api/curriculum").get_json()
    assert [i["name"] for i in data["lists"]["items"]] == ["Writing an argument", "Community and Belonging"]
    assert data["lists"]["big_idea_label"] == "Enduring understandings"
    chem = next(c for c in data["courses"] if c["key"] == "SCI-CHEM")
    assert (chem["department"], chem["grades"]) == ("Science", "10")
    intensive = next(c for c in data["courses"] if c["source"] == "manual")
    assert intensive["department"] == "Intensives" and "Intensives" in data["departments"]
    # Leads are named on the Settings page; then they can change the lists too.
    assert teacher.get("/api/curriculum").get_json()["me"]["lead"] is False
    make_lead(admin)
    assert teacher.get("/api/curriculum").get_json()["me"]["lead"] is True
    assert teacher.post("/api/curriculum/lists", {"kinds": [
        {"id": "skills", "name": "Skills", "per_department": True}, {"id": "themes", "name": "Themes"},
        {"name": "Outcomes", "per_department": True}]}).status_code == 200
    kinds = teacher.get("/api/curriculum").get_json()["lists"]["kinds"]
    assert [k["name"] for k in kinds] == ["Skills", "Themes", "Outcomes"] and kinds[2]["id"].startswith("k-")
    # A list with items can't be dropped.
    resp = teacher.post("/api/curriculum/lists", {"kinds": [{"id": "skills", "name": "Skills"}]})
    assert resp.status_code == 400 and "still has items" in resp.get_json()["message"]


def _lists(person):
    return person.get("/api/curriculum").get_json()["lists"]


def test_items_in_use_are_retired_or_merged_not_removed(admin):
    admin.get("/api/curriculum")
    admin.post("/api/curriculum/lists", {"items": [
        {"id": "s1", "kind": "skills", "name": "Close reading", "department": "English"},
        {"id": "s2", "kind": "skills", "name": "Close reading of texts", "department": "History"},
        {"id": "s3", "kind": "skills", "name": "Close reading", "department": ""}]})
    admin.post("/api/curriculum/courses/MATH-ALG1", {"units": [
        unit(checks={"skills": [{"id": "s1", "note": "Annotating."}, {"id": "s2", "note": "Sourcing documents."}]}),
        unit(id="u2", title="Unit 2", checks={"skills": [{"id": "s2", "note": "Annotating."}]})]})
    items = _lists(admin)["items"]
    # Renaming keeps units connected (same id).
    items[0]["name"] = "Close reading (English)"
    assert admin.post("/api/curriculum/lists", {"items": items}).status_code == 200
    # Removing an item a unit uses is refused.
    resp = admin.post("/api/curriculum/lists", {"items": [i for i in items if i["id"] != "s1"]})
    assert resp.status_code == 400 and "Retire it, or merge it" in resp.get_json()["message"]
    # Retiring is fine; the unit keeps it.
    items[0]["retired"] = True
    assert admin.post("/api/curriculum/lists", {"items": items}).status_code == 200
    assert next(i for i in _lists(admin)["items"] if i["id"] == "s1")["retired"] is True
    # Merge both into the school-wide one: checks move, sentences combine without repeats.
    resp = admin.post("/api/curriculum/lists/merge", {"keep": "s3", "merge": ["s1", "s2"]})
    assert resp.status_code == 200 and resp.get_json()["units"] == 2
    units = next(c for c in admin.get("/api/curriculum").get_json()["courses"] if c["key"] == "MATH-ALG1")["page"]["units"]
    assert units[0]["checks"]["skills"] == [{"id": "s3", "note": "Annotating. Sourcing documents."}]
    assert units[1]["checks"]["skills"] == [{"id": "s3", "note": "Annotating."}]
    assert [i["id"] for i in _lists(admin)["items"]] == ["s3"]
    assert admin.post("/api/curriculum/lists/merge", {"keep": "s3", "merge": ["s3"]}).status_code == 400


def test_each_year_keeps_its_own_lists(admin, cmap_app):
    store = cmap_app.extensions["request_store"]
    last = curriculum._last_year(year())
    store.put(curriculum.META, f"lists-{last}", {"items": [{"id": "s1", "kind": "skills", "name": "Argument", "department": ""}]})
    # This year starts from last year's lists...
    assert [i["name"] for i in _lists(admin)["items"]] == ["Argument"]
    # ...and changing them leaves last year's record alone.
    admin.post("/api/curriculum/lists", {"items": [{"id": "s1", "kind": "skills", "name": "Writing an argument"}]})
    assert [i["name"] for i in _lists(admin)["items"]] == ["Writing an argument"]
    old = admin.get(f"/api/curriculum?year={last}").get_json()["lists"]
    assert [i["name"] for i in old["items"]] == ["Argument"]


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
    admin.post("/api/curriculum/lists", {"items": [{"id": "s1", "kind": "skills", "name": "Reasoning"},
                                                   {"id": "t1", "kind": "themes", "name": "Community and Belonging"}]})
    admin.post("/api/curriculum/courses/MATH-ALG1", {"description": "Algebra <b>one</b>.", "units": [unit(checks={
        "skills": [{"id": "s1", "note": "Students reason."}], "themes": [{"id": "t1", "note": "Group work norms"}]})]})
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


def test_rules_on_real_titles():
    from insights.analytics import assignment_kind
    from insights.config import SchoolSettings

    # Titles like these are in a real school's Canvas this year.
    assert summative_type("Projectiles & Inertia Quest") == "test"  # not a "project"
    assert summative_type("Proyecto: Altar") == "project"
    assert summative_type("Examen oral: Mi lugar favorito") == "oral"
    assert summative_type("Prueba: Ser y estar") == "test"
    s = SchoolSettings()
    assert assignment_kind("(R) Upcoming Summative Work", "Recordatorios", s) is None  # a reminder
    assert assignment_kind("(R) Upcoming work", "Summative Assignments (S)", s) == "S"  # the group still counts
    courses = [
        {"key": "E300", "summatives": [{"name": "From Close Reading to Thesis Statement - Complete the Worksheet"}]},
        {"key": "E400", "summatives": [{"name": "Unit 1, \"From Close Reading to Thesis Statement\" Worksheet"}]},
        {"key": "M100", "summatives": [{"name": "Chapter 1 Test"}, {"name": "Patriots & Loyalists - Game Portfolio"}]},
        {"key": "M101", "summatives": [{"name": "Chapter 1 Test"}, {"name": "Norwich - Game Portfolio"}]},
    ]
    assert [r["keys"] for r in repeats(courses)] == [["E300", "E400"]]


# --- Courses from earlier years -----------------------------------------------------


def old_course(fake, cid=777, code="SCI-GEO", name="Geology"):
    """A copy of Algebra 1 that ran two school years ago."""
    import copy
    from datetime import datetime, timedelta, timezone

    d = copy.deepcopy(fake.courses[next(iter(fake.courses))])
    d["course"] = {**d["course"], "id": cid, "name": name, "course_code": code}
    then = datetime.now(timezone.utc) - timedelta(days=760)
    d["term"] = {"name": "Old year", "start_at": then.isoformat(), "end_at": (then + timedelta(days=280)).isoformat()}
    fake.courses[cid] = d
    return d


def test_semester_courses_that_ended_stay_on_the_map(admin, fake):
    from datetime import datetime, timedelta, timezone

    key = next(iter(fake.courses))
    start = datetime.fromisoformat(fake.courses[key]["term"]["start_at"])
    fake.courses[key]["term"] = {"name": "Fall", "start_at": start.isoformat(),
                                 "end_at": (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()}
    data = admin.get("/api/curriculum").get_json()
    assert {c["key"] for c in data["courses"]} == {"MATH-ALG1", "SCI-CHEM"}


def test_courses_from_earlier_years_can_join_this_years_map(admin, teacher, fake):
    old_course(fake)
    admin.get("/api/curriculum")
    found = admin.get("/api/curriculum/earlier?q=geo").get_json()["courses"]
    assert [c["id"] for c in found] == [777] and found[0]["year"] < year() and not found[0]["added"]
    # This year's courses aren't offered: they're on the map already.
    assert all(c["id"] != next(iter(fake.courses)) for c in admin.get("/api/curriculum/earlier").get_json()["courses"])
    out = admin.post("/api/curriculum/earlier", {"canvas_id": 777, "q": "geo"}).get_json()
    assert out["key"] == "SCI-GEO" and out["summatives"] > 0
    data = admin.get("/api/curriculum").get_json()
    geo = next(c for c in data["courses"] if c["key"] == "SCI-GEO")
    assert geo["earlier"] and geo["summatives"]
    assert admin.get("/api/curriculum/earlier?q=geo").get_json()["courses"][0]["added"]
    # Its Canvas teacher can write its page this year.
    t = teacher.get("/api/curriculum").get_json()
    assert next(c for c in t["courses"] if c["key"] == "SCI-GEO")["can_edit"]
    assert teacher.post(f"/api/curriculum/courses/SCI-GEO", {"description": "Rocks.", "units": []}).status_code == 200
    # Taking it off.
    assert admin.post("/api/curriculum/earlier/remove", {"canvas_id": 777}).status_code == 200
    data = admin.get("/api/curriculum").get_json()
    geo = next((c for c in data["courses"] if c["key"] == "SCI-GEO"), None)
    assert geo is None or not geo["summatives"]  # its written page stays


def test_students_cannot_add_earlier_courses(student, fake):
    old_course(fake)
    assert student.get("/api/curriculum/earlier").status_code == 403
    assert student.post("/api/curriculum/earlier", {"canvas_id": 777}).status_code == 403


def test_earlier_years_of_the_same_course_code(admin, teacher, fake):
    old_course(fake, cid=778, code="MATH-ALG1", name="Algebra 1")
    admin.get("/api/curriculum")
    d = admin.get("/api/curriculum/courses/MATH-ALG1").get_json()
    assert d["earlier_years"] == [] and not d["earlier_read_at"]
    out = admin.post("/api/curriculum/courses/MATH-ALG1/earlier-years", {}).get_json()
    assert out["courses"] == 1
    older = out["earlier_years"]
    assert [e["canvas_id"] for e in older] == [778] and older[0]["year"] < year() and older[0]["summatives"]
    assert older[0]["teachers"] == ["Taylor Teacher"]
    # Its summatives can be a unit's examples this year.
    sid = older[0]["summatives"][0]["id"]
    assert teacher.post("/api/curriculum/courses/MATH-ALG1", {"description": "x", "units": [unit(examples=[sid])]}).status_code == 200
    d = teacher.get("/api/curriculum/courses/MATH-ALG1").get_json()
    assert d["earlier_read_at"] and d["earlier_years"][0]["canvas_id"] == 778
    # It isn't a course on this year's map.
    assert all(c["canvas_ids"] != [778] for c in admin.get("/api/curriculum").get_json()["courses"])
    # Leads can read every course's earlier years at once; teachers can't.
    assert teacher.post("/api/curriculum/earlier-years", {}).status_code == 403
    assert admin.post("/api/curriculum/earlier-years", {}).get_json()["courses"] == 1


def test_units_can_start_from_canvas_modules(teacher, student, fake):
    data = teacher.get("/api/curriculum").get_json()
    alg = next(c for c in data["courses"] if c["key"] == "MATH-ALG1")
    s1, s2 = alg["summatives"][0], alg["summatives"][1]
    cid = alg["canvas_ids"][0]
    fake.courses[cid]["modules"] = [
        {"id": 11, "name": "Week 1", "position": 1, "items": []},
        {"id": 12, "name": "Unit 1: Linear equations", "position": 2, "items": [
            {"type": "Assignment", "content_id": s1["id"], "title": "anything"},
            {"type": "Quiz", "content_id": 999, "title": "(S) " + s2["name"]},
            {"type": "Page", "title": "Notes"}]},
    ]
    out = teacher.get("/api/curriculum/courses/MATH-ALG1/modules").get_json()
    mods = out["sources"][0]["modules"]
    assert [m["name"] for m in mods] == ["Week 1", "Unit 1: Linear equations"]
    assert [m["unit_like"] for m in mods] == [False, True]
    assert mods[1]["summatives"] == [s1["id"], s2["id"]] and mods[1]["items"] == 3
    assert student.get("/api/curriculum/courses/MATH-ALG1/modules").status_code in (401, 403)


def test_curriculum_leads_review_pages(cmap_app, fake):
    teacher = Person(cmap_app, fake, TEACHER_ID, INSTRUCTOR_ROLE, "taylor@school.test", "Taylor Teacher")
    lead = Person(cmap_app, fake, TEACHER_ID, ADMIN_ROLE, "head@school.test", "Avery Admin")
    teacher.get("/api/curriculum")
    lead.get("/api/curriculum")
    page = {"description": "Algebra.", "units": [unit()], "status": "draft", "types": {}}
    assert teacher.post("/api/curriculum/courses/MATH-ALG1", page).status_code == 200
    review = "/api/curriculum/courses/MATH-ALG1/review"
    # Not ready yet, and teachers don't review.
    assert lead.post(review, {"action": "reviewed"}).status_code == 409
    teacher.post("/api/curriculum/courses/MATH-ALG1", {**page, "status": "ready"})
    assert teacher.post(review, {"action": "reviewed"}).status_code == 403
    assert lead.get("/api/home").get_json()["items"][0]["title"] == "1 course page to review"
    out = lead.post(review, {"action": "reviewed"}).get_json()
    assert out["page"]["status"] == "reviewed" and out["page"]["reviewed_by"] == "Avery Admin"
    assert not [i for i in lead.get("/api/home").get_json()["items"] if i["area"] == "curriculum"]
    # Saving with no changes keeps the review; a change sends it back for review.
    assert teacher.post("/api/curriculum/courses/MATH-ALG1", {**page, "status": "reviewed"}).get_json()["page"]["status"] == "reviewed"
    changed = teacher.post("/api/curriculum/courses/MATH-ALG1", {**page, "description": "Algebra 1.", "status": "reviewed"}).get_json()["page"]
    assert changed["status"] == "ready" and changed["reviewed_by"] == ""
    # Sending back needs a reason, which the teacher sees as a comment.
    assert lead.post(review, {"action": "send_back"}).status_code == 400
    out = lead.post(review, {"action": "send_back", "comment": "Add the unit on inequalities."}).get_json()
    assert out["page"]["status"] == "draft" and out["comments"][-1]["text"] == "Add the unit on inequalities."
    history = teacher.get("/api/curriculum/courses/MATH-ALG1").get_json()["history"]
    assert [h["what"] for h in history[:4]] == ["Sent back to the teacher", "Edited after review, so it's back to ready for review",
                                                 "Edited", "Marked reviewed"]


def test_course_guide_pathways_branch():
    def c(code, name):
        return {"key": code or name, "code": code, "name": name, "department": "Math"}

    courses = [c("M100", "Geometry"), c("M101", "Algebra 1"), c("M200", "Algebra 2"), c("M300", "Precalculus"),
               c("M400", "Calculus"), c("M401", "Statistics"), c("M500", "Multivariable Calculus"), c("", "Math Lab")]
    by_number = curriculum.pathways(courses, ["Math"])["Math"]
    assert [[x["name"] for x in s] for s in by_number["steps"]] == [
        ["Geometry", "Algebra 1"], ["Algebra 2"], ["Precalculus"], ["Calculus", "Statistics"], ["Multivariable Calculus"]]
    assert by_number["steps"][1][0]["after"] == ["Geometry", "Algebra 1"] and by_number["loose"] == ["Math Lab"]
    # The planner's "Comes after" wins: Statistics after Algebra 2, Multivariable only after Calculus.
    set_after = curriculum.pathways(courses, ["Math"], {"M401": ["M200"], "M500": ["m400"]})["Math"]
    steps = [[(x["name"], tuple(x["after"])) for x in s] for s in set_after["steps"]]
    assert ("Statistics", ("Algebra 2",)) in steps[2] and steps[4] == [("Multivariable Calculus", ("Calculus",))]


def test_review_record_keeps_every_review_across_years(cmap_app, fake):
    teacher = Person(cmap_app, fake, TEACHER_ID, INSTRUCTOR_ROLE, "taylor@school.test", "Taylor Teacher")
    lead = Person(cmap_app, fake, TEACHER_ID, ADMIN_ROLE, "head@school.test", "Avery Admin")
    teacher.get("/api/curriculum")
    lead.get("/api/curriculum")
    page = {"description": "Algebra.", "units": [unit()], "status": "ready", "types": {}}
    teacher.post("/api/curriculum/courses/MATH-ALG1", page)
    review = "/api/curriculum/courses/MATH-ALG1/review"
    lead.post(review, {"action": "send_back", "comment": "Add inequalities."})
    teacher.post("/api/curriculum/courses/MATH-ALG1", {**page, "description": "Algebra 1."})
    lead.post(review, {"action": "reviewed"})
    teacher.post("/api/curriculum/courses/MATH-ALG1", {**page, "description": "Algebra 1, revised.", "status": "reviewed"})
    # A page from an earlier year, reviewed before the record was kept: read from its history.
    with cmap_app.app_context():
        from insights.curriculum import PAGES, _store
        _store().put(PAGES, "2024-25_MATH-ALG1", {"kind": "page", "key": "MATH-ALG1", "year": "2024-25", "name": "Algebra 1",
                                                 "code": "MATH-ALG1", "status": "reviewed",
                                                 "history": [{"at": "2025-03-01T18:00:00Z", "by": "Tim Morris", "what": "Marked reviewed"}]})
    assert teacher.get("/api/curriculum/reviews").status_code == 403
    rec = lead.get("/api/curriculum/reviews").get_json()
    assert rec["years"][-1] == "2024-25" and len(rec["years"]) == 2
    c = next(c for c in rec["courses"] if c["key"] == "MATH-ALG1")
    now = c["years"][rec["years"][0]]["reviews"]
    assert [r["outcome"] for r in now] == ["sent_back", "reviewed", "changed"] and now[0]["note"] == "Add inequalities."
    assert c["years"]["2024-25"]["reviews"][0]["by"] == "Tim Morris"
    assert c["last"]["by"] == "Avery Admin"
    detail = teacher.get("/api/curriculum/courses/MATH-ALG1").get_json()
    assert [r["outcome"] for r in detail["review_record"]][:1] == ["changed"] and detail["review_record"][-1]["year"] == "2024-25"
    doc = lead.get("/api/curriculum/export/reviews").get_data(as_text=True)
    assert "Course review record" in doc and "Tim Morris" in doc and "Add inequalities." in doc and "Mar 1, 2025" in doc


# --- Catalog descriptions -------------------------------------------------------


def test_reading_catalog_rows():
    from insights.curriculum import read_catalog

    courses = [{"key": "MATH-ALG1", "code": "MATH-ALG1", "name": "Algebra 1"},
               {"key": "SCI-CHEM", "code": "SCI-CHEM", "name": "Chemistry"}]
    found, missed = read_catalog("MATH-ALG1\tA description of linear functions and more.\n", courses)
    assert found == {"MATH-ALG1": "A description of linear functions and more."}  # not taken for a header row
    found, missed = read_catalog("MATH-ALG1\tLinear functions and more.\nchemistry\tAtoms, bonds.\nART9\tDrawing.", courses)
    assert found == {"MATH-ALG1": "Linear functions and more.", "SCI-CHEM": "Atoms, bonds."} and missed == ["ART9"]
    csv_text = 'Course Name,Code,Description\nChemistry,,"Atoms, bonds, and\nreactions."\nAlgebra 1,MATH-ALG1,Lines.\n'
    found, missed = read_catalog(csv_text, courses)
    assert found == {"SCI-CHEM": "Atoms, bonds, and\nreactions.", "MATH-ALG1": "Lines."} and missed == []


def test_leads_paste_catalog_descriptions_that_start_course_pages(teacher, admin):
    assert teacher.get("/api/curriculum").status_code == 200  # loads the teacher's courses
    assert teacher.post("/api/curriculum/catalog", {"text": "MATH-ALG1\tX"}).status_code == 403
    resp = admin.post("/api/curriculum/catalog", {"text": "Code\tDescription\nMATH-ALG1\tAlgebra 1 studies functions.\nNOPE\tGone."})
    assert resp.status_code == 200, resp.data
    assert resp.get_json()["matched"] == 1 and resp.get_json()["missed"] == ["NOPE"]
    alg = next(c for c in teacher.get("/api/curriculum").get_json()["courses"] if c["key"] == "MATH-ALG1")
    assert alg["catalog"] == "Algebra 1 studies functions." and alg["page"]["description"] == ""
    doc = admin.get(f"/api/curriculum/export/guide?year={year()}")
    assert doc.status_code == 200 and "Algebra 1 studies functions." in doc.get_data(as_text=True)
    assert admin.post("/api/curriculum/catalog", {"clear": True}).get_json()["count"] == 0
    alg = next(c for c in teacher.get("/api/curriculum").get_json()["courses"] if c["key"] == "MATH-ALG1")
    assert alg["catalog"] == ""
