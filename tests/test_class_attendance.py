"""Class attendance: absences and tardies per class from a Blackbaud advanced
list, with lines per term (or class) that flag students to their advisors."""

from datetime import date, timedelta

from insights import class_attendance as ca

from .test_blackbaud import admin, bbapp, connect  # noqa: F401
from .test_curriculum import INSTRUCTOR_ROLE
from .test_desk import Person
from .test_records import course, plan_student
from .fake_canvas import TEACHER_ID

ANA, BEN = 3001, 3002


def test_columns_and_attendance_types_are_found_by_their_names():
    found = ca.detect(["Student Email", "Teacher Email", "First Name", "Last Name", "Group Name", "Calendar Date",
                       "Excuse Type", "Excuse Category", "Term", "Date Created"])
    assert found["email"] == "Student Email" and found["teacher"] == "Teacher Email"
    assert found["course"] == "Group Name" and found["date"] == "Calendar Date" and found["kind"] == "Excuse Type"
    assert found["category"] == "Excuse Category" and found["term"] == "Term"
    assert [ca.guess_kind(k) for k in ("Unexcused", "Excused - Illness", "Tardy", "Field Trip", "Absent", "Present")] == [
        "absent", "excused", "tardy", "ignore", "absent", "ignore"]
    assert ca.full_year("Full Year") and not ca.full_year("Fall")


def _days(app, n):
    with app.test_request_context():
        from insights.planner import year_of
        from insights.settings_store import school

        today = ca._today()
        start = date(year_of(today), school().year_start_month, 1)
    out = [today - timedelta(days=i + 1) for i in range(n)]
    if out[-1] < start:  # early in the year: count forward from its first day instead
        out = [start + timedelta(days=i) for i in range(n)]
    return [str(d) for d in out], str(start - timedelta(days=30))


def setup_school(app, admin):
    assert connect(app, admin).status_code == 200
    now = (str(date.today() - timedelta(days=90)), str(date.today() + timedelta(days=120)))
    y = date.today().year + 2
    plan_student(app, ANA, "Ana Aspen", "ana@school.test", [{**course(1, "SCI2", "Chemistry", *now), "completed": False}], y)
    plan_student(app, BEN, "Ben Birch", "ben@school.test", [{**course(2, "SPA2", "Spanish 2", *now), "completed": False}], y)
    days, last_year = _days(app, 6)
    row = lambda who, cls, d, kind, term, **kw: {"Student Email": who, "Group Name": cls, "Calendar Date": d,  # noqa: E731
                                                  "Attendance Type": kind, "Term": term, "Teacher Email": kw.get("t", "")}
    rows = [row("ana@school.test", "Chemistry - 1", days[i], "Unexcused", "Fall", t="t@school.test") for i in range(3)]
    rows += [row("ana@school.test", "Chemistry - 1", days[0], "Unexcused", "Fall", t="t@school.test")]  # the same row twice
    rows += [row("ana@school.test", "Chemistry - 1", days[3 + i], "Excused - Illness", "Fall") for i in range(2)]
    rows += [row("ana@school.test", "Chemistry - 1", days[i], "Tardy", "Fall") for i in range(3)]
    rows += [row("ana@school.test", "Chemistry - 1", days[5], "Field Trip", "Fall"),
             row("ana@school.test", "Chemistry - 1", last_year, "Unexcused", "Fall")]  # last school year
    rows += [row("ben@school.test", "Spanish 2 - 3", days[i], "Unexcused", "Full Year") for i in range(5)]
    rows += [row("nobody@school.test", "Art - 1", days[0], "Unexcused", "Fall")]
    app.extensions["sky"].lists = {601: {"name": "Class attendance", "rows": rows}}


