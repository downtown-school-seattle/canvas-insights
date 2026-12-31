"""Account changes: who joins and leaves, worked out from the school's
records, and the account changes made from it, by a person or by the
accounts job, with the guardrails that keep automatic changes safe."""

from datetime import date, timedelta

import pytest

from insights import lifecycle as lc
from insights import outside

from .fake_canvas import TEACHER_ID
from .fake_directory import GOOGLE, JUMPCLOUD, FakeGoogle, FakeJumpCloud
from .test_blackbaud import admin, bbapp  # noqa: F401
from .test_curriculum import INSTRUCTOR_ROLE
from .test_desk import Person

TODAY = date(2027, 8, 20)
CFG = {**lc.DEFAULTS, "google_on": True, "google_admin": "it@school.test", "domain": "school.test",
       "student_groups": ["students@school.test"], "class_groups": "class-of-{year}@school.test",
       "staff_groups": ["staff@school.test"], "automatic": {k: False for k in lc.AUTO}}


def person(first, last, kind="student", email="", year="2030", bb_id=None):
    return {"key": email or f"bb:{bb_id or first}", "email": email, "name": f"{first} {last}", "first": first, "last": last,
            "kind": kind, "bb_id": str(bb_id or abs(hash(first + last)) % 10000), "year": year if kind == "student" else ""}


def g(email, unit="/Students/2030", suspended=False, name=""):
    return {"id": email, "email": email, "name": name or email.split("@")[0].replace(".", " "), "suspended": suspended,
            "unit": unit, "last_login": "", "created": ""}


def verbs(plan):
    return sorted((a["system"], a["verb"], a["email"], a["target"]) for a in plan["actions"])


# --- The plan (no systems touched) -------------------------------------------------------------


def test_emails_follow_the_pattern_and_never_collide():
    taken = {"ana.aspen30@school.test"}
    assert lc.make_email("{first}.{last}{yy}@{domain}", "Ána", "Aspen-Lee", "2030", "school.test", set()) == "ana.aspenlee30@school.test"
    assert lc.make_email("{first}.{last}{yy}@{domain}", "Ana", "Aspen", "2030", "school.test", taken) == "ana.aspen302@school.test"
    assert lc.make_email("{f}{last}@{domain}", "Ben", "O'Birch", "", "school.test", set()) == "bobirch@school.test"
    assert lc.make_email("{first}{yy}@{domain}", "Cy", "Cedar", "", "school.test", set()) == ""      # needs a year
    assert lc.make_email("no-at-sign", "Cy", "Cedar", "", "school.test", set()) == ""
    assert lc.unit_for("/Students/{year}", "2030") == "/Students/2030" and lc.unit_for("/Students/{year}", "") == "/Students"


def test_the_first_check_only_notes_who_is_here():
    people = [person("Ana", "Aspen", email="ana@school.test")]
    plan = lc.build(people, {}, [g("ana@school.test", unit="/Elsewhere")], {}, None, CFG, TODAY)
    assert not [a for a in plan["actions"] if a["verb"] in ("arrive", "move")]
    assert plan["notes"] and plan["present"] == ["ana@school.test"]


def test_joining_makes_an_account_groups_and_the_blackbaud_email():
    state = {"old@school.test": {"first_seen": "2026-09-01", "name": "Old Hand", "kind": "staff"}}
    people = [person("Ana", "Aspen", bb_id=11), person("Ben", "Birch", kind="staff", bb_id=12),
              person("Old", "Hand", kind="staff", email="old@school.test")]
    groups = {"students@school.test": set(), "class-of-2030@school.test": set(), "staff@school.test": {"old@school.test"}}
    plan = lc.build(people, state, [g("old@school.test", unit="/Staff")], groups, None, CFG, TODAY)
    got = verbs(plan)
    assert ("google", "create", "ana.aspen30@school.test", "/Students/2030") in got
    assert ("google", "create", "ben.birch@school.test", "/Staff") in got
    assert ("google", "group_add", "ana.aspen30@school.test", "class-of-2030@school.test") in got
    assert ("google", "group_add", "ana.aspen30@school.test", "students@school.test") in got
    assert ("google", "group_add", "ben.birch@school.test", "staff@school.test") in got
    assert ("blackbaud", "email", "ana.aspen30@school.test", "ana.aspen30@school.test") in got
    assert ("door", "arrive", "ana.aspen30@school.test", "") in got and ("signin", "arrive", "ben.birch@school.test", "") in got
    assert not [a for a in plan["actions"] if a["email"] == "old@school.test"]   # here and in order: nothing to do
    assert all(a["auto"] for a in plan["actions"] if a["system"] == "google")
    assert not any(a["auto"] for a in plan["actions"] if a["system"] in ("blackbaud", "door", "signin"))


