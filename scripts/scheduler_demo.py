"""The scheduler's demo: next year's setup and students for the invented
school in insights/schedule_sample.py, as if the dean had started from this
year's courses and brought in 4-year plans and a file of incoming students."""

from insights import schedule_sample, scheduler


def seed(store) -> None:
    year = scheduler.next_year()
    if store.get(scheduler.SETUP, year):
        return
    teachers = [{"email": "", "host_id": f"F{i + 100}", "max_sections": 6, "max_per_day": 0, "unavailable": [],
                 "prefer_free": [], "home_room": "", "note": "", **t} for i, t in enumerate(schedule_sample.TEACHERS)]
    # The 4-year planner demo's codes, as the codes in the information system,
    # so plans match these courses.
    sis = {"eng9": "E100", "eng10": "E200", "eng11": "E300", "eng12": "E410", "span1": "L101", "span2": "L201",
           "span3": "L301", "advspan": "L401", "alg1": "M100", "geo": "M200", "alg2": "M300", "precalc": "M400",
           "stats": "M450", "phys": "S100", "chem": "S200", "bio": "S300", "world": "H100", "ushist": "H200"}
    courses = []
    for c in schedule_sample.COURSES:
        courses.append({"bb_code": sis.get(c["id"], ""), "term": "Y", "sections_max": c.get("sections", 1), "min_size": 0, "blocks": [],
                        "prefer_blocks": [], "needs": [], "rooms": [], "spread": True, "note": "",
                        **c, "teachers": [{"id": t, "max": 20} for t in c["teachers"]]})
    courses[[c["id"] for c in courses].index("chem")]["note"] = "Blocks 1 and 4 so labs don't need resetting around Biology"
    rooms = [{"capacity": 18, "features": [], "unavailable": [], **r} for r in schedule_sample.ROOMS]
    store.put(scheduler.SETUP, year, {
        "year": year, "blocks": schedule_sample.BLOCKS, "rooms": rooms, "teachers": teachers, "courses": courses,
        "rules": [{**r, "note": "Taught together as a pair"} for r in schedule_sample.RULES],
        "duties": schedule_sample.DUTIES, "pins": [],
        "templates": [{"grade": 9, "requests": [{"course": c, "required": True, "alternates": a}
                                                for c, a in schedule_sample.TRACKS[9]]}],
        "options": {"time_limit": 45, "seniors_first": True, "plan_statuses": ["approved"]},
        "export": {}, "updated_by": "Morgan Dean", "updated_at": ""})
    students = []
    for i, s in enumerate(schedule_sample.students(per_grade=30)):
        first, last = s["name"].split(" ", 1)
        incoming = s["grade"] == 9 and i % 5 == 0
        students.append({"id": s["id"], "name": s["name"], "first_name": first, "last_name": last, "email": "",
                         "host_id": str(4000 + i), "canvas_id": 0, "grade": s["grade"],
                         "source": "import" if incoming else "plan", "incoming": incoming,
                         "requests": [] if incoming and i % 10 == 0 else s["requests"], "unavailable": [], "note": ""})
    setup = {"courses": courses, "blocks": schedule_sample.BLOCKS}
    store.put(scheduler.STUDENTS, year, {"year": year, "students": [scheduler.clean_student(s, setup) for s in students]})


def seed_build(store) -> str:
    """A build of the demo year to look at and adjust by hand (made once;
    runs inside a request, like the Build button)."""
    year = scheduler.next_year()
    seed(store)
    have = [r for r in store.query(scheduler.RUNS, "year", "==", year) if scheduler._space_of(r) == year]
    if have:
        return sorted(have, key=lambda r: r.get("at", ""))[-1]["id"]
    from insights import schedule_solver, schedule_versions

    setup, students = scheduler._setup(year), scheduler._students(year)
    result = schedule_solver.solve(scheduler.problem(setup, students, 10))
    return store.create(scheduler.RUNS, {
        "year": year, "space": year, "draft": "", "version": schedule_versions.keep_head(year), "at": scheduler._now(),
        "by": "Morgan Dean", "name": "First try", "chosen": False, "result": result,
        "students": {s["id"]: {"name": s["name"], "grade": s["grade"]} for s in students}})
