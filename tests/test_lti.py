import json
import time

from .fake_canvas import CLIENT_ID, DEPLOYMENT_ID, make_key


def test_full_flow_reaches_course_page(flow, client):
    flow.full()
    page = client.get("/courses/101")
    assert page.status_code == 200
    assert b"Algebra 1" in page.data
    assert page.headers["Cache-Control"] == "no-store"


def test_login_redirect_carries_oidc_parameters(flow):
    auth = flow.login()
    assert auth["response_type"] == "id_token"
    assert auth["response_mode"] == "form_post"
    assert auth["prompt"] == "none"
    assert auth["client_id"] == CLIENT_ID
    assert auth["redirect_uri"] == "https://tool.test/lti/launch"
    assert auth["lti_message_hint"] == "msg-1"
    assert auth["nonce"] and auth["state"]


def test_login_rejects_unknown_issuer(client):
    resp = client.post("/lti/login", data={"iss": "https://evil.test", "login_hint": "x"})
    assert resp.status_code == 400


def test_login_rejects_other_client(client):
    resp = client.post("/lti/login", data={"iss": "https://canvas.instructure.com", "login_hint": "x", "client_id": "999"})
    assert resp.status_code == 400
    assert b"999" in resp.data and b"LTI_CLIENT_ID" in resp.data


def test_several_client_ids_can_launch(make_app, fake):
    from .conftest import Flow, https_client

    app = make_app(lti_client_id=f"555, {CLIENT_ID}")
    flow = Flow(https_client(app), fake)
    # Canvas launches with the second key: the login and the token must both use it.
    auth = flow.login(client_id=CLIENT_ID)
    assert auth["client_id"] == CLIENT_ID
    resp = flow.client.post("/lti/launch", data={"id_token": fake.sign_launch(auth["nonce"]), "state": auth["state"]})
    assert resp.status_code == 200
    # A token issued for a different listed key than the one that started the login is refused.
    auth = flow.login(client_id="555")
    resp = flow.client.post("/lti/launch", data={"id_token": fake.sign_launch(auth["nonce"]), "state": auth["state"]})
    assert resp.status_code == 401


def test_launch_rejects_token_signed_by_another_key(flow):
    resp = flow.launch(_key=make_key())
    assert resp.status_code == 401
    assert b"verification" in resp.data


def test_launch_rejects_unknown_key_id(flow):
    resp = flow.launch(_kid="not-published")
    assert resp.status_code == 401


def test_launch_rejects_wrong_audience(flow):
    assert flow.launch(aud="someone-else").status_code == 401


def test_launch_rejects_expired_token(flow):
    now = int(time.time())
    assert flow.launch(iat=now - 3600, exp=now - 1800).status_code == 401


def test_launch_rejects_wrong_nonce(flow, client, fake):
    auth = flow.login()
    token = fake.sign_launch("not-the-nonce")
    resp = client.post("/lti/launch", data={"id_token": token, "state": auth["state"]})
    assert resp.status_code == 401
    assert b"nonce" in resp.data


def test_launch_rejects_tampered_state(flow, client, fake):
    auth = flow.login()
    token = fake.sign_launch(auth["nonce"])
    resp = client.post("/lti/launch", data={"id_token": token, "state": auth["state"] + "x"})
    assert resp.status_code == 401


def test_launch_requires_the_browser_that_started_login(flow, client, fake):
    auth = flow.login()
    client.delete_cookie("lti_state", path="/lti/", domain="tool.test")
    token = fake.sign_launch(auth["nonce"])
    resp = client.post("/lti/launch", data={"id_token": token, "state": auth["state"]})
    assert resp.status_code == 401
    assert b"cookie" in resp.data


def test_launch_rejects_students(flow):
    resp = flow.launch(**{"https://purl.imsglobal.org/spec/lti/claim/roles": [
        "http://purl.imsglobal.org/vocab/lis/v2/membership#Learner"]})
    assert resp.status_code == 403
    assert b"for teachers" in resp.data


def test_launch_enforces_deployment_allow_list(make_app, fake):
    from .conftest import Flow, https_client

    app = make_app(lti_deployment_ids=("1:other",))
    flow = Flow(https_client(app), fake)
    assert flow.launch().status_code == 403

    app = make_app(lti_deployment_ids=(DEPLOYMENT_ID,))
    flow = Flow(https_client(app), fake)
    assert flow.launch().status_code == 200


def test_launch_requires_custom_ids(flow):
    resp = flow.launch(**{"https://purl.imsglobal.org/spec/lti/claim/custom": {"canvas_course_id": "$Canvas.course.id"}})
    assert resp.status_code == 400


def test_course_page_requires_a_launch_for_that_course(flow, client):
    flow.full()
    assert client.get("/courses/999").status_code == 401


def test_jwks_and_canvas_config(client):
    keys = client.get("/lti/jwks").get_json()["keys"]
    assert keys[0]["kty"] == "RSA" and keys[0]["kid"] and "d" not in keys[0]

    config = json.loads(client.get("/lti/config.json").data)
    assert config["oidc_initiation_url"] == "https://tool.test/lti/login"
    assert config["target_link_uri"] == "https://tool.test/lti/launch"
    assert config["public_jwk_url"] == "https://tool.test/lti/jwks"
    assert config["custom_fields"]["canvas_course_id"] == "$Canvas.course.id"
    placement = config["extensions"][0]["settings"]["placements"][0]
    assert placement["placement"] == "course_navigation"
    assert placement["visibility"] == "admins"
    assert "windowTarget" not in placement  # opens inside Canvas by default
    tab = json.loads(client.get("/lti/config.json?new_tab=1").data)
    assert tab["extensions"][0]["settings"]["placements"][0]["windowTarget"] == "_blank"
    assert config["extensions"][0]["domain"] == "tool.test"


def test_unknown_key_ids_do_not_refetch_more_than_once_a_minute(flow, fake):
    flow.launch()  # loads keys
    before = sum(1 for c in fake.calls if c.endswith("/jwks"))
    flow.launch(_kid="forged-1")
    flow.launch(_kid="forged-2")
    after = sum(1 for c in fake.calls if c.endswith("/jwks"))
    assert after == before
