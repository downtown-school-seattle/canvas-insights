"""Data retention: the school's rules written out as a policy, a check of
where things stand, and the actions an admin takes from it, each guarded."""

from datetime import datetime, timedelta, timezone

import pytest

from insights import lifecycle as lc
from insights import outside, retention

from .fake_directory import GOOGLE, FakeGoogle
from .test_blackbaud import admin, bbapp  # noqa: F401
from .test_curriculum import INSTRUCTOR_ROLE
from .test_desk import Person


def ago(days):
    return (datetime.now(timezone.utc) - timedelta(days=days)).isoformat(timespec="seconds").replace("+00:00", "Z")


@pytest.fixture
def directory(bbapp, admin, monkeypatch):  # noqa: F811
    monkeypatch.setattr("insights.google.GoogleAuth.delegated_token", lambda self, subject, scope: "tok")
    fake = FakeGoogle([
        {"primaryEmail": "old.staff@school.test", "orgUnitPath": "/Staff", "suspended": True, "lastLoginTime": ago(500), "fullName": "Old Staff"},
        {"primaryEmail": "recent@school.test", "orgUnitPath": "/Staff", "suspended": True, "lastLoginTime": ago(20)},
        {"primaryEmail": "tracked@school.test", "orgUnitPath": "/Students/2025", "suspended": True, "lastLoginTime": ago(30)},
        {"primaryEmail": "idle@school.test", "orgUnitPath": "/Staff", "lastLoginTime": ago(300), "creationTime": ago(900)},
        {"primaryEmail": "never@school.test", "orgUnitPath": "/Students/2030", "lastLoginTime": "1970-01-01T00:00:00.000Z",
         "creationTime": ago(400)},
        {"primaryEmail": "busy@school.test", "orgUnitPath": "/Staff", "lastLoginTime": ago(1), "creationTime": ago(900)},
        {"primaryEmail": "keeper@school.test", "orgUnitPath": "/Staff", "lastLoginTime": ago(5)},
        {"primaryEmail": "shared@school.test", "orgUnitPath": "/Shared", "suspended": True, "lastLoginTime": ago(900)},
    ])
    bbapp.extensions["http"].mount(GOOGLE, fake)
    assert admin.post("/api/lifecycle", {"google_admin": "it@school.test"}).status_code == 200
    bbapp.extensions["request_store"].put(lc.PEOPLE, "tracked@school.test", {"suspended_at": ago(400)})
    return fake


def finding(view, rule, level=None):
    return next(f for f in view["last"]["findings"] if f["rule"] == rule and (level is None or f["level"] == level))


def test_the_policy_is_written_from_the_rules(bbapp, fake, admin):  # noqa: F811
    teacher = Person(bbapp, fake, 2004, INSTRUCTOR_ROLE, "ari@school.test", "Ari Advisor")
    assert teacher.get("/api/retention").status_code == 403
    view = admin.get("/api/retention").get_json()
    texts = {p["key"]: p["text"] for p in view["policy"]}
    assert "365 days" in texts["former_accounts"] and "Each summer" in texts["reviews"] and "not legal advice" in view["not_advice"]
    view = admin.post("/api/retention", {"rules": {"former_accounts": {"days": 180}, "dormant": {"on": False}},
                                         "adopt": True}).get_json()
    texts = {p["key"]: p["text"] for p in view["policy"]}
    assert "180 days" in texts["former_accounts"] and "dormant" not in texts
    assert view["config"]["adopted"]["by"] == "Avery Admin"
    assert admin.post("/api/retention", {"rules": {"history": {"days": "a while"}}}).status_code == 400
    assert admin.post("/api/retention", {"drive_to": "not an email"}).status_code == 400


def test_the_check_finds_accounts_past_the_policy(bbapp, fake, admin, directory):  # noqa: F811
    view = admin.post("/api/retention", {"check": True}).get_json()
    old = {i["email"]: i for i in finding(view, "former_accounts", "act")["items"]}
    # Insights' own date when it suspended them; otherwise the last sign-in. Never outside the managed units.
    assert set(old) == {"old.staff@school.test", "tracked@school.test"}
    assert old["tracked@school.test"]["how"] == "suspended" and old["old.staff@school.test"]["how"] == "last signed in"
    idle = {i["email"]: i["how"] for i in finding(view, "dormant")["items"]}
    assert idle == {"idle@school.test": "last signed in", "never@school.test": "never signed in"}
    reviews = [f for f in view["last"]["findings"] if f["rule"].startswith("review:")]
    assert len(reviews) == len(retention.REVIEWS) and all(f["level"] == "review" for f in reviews)
    req = finding(view, "requests")
    assert req["level"] == "act" and "keeps every planned absence" in req["text"]


