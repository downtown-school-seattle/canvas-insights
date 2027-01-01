import re

import pytest

from .conftest import Flow, https_client

CLAIM = "https://purl.imsglobal.org/spec/lti/claim/"
SUPPORT_LAUNCH = {
    CLAIM + "target_link_uri": "https://tool.test/lti/launch?view=support",
    CLAIM + "custom": {"canvas_course_id": "$Canvas.course.id", "canvas_user_id": "7", "canvas_root_account_id": "1"},
    CLAIM + "roles": ["http://purl.imsglobal.org/vocab/lis/v2/institution/person#Administrator"],
    CLAIM + "context": None,
    "email": "Taylor@School.test",
}


@pytest.fixture
def support_app(make_app):
    from insights import school

    school.forget_all()
    yield make_app()
    school.forget_all()


@pytest.fixture
def sflow(support_app, fake):
    return Flow(https_client(support_app), fake)


def sign_in(sflow):
    resp = sflow.launch(**SUPPORT_LAUNCH)
    assert resp.status_code == 200, resp.data
    target = re.search(rb'url=([^"]+)"', resp.data).group(1).decode()
    assert target == "/oauth/start?next=home"
    resp = sflow.client.get(target)
    state = re.search(r"state=([^&]+)", resp.headers["Location"]).group(1)
    resp = sflow.client.get(f"/oauth/callback?code=good-code&state={state}")
    assert resp.status_code == 302 and resp.headers["Location"] == "/home?launch=1"


def test_support_team_member_reaches_the_page(sflow):
    sign_in(sflow)
    page = sflow.client.get("/support")
    assert page.status_code == 200
    assert b"Student support" in page.data


def test_canvas_permissions_decide_what_it_shows(sflow, fake):
    # No access list: someone whose Canvas role can't list the school's
    # courses gets a plain explanation instead of data.
    fake.forbid_path = "/accounts/1/courses"
    sign_in(sflow)
    resp = sflow.client.get("/api/support/students")
    assert resp.status_code == 403
    assert "read all courses" in resp.get_json()["message"]


def test_course_launch_does_not_open_support(flow, client):
    flow.full()
    assert client.get("/support").status_code == 401
    assert client.get("/api/support/students").status_code == 403


def test_school_list_combines_courses(sflow, fake):
    sign_in(sflow)
    data = sflow.client.get("/api/support/students").get_json()
    assert data["course_count"] == 2 and data["skipped"] == []
    rows = {r["name"]: r for r in data["students"]}
    assert len(rows) == 18

    devon = rows["Devon Dogwood"]  # struggling in Algebra only
    assert devon["course_count"] == 2 and devon["flagged_courses"] == 1
    assert {f["key"] for f in devon["flags"]} >= {"missing", "low_grade"}
    assert all(f["courses"] == ["Algebra 1"] for f in devon["flags"])
    assert devon["lowest_grade"] == 58.9 and devon["lowest_course"] == "Algebra 1"
    assert devon["tags"] == ["Extended time"]  # same tag in both courses, listed once

    gray = rows["Gray Ginkgo"]  # struggling in Chemistry only
    low = next(f for f in gray["flags"] if f["key"] == "low_grade")
    assert low["courses"] == ["Chemistry"]
    assert gray["recent_missing"] >= 3

    # Most concerning first: a low grade outranks a dip in scores.
    concern = [r["concern"] for r in data["students"]]
    assert concern == sorted(concern, reverse=True)
    assert devon["concern"] > 0 and data["students"][-1]["concern"] == 0
    assert "Extended time" in data["tags"]
    # The tags are written down for the booking form, which students can't read them for.
    from insights import accommodation_tags
    store = sflow.client.application.extensions["request_store"]
    cat = accommodation_tags.catalog(store)
    ext = next(t for t in cat["tags"] if t["label"].endswith("Extended time"))
    holders = store.get(accommodation_tags.COLLECTION, accommodation_tags.HOLDERS)["students"]
    assert any(ext["key"] in keys for keys in holders.values()) and ext["students"] >= 1 and cat["read_by"]
    # No comment text in the list.
    assert "feedback" not in data["students"][0]


def test_student_detail_across_courses(sflow):
    sign_in(sflow)
    sflow.client.get("/api/support/students")
    data = sflow.client.get("/api/support/students/1006").get_json()["student"]
    assert [c["name"] for c in data["courses"]] == ["Chemistry", "Algebra 1"]  # flagged course first
    chem = data["courses"][0]
    assert chem["current_score"] == 62.5 and chem["flags"]
    assert any(r["missing"] for r in chem["feedback"])
    assert sflow.client.get("/api/support/students/424242").status_code == 404


