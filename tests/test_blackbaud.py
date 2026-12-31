"""Blackbaud: connecting, the setup guide's reads, Courses & rosters, and
recording planned absences. Against a fake SKY API (fake_sky.py) and the
fake Canvas."""

import re
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest

from insights import blackbaud as bb

from .fake_canvas import ACCOUNT_ID, FakeCanvas, TEACHER_ID
from .fake_sky import CLIENT, KEY, SECRET, SKY_API, SKY_TOKEN, FakeSky, person, section
from .test_curriculum import INSTRUCTOR_ROLE
from .test_desk import ADMIN_ROLE, Person

ROOT = Path(__file__).resolve().parents[1]
ANA = 30          # a teacher, in Canvas by email only (no SIS ID)
EXTRA = 1020      # in Canvas's section, not in Blackbaud's class


@pytest.fixture
def bbapp(make_app):
    from insights import desk, school

    desk.forget_courses()
    school.forget_all()
    app = make_app(blackbaud_client_id=CLIENT, blackbaud_client_secret=SECRET, blackbaud_subscription_key=KEY)
    with app.test_request_context():
        from insights.planner import _today, year_of

        first = year_of(_today())
    sky = FakeSky(first)
    app.extensions["http"].mount(SKY_TOKEN, sky)
    app.extensions["http"].mount(SKY_API, sky)
    app.extensions["sky"] = sky
    app.extensions["first_year"] = first
    yield app
    desk.forget_courses()


def year(app):
    first = app.extensions["first_year"]
    return f"{first}-{str(first + 1)[-2:]}"


@pytest.fixture
def admin(bbapp, fake):
    return Person(bbapp, fake, TEACHER_ID, ADMIN_ROLE, "head@school.test", "Avery Admin")


def connect(app, p, purpose="connect", code="bb-good"):
    r = p.post("/api/blackbaud/link", {"purpose": purpose})
    assert r.status_code == 200, r.get_json()
    start = urlparse(r.get_json()["url"])
    # The tab Blackbaud's sign-in opens in has no Insights cookie.
    from .conftest import https_client

    tab = https_client(app)
    r = tab.get(f"{start.path}?{start.query}")
    assert r.status_code == 200 and b"Avery Admin" in r.data and b"Continue to Blackbaud" in r.data
    r = tab.get(f"{start.path}?{start.query}&go=1")
    assert r.status_code == 302 and r.headers["Location"].startswith(bb.AUTHORIZE_URL)
    q = parse_qs(urlparse(r.headers["Location"]).query)
    assert q["redirect_uri"] == ["https://tool.test/blackbaud/callback"] and q["client_id"] == [CLIENT]
    return tab.get(f"/blackbaud/callback?code={code}&state={q['state'][0]}")


def school_data(app, fake: FakeCanvas):
    """Canvas: Algebra 1 (Block 2) from last year's manual upload, with nine
    of Blackbaud's ten students and one who isn't in Blackbaud's class.
    Blackbaud: Algebra 1 and Chemistry, each a year long (two terms)."""
    y = app.extensions["first_year"]
    sky = app.extensions["sky"]
    fake.terms = [{"id": 77, "name": f"{y}-{y + 1}", "sis_term_id": f"T{y}"}]
    algebra = FakeCanvas.blank_course({"id": 101, "name": "Algebra 1", "course_code": "MATH-ALG1",
                                       "sis_course_id": f"{y}-ALG1", "enrollment_term_id": 77, "workflow_state": "available"})
    algebra["sections"] = [{"id": 501, "name": "Algebra 1 (Block 2)", "sis_section_id": f"{y}-ALG1-Block 2"}]
    students = [(1000 + i, f"Student {i}") for i in range(1, 11)]
    algebra["enrollments"] = [{"id": 8000 + uid, "user_id": uid, "course_section_id": 501, "type": "StudentEnrollment",
                               "enrollment_state": "active", "user": {"id": uid, "name": name}}
                              for uid, name in students[:9] + [(EXTRA, "Extra Person")]]
    fake.courses = {101: algebra}
    fake.account_users = ([{"id": uid, "name": name, "sis_user_id": str(uid + 4000), "login_id": f"s{uid}@school.test"}
                           for uid, name in students]
                          + [{"id": EXTRA, "name": "Extra Person", "sis_user_id": "5020", "login_id": "x@school.test"},
                             {"id": ANA, "name": "Ana Ruiz", "login_id": "ana@school.test"},
                             {"id": TEACHER_ID, "name": "Avery Admin", "login_id": "head@school.test"}])
    roster = [person(uid + 4000, "Student", str(uid - 1000), f"s{uid}@school.test") for uid, _ in students]
    ana = person(7001, "Ana", "Ruiz", "ana@school.test", leader=True)
    sky.sections = [section(601, 601, "ALG1", "Algebra 1", "ALG1-2", 11, "1st Semester", roster + [ana]),
                    section(602, 601, "ALG1", "Algebra 1", "ALG1-2", 12, "2nd Semester", roster + [ana]),
                    section(701, 701, "CHEM", "Chemistry", "CHEM-1", 11, "1st Semester", roster[:1] + [ana]),
                    section(702, 701, "CHEM", "Chemistry", "CHEM-1", 12, "2nd Semester", roster[:1] + [ana])]
    sky.blocks = {601: "Block 2", 701: "Block 3"}


