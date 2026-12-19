"""Academic records: grades from Blackbaud advanced lists for the graduation
audit and academic standing (never stored), and next year's course requests."""

from datetime import date, timedelta

from insights import records

from .test_blackbaud import admin, bbapp, connect  # noqa: F401
from .test_curriculum import INSTRUCTOR_ROLE
from .test_desk import Person
from .fake_canvas import TEACHER_ID


def plan_student(app, sid, name, email, history, class_of):
    from insights.planner import STUDENTS

    app.extensions["request_store"].put(STUDENTS, str(sid), {
        "student_id": sid, "name": name, "email": email, "class_of": class_of, "plans": {}, "records": [],
        "overrides": {}, "notes": [], "log": [], "history": history, "fetched_at": "2026-12-01T00:00:00Z"})


def course(cid, code, name, start, end):
    return {"course_id": cid, "code": code, "name": name, "term": "Full year", "start": start, "end": end, "completed": True}


def test_columns_are_found_by_their_names():
    found = records.detect(["Student Email", "First Name", "Last Name", "Course Code", "Course Title", "Final Grade",
                            "Grade Level", "Credits Earned", "Term", "School Year"])
    assert found["grade"] == "Final Grade" and found["email"] == "Student Email" and found["credits"] == "Credits Earned"
    assert records.detect(["Grade", "Grade Level"], {"grade": "Grade"})["grade"] == "Grade"


def test_standing_follows_the_schools_rules():
    cols = {"name": "Name", "course": "Course", "grade": "Grade"}
    rows = [{"Name": "Ana", "Course": c, "Grade": g} for c, g in (("Eng", "A"), ("Math", "A-"), ("Sci", "A"))]
    rows += [{"Name": "Ben", "Course": c, "Grade": g} for c, g in (("Eng", "B+"), ("Math", "A-"), ("Sci", "B"))]
    rows += [{"Name": "Cam", "Course": c, "Grade": g} for c, g in (("Eng", "F"), ("Math", "C"), ("Sci", "B"))]
    rows += [{"Name": "Dee", "Course": c, "Grade": g} for c, g in (("Eng", "C-"), ("Math", "B"), ("Sci", "B"))]
    out = records.standing(rows, cols, records.DEFAULTS["standing"], {"F", "NC"})
    names = {k: [r["name"] for r in v] for k, v in out["lists"].items()}
    assert names == {"high_honors": ["Ana"], "honors": [], "probation": ["Cam"], "watch": ["Dee"]}
    assert "Failing Eng" in out["lists"]["probation"][0]["why"]


def test_audit_counts_blackbauds_grades_and_keeps_none(bbapp, fake, admin):
    assert connect(bbapp, admin).status_code == 200
    y = date.today().year
    old = (str(date(y - 2, 9, 1)), str(date(y - 1, 6, 1)))
    now = (str(date.today() - timedelta(days=60)), str(date.today() + timedelta(days=120)))
    plan_student(bbapp, 2001, "Sam Senior", "sam@school.test", [
        course(1, "E100", "English 9", *old), course(2, "M100", "Algebra 1", *old),
        {**course(3, "E400", "English 12", *now), "completed": False}], y + 1 if date.today().month >= 7 else y)
    sky = bbapp.extensions["sky"]
    sky.lists = {501: {"name": "Transcripts", "rows": [
        {"E-Mail": "sam@school.test", "Course Code": "E100", "Course": "English 9", "Final Grade": "B", "Credits": "1"},
        {"E-Mail": "sam@school.test", "Course Code": "M100", "Course": "Algebra 1", "Final Grade": "F", "Credits": "0"},
        {"E-Mail": "sam@school.test", "Course Code": "SUM1", "Course": "Summer Chemistry", "Final Grade": "A", "Credits": "1"},
        {"E-Mail": "nobody@school.test", "Course Code": "E100", "Course": "English 9", "Final Grade": "A", "Credits": "1"}]}}
    lists = admin.get("/api/records/lists").get_json()["lists"]
    assert lists == [{"id": 501, "name": "Transcripts", "category": "Registrar", "type": "Advanced"}]
    cols = admin.get("/api/records/lists/501/columns").get_json()
    assert cols["found"]["grade"] == "Final Grade" and cols["found"]["email"] == "E-Mail"
    assert admin.post("/api/records/config", {"transcript": {"list_id": 501, "name": "Transcripts"}}).status_code == 200
    out = admin.post("/api/records/audit", {}).get_json()
    sam = next(s for s in out["students"] if s["id"] == 2001)
    assert any("Algebra 1: no credit in Blackbaud" in n for n in sam["notes"])
    assert any("Summer Chemistry" in n and "not in Canvas" in n for n in sam["notes"])
    assert out["unmatched"] == 1
    # Nothing about grades is stored: only when the audit ran, and by whom.
    store = bbapp.extensions["request_store"]
    kept = store.get("app_meta", "records")
    assert set(kept["last_audit"]) == {"at", "by", "students", "unmatched"}
    assert "Final Grade" not in str(store.get("planner_students", "2001"))


def test_course_request_window_shows_students_the_deadline(bbapp, fake, admin):
    closes = str(date.today() + timedelta(days=20))
    out = admin.post("/api/records/config", {"requests": {"year": "2027-30", "closes": closes, "note": "Talk to your advisor first."}})
    assert out.status_code == 400  # not a year like 2027-28
    y = date.today().year
    label = f"{y}-{str(y + 1)[-2:]}"
    assert admin.post("/api/records/config", {"requests": {"year": label, "closes": closes}}).status_code == 200
    with bbapp.test_request_context():
        assert records.window()["closes"] == closes
    now = (str(date.today() - timedelta(days=60)), str(date.today() + timedelta(days=120)))
    plan_student(bbapp, 2002, "Ria Junior", "ria@school.test", [{**course(4, "E300", "English 11", *now), "completed": False}], y + 2)
    st = admin.get("/api/records/requests").get_json()
    assert st["open"] and st["counts"].get("none", 0) >= 1
    csv = admin.get("/api/records/requests.csv")
    assert csv.status_code == 200 and b"Ria Junior" in csv.data
    assert admin.post("/api/records/config", {"requests": {"year": label, "opens": closes, "closes": str(date.today())}}).status_code == 400


def test_only_records_people_see_it(bbapp, fake):
    teacher = Person(bbapp, fake, TEACHER_ID, INSTRUCTOR_ROLE, "t@school.test", "Taylor Teacher")
    assert teacher.get("/api/records").status_code == 403
