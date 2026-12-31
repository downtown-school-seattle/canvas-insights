"""The rest of an account manager in Account changes: signatures, school calendars, class shared drives, Drive
handover for leavers and door access in UniFi Access, planned with the accounts and made the same way."""

from datetime import date

import pytest

from insights import lifecycle as lc
from insights import workspace

from .fake_directory import GOOGLE, UNIFI, WORKSPACE_HOSTS, FakeGoogle, FakeUniFi, FakeWorkspace
from .test_blackbaud import admin, bbapp  # noqa: F401
from .test_lifecycle import CFG, g, person

TODAY = date(2027, 8, 20)


def test_signatures_are_filled_in_escaped_and_skip_empty_lines():
    tmpl = "{name}\n{title}, {school}\n{phone}\nSent from <script>"
    sig = workspace.render_signature(tmpl, {"name": "Ana <b>Aspen</b>"}, {"title": "", "phone": "555"}, "Hill School")
    assert sig == "Ana &lt;b&gt;Aspen&lt;/b&gt;<br>, Hill School<br>555<br>Sent from &lt;script&gt;"
    assert workspace.render_signature("{title}", {}, {"title": ""}, "") == ""


def test_the_plan_sets_what_differs_and_leaves_what_matches():
    who = {"ana@school.test": {**person("Ana", "Aspen", kind="staff", email="ana@school.test"), "email": "ana@school.test"}}
    gs = {"ana@school.test": {**g("ana@school.test", unit="/Staff"), "title": "Teacher"}}
    cfg = {**CFG, "signatures_on": True, "signature_staff": "{name}\n{title}", "staff_calendars": ["events@school.test"]}
    acts = workspace.plan(who, {"ana@school.test"}, {}, gs, cfg, TODAY)
    assert sorted((a["system"], a["verb"]) for a in acts) == [("calendar", "calendar_add"), ("gmail", "signature")]
    sig = next(a for a in acts if a["verb"] == "signature")
    state = {"ana@school.test": {"signature": sig["fp"], "calendars": ["events@school.test"]}}
    assert workspace.plan(who, {"ana@school.test"}, state, gs, cfg, TODAY) == []
    # A suspended account gets neither.
    gs["ana@school.test"]["suspended"] = True
    assert workspace.plan(who, {"ana@school.test"}, {}, gs, cfg, TODAY) == []


def test_class_drives_are_one_per_class_with_teachers_managing():
    rows = [{"lead": 601, "course": "Algebra 1", "identifier": "ALG1-2", "code": "ALG1",
             "teachers": [{"email": "tara@school.test", "name": "Tara Teacher"}],
             "students": [{"email": "s1@school.test", "left": ""}, {"email": "gone@school.test", "left": "2027-01-01"}]},
            {"lead": 601, "course": "Algebra 1", "identifier": "ALG1-2", "code": "ALG1", "teachers": [],
             "students": [{"email": "s2@school.test", "left": ""}]}]
    cls = workspace.classes(rows, TODAY)
    assert len(cls) == 1 and sorted(p["email"] for p in cls[0]["students"]) == ["s1@school.test", "s2@school.test"]
    cfg = {**CFG, "drives_on": True}
    acts = workspace.plan({}, set(), {}, {}, cfg, TODAY, classes_now=cls, drives={}, year="2027-28")
    assert len(acts) == 1 and acts[0]["verb"] == "drive_create" and acts[0]["target"] == "Algebra 1 ALG1-2 2027-28"
    assert ("tara@school.test", "organizer") in acts[0]["members"] and ("s1@school.test", "writer") in acts[0]["members"]
    drives = {"601": {"drive_id": "d1", "name": "Algebra 1 ALG1-2 2027-28"}}
    acts = workspace.plan({}, set(), {}, {}, cfg, TODAY, classes_now=cls, drives=drives,
                          drive_members={"601": {"tara@school.test": "organizer", "s1@school.test": "writer"}}, year="2027-28")
    assert [(a["verb"], a["email"]) for a in acts] == [("drive_add", "s2@school.test")]


