"""Advisory planner: next year's advisories, from this year's advisees plus Ravenna's new students, moved
around on a board, with sizes, support plans, pairs and advisor changes shown, and the file Blackbaud's
Advisory Enrollment import takes at the end. Nothing is changed anywhere else."""

import csv
import io

import pytest

from insights import admits, advisory, eap, planner, scheduler

from .fake_canvas import TEACHER_ID
from .test_curriculum import INSTRUCTOR_ROLE
from .test_desk import Person
from .test_recovery_counseling import admin, name_people, rapp, teacher, today  # noqa: F401

PRICE, ORTIZ, PARK = 9101, 9102, 9103
ADVISORS = [{"id": PRICE, "name": "Jordan Price"}, {"id": ORTIZ, "name": "Sam Ortiz"}, {"id": PARK, "name": "Ines Park"}]


@pytest.fixture
def school(rapp, admin, monkeypatch):  # noqa: F811
    """Next year's 10th grade: six of this year's 9th graders, three with each advisor (one with a support plan),
    and one with no advisor; a 12th grader graduating this year; and two new 9th graders from Ravenna."""
    name_people(rapp, admin, "advisors", ADVISORS)
    with rapp.test_request_context():
        this = planner.year_of(today())
        nxt = planner.year_label(this + 1)
        tenth = this + 4                      # in grade 10 next year
        store = rapp.extensions["request_store"]
        names = ["Ana Aspen", "Ben Birch", "Cy Cedar", "Dee Dogwood", "Eli Elm", "Fay Fir", "Gus Gum"]
        amap = {}
        for i, n in enumerate(names):
            sid = 800 + i
            store.put(planner.STUDENTS, str(sid), {"student_id": sid, "name": n, "email": f"s{sid}@school.test", "class_of": tenth,
                                                   "history": [{"course_id": 0, "completed": False}]})
            if i < 6:
                a = ADVISORS[0] if i < 3 else ADVISORS[1]
                amap[str(sid)] = [a]
        store.put(planner.STUDENTS, "900", {"student_id": 900, "name": "Old Senior", "email": "s900@school.test", "class_of": this + 1,
                                            "history": [{"course_id": 0, "completed": False}]})
        store.put(planner.META, "advisees", {"map": amap})
        store.create(eap.CASES, {"student_id": 801, "status": "open"})
    rows = [{"ravenna_id": "101", "name": "Nia New", "grade_n": 9, "host_id": "910001", "status": "new"},
            {"ravenna_id": "102", "name": "Oz Other", "grade_n": 9, "host_id": "", "status": "new"},
            {"ravenna_id": "103", "name": "Wren Went", "grade_n": 9, "host_id": "910003", "status": "withdrew"}]
    monkeypatch.setattr(admits, "incoming_by_grade", lambda label: {9: 2} if label == nxt else None)
    monkeypatch.setattr(admits, "coming", lambda last=None: [r for r in rows if r["status"] != "withdrew"])
    monkeypatch.setattr(scheduler, "_canvas_sis_ids", lambda: {800 + i: f"H{800 + i}" for i in range(6)})
    return nxt


def go(admin, label, body):  # noqa: F811
    r = admin.post("/api/advisory", {"year": label, **body})
    return r


def test_the_plan_starts_from_this_years_advisories_moved_up_a_grade(admin, school):  # noqa: F811
    v = admin.get(f"/api/advisory?year={school}").get_json()
    assert not v["started"] and v["grades"] == [9, 10]
    v = go(admin, school, {"start": True}).get_json()
    by = {s["name"]: s for s in v["students"]}
    assert "Old Senior" not in by                       # graduated by then
    assert by["Nia New"]["new"] and by["Nia New"]["group"] is None and "Wren Went" not in by
    assert by["Gus Gum"]["group"] is None               # no advisor this year: to place
    groups = {g["section"]: g for g in v["groups"]}
    assert set(groups) == {"Price 10", "Ortiz 10"} and groups["Price 10"]["size"] == 3 and groups["Price 10"]["support"] == 1
    assert by["Ben Birch"]["support"] and not by["Ana Aspen"]["support"]
    assert v["summary"]["10"] == {"students": 7, "unplaced": 1, "groups": 2, "over": 0, "broken": 0, "moves": 0}
    # Starting again needs saying so.
    assert go(admin, school, {"start": True}).status_code == 409


