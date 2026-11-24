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
    assert target == "/oauth/start?next=support"
    resp = sflow.client.get(target)
    state = re.search(r"state=([^&]+)", resp.headers["Location"]).group(1)
    resp = sflow.client.get(f"/oauth/callback?code=good-code&state={state}")
    assert resp.status_code == 302 and resp.headers["Location"] == "/support"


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
    placements = {p["placement"]: p for p in config["extensions"][0]["settings"]["placements"]}
    nav = placements["global_navigation"]
    assert nav["target_link_uri"].endswith("/lti/launch?view=support")
    assert nav["text"] == "Student support" and nav["icon_url"].endswith("/static/support-icon.svg")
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