def kinds(plan):
    out = {}
    for r in plan["rows"]:
        out.setdefault(r["kind"], []).append(r)
    return out


# --- Guardrails ---------------------------------------------------------------------------------------


def test_only_listed_changes_are_ever_sent_to_blackbaud():
    assert bb.ALLOWED_WRITES == frozenset({("POST", "/v1/attendance"), ("PATCH", "/v1/users"),
                                           # Adding new students from Ravenna directly (off unless a school turns it on):
                                           ("POST", "/v1/users"), ("POST", "/v1/admissions/candidates"),
                                           ("POST", "/v1/users/{id}/relationships")})
    assert not any(hasattr(bb.Reader, m) for m in ("post", "put", "patch", "delete", "create", "update"))
    src = (ROOT / "insights" / "blackbaud.py").read_text()
    # The only HTTP verbs: GET in Reader, POST to the sign-in, POST in Writer.create and PATCH in Writer.update.
    assert not re.search(r"(_http\(\)|self\._http|requests)\.(put|delete|request)\(", src)
    assert len(re.findall(r"_http\(\)\.post\(", src)) == 1           # the token endpoint
    assert len(re.findall(r"self\._http\.post\(", src)) == 1          # Writer.create
    assert len(re.findall(r"self\._http\.patch\(", src)) == 1         # Writer.update
    # Every change anywhere in Insights goes through Writer.create, with a listed path.
    for f in (ROOT / "insights").glob("*.py"):
        for m in re.finditer(r"\.create\(\s*f?\"(/v1/[^\"]+)\"", f.read_text()):
            path = re.sub(r"\{[^}]+\}", "{id}", m.group(1))
            assert ("POST", path) in bb.ALLOWED_WRITES, f"{f.name} sends {m.group(1)}"
        for m in re.finditer(r"\.update\(\s*\"(/v1/[^\"]+)\"", f.read_text()):
            assert ("PATCH", m.group(1)) in bb.ALLOWED_WRITES, f"{f.name} sends {m.group(1)}"


def test_writer_refuses_anything_unlisted(bbapp):
    import requests

    w = bb.Writer("t", KEY, requests.Session())
    for path in ("/v1/users", "/v1/academics/sections/students", "/v1/attendance/1"):
        with pytest.raises(bb.BlackbaudError):
            w.create(path, {})
    for path in ("/v1/attendance", "/v1/users/5", "/v1/academics/sections"):
        with pytest.raises(bb.BlackbaudError):
            w.update(path, {})
    # The one PATCH sends a user's id and email, and nothing else about them.
    for body in ({"id": 5, "email": "a@school.test", "first_name": "X"}, {"id": 5, "roles": []}):
        with pytest.raises(bb.BlackbaudError, match="only email, id"):
            w.update("/v1/users", body)


# --- Connecting -----------------------------------------------------------------------------------------


def test_admin_connects_in_a_new_tab(bbapp, fake, admin):
    teacher = Person(bbapp, fake, 2003, INSTRUCTOR_ROLE, "dean@school.test", "Dana Dean")
    assert teacher.post("/api/blackbaud/link", {"purpose": "connect"}).status_code == 403
    assert teacher.get("/blackbaud").status_code == 403
    d = admin.get("/api/blackbaud").get_json()
    assert d["ready"] and d["connection"] is None and d["setup"]["redirect_url"] == "https://tool.test/blackbaud/callback"
    assert d["setup"]["application_id"] == CLIENT
    page = connect(bbapp, admin)
    assert page.status_code == 200 and b"Blackbaud is connected" in page.data
    d = admin.get("/api/blackbaud").get_json()
    assert d["connection"]["user"]["name"] == "Insights Integration"
    assert d["connection"]["roles"] == ["SKY API Data Sync", "Schedule Manager"]
    stored = bbapp.extensions["request_store"].get("blackbaud", "connection")
    assert "bb-refresh" not in str(stored) and "bb-access" not in str(stored)   # sealed
    assert 'href="/blackbaud"' in admin.get("/home").get_data(as_text=True)


def test_an_expired_link_is_refused(bbapp, admin):
    from .conftest import https_client

    r = https_client(bbapp).get("/blackbaud/callback?code=bb-good&state=nonsense")
    assert r.status_code == 400 and bbapp.extensions["request_store"].get("blackbaud", "connection") is None


def test_check_access_says_what_is_missing(bbapp, fake, admin):
    school_data(bbapp, fake)
    connect(bbapp, admin)
    lines = {l["label"]: l for l in admin.post("/api/blackbaud/check", {"year": year(bbapp)}).get_json()["lines"]}
    assert lines["School levels"]["status"] == "ok"
    assert lines[next(k for k in lines if k.startswith("Class rosters"))]["detail"] == "4 sections"
    assert lines["Students' host and student IDs"]["detail"] == "0 students: 0 with a host ID, 0 with a student ID"
    assert lines["Canvas terms"]["status"] == "ok"
    # Setup remembers the last check, so the step shows as done (a warning alone doesn't fail it).
    last = admin.get("/api/blackbaud").get_json()["access_check"]
    assert last["ok"] is True and last["by"]
    sky = bbapp.extensions["sky"]
    assert all(m == "GET" or p == "/token" for m, p in sky.calls)