def test_moves_stay_in_a_grade_and_show_who_changes_advisor(admin, school):  # noqa: F811
    v = go(admin, school, {"start": True}).get_json()
    g = {x["section"]: x["id"] for x in v["groups"]}
    v = go(admin, school, {"move": {"key": "c:800", "group": g["Ortiz 10"]}}).get_json()
    ana = next(s for s in v["students"] if s["name"] == "Ana Aspen")
    assert ana["moves"] and ana["advisors_now"] == ["Jordan Price"]
    assert go(admin, school, {"move": {"key": "r:101", "group": g["Ortiz 10"]}}).status_code == 400   # a 9th grader
    assert go(admin, school, {"move": {"key": "c:999", "group": g["Ortiz 10"]}}).status_code == 400   # not in the plan
    v = go(admin, school, {"move": {"key": "c:800", "group": None}}).get_json()
    assert next(s for s in v["students"] if s["name"] == "Ana Aspen")["group"] is None


def test_suggestions_keep_pairs_and_spread_support(admin, school):  # noqa: F811
    go(admin, school, {"start": True})
    # 9th grade: two new advisories, a pair to keep apart, then place the new students.
    go(admin, school, {"group_add": {"grade": 9, "advisors": [PARK]}})
    v = go(admin, school, {"group_add": {"grade": 9, "advisors": [PRICE, ORTIZ], "section": "Price-Ortiz 9"}}).get_json()
    assert {g["section"] for g in v["groups"] if g["grade"] == 9} == {"Park 9", "Price-Ortiz 9"}
    go(admin, school, {"pair_add": {"a": "r:101", "b": "r:102", "kind": "apart"}})
    v = go(admin, school, {"place_new": 9}).get_json()
    nia, oz = (next(s for s in v["students"] if s["key"] == k) for k in ("r:101", "r:102"))
    assert nia["group"] and oz["group"] and nia["group"] != oz["group"]
    assert go(admin, school, {"place_new": 9}).status_code == 409          # nobody left to place
    # Breaking the pair is shown, on the cards and in the summary.
    v = go(admin, school, {"move": {"key": "r:102", "group": nia["group"]}}).get_json()
    assert v["summary"]["9"]["broken"] == 1 and next(s for s in v["students"] if s["key"] == "r:102")["pairs"][0]["broken"]
    # A pair across grades isn't one.
    assert go(admin, school, {"pair_add": {"a": "r:101", "b": "c:800", "kind": "apart"}}).status_code == 400
    v = go(admin, school, {"pair_remove": ["r:101", "r:102"]}).get_json()
    assert v["pairs"] == []


def test_suggest_puts_a_student_with_support_where_there_are_fewest():
    people = {"c:1": {"key": "c:1", "name": "A", "grade": 10, "support": True, "new": False},
              "c:2": {"key": "c:2", "name": "B", "grade": 10, "support": False, "new": False},
              "c:3": {"key": "c:3", "name": "C", "grade": 10, "support": True, "new": True},
              "c:4": {"key": "c:4", "name": "D", "grade": 10, "support": False, "new": True}}
    doc = {"groups": [{"id": "g1", "grade": 10}, {"id": "g2", "grade": 10}], "placed": {"c:1": "g1", "c:2": "g2"},
           "pairs": [{"a": "c:4", "b": "c:2", "kind": "together"}]}
    out = advisory.suggest(doc, people, 10, 12)
    assert out == {"c:3": "g2", "c:4": "g2"}


