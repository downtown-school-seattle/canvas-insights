"""New students from Ravenna: admitted students who are coming, compared
with Blackbaud, and the six Blackbaud import files made for the new ones,
reading only what the files need from Ravenna and changing nothing."""

import csv
import io
import zipfile

from insights import admits

from .fake_canvas import TEACHER_ID
from .fake_directory import RAVENNA, FakeRavenna
from .test_blackbaud import admin, bbapp, connect  # noqa: F401
from .test_curriculum import INSTRUCTOR_ROLE
from .test_desk import Person

APPLICANTS = [
    {"id": 101, "student_id": 910001, "name_first": "Ana", "name_familiar": "", "name_middle": "M", "name_last": "Aspen",
     "gender": "F", "birthdate": "2012-03-04", "apply_grade": "9", "decision": "Accept", "decision_released_date": "2027-02-19 10:00:00",
     "current_school_name": "Hill Middle School", "is_matriculating": 1, "race": "never read", "score_total": "99"},
    {"id": 102, "student_id": 920001, "name_first": "Benjamin", "name_familiar": "Ben", "name_last": "Birch", "gender": "M",
     "birthdate": "2011-05-06", "apply_grade": "10", "apply_grade_override": "11", "decision_released_date": "2027-02-19",
     "is_matriculating": 1},
    {"id": 103, "student_id": 290001, "name_first": "Cy", "name_last": "Cedar", "apply_grade": "9", "is_matriculating": 1},
    {"id": 104, "student_id": 291001, "name_first": "Dee", "name_last": "Dogwood", "apply_grade": "12", "is_matriculating": 0},
]
HOUSEHOLDS = {101: [{"household_id": 9, "is_primary": True, "p1_relationship": "Mother", "p1_name_first": "Pat", "p1_name_last": "Aspen",
                     "p1_email": "pat@home.test", "p1_phone_cell": "555-1111", "p1_employer": "Clinic", "p1_job_title": "Nurse",
                     "p2_name_first": "Sam", "p2_name_last": "Aspen", "p2_email": "sam@home.test", "address1": "1 Main St",
                     "city": "Seattle", "state": "WA", "zip": "98101", "phone_home": "555-0000", "p1_income": "never read"},
                    {"household_id": 10, "is_primary": False, "p1_name_first": "Pat", "p1_name_last": "Aspen", "p1_email": "pat@home.test"}]}


def ravenna(app, applicants=None):
    fake = FakeRavenna([dict(a) for a in (applicants or APPLICANTS)], HOUSEHOLDS)
    app.extensions["http"].mount(RAVENNA, fake)
    return fake


def setup(app, admin):  # noqa: F811
    assert connect(app, admin).status_code == 200
    app.extensions["sky"].students = [{"id": 5001, "first_name": "Cy", "last_name": "Cedar", "email": "cy@school.test",
                                       "host_id": "290001", "student_id": "290001"},
                                      {"id": 5002, "first_name": "Benjamin", "last_name": "Birch", "email": "", "host_id": "B-77"}]
    r = admin.post("/api/admits", {"api_key": "rv-key", "enter_year": "2027 - 2028", "current_year": "2026 - 2027",
                                   "checklist": "Enrollment Checklist 27-28"})
    assert r.status_code == 200, r.get_json()


def test_the_check_finds_whos_new_and_whos_already_there(bbapp, fake, admin):  # noqa: F811
    rv = ravenna(bbapp)
    setup(bbapp, admin)
    last = admin.post("/api/admits", {"check": True}).get_json()["last"]
    st = {r["name"]: (r["status"], r["host_id"], r["grade"]) for r in last["rows"]}
    assert st == {"Ana Aspen": ("new", "910001", "9th"), "Ben Birch": ("check", "920001", "11th"),
                  "Cy Cedar": ("in_blackbaud", "290001", "9th")}
    assert last["counts"]["new"] == 1 and last["fresh"] == ["101"]
    # Only the fields the files need are asked for; the key goes in Ravenna's header.
    asked = next(q for p, q, a in rv.calls if p == "/api/v1/applicants")
    fields = set(asked["fieldList"].split(","))
    assert {"race", "ethnicity", "score_total", "is_fa", "tuition_cents"}.isdisjoint(fields) and "birthdate" in fields
    assert all(a == "apikey rv-key" for _, _, a in rv.calls)
    stored = str(bbapp.extensions["request_store"].get(*admits.LAST))
    assert "2012-03-04" not in stored and "Hill Middle" not in stored and "pat@home.test" not in stored
    assert "rv-key" not in str(bbapp.extensions["request_store"].get(*admits.KEY_DOC))