def host_id_school(app, fake, field="host_id"):
    """Canvas's SIS user IDs are Blackbaud host (or student) IDs, some
    written without their leading zeros; Blackbaud's plain user list leaves
    them out, only the extended one has them."""
    school_data(app, fake)
    sky = app.extensions["sky"]
    sky.students = [{"id": uid + 4000, "first_name": "Student", "last_name": str(uid - 1000), "email": f"s{uid}@school.test",
                     field: f"00{uid - 1000:03d}"} for uid in range(1001, 1011)]
    for u in fake.account_users:
        if 1001 <= u["id"] <= 1010:
            u["sis_user_id"] = f"{u['id'] - 1000:03d}" if u["id"] % 2 else f"00{u['id'] - 1000:03d}"


@pytest.mark.parametrize("field", ["host_id", "student_id"])
def test_students_match_on_host_or_student_ids(bbapp, fake, admin, field):
    host_id_school(bbapp, fake, field)
    sky = bbapp.extensions["sky"]
    sky.repeat_marker = True
    connect(bbapp, admin)
    y = year(bbapp)
    admin.post("/api/blackbaud/config", {"changes": {"terms": {y: {"Full year": 77}}}})
    plan = admin.post("/api/rosters/compare", {"year": y}).get_json()
    assert plan["student_id"] == field                    # worked out, and saved for next time
    assert admin.get("/api/blackbaud").get_json()["config"]["student_id"] == field
    k = kinds(plan)
    # The same changes as when Canvas holds Blackbaud user IDs: nobody new, nobody dropped wrongly.
    assert {r["name"] for r in k["enroll"]} == {"Student 10", "Student 1"}
    assert [r["label"] for r in k["drop"]] == ["Make Extra Person's enrollment inactive (not in Blackbaud's class)"]
    assert not plan["problems"]
    # Told the wrong kind of ID, the compare says so rather than quietly adding everyone.
    admin.post("/api/blackbaud/config", {"changes": {"student_id": "user_id"}})
    bad = admin.post("/api/rosters/compare", {"year": y}).get_json()
    assert any(p.startswith("Only 0 of 10 Blackbaud students matched") for p in bad["problems"])
    assert ("GET", "/school/v1/users/extended") in sky.calls and ("GET", "/school/v1/users") not in sky.calls
    # Check access counts them.
    lines = {l["label"]: l for l in admin.post("/api/blackbaud/check", {"year": y}).get_json()["lines"]}
    want = "10 students: 10 with a host ID, 0 with a student ID" if field == "host_id" else \
        "10 students: 0 with a host ID, 10 with a student ID"
    assert lines["Students' host and student IDs"]["detail"] == want


def test_extended_users_page_by_the_last_users_id(bbapp, fake, admin):
    sky = bbapp.extensions["sky"]
    sky.students = [{"id": 10000 + i, "first_name": "S", "last_name": str(i), "host_id": str(i)} for i in range(2500)]
    for repeat in (False, True):
        sky.repeat_marker = repeat
        connect(bbapp, admin)
        with bbapp.test_request_context():
            got = bb.students(bb.reader())
            bb.forget_cache()
        assert len(got) == 2500 and got[12499]["host_id"] == "2499"


def test_setup_choices_are_checked(bbapp, fake, admin):
    connect(bbapp, admin)
    r = admin.post("/api/blackbaud/config", {"changes": {"section_name": "{course} {period}"}})
    assert r.status_code == 400 and "{period}" in r.get_json()["message"]
    r = admin.post("/api/blackbaud/config", {"changes": {"skip": "(a+)+"}})
    assert r.status_code == 400
    r = admin.post("/api/blackbaud/config", {"changes": {"terms": {year(bbapp): {"Full year": 77}}, "levels": [1]}})
    assert r.status_code == 200 and r.get_json()["config"]["terms"][year(bbapp)] == {"Full year": 77}



def test_missing_canvas_terms_are_made_from_blackbauds_and_chosen(bbapp, fake, admin):
    connect(bbapp, admin)
    y, label = bbapp.extensions["first_year"], year(bbapp)
    fake.terms = [{"id": 77, "name": f"{label} 1st Semester", "start_at": f"{y}-07-01T00:00:00Z"}]
    ch = admin.get(f"/api/blackbaud/choices?year={label}").get_json()
    assert ch["blackbaud_terms"] == ["Full year", "1st Semester", "2nd Semester"]
    assert ch["term_dates"]["Full year"] == {"begin": f"{y}-07-01", "end": f"{y + 1}-06-30"}
    assert admin.post("/api/blackbaud/terms", {"year": label, "names": ["Full year"]}).status_code == 400   # confirm first
    teacher = Person(bbapp, fake, 2003, INSTRUCTOR_ROLE, "dean@school.test", "Dana Dean")
    assert teacher.post("/api/blackbaud/terms", {"year": label, "names": ["Full year"], "confirm": True}).status_code == 403
    r = admin.post("/api/blackbaud/terms", {"year": label, "names": ["Full year", "1st Semester", "Summer"], "confirm": True})
    assert r.status_code == 200, r.get_json()
    assert r.get_json()["made"] == [f"{label} Full year"]             # 1st Semester was there already; Summer isn't Blackbaud's
    made = next(t for t in fake.terms if t["name"] == f"{label} Full year")
    assert made["start_at"].startswith(f"{y}-07-01T00:00:00") and made["end_at"].startswith(f"{y + 1}-06-30T23:59:00")
    assert r.get_json()["config"]["terms"][label] == {"Full year": made["id"], "1st Semester": 77}
    again = admin.post("/api/blackbaud/terms", {"year": label, "names": ["Full year"], "confirm": True}).get_json()
    assert again["made"] == [] and len(fake.terms) == 2                 # never made twice


