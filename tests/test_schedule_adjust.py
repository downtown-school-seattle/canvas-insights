"""Adjusting a build by hand: moves are checked against the rules the build
was made with, the build's results are worked out again, and each saved
change is logged with who made it."""

import pytest

from insights import schedule_adjust, schedule_solver

from .test_recovery_counseling import admin, rapp  # noqa: F401
from .test_scheduler import setup_school, year


def problem():
    return schedule_solver.normalize({
        "blocks": [{"id": "1", "name": "Block 1", "day": "A"}, {"id": "2", "name": "Block 2", "day": "A"}, {"id": "3", "name": "Block 3", "day": "B"}],
        "rooms": [{"id": "r1", "name": "101", "capacity": 20}, {"id": "r2", "name": "102", "capacity": 20}],
        "teachers": [{"id": "ana", "name": "Ana"}, {"id": "ben", "name": "Ben", "unavailable": ["3"]}, {"id": "cy", "name": "Cy"}],
        "courses": [
            {"id": "eng", "code": "ENG", "name": "English", "sections": 2, "sections_max": 2, "capacity": 2, "min_size": 1, "teachers": [{"id": "ana"}]},
            {"id": "chem", "code": "CHEM", "name": "Chemistry", "sections": 1, "sections_max": 1, "capacity": 5, "teachers": [{"id": "ben"}], "blocks": ["1", "2"]},
            {"id": "art", "code": "ART", "name": "Art", "sections": 1, "sections_max": 1, "capacity": 5, "teachers": [{"id": "cy"}]},
        ],
        "rules": [], "duties": [{"id": "sh", "name": "Study hall", "per_block": 1, "blocks": ["2"], "staff": ["cy"]}], "pins": [],
        "students": [
            {"id": "a", "name": "Ada", "requests": [{"course": "eng"}, {"course": "chem"}]},
            {"id": "b", "name": "Bo", "requests": [{"course": "eng"}, {"course": "art", "required": False}]},
            {"id": "c", "name": "Cal", "requests": [{"course": "eng"}, {"course": "chem"}], "unavailable": ["2"]},
        ],
    })


def sec(sid, course, n, block, teacher, students, cap, room=""):
    names = {"eng": "English", "chem": "Chemistry", "art": "Art"}
    return {"id": sid, "course": course, "code": course.upper(), "name": names[course], "n": n, "term": "Y", "block": block,
            "teacher": teacher, "teacher_name": teacher.title(), "room": room, "room_name": {"r1": "101", "r2": "102"}.get(room, ""),
            "students": students, "capacity": cap, "size": len(students)}


def result():
    secs = [sec("eng-1", "eng", 1, "1", "ana", ["b"], 2, "r1"), sec("eng-2", "eng", 2, "3", "ana", ["a", "c"], 2, "r1"),
            sec("chem-1", "chem", 1, "1", "ben", ["a", "c"], 5, "r2"), sec("art-1", "art", 1, "3", "cy", [], 5)]
    return {"status": "optimal", "message": "", "sections": secs, "warnings": [], "stats": {"seconds": 3},
            "students": {"a": {"sections": ["chem-1", "eng-2"], "unmet": [], "alternates": []},
                         "b": {"sections": ["eng-1"], "unmet": [{"course": "art", "required": False, "reason": ""}], "alternates": []},
                         "c": {"sections": ["chem-1", "eng-2"], "unmet": [], "alternates": []}},
            "duties": [{"duty": "sh", "name": "Study hall", "block": "2", "staff": ["cy"], "staff_names": ["Cy"], "short": 0}]}


def moves(*m):
    return schedule_adjust._clean_moves(list(m))


def test_a_student_moves_and_the_results_follow():
    p, r = problem(), result()
    # Bo into Art (block 3): a free block, so it's met now.
    out = schedule_adjust.check(p, r, moves({"student": "b", "to": "art-1"}))
    assert out["problems"] == []
    st = out["result"]["students"]["b"]
    assert st["unmet"] == [] and st["sections"] == ["eng-1", "art-1"]
    assert out["result"]["stats"]["unmet"] == 0 and out["result"]["stats"]["students_complete"] == 3
    # The original is untouched (check only looks).
    assert r["students"]["b"]["sections"] == ["eng-1"]


def test_clashes_are_refused_with_the_reason():
    p, r = problem(), result()
    # Ada to English 1 (block 1) clashes with her Chemistry.
    out = schedule_adjust.check(p, r, moves({"student": "a", "from": "eng-2", "to": "eng-1"}))
    assert out["problems"] == ["Ada would have Chemistry 1 and English 1 at once, in Block 1."]
    # Cal can't be in class in block 2; Chemistry moved there takes him out instead (and says so).
    out = schedule_adjust.check(p, r, moves({"section": "chem-1", "block": "3"}))
    assert "Chemistry can only meet in Block 1, Block 2." in out["problems"]
    assert "Ben can't teach in Block 3." in out["problems"]
    # Cy supervises study hall in block 2.
    out = schedule_adjust.check(p, r, moves({"section": "art-1", "block": "2"}))
    assert out["problems"] == ["Cy supervises in Block 2."]
    # Two sections of a course for one student.
    out = schedule_adjust.check(p, r, moves({"student": "b", "to": "eng-2"}))
    assert "Bo would be in two sections of English." in out["problems"]