def test_school_is_read_once_then_kept_for_a_while(sflow, fake):
    sign_in(sflow)
    sflow.client.get("/api/support/students")
    fake.calls.clear()
    sflow.client.get("/api/support/students")
    sflow.client.get("/api/support/students/1003")
    assert fake.calls == []
    sflow.client.get("/api/support/students?refresh=1")
    assert any("/accounts/1/courses" in c for c in fake.calls)


def test_courses_outside_the_current_term_are_left_out(sflow, fake):
    from datetime import datetime, timedelta, timezone

    past = datetime.now(timezone.utc) - timedelta(days=400)
    fake.courses[102]["term"] = {"name": "Last year", "start_at": past.isoformat(), "end_at": (past + timedelta(days=200)).isoformat()}
    sign_in(sflow)
    data = sflow.client.get("/api/support/students").get_json()
    assert data["course_count"] == 1


def test_canvas_config_has_the_support_menu_link(client):
    import json

    config = json.loads(client.get("/lti/config.json").data)
    menu = [p for p in config["extensions"][0]["settings"]["placements"] if p["placement"] == "global_navigation"]
    nav = next(p for p in menu if p["target_link_uri"].endswith("/lti/launch?view=support"))
    assert nav["text"] == "Insights" and nav["visibility"] == "members" and nav["icon_url"].endswith("/static/support-icon.svg")
    assert nav["icon_svg_path_64"].startswith("M")
    from insights.lti import SUPPORT_ICON_PATH

    assert SUPPORT_ICON_PATH in client.get("/static/support-icon.svg").get_data(as_text=True)
    assert config["custom_fields"]["canvas_root_account_id"] == "$Canvas.root_account.id"


def test_serious_flags_outrank_a_dip_in_scores():
    from insights.school import concern_order, summary

    def rec(name, flags, score):
        return {"student_id": 1, "name": name, "sortable_name": name, "tags": set(),
                "courses": [{"name": "Course", "current_score": score, "recent_missing": 0, "missing": 0, "late": 0,
                             "flags": [{"key": k} for k in flags]}]}

    dipping = summary(rec("Dip", ["declining"], 94))
    dipping["concern"] *= 3  # even dipping in three courses...
    failing = summary(rec("Low", ["low_grade"], 34))
    assert sorted([dipping, failing], key=concern_order)[0]["name"] == "Low"  # ...ties, and the lower grade wins
    both = summary(rec("Both", ["declining", "low_grade"], 60))
    assert [f["key"] for f in both["flags"]] == ["low_grade", "declining"]


def test_terms_are_listed_and_can_be_picked(sflow):
    sign_in(sflow)
    data = sflow.client.get("/api/support/students").get_json()
    assert {t["name"] for t in data["terms"]} == {"2026-27", "2026-27 Fall Semester"}
    assert data["term_course_count"] == 2

    chem = sflow.client.get("/api/support/students?term=2026-27 Fall Semester").get_json()
    assert chem["term_course_count"] == 1
    rows = {r["name"]: r for r in chem["students"]}
    assert len(rows) == 13  # only Chemistry's students
    assert rows["Devon Dogwood"]["flags"] == [] and rows["Devon Dogwood"]["course_count"] == 1


def test_default_term_is_never_included(sflow, fake):
    from datetime import datetime, timedelta, timezone

    fake.courses[102]["term"] = {"name": "Default Term", "start_at": None, "end_at": None}
    sign_in(sflow)
    assert sflow.client.get("/api/support/students").get_json()["course_count"] == 1

    # Even when no dated term is in progress (summer), it stays out.
    from insights import school

    school.forget_all()
    past = datetime.now(timezone.utc) - timedelta(days=400)
    fake.courses[101]["term"] = {"name": "Last year", "start_at": past.isoformat(), "end_at": (past + timedelta(days=200)).isoformat()}
    data = sflow.client.get("/api/support/students").get_json()
    assert data["course_count"] == 0 and data["students"] == []


# --- Managing differentiation tags ------------------------------------------------


def csrf(sflow):
    page = sflow.client.get("/support").get_data(as_text=True)
    return re.search(r'name="csrf-token" content="([^"]+)"', page).group(1)


def change(sflow, student, token, **body):
    return sflow.client.post(f"/api/support/students/{student}/tags", json=body, headers={"X-CSRF-Token": token})


