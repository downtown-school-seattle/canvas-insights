from insights.security import TokenBox


def test_insights_endpoint_returns_all_views(flow, client):
    flow.full()
    resp = client.get("/api/courses/101/insights")
    assert resp.status_code == 200, resp.data
    data = resp.get_json()
    assert data["course"]["name"] == "Algebra 1"
    assert [g["label"] for g in data["groups"]] == [
        "All students", "Block 2", "Block 5", "Extended time", "Reading support: Level 1", "Reading support: Level 2"]
    assert [g["type"] for g in data["groups"]] == ["all", "section", "section", "tag", "tag", "tag"]
    # Only the requested view is built; other filters are separate requests.
    assert list(data["views"]) == ["all"] and list(data["views"]["all"]) == ["all"]
    assert set(data["views"]["all"]["all"]) == {"feedback", "missing", "blind_spots"}
    assert data["views"]["all"]["all"]["missing"]["summary"]["students"] == 18
    assert data["canvas_url"] == "https://canvas.test"
    assert len(data["students"]["students"]) == 18
    assert resp.headers["Cache-Control"] == "no-store"


def test_api_follows_pagination(flow, client, fake):
    fake.page_size = 25
    flow.full()
    data = client.get("/api/courses/101/insights").get_json()
    submissions_pages = sum(1 for c in fake.calls if c.endswith("/students/submissions"))
    assert submissions_pages > 1
    assert data["views"]["all"]["all"]["missing"]["summary"]["students"] == 18


def test_api_retries_when_throttled(flow, client, fake):
    flow.full()
    fake.throttle_next = 2
    assert client.get("/api/courses/101/insights").status_code == 200


def test_tokens_are_encrypted_in_the_cookie(flow, client, app):
    flow.full()
    with client.session_transaction() as sess:
        sealed = sess["tok"]
    assert "access-1" not in sealed
    assert TokenBox(app.config["SETTINGS"].session_secret).open(sealed)["access_token"] == "access-1"


def test_oauth_rejects_a_different_canvas_account(flow, fake):
    fake.token_user = 999
    assert flow.launch().status_code == 200
    resp = flow.authorize()
    assert resp.status_code == 403
    assert b"different account" in resp.data


def test_oauth_rejects_replayed_or_foreign_state(flow, client):
    flow.launch()
    client.get("/oauth/start?course=101")
    resp = client.get("/oauth/callback?code=good-code&state=forged")
    assert resp.status_code == 400


def test_oauth_denied_by_teacher(flow, client):
    flow.launch()
    from urllib.parse import parse_qs, urlparse

    loc = client.get("/oauth/start?course=101").headers["Location"]
    state = parse_qs(urlparse(loc).query)["state"][0]
    resp = client.get(f"/oauth/callback?error=access_denied&state={state}")
    assert resp.status_code == 403


def test_expired_token_is_refreshed(flow, client, app, fake):
    fake.expires_in = 30  # inside the refresh margin
    flow.full()
    resp = client.get("/api/courses/101/insights")
    assert resp.status_code == 200
    assert fake.access_token == "access-2"


def test_revoked_token_asks_to_reauthorize(flow, client, fake):
    flow.full()
    with client.session_transaction() as sess:
        sess["authed_at"] = 0  # signed in a while ago
    fake.revoked = True
    resp = client.get("/api/courses/101/insights")
    assert resp.status_code == 401
    body = resp.get_json()
    assert body["error"] == "reauth"
    assert body["reauth_url"] == "/oauth/start?course=101"
    # The dead token was dropped, so the next launch goes straight to OAuth.
    with client.session_transaction() as sess:
        assert "tok" not in sess


def test_second_launch_skips_oauth(flow, client):
    flow.full()
    resp = flow.launch()
    assert b"/courses/101" in resp.data and b"oauth" not in resp.data


def test_different_teacher_in_same_browser_starts_fresh(flow, client):
    flow.full()
    custom = {"canvas_course_id": "101", "canvas_user_id": "8"}
    resp = flow.launch(**{"https://purl.imsglobal.org/spec/lti/claim/custom": custom})
    assert b"/oauth/start" in resp.data
    assert client.get("/api/courses/101/insights").get_json()["error"] == "reauth"


def test_api_requires_launch(client):
    assert client.get("/api/courses/101/insights").status_code == 401


def test_api_reports_canvas_permission_problems(flow, client):
    flow.full()
    with client.session_transaction() as sess:
        courses = dict(sess["courses"])
        courses["202"] = {"title": "Other"}
        sess["courses"] = courses
    resp = client.get("/api/courses/202/insights")
    assert resp.status_code == 403


def test_security_headers(client):
    resp = client.get("/")
    assert "default-src 'self'" in resp.headers["Content-Security-Policy"]
    assert resp.headers["X-Content-Type-Options"] == "nosniff"