# --- Courses & rosters ----------------------------------------------------------------------------------------


def test_compare_apply_compare_again_and_undo(bbapp, fake, admin):
    school_data(bbapp, fake)
    connect(bbapp, admin)
    y = year(bbapp)
    assert admin.post("/api/rosters/compare", {"year": y}).status_code == 409   # no Canvas term chosen yet
    admin.post("/api/blackbaud/config", {"changes": {"terms": {y: {"Full year": 77}}}})
    plan = admin.post("/api/rosters/compare", {"year": y}).get_json()
    assert plan["student_id"] == "user_id"
    k = kinds(plan)
    assert sorted(k) == ["course", "drop", "enroll", "link", "section", "teacher"]
    link = k["link"][0]
    assert link["section_id"] == 501 and link["default"]                         # 9 of 11: 82%
    assert [r["label"] for r in k["drop"]] == ["Make Extra Person's enrollment inactive (not in Blackbaud's class)"]
    assert not k["drop"][0]["default"]
    assert k["course"][0]["sis_id"] == f"{y}-CHEM" and k["course"][0]["name"] == "Chemistry"
    assert k["section"][0]["sis_id"] == "bb-701" and k["section"][0]["name"] == "Chemistry (Block 3)"
    assert {r["name"] for r in k["enroll"]} == {"Student 10", "Student 1"}
    assert len(k["teacher"]) == 2 and all(r["user_id"] == ANA for r in k["teacher"])
    assert not plan["problems"]

    # A teacher can't, and nothing has changed in Canvas yet.
    teacher = Person(bbapp, fake, 2003, INSTRUCTOR_ROLE, "dean@school.test", "Dana Dean")
    assert teacher.post(f"/api/rosters/runs/{plan['id']}/apply", {"rows": [r["id"] for r in plan["rows"]]}).status_code == 403
    assert not [w for w in fake.writes if "/sections/" in w[1] or "/courses" in w[1]]

    chosen = [r["id"] for r in plan["rows"] if r["default"]]
    out = admin.post(f"/api/rosters/runs/{plan['id']}/apply", {"rows": chosen}).get_json()
    assert out["left"] == 0 and all(out["applied"][i]["ok"] for i in chosen), out
    writes = [(m, p) for m, p, _ in fake.writes]
    assert ("POST", f"/api/v1/accounts/{ACCOUNT_ID}/courses") in writes
    assert not [w for w in writes if w[0] == "DELETE"]                            # the drop wasn't ticked
    chem = next(c for c in fake.courses.values() if c["course"]["name"] == "Chemistry")
    assert chem["course"]["sis_course_id"] == f"{y}-CHEM" and chem["course"]["enrollment_term_id"] == 77
    assert {(e["user_id"], e["type"]) for e in chem["enrollments"]} == {(1001, "StudentEnrollment"), (ANA, "TeacherEnrollment")}
    assert any(e["user_id"] == 1010 for e in fake.courses[101]["enrollments"])
    assert bbapp.extensions["request_store"].get("rosters_links", y)["map"]["601"]["section"] == 501
    # Applying again makes nothing twice.
    before = len(fake.writes)
    admin.post(f"/api/rosters/runs/{plan['id']}/apply", {"rows": chosen})
    assert len(fake.writes) == before
    # Nothing but reads (and signing in) went to Blackbaud.
    assert all(m == "GET" or p == "/token" for m, p in bbapp.extensions["sky"].calls)

    again = admin.post("/api/rosters/compare", {"year": y}).get_json()
    assert sorted(kinds(again)) == ["drop"]
    # An older comparison can't be applied any more.
    assert admin.post(f"/api/rosters/runs/{plan['id']}/apply", {"rows": chosen}).status_code == 409

    out = admin.post(f"/api/rosters/runs/{plan['id']}/undo", {}).get_json()
    assert out["left"] == 0
    added = [e for c in fake.courses.values() for e in c["enrollments"] if e.get("id", 0) > 5000 and e["id"] < 8000]
    assert added and all(e["enrollment_state"] == "inactive" for e in added)
    assert "601" not in (bbapp.extensions["request_store"].get("rosters_links", y)["map"])
    assert chem["course"]["name"] == "Chemistry"                                     # left in Canvas, never deleted