def test_advisories_change_and_only_empty_ones_go(admin, school):  # noqa: F811
    v = go(admin, school, {"start": True}).get_json()
    price = next(g for g in v["groups"] if g["section"] == "Price 10")
    # An advisor leaves: the whole advisory moves to the new one.
    v = go(admin, school, {"group_update": {"id": price["id"], "advisors": [PARK], "section": "Park 10"}}).get_json()
    g = next(x for x in v["groups"] if x["id"] == price["id"])
    assert g["advisor_names"] == ["Ines Park"] and g["size"] == 3
    assert sum(1 for s in v["students"] if s["moves"]) == 3
    assert go(admin, school, {"group_update": {"id": price["id"], "advisors": [12345]}}).status_code == 400   # not an advisor
    assert go(admin, school, {"group_remove": price["id"]}).status_code == 409
    for k in ("c:800", "c:801", "c:802"):
        go(admin, school, {"move": {"key": k, "group": None}})
    v = go(admin, school, {"group_remove": price["id"]}).get_json()
    assert price["id"] not in {x["id"] for x in v["groups"]}


def test_only_admins_and_the_named_list_open_it(rapp, fake, admin, school, monkeypatch):  # noqa: F811
    from insights import settings_store as ss

    t = Person(rapp, fake, 2050, INSTRUCTOR_ROLE, "dss@school.test", "Dana Support")
    assert t.get("/api/advisory").status_code == 403 and t.get("/advisory").status_code == 403
    assert t.post("/api/advisory", {"start": True}).status_code == 403
    real = ss.editor_ids
    monkeypatch.setattr(ss, "editor_ids", lambda area: {2050} if area == advisory.LIST else real(area))
    assert t.get("/api/advisory").status_code == 200
    assert t.get("/api/advisory?year=1999-00").status_code == 400


def test_the_blackbaud_files(admin, school):  # noqa: F811
    v = go(admin, school, {"start": True}).get_json()
    g = {x["section"]: x["id"] for x in v["groups"]}
    go(admin, school, {"config": {"course_code": "ADV{grade}", "duration": "Full Year", "level": "Upper School"}})
    go(admin, school, {"move": {"key": "c:800", "group": g["Ortiz 10"]}})
    go(admin, school, {"group_add": {"grade": 9, "advisors": [PARK], "section": "=Park 9"}})
    v = admin.get(f"/api/advisory?year={school}").get_json()
    park = next(x["id"] for x in v["groups"] if x["grade"] == 9)
    go(admin, school, {"move": {"keys": ["r:101", "r:102"], "group": park}})
    r = admin.get(f"/api/advisory/export.csv?year={school}&file=enrollment")
    assert r.status_code == 200 and r.headers["Cache-Control"] == "no-store" and r.headers["X-Missing-IDs"] == "1"
    rows = list(csv.reader(io.StringIO(r.data.decode())))
    assert rows[0] == ["host_id", "school_year_label", "this_duration", "level_description", "course_code", "section_identifier"]
    first = int(school[:4])
    by = {row[0]: row for row in rows[1:]}
    assert by["H800"] == ["H800", f"{first} - {first + 1}", "Full Year", "Upper School", "ADV10", "Ortiz 10"]
    assert by["910001"][4:] == ["ADV9", "'=Park 9"]       # a section name that looks like a formula stays text
    assert "Oz Other" in admin.get(f"/api/advisory/missing?year={school}").get_json()["missing"]   # no Blackbaud ID yet
    changes = list(csv.reader(io.StringIO(admin.get(f"/api/advisory/export.csv?year={school}&file=changes").data.decode())))
    assert changes[1][:4] == ["Ana Aspen", "10", "Jordan Price", "Sam Ortiz"] and len(changes) == 2
    advs = list(csv.reader(io.StringIO(admin.get(f"/api/advisory/export.csv?year={school}&file=advisors").data.decode())))
    assert ["Ortiz 10", "10", "ADV10", "Sam Ortiz", "4"] in advs
    assert admin.get(f"/api/advisory/export.csv?year={school}&file=grades").status_code == 400


def test_the_plan_keeps_no_names_reasons_or_support_details(rapp, admin, school):  # noqa: F811
    go(admin, school, {"start": True})
    go(admin, school, {"pair_add": {"a": "c:800", "b": "c:801", "kind": "apart", "why": "a fight"}})
    go(admin, school, {"move": {"key": "c:800", "group": None}})
    with rapp.test_request_context():
        stored = str(rapp.extensions["request_store"].get(advisory.PLANS, school))
    assert "a fight" not in stored and "Ana Aspen" not in stored and "support" not in stored
