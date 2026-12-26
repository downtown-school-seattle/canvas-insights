"""Settings > Setup check, and keeping the deployment's choices in Insights."""

from insights import settings_store

from .test_recovery_counseling import admin, rapp  # noqa: F401
from .test_desk import Person, STUDENT_ROLE, DEVON


def test_setup_check_lines(admin, rapp):  # noqa: F811
    d = admin.get("/api/setup/check").get_json()
    lines = {l["key"]: l for l in d["lines"]}
    assert lines["version"]["status"] == "ok" and lines["storage"]["status"] == "ok"
    assert lines["canvas"]["status"] == "ok"
    assert lines["scopes"]["status"] in ("ok", "warn", "fail")
    assert lines["writes"]["status"] == "skip"
    assert lines["nightly"]["status"] == "warn"  # never ran
    rapp.extensions["request_store"].put("app_meta", "nightly", {"at": "2099-01-01T00:00:00Z", "ok": True})
    assert {l["key"]: l for l in admin.get("/api/setup/check").get_json()["lines"]}["nightly"]["status"] == "ok"


def test_only_admins(rapp, fake):  # noqa: F811
    student = Person(rapp, fake, DEVON, STUDENT_ROLE, "devon@school.test", "Devon Dogwood")
    assert student.get("/api/setup/check").status_code == 403
    assert student.post("/api/setup/keep", {}).status_code == 403


def test_deployment_choices_can_be_kept_in_insights(admin, rapp, monkeypatch):  # noqa: F811
    import dataclasses

    base = rapp.config["SETTINGS"].school
    profiled = dataclasses.replace(base, name="Hill School", test_time_note="No tests at lunch.",
                                   accommodations=("Extra time",), evals_intro="Hello from the school.")
    rapp.config["SETTINGS"] = dataclasses.replace(rapp.config["SETTINGS"], school=profiled)
    with rapp.app_context():
        settings_store.forget()
    pending = {c["name"] for c in admin.get("/api/setup/check").get_json()["pending"]}
    assert {"name", "test_time_note", "accommodations", "evals_intro"} <= pending
    kept = admin.post("/api/setup/keep", {}).get_json()["kept"]
    assert "School name" in kept
    # The deployment's choices are gone; Insights still has them.
    rapp.config["SETTINGS"] = dataclasses.replace(rapp.config["SETTINGS"], school=base)
    with rapp.app_context():
        settings_store.forget()
        s = settings_store.school()
    assert s.name == "Hill School" and s.test_time_note == "No tests at lunch." and s.accommodations == ("Extra time",)
    form = rapp.extensions["request_store"].get("evals_meta", "form")
    assert form["form"]["intro"] == "Hello from the school."
    assert admin.get("/api/setup/check").get_json()["pending"] == []


def test_about_your_school_settings(admin, rapp):  # noqa: F811
    assert admin.post("/api/settings/admins", {"values": {"timezone": "Mars/Base"}}).status_code == 400
    assert admin.post("/api/settings/admins", {"values": {"name": "Hill School", "timezone": "America/New_York",
                                                          "year_start_month": 8}}).status_code == 200
    with rapp.app_context():
        settings_store.forget()
        s = settings_store.school()
    assert (s.name, s.timezone, s.year_start_month) == ("Hill School", "America/New_York", 8)


def test_setup_check_names_the_failing_step_and_a_gmail_problem(admin, rapp):  # noqa: F811
    from insights import mail

    store = rapp.extensions["request_store"]
    store.put("app_meta", "nightly", {"at": "2099-01-01T00:00:00Z", "ok": False,
                                      "failed": {"reminders": "couldn't send 2 summary email(s): unauthorized_client"}})
    mail.record_gmail(store, ok=False, error="unauthorized_client")
    import dataclasses

    before = rapp.config["SETTINGS"]
    rapp.config["SETTINGS"] = dataclasses.replace(before, calendar_organizer="cal@school.test")
    try:
        lines = {l["key"]: l for l in admin.get("/api/setup/check").get_json()["lines"]}
    finally:
        rapp.config["SETTINGS"] = before
    assert "Reminders: couldn't send 2" in lines["nightly"]["detail"]
    assert lines["email"]["status"] == "ok" and "calendar organizer" in lines["email"]["detail"]
    assert lines["gmail"]["status"] == "fail" and "unauthorized_client" in lines["gmail"]["detail"]
    assert "gmail.send" in lines["gmail"]["fix"]