def test_lines_flag_advisors_and_only_counts_are_kept(bbapp, fake, admin):
    setup_school(bbapp, admin)
    teacher = Person(bbapp, fake, TEACHER_ID, INSTRUCTOR_ROLE, "t@school.test", "Taylor Teacher")
    assert teacher.get("/api/class-attendance").status_code == 403  # not set up, and no advisees

    cols = admin.get("/api/class-attendance/lists/601/columns").get_json()
    assert cols["found"]["course"] == "Group Name"
    assert {k["value"]: k["guess"] for k in cols["kinds"]}["Field Trip"] == "ignore"
    assert admin.post("/api/class-attendance/config", {"list": {"list_id": 601, "name": "Class attendance"}}).status_code == 200
    out = admin.post("/api/class-attendance/read").get_json()
    assert out["students"] == 2 and out["unmatched"] == 1 and out["new"] == 2

    store = bbapp.extensions["request_store"]
    ana = store.get(ca.COLL, str(ANA))
    chem = ana["classes"][0]
    # 3 unexcused (the repeated row once, last year's left out), 2 excused, 3 tardies = 1 more: 6 reaches the alert line.
    assert (chem["absent"], chem["excused"], chem["tardy"], chem["count"], chem["level"]) == (3, 2, 3, 6, "alert")
    assert set(chem) == {"course", "term", "absent", "excused", "tardy", "recent", "last", "teachers", "count", "watch",
                         "alert", "level", "key"}  # counts, never the days or their types
    assert store.get(ca.COLL, str(BEN))["level"] == "watch"

    # A full-year term gets its own lines; what's kept is counted again without Blackbaud.
    calls = len(bbapp.extensions["sky"].calls) if hasattr(bbapp.extensions["sky"], "calls") else None
    admin.post("/api/class-attendance/config", {"terms": {"Full Year": {"watch": 8, "alert": 12}}})
    assert store.get(ca.COLL, str(BEN))["level"] == ""
    if calls is not None:
        assert len(bbapp.extensions["sky"].calls) == calls
    assert admin.post("/api/class-attendance/config", {"terms": {"Fall": {"watch": 9, "alert": 3}}}).status_code == 400

    # Ana's advisor sees her, on the page, on Home, on her profile, and in the summary email.
    store.put("planner_meta", "advisees", {"map": {str(ANA): [{"id": TEACHER_ID, "name": "Taylor Teacher"}]}})
    page = teacher.get("/api/class-attendance").get_json()
    assert [s["name"] for s in page["students"]] == ["Ana Aspen"] and not page["manage"]
    assert teacher.post("/api/class-attendance/config", {"rule": {"watch": 1, "alert": 2}}).status_code == 403
    items = teacher.get("/api/home").get_json()["items"]
    assert any(i["area"] == "attendance" and "Ana Aspen" in i["title"] for i in items)
    prof = teacher.get(f"/api/students/{ANA}").get_json()
    sec = next(s for s in prof["sections"] if s["key"] == "attendance")
    assert "alert line" in sec["rows"][0]["state"] and "2 excused" in sec["rows"][0]["detail"]
    from insights import jobs

    with bbapp.app_context():
        todo = jobs.waiting_by_teacher(store, date.today())
    assert any(i["area"] == "attendance" and "Chemistry" in i["line"] for i in todo[TEACHER_ID])

    # Reading again finds nothing new, and keeps when the line was first reached.
    first = store.get(ca.COLL, str(ANA))["flags"]
    store.update(*ca.CONFIG, lambda d: {**d, "last_read": {**d["last_read"], "at": "2020-01-01T00:00:00Z"}})
    again = admin.post("/api/class-attendance/refresh").get_json()
    assert again["read"] and again["new"] == 0
    assert store.get(ca.COLL, str(ANA))["flags"] == first
    # Fresh reads aren't repeated on every visit.
    assert admin.post("/api/class-attendance/refresh").get_json()["read"] is False


def test_people_named_for_alerts_see_everyone(bbapp, fake, admin):
    setup_school(bbapp, admin)
    admin.post("/api/class-attendance/config", {"list": {"list_id": 601}})
    admin.post("/api/class-attendance/read")
    store = bbapp.extensions["request_store"]
    with bbapp.test_request_context():
        from insights import settings_store as ss

        doc = store.get(ss.COLLECTION, ss.DOC) or {}
        editors = doc.get("editors") or {}
        editors["attendance"] = [{"id": TEACHER_ID, "name": "Taylor Teacher"}]
        store.put(ss.COLLECTION, ss.DOC, {**doc, "editors": editors})
    bbapp.extensions.get("settings_cache", {}).update(doc=None)
    dean = Person(bbapp, fake, TEACHER_ID, INSTRUCTOR_ROLE, "t@school.test", "Taylor Teacher")
    page = dean.get("/api/class-attendance").get_json()
    assert page["manage"] and {s["name"] for s in page["students"]} == {"Ana Aspen", "Ben Birch"}
    items = dean.get("/api/home").get_json()["items"]
    assert any(i["area"] == "attendance" and "2 students" in i["title"] for i in items)