def test_the_six_files_match_blackbauds_import_columns(bbapp, fake, admin):  # noqa: F811
    ravenna(bbapp)
    setup(bbapp, admin)
    admin.post("/api/admits", {"check": True})
    z = zipfile.ZipFile(io.BytesIO(admin.get("/api/admits/files/all").data))
    files = {n.split("-", 1)[1][:-4]: list(csv.reader(io.StringIO(z.read(n).decode()))) for n in z.namelist()}
    assert set(files) == set(admits.FILES)
    for k, cols in admits.FILES.items():
        assert files[k][0] == cols
    assert files["candidates"][1] == ["910001", "910001", "Aspen", "Ana", "M", "", "F", "03/04/2012"]
    assert files["roles"][1] == ["910001", "Aspen", "Ana", "2027 - 2028", "High School", "9th", "active", "candidate",
                                 "Enrollment Checklist 27-28"]
    assert files["decisions"][1] == ["910001", "Aspen", "Ana", "2027 - 2028", "02/19/2027", "Accepted"]
    assert files["schools"][1] == ["910001", "Aspen", "Ana", "Hill Middle School", "2026 - 2027"]
    # Two parents (the second household's Pat is the same person), numbered after the student's ID.
    assert [r[0] for r in files["parents"][1:]] == ["9100011", "9100012"]
    assert files["parents"][1][9] == "pat@home.test" and "never read" not in str(files)
    assert files["relationships"][1] == ["910001", "9100011", "Aspen", "Ana", "Pat", "Aspen", "Parent", "Child", "Y"]
    # Pat and Sam share the first household: spouses, once (Pat's second household has no one else).
    assert files["spouses"][1:] == [["9100011", "9100012", "Aspen", "Pat", "Sam", "Aspen", "Spouse", "Spouse", "Y"]]
    assert list(admits.FILES).index("spouses") == list(admits.FILES).index("relationships") + 1
    # Only the new student unless all are asked for.
    assert len(files["candidates"]) == 2
    every = list(csv.reader(io.StringIO(admin.get("/api/admits/files/candidates?which=all").get_data(as_text=True))))
    assert len(every) == 4
    assert admin.get("/api/admits/files/nope").status_code == 400


def test_someone_who_was_coming_and_isnt_now_is_flagged_and_people_hear(bbapp, fake, admin):  # noqa: F811
    ravenna(bbapp)
    setup(bbapp, admin)
    out = admits.run_automatic(bbapp)
    assert out["fresh"] == 1
    store = bbapp.extensions["request_store"]
    assert any(n["subject"] == "New students from Ravenna" and n["to_id"] == TEACHER_ID for n in store.all("inbox"))
    ravenna(bbapp, [a for a in APPLICANTS if a["id"] != 101])
    out = admits.run_automatic(bbapp)
    assert out["withdrew"] == 1 and out["fresh"] == 0
    rows = {r["name"]: r["status"] for r in store.get(*admits.LAST)["rows"]}
    assert rows["Ana Aspen"] == "withdrew"
    assert admits.run_automatic(bbapp)["withdrew"] == 0        # said once


def test_who_may_use_it_and_bad_patterns(bbapp, fake, admin):  # noqa: F811
    ravenna(bbapp)
    setup(bbapp, admin)
    teacher = Person(bbapp, fake, 2004, INSTRUCTOR_ROLE, "ari@school.test", "Ari Registrar")
    assert teacher.get("/api/admits").status_code == 403
    from insights import settings_store

    with bbapp.test_request_context():
        bbapp.extensions["request_store"].put("app_settings", "school", {"editors": {"admits": [{"id": 2004, "name": "Ari Registrar"}]}})
        settings_store.forget()
    assert teacher.get("/api/admits").status_code == 200
    assert teacher.post("/api/admits", {"api_key": "x"}).status_code == 403          # only admins change the key
    assert admin.post("/api/admits", {"host_id": "{nothing}"}).status_code == 400
    assert admin.post("/api/admits", {"parent_host_id": "{host_id}"}).status_code == 400