def test_an_account_already_there_under_the_pattern_is_theirs_not_a_new_one():
    people = [person("Ana", "Aspen", bb_id=11)]
    plan = lc.build(people, {"x@school.test": {"first_seen": "2026-01-01"}}, [g("ana.aspen30@school.test", name="Ana Aspen")],
                    {}, None, CFG, TODAY)
    assert ("blackbaud", "email", "ana.aspen30@school.test", "ana.aspen30@school.test") in verbs(plan)
    assert not [a for a in plan["actions"] if a["verb"] == "create"]
    # Someone else's account under that name: a new address for this person.
    plan = lc.build(people, {"x@school.test": {"first_seen": "2026-01-01"}}, [g("ana.aspen30@school.test", name="Anabel Other")],
                    {}, None, CFG, TODAY)
    assert ("google", "create", "ana.aspen302@school.test", "/Students/2030") in verbs(plan)


def test_leaving_waits_for_the_grace_days_and_only_for_people_seen_before():
    state = {"gone@school.test": {"first_seen": "2025-09-01", "missing_since": "2027-08-01", "name": "Gone Student", "kind": "student"},
             "staff.gone@school.test": {"first_seen": "2025-09-01", "missing_since": "2027-08-18", "name": "Gone Staff", "kind": "staff"}}
    google = [g("gone@school.test"), g("staff.gone@school.test", unit="/Staff"), g("never.seen@school.test"),
              g("shared@school.test", unit="/Shared")]
    groups = {"students@school.test": {"gone@school.test"}, "staff@school.test": {"staff.gone@school.test"}}
    plan = lc.build([], state, google, groups, None, CFG, TODAY)
    sus = {a["email"]: a for a in plan["actions"] if a["verb"] == "suspend"}
    assert set(sus) == {"gone@school.test", "staff.gone@school.test"}          # never one Insights hasn't seen
    assert sus["gone@school.test"]["due"] == "2027-08-31" and lc.status(sus["gone@school.test"], TODAY) == "waiting"
    assert sus["staff.gone@school.test"]["due"] == "2027-09-01"
    assert ("google", "group_remove", "gone@school.test", "students@school.test") in verbs(plan)
    assert lc.status(sus["gone@school.test"], date(2027, 9, 1)) == "ready"
    # Outside the managed units, or on the never list: left alone.
    cfg = {**CFG, "never": ["gone@school.test"]}
    assert "gone@school.test" not in {a["email"] for a in lc.build([], state, google, groups, None, cfg, TODAY)["actions"]}
    state["shared@school.test"] = {"first_seen": "2025-01-01", "missing_since": "2026-01-01", "kind": "staff"}
    assert not [a for a in lc.build([], state, google, {}, None, CFG, TODAY)["actions"]
                if a["email"] == "shared@school.test" and a["verb"] == "suspend"]


def test_a_temporary_staff_member_leaves_on_their_end_date_and_a_hold_stops_it():
    sub = person("Sam", "Sub", kind="staff", email="sam@school.test")
    state = {"sam@school.test": {"first_seen": "2027-01-05", "end_date": "2027-08-15", "kind": "staff", "name": "Sam Sub"}}
    plan = lc.build([sub], state, [g("sam@school.test", unit="/Staff")], {}, None, CFG, TODAY)
    s = next(a for a in plan["actions"] if a["verb"] == "suspend")
    assert s["due"] == "2027-08-15" and lc.status(s, TODAY) == "ready"
    state["sam@school.test"]["hold_until"] = "2027-09-30"
    plan = lc.build([sub], state, [g("sam@school.test", unit="/Staff")], {}, None, CFG, TODAY)
    assert not [a for a in plan["actions"] if a["verb"] == "suspend"]
    gone = {**state["sam@school.test"], "missing_since": "2027-08-01"}
    plan = lc.build([], {"sam@school.test": gone}, [g("sam@school.test", unit="/Staff")], {}, None, CFG, TODAY)
    assert lc.status(next(a for a in plan["actions"] if a["verb"] == "suspend"), TODAY) == "held"


def test_returning_and_staff_in_jumpcloud():
    cfg = {**CFG, "jumpcloud_on": True}
    people = [person("Ana", "Aspen", email="ana@school.test"), person("Ben", "Birch", kind="staff", bb_id=12),
              person("Cy", "Cedar", kind="staff", email="cy@school.test")]
    state = {"ana@school.test": {"first_seen": "2025-01-01"}, "cy@school.test": {"first_seen": "2025-01-01"}}
    jc = [{"id": "j1", "email": "cy@school.test", "suspended": True}]
    plan = lc.build(people, state, [g("ana@school.test", suspended=True)], {}, jc, cfg, TODAY)
    got = verbs(plan)
    assert ("google", "unsuspend", "ana@school.test", "/Students/2030") in got
    assert ("jumpcloud", "create", "ben.birch@school.test", "") in got
    assert ("jumpcloud", "unsuspend", "cy@school.test", "") in got
    assert not [a for a in plan["actions"] if a["system"] == "google" and a["verb"] == "create"]   # JumpCloud makes staff's


