"""The Scheduler page: setup, students and requests, builds, and exports."""

import csv
import io

from insights import scheduler

from .test_curriculum import INSTRUCTOR_ROLE
from .test_desk import DEVON, STUDENT_ROLE, Person
from .test_recovery_counseling import admin, name_people, rapp  # noqa: F401

DEAN = 2003


def year(app):
    with app.test_request_context():
        return scheduler.next_year()


def setup_school(p, y):
    """Two blocks a day, two teachers, three courses."""
    r = p.post("/api/scheduler/setup", {"year": y, "changes": {
        "blocks": [{"id": "1", "name": "Block 1", "day": "A"}, {"id": "2", "name": "Block 2", "day": "A"},
                   {"id": "3", "name": "Block 3", "day": "B"}],
        "rooms": [{"name": "101", "capacity": 20}, {"id": "lab", "name": "Lab", "capacity": 16, "features": ["lab"]},
                  {"id": "commons", "name": "Commons", "capacity": 50}],
        "teachers": [{"id": "ana", "name": "Ana Ruiz", "host_id": "F1"}, {"id": "ben", "name": "Ben Ode", "unavailable": ["3"]},
                     {"id": "cy", "name": "Cy Park", "max_sections": 0}],
        "courses": [{"id": "eng", "code": "ENG10", "name": "English 10", "sections": 2, "capacity": 12, "teachers": ["ana"]},
                    {"id": "chem", "code": "CHEM", "bb_code": "SCI-CHEM", "name": "Chemistry", "teachers": [{"id": "ben"}],
                     "needs": ["lab"], "prefer_blocks": ["1"]},
                    {"id": "art", "code": "ART", "name": "Art", "term": "S1", "teachers": ["ben"]}],
        "rules": [{"kind": "different_block", "courses": ["chem", "art"]}],
        "duties": [{"name": "Study hall", "per_block": 1, "staff": ["cy"], "room": "commons"}],
    }})
    assert r.status_code == 200, r.get_json()
    return r.get_json()


def test_only_schedulers_and_admins_get_in(rapp, fake, admin):  # noqa: F811
    teacher = Person(rapp, fake, DEAN, INSTRUCTOR_ROLE, "dean@school.test", "Dana Dean")
    student = Person(rapp, fake, DEVON, STUDENT_ROLE, "devon@school.test", "Devon Dogwood")
    for p in (teacher, student):
        assert p.get("/api/scheduler").status_code == 403
        assert p.get("/scheduler").status_code == 403
        assert p.post("/api/scheduler/build", {}).status_code == 403
    assert "Scheduler" not in teacher.get("/home").get_data(as_text=True)
    assert admin.get("/api/scheduler").status_code == 200
    name_people(rapp, admin, "scheduler", [{"id": DEAN, "name": "Dana Dean"}])
    d = teacher.get("/api/scheduler").get_json()
    assert d["year"] == year(rapp) and d["setup"]["blocks"][0]["name"] == "Block 1" and not d["setup"]["exists"]
    assert 'href="/scheduler"' in teacher.get("/home").get_data(as_text=True)
    assert teacher.get("/scheduler").status_code == 200
    # Switched off, it's off for everyone.
    admin.post("/api/settings/admins", {"values": {"features_off": ["scheduler"]}})
    from insights import settings_store

    with rapp.app_context():
        settings_store.forget()
    assert teacher.get("/api/scheduler").status_code == 404