def test_a_refused_key_says_what_to_do(bbapp, fake, admin):  # noqa: F811
    ravenna(bbapp)
    setup(bbapp, admin)
    admin.post("/api/admits", {"api_key": "wrong"})
    msg = admin.post("/api/admits", {"check": True}).get_json()["message"]
    assert "refused the API key" in msg


def test_grade_labels_and_years():
    cfg = {"grade_labels": "ordinal"}
    assert [admits.grade_label(cfg, g) for g in ("9", "11", "12", "1", "2", "3", "K")] == ["9th", "11th", "12th", "1st", "2nd", "3rd", "K"]
    assert admits.grade_label({"grade_labels": "grade"}, "9") == "Grade 9"
    from datetime import date

    assert admits._year_labels(date(2026, 12, 30)) == ("2027 - 2028", "2026 - 2027")
    assert admits._year_labels(date(2027, 8, 1)) == ("2028 - 2029", "2027 - 2028")


def test_joining_checklists_start_from_ravenna_and_hear_when_someone_withdraws(bbapp, fake, admin):  # noqa: F811
    from insights import transitions

    ravenna(bbapp)
    setup(bbapp, admin)
    d = admin.post("/api/admits", {"check": True}).get_json()
    assert d["can_start_checklists"] and d["checklists"] == {}
    assert admin.post("/api/admits/checklists", {"ids": ["101"], "date": "soon"}).status_code == 400
    out = admin.post("/api/admits/checklists", {"ids": ["101", "102", "999"], "date": "2027-09-02"}).get_json()
    assert out["made"] == 2 and set(out["checklists"]) == {"101", "102"}
    assert admin.post("/api/admits/checklists", {"ids": ["101"], "date": "2027-09-02"}).get_json()["made"] == 0   # one each
    store = bbapp.extensions["request_store"]
    ana = next(c for c in store.all(transitions.CASES) if c.get("ravenna_id") == "101")
    assert ana["from_school"] == "Hill Middle School" and ana["grade"] == 9 and ana["kind"] == "arrival"
    assert "Hill Middle" not in str(store.get(*admits.LAST))      # the stored check still never keeps it
    page = admin.get(f"/api/transitions/{ana['id']}").get_json()
    keys = [s["key"] for s in page["steps"]]
    assert "records_in" in keys and "recovery" not in keys and "coming" not in keys
    assert next(s for s in page["steps"] if s["key"] == "records_in")["title"] == "Records from Hill Middle School"
    # Ana stops coming: her checklist says so.
    ravenna(bbapp, [a for a in APPLICANTS if a["id"] != 101])
    admin.post("/api/admits", {"check": True})
    page = admin.get(f"/api/transitions/{ana['id']}").get_json()
    assert page["steps"][0]["key"] == "coming" and page["withdrew_at"]


def test_only_people_who_handle_arrivals_start_checklists(bbapp, fake, admin, monkeypatch):  # noqa: F811
    from insights import settings_store as ss

    ravenna(bbapp)
    setup(bbapp, admin)
    admin.post("/api/admits", {"check": True})
    real = ss.editor_ids
    monkeypatch.setattr(ss, "editor_ids", lambda area: {TEACHER_ID} if area == admits.LIST else real(area))
    teacher = Person(bbapp, fake, TEACHER_ID, INSTRUCTOR_ROLE, "tara@school.test", "Tara Teacher")
    d = teacher.get("/api/admits").get_json()
    assert d["can_start_checklists"] is False and d["checklists"] == {}
    r = teacher.post("/api/admits/checklists", {"ids": ["101"], "date": "2027-09-02"})
    assert r.status_code == 403 and "Arrivals" in r.get_json()["message"]


