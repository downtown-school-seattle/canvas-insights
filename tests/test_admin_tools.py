"""Admin tools: the second item in Canvas's left-hand menu, shown by Canvas
only to account admins and opened by Insights only for its own admins (and
the people on the Ravenna list, who see just that tool)."""

import json
import re

from insights import lifecycle

from .conftest import Flow, https_client
from .test_blackbaud import admin, bbapp  # noqa: F401
from .test_curriculum import INSTRUCTOR_ROLE
from .test_desk import Person

CLAIM = "https://purl.imsglobal.org/spec/lti/claim/"
ADMIN_ROLE = "http://purl.imsglobal.org/vocab/lis/v2/institution/person#Administrator"


def menu_launch(user_id="7", roles=(ADMIN_ROLE,)):
    return {
        CLAIM + "target_link_uri": "https://tool.test/lti/launch?view=admin-tools",
        CLAIM + "custom": {"canvas_course_id": "$Canvas.course.id", "canvas_user_id": user_id, "canvas_root_account_id": "1"},
        CLAIM + "roles": list(roles),
        CLAIM + "context": None,
        "email": "taylor@school.test",
    }


def test_canvas_config_has_an_admins_only_menu_item(client):
    config = json.loads(client.get("/lti/config.json").data)
    menu = [p for p in config["extensions"][0]["settings"]["placements"] if p["placement"] == "global_navigation"]
    assert len(menu) == 2   # Insights for everyone, and this one
    item = next(p for p in menu if p["target_link_uri"].endswith("/lti/launch?view=admin-tools"))
    assert item["text"] == "Admin tools" and item["visibility"] == "admins"
    assert item["icon_url"].endswith("/static/admin-icon.svg")
    from insights.lti import ADMIN_ICON_PATH

    assert item["icon_svg_path_64"] == ADMIN_ICON_PATH
    assert ADMIN_ICON_PATH in client.get("/static/admin-icon.svg").get_data(as_text=True)


def test_an_admin_lands_on_admin_tools_after_signing_in(make_app, fake):
    flow = Flow(https_client(make_app()), fake)
    resp = flow.launch(**menu_launch())
    assert resp.status_code == 200, resp.data
    target = re.search(rb'url=([^"]+)"', resp.data).group(1).decode()
    assert target == "/oauth/start?next=go"
    resp = flow.client.get(target)
    state = re.search(r"state=([^&]+)", resp.headers["Location"]).group(1)
    resp = flow.client.get(f"/oauth/callback?code=good-code&state={state}")
    assert resp.status_code == 302 and resp.headers["Location"] == "/admin-tools"
    data = flow.client.get("/api/admin-tools").get_json()
    assert [t["key"] for t in data["tools"]] == ["lifecycle", "admits", "retention"]
    assert {t["status"] for t in data["tools"]} == {"Not checked yet.", "Needs the school's Ravenna API key."}
    assert {x["key"] for x in data["links"]} == {"accounts", "history", "settings"}
    # Opening it again from the menu goes straight there.
    resp = flow.launch(**menu_launch())
    assert re.search(rb'url=([^"]+)"', resp.data).group(1).decode() == "/admin-tools"


def test_a_canvas_admin_who_isnt_an_insights_admin_is_turned_away(make_app, fake):
    flow = Flow(https_client(make_app(insights_admins=(12345,))), fake)
    resp = flow.launch(**menu_launch())
    assert resp.status_code == 403
    assert b"Insights admins" in resp.data and b"/oauth/start" not in resp.data
    assert flow.client.get("/api/admin-tools").status_code == 403
    assert flow.client.get("/admin-tools").status_code == 403


def test_teachers_are_refused_and_the_ravenna_list_sees_only_its_tool(bbapp, fake, admin):  # noqa: F811
    teacher = Person(bbapp, fake, 2004, INSTRUCTOR_ROLE, "ari@school.test", "Ari Advisor")
    assert teacher.get("/api/admin-tools").status_code == 403
    r = admin.post("/api/settings/admits/editors", {"people": [{"id": 2004, "name": "Ari Advisor"}]})
    assert r.status_code == 200, r.get_json()
    data = teacher.get("/api/admin-tools").get_json()
    assert [t["key"] for t in data["tools"]] == ["admits"] and data["links"] == [] and data["job"] is None
    assert not data["admin"]


def test_each_tool_says_where_it_stands(bbapp, admin):  # noqa: F811
    store = bbapp.extensions["request_store"]
    store.put(*lifecycle.PLAN, {"at": "2027-08-20T15:00:00Z", "halted": "", "actions": [
        {"id": "a", "due": "2000-01-01"}, {"id": "b", "due": "2000-01-01"}, {"id": "c", "due": "2999-01-01"},
        {"id": "d", "due": "2000-01-01", "done": {"at": "x"}}]})
    store.put("app_meta", "retention_last", {"at": "2027-08-20T15:00:00Z", "counts": {"act": 1, "review": 2, "ok": 3}})
    store.put("app_meta", "accounts_job", {"at": "2027-08-20T14:00:00Z", "ok": False, "failed": {"admits": "Ravenna said no"}})
    data = admin.get("/api/admin-tools").get_json()
    tools = {t["key"]: t for t in data["tools"]}
    assert tools["lifecycle"]["status"] == "2 changes ready, 1 waiting or on hold." and tools["lifecycle"]["tone"] == "todo"
    assert tools["retention"]["status"] == "1 part to act on; 2 parts to review." and tools["retention"]["tone"] == "todo"
    assert data["job"] == {"at": "2027-08-20T14:00:00Z", "ok": False, "failed": ["admits"]}

    store.put(*lifecycle.PLAN, {"at": "2027-08-21T15:00:00Z", "halted": "The records shrank.", "actions": []})
    assert admin.get("/api/admin-tools").get_json()["tools"][0]["tone"] == "warn"


def test_the_page_opens_for_admins(bbapp, admin):  # noqa: F811
    # Without the new look built (as in tests) it goes to the first tool.
    r = admin.get("/admin-tools")
    assert r.status_code == 302 and r.headers["Location"].endswith("/lifecycle")