def test_deleting_accounts_needs_their_files_handed_on_and_the_number_typed(bbapp, fake, admin, directory):  # noqa: F811
    admin.post("/api/retention", {"check": True})
    emails = ["old.staff@school.test", "tracked@school.test"]
    r = admin.post("/api/retention/act", {"action": "delete", "emails": emails, "confirm": "yes"})
    assert r.status_code == 400 and "Type 2" in r.get_json()["message"]
    res = admin.post("/api/retention/act", {"action": "delete", "emails": emails, "confirm": "2"}).get_json()["results"]
    assert not any(x["ok"] for x in res.values()) and "Hand on their Drive files first" in res["tracked@school.test"]["message"]
    # Hand Old Staff's files to someone, then delete; Tracked's are deleted with "none to hand on".
    r = admin.post("/api/retention/act", {"action": "transfer", "emails": ["old.staff@school.test"], "to": "nobody@school.test"})
    assert r.status_code == 400
    res = admin.post("/api/retention/act", {"action": "transfer", "emails": ["old.staff@school.test", "busy@school.test"],
                                            "to": "keeper@school.test"}).get_json()["results"]
    assert res["old.staff@school.test"]["ok"] and not res["busy@school.test"]["ok"]       # not in the list
    t = directory.transfers[0]
    assert t["oldOwnerUserId"] == directory.users["old.staff@school.test"]["id"]
    assert t["applicationDataTransfers"][0]["applicationId"] == "55656082996"
    res = admin.post("/api/retention/act", {"action": "delete", "emails": ["old.staff@school.test"], "confirm": "1"}).get_json()["results"]
    assert res["old.staff@school.test"]["ok"] and "old.staff@school.test" not in directory.users
    res = admin.post("/api/retention/act", {"action": "delete", "emails": ["tracked@school.test"], "confirm": "1",
                                            "without_transfer": True}).get_json()["results"]
    assert res["tracked@school.test"]["ok"]
    # Something not on the list is never deleted.
    res = admin.post("/api/retention/act", {"action": "delete", "emails": ["busy@school.test"], "confirm": "1",
                                            "without_transfer": True}).get_json()["results"]
    assert not res["busy@school.test"]["ok"] and "busy@school.test" in directory.users
    said = {r["what"] for r in bbapp.extensions["request_store"].all(outside.LOG)}
    assert "Deleted the Google account old.staff@school.test" in said


def test_unused_accounts_suspended_and_old_history_trimmed(bbapp, fake, admin, directory):  # noqa: F811
    store = bbapp.extensions["request_store"]
    store.create(outside.LOG, {"at": ago(1000), "what": "old"})
    store.create(outside.LOG, {"at": ago(3), "what": "new"})
    admin.post("/api/retention", {"check": True})
    res = admin.post("/api/retention/act", {"action": "suspend", "emails": ["idle@school.test", "busy@school.test"]}).get_json()["results"]
    assert res["idle@school.test"]["ok"] and not res["busy@school.test"]["ok"]
    assert directory.users["idle@school.test"]["suspended"] and not directory.users["busy@school.test"]["suspended"]
    assert admin.post("/api/retention/act", {"action": "trim_history"}).get_json()["deleted"] == 1
    assert {d["what"] for d in store.all(outside.LOG)} >= {"new"} and "old" not in {d["what"] for d in store.all(outside.LOG)}


def test_yearly_reviews_are_ticked(bbapp, fake, admin, directory):  # noqa: F811
    view = admin.post("/api/retention/act", {"action": "reviewed", "key": "slack", "note": "90 days"}).get_json()
    f = finding(view, "review:slack")
    assert f["level"] == "ok" and f["reviewed"]["by"] == "Avery Admin"
    assert admin.post("/api/retention/act", {"action": "reviewed", "key": "nope"}).status_code == 400
    assert admin.post("/api/retention/act", {"action": "explode"}).status_code == 400


def test_without_google_the_rest_is_still_checked(bbapp, fake, admin):  # noqa: F811
    view = admin.post("/api/retention", {"check": True}).get_json()
    assert any(f["level"] == "setup" for f in view["last"]["findings"])
    assert finding(view, "history")["level"] == "ok"