def test_setup_is_checked_and_tidied(rapp, fake, admin):  # noqa: F811
    y = year(rapp)
    d = setup_school(admin, y)
    s = d["setup"]
    assert [c["id"] for c in s["courses"]] == ["eng", "chem", "art"]
    assert s["courses"][1]["teachers"] == [{"id": "ben", "max": 20}] and s["rooms"][0]["id"] == "r-101"
    assert s["duties"][0]["room"] == "commons" and s["rules"][0]["courses"] == ["chem", "art"]
    # Something not right is refused, with the reason.
    r = admin.post("/api/scheduler/setup", {"year": y, "changes": {"blocks": []}})
    assert r.status_code == 400
    r = admin.post("/api/scheduler/setup", {"year": y, "changes": {"teachers": [{"id": "a", "name": "A"}, {"id": "a", "name": "B"}]}})
    assert r.status_code == 400 and "same ID" in r.get_json()["message"]
    assert admin.post("/api/scheduler/setup", {"year": "next", "changes": {"blocks": []}}).status_code == 400
    # Removing a teacher takes them off their courses and supervision.
    teachers = [t for t in s["teachers"] if t["id"] != "cy"]
    s = admin.post("/api/scheduler/setup", {"year": y, "changes": {"teachers": teachers}}).get_json()["setup"]
    assert s["duties"][0]["staff"] == []
    # What still stops a build is listed.
    texts = [i["text"] for i in admin.get(f"/api/scheduler?year={y}").get_json()["issues"]]
    assert any("Add students" in t for t in texts)


def test_students_from_plans_files_and_by_hand(rapp, fake, admin):  # noqa: F811
    y = year(rapp)
    setup_school(admin, y)
    store = rapp.extensions["request_store"]
    store.put("planner_students", str(DEVON), {"student_id": DEVON, "name": "Devon Dogwood", "email": "devond28@school.test",
                                               "plans": {y: {"status": "approved", "courses": [
                                                   {"code": "ENG10", "name": "English 10", "subject": "english"},
                                                   {"code": "SCI-CHEM", "name": "Chemistry", "subject": "science"},
                                                   {"code": "ART", "name": "Art", "subject": "art"},
                                                   {"code": "GOA1", "name": "Online", "provider": "goa"},
                                                   {"code": "XX9", "name": "Not offered"}]}}})
    store.put("planner_students", "77", {"student_id": 77, "name": "Sky Draft", "email": "skyd29@school.test",
                                         "plans": {y: {"status": "draft", "courses": [{"code": "ENG10"}]}}})
    out = admin.post("/api/scheduler/students/from-plans", {"year": y}).get_json()
    assert "1 added" in out["message"] and "1 plan" in out["message"]
    assert out["unknown"] == [{"course": "XX9", "students": 1}]
    devon = out["students"][0]
    assert devon["name"] == "Devon Dogwood" and [q["course"] for q in devon["requests"]] == ["eng", "chem", "art"]
    # The academic core is required; art can give way if it must.
    assert [q["required"] for q in devon["requests"]] == [True, True, False]
    assert devon["source"] == "plan" and devon["canvas_id"] == DEVON
    assert devon["grade"] == 12 - (2028 - (int(y[:4]) + 1))

    # Incoming students from the information system, then their requests.
    people = "Host ID,First Name,Last Name,Grade Level,E-mail\n501,Ivy,Stone,9th,\n502,Oz,Reed,9,oz@x.test\n"
    out = admin.post("/api/scheduler/students/import", {"year": y, "csv": people, "incoming": True}).get_json()
    assert out["message"].startswith("2 added")
    ivy = next(s for s in out["students"] if s["host_id"] == "501")
    assert ivy["incoming"] and ivy["grade"] == 9 and ivy["first_name"] == "Ivy" and ivy["source"] == "import"
    reqs = ("Student ID,Course Code,Alternate,Priority\n501,ENG10,N,Required\n501,ART,N,Elective\n"
            "501,CHEM,Y,\n502,Nope,N,\n")
    out = admin.post("/api/scheduler/students/import", {"year": y, "csv": reqs}).get_json()
    ivy = next(s for s in out["students"] if s["host_id"] == "501")
    assert ivy["requests"] == [{"course": "eng", "required": True, "alternates": []},
                               {"course": "art", "required": False, "alternates": ["chem"]}]
    assert out["unknown"] == [{"course": "Nope", "students": 1}]
    bad = admin.post("/api/scheduler/students/import", {"year": y, "csv": "Course\nENG10\n"})
    assert bad.status_code == 400 and "student ID" in bad.get_json()["message"]

    # Grade templates fill in students with nothing yet.
    admin.post("/api/scheduler/setup", {"year": y, "changes": {"templates": [{"grade": 9, "requests": [{"course": "eng"}]}]}})
    out = admin.post("/api/scheduler/students/templates", {"year": y}).get_json()
    oz = next(s for s in out["students"] if s["host_id"] == "502")
    assert oz["requests"][0]["course"] == "eng" and "Gave 1 student" in out["message"]

    # By hand, and removed.
    out = admin.post("/api/scheduler/students", {"year": y, "student": {"name": "New Kid", "grade": 10,
                                                                        "requests": [{"course": "chem"}, {"course": "zzz"}]}}).get_json()
    kid = next(s for s in out["students"] if s["name"] == "New Kid")
    assert [q["course"] for q in kid["requests"]] == ["chem"]
    out = admin.post("/api/scheduler/students/delete", {"year": y, "ids": [kid["id"]]}).get_json()
    assert all(s["name"] != "New Kid" for s in out["students"])
    # A course removed from the setup leaves students' requests too.
    s = admin.get(f"/api/scheduler?year={y}").get_json()["setup"]
    out = admin.post("/api/scheduler/setup", {"year": y, "changes": {"courses": [c for c in s["courses"] if c["id"] != "art"]}}).get_json()
    ivy = next(s for s in out["students"] if s["host_id"] == "501")
    assert [q["course"] for q in ivy["requests"]] == ["eng"]