def test_compare_again_marks_what_is_new_since_last_time(bbapp, fake, admin):
    school_data(bbapp, fake)
    connect(bbapp, admin)
    y = year(bbapp)
    admin.post("/api/blackbaud/config", {"changes": {"terms": {y: {"Full year": 77}}}})
    first = admin.post("/api/rosters/compare", {"year": y}).get_json()
    assert "since" not in first and not any("new" in r for r in first["rows"])
    # Student 2 joins Chemistry in Blackbaud between compares.
    from .fake_sky import person
    for sec in bbapp.extensions["sky"].sections:
        if sec["section"]["lead_section_id"] == 701:
            sec["roster"].append(person(5002, "Student", "2", "s1002@school.test"))
    again = admin.post("/api/rosters/compare", {"year": y}).get_json()
    assert again["since"]["by"] == "Avery Admin"
    new = [r for r in again["rows"] if r["new"]]
    old = [r for r in again["rows"] if not r["new"]]
    assert {r["id"] for r in old} <= {r["id"] for r in first["rows"]} and len(old) == len(first["rows"])
    assert [(r["kind"], r["name"]) for r in new] == [("enroll", "Student 2")], [r["label"] for r in new]


def test_a_dropped_student_is_made_inactive_only_when_ticked(bbapp, fake, admin):
    school_data(bbapp, fake)
    connect(bbapp, admin)
    y = year(bbapp)
    admin.post("/api/blackbaud/config", {"changes": {"terms": {y: {"Full year": 77}}}})
    plan = admin.post("/api/rosters/compare", {"year": y}).get_json()
    link = kinds(plan)["link"][0]["id"]
    drop = kinds(plan)["drop"][0]["id"]
    out = admin.post(f"/api/rosters/runs/{plan['id']}/apply", {"rows": [link, drop]}).get_json()
    assert out["applied"][drop]["ok"]
    assert ("DELETE", f"/api/v1/courses/101/enrollments/{8000 + EXTRA}", {"task": "inactivate"}) in fake.writes
    e = next(e for e in fake.courses[101]["enrollments"] if e["user_id"] == EXTRA)
    assert e["enrollment_state"] == "inactive"
    admin.post(f"/api/rosters/runs/{plan['id']}/undo", {})
    assert e["enrollment_state"] == "active"


def test_a_change_needing_another_is_skipped_without_it(bbapp, fake, admin):
    school_data(bbapp, fake)
    connect(bbapp, admin)
    y = year(bbapp)
    admin.post("/api/blackbaud/config", {"changes": {"terms": {y: {"Full year": 77}}}})
    plan = admin.post("/api/rosters/compare", {"year": y}).get_json()
    section_row = kinds(plan)["section"][0]["id"]
    out = admin.post(f"/api/rosters/runs/{plan['id']}/apply", {"rows": [section_row]}).get_json()
    assert not out["applied"][section_row]["ok"] and "tick it too" in out["applied"][section_row]["message"]
    assert not [w for w in fake.writes if w[0] == "POST" and "/courses" in w[1]]


def test_new_students_get_accounts_only_when_the_school_says_so(bbapp, fake, admin):
    school_data(bbapp, fake)
    sky = bbapp.extensions["sky"]
    newbie = person(5099, "New", "Student", "new@school.test")
    for s in sky.sections[2:]:
        s["roster"].append(newbie)
    connect(bbapp, admin)
    y = year(bbapp)
    admin.post("/api/blackbaud/config", {"changes": {"terms": {y: {"Full year": 77}}}})
    plan = admin.post("/api/rosters/compare", {"year": y}).get_json()
    assert "account" not in kinds(plan) and any("New Student" in p for p in plan["problems"])
    admin.post("/api/blackbaud/config", {"changes": {"new_accounts": True, "auth_provider": "google"}})
    plan = admin.post("/api/rosters/compare", {"year": y}).get_json()
    acct = kinds(plan)["account"][0]
    assert acct["sis_id"] == "5099" and acct["email"] == "new@school.test"
    out = admin.post(f"/api/rosters/runs/{plan['id']}/apply", {"rows": [r["id"] for r in plan["rows"] if r["default"]]}).get_json()
    assert all(v["ok"] for v in out["applied"].values()), out
    made = next(w for w in fake.writes if w[1] == f"/api/v1/accounts/{ACCOUNT_ID}/users")
    assert made[2]["pseudonym[authentication_provider_id]"] == "google" and made[2]["pseudonym[send_confirmation]"] == "false"
    chem = next(c for c in fake.courses.values() if c["course"]["name"] == "Chemistry")
    new_id = next(u["id"] for u in fake.account_users if u.get("sis_user_id") == "5099")
    assert any(e["user_id"] == new_id for e in chem["enrollments"])


def test_home_says_when_blackbaud_changed(bbapp, fake, admin):
    school_data(bbapp, fake)
    connect(bbapp, admin)
    y = year(bbapp)
    admin.post("/api/blackbaud/config", {"changes": {"terms": {y: {"Full year": 77}}}})
    admin.post("/api/rosters/compare", {"year": y})
    assert admin.post("/api/rosters/check", {}).get_json() == {"flagged": False}   # checked just now
    store = bbapp.extensions["request_store"]
    store.update("blackbaud", "watch", lambda d: {**d, "checked_at": 0})
    bbapp.extensions["sky"].changed = bbapp.extensions["sky"].sections[:1]
    assert admin.post("/api/rosters/check", {}).get_json() == {"flagged": True}
    items = admin.get("/api/home").get_json()["items"]
    assert any(i["area"] == "rosters" and "changed" in i["title"] for i in items)