def test_incoming_numbers_by_grade_for_ravennas_year(bbapp, fake, admin):  # noqa: F811
    ravenna(bbapp)
    setup(bbapp, admin)
    admin.post("/api/admits", {"check": True})
    with bbapp.test_request_context():
        assert admits.incoming_by_grade("2027-28") == {9: 2, 11: 1}
        assert admits.incoming_by_grade("2028-29") is None



def test_joining_checklists_tick_blackbaud_and_the_google_account_themselves(bbapp, fake, admin):  # noqa: F811
    from insights import lifecycle, transitions

    ravenna(bbapp)
    setup(bbapp, admin)
    admin.post("/api/admits", {"check": True})
    admin.post("/api/admits/checklists", {"ids": ["101", "102", "103"], "date": "2027-09-02"})
    store = bbapp.extensions["request_store"]
    case = {c["ravenna_id"]: c["id"] for c in store.all(transitions.CASES) if c.get("ravenna_id")}

    def step(rid, key):
        steps = admin.get(f"/api/transitions/{case[rid]}").get_json()["steps"]
        return next((s for s in steps if s["key"] == key), None)

    assert step("101", "in_blackbaud")["state"] == "todo" and "Import Ana" in step("101", "in_blackbaud")["detail"]
    assert step("102", "in_blackbaud")["state"] == "todo" and "B-77" in step("102", "in_blackbaud")["detail"]
    assert step("103", "in_blackbaud")["state"] == "done" and "290001" in step("103", "in_blackbaud")["detail"]
    assert step("103", "google") is None                       # Account changes isn't using Google
    assert admin.post("/api/lifecycle", {"google_on": True, "google_admin": "it@school.test", "domain": "school.test"}).status_code == 200
    assert "from Aug 1" in step("103", "google")["detail"] and step("101", "google")["state"] == "todo"
    plan = {"at": "2027-08-02T08:00:00+00:00", "actions": [{"id": "x", "system": "google", "verb": "create", "bb_id": "5001",
                                                             "email": "cy.cedar31@school.test"}]}
    store.put(*lifecycle.PLAN, plan)
    assert step("103", "google")["state"] == "todo" and "cy.cedar31@school.test" in step("103", "google")["detail"]
    store.put(*lifecycle.PLAN, {**plan, "actions": [{**plan["actions"][0], "done": "2027-08-02T08:01:00+00:00"}]})
    assert step("103", "google")["state"] == "done"


def test_no_spouses_when_the_school_leaves_the_type_empty(bbapp, fake, admin):  # noqa: F811
    ravenna(bbapp)
    setup(bbapp, admin)
    assert admin.post("/api/admits", {"spouse_rel_type": ""}).status_code == 200
    admin.post("/api/admits", {"check": True})
    rows = list(csv.reader(io.StringIO(admin.get("/api/admits/files/spouses").get_data(as_text=True))))
    assert rows == [admits.FILES["spouses"]]


def test_candidates_are_found_by_their_host_id_and_count_as_coming(bbapp, fake, admin):  # noqa: F811
    ravenna(bbapp)
    setup(bbapp, admin)
    bbapp.extensions["sky"].candidate_users = [{"id": 5003, "first_name": "Ana", "last_name": "Aspen", "email": "", "host_id": "910001"}]
    last = admin.post("/api/admits", {"check": True}).get_json()["last"]
    ana = next(r for r in last["rows"] if r["name"] == "Ana Aspen")
    assert ana["status"] == "in_blackbaud" and ana["bb_id"] == "5003"
    with bbapp.test_request_context():
        assert admits.coming_in_blackbaud() == {"5001", "5003"}       # Cy (a student) and Ana (a candidate)