def rows(resp):
    assert resp.status_code == 200, resp.get_data(as_text=True)[:300]
    assert resp.mimetype == "text/csv"
    return list(csv.reader(io.StringIO(resp.get_data(as_text=True))))


def test_build_view_pin_and_export(rapp, fake, admin):  # noqa: F811
    y = year(rapp)
    setup_school(admin, y)
    for i in range(6):
        admin.post("/api/scheduler/students", {"year": y, "student": {
            "id": f"s{i}", "name": f"Stu {i} Dent", "first_name": f"Stu{i}", "last_name": "Dent", "host_id": str(900 + i),
            "grade": 10, "requests": [{"course": "eng"}, {"course": "chem"}, {"course": "art", "required": False}]}})
    out = admin.post("/api/scheduler/build", {"year": y, "name": "First try", "time_limit": 10}).get_json()
    run = out["run"]
    res = run["result"]
    assert res["status"] == "optimal", res
    assert res["stats"]["unmet"] == 0 and run["name"] == "First try" and out["runs"][0]["id"] == run["id"]
    secs = {s["course"]: s for s in res["sections"]}
    assert secs["chem"]["block"] == "1" and secs["chem"]["room"] == "lab"
    assert secs["chem"]["block"] != secs["art"]["block"]
    assert all(s["room"] != "commons" for s in res["sections"])
    assert admin.get(f"/api/scheduler/runs/{run['id']}").get_json()["result"]["stats"]["met"] == 18

    # Exports in the information system's columns.
    sections = rows(admin.get(f"/api/scheduler/runs/{run['id']}/export/sections.csv"))
    assert sections[0][:3] == ["section_identifier", "course_code", "course_title"]
    chem = next(r for r in sections if r[1] == "SCI-CHEM")
    assert chem[0] == "SCI-CHEM-1" and chem[6] == "Block 1" and chem[7] == "Ben Ode" and chem[8] == "Lab"
    enr = rows(admin.get(f"/api/scheduler/runs/{run['id']}/export/enrollments.csv"))
    assert enr[0] == ["host_id", "firstname", "lastname", "school_year_label", "term_name", "level_description", "section_identifier"]
    # A full-year course is a row a semester; a semester course one row.
    assert sum(1 for r in enr[1:] if r[0] == "900") == 2 * 2 + 1
    grid = rows(admin.get(f"/api/scheduler/runs/{run['id']}/export/grid.csv"))
    assert grid[0] == ["Teacher", "Block 1", "Block 2", "Block 3"] and any("Study hall" in c for r in grid for c in r)
    reqs = rows(admin.get(f"/api/scheduler/export/requests.csv?year={y}"))
    assert reqs[0][-3:] == ["alternate", "alternate_for", "priority"]
    assert ["900", "Stu0", "Dent", y, "Upper School", "ART", "N", "", "Elective"] in reqs

    # Columns are the school's to change; a fixed value goes in every row.
    admin.post("/api/scheduler/setup", {"year": y, "changes": {"export": {"school_year": "2027 - 2028", "columns": {
        "enrollments": [{"header": "Student", "field": "host_id"}, {"header": "Set", "field": "fixed", "value": "Main"},
                        {"header": "Bad", "field": "nope"}]}}}})
    enr = rows(admin.get(f"/api/scheduler/runs/{run['id']}/export/enrollments.csv"))
    assert enr[0] == ["Student", "Set"] and enr[1][1] == "Main"

    # Pinning keeps the sections where they are; choosing marks one build.
    out = admin.post(f"/api/scheduler/runs/{run['id']}/pin", {}).get_json()
    assert len(out["setup"]["pins"]) == len(res["sections"])
    out = admin.post(f"/api/scheduler/runs/{run['id']}/update", {"chosen": True, "name": "Keeper"}).get_json()
    assert out["run"]["chosen"] and out["run"]["name"] == "Keeper"
    run2 = admin.post("/api/scheduler/build", {"year": y, "time_limit": 10}).get_json()["run"]
    assert {(s["course"], s["block"]) for s in run2["result"]["sections"]} == {(s["course"], s["block"]) for s in res["sections"]}
    assert admin.post(f"/api/scheduler/runs/{run2['id']}/delete").status_code == 200
    assert admin.get(f"/api/scheduler/runs/{run2['id']}").status_code == 404

    # The pairs students asked for together.
    pairs = admin.get(f"/api/scheduler/conflicts?year={y}").get_json()["pairs"]
    assert pairs[0]["students"] == 6