def test_setup_check_covers_the_optional_parts(admin, rapp, monkeypatch):  # noqa: F811
    from insights import accounts, slack
    from insights.google import GoogleAuth, GoogleError

    def refused(self, who, scope):
        raise GoogleError("unauthorized_client: Client is unauthorized to retrieve access tokens")
    monkeypatch.setattr(GoogleAuth, "delegated_token", refused)

    lines = {l["key"]: l for l in admin.get("/api/setup/check").get_json()["lines"]}
    # Off until a school uses them, each with where to start.
    assert lines["slack"]["status"] == "skip" and "manifest" in lines["slack"]["fix"]
    assert lines["accounts"]["status"] == "skip" and lines["docket"]["status"] == "skip"
    assert "veracross" not in lines  # Blackbaud is the default choice
    store = rapp.extensions["request_store"]
    store.put(*slack.DOC, {"sealed": "x", "team": "Hill School", "failing": "token_revoked"})
    store.put(*accounts.CONFIG, {"google_admin": "it@school.test"})
    with rapp.app_context():
        settings_store.save("admins", {"docket_on": True, "sis": "veracross"}, "Test")
    lines = {l["key"]: l for l in admin.get("/api/setup/check").get_json()["lines"]}
    assert lines["slack"]["status"] == "fail" and "Hill School" in lines["slack"]["detail"]
    assert lines["accounts"]["status"] == "fail" and accounts.SCOPE in lines["accounts"]["fix"]
    assert lines["docket"]["status"] == "ok"  # tests keep Docket in memory
    assert lines["veracross"]["status"] == "warn" and "client ID" in lines["veracross"]["fix"]


class _Answer:
    def __init__(self, status, body=None):
        self.status_code, self._body = status, body

    def json(self):
        return self._body


def test_a_public_address_is_checked_and_used_for_outside_links(admin, rapp, monkeypatch):  # noqa: F811
    import dataclasses
    import hashlib

    s = rapp.config["SETTINGS"]
    assert {l["key"]: l for l in admin.get("/api/setup/check").get_json()["lines"]}["public"]["status"] == "skip"
    assert s.public_url == s.tool_base_url
    me = admin.get("/health").get_json()["insights"]
    assert me == hashlib.sha256(s.tool_base_url.encode()).hexdigest()[:12]

    rapp.config["SETTINGS"] = dataclasses.replace(s, public_base_url="https://insights.school.test")
    assert rapp.config["SETTINGS"].public_url == "https://insights.school.test"
    answers = {"/health": _Answer(200, {"ok": True, "insights": me}), "/home": _Answer(404)}
    asked = []
    real = rapp.extensions["http"].get

    def get(url, *a, **kw):
        if not url.startswith("https://insights.school.test"):
            return real(url, *a, **kw)
        asked.append(url)
        return answers[url.removeprefix("https://insights.school.test")]
    monkeypatch.setattr(rapp.extensions["http"], "get", get)

    def line():
        return {l["key"]: l for l in admin.get("/api/setup/check").get_json()["lines"]}["public"]
    assert line()["status"] == "ok" and asked[0] == "https://insights.school.test/health"
    answers["/home"] = _Answer(200, {})   # a proxy that passes on everything
    assert line()["status"] == "warn" and "deploy/cloudflare" in line()["fix"]
    answers["/health"] = _Answer(200, {"ok": True, "insights": "someone-else"})
    assert line()["status"] == "fail" and "INSIGHTS_ORIGIN" in line()["fix"]