def test_someone_with_no_email_and_no_way_to_make_one_is_listed():
    plan = lc.build([person("Dee", "", bb_id=5)], {"x": {"first_seen": "2025-01-01"}}, [], {}, None, CFG, TODAY)
    assert [a["verb"] for a in plan["actions"] if a["name"].strip() == "Dee"] == ["needs_email"]


# --- The page, the changes and the accounts job ------------------------------------------------


@pytest.fixture
def directory(bbapp, monkeypatch):  # noqa: F811
    monkeypatch.setattr("insights.google.GoogleAuth.delegated_token", lambda self, subject, scope: f"tok-{subject}-{scope[-10:]}")
    fake = FakeGoogle([{"primaryEmail": "old@school.test", "orgUnitPath": "/Staff", "fullName": "Old Hand"},
                       {"primaryEmail": "left@school.test", "orgUnitPath": "/Students/2027", "fullName": "Lee Left"}],
                      {"students@school.test": {"left@school.test"}, "staff@school.test": {"old@school.test"}})
    bbapp.extensions["http"].mount(GOOGLE, fake)
    return fake


def setup(admin, monkeypatch, people):  # noqa: F811
    monkeypatch.setattr(lc, "records", lambda: [dict(p) for p in people])
    r = admin.post("/api/lifecycle", {"google_on": True, "google_admin": "it@school.test", "domain": "school.test",
                                      "student_groups": "students@school.test", "staff_groups": ["staff@school.test"],
                                      "grace_student": 0, "grace_staff": 0})
    assert r.status_code == 200, r.get_json()


def test_only_admins_and_bad_settings_are_refused(bbapp, fake, admin, monkeypatch):  # noqa: F811
    teacher = Person(bbapp, fake, 2004, INSTRUCTOR_ROLE, "ari@school.test", "Ari Advisor")
    assert teacher.get("/api/lifecycle").status_code == 403
    assert teacher.post("/api/lifecycle/apply", {"ids": ["x"]}).status_code == 403
    assert admin.post("/api/lifecycle", {"student_email": "no at sign"}).status_code == 400
    assert admin.post("/api/lifecycle", {"class_groups": "class-of@school.test"}).status_code == 400
    assert admin.post("/api/lifecycle", {"grace_staff": "soon"}).status_code == 400
    assert admin.post("/api/lifecycle/apply", {"ids": ["x"]}).get_json()["message"].startswith("Check first")


def test_check_then_make_the_changes(bbapp, fake, admin, directory, monkeypatch):  # noqa: F811
    old = person("Old", "Hand", kind="staff", email="old@school.test")
    lee = person("Lee", "Left", email="left@school.test", year="2027")
    setup(admin, monkeypatch, [old, lee])
    first = admin.post("/api/lifecycle", {"check": True}).get_json()["plan"]
    assert first["notes"] and first["people"] == 2
    # Lee leaves; Ana joins.
    ana = person("Ana", "Aspen", bb_id=11)
    monkeypatch.setattr(lc, "records", lambda: [dict(old), dict(ana)])
    plan = admin.post("/api/lifecycle", {"check": True}).get_json()["plan"]
    by = {(a["system"], a["verb"], a["email"]): a for a in plan["actions"]}
    make = by[("google", "create", "ana.aspen30@school.test")]
    leave = by[("google", "suspend", "left@school.test")]
    assert make["status"] == "ready" and leave["status"] == "ready"
    out = admin.post("/api/lifecycle/apply", {"ids": [make["id"], leave["id"]]})
    body = out.get_json()
    assert out.headers["Cache-Control"] == "no-store"
    assert body["done"] == 2 and len(body["results"][make["id"]]["password"]) == 16
    assert directory.users["ana.aspen30@school.test"]["orgUnitPath"] == "/Students/2030"
    assert directory.users["left@school.test"]["suspended"] is True
    store = bbapp.extensions["request_store"]
    assert "password" not in str(store.get(*lc.PLAN)) and "password" not in str(store.all(lc.PEOPLE))
    assert store.get(lc.PEOPLE, "left@school.test")["suspended_at"]
    said = {r["what"] for r in store.all(outside.LOG)}
    assert "Made a Google account: ana.aspen30@school.test" in said and "Suspended the Google account left@school.test" in said
    # Done ones aren't made twice.
    again = admin.post("/api/lifecycle/apply", {"ids": [make["id"]]}).get_json()
    assert again["done"] == 0 and directory.calls.count(("POST", "/admin/directory/v1/users", directory.calls[-1][2])) <= 1