def test_a_build_that_cannot_happen_says_why(rapp, fake, admin):  # noqa: F811
    y = year(rapp)
    setup_school(admin, y)
    assert admin.post("/api/scheduler/build", {"year": y}).status_code == 400  # no students yet
    admin.post("/api/scheduler/students", {"year": y, "student": {"name": "A B", "requests": [{"course": "eng"}]}})
    s = admin.get(f"/api/scheduler?year={y}").get_json()["setup"]
    courses = [{**c, "sections": 4} if c["id"] == "eng" else c for c in s["courses"]]
    admin.post("/api/scheduler/setup", {"year": y, "changes": {"courses": courses}})
    r = admin.post("/api/scheduler/build", {"year": y})
    assert r.status_code == 400 and "English 10" in r.get_json()["message"]


def test_start_from_insights_and_from_an_earlier_year(rapp, fake, admin):  # noqa: F811
    y = year(rapp)
    store = rapp.extensions["request_store"]
    with rapp.test_request_context():
        from insights.curriculum import current_year

        cy = current_year()
    for i, (code, name, term, teachers) in enumerate([("ENG10", "English 10", "2026-27", ["Ana Ruiz"]),
                                                      ("ENG10", "English 10", "2026-27", ["Ana Ruiz"]),
                                                      ("ART", "Art", "Fall 2026", ["Ben Ode"])]):
        store.put("cmap_evidence", f"e{i}", {"year": cy, "code": code, "name": name, "term": term, "teachers": teachers,
                                             "key": code, "canvas_id": i})
    store.put("planner_meta", "config", {"catalog": [{"code": "STAT", "name": "Statistics", "offered": True},
                                                     {"code": "OLD", "name": "Gone", "offered": False}]})
    out = admin.post("/api/scheduler/start", {"year": y, "from": "insights"}).get_json()
    cs = {c["code"]: c for c in out["setup"]["courses"]}
    assert set(cs) == {"ENG10", "ART", "STAT"}
    assert cs["ENG10"]["sections"] == 2 and cs["ART"]["term"] == "S1" and cs["STAT"]["teachers"] == []
    assert [t["name"] for t in out["setup"]["teachers"]] == ["Ana Ruiz", "Ben Ode"]
    assert any("Statistics: choose who can teach it" in i["text"] for i in out["issues"])
    nxt = f"{int(y[:4]) + 1}-{str(int(y[:4]) + 2)[-2:]}"
    out = admin.post("/api/scheduler/start", {"year": nxt, "from": "previous"}).get_json()
    assert out["year"] == nxt and len(out["setup"]["courses"]) == 3 and out["setup"]["export"]["school_year"] == nxt
    assert admin.post("/api/scheduler/start", {"year": y, "from": "previous"}).status_code == 404