def test_switched_off_or_not_set_up(bbapp, make_app, fake, admin):
    admin.post("/api/settings/admins", {"values": {"features_off": ["blackbaud"]}})
    from insights import settings_store

    with bbapp.app_context():
        settings_store.forget()
    assert admin.get("/api/blackbaud").status_code == 404
    assert 'href="/blackbaud"' not in admin.get("/home").get_data(as_text=True)


# --- Attendance -------------------------------------------------------------------------------------------


def absence(app, **extra):
    from insights.desk import ABSENCES

    doc = {"student_id": 1001, "student_name": "Student 1", "student_email": "s1001@school.test", "start": "2026-12-01",
           "end": "2026-12-02", "reasons": ["College visit"], "status": "active",
           "courses": {"101": {"status": "approved", "name": "Algebra 1"}}, **extra}
    with app.app_context():
        return app.extensions["request_store"].create(ABSENCES, doc)


def test_attendance_is_off_until_an_admin_turns_it_on(bbapp, fake, admin):
    school_data(bbapp, fake)
    connect(bbapp, admin)
    doc_id = absence(bbapp)
    # Off by default: nobody, admins included, can list or record.
    assert admin.get("/api/blackbaud").get_json()["can_record"] is False
    assert admin.get("/api/attendance").status_code == 403
    assert admin.post(f"/api/attendance/{doc_id}", {"excuse_type_id": 3, "confirm": True}).status_code == 403
    assert not bbapp.extensions["sky"].attendance
    # Only an Insights admin turns it on (or off).
    registrar = Person(bbapp, fake, 2003, INSTRUCTOR_ROLE, "dean@school.test", "Dana Dean")
    assert registrar.post("/api/blackbaud/attendance-switch", {"on": True}).status_code == 403
    assert admin.post("/api/blackbaud/attendance-switch", {"on": True}).get_json()["can_record"] is True
    assert admin.get("/api/attendance").status_code == 200
    assert admin.post("/api/blackbaud/attendance-switch", {"on": False}).get_json()["can_record"] is False
    assert admin.get("/api/attendance").status_code == 403


def test_recording_a_planned_absence(bbapp, fake, admin):
    school_data(bbapp, fake)
    connect(bbapp, admin)
    admin.post("/api/blackbaud/attendance-switch", {"on": True})
    doc_id = absence(bbapp)
    sky = bbapp.extensions["sky"]
    d = admin.get("/api/attendance").get_json()
    assert d["me"] is None and [e["id"] for e in d["excuses"]] == [3, 4]
    assert any(a["id"] == doc_id and a["approval"] == "approved" for a in d["absences"])
    r = admin.post(f"/api/attendance/{doc_id}", {"excuse_type_id": 3})
    assert r.status_code == 409 and "Sign in to Blackbaud" in r.get_json()["message"]
    page = connect(bbapp, admin, purpose="me", code="bb-me")
    assert b"Signed in to Blackbaud" in page.data
    assert admin.get("/api/attendance").get_json()["me"]["name"] == "Ari Attendance"
    preview = admin.post(f"/api/attendance/{doc_id}", {"excuse_type_id": 3}).get_json()["preview"]
    assert preview["student"] == "Student 1" and preview["blackbaud_id"] == 5001 and preview["days"] == 2
    assert not sky.attendance                                                         # a preview sends nothing
    r = admin.post(f"/api/attendance/{doc_id}", {"excuse_type_id": 3, "confirm": True})
    assert r.status_code == 200, r.get_json()
    assert sky.attendance == [{"student_user_id": 5001, "begin_date": "2026-12-01T00:00:00", "end_date": "2026-12-02T00:00:00",
                               "excuse_type_id": 3, "excuse_comment": "Planned absence (Insights) · College visit"}]
    assert r.get_json()["absence"]["recorded"]["by"] == "Avery Admin"
    assert admin.post(f"/api/attendance/{doc_id}", {"excuse_type_id": 3, "confirm": True}).status_code == 409
    assert len(sky.attendance) == 1
    # The personal sign-in is kept for an hour at most, and never a refresh token.
    stored = bbapp.extensions["request_store"].get("blackbaud_people", str(TEACHER_ID))
    with bbapp.app_context():
        tok = bb._box().open(stored["sealed"])
    assert "refresh" not in tok and tok["access"] == "bb-access-me"


def test_only_attendance_people_record(bbapp, fake, admin):
    admin.post("/api/blackbaud/attendance-switch", {"on": True})
    teacher = Person(bbapp, fake, 2003, INSTRUCTOR_ROLE, "dean@school.test", "Dana Dean")
    assert teacher.get("/api/attendance").status_code == 403
    from .test_recovery_counseling import name_people

    name_people(bbapp, admin, "absence_viewers", [{"id": 2003, "name": "Dana Dean"}])
    assert teacher.get("/api/attendance").status_code == 200
    assert teacher.post("/api/rosters/compare", {}).status_code == 403
    assert teacher.post("/api/blackbaud/link", {"purpose": "me"}).status_code == 200


# --- Advisories for the planner, and the Scheduler -------------------------------------------------------------


