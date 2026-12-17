"""Scheduler versions and drafts: history, restoring, drafts that don't
touch the main schedule, comparing, and merging back with conflicts."""

import time

from insights import schedule_versions as sv

from .test_curriculum import INSTRUCTOR_ROLE
from .test_desk import Person
from .test_recovery_counseling import admin, name_people, rapp  # noqa: F401
from .test_scheduler import DEAN, setup_school, year


def q(p, url, **params):
    from urllib.parse import urlencode

    return p.get(url + "?" + urlencode(params)).get_json()


def add_students(p, y, draft=""):
    for i in range(6):
        p.post("/api/scheduler/students", {"year": y, "draft": draft, "student": {
            "id": f"s{i}", "name": f"Stu {i} Dent", "grade": 10,
            "requests": [{"course": "eng"}, {"course": "chem"}, {"course": "art", "required": False}]}})


def courses(d):
    return {c["id"]: c for c in d["setup"]["courses"]}


def test_saves_keep_versions_and_restoring_is_a_version_too(rapp, admin):  # noqa: F811
    y = year(rapp)
    setup_school(admin, y)
    v = q(admin, "/api/scheduler/versions", year=y)["versions"]
    assert len(v) == 1 and v[0]["what"] == ["Blocks, Rooms, Teachers, Courses, Rules, Study hall"]
    # The same person a moment later: the same version.
    admin.post("/api/scheduler/setup", {"year": y, "changes": {"rooms": [{"name": "101", "capacity": 25}]}})
    v = q(admin, "/api/scheduler/versions", year=y)["versions"]
    assert len(v) == 1 and "Rooms" in v[0]["what"]
    # Ten minutes on, a new one.
    store = rapp.extensions["request_store"]
    store.put(sv.HEADS, y, {**store.get(sv.HEADS, y), "ts": time.time() - 3600})
    admin.post("/api/scheduler/setup", {"year": y, "changes": {"rooms": []}})
    v = q(admin, "/api/scheduler/versions", year=y)["versions"]
    assert len(v) == 2 and v[1]["parent"] == v[0]["id"]
    assert q(admin, "/api/scheduler", year=y)["setup"]["rooms"] == []
    d = admin.post(f"/api/scheduler/versions/{v[0]['id']}/restore", {}).get_json()
    assert [r["name"] for r in d["setup"]["rooms"]] == ["101"]
    v = q(admin, "/api/scheduler/versions", year=y)["versions"]
    assert v[-1]["what"][-1].startswith("Restored the version of")


def test_a_draft_leaves_the_main_schedule_alone(rapp, admin):  # noqa: F811
    y = year(rapp)
    setup_school(admin, y)
    assert admin.post("/api/scheduler/drafts", {"year": y, "name": ""}).status_code == 400
    add_students(admin, y)
    d = admin.post("/api/scheduler/drafts", {"year": y, "name": "Chem in Block 2"}).get_json()
    draft = d["draft"]["id"]
    assert d["draft"]["name"] == "Chem in Block 2" and d["draft"]["status"] == "open" and len(d["students"]) == 6
    chem = courses(d)["chem"]
    r = admin.post("/api/scheduler/setup", {"year": y, "draft": draft, "changes": {"courses": [
        *[c for c in d["setup"]["courses"] if c["id"] != "chem"], {**chem, "blocks": ["2"], "prefer_blocks": []}]}})
    assert r.status_code == 200 and courses(r.get_json())["chem"]["blocks"] == ["2"]
    assert courses(q(admin, "/api/scheduler", year=y))["chem"]["blocks"] == []                 # main unchanged
    assert courses(q(admin, "/api/scheduler", year=y, draft=draft))["chem"]["blocks"] == ["2"]
    # A build in the draft belongs to the draft, and never to the plan check.
    b = admin.post("/api/scheduler/build", {"year": y, "draft": draft, "time_limit": 10}).get_json()
    assert b["run"]["space"] == f"{y}~{draft}" and b["run"]["version"]
    assert q(admin, "/api/scheduler", year=y)["runs"] == []
    with rapp.test_request_context():
        from insights import scheduler

        assert scheduler.build_for(y) is None
    # Compare: main to the draft.
    c = q(admin, "/api/scheduler/compare", year=y, a="main", b=f"draft:{draft}")
    row = next(x for x in c["changes"] if x["part"] == "courses")
    assert row["label"] == "Chemistry" and {f["label"]: (f["a"], f["b"]) for f in row["fields"]}["Blocks"] == ("–", "Block 2")