def test_csv_reading():
    rows_, cols = scheduler.read_csv("\ufeffStudent ID;Last Name;First Name;Grade\n12;Ng;Al;Grade 10\n\n")
    assert cols == {"host_id": "Student ID", "last_name": "Last Name", "first_name": "First Name", "grade": "Grade"}
    assert rows_ == [{"host_id": "12", "last_name": "Ng", "first_name": "Al", "grade": "Grade 10"}]
    assert scheduler._grade("Grade 10") == 10 and scheduler._grade("Senior") == 12
    assert scheduler._safe("=SUM(A1)") == "'=SUM(A1)" and scheduler._safe("-3") == "-3"


def test_an_advisor_checks_a_plan_against_the_schedule(rapp, fake, admin):  # noqa: F811
    y = year(rapp)
    d = setup_school(admin, y)
    courses = d["setup"]["courses"] + [{"id": "phys", "code": "S300", "name": "Physics", "teachers": [{"id": "ana"}],
                                         "capacity": 10}]
    blocks = d["setup"]["blocks"] + [{"id": "4", "name": "Block 4", "day": "B"}]
    admin.post("/api/scheduler/setup", {"year": y, "changes": {"blocks": blocks, "courses": courses}})
    for i in range(4):
        admin.post("/api/scheduler/students", {"year": y, "student": {"id": f"s{i}", "name": f"S {i}", "requests": [
            {"course": "eng"}, {"course": "chem"}, {"course": "art"}, {"course": "phys"}]}})
    store = rapp.extensions["request_store"]
    store.put("planner_students", str(DEVON), {"student_id": DEVON, "name": "Devon Dogwood", "email": "devond28@school.test",
                                               "plans": {y: {"status": "draft", "courses": [
                                                   {"code": "ENG10", "name": "English 10", "subject": "english"},
                                                   {"code": "SCI-CHEM", "name": "Chemistry", "subject": "science"},
                                                   {"code": "ART", "name": "Art", "subject": "art"}, {"code": "XX9", "name": "Woodshop"}]}}})
    url = f"/api/planner/students/{DEVON}/fit?year={y}"
    assert admin.get(url).status_code == 404  # nothing built yet
    assert admin.get(f"/api/planner/students/{DEVON}").get_json()["fit_years"] == []
    run = admin.post("/api/scheduler/build", {"year": y, "time_limit": 10}).get_json()["run"]
    assert admin.get(f"/api/planner/students/{DEVON}").get_json()["fit_years"] == [y]

    f = admin.get(url).get_json()
    assert f["build"]["name"] == run["name"] and not f["fits"] and f["not_offered"] == ["Woodshop"]
    assert sorted(x["course"] for x in f["placed"]) == ["art", "chem", "eng"] and not f["unplaced"]
    assert all(x["seats_left"] > 0 for x in f["placed"])

    # Chemistry full: it can't be placed, and Physics (also science) is offered instead.
    def fill(doc):
        for sec in doc["result"]["sections"]:
            if sec["course"] == "chem":
                sec["size"] = sec["capacity"]
        return doc

    store.update("scheduler_runs", run["id"], fill)
    f = admin.get(url).get_json()
    miss = f["unplaced"][0]
    assert miss["course"] == "chem" and miss["core"] and "full" in miss["reason"]
    assert [o["course"] for o in miss["options"]] == ["phys"]

    # Students and teachers can't check; the student can't even see the years.
    student = Person(rapp, fake, DEVON, STUDENT_ROLE, "devond28@school.test", "Devon Dogwood")
    assert student.get(url).status_code == 403
    assert "fit_years" not in (student.get("/api/planner").get_json()["plan"] or {})


