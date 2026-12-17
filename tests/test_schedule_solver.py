"""The master-schedule solver on small problems whose best answer is known."""

import pytest

from insights import schedule_sample, schedule_solver as ss

BLOCKS = [{"id": "1", "day": "A"}, {"id": "2", "day": "A"}, {"id": "3", "day": "B"}, {"id": "4", "day": "B"}]


def problem(**kw):
    base = {"blocks": BLOCKS, "rooms": [], "teachers": [{"id": "t1", "name": "Ana"}, {"id": "t2", "name": "Ben"}],
            "courses": [], "students": [], "options": {"time_limit": 20}}
    base.update(kw)
    return base


def course(cid, teacher="t1", **kw):
    return {"id": cid, "name": cid.title(), "teachers": [teacher], "capacity": 20, **kw}


def student(sid, *courses, **kw):
    return {"id": sid, "name": sid, "requests": [{"course": c} for c in courses], **kw}


def block_of(result, course_id, n=1):
    return next(s["block"] for s in result["sections"] if s["course"] == course_id and s["n"] == n)


def test_singletons_asked_for_together_meet_apart():
    r = ss.solve(problem(courses=[course("art"), course("band", "t2"), course("chem", "t2")],
                         students=[student("s1", "art", "band"), student("s2", "band", "chem"),
                                   student("s3", "art", "chem")]))
    assert r["status"] == "optimal"
    assert len({block_of(r, c) for c in ("art", "band", "chem")}) == 3
    assert r["stats"]["unmet"] == 0 and r["stats"]["students_complete"] == 3
    assert sorted(r["students"]["s1"]["sections"]) == ["art-1", "band-1"]


def test_a_teacher_teaches_one_thing_at_a_time_and_not_when_away():
    teachers = [{"id": "t1", "name": "Ana", "unavailable": ["1", "2"]}]
    r = ss.solve(problem(teachers=teachers, courses=[course("a"), course("b")], students=[student("s1", "a")]))
    assert r["status"] == "optimal"
    assert {block_of(r, "a"), block_of(r, "b")} == {"3", "4"}


def test_a_full_section_turns_students_away_with_the_reason():
    r = ss.solve(problem(courses=[course("lab", capacity=2)],
                         students=[student(f"s{i}", "lab") for i in range(3)]))
    assert r["stats"]["met"] == 2
    unmet = [u for s in r["students"].values() for u in s["unmet"]]
    assert len(unmet) == 1 and "full" in unmet[0]["reason"]


def test_a_second_section_opens_when_demand_needs_it():
    r = ss.solve(problem(courses=[course("lab", capacity=2, sections=1, sections_max=2)],
                         students=[student(f"s{i}", "lab") for i in range(3)]))
    assert r["stats"]["unmet"] == 0
    assert sorted(s["size"] for s in r["sections"]) == [1, 2]


def test_an_alternate_stands_in_when_the_first_choice_cannot_fit():
    # Calculus and Physics are both taught by Ana in block 1 only.
    teachers = [{"id": "t1", "name": "Ana", "unavailable": ["2", "3", "4"]}, {"id": "t2", "name": "Ben"}]
    r = ss.solve(problem(teachers=teachers,
                         courses=[course("eng", "t2"), course("phys", blocks=["1"]), course("stats", "t2")],
                         rules=[{"kind": "same_block", "courses": ["eng", "phys"]}],
                         students=[{"id": "s1", "requests": [
                             {"course": "eng"}, {"course": "phys", "required": False, "alternates": ["stats"]}]}]))
    st = r["students"]["s1"]
    assert st["alternates"] == [{"asked": "phys", "got": "stats"}]
    assert r["stats"]["unmet"] == 0 and r["stats"]["alternates"] == 1


def test_semester_courses_share_a_block_and_a_student_takes_both():
    r = ss.solve(problem(courses=[course("sea", term="S1"), course("half", term="S2"), course("eng", "t2")],
                         rules=[{"kind": "same_block", "courses": ["sea", "half"]}],
                         students=[student("s1", "sea", "half", "eng")]))
    assert block_of(r, "sea") == block_of(r, "half")
    assert r["stats"]["unmet"] == 0


def test_different_block_rule():
    r = ss.solve(problem(courses=[course("bio"), course("chem", "t2")],
                         rules=[{"kind": "different_block", "courses": ["bio", "chem"]}]))
    assert block_of(r, "bio") != block_of(r, "chem")