def test_generated_ids_follow_the_class_year_start_year_and_number(bbapp, fake, admin):  # noqa: F811
    with bbapp.test_request_context():
        cfg = {**admits.config(), "enter_year": "2027 - 2028"}
        assert admits.id_prefix(cfg, 9) == "311" and admits.id_prefix(cfg, 10) == "302" and admits.id_prefix(cfg, 12) == "284"
        assert admits.id_prefix(cfg, 8) == "" and admits.id_prefix(cfg, "") == ""
    applicants = [dict(a) for a in APPLICANTS] + [
        {"id": 105, "student_id": 1, "name_first": "Abe", "name_last": "Zane", "apply_grade": "10", "is_matriculating": 1},
        {"id": 106, "student_id": 2, "name_first": "Bo", "name_last": "Adams", "apply_grade": "10", "is_matriculating": 1},
        {"id": 107, "student_id": 3, "name_first": "Cal", "name_last": "Noone", "is_matriculating": 1}]
    ravenna(bbapp, applicants)
    setup(bbapp, admin)
    # Blackbaud already has 302101 (another sophomore starter), so the next ones go on from there.
    bbapp.extensions["sky"].students.append({"id": 5009, "first_name": "Old", "last_name": "Hand", "email": "", "host_id": "302101"})
    assert admin.post("/api/admits", {"host_id": "{generated}", "enter_year": "2027 - 2028"}).status_code == 200
    rows = {r["name"]: r for r in admin.post("/api/admits", {"check": True}).get_json()["last"]["rows"]}
    assert rows["Ana Aspen"]["host_id"] == "311101"                           # class of 2031, started in 9th, first
    assert rows["Bo Adams"]["host_id"] == "302102" and rows["Abe Zane"]["host_id"] == "302103"   # A before Z
    assert rows["Cy Cedar"]["host_id"] == "290001" and rows["Cy Cedar"]["status"] == "in_blackbaud"  # imported before: keeps it
    assert rows["Cal Noone"]["host_id"] == ""                                  # no grade, no ID
    # Kept for good: a second check gives no one a new number.
    again = {r["name"]: r["host_id"] for r in admin.post("/api/admits", {"check": True}).get_json()["last"]["rows"]}
    assert again["Ana Aspen"] == "311101" and again["Abe Zane"] == "302103"
    # The files use them for host and student ID alike, parents follow with 1, 2..., and Cal stays out.
    z = zipfile.ZipFile(io.BytesIO(admin.get("/api/admits/files/all").data))
    files = {n.split("-", 1)[1][:-4]: list(csv.reader(io.StringIO(z.read(n).decode()))) for n in z.namelist()}
    assert files["candidates"][1][:2] == ["311101", "311101"]
    assert [r[0] for r in files["parents"][1:]] == ["3111011", "3111012"]
    assert "Noone" not in str(files)
    assert admin.post("/api/admits", {"host_id": "nothing"}).status_code == 400


def test_parents_already_in_blackbaud_or_added_for_a_sibling_arent_added_again(bbapp, fake, admin):  # noqa: F811
    """Pat Aspen is already a parent at the school (an older child's); Sam isn't. Ana's new brother Al comes too."""
    applicants = [dict(a) for a in APPLICANTS] + [
        {"id": 108, "student_id": 910002, "name_first": "Al", "name_last": "Aspen", "apply_grade": "9", "is_matriculating": 1}]
    fake_rv = ravenna(bbapp, applicants)
    fake_rv.households = {**HOUSEHOLDS, 108: [dict(HOUSEHOLDS[101][0])]}       # a copy: other tests share HOUSEHOLDS
    setup(bbapp, admin)
    bbapp.extensions["sky"].role_users = {"Parent": (4, [
        {"id": 7001, "first_name": "Pat", "last_name": "Aspen", "email": "PAT@home.test", "host_id": "2801011"},
        {"id": 7002, "first_name": "Lee", "last_name": "Other", "email": "pat@home.test", "host_id": "2801012"}])}
    admin.post("/api/admits", {"check": True})
    z = zipfile.ZipFile(io.BytesIO(admin.get("/api/admits/files/all").data))
    files = {n.split("-", 1)[1][:-4]: list(csv.reader(io.StringIO(z.read(n).decode()))) for n in z.namelist()}
    # Pat isn't a new parent; Sam is, once (numbered from Ana, the first of the two).
    assert [r[0] for r in files["parents"][1:]] == ["9100011"] and files["parents"][1][6] == "Sam"
    rel = sorted((r[0], r[1]) for r in files["relationships"][1:])
    assert rel == [("910001", "2801011"), ("910001", "9100011"), ("910002", "2801011"), ("910002", "9100011")]
    # Pat and Sam are spouses once; Sam is new, so the relationship is too.
    assert [r[:2] for r in files["spouses"][1:]] == [["2801011", "9100011"]]


