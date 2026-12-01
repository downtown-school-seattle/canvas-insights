"""Links to a page in Insights that open inside Canvas."""

import re
from urllib.parse import parse_qs, unquote, urlparse

from insights import share

from .test_support import CLAIM, SUPPORT_LAUNCH, sflow, support_app  # noqa: F401


def launch_with(sflow, target, tool_id="10000000000042"):  # noqa: F811
    claims = {**SUPPORT_LAUNCH, CLAIM + "target_link_uri": target,
              CLAIM + "custom": {**SUPPORT_LAUNCH[CLAIM + "custom"], "canvas_tool_id": tool_id}}
    resp = sflow.launch(**claims)
    assert resp.status_code == 200, resp.data
    return re.search(rb'url=([^"]+)"', resp.data).group(1).decode().replace("&amp;", "&")


def test_safe_paths_only():
    assert share.safe_path("/students#2003") == "/students#2003"
    assert share.safe_path("/planner#student/12") == "/planner#student/12"
    for bad in ("https://evil.test/", "//evil.test", "/api/students", "/oauth/start", "students", "/\\evil", ""):
        assert share.safe_path(bad) == ""


def test_a_shared_link_opens_its_page(sflow, support_app):  # noqa: F811
    first = launch_with(sflow, "https://tool.test/lti/launch?view=support&go=%2Fstudents%232003")
    assert first == "/oauth/start?next=go"  # not signed in to Canvas yet: sign in, then go there
    resp = sflow.client.get(first)
    state = re.search(r"state=([^&]+)", resp.headers["Location"]).group(1)
    resp = sflow.client.get(f"/oauth/callback?code=good-code&state={state}")
    assert resp.status_code == 302 and resp.headers["Location"] == "/students#2003"
    # Signed in: straight there. Somewhere outside Insights' pages goes Home.
    assert launch_with(sflow, "https://tool.test/lti/launch?view=support&go=%2Fplanner%23student%2F5") == "/planner#student/5"
    assert launch_with(sflow, "https://tool.test/lti/launch?view=support&go=https%3A%2F%2Fevil.test") == "/home?launch=1"


def test_links_are_built_from_the_launch(sflow, support_app):  # noqa: F811
    launch_with(sflow, "https://tool.test/lti/launch?view=support", tool_id="10000000000042")
    with support_app.test_request_context():
        url = share.link_to("/students#2003")
    u = urlparse(url)
    assert u.path == "/accounts/1/external_tools/42"
    q = parse_qs(u.query)
    assert q["launch_type"] == ["global_navigation"]
    inner = urlparse(q["launch_url"][0])
    assert parse_qs(inner.query)["go"] == ["/students#2003"] and "view=support" in inner.query
    page = sflow.client.get("/home").data.decode()
    assert 'id="navShare"' in page and "external_tools/42" in unquote(page)


def test_admins_can_paste_the_link(sflow, support_app):  # noqa: F811
    launch_with(sflow, "https://tool.test/lti/launch?view=support", tool_id="")
    with support_app.test_request_context():
        assert share.link_parts() is None
    assert 'id="navShare"' not in sflow.client.get("/home").data.decode()
    import pytest

    from insights import settings_store

    with pytest.raises(settings_store.Invalid):
        settings_store.FIELDS["canvas_link"].check("https://canvas.test/courses/1")

    store = support_app.extensions["request_store"]
    store.put(settings_store.COLLECTION, settings_store.DOC,
              {"overrides": {"canvas_link": "https://canvas.test/accounts/1/external_tools/77?launch_type=global_navigation"}})
    with support_app.app_context():
        settings_store.forget()
    with support_app.test_request_context():
        assert "/accounts/1/external_tools/77?" in share.link_to("/home")