def test_advisories_become_lines_for_the_advisee_import(bbapp, fake, admin):
    connect(bbapp, admin)
    bbapp.extensions["sky"].advisories = [{"section": {"id": 1, "name": "Advisory - Ruiz"}, "roster": [
        person(7001, "Ana", "Ruiz", "ana@school.test", leader=True),
        person(5001, "Student", "1", "s1001@school.test"), person(5002, "Student", "2", "s1002@school.test")]}]
    out = admin.get("/api/blackbaud/advisees").get_json()
    assert out["students"] == 2 and out["text"].splitlines() == ["s1001@school.test\tAna Ruiz", "s1002@school.test\tAna Ruiz"]


def test_scheduler_fills_in_from_blackbaud(bbapp, fake, admin):
    school_data(bbapp, fake)
    connect(bbapp, admin)
    from insights import scheduler

    with bbapp.test_request_context():
        y = scheduler.next_year()
    admin.post("/api/scheduler/setup", {"year": y, "changes": {
        "teachers": [{"id": "ana", "name": "Ana Ruiz"}],
        "courses": [{"id": "chem", "code": "SCI-CHEM", "name": "Chemistry", "teachers": ["ana"]}]}})
    d = admin.post("/api/scheduler/from-blackbaud", {"year": y}).get_json()
    assert d["setup"]["teachers"][0]["email"] == "ana@school.test"
    assert d["setup"]["courses"][0]["bb_code"] == "CHEM" and d["blackbaud"]


def test_courses_and_rosters_is_a_settings_area_once_blackbaud_is_set_up(bbapp, fake, admin):
    keys = [a["key"] for a in admin.get("/api/settings").get_json()["areas"]]
    assert "rosters" in keys
    from .test_recovery_counseling import name_people

    name_people(bbapp, admin, "rosters", [{"id": 2003, "name": "Dana Dean"}])
    registrar = Person(bbapp, fake, 2003, INSTRUCTOR_ROLE, "dean@school.test", "Dana Dean")
    assert registrar.get("/api/blackbaud").get_json()["can_run"]
    assert registrar.get("/api/attendance").status_code == 403


def test_setup_check_reports_blackbaud(bbapp, fake, admin):
    lines = {l["key"]: l for l in admin.get("/api/setup/check").get_json()["lines"]}
    assert lines["blackbaud"]["status"] == "warn" and "step 6" in lines["blackbaud"]["fix"]
    connect(bbapp, admin)
    lines = {l["key"]: l for l in admin.get("/api/setup/check").get_json()["lines"]}
    assert lines["blackbaud"]["status"] == "ok" and "Insights Integration" in lines["blackbaud"]["detail"]


def test_compare_reads_blackbaud_fresh_and_siblings_wait_on_a_suggested_link(bbapp, fake, admin):
    school_data(bbapp, fake)
    sky = bbapp.extensions["sky"]
    # A second Algebra 1 class that Canvas doesn't have yet.
    extra = [person(5050, "New", "Kid", "kid@school.test")]
    sky.sections += [section(603, 603, "ALG1", "Algebra 1", "ALG1-5", 11, "1st Semester", extra),
                     section(604, 603, "ALG1", "Algebra 1", "ALG1-5", 12, "2nd Semester", extra)]
    connect(bbapp, admin)
    y = year(bbapp)
    admin.post("/api/blackbaud/config", {"changes": {"terms": {y: {"Full year": 77}}}})
    plan = admin.post("/api/rosters/compare", {"year": y}).get_json()
    link = kinds(plan)["link"][0]
    sib = next(r for r in kinds(plan)["section"] if r["lead"] == 603)
    assert link["id"] in sib["needs"] and "“Algebra 1”" in sib["label"]
    out = admin.post(f"/api/rosters/runs/{plan['id']}/apply", {"rows": [sib["id"]]}).get_json()
    assert not out["applied"][sib["id"]]["ok"]                       # the link wasn't ticked
    assert not [w for w in fake.writes if w[1] == "/api/v1/courses/101/sections"]
    # A change in Blackbaud shows at the very next compare, not after the cache.
    sky.sections = [s for s in sky.sections if s["section"]["lead_section_id"] != 603]
    plan = admin.post("/api/rosters/compare", {"year": y}).get_json()
    assert not any(r["lead"] == 603 for r in plan["rows"])


def test_admins_find_the_setup_guide_before_any_keys(make_app, fake):
    from insights import desk

    desk.forget_courses()
    app = make_app()   # no Blackbaud keys
    admin = Person(app, fake, TEACHER_ID, ADMIN_ROLE, "head@school.test", "Avery Admin")
    home = admin.get("/home").get_data(as_text=True)
    assert 'href="/blackbaud"' in home
    tool = next(t for t in admin.get("/api/home").get_json()["tools"] if t["key"] == "blackbaud")
    assert tool["href"] == "/blackbaud#setup" and "step by step" in tool["text"]
    d = admin.get("/api/blackbaud").get_json()
    assert d["ready"] is False and d["connection"] is None
    teacher = Person(app, fake, 2003, INSTRUCTOR_ROLE, "dean@school.test", "Dana Dean")
    assert 'href="/blackbaud"' not in teacher.get("/home").get_data(as_text=True)
    # Switched off, nobody sees it.
    admin.post("/api/settings/admins", {"values": {"features_off": ["blackbaud"]}})
    from insights import settings_store

    with app.app_context():
        settings_store.forget()
    assert 'href="/blackbaud"' not in admin.get("/home").get_data(as_text=True)