def test_a_plan_too_old_or_a_held_person_is_refused(bbapp, fake, admin, directory, monkeypatch):  # noqa: F811
    old = person("Old", "Hand", kind="staff", email="old@school.test")
    setup(admin, monkeypatch, [old, person("Lee", "Left", email="left@school.test", year="2027")])
    admin.post("/api/lifecycle", {"check": True})
    monkeypatch.setattr(lc, "records", lambda: [dict(old)])
    assert admin.post("/api/lifecycle/person", {"email": "left@school.test", "hold_until": "2099-01-01"}).status_code == 200
    plan = admin.post("/api/lifecycle", {"check": True}).get_json()["plan"]
    held = next(a for a in plan["actions"] if a["verb"] == "suspend")
    assert held["status"] == "held"
    assert "held until" in admin.post("/api/lifecycle/apply", {"ids": [held["id"]]}).get_json()["message"]
    assert admin.post("/api/lifecycle/person", {"email": "left@school.test", "hold_until": "tomorrow"}).status_code == 400
    store = bbapp.extensions["request_store"]
    store.update(*lc.PLAN, lambda d: {**d, "at": "2020-01-01T00:00:00+00:00"})
    assert "12 hours old" in admin.post("/api/lifecycle/apply", {"ids": [held["id"]]}).get_json()["message"]


def test_exports_for_door_access_and_sign_in(bbapp, fake, admin, directory, monkeypatch):  # noqa: F811
    old = person("Old", "Hand", kind="staff", email="old@school.test")
    setup(admin, monkeypatch, [old])
    admin.post("/api/lifecycle", {"check": True})
    monkeypatch.setattr(lc, "records", lambda: [dict(old), person("Ana", "Aspen", bb_id=11)])
    plan = admin.post("/api/lifecycle", {"check": True}).get_json()["plan"]
    csv_ = admin.get("/api/lifecycle/export.csv?system=door").get_data(as_text=True)
    assert csv_.splitlines()[0].startswith("Action,First name") and "Add,Ana,Aspen" in csv_
    bb = admin.get("/api/lifecycle/export.csv?system=blackbaud").get_data(as_text=True)
    assert bb.splitlines()[0] == "user_id,firstname,lastname,email" and "ana.aspen30@school.test" in bb
    ids = [a["id"] for a in plan["actions"] if a["system"] == "door"]
    assert admin.post("/api/lifecycle/exported", {"ids": ids}).get_json()["marked"] == 1
    assert "Ana" not in admin.get("/api/lifecycle/export.csv?system=door").get_data(as_text=True)
    assert admin.get("/api/lifecycle/export.csv?system=nope").status_code == 400
    # The next check: still waiting in the sign-in list (not marked), and not again in the door list.
    plan = admin.post("/api/lifecycle", {"check": True}).get_json()["plan"]
    left = {(a["system"], a["verb"]) for a in plan["actions"] if a["first"] == "Ana"}
    assert ("signin", "arrive") in left and ("door", "arrive") not in left
    assert "Add,Ana,Aspen" in admin.get("/api/lifecycle/export.csv?system=signin").get_data(as_text=True)


def test_the_blackbaud_email_is_checked_after_its_written(bbapp):  # noqa: F811
    class W:
        def __init__(self, keeps):
            self.keeps, self.sent = keeps, []

        def update(self, path, body):
            self.sent.append((path, body))

        def read(self, path):
            return {"email": "ana@school.test" if self.keeps else ""}

    a = {"system": "blackbaud", "verb": "email", "bb_id": "11", "target": "ana@school.test"}
    with bbapp.test_request_context():
        w = W(True)
        assert lc._apply_one(a, lc.DEFAULTS, None, None, writer=w) == {"ok": True}
        assert w.sent == [("/v1/users", {"id": 11, "email": "ana@school.test"})]
        assert "didn't keep it" in lc._apply_one(a, lc.DEFAULTS, None, None, writer=W(False))["message"]
        with pytest.raises(lc.PlanError):
            lc._apply_one(a, lc.DEFAULTS, None, None, writer=None)


def test_the_accounts_job_makes_only_the_changes_left_to_it(bbapp, fake, admin, directory, monkeypatch):  # noqa: F811
    old = person("Old", "Hand", kind="staff", email="old@school.test")
    setup(admin, monkeypatch, [old, person("Lee", "Left", email="left@school.test", year="2027")])
    admin.post("/api/lifecycle", {"check": True})
    monkeypatch.setattr(lc, "records", lambda: [dict(old), person("Ana", "Aspen", bb_id=11)])
    # Nothing left to Insights: it only checks and says what's waiting.
    out = lc.run_automatic(bbapp)
    assert out["done"] == 0 and out["waiting"] > 0
    assert "ana.aspen30@school.test" not in directory.users
    # Making accounts and groups is left to it; suspending isn't.
    admin.post("/api/lifecycle", {"automatic": {"google_create": True, "google_groups": True}})
    out = lc.run_automatic(bbapp)
    assert "ana.aspen30@school.test" in directory.users and directory.users["left@school.test"]["suspended"] is False
    assert "ana.aspen30@school.test" in directory.groups["students@school.test"]
    assert "left@school.test" not in directory.groups["students@school.test"]          # groups: leavers taken out
    store = bbapp.extensions["request_store"]
    assert any(n["subject"] == "Account changes" and n["to_id"] == TEACHER_ID for n in store.all("inbox"))
    assert any(r["by"] == "Nightly job" for r in store.all(outside.LOG))                # no request: the job