def test_merging_with_a_conflict(rapp, fake, admin):  # noqa: F811
    y = year(rapp)
    setup_school(admin, y)
    name_people(rapp, admin, "scheduler", [{"id": DEAN, "name": "Dana Dean"}])
    dean = Person(rapp, fake, DEAN, INSTRUCTOR_ROLE, "dean@school.test", "Dana Dean")
    draft = admin.post("/api/scheduler/drafts", {"year": y, "name": "Bigger English"}).get_json()["draft"]["id"]
    main = q(admin, "/api/scheduler", year=y)
    eng, chem = courses(main)["eng"], courses(main)["chem"]
    # The draft changes English and Chemistry; meanwhile the dean changes Chemistry on the main schedule.
    others = [c for c in main["setup"]["courses"] if c["id"] not in ("eng", "chem")]
    admin.post("/api/scheduler/setup", {"year": y, "draft": draft, "changes": {"courses": [
        {**eng, "capacity": 20}, {**chem, "capacity": 12}, *others]}})
    dean.post("/api/scheduler/setup", {"year": y, "changes": {"courses": [eng, {**chem, "capacity": 10}, *others]}})
    plan = admin.get(f"/api/scheduler/drafts/{draft}/merge").get_json()
    rows = {r["key"]: r for r in plan["rows"]}
    assert set(rows) == {"eng", "chem"} and plan["conflicts"] == 1
    assert rows["eng"]["default"] and not rows["eng"]["conflict"]
    assert rows["chem"]["conflict"] and not rows["chem"]["default"]
    assert rows["chem"]["main"][0]["b"] == "10" and rows["chem"]["draft"][0]["b"] == "12"
    # Take the defaults: English from the draft, Chemistry stays as the dean set it.
    d = admin.post(f"/api/scheduler/drafts/{draft}/merge", {"rows": [r["id"] for r in plan["rows"] if r["default"]]}).get_json()
    assert courses(d)["eng"]["capacity"] == 20 and courses(d)["chem"]["capacity"] == 10
    assert "Merged 1 change" in d["message"]
    v = q(admin, "/api/scheduler/versions", year=y)
    assert any("Merged draft “Bigger English”" in w for x in v["versions"] for w in x["what"])
    assert next(x for x in v["drafts"] if x["id"] == draft)["status"] == "merged"
    # A merged draft can be looked at, not changed.
    r = admin.post("/api/scheduler/setup", {"year": y, "draft": draft, "changes": {"rooms": []}})
    assert r.status_code == 409
    assert admin.get(f"/api/scheduler?year={y}&draft={draft}").status_code == 200
    # Reopened, it can; what the main schedule already has isn't offered again.
    admin.post(f"/api/scheduler/drafts/{draft}", {"status": "open"})
    rows = admin.get(f"/api/scheduler/drafts/{draft}/merge").get_json()["rows"]
    assert [r["key"] for r in rows] == ["chem"]


def test_a_merge_drops_what_points_at_something_gone(rapp, admin):  # noqa: F811
    y = year(rapp)
    setup_school(admin, y)
    draft = admin.post("/api/scheduler/drafts", {"year": y, "name": "No art"}).get_json()["draft"]["id"]
    main = q(admin, "/api/scheduler", year=y)
    admin.post("/api/scheduler/setup", {"year": y, "draft": draft, "changes": {
        "courses": [c for c in main["setup"]["courses"] if c["id"] != "art"]}})
    rows = admin.get(f"/api/scheduler/drafts/{draft}/merge").get_json()["rows"]
    # Removing Art also removed the rule about it, in the draft.
    assert {(r["part"], r["kind"]) for r in rows} == {("courses", "removed"), ("rules", "removed")}
    art = next(r for r in rows if r["part"] == "courses")
    d = admin.post(f"/api/scheduler/drafts/{draft}/merge", {"rows": [art["id"]]}).get_json()
    assert "art" not in courses(d) and d["setup"]["rules"] == []      # the rule went with it


def test_comparing_two_builds(rapp, admin):  # noqa: F811
    y = year(rapp)
    setup_school(admin, y)
    add_students(admin, y)
    first = admin.post("/api/scheduler/build", {"year": y, "name": "First", "time_limit": 10}).get_json()["run"]
    main = q(admin, "/api/scheduler", year=y)
    chem = courses(main)["chem"]
    admin.post("/api/scheduler/setup", {"year": y, "changes": {"courses": [
        *[c for c in main["setup"]["courses"] if c["id"] != "chem"], {**chem, "blocks": ["2"], "prefer_blocks": []}]}})
    second = admin.post("/api/scheduler/build", {"year": y, "name": "Second", "time_limit": 10}).get_json()["run"]
    assert first["version"] != second["version"]
    c = q(admin, "/api/scheduler/compare", year=y, a=f"build:{first['id']}", b=f"build:{second['id']}")
    assert c["a"]["label"] == "Build “First”"
    assert any(x["part"] == "courses" and x["label"] == "Chemistry" for x in c["changes"])
    chem = next(s for s in c["builds"]["sections"] if s["label"].startswith("Chemistry"))
    assert "block" in chem["changed"] and chem["a"]["block"] == "Block 1" and chem["b"]["block"] == "Block 2"
    assert [r["label"] for r in c["builds"]["stats"]][0] == "Requests met"
    assert any(cell["moved"] for row in c["builds"]["grid"] for cell in row["b"])


def test_drafts_need_the_scheduler(rapp, fake, admin):  # noqa: F811
    y = year(rapp)
    teacher = Person(rapp, fake, DEAN, INSTRUCTOR_ROLE, "dean@school.test", "Dana Dean")
    assert teacher.post("/api/scheduler/drafts", {"year": y, "name": "x"}).status_code == 403
    assert teacher.get(f"/api/scheduler/versions?year={y}").status_code == 403
    assert admin.get(f"/api/scheduler?year={y}&draft=nope!").status_code == 400
    assert admin.get(f"/api/scheduler?year={y}&draft=abcdef123456").status_code == 404
