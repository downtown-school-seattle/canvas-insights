"""Veracross (read-only): connecting, what's stored, paging, the roster shape
Insights builds from classes and enrollments, and choosing it over Blackbaud.
Against a fake Veracross (fake_veracross.py)."""

import time

import pytest

from insights import rosters, sis, veracross

from .fake_veracross import ACCOUNTS, API, CLIENT, ROUTE, SECRET, FakeVeracross, enrol, klass, staffer, student
from .test_blackbaud import admin, bbapp  # noqa: F401
from .test_desk import Person


@pytest.fixture
def vc(bbapp):
    with bbapp.test_request_context():
        from insights.planner import _today, year_of

        first = year_of(_today())
    fake = FakeVeracross(first)
    bbapp.extensions["http"].mount(ACCOUNTS, fake)
    bbapp.extensions["http"].mount(API, fake)
    bbapp.extensions["veracross"] = fake
    y = first
    fake.staff = [staffer(900, "Ana", "Ruiz", "ana@school.test"), staffer(901, "Old", "Hand", "old@school.test", "2001-06-30")]
    fake.students = [student(100 + i, "Student", str(i), f"s{i}@school.test", advisor=(900, "Ana Ruiz")) for i in range(1, 4)]
    fake.classes = [klass(5001, y, "ALG1", "Algebra 1", 900, f"{y}-08-25", f"{y + 1}-06-12"),
                    klass(5002, y, "CHEM", "Chemistry", 900, f"{y}-08-25", f"{y + 1}-01-16"),
                    klass(5003, y, "ART", "Studio Art", 900, f"{y + 1}-01-20", f"{y + 1}-06-12", level=2)]
    fake.enrollments = [enrol(1, 5001, 101), enrol(2, 5001, 102), enrol(3, 5001, 103, withdrawn=f"{y}-10-01"),
                        enrol(4, 5002, 101)]
    return fake


def connect(p, **over):
    body = {"route": ROUTE, "client_id": CLIENT, "client_secret": SECRET, **over}
    return p.post("/api/veracross/setup", body)


def choose(p):
    assert p.post("/api/settings/admins", {"values": {"sis": "veracross"}}).status_code == 200


def test_only_admins_connect_and_the_secret_is_never_shown_or_stored_plainly(bbapp, vc, admin, fake):
    teacher = Person(bbapp, fake, 8, "TeacherEnrollment", "t@school.test", "Taylor Teacher")
    assert connect(teacher).status_code == 403
    assert connect(admin, route="not a route").status_code == 400
    bad = connect(admin, client_secret="wrong")
    assert bad.status_code == 400 and "didn't accept" in bad.get_json()["message"]
    ok = connect(admin)
    assert ok.status_code == 200, ok.get_json()
    view = admin.get("/api/veracross/setup").get_json()
    assert view["connection"]["route"] == ROUTE and view["connection"]["client_hint"] == CLIENT[-4:]
    assert SECRET not in str(view) and CLIENT not in str(view)
    with bbapp.test_request_context():
        doc = bbapp.extensions["request_store"].get(veracross.COLLECTION, veracross.CONNECTION)
    assert SECRET not in str(doc) and CLIENT not in str(doc)
    assert admin.post("/api/veracross/disconnect", {}).get_json()["connection"] is None


def test_scopes_must_be_approved(bbapp, vc, admin):
    r = connect(admin, scopes="students:list grades:list")
    assert r.status_code == 400


def test_reads_every_page_and_only_ever_reads(bbapp, vc, admin, monkeypatch):
    assert connect(admin).status_code == 200
    vc.students = [student(1000 + i, "S", str(i), f"x{i}@school.test") for i in range(25)]
    monkeypatch.setattr(veracross, "PAGE", 10)
    with bbapp.test_request_context():
        found = veracross.VeracrossProvider().students()
    assert len(found) == 25
    pages = [c for c in vc.calls if c[1].endswith("/students")]
    assert [c[2]["X-Page-Number"] for c in pages] == ["1", "2", "3"] and all(c[2]["X-Page-Size"] == "10" for c in pages)
    assert {m for m, path, _ in vc.calls if "/v3/" in path} == {"GET"}


def test_one_token_an_hour(bbapp, vc, admin):
    assert connect(admin).status_code == 200
    n = len(vc.tokens)
    with bbapp.test_request_context():
        veracross.forget_cache()
        veracross.VeracrossProvider().students()
        veracross.forget_cache()
        veracross.VeracrossProvider().students()
        assert len(vc.tokens) == n + 1
        bbapp.extensions["veracross_token"]["expires_at"] = time.time() + 60
        veracross.forget_cache()
        veracross.VeracrossProvider().students()
    assert len(vc.tokens) == n + 2


def test_rosters_come_out_in_the_same_shape_as_blackbaud(bbapp, vc, admin):
    assert connect(admin).status_code == 200
    choose(admin)
    y = vc.first
    with bbapp.test_request_context():
        p = sis.provider()
        assert isinstance(p, veracross.VeracrossProvider) and sis.name() == "Veracross"
        label = p.year_label(f"{y}-{str(y + 1)[-2:]}")
        assert label == str(y)
        secs = {s["id"]: s for s in p.academic_rosters(label, [])}
        alg = secs[5001]
        assert (alg["course"], alg["code"], alg["term"], alg["level"]) == ("Algebra 1", "ALG1", "Full year", "Upper School")
        assert alg["teachers"][0]["email"] == "ana@school.test"
        assert [s["email"] for s in alg["students"]] == ["s1@school.test", "s2@school.test", "s3@school.test"]
        assert alg["students"][2]["left"] == f"{y}-10-01"
        assert secs[5002]["term"] != "Full year" and secs[5002]["term_id"] in {t["id"] for t in p.terms(label)}
        assert {lv["name"] for lv in p.levels()} == {"Upper School", "Middle School"}
        assert [s["id"] for s in p.academic_rosters(label, [2])] == [5003]
        adv = p.advisories(label, [])
        assert adv[0]["advisors"][0]["email"] == "ana@school.test" and len(adv[0]["students"]) == 3
        assert [u["email"] for u in p.staff()] == ["ana@school.test"]   # the one who left isn't staff any more
        assert rosters.section_sis_id(5001) == "vc-5001"


def test_what_veracross_does_not_do_yet_says_so(bbapp, vc, admin):
    assert connect(admin).status_code == 200
    choose(admin)
    with bbapp.test_request_context():
        assert not sis.supports("meetings") and not sis.supports("lists") and not sis.supports("attendance_write")
        from insights import periods

        assert not periods.on()
        with pytest.raises(sis.SisError):
            sis.provider().meetings("2026-01-01", "2026-01-02")


def test_connection_check_reads_each_thing_once(bbapp, vc, admin):
    assert connect(admin).status_code == 200
    rows = admin.post("/api/veracross/check", {}).get_json()["rows"]
    assert [r["ok"] for r in rows] == [True] * 5
    assert rows[1]["detail"] == "3 classes" and rows[3]["detail"] == "3 students"


def test_roster_watch_counts_changed_enrollments(bbapp, vc, admin):
    assert connect(admin).status_code == 200
    vc.enrollments.append(enrol(9, 5002, 102, modified="2099-01-01T00:00:00Z"))
    with bbapp.test_request_context():
        p = veracross.VeracrossProvider()
        assert p.changed_since(str(vc.first), "2098-01-01T00:00:00Z", []) == 1