def _joining_setup(bbapp, fake, admin):  # noqa: F811
    """Ravenna checked (Cy Cedar is in Blackbaud as user 5001), Google on in Account changes, and Cy's checklist."""
    from insights import lifecycle

    ravenna(bbapp)
    setup(bbapp, admin)
    admin.post("/api/admits", {"check": True})
    admin.post("/api/admits/checklists", {"ids": ["101", "103"], "date": "2027-09-02"})
    assert admin.post("/api/lifecycle", {"google_on": True, "google_admin": "it@school.test", "domain": "school.test"}).status_code == 200
    store = bbapp.extensions["request_store"]
    store.put(lifecycle.PEOPLE, "cy@school.test", {"name": "Cy Cedar", "kind": "student", "bb_id": "5001", "first_seen": "2027-08-01"})
    store.put(*lifecycle.PLAN, {"at": "2027-08-02T08:00:00+00:00", "actions": []})
    return store


def test_each_coming_student_shows_where_they_are_on_the_way_in(bbapp, fake, admin):  # noqa: F811
    from insights import advisory

    store = _joining_setup(bbapp, fake, admin)
    with bbapp.test_request_context():
        label = advisory.years()[0]
    store.put(advisory.PLANS, label, {"groups": [{"id": "g1", "advisors": [], "grade": 9, "section": "Park 9"}],
                                      "placed": {"r:103": "g1"}, "pairs": [], "history": []})
    d = admin.get("/api/admits").get_json()
    cy, ana = d["progress"]["103"], d["progress"]["101"]
    assert cy["blackbaud"][0] == "done" and cy["google"] == ["done", "cy@school.test"]
    assert cy["canvas"][0] == "ready" and cy["advisor"] == ["done", "Park 9"] and cy["checklist"][0] == "ready"
    assert ana["blackbaud"] == ["ready", "Import the files"] and ana["google"][0] == "waiting" and ana["canvas"][0] == "waiting"
    assert "102" in d["progress"] and d["canvas_needed"] == ["103"]
    # Cy's checklist: the advisor step ticks from the planner.
    cid = d["progress"]["103"]["checklist_id"]
    adv = next(s for s in admin.get(f"/api/transitions/{cid}").get_json()["steps"] if s["key"] == "advisor")
    assert adv["state"] == "done" and "Park 9" in adv["detail"]


def test_canvas_accounts_are_found_or_made_as_the_admin(bbapp, fake, admin):  # noqa: F811
    from insights import transitions

    store = _joining_setup(bbapp, fake, admin)
    fake.account_users = [{"id": 900, "name": "Someone Else", "sis_user_id": "1", "login_id": "else@school.test"}]
    assert admin.post("/api/admits/canvas", {"action": "make", "ids": ["103"]}).status_code == 400      # confirm first
    teacher = Person(bbapp, fake, TEACHER_ID, INSTRUCTOR_ROLE, "tara@school.test", "Tara Teacher")
    assert teacher.post("/api/admits/canvas", {"action": "check"}).status_code == 403
    out = admin.post("/api/admits/canvas", {"action": "check"}).get_json()
    assert out["found"] == 0 and out["canvas_needed"] == ["103"]
    out = admin.post("/api/admits/canvas", {"action": "make", "ids": ["103"], "confirm": True}).get_json()
    assert out["made"] == [{"name": "Cy Cedar", "ok": True}] and out["canvas_needed"] == []
    made = fake.account_users[-1]
    assert made["sis_user_id"] == "290001" and made["login_id"] == "cy@school.test"
    assert out["progress"]["103"]["canvas"] == ["done", "Made"]
    cy = next(c for c in store.all(transitions.CASES) if c.get("ravenna_id") == "103")
    assert cy["student_id"] == made["id"]                         # the checklist now knows their Canvas account
    step = next(s for s in admin.get(f"/api/transitions/{cy['id']}").get_json()["steps"] if s["key"] == "canvas")
    assert step["state"] == "done"
    # Made once: a second go makes nothing.
    again = admin.post("/api/admits/canvas", {"action": "make", "ids": ["103"], "confirm": True}).get_json()
    assert again["made"] == [] and len(fake.account_users) == 2