def test_automatic_suspending_stops_at_the_limit_and_when_the_records_shrink(bbapp, fake, admin, directory, monkeypatch):  # noqa: F811
    people = [person(f"S{i}", "Student", email=f"s{i}@school.test", year="2030") for i in range(30)]
    for p in people:
        directory.users[p["email"]] = {"primaryEmail": p["email"], "id": p["email"], "suspended": False, "orgUnitPath": "/Students/2030"}
    setup(admin, monkeypatch, people)
    admin.post("/api/lifecycle", {"check": True, "automatic": {"google_suspend": True}, "max_auto_suspend": 2})
    # Five leave: only two are suspended tonight.
    monkeypatch.setattr(lc, "records", lambda: [dict(p) for p in people[5:]])
    lc.run_automatic(bbapp)
    assert sum(1 for p in people[:5] if directory.users[p["email"]]["suspended"]) == 2
    # Blackbaud suddenly lists almost nobody: nothing automatic, and the admins hear why.
    monkeypatch.setattr(lc, "records", lambda: [dict(people[29])])
    lc.run_automatic(bbapp)
    assert sum(1 for p in people if directory.users[p["email"]]["suspended"]) == 2
    assert "Nothing is done automatically" in bbapp.extensions["request_store"].get(*lc.PLAN)["halted"]


def test_jumpcloud_key_is_sealed_and_staff_are_made_there(bbapp, fake, admin, directory, monkeypatch):  # noqa: F811
    jc = FakeJumpCloud([])
    bbapp.extensions["http"].mount(JUMPCLOUD, jc)
    old = person("Old", "Hand", kind="staff", email="old@school.test")
    setup(admin, monkeypatch, [old])
    assert admin.post("/api/lifecycle", {"jumpcloud_key": "jc-key", "jumpcloud_on": True,
                                         "jumpcloud_groups": "5f1a2b3c4d5e6f7a8b9c0d1e"}).get_json()["jumpcloud_key"] is True
    raw = str(bbapp.extensions["request_store"].get("app_meta", "jumpcloud"))
    assert "jc-key" not in raw
    admin.post("/api/lifecycle", {"check": True})
    monkeypatch.setattr(lc, "records", lambda: [dict(old), person("Ben", "Birch", kind="staff", bb_id=12)])
    plan = admin.post("/api/lifecycle", {"check": True}).get_json()["plan"]
    make = next(a for a in plan["actions"] if a["system"] == "jumpcloud" and a["verb"] == "create")
    assert admin.post("/api/lifecycle/apply", {"ids": [make["id"]]}).get_json()["done"] == 1
    assert "ben.birch@school.test" in jc.users and jc.members == [("5f1a2b3c4d5e6f7a8b9c0d1e", jc.users["ben.birch@school.test"]["_id"])]
    assert all(c[3] == "jc-key" for c in jc.calls)


def test_google_refusals_say_why(bbapp, directory, monkeypatch):  # noqa: F811
    from insights.directory import DirectoryError, Google

    directory.refuse.add(("POST", "/admin/directory/v1/users"))
    with bbapp.test_request_context():
        gg = Google("it@school.test")
        with pytest.raises(DirectoryError) as e:
            gg.create_user("x@school.test", "X", "Y", "/")
        assert "admin.directory.user" in e.value.message and "it@school.test" in e.value.message
        with pytest.raises(DirectoryError):
            Google("")
        gg.add_member("students@school.test", "left@school.test")     # already in: fine
        gg.remove_member("nobody@school.test", "x@school.test")         # group or member not there: fine


def test_the_accounts_job_runs_each_part_and_the_setup_check_shows_it(bbapp, fake, admin, directory, monkeypatch):  # noqa: F811
    from insights import jobs, setup_check

    old = person("Old", "Hand", kind="staff", email="old@school.test")
    setup(admin, monkeypatch, [old])
    admin.post("/api/lifecycle", {"automatic": {"google_groups": True}})
    assert jobs.accounts_job(bbapp) == 0          # Ravenna isn't set up: skipped, not failed
    store = bbapp.extensions["request_store"]
    assert store.get("app_meta", "accounts_job")["ok"] is True
    with bbapp.test_request_context():
        line = setup_check._accounts_job(store)
    assert line["status"] == "ok" and line["label"] == "Accounts job"
    monkeypatch.setattr(lc, "records", lambda: (_ for _ in ()).throw(lc.PlanError("Connect Blackbaud first")))
    assert jobs.accounts_job(bbapp) == 1
    assert "Connect Blackbaud first" in store.get("app_meta", "accounts_job")["failed"]["account changes"]


