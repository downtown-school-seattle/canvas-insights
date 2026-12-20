"""Course rollover: what next year's courses start with, alongside Courses & rosters."""

from insights import rollover

from .fake_canvas import FakeCanvas, TEACHER_ID
from .test_blackbaud import admin, bbapp, kinds, ready  # noqa: F401
from .test_curriculum import INSTRUCTOR_ROLE
from .test_desk import Person


def _last_year(fake):
    fake.courses[300] = FakeCanvas.blank_course({"id": 300, "name": "Chemistry", "course_code": "CHEM", "enrollment_term_id": 66,
                                                 "start_at": "2025-08-25T00:00:00Z", "end_at": "2026-06-10T00:00:00Z"})
    fake.courses[300]["term"] = {"name": "Last year", "start_at": "2025-08-25T00:00:00Z"}


def _apply(admin, plan):
    out = admin.post(f"/api/rosters/runs/{plan['id']}/apply", {"rows": [r["id"] for r in plan["rows"] if r["default"]]}).get_json()
    assert all(v["ok"] for v in out["applied"].values()), out


def test_courses_and_rosters_copies_with_moved_dates_and_rollover_follows_it(bbapp, fake, admin):
    y = ready(bbapp, fake, admin, copy_last_year=True, course_dates=True)
    sky = bbapp.extensions["sky"]
    sky.sections = [s for s in sky.sections if s["section"]["id"] != 702]
    _last_year(fake)
    plan = admin.post("/api/rosters/compare", {"year": y}).get_json()
    assert kinds(plan)["copy"][0]["source_id"] == 300
    _apply(admin, plan)
    new_id = next(c["course"]["id"] for c in fake.courses.values() if c["course"]["name"] == "Chemistry" and c["course"]["id"] != 300)
    form = fake.migration_forms[-1]
    # The new course opens with its Blackbaud term, so last year's dates move to it.
    assert form["date_shift_options[shift_dates]"] == "true" and form["date_shift_options[old_start_date]"] == "2025-08-25"
    assert form["date_shift_options[new_start_date]"]
    store = bbapp.extensions["request_store"]
    assert store.get(rollover.COPIES, str(new_id))["via"] == "rosters"

    page = admin.get(f"/api/rollover?year={y}").get_json()
    chem = next(c for c in page["courses"] if c["id"] == new_id)
    assert chem["state"] == "copied" and "dates moved" in chem["copy"]["dates"]
    # Never copied twice: Courses & rosters won't offer it again.
    assert "copy" not in kinds(admin.post("/api/rosters/compare", {"year": y}).get_json())


def test_teachers_choose_first(bbapp, fake, admin):
    y = ready(bbapp, fake, admin, copy_last_year=True)
    sky = bbapp.extensions["sky"]
    sky.sections = [s for s in sky.sections if s["section"]["id"] != 702]
    _last_year(fake)
    assert admin.post("/api/rollover/settings", {"year": y, "ask": True, "deadline": "2099-08-20"}).status_code == 200
    plan = admin.post("/api/rosters/compare", {"year": y}).get_json()
    assert "copy" not in kinds(plan)          # teachers choose first: the new course is left empty
    _apply(admin, plan)
    made = sorted([c["course"] for c in fake.courses.values() if c["course"].get("enrollment_term_id") == 77],
                  key=lambda c: c["course_code"] != "CHEM")
    assert made[0]["course_code"] == "CHEM", made
    page = admin.get(f"/api/rollover?year={y}").get_json()  # also notes who teaches what, for Home
    first = next(c for c in page["courses"] if c["id"] == made[0]["id"])
    assert first["state"] == "empty" and first["default"]["id"] == 300

    teacher = Person(bbapp, fake, TEACHER_ID, INSTRUCTOR_ROLE, "t@school.test", "Taylor Teacher")
    items = teacher.get("/api/home").get_json()["items"]
    assert any(i["area"] == "rollover" and y in i["title"] for i in items)
    mine = teacher.get(f"/api/rollover?year={y}").get_json()
    assert not mine["manage"] and {c["id"] for c in mine["courses"]} >= {made[0]["id"]}
    assert 300 in [s["id"] for s in mine["sources"]]
    # Their own earlier course, copied straight away; a second course left blank.
    r = teacher.post("/api/rollover/copy-mine", {"year": y, "course_id": made[0]["id"], "source_id": 300})
    assert r.status_code == 200, r.get_json()
    assert fake.migrations[-1] == ("copy", made[0]["id"], "300")
    assert teacher.post("/api/rollover/copy-mine", {"year": y, "course_id": made[0]["id"], "source_id": 300}).status_code == 409
    assert teacher.post("/api/rollover/settings", {"year": y, "ask": False}).status_code == 403
    if len(made) > 1:
        teacher.post("/api/rollover/choice", {"year": y, "course_id": made[1]["id"], "source_id": 0})
        out = admin.post("/api/rollover/copy", {"year": y, "course_ids": [c["id"] for c in made]}).get_json()
        assert not out["copied"] and len(out["skipped"]) == len(made)
    else:
        out = admin.post("/api/rollover/copy", {"year": y, "course_ids": [made[0]["id"]]}).get_json()
        assert not out["copied"] and "already" in out["skipped"][0]["why"]


def test_a_failed_copy_can_be_tried_again(bbapp, fake, admin):
    y = ready(bbapp, fake, admin)
    _last_year(fake)
    fake.courses[401] = FakeCanvas.blank_course({"id": 401, "name": "Chemistry", "course_code": "CHEM", "enrollment_term_id": 77,
                                                 "workflow_state": "unpublished"})
    fake.migration_states[1] = "failed"
    out = admin.post("/api/rollover/copy", {"year": y, "course_ids": [401]}).get_json()
    assert [c["course_id"] for c in out["copied"]] == [401]
    page = admin.get(f"/api/rollover?year={y}").get_json()
    assert next(c for c in page["courses"] if c["id"] == 401)["state"] == "failed"
    assert any(i["area"] == "rollover" and "failed" in i["title"] for i in admin.get("/api/home").get_json()["items"])
    fake.migration_states[2] = "completed"
    again = admin.post("/api/rollover/copy", {"year": y, "course_ids": [401]}).get_json()
    assert again["copied"], again