def test_starting_sign_in_twice_still_works(flow, client):
    """A double click or a reloaded page must not break the first sign-in."""
    from urllib.parse import parse_qs, urlparse

    flow.launch()
    first = parse_qs(urlparse(client.get("/oauth/start?course=101").headers["Location"]).query)["state"][0]
    client.get("/oauth/start?course=101")
    resp = client.get(f"/oauth/callback?code=good-code&state={first}")
    assert resp.status_code == 302 and resp.headers["Location"] == "/courses/101"


def test_callback_without_cookie_explains_the_problem(flow, client):
    from urllib.parse import parse_qs, urlparse

    flow.launch()
    state = parse_qs(urlparse(client.get("/oauth/start?course=101").headers["Location"]).query)["state"][0]
    client.delete_cookie("__Host-insights", domain="tool.test")
    resp = client.get(f"/oauth/callback?code=good-code&state={state}")
    assert resp.status_code == 400
    assert b"cookie" in resp.data


def test_session_cookie_works_inside_a_frame(flow, client):
    resp = flow.launch()
    cookie = next(h for h in resp.headers.getlist("Set-Cookie") if h.startswith("__Host-insights="))
    assert "SameSite=None" in cookie and "Secure" in cookie and "Partitioned" in cookie


def test_canvas_not_authorized_is_not_a_sign_in_loop(flow, client, fake):
    """Canvas says 401 "user not authorized" for permissions; that must not
    send the teacher back through Canvas sign-in."""
    flow.full()
    fake.forbid_path = "/enrollments"
    resp = client.get("/api/courses/101/insights")
    assert resp.status_code == 403
    body = resp.get_json()
    assert body["error"] == "forbidden"
    assert "/api/v1/courses/:id/enrollments" in body["message"]
    with client.session_transaction() as sess:
        assert "tok" in sess  # token kept


def test_token_rejected_right_after_sign_in_does_not_loop(flow, client, fake):
    flow.full()
    fake.revoked = True
    resp = client.get("/api/courses/101/insights")
    assert resp.status_code == 502
    assert resp.get_json()["error"] == "canvas"


def test_old_cookie_from_an_earlier_version_is_ignored_and_removed(flow, client):
    """A stale cookie with the old name must not shadow the current session."""
    client.set_cookie("insights_session", "stale", domain="tool.test")
    resp = client.get("/")
    assert any(h.startswith("insights_session=;") for h in resp.headers.getlist("Set-Cookie"))
    client.set_cookie("insights_session", "stale", domain="tool.test")
    flow.full()
    assert client.get("/api/courses/101/insights").status_code == 200


def test_differentiation_tags_hidden_from_this_teacher_do_not_break_the_page(flow, client, fake):
    fake.hide_tags = True
    flow.full()
    data = client.get("/api/courses/101/insights").get_json()
    assert [g["type"] for g in data["groups"]] == ["all", "section", "section"]


def test_tags_read_in_few_requests_when_canvas_includes_users(flow, client, fake):
    flow.full()
    fake.calls.clear()
    data = client.get("/api/courses/101/insights").get_json()
    assert sum(1 for g in data["groups"] if g["type"] == "tag") == 3
    assert not any("/groups/90" in c for c in fake.calls)  # no per-tag member calls
    assert data["diff_tags_note"] == ""


def test_tags_fall_back_to_per_tag_members(flow, client, fake):
    fake.include_users = False
    flow.full()
    data = client.get("/api/courses/101/insights").get_json()
    assert sum(1 for g in data["groups"] if g["type"] == "tag") == 3


def test_hidden_tags_are_explained(flow, client, fake):
    fake.hide_tags = True
    flow.full()
    data = client.get("/api/courses/101/insights").get_json()
    assert "differentiation tags" in data["diff_tags_note"]


def test_changing_filters_reuses_the_course_for_two_minutes(flow, client, fake):
    flow.full()
    client.get("/api/courses/101/insights")
    fake.calls.clear()
    data = client.get("/api/courses/101/insights?group=501&tag=kind:S").get_json()
    assert fake.calls == []  # no Canvas requests
    assert data["selected"] == {"group": "501", "tag": "kind:S", "period": "32"}  # current quarter by default
    assert list(data["views"]) == ["501"] and list(data["views"]["501"]) == ["kind:S"]
    client.get("/api/courses/101/insights?refresh=1")
    assert fake.calls  # Refresh reads Canvas again


def test_cache_is_per_teacher(flow, client, fake):
    flow.full()
    client.get("/api/courses/101/insights")
    fake.calls.clear()
    with client.session_transaction() as sess:
        sess["user"] = {"canvas_user_id": "8", "name": "Other"}
        tok = sess["tok"]
    from insights.security import TokenBox
    box = TokenBox(client.application.config["SETTINGS"].session_secret)
    t = box.open(tok)
    t["canvas_user_id"] = "8"
    with client.session_transaction() as sess:
        sess["tok"] = box.seal(t)
    client.get("/api/courses/101/insights")
    assert fake.calls  # a different teacher never sees another's cached copy