def test_a_leaver_stays_on_the_lists_after_their_account_is_suspended(bbapp, fake, admin, directory, monkeypatch):  # noqa: F811
    old = person("Old", "Hand", kind="staff", email="old@school.test")
    setup(admin, monkeypatch, [old, person("Lee", "Left", email="left@school.test", year="2027")])
    admin.post("/api/lifecycle", {"check": True})
    monkeypatch.setattr(lc, "records", lambda: [dict(old)])
    plan = admin.post("/api/lifecycle", {"check": True}).get_json()["plan"]
    sus = next(a for a in plan["actions"] if a["verb"] == "suspend")
    assert admin.post("/api/lifecycle/apply", {"ids": [sus["id"]]}).get_json()["done"] == 1
    plan = admin.post("/api/lifecycle", {"check": True}).get_json()["plan"]
    got = {(a["system"], a["verb"]) for a in plan["actions"] if a["email"] == "left@school.test"}
    assert ("google", "suspend") not in got and {("door", "leave"), ("signin", "leave")} <= got
    door = [a["id"] for a in plan["actions"] if a["system"] == "door"]
    admin.post("/api/lifecycle/exported", {"ids": door})
    plan = admin.post("/api/lifecycle", {"check": True}).get_json()["plan"]
    got = {(a["system"], a["verb"]) for a in plan["actions"] if a["email"] == "left@school.test" and a["system"] in ("door", "signin")}
    assert got == {("signin", "leave")}


def test_a_change_in_its_grace_days_cant_be_made_early(bbapp, fake, admin, directory, monkeypatch):  # noqa: F811
    lee = person("Lee", "Left", email="left@school.test", year="2027")
    setup(admin, monkeypatch, [lee])
    admin.post("/api/lifecycle", {"grace_student": 30})
    admin.post("/api/lifecycle", {"check": True})
    monkeypatch.setattr(lc, "records", lambda: [])
    plan = admin.post("/api/lifecycle", {"check": True}).get_json()["plan"]
    leave = next(a for a in plan["actions"] if a["verb"] == "suspend")
    assert leave["status"] == "waiting"
    out = admin.post("/api/lifecycle/apply", {"ids": [leave["id"]]})
    assert out.status_code == 409 and "grace days" in out.get_json()["message"]
    assert directory.users["left@school.test"].get("suspended") is not True


def test_staff_who_leave_are_suspended_in_jumpcloud_which_suspends_google():
    cfg = {**CFG, "jumpcloud_on": True}
    state = {"old@school.test": {"first_seen": "2025-01-01", "kind": "staff", "name": "Old Hand", "missing_since": "2027-06-01"},
             "kid@school.test": {"first_seen": "2025-01-01", "kind": "student", "name": "Kid", "missing_since": "2027-06-01", "year": "2030"}}
    google = [g("old@school.test", unit="/Staff"), g("kid@school.test")]
    jc = [{"id": "j1", "email": "old@school.test", "suspended": False}]
    plan = lc.build([], state, google, {"staff@school.test": {"old@school.test"}}, jc, cfg, TODAY)
    got = verbs(plan)
    assert ("jumpcloud", "suspend", "old@school.test", "j1") in got
    assert not any(v[:3] == ("google", "suspend", "old@school.test") for v in got)    # JumpCloud does it
    assert ("google", "group_remove", "old@school.test", "staff@school.test") in got
    assert any(v[:3] == ("google", "suspend", "kid@school.test") for v in got)        # students as before
    # A returning staff member: JumpCloud turns them back on, Google follows.
    back = lc.build([person("Old", "Hand", kind="staff", email="old@school.test")], {"old@school.test": {"first_seen": "2025-01-01"}},
                    [g("old@school.test", unit="/Staff", suspended=True)], {}, [{"id": "j1", "email": "old@school.test", "suspended": True}],
                    cfg, TODAY)
    assert ("jumpcloud", "unsuspend", "old@school.test", "") in verbs(back)
    assert not any(v[:2] == ("google", "unsuspend") for v in verbs(back))


