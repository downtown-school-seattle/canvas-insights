from __future__ import annotations

import re
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest
from flask.testing import FlaskClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from insights import create_app  # noqa: E402
from insights.config import SchoolSettings, Settings  # noqa: E402

from .fake_canvas import (  # noqa: E402
    API_CLIENT_ID,
    CANVAS,
    CLIENT_ID,
    ISSUER,
    SSO,
    FakeCanvas,
    fake_session,
    make_key,
    pem,
)

TOOL = "https://tool.test"


class HttpsClient(FlaskClient):
    """Sends every request to https://tool.test so Secure cookies flow."""

    def open(self, *args, **kwargs):
        kwargs.setdefault("base_url", TOOL)
        return super().open(*args, **kwargs)

    def session_transaction(self, *args, **kwargs):
        kwargs.setdefault("base_url", TOOL)
        return super().session_transaction(*args, **kwargs)


def https_client(app):
    app.test_client_class = HttpsClient
    return app.test_client()


@pytest.fixture(scope="session")
def tool_key_pem():
    return pem(make_key())


@pytest.fixture(scope="session")
def platform_key():
    return make_key()


def make_settings(tool_key_pem, **overrides) -> Settings:
    values = dict(
        tool_base_url=TOOL,
        canvas_base_url=CANVAS,
        lti_client_id=CLIENT_ID,
        api_client_id=API_CLIENT_ID,
        api_client_secret="api-secret",
        session_secret="s" * 48,
        tool_private_key_pem=tool_key_pem,
        lti_issuer=ISSUER,
        lti_auth_endpoint=f"{SSO}/api/lti/authorize_redirect",
        lti_platform_jwks_url=f"{SSO}/api/lti/security/jwks",
        school=SchoolSettings(name="Test School", section_label_pattern=r"(Block ?\d+)"),
    )
    values.update(overrides)
    return Settings(**values)


@pytest.fixture(autouse=True)
def empty_cache():
    from insights.api import forget_all

    forget_all()
    yield
    forget_all()


@pytest.fixture
def fake(platform_key):
    return FakeCanvas(platform_key)


@pytest.fixture
def make_app(tool_key_pem, fake):
    def _make(**overrides):
        app = create_app(make_settings(tool_key_pem, **overrides), http=fake_session(fake))
        app.extensions["sleep"] = lambda s: None
        app.testing = True
        # Tests see the classic pages unless they build the new look
        # themselves (test_spa.py), whether or not frontend/ is built here.
        app.config["SPA_MANIFEST"] = "/nonexistent/manifest.json"
        return app

    return _make


@pytest.fixture
def app(make_app):
    return make_app()


@pytest.fixture
def client(app):
    return https_client(app)


class Flow:
    """Drives the browser side of a launch, like Canvas would."""

    def __init__(self, client, fake):
        self.client = client
        self.fake = fake

    def login(self, **params):
        q = {"iss": ISSUER, "login_hint": "hint-1", "client_id": CLIENT_ID, "lti_message_hint": "msg-1", **params}
        resp = self.client.post("/lti/login", data=q)
        assert resp.status_code == 302, resp.data
        auth = parse_qs(urlparse(resp.headers["Location"]).query)
        return {k: v[0] for k, v in auth.items()}

    def launch(self, **claims):
        auth = self.login()
        token = self.fake.sign_launch(auth["nonce"], **claims)
        return self.client.post("/lti/launch", data={"id_token": token, "state": auth["state"]})

    def authorize(self, code="good-code"):
        resp = self.client.get("/oauth/start?course=101")
        assert resp.status_code == 302, resp.data
        state = parse_qs(urlparse(resp.headers["Location"]).query)["state"][0]
        return self.client.get(f"/oauth/callback?code={code}&state={state}")

    def full(self):
        resp = self.launch()
        assert resp.status_code == 200, resp.data
        target = re.search(rb'url=([^"]+)"', resp.data).group(1).decode()
        assert target == "/oauth/start?course=101"
        resp = self.authorize()
        assert resp.status_code == 302 and resp.headers["Location"] == "/courses/101", resp.data
        return resp


@pytest.fixture
def flow(client, fake):
    return Flow(client, fake)
