"""Looking ahead (sections and teachers from 4-year plans) and arrivals and
exits over the years."""

from datetime import date

from insights import ahead, planner

from .test_recovery_counseling import admin, rapp, teacher, today  # noqa: F401


def _student(sid, class_of, plans):
    return {"student_id": sid, "name": f"Student {sid}", "class_of": class_of, "email": f"s{sid}@school.test",
            "history": [{"course_id": 0, "completed": False}],
            "plans": {label: {"courses": [{"code": c, "name": c, "subject": "math", "credits": 1} for c in codes]}
                      for label, codes in plans.items()}}


def test_projection_counts_plans_and_estimates_the_rest(rapp, admin):  # noqa: F811
    t = today()
    ctx = rapp.test_request_context()
    ctx.push()
    this = planner.year_of(t)
    nxt = planner.year_label(this + 1)
    tenth = this + 4          # in grade 10 next year
    store = rapp.extensions["request_store"]
    # Four in next year's grade 10: three planned (two Geometry, one Algebra 2), one not yet.
    store.put(planner.STUDENTS, "1", _student(1, tenth, {nxt: ["GEO"]}))
    store.put(planner.STUDENTS, "2", _student(2, tenth, {nxt: ["GEO"]}))
    store.put(planner.STUDENTS, "3", _student(3, tenth, {nxt: ["ALG2"]}))
    store.put(planner.STUDENTS, "4", _student(4, tenth, {}))
    # Graduating this year: not in next year's counts.
    store.put(planner.STUDENTS, "5", _student(5, this + 1, {nxt: ["GEO"]}))
    # Left: not counted.
    store.put(planner.STUDENTS, "6", {**_student(6, tenth, {nxt: ["GEO"]}), "left_on": "2000-01-01"})
    store.put(*ahead.DOC, {"size": 2, "per_teacher": 2, "incoming": {}})
    with rapp.test_request_context():
        got = ahead.project(t)
    year = got["years"][0]
    assert year["label"] == nxt and year["enrolled"] == 4 and year["planned_students"] == 3
    assert year["unplanned"] == {"10": 1}
    geo = next(c for c in year["courses"] if c["code"] == "GEO")
    assert geo["planned"] == 2 and geo["estimate"] == 3 and geo["sections"] == 2 and not geo["from_scheduler"]
    alg = next(c for c in year["courses"] if c["code"] == "ALG2")
    assert alg["estimate"] == 1 and alg["sections"] == 1
    assert year["sections"] == 3 and year["teachers"] == 1.5
    # Every student in the year after's grade 9 is new: with no plans to go by, it says so.
    store.put(*ahead.DOC, {"size": 2, "per_teacher": 2, "incoming": {nxt: 10}})
    with rapp.test_request_context():
        got = ahead.project(t)
    assert got["years"][0]["incoming"] == 10 and got["years"][0]["no_share_grades"] == [9]
    ctx.pop()


def test_only_planner_keepers_see_it_and_settings_save(rapp, admin, teacher):  # noqa: F811
    assert teacher.get("/api/planner/ahead").status_code == 403
    r = admin.post("/api/planner/ahead", {"size": 20, "per_teacher": 4, "incoming": {"2027-28": 12}})
    assert r.status_code == 200, r.get_json()
    s = r.get_json()["settings"]
    assert s["size"] == 20 and s["per_teacher"] == 4 and s["incoming"] == {"2027-28": 12}
    assert admin.post("/api/planner/ahead", {"size": "lots"}).status_code == 400


def test_exits_over_the_years(rapp, admin):  # noqa: F811
    store = rapp.extensions["request_store"]
    store.put(planner.STUDENTS, "77", {"student_id": 77, "class_of": 2029})
    r = admin.post("/api/transitions", {"kind": "exit", "student_id": 77, "student_name": "Riley Reed",
                                         "date": "2026-11-02", "reason": "Moving away"})
    assert r.status_code == 201, r.get_json()
    case = r.get_json()
    assert case["reason"] == "Moving away" and case["grade"] == 10
    assert admin.post("/api/transitions", {"kind": "arrival", "student_name": "Sam New", "date": "2026-01-05",
                                           "reason": "Because"}).status_code == 400
    admin.post("/api/transitions", {"kind": "arrival", "student_name": "Sam New", "date": "2026-01-05"})
    admin.post("/api/transitions", {"kind": "staff", "student_name": "Pat Staff", "date": "2026-01-05"})
    assert admin.post(f"/api/transitions/{case['id']}", {"reason": "Cost"}).status_code == 200
    years = admin.get("/api/transitions/years").get_json()["years"]
    ctx = rapp.test_request_context()
    ctx.push()
    first_year = planner.year_label(planner.year_of(date(2026, 11, 2)))
    by = {y["year"]: y for y in years}
    assert by[first_year]["exit"] == 1 and by[first_year]["reasons"]["exit"] == {"Cost": 1}
    assert by[first_year]["grades"]["10"]["exit"] == 1
    spring = planner.year_label(planner.year_of(date(2026, 1, 5)))
    assert by[spring]["arrival"] == 1 and by[spring]["reasons"]["arrival"] == {"Not given": 1}
    ctx.pop()
    assert sum(y["arrival"] + y["exit"] for y in years) == 2   # staff aren't counted


def test_ravennas_new_students_count_in_their_own_grades(rapp, admin, monkeypatch):  # noqa: F811
    from insights import admits

    t = today()
    with rapp.test_request_context():
        this = planner.year_of(t)
        nxt = planner.year_label(this + 1)
    tenth = this + 4
    store = rapp.extensions["request_store"]
    with rapp.test_request_context():
        store.put(planner.STUDENTS, "1", _student(1, tenth, {nxt: ["GEO"]}))
        store.put(planner.STUDENTS, "2", _student(2, tenth, {nxt: ["ALG2"]}))
        store.put(*ahead.DOC, {"size": 2, "per_teacher": 2, "incoming": {}})
    monkeypatch.setattr(admits, "incoming_by_grade", lambda label: {9: 3, 10: 2} if label == nxt else None)
    with rapp.test_request_context():
        year = ahead.project(t)["years"][0]
    assert year["incoming"] == 5 and year["incoming_from"] == "ravenna" and year["incoming_by_grade"] == {"9": 3, "10": 2}
    geo = next(c for c in year["courses"] if c["code"] == "GEO")
    assert geo["estimate"] == 2             # one planned, and half of the two new 10th graders
    assert year["no_share_grades"] == [9]
    # A number typed in replaces Ravenna's (all in 9th); clearing it goes back.
    got = admin.post("/api/planner/ahead", {"incoming": {nxt: 4}}).get_json()["years"][0]
    assert got["incoming"] == 4 and got["incoming_from"] == "entered" and got["ravenna_by_grade"] == {"9": 3, "10": 2}
    got = admin.post("/api/planner/ahead", {"incoming": {nxt: None}}).get_json()["years"][0]
    assert got["incoming_from"] == "ravenna" and got["incoming"] == 5