def test_the_setup_check_tests_jumpcloud_and_ravenna(bbapp, fake, admin, directory, monkeypatch):  # noqa: F811
    from .fake_directory import RAVENNA, FakeRavenna

    bbapp.extensions["http"].mount(JUMPCLOUD, FakeJumpCloud([{"email": "a@school.test"}]))
    bbapp.extensions["http"].mount(RAVENNA, FakeRavenna([{"id": 1, "is_matriculating": 1}]))
    setup(admin, monkeypatch, [])

    def lines():
        return {x["key"]: x for x in admin.get("/api/setup/check").get_json()["lines"]}
    assert "jumpcloud" not in lines() and "ravenna" not in lines()
    admin.post("/api/lifecycle", {"jumpcloud_on": True})
    assert lines()["jumpcloud"]["status"] == "fail" and "Service Accounts" in lines()["jumpcloud"]["fix"]
    admin.post("/api/lifecycle", {"jumpcloud_key": "wrong"})
    assert lines()["jumpcloud"]["status"] == "fail"
    admin.post("/api/lifecycle", {"jumpcloud_key": "jc-key"})
    assert lines()["jumpcloud"]["status"] == "warn" and "bound to your Google Workspace" in lines()["jumpcloud"]["fix"]
    admin.post("/api/lifecycle", {"jumpcloud_groups": "5f1a2b3c4d5e6f7a8b9c0d1e"})
    assert lines()["jumpcloud"]["status"] == "ok"
    admin.post("/api/admits", {"api_key": "nope"})
    assert lines()["ravenna"]["status"] == "fail"
    admin.post("/api/admits", {"api_key": "rv-key"})
    assert lines()["ravenna"]["status"] == "ok"



# --- New students before their first day ----------------------------------------------------------


class Incoming:
    """A records provider with one student and three enrolled candidates (one of them that same student)."""
    features = {"incoming"}

    def __init__(self, fail=False):
        self.fail, self.asked = fail, []

    def students(self):
        return {1: {"email": "ana@school.test", "name": "Ana Aspen", "first_name": "Ana", "last_name": "Aspen", "grad_year": "2030"}}

    def incoming(self, year):
        self.asked.append(year)
        if self.fail:
            raise RuntimeError("403 not an admissions role")
        return [{"id": "1", "email": "ana@school.test", "first_name": "Ana", "last_name": "Aspen", "name": "Ana Aspen", "grade": 10, "status": "Enrolled"},
                {"id": "2", "email": "family@gmail.com", "first_name": "Cy", "last_name": "Cedar", "name": "Cy Cedar", "grade": 9, "status": "Enrolled"},
                {"id": "3", "email": "dee@school.test", "first_name": "Dee", "last_name": "Dogwood", "name": "Dee Dogwood", "grade": 10, "status": "Enrolled"},
                {"id": "4", "email": "", "first_name": "Eve", "last_name": "Elm", "name": "Eve Elm", "grade": 9, "status": "Active"}]


def test_the_year_new_students_count_for():
    cfg = {**CFG, "incoming_from": "08-01"}
    assert lc.incoming_year(cfg, date(2027, 7, 31)) == "2026-27"      # the year in progress, until August 1
    assert lc.incoming_year(cfg, date(2027, 8, 1)) == "2027-28"
    assert lc.incoming_year(cfg, date(2028, 3, 1)) == "2027-28"
    assert lc.incoming_year({**cfg, "incoming_from": ""}, date(2027, 8, 1)) is None


def test_enrolled_new_students_count_from_august_and_get_accounts(bbapp, monkeypatch):  # noqa: F811
    from insights import sis

    prov = Incoming()
    monkeypatch.setattr(sis, "connected", lambda: True)
    monkeypatch.setattr(sis, "provider", lambda: prov)
    monkeypatch.setattr(lc, "config", lambda: {**CFG, "incoming_from": "08-01", "incoming_by": "status", "incoming_status": "Enrolled"})
    monkeypatch.setattr(lc, "_today", lambda: date(2027, 8, 5))
    with bbapp.test_request_context():
        people = {p["name"]: p for p in lc.records()}
    assert prov.asked == ["2027-28"]
    assert sorted(people) == ["Ana Aspen", "Cy Cedar", "Dee Dogwood"]          # Ana once: she's a student already; Eve isn't enrolled
    assert "incoming" not in people["Ana Aspen"]
    assert people["Cy Cedar"]["email"] == "" and people["Cy Cedar"]["year"] == "2031"      # a family address isn't theirs
    assert people["Dee Dogwood"]["email"] == "dee@school.test" and people["Dee Dogwood"]["year"] == "2030"
    state = {"ana@school.test": {"first_seen": "2026-09-01", "name": "Ana Aspen", "kind": "student"}}
    plan = lc.build(list(people.values()), state, [g("ana@school.test")], {}, None, CFG, date(2027, 8, 5))
    made = {a["email"]: a for a in plan["actions"] if a["verb"] == "create"}
    assert set(made) == {"cy.cedar31@school.test", "dee@school.test"}
    assert made["cy.cedar31@school.test"]["target"] == "/Students/2031"
    assert made["cy.cedar31@school.test"]["why"].startswith("Enrolled in Blackbaud for 2027-28")