def test_a_full_section_and_a_small_one_are_allowed_and_said():
    p, r = problem(), result()
    out = schedule_adjust.check(p, r, moves({"student": "b", "from": "eng-1", "to": "eng-2"}))
    assert out["problems"] == []
    assert "English 2 would have 3 students for 2 seats." in out["warnings"]
    assert "English 1 would have 0, below its minimum of 1." in out["warnings"]
    assert "English section 1 has 0, below its minimum of 1." in out["result"]["warnings"]


def test_a_moved_section_leaves_behind_students_who_would_clash():
    p, r = problem(), result()
    # Chemistry to block 2: Cal is away then, so he can't come; Ada can.
    out = schedule_adjust.check(p, r, moves({"section": "chem-1", "block": "2"}))
    assert "Cal can't be in class in Block 2." in out["problems"]
    # English 2 to block 1: Ada and Cal have Chemistry then, so they come out.
    out = schedule_adjust.check(p, r, moves({"section": "eng-2", "block": "1"}))
    assert "Ana would teach English 1 and English 2 at once, in Block 1." in out["problems"]
    p["teachers"].append({"id": "dee", "name": "Dee", "max_sections": 3, "max_per_day": 0, "unavailable": [], "prefer_free": [], "home_room": ""})
    r["sections"][0]["teacher"] = "dee"
    out = schedule_adjust.check(p, r, moves({"section": "eng-2", "block": "1"}))
    assert out["problems"] == []
    assert out["dropped"] == [{"student": "a", "section": "eng-2"}, {"student": "c", "section": "eng-2"}]
    # Their English, and Bo's Art (never met).
    assert out["result"]["stats"]["unmet"] == 3
    assert out["result"]["students"]["a"]["unmet"][0]["course"] == "eng"
    # Its room is taken in block 1 by English 1, so it loses it.
    assert any("no longer has a room" in w for w in out["warnings"])


def test_moves_are_read_carefully():
    with pytest.raises(Exception):
        schedule_adjust._clean_moves([])
    with pytest.raises(Exception):
        schedule_adjust._clean_moves([{"nonsense": 1}])
    assert len(schedule_adjust._clean_moves([{"student": "a", "to": "x"}] * 500)) == schedule_adjust.MAX_MOVES


def test_saving_logs_the_change_and_keeps_the_first_figures(rapp, fake, admin):  # noqa: F811
    y = year(rapp)
    setup_school(admin, y)
    for i in range(6):
        admin.post("/api/scheduler/students", {"year": y, "student": {
            "id": f"s{i}", "name": f"Stu {i} Dent", "grade": 10,
            "requests": [{"course": "eng"}, {"course": "chem"}, {"course": "art", "required": False}]}})
    run = admin.post("/api/scheduler/build", {"year": y, "name": "First try", "time_limit": 10}).get_json()["run"]
    res = run["result"]
    base = f"/api/scheduler/runs/{run['id']}/adjust"
    # Take a student out of Art: checked first (nothing saved), then saved.
    art = next(s for s in res["sections"] if s["course"] == "art")
    sid = art["students"][0]
    look = admin.post(base, {"moves": [{"student": sid, "from": art["id"], "to": ""}]}).get_json()
    assert look["problems"] == [] and look["stats"]["unmet"] == res["stats"]["unmet"] + 1
    assert admin.get(f"/api/scheduler/runs/{run['id']}").get_json()["adjustments"] == []
    out = admin.post(base, {"moves": [{"student": sid, "from": art["id"], "to": ""}], "save": True}).get_json()
    assert out["message"] == f"Took Stu {sid[1]} Dent out of Art 1."
    view = out["run"]
    assert view["result"]["stats"]["unmet"] == res["stats"]["unmet"] + 1
    assert view["original_stats"]["unmet"] == res["stats"]["unmet"]
    assert view["adjustments"][0]["what"] == f"Took Stu {sid[1]} Dent out of Art 1" and view["adjustments"][0]["by"]
    assert admin.get(f"/api/scheduler?year={y}").get_json()["runs"][0]["adjusted"] == 1
    # Put back (an undo): a second change; the first figures stay the build's own.
    back = admin.post(base, {"moves": [{"student": sid, "from": "", "to": art["id"]}], "save": True}).get_json()["run"]
    assert back["result"]["stats"]["unmet"] == res["stats"]["unmet"] and len(back["adjustments"]) == 2
    assert back["original_stats"]["unmet"] == res["stats"]["unmet"]
    # A move that breaks a rule isn't saved.
    eng = [s for s in res["sections"] if s["course"] == "eng"]
    chem = next(s for s in res["sections"] if s["course"] == "chem")
    clash = next((s for s in eng if s["block"] == chem["block"]), None)
    if clash:
        r = admin.post(base, {"moves": [{"student": chem["students"][0], "from": "", "to": clash["id"]}], "save": True})
        assert r.status_code == 400
    # A build with no schedule can't be changed; one that's gone says so.
    assert admin.post("/api/scheduler/runs/nope/adjust", {"moves": [{"student": "a", "to": "b"}]}).status_code == 404