def test_student_page_shows_tags_course_by_course(sflow):
    sign_in(sflow)
    grid = sflow.client.get("/api/support/students/1003").get_json()["tag_grid"]
    assert [c["name"] for c in grid["courses"]] == ["Algebra 1", "Chemistry"]
    ext = next(t for t in grid["tags"] if t["label"] == "Extended time")
    assert sorted(ext["in"]) == [101, 102]


def test_catalog_shows_where_each_student_is_missing_a_tag(sflow):
    sign_in(sflow)
    data = sflow.client.get("/api/support/tags").get_json()
    ext = next(t for t in data["tags"] if t["label"] == "Extended time")
    by_id = {s["student_id"]: s for s in ext["students"]}
    assert by_id[1006]["missing_from"] == [101]  # tagged in Chemistry, not Algebra
    assert by_id[1011]["missing_from"] == [102]
    assert by_id[1002]["missing_from"] == []  # only takes Algebra
    assert ext["gaps"] == 2
    assert any(t["label"] == "Reading support: Level 1" for t in data["tags"])


def test_adding_a_tag_uses_the_existing_one_or_creates_it(sflow, fake):
    sign_in(sflow)
    token = csrf(sflow)
    resp = change(sflow, 1006, token, set="Reading support", name="Level 1", add=[101, 102], remove=[])
    assert resp.status_code == 200, resp.data
    results = {r["course_id"]: r for r in resp.get_json()["results"]}
    assert results[101]["ok"] and not results[101]["created"]  # Algebra already has it
    assert results[102]["ok"] and results[102]["created"]  # Chemistry gets the set and tag
    methods = [(m, p) for m, p, _ in fake.writes]
    assert ("POST", "/api/v1/groups/902/memberships") in methods
    assert ("POST", "/api/v1/courses/102/group_categories") in methods
    new_set = next(f for m, p, f in fake.writes if p == "/api/v1/courses/102/group_categories")
    assert new_set == {"name": "Reading support", "non_collaborative": "true"}
    grid = resp.get_json()["tag_grid"]
    level1 = next(t for t in grid["tags"] if t["label"] == "Reading support: Level 1")
    assert sorted(level1["in"]) == [101, 102]
    # The list reflects it right away, without reading Canvas again.
    fake.calls.clear()
    rows = {r["student_id"]: r for r in sflow.client.get("/api/support/students").get_json()["students"]}
    assert "Reading support: Level 1" in rows[1006]["tags"]
    assert not any("accounts" in c for c in fake.calls)


def test_a_brand_new_single_tag(sflow, fake):
    sign_in(sflow)
    resp = change(sflow, 1003, csrf(sflow), set="", name="Peer tutor", add=[101], remove=[])
    assert resp.get_json()["results"][0]["ok"]
    cat = next(f for m, p, f in fake.writes if p == "/api/v1/courses/101/group_categories")
    group = next(f for m, p, f in fake.writes if p.endswith("/groups") and p.startswith("/api/v1/group_categories/"))
    assert cat["name"] == "Peer tutor" and group["name"] == "Peer tutor"
    assert "Peer tutor" in resp.get_json()["tags"]


def test_removing_a_tag(sflow, fake):
    sign_in(sflow)
    resp = change(sflow, 1003, csrf(sflow), set="Extended time", name="Extended time", add=[], remove=[102])
    assert resp.get_json()["results"][0]["ok"]
    assert ("DELETE", "/api/v1/groups/951/users/1003", {}) in fake.writes
    ext = next(t for t in resp.get_json()["tag_grid"]["tags"] if t["label"] == "Extended time")
    assert ext["in"] == [101]


def test_one_course_refusing_doesnt_stop_the_others(sflow, fake):
    sign_in(sflow)
    fake.forbid_writes = {102}
    resp = change(sflow, 1011, csrf(sflow), set="", name="Extended time", add=[102], remove=[])
    result = resp.get_json()["results"][0]
    assert not result["ok"] and "permission" in result["message"]
    resp = change(sflow, 1006, csrf(sflow), set="", name="Extended time", add=[101], remove=[])
    assert resp.get_json()["results"][0]["ok"]


def test_changes_need_the_page_token_and_the_students_own_courses(sflow, fake):
    sign_in(sflow)
    token = csrf(sflow)
    assert change(sflow, 1003, "wrong", name="X", add=[101]).status_code == 400
    resp = sflow.client.post("/api/support/students/1003/tags", data={"name": "X", "add": "101"}, headers={"X-CSRF-Token": token})
    assert resp.status_code == 400  # not JSON
    assert change(sflow, 1002, token, name="X", add=[102]).status_code == 400  # 1002 doesn't take Chemistry
    assert change(sflow, 1003, token, name="  ", add=[101]).status_code == 400
    assert fake.writes == []