def test_a_leavers_drive_goes_to_the_person_named_after_the_grace_days():
    state = {"old@school.test": {"first_seen": "2026-09-01", "name": "Old Hand", "kind": "staff", "missing_since": "2027-08-01"}}
    cfg = {**CFG, "handover_to": "archive@school.test", "grace_staff": 14}
    plan = lc.build([], state, [g("old@school.test", unit="/Staff")], {}, None, cfg, TODAY)
    t = next(a for a in plan["actions"] if a["verb"] == "transfer")
    assert t["target"] == "archive@school.test" and t["due"] == "2027-08-15" and t["auto"] == "google_transfer"
    state["old@school.test"]["transferred_at"] = "2027-08-16"
    assert not [a for a in lc.build([], state, [g("old@school.test", unit="/Staff")], {}, None, cfg, TODAY)["actions"]
                if a["verb"] == "transfer"]


@pytest.fixture
def google(bbapp, monkeypatch):  # noqa: F811
    monkeypatch.setattr("insights.google.GoogleAuth.delegated_token", lambda self, subject, scope: f"tok-{subject}-{scope[-10:]}")
    fake = FakeGoogle([{"primaryEmail": "old@school.test", "orgUnitPath": "/Staff", "fullName": "Old Hand"},
                       {"primaryEmail": "archive@school.test", "orgUnitPath": "/Staff", "fullName": "Archive"}])
    bbapp.extensions["http"].mount(GOOGLE, fake)
    ws = FakeWorkspace()
    for host in WORKSPACE_HOSTS:
        bbapp.extensions["http"].mount(host, ws)
    return fake, ws


def _setup(admin, monkeypatch, people, **extra):  # noqa: F811
    monkeypatch.setattr(lc, "records", lambda: [dict(p) for p in people])
    r = admin.post("/api/lifecycle", {"google_on": True, "google_admin": "it@school.test", "domain": "school.test",
                                      "grace_student": 0, "grace_staff": 0, **extra})
    assert r.status_code == 200, r.get_json()


def test_signatures_and_calendars_are_made_and_remembered(bbapp, fake, admin, google, monkeypatch):  # noqa: F811
    _, ws = google
    old = person("Old", "Hand", kind="staff", email="old@school.test")
    _setup(admin, monkeypatch, [old], signatures_on=True, signature_staff="{name}\n{school}",
           staff_calendars="events@school.test")
    plan = admin.post("/api/lifecycle", {"check": True}).get_json()["plan"]
    mine = [a for a in plan["actions"] if a["system"] in ("gmail", "calendar")]
    assert sorted(a["verb"] for a in mine) == ["calendar_add", "signature"]
    r = admin.post("/api/lifecycle/apply", {"ids": [a["id"] for a in mine]}).get_json()
    assert r["done"] == 2, r
    assert ws.signatures["old@school.test"].startswith("Old Hand<br>") and ws.calendars["old@school.test"] == {"events@school.test"}
    # Remembered: the next check has nothing more for them.
    plan = admin.post("/api/lifecycle", {"check": True}).get_json()["plan"]
    assert not [a for a in plan["actions"] if a["system"] in ("gmail", "calendar")]
    assert "https://www.googleapis.com/auth/gmail.settings.basic" in admin.get("/api/lifecycle").get_json()["scopes"]


def test_class_drives_from_blackbaud_are_made_once_with_members(bbapp, fake, admin, google, monkeypatch):  # noqa: F811
    from insights import sis

    _, ws = google
    rows = [{"lead": 601, "course": "Algebra 1", "identifier": "ALG1-2", "code": "ALG1",
             "teachers": [{"email": "tara@school.test", "name": "Tara"}], "students": [{"email": "s1@school.test", "left": ""}]}]

    class P:
        def academic_rosters(self, label, levels):
            return [dict(r) for r in rows]

        def year_label(self, year):
            return year

    monkeypatch.setattr(sis, "provider", lambda: P())
    _setup(admin, monkeypatch, [person("Old", "Hand", kind="staff", email="old@school.test")], drives_on=True)
    plan = admin.post("/api/lifecycle", {"check": True}).get_json()["plan"]
    make = next(a for a in plan["actions"] if a["verb"] == "drive_create")
    assert admin.post("/api/lifecycle/apply", {"ids": [make["id"]]}).get_json()["done"] == 1
    (d,) = ws.drives.values()
    assert d["members"] == {"tara@school.test": "organizer", "s1@school.test": "writer"}
    rows[0]["students"].append({"email": "s2@school.test", "left": ""})
    plan = admin.post("/api/lifecycle", {"check": True}).get_json()["plan"]
    assert [(a["verb"], a["email"]) for a in plan["actions"] if a["system"] == "drive"] == [("drive_add", "s2@school.test")]
    assert admin.post("/api/lifecycle", {"drive_name": "Class"}).status_code == 400