def test_new_students_that_cant_be_read_leave_a_note_not_a_failure(bbapp, monkeypatch):  # noqa: F811
    from flask import g as request_g

    from insights import sis

    monkeypatch.setattr(sis, "connected", lambda: True)
    monkeypatch.setattr(sis, "provider", lambda: Incoming(fail=True))
    monkeypatch.setattr(lc, "config", lambda: {**CFG, "incoming_from": "08-01"})
    monkeypatch.setattr(lc, "_today", lambda: date(2027, 8, 5))
    with bbapp.test_request_context():
        assert [p["name"] for p in lc.records()] == ["Ana Aspen"]
        assert "admissions role" in request_g.lifecycle_notes[0]
    monkeypatch.setattr(lc, "config", lambda: {**CFG, "incoming_from": ""})
    prov = Incoming()
    monkeypatch.setattr(sis, "provider", lambda: prov)
    with bbapp.test_request_context():
        lc.records()
    assert prov.asked == []


def test_with_ravenna_its_coming_students_count_whatever_blackbauds_status(bbapp, monkeypatch):  # noqa: F811
    from insights import admits, sis

    prov = Incoming()
    monkeypatch.setattr(sis, "connected", lambda: True)
    monkeypatch.setattr(sis, "provider", lambda: prov)
    monkeypatch.setattr(lc, "config", lambda: {**CFG, "incoming_from": "08-01", "incoming_by": "ravenna", "incoming_status": "Enrolled"})
    monkeypatch.setattr(lc, "_today", lambda: date(2027, 8, 5))
    monkeypatch.setattr(admits, "coming_in_blackbaud", lambda: {"2", "4"})        # Ravenna: Cy and Eve are coming
    with bbapp.test_request_context():
        assert sorted(p["name"] for p in lc.records()) == ["Ana Aspen", "Cy Cedar", "Eve Elm"]
    monkeypatch.setattr(admits, "coming_in_blackbaud", lambda: None)              # no Ravenna: Blackbaud's status decides
    with bbapp.test_request_context():
        assert sorted(p["name"] for p in lc.records()) == ["Ana Aspen", "Cy Cedar", "Dee Dogwood"]


def test_the_new_students_settings_are_checked(bbapp, fake, admin):  # noqa: F811
    assert admin.post("/api/lifecycle", {"incoming_from": "13-40"}).status_code == 400
    assert admin.post("/api/lifecycle", {"incoming_status": ""}).status_code == 400
    r = admin.post("/api/lifecycle", {"incoming_from": "07-15", "incoming_status": "Enrolled - Deposit", "incoming_by": "status"})
    assert r.status_code == 200 and r.get_json()["config"]["incoming_from"] == "07-15"
    assert r.get_json()["config"]["incoming_by"] == "status"
    assert admin.post("/api/lifecycle", {"incoming_by": "anything"}).get_json()["config"]["incoming_by"] == "status"
    assert admin.post("/api/lifecycle", {"incoming_from": ""}).get_json()["config"]["incoming_from"] == ""


def test_blackbaud_candidates_keep_only_names_email_and_grade():
    from insights.sis import BlackbaudProvider

    class Reader:
        def values(self, path, params=None):
            assert path == "/v1/admissions/candidates" and params == {"school_year": "2027 - 2028"}
            return [{"user_id": 7, "first_name": "Cyrus", "preferred_name": "Cy", "last_name": "Cedar", "email": "c@x.test",
                     "entering_grade": "9th Grade", "current_status": "Enrolled", "has_iep": True, "has_504": True},
                    {"user_id": 8, "first_name": "Eve", "last_name": "Elm", "entering_grade": "Kindergarten", "current_status": "enrolled"},
                    {"user_id": 9, "first_name": "Fay", "last_name": "Fir", "current_status": "Applicant"}]

    p = BlackbaudProvider(Reader())
    p.year_label = lambda year: "2027 - 2028"
    got = p.incoming("2027-28")
    assert got == [{"id": "7", "email": "c@x.test", "first_name": "Cy", "last_name": "Cedar", "name": "Cy Cedar", "grade": 9, "status": "Enrolled"},
                   {"id": "8", "email": "", "first_name": "Eve", "last_name": "Elm", "name": "Eve Elm", "grade": None, "status": "enrolled"},
                   {"id": "9", "email": "", "first_name": "Fay", "last_name": "Fir", "name": "Fay Fir", "grade": None, "status": "Applicant"}]
    assert "has_iep" not in str(got) and "True" not in str(got)


def test_a_new_students_google_account_carries_their_id(bbapp, fake, admin, directory, monkeypatch):  # noqa: F811
    old = person("Old", "Hand", kind="staff", email="old@school.test")
    ana = {**person("Ana", "Aspen", bb_id=11), "student_id": "311101"}
    setup(admin, monkeypatch, [old, ana])
    admin.post("/api/lifecycle", {"check": True})      # the first check notes who's here
    plan = admin.post("/api/lifecycle", {"check": True}).get_json()["plan"]
    make = next(a for a in plan["actions"] if a["verb"] == "create" and a["system"] == "google")
    assert make["student_id"] == "311101"
    assert admin.post("/api/lifecycle/apply", {"ids": [make["id"]]}).status_code == 200
    assert directory.users[make["email"]]["externalIds"] == [{"type": "organization", "value": "311101"}]