def test_former_students_and_courses_that_dont_count_are_left_out(sflow, support_app):
    """Canvas can keep a student enrolled after they've left (a Health course
    nobody is taken out of); Student support goes by what Insights knows."""
    from insights import settings_store

    sign_in(sflow)
    before = sflow.client.get("/api/support/students").get_json()
    rows = {r["name"]: r for r in before["students"]}
    assert before["former_hidden"] == 0
    devon, gray = rows["Devon Dogwood"]["student_id"], rows["Gray Ginkgo"]["student_id"]

    store = support_app.extensions["request_store"]
    store.put("planner_students", str(devon), {"student_id": devon, "name": "Devon Dogwood", "left_on": "2020-01-01"})
    store.put("planner_students", str(gray), {"student_id": gray, "name": "Gray Ginkgo", "class_of": 2001})
    store.put(settings_store.COLLECTION, settings_store.DOC, {"overrides": {"not_current_courses": [102]}})
    with support_app.app_context():
        settings_store.forget()

    after = sflow.client.get("/api/support/students").get_json()
    names = {r["name"] for r in after["students"]}
    assert "Devon Dogwood" not in names and "Gray Ginkgo" not in names  # left; graduated
    assert all(r["course_count"] == 1 for r in after["students"])  # course 102 no longer counts
    assert after["former_hidden"] == len(before["students"]) - len(after["students"])
    assert sflow.client.get(f"/api/support/students/{rows['Devon Dogwood']['student_id']}").status_code == 200


def test_report_card_readiness_for_every_course(sflow):
    sign_in(sflow)
    sflow.client.get("/api/support/students")
    data = sflow.client.get("/api/support/readiness").get_json()
    assert data["period"] in data["periods"] and data["fix"] == ["ungraded", "blank", "hidden", "unpublished"]
    rows = {r["name"]: r for r in data["rows"]}
    assert "Algebra 1" in rows and len(rows) + data["not_in_period"] == 2   # a course without this period is counted apart
    alg = rows["Algebra 1"]
    assert alg["teachers"] == ["Taylor Teacher"] and alg["gradebook"].endswith("/gradebook")
    assert set(alg["counts"]) == {"ungraded", "blank", "hidden", "unpublished", "after", "undated"}
    assert alg["ready"] == (not any(alg["counts"][k] for k in data["fix"]))
    # Choosing another period answers for that one; an unknown one falls back.
    other = data["periods"][-1]
    assert sflow.client.get("/api/support/readiness?period=" + other).get_json()["period"] == other
    assert sflow.client.get("/api/support/readiness?period=Nope").get_json()["period"] == data["period"]


def test_a_recent_read_comes_back_at_once_and_says_when_it_is_older(sflow, fake):
    import time as _time

    from insights import school

    sign_in(sflow)
    first = sflow.client.get("/api/support/students").get_json()
    assert first["stale"] is False and first["students"]
    calls = len(fake.calls)
    assert sflow.client.get("/api/support/students").get_json()["stale"] is False
    assert len(fake.calls) == calls                                   # straight from memory
    for data in school._cache.values():                               # twenty minutes later
        data.fetched_at = _time.time() - 20 * 60
    older = sflow.client.get("/api/support/students").get_json()
    assert older["stale"] is True and older["students"] == first["students"] and len(fake.calls) == calls
    fresh = sflow.client.get("/api/support/students?refresh=1").get_json()
    assert fresh["stale"] is False and len(fake.calls) > calls
    for data in school._cache.values():                               # over an hour: read again before answering
        data.fetched_at = _time.time() - 2 * 3600
    calls = len(fake.calls)
    assert sflow.client.get("/api/support/students").get_json()["stale"] is False and len(fake.calls) > calls


def test_the_page_can_ask_how_far_the_read_has_got(sflow, monkeypatch):
    from insights import school

    sign_in(sflow)
    assert sflow.client.get("/api/support/progress").get_json() == {"progress": None}
    seen = []
    real = school.build_school

    def watching(*a, on_progress=None, **k):
        def say(done, total):
            on_progress(done, total)
            seen.append(sflow.client.get("/api/support/progress").get_json()["progress"])
        return real(*a, on_progress=say, **k)
    monkeypatch.setattr(school, "build_school", watching)
    sflow.client.get("/api/support/students")
    assert seen[0]["done"] == 0 and seen[0]["total"] >= 1
    assert seen[-1]["done"] == seen[-1]["total"]
    assert sflow.client.get("/api/support/progress").get_json() == {"progress": None}   # done: nothing running