def test_door_access_in_unifi_replaces_the_door_list(bbapp, fake, admin, google, monkeypatch):  # noqa: F811
    doors = FakeUniFi([{"email": "left@school.test"}])
    bbapp.extensions["http"].mount(UNIFI, doors)
    old = person("Old", "Hand", kind="staff", email="old@school.test")
    _setup(admin, monkeypatch, [old], unifi_on=True, unifi_url=UNIFI, unifi_staff_policies="policy-staff-1",
           unifi_key="uni-token")
    admin.post("/api/lifecycle", {"check": True})                         # the first check notes who's here
    store = bbapp.extensions["request_store"]
    store.put(lc.PEOPLE, "left@school.test", {"name": "Lee Left", "kind": "staff", "first_seen": "2026-09-01",
                                               "missing_since": "2026-12-01"})
    plan = admin.post("/api/lifecycle", {"check": True}).get_json()["plan"]
    uni = {(a["verb"], a["email"]) for a in plan["actions"] if a["system"] == "unifi"}
    assert uni == {("create", "old@school.test"), ("deactivate", "left@school.test")}
    assert not [a for a in plan["actions"] if a["system"] == "door"]
    r = admin.post("/api/lifecycle/apply", {"ids": [a["id"] for a in plan["actions"] if a["system"] == "unifi"]}).get_json()
    assert r["done"] == 2, r
    made = next(u for u in doors.users.values() if u["user_email"] == "old@school.test")
    assert made["policies"] == ["policy-staff-1"] and doors.users["u0"]["status"] == "DEACTIVATED"
    assert all(c[3] == "Bearer uni-token" for c in doors.calls)
    assert "uni-token" not in str(store.get("app_meta", "unifi"))       # sealed
    assert admin.post("/api/lifecycle", {"unifi_url": "http://doors"}).status_code == 400


def test_graduates_move_to_the_alumni_unit_and_are_suspended_later():
    state = {"sam@school.test": {"first_seen": "2023-09-01", "name": "Sam Senior", "kind": "student", "year": "2027",
                                 "missing_since": "2027-06-15"},
             "lee@school.test": {"first_seen": "2025-09-01", "name": "Lee Left", "kind": "student", "year": "2029",
                                 "missing_since": "2027-06-15"}}
    cfg = {**CFG, "graduates_unit": "/Alumni", "graduates_keep_days": 90, "grace_student": 7}
    gs = [g("sam@school.test", unit="/Students/2027"), g("lee@school.test", unit="/Students/2029")]
    acts = {(a["email"], a["verb"]): a for a in lc.build([], state, gs, {}, None, cfg, TODAY)["actions"] if a["system"] == "google"}
    assert acts[("sam@school.test", "move")]["target"] == "/Alumni" and acts[("sam@school.test", "move")]["due"] == "2027-06-22"
    assert acts[("sam@school.test", "suspend")]["due"] == "2027-09-13"        # 90 days after they left
    assert acts[("lee@school.test", "suspend")]["due"] == "2027-06-22"        # not a graduate: suspended after the grace days
    # Once in /Alumni (a unit Insights may suspend in), only the later suspension is left; 0 days keeps them.
    gs[0]["unit"] = "/Alumni"
    acts = [(a["email"], a["verb"]) for a in lc.build([], state, gs, {}, None, cfg, TODAY)["actions"] if a["system"] == "google"]
    assert ("sam@school.test", "suspend") in acts and ("sam@school.test", "move") not in acts
    acts = [(a["email"], a["verb"]) for a in lc.build([], state, gs, {}, None, {**cfg, "graduates_keep_days": 0}, TODAY)["actions"]]
    assert ("sam@school.test", "suspend") not in acts