# --- Getting new courses ready for teachers -----------------------------------------------------------


def ready(bbapp, fake, admin, **cfg):
    school_data(bbapp, fake)
    connect(bbapp, admin)
    y = year(bbapp)
    admin.post("/api/blackbaud/config", {"changes": {"terms": {y: {"Full year": 77}}, **cfg}})
    return y


def test_new_courses_link_to_their_blueprint(bbapp, fake, admin):
    fake.courses = {}
    y = ready(bbapp, fake, admin)
    fake.courses[900] = FakeCanvas.blank_course({"id": 900, "name": "Chemistry Blueprint", "course_code": "CHEM-BP",
                                                 "blueprint": True, "enrollment_term_id": 1})
    assert [b["name"] for b in admin.get(f"/api/blackbaud/choices?year={y}").get_json()["blueprints"]] == ["Chemistry Blueprint"]
    r = admin.post("/api/blackbaud/config", {"changes": {"blueprints": [{"pattern": "^CHEM$", "course_id": 900, "name": "Chemistry Blueprint"}]}})
    assert r.status_code == 200
    plan = admin.post("/api/rosters/compare", {"year": y}).get_json()
    k = kinds(plan)
    bp = k["blueprint"][0]
    assert bp["default"] and k["course"][0]["id"] in bp["needs"] and bp["blueprint_id"] == 900
    assert len(k["sync"]) == 1 and not k["sync"][0]["default"]
    out = admin.post(f"/api/rosters/runs/{plan['id']}/apply", {"rows": [r["id"] for r in plan["rows"] if r["default"]]}).get_json()
    assert all(v["ok"] for v in out["applied"].values()), out
    chem = next(c for c in fake.courses.values() if c["course"]["name"] == "Chemistry")
    assert fake.blueprint_links[900] == [chem["course"]["id"]] and not fake.migrations      # linked, not synced
    body = admin.post(f"/api/rosters/runs/{plan['id']}/teachers", {}).get_json()["messages"][0]["body"]
    assert "arrives when the blueprint is next synced" in body
    # Next time it's already linked: nothing to do.
    assert "blueprint" not in kinds(admin.post("/api/rosters/compare", {"year": y}).get_json())
    admin.post(f"/api/rosters/runs/{plan['id']}/undo", {})
    assert fake.blueprint_links[900] == []


def test_new_courses_copy_last_years_course_and_get_term_dates(bbapp, fake, admin):
    y = ready(bbapp, fake, admin, copy_last_year=True, course_dates=True)
    sky = bbapp.extensions["sky"]
    sky.sections = [s for s in sky.sections if s["section"]["id"] != 702]     # Chemistry: one term only
    fake.courses[300] = FakeCanvas.blank_course({"id": 300, "name": "Chemistry", "course_code": "CHEM", "enrollment_term_id": 66})
    fake.courses[300]["term"] = {"name": "Last year", "start_at": "2020-08-01T00:00:00Z"}
    admin.post("/api/blackbaud/config", {"changes": {"terms": {y: {"Full year": 77}}}})
    plan = admin.post("/api/rosters/compare", {"year": y}).get_json()
    k = kinds(plan)
    course, copy = k["course"][0], k["copy"][0]
    assert course["start_at"] and course["end_at"] and "open" in course["label"]
    assert copy["source_id"] == 300 and "Last year" in copy["label"] and copy["default"]
    out = admin.post(f"/api/rosters/runs/{plan['id']}/apply", {"rows": [r["id"] for r in plan["rows"] if r["default"]]}).get_json()
    assert all(v["ok"] for v in out["applied"].values()), out
    made = next(w for w in fake.writes if w[1] == f"/api/v1/accounts/{ACCOUNT_ID}/courses")
    assert made[2]["course[start_at]"] == course["start_at"] and made[2]["course[restrict_enrollments_to_course_dates]"] == "true"
    new_id = next(c["course"]["id"] for c in fake.courses.values() if c["course"].get("sis_course_id") == course["sis_id"])
    assert ("copy", new_id, "300") in fake.migrations

    # Tell the teacher: a preview first, then once.
    preview = admin.post(f"/api/rosters/runs/{plan['id']}/teachers", {}).get_json()["messages"]
    assert [m["teacher_id"] for m in preview] == [ANA]
    assert f"/courses/{new_id}" in preview[0]["body"] and "copied from “Chemistry”" in preview[0]["body"]
    before = len(fake.messages)
    assert admin.post(f"/api/rosters/runs/{plan['id']}/teachers", {"confirm": True}).get_json() == {"sent": 1, "of": 1}
    assert len(fake.messages) == before + 1 and str(ANA) in fake.messages[-1]["recipients"]
    assert admin.post(f"/api/rosters/runs/{plan['id']}/teachers", {}).get_json()["messages"] == []


def test_blueprint_choices_are_checked(bbapp, fake, admin):
    connect(bbapp, admin)
    r = admin.post("/api/blackbaud/config", {"changes": {"blueprints": [{"pattern": "", "course_id": 9}]}})
    assert r.status_code == 400
    r = admin.post("/api/blackbaud/config", {"changes": {"blueprints": [{"pattern": "(a+)+", "course_id": 9}]}})
    assert r.status_code == 400