def test_ready_for_blackbaud_check(rapp, fake, admin):  # noqa: F811
    y = year(rapp)
    setup_school(admin, y)
    for i in range(4):
        admin.post("/api/scheduler/students", {"year": y, "student": {
            "id": f"s{i}", "name": f"Stu {i} Dent", "first_name": f"Stu{i}", "last_name": "Dent",
            "host_id": str(900 + i) if i else "", "grade": 10, "requests": [{"course": "eng"}, {"course": "chem"}]}})
    run = admin.post("/api/scheduler/build", {"year": y, "time_limit": 10}).get_json()["run"]
    out = admin.get(f"/api/scheduler/runs/{run['id']}/blackbaud-check").get_json()
    texts = [p["text"] for p in out["problems"]]
    # Stu 0 has no host ID: their enrollments can't import.
    no_id = next(p for p in out["problems"] if "student ID" in p["text"])
    assert no_id["level"] == "error" and no_id["items"] == ["Stu 0 Dent"]
    assert not any("doesn't have the columns" in t for t in texts)  # the default columns have what's needed…
    assert any("layout doesn't list" in t for t in texts)          # …and some it doesn't list
    assert out["checked_blackbaud"] is False                       # Blackbaud isn't set up here

    # A file laid out without Blackbaud's columns, a repeated identifier, and
    # a schedule set column with no schedule set are all caught.
    admin.post("/api/scheduler/setup", {"year": y, "changes": {"export": {"section_format": "{code}", "columns": {
        "sections": [{"header": "section_identifier", "field": "section_identifier"}, {"header": "schedule_set", "field": "schedule_set"}],
        "enrollments": [{"header": "Student", "field": "host_id"}]}}}})
    out = admin.get(f"/api/scheduler/runs/{run['id']}/blackbaud-check").get_json()
    texts = " ".join(p["text"] for p in out["problems"])
    assert "sections file doesn't have the columns" in texts and "enrollments file doesn't have the columns" in texts
    assert "schedule set is empty" in texts
    assert out["errors"] >= 4

    # The Blackbaud layout and a schedule set make the files right again.
    layouts = admin.get(f"/api/scheduler?year={y}").get_json()["bb_layouts"]
    cols = lambda name: [{"header": h, "field": f} for h, f in layouts[name]["columns"]]  # noqa: E731
    admin.post("/api/scheduler/setup", {"year": y, "changes": {"export": {"section_format": "{code}-{n}", "schedule_set": "Main",
        "columns": {"sections": cols("sections-blocks"), "enrollments": cols("enrollments-host")}}}})
    sections = rows(admin.get(f"/api/scheduler/runs/{run['id']}/export/sections.csv"))
    assert sections[0] == ["section_identifier", "school_year_label", "this_duration", "level_description", "course_code", "block", "schedule_set"]
    assert all(r[-1] == "Main" for r in sections[1:])
    out = admin.get(f"/api/scheduler/runs/{run['id']}/blackbaud-check").get_json()
    assert [p for p in out["problems"] if p["level"] == "error"] == [no_id]