def test_study_hall_is_covered_and_its_supervisors_do_not_teach_then():
    rooms = [{"id": "r1", "name": "101"}, {"id": "commons", "name": "Commons", "capacity": 60}]
    teachers = [{"id": "t1", "name": "Ana"}, {"id": "t2", "name": "Ben", "max_sections": 0}]
    duties = [{"name": "Study hall", "per_block": 1, "staff": ["t1", "t2"], "max_per_person": 3, "room": "commons"}]
    r = ss.solve(problem(rooms=rooms, teachers=teachers, duties=duties,
                         courses=[course("a"), course("b"), course("c")], students=[student("s1", "a")]))
    assert r["status"] == "optimal" and not r["warnings"]
    by_block = {d["block"]: d["staff"] for d in r["duties"]}
    assert all(len(v) == 1 for v in by_block.values())
    ana_teaches = {s["block"] for s in r["sections"]}
    assert all("t1" not in by_block[b] for b in ana_teaches)
    assert all(s["room"] == "r1" for s in r["sections"])  # the Commons is kept for study hall


def test_pins_and_rooms():
    rooms = [{"id": "lab", "name": "Lab", "features": ["lab"]}, {"id": "r2", "name": "202"}]
    teachers = [{"id": "t1", "name": "Ana", "home_room": "r2"}, {"id": "t2", "name": "Ben"}]
    r = ss.solve(problem(rooms=rooms, teachers=teachers,
                         courses=[course("chem", needs=["lab"]), course("eng", "t2"), course("hist")],
                         pins=[{"course": "eng", "section": 1, "block": "3", "room": "lab"}],
                         students=[student("s1", "chem", "eng")]))
    secs = {s["course"]: s for s in r["sections"]}
    assert secs["eng"]["block"] == "3" and secs["eng"]["room"] == "lab"
    assert secs["chem"]["room"] == "lab" and secs["chem"]["block"] != "3"
    assert secs["hist"]["room"] == "r2"  # Ana's own room


def test_a_locked_student_stays_in_their_section():
    r = ss.solve(problem(courses=[course("geo", sections=2, capacity=5)],
                         students=[student(f"s{i}", "geo") for i in range(4)],
                         locks=[{"student": "s0", "course": "geo", "section": 2}]))
    two = next(s for s in r["sections"] if s["n"] == 2)
    assert "s0" in two["students"]


def test_students_away_for_a_block_are_scheduled_around_it():
    r = ss.solve(problem(courses=[course("a", blocks=["1", "2"])],
                         students=[student("s1", "a", unavailable=["1"])]))
    assert block_of(r, "a") == "2" and r["stats"]["unmet"] == 0


def test_impossible_setups_are_explained_before_solving():
    r = ss.solve(problem(teachers=[{"id": "t1", "name": "Ana", "max_sections": 1}],
                         courses=[course("a"), course("b")]))
    assert r["status"] == "infeasible"
    assert any("Ana" in reason for reason in r["reasons"])
    r = ss.solve(problem(courses=[course("a", blocks=["9"])]))
    assert r["status"] == "error" and "block" in r["message"]
    r = ss.solve(problem(courses=[{"id": "a", "name": "A", "teachers": []}]))
    assert r["status"] == "error" and "teach" in r["message"]


def test_the_sample_school_schedules_well():
    r = ss.solve(schedule_sample.problem(per_grade=8, time_limit=30))
    assert r["status"] in ("optimal", "feasible")
    st = r["stats"]
    assert st["unmet_required"] == 0
    assert st["met"] + st["alternates"] >= 0.95 * st["requests"]
    # Every teacher in one place at a time, every student too.
    seen = set()
    for s in r["sections"]:
        for term in ss.TERMS[s["term"]]:
            assert (s["teacher"], s["block"], term) not in seen
            seen.add((s["teacher"], s["block"], term))
        assert s["size"] <= s["capacity"]
        assert s["room"]
    secs = {s["id"]: s for s in r["sections"]}
    for st in r["students"].values():
        slots = [(secs[i]["block"], t) for i in st["sections"] for t in ss.TERMS[secs[i]["term"]]]
        assert len(slots) == len(set(slots))


def test_big_problems_are_improved_a_few_blocks_at_a_time(monkeypatch):
    monkeypatch.setattr(ss, "DIRECT_LIMIT", 10)
    r = ss.solve(schedule_sample.problem(per_grade=4, time_limit=8))
    assert r["status"] == "feasible"
    assert r["stats"]["unmet_required"] == 0


def test_conflict_matrix_puts_singleton_pairs_first():
    p = problem(courses=[course("a"), course("b", "t2"), course("c", sections=2)],
                students=[student("s1", "a", "b"), student("s2", "a", "c"), student("s3", "a", "c")])
    rows = ss.conflict_matrix(p)
    assert (rows[0]["a"], rows[0]["b"], rows[0]["singletons"]) == ("a", "b", 2)
    assert rows[1]["students"] == 2


@pytest.mark.parametrize("bad", [{"blocks": []}, {"blocks": [{"name": "no id"}]}])
def test_no_blocks(bad):
    r = ss.solve(problem(**bad))
    assert r["status"] == "error"