def test_a_canvas_account_already_there_is_found_not_made_again(bbapp, fake, admin):  # noqa: F811
    _joining_setup(bbapp, fake, admin)
    fake.account_users = [{"id": 901, "name": "Cy Cedar", "sis_user_id": "290001", "login_id": "cy@school.test"}]
    out = admin.post("/api/admits/canvas", {"action": "check"}).get_json()
    assert out["found"] == 1 and out["progress"]["103"]["canvas"] == ["done", "Found"] and len(fake.account_users) == 1


def test_a_late_withdrawal_lists_what_to_undo_and_coming_back_restores_it(bbapp, fake, admin):  # noqa: F811
    from insights import lifecycle, transitions

    store = _joining_setup(bbapp, fake, admin)
    store.put(*lifecycle.PLAN, {"at": "2027-08-02T08:00:00+00:00", "actions": [
        {"id": "s", "system": "google", "verb": "suspend", "email": "cy@school.test", "due": "2027-09-01"}]})
    ravenna(bbapp, [a for a in APPLICANTS if a["id"] != 103])
    admin.post("/api/admits", {"check": True})
    cy = next(c for c in store.all(transitions.CASES) if c.get("ravenna_id") == "103")
    steps = {s["key"]: s for s in admin.get(f"/api/transitions/{cy['id']}").get_json()["steps"]}
    assert list(steps) == ["coming", "bb_record", "google_off", "classes"]
    assert "290001 stays theirs" in steps["bb_record"]["detail"]
    assert steps["google_off"]["state"] == "todo" and "Sep 1" in steps["google_off"]["detail"]
    assert steps["classes"]["state"] == "done"                     # no Canvas account was made
    ravenna(bbapp)                                                 # back in Ravenna
    admin.post("/api/admits", {"check": True})
    cy = next(c for c in store.all(transitions.CASES) if c.get("ravenna_id") == "103")
    assert not cy.get("withdrew_at") and "enrolling again" in cy["history"][-1]["what"]
    keys = [s["key"] for s in admin.get(f"/api/transitions/{cy['id']}").get_json()["steps"]]
    assert "in_blackbaud" in keys and "coming" not in keys


def test_new_students_generated_ids_reach_the_advisory_file(bbapp, fake, admin):  # noqa: F811
    from insights import advisory

    ravenna(bbapp)
    setup(bbapp, admin)
    admin.post("/api/admits", {"host_id": "{generated}"})
    admin.post("/api/admits", {"check": True})
    with bbapp.test_request_context():
        ana = next(r for r in admits.coming() if r["ravenna_id"] == "101")
        label = advisory.years()[0]
        admits.save_config({"enter_year": f"{label[:4]} - {int(label[:4]) + 1}"})
        people = advisory.roster(label)
        assert people["r:101"]["host_id"] == ana["host_id"] and ana["host_id"].endswith("101")


def test_the_graduating_class_gets_exit_checklists_that_follow_their_accounts(bbapp, fake, admin):  # noqa: F811
    from insights import lifecycle, planner, transitions

    store = bbapp.extensions["request_store"]
    store.put(planner.STUDENTS, "301", {"student_id": 301, "name": "Sam Senior", "class_of": 2027, "email": "sam@school.test"})
    store.put(planner.STUDENTS, "302", {"student_id": 302, "name": "Jo Junior", "class_of": 2028, "email": "jo@school.test"})
    d = admin.get("/api/transitions/graduates?date=2027-06-10").get_json()
    assert d["year"] == 2027 and [s["name"] for s in d["students"]] == ["Sam Senior"]
    assert admin.post("/api/transitions/graduates", {"date": "2027-06-10"}).status_code == 400          # confirm first
    assert admin.post("/api/transitions/graduates", {"date": "2027-06-10", "confirm": True}).get_json()["made"] == 1
    assert admin.get("/api/transitions/graduates?date=2027-06-10").get_json()["students"] == []        # once each
    case = next(c for c in store.all(transitions.CASES) if c.get("student_id") == 301)
    assert case["reason"] == "Graduated" and case["kind"] == "exit"
    admin.post("/api/lifecycle", {"google_on": True, "google_admin": "it@school.test", "domain": "school.test",
                                  "graduates_unit": "/Alumni"})
    store.put(lifecycle.PEOPLE, "sam@school.test", {"name": "Sam Senior", "kind": "student", "first_seen": "2023-09-01"})
    store.put(*lifecycle.PLAN, {"at": "2027-06-20T08:00:00+00:00", "actions": [
        {"id": "m", "system": "google", "verb": "move", "email": "sam@school.test", "target": "/Alumni", "due": "2027-06-17",
         "auto": "google_graduates", "done": {"at": "x"}},
        {"id": "s", "system": "google", "verb": "suspend", "email": "sam@school.test", "due": "2027-12-07"}]})
    steps = {s["key"]: s for s in admin.get(f"/api/transitions/{case['id']}").get_json()["steps"]}
    assert steps["google_leave"]["state"] == "done" and "/Alumni until Dec 7" in steps["google_leave"]["detail"]
    assert steps["drive_leave"]["manual"] and "Takeout" in steps["drive_leave"]["detail"]
    assert steps["records"]["title"] == "Final transcript sent"


