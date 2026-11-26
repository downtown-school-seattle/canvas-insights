"""Differentiation tags managed for the whole school: active courses, and
renaming, merging, deleting and creating a tag in every course."""

from datetime import datetime, timedelta, timezone

from .fake_canvas import COURSE_ID, SECOND_COURSE_ID
from .test_support import csrf, sflow, sign_in, support_app  # noqa: F401 - fixtures

ALGEBRA, CHEM = COURSE_ID, SECOND_COURSE_ID


def post(sflow, path, token, **body):
    return sflow.client.post(path, json=body, headers={"X-CSRF-Token": token})


def tag(data, label):
    return next((t for t in data["tags"] if t["label"] == label), None)


def end_chemistry(fake):
    fake.courses[CHEM]["course"]["end_at"] = (datetime.now(timezone.utc) - timedelta(days=3)).isoformat()


def override(app, **values):
    from insights import settings_store

    app.extensions["request_store"].put("app_settings", "school", {"overrides": values})
    with app.app_context():
        settings_store.forget()


def test_ended_courses_dont_need_tags(sflow, fake):
    end_chemistry(fake)
    sign_in(sflow)
    data = sflow.client.get("/api/support/tags").get_json()
    ext = tag(data, "Extended time")
    by_id = {s["student_id"]: s for s in ext["students"]}
    assert by_id[1011]["missing_from"] == []  # Chemistry has ended
    assert by_id[1006]["missing_from"] == [ALGEBRA]
    assert data["courses_not_needing"][0]["course_id"] == CHEM
    assert data["courses_not_needing"][0]["why"].startswith("Ended ")
    grid = sflow.client.get("/api/support/students/1003").get_json()["tag_grid"]
    chem = next(c for c in grid["courses"] if c["course_id"] == CHEM)
    assert chem["not_needed"].startswith("Ended ")


def test_schools_can_count_every_course_or_skip_some(sflow, fake, support_app):
    end_chemistry(fake)
    override(support_app, diff_tags_active_only=False)
    sign_in(sflow)
    ext = tag(sflow.client.get("/api/support/tags").get_json(), "Extended time")
    assert {s["student_id"]: s for s in ext["students"]}[1011]["missing_from"] == [CHEM]
    override(support_app, diff_tags_active_only=False, diff_tags_skip_pattern="^SCI")
    ext = tag(sflow.client.get("/api/support/tags").get_json(), "Extended time")
    assert {s["student_id"]: s for s in ext["students"]}[1011]["missing_from"] == []


def test_rename_everywhere_and_merge(sflow, fake):
    sign_in(sflow)
    token = csrf(sflow)
    ext = tag(sflow.client.get("/api/support/tags").get_json(), "Extended time")
    r = post(sflow, "/api/support/tags/rename", token, key=ext["key"], name="Extra time")
    assert r.status_code == 200, r.get_json()
    out = r.get_json()
    assert all(x["ok"] for x in out["results"]) and len(out["results"]) == 2
    assert tag(out, "Extra time") and not tag(out, "Extended time")
    assert ("PUT", "/api/v1/groups/901", {"name": "Extra time"}) in fake.writes
    assert ("PUT", "/api/v1/group_categories/81", {"name": "Extra time"}) in fake.writes  # a tag on its own
    # Renaming a tag in a set renames only the tag; onto an existing name, it merges.
    lvl2 = tag(out, "Reading support: Level 2")
    r = post(sflow, "/api/support/tags/rename", token, key=lvl2["key"], name="Level 1")
    res = r.get_json()["results"][0]
    assert res["ok"] and res["merged"]
    assert ("POST", "/api/v1/groups/902/memberships", {"user_id": "1008"}) in fake.writes
    assert ("DELETE", "/api/v1/groups/903", {}) in fake.writes
    assert not any(p == "/api/v1/group_categories/82" for _, p, _ in fake.writes)  # Level 1 is still in it
    lvl1 = tag(r.get_json(), "Reading support: Level 1")
    assert any(s["student_id"] == 1008 for s in lvl1["students"])
    # And the student list reads the new names without asking Canvas again.
    rows = {s["student_id"]: s for s in sflow.client.get("/api/support/students").get_json()["students"]}
    assert "Extra time" in rows[1003]["tags"]


def test_rename_a_set(sflow, fake):
    sign_in(sflow)
    r = post(sflow, "/api/support/tags/rename-set", csrf(sflow), set="Reading support", new_set="Literacy")
    assert r.get_json()["results"][0]["ok"]
    assert tag(r.get_json(), "Literacy: Level 1")
    assert post(sflow, "/api/support/tags/rename-set", csrf(sflow), set="Nope", new_set="X").status_code == 400


def test_delete_everywhere_needs_the_course_count(sflow, fake):
    sign_in(sflow)
    token = csrf(sflow)
    ext = tag(sflow.client.get("/api/support/tags").get_json(), "Extended time")
    assert ext["course_count"] == 2
    assert post(sflow, "/api/support/tags/delete", token, key=ext["key"], confirm=1).status_code == 400
    assert not fake.writes
    r = post(sflow, "/api/support/tags/delete", token, key=ext["key"], confirm=2)
    assert all(x["ok"] for x in r.get_json()["results"])
    assert ("DELETE", "/api/v1/groups/901", {}) in fake.writes
    assert ("DELETE", "/api/v1/group_categories/81", {}) in fake.writes
    assert ("DELETE", "/api/v1/group_categories/85", {}) in fake.writes
    assert not tag(r.get_json(), "Extended time")


def test_create_in_every_course_that_needs_it(sflow, fake):
    end_chemistry(fake)
    sign_in(sflow)
    token = csrf(sflow)
    r = post(sflow, "/api/support/tags/create", token, set="", name="Peer tutor")
    assert [x["course_id"] for x in r.get_json()["results"]] == [ALGEBRA]  # not the ended course
    assert tag(r.get_json(), "Peer tutor")
    assert post(sflow, "/api/support/tags/create", token, set="", name="Peer tutor").status_code == 400
    assert post(sflow, "/api/support/tags/create", token, name=" ").status_code == 400


def test_one_course_refusing(sflow, fake):
    sign_in(sflow)
    fake.forbid_writes = {CHEM}
    ext = tag(sflow.client.get("/api/support/tags").get_json(), "Extended time")
    res = {x["course_id"]: x for x in post(sflow, "/api/support/tags/rename", csrf(sflow), key=ext["key"], name="Extra").get_json()["results"]}
    assert res[ALGEBRA]["ok"] and not res[CHEM]["ok"] and "permission" in res[CHEM]["message"]


def test_central_changes_need_the_token(sflow, fake):
    sign_in(sflow)
    assert post(sflow, "/api/support/tags/delete", "wrong", key="extended time", confirm=2).status_code == 400
    assert not fake.writes