def test_adding_new_students_to_blackbaud_directly_is_off_until_turned_on_and_never_twice(bbapp, fake, admin):  # noqa: F811
    from insights import blackbaud as bb

    from .test_blackbaud import connect

    applicants = [dict(a) for a in APPLICANTS] + [
        {"id": 108, "student_id": 910002, "name_first": "Al", "name_last": "Aspen", "apply_grade": "9", "is_matriculating": 1}]
    rv = ravenna(bbapp, applicants)
    rv.households = {**HOUSEHOLDS, 108: [dict(HOUSEHOLDS[101][0])]}
    setup(bbapp, admin)
    admin.post("/api/admits", {"check": True})
    sky = bbapp.extensions["sky"]
    assert admin.post("/api/admits/blackbaud", {"ids": ["101"], "confirm": True}).get_json()["message"].startswith("Turn on")
    assert admin.post("/api/admits", {"direct": True}).get_json()["config"]["direct"] is True
    prev = admin.get("/api/admits/blackbaud?ids=101,108").get_json()
    assert prev["students"] == ["Ana Aspen", "Al Aspen"] and prev["parents_new"] == 2 and prev["spouses"] == 1
    assert admin.post("/api/admits/blackbaud", {"ids": ["101", "108"], "confirm": True}).get_json()["message"].startswith("Sign in")
    connect(bbapp, admin, purpose="me", code="bb-me")
    out = admin.post("/api/admits/blackbaud", {"ids": ["101", "108"], "confirm": True}).get_json()
    assert out["failed"] == 0, out
    users = {u["host_id"]: u for u in sky.made_users}
    assert set(users) == {"910001", "910002", "9100011", "9100012"}       # two students; Pat and Sam once for both
    assert users["910001"]["student_id"] == "910001" and users["910001"]["dob"] == "2012-03-04"
    assert {c["user_id"] for c in sky.made_candidates} == {users["910001"]["id"], users["910002"]["id"]}
    assert all(c["entering_year"] == "2027 - 2028" and c["checklist_id"] == 77 and c["entering_grade_id"] == 3009
               for c in sky.made_candidates)
    kinds = sorted(r["relationship_type"] for r in sky.made_relationships)
    assert kinds == ["Parent_Child"] * 4 + ["Spouse_Spouse"]
    # Never twice: a second go makes nothing new.
    admin.post("/api/admits/blackbaud", {"ids": ["101", "108"], "confirm": True})
    assert len(sky.made_users) == 4 and len(sky.made_relationships) == 5
    # The history of outside changes keeps no birthdays.
    from insights import outside

    logged = str(bbapp.extensions["request_store"].all(outside.LOG))
    assert "/v1/users" in logged and "2012-03-04" not in logged
    # And the writer refuses fields that aren't listed.
    import pytest as _p
    import requests

    w = bb.Writer("bb-access-me", "k", requests.Session())
    with _p.raises(bb.BlackbaudError):
        w.create("/v1/users", {"host_id": "1", "ssn": "x"})
