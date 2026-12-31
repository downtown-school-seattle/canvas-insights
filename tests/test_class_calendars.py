"""Class calendars: everyone's classes from Blackbaud in their Google Calendar, as series of meetings, changed only
where Blackbaud changed, put back when edited by hand, never touching earlier months or anyone else's events."""

from datetime import date, timedelta

import pytest

from insights import class_calendars as cc

from .fake_calendar import CALENDAR_HOST, FakeCalendar
from .fake_canvas import TEACHER_ID  # noqa: F401
from .fake_sky import person, section
from .test_blackbaud import admin, bbapp, connect  # noqa: F401
from .test_curriculum import INSTRUCTOR_ROLE
from .test_desk import Person


@pytest.fixture()
def cal(bbapp, monkeypatch):  # noqa: F811
    monkeypatch.setattr("insights.google.GoogleAuth.delegated_token", lambda self, subject, scope: f"tok-{subject}-{scope[-10:]}")
    monkeypatch.setattr(cc.time, "sleep", lambda s: None)
    fake = FakeCalendar()
    bbapp.extensions["http"].mount(CALENDAR_HOST, fake)
    return fake


def _first(app):
    with app.test_request_context():
        return cc.today().replace(day=1)


def meeting(sid, day, start, end, room="204", block="C"):
    return {"section_id": sid, "block_name": block, "room_name": room, "meeting_date": day.isoformat() + "T00:00:00+00:00",
            "start_time": f"1900-01-01T{start}:00-08:00", "end_time": f"1900-01-01T{end}:00-08:00"}


def school(app, admin, ana_left=""):  # noqa: F811
    assert connect(app, admin).status_code == 200
    first = _first(app)
    sky = app.extensions["sky"]
    ana = person(2, "Ana", "Aspen", "ana@school.test")
    if ana_left:
        ana["depart_date"] = ana_left
    sky.sections = [
        section(501, 501, "SCI2", "Chemistry", "1", 77, "Full Year",
                [person(1, "Avery", "Admin", "head@school.test", leader=True), ana]),
        section(502, 502, "SPA2", "Spanish 2", "3", 77, "Full Year",
                [person(3, "Sam", "Rivera", "sam@school.test", leader=True), person(2, "Ana", "Aspen", "ana@school.test")]),
    ]
    sky.meetings = [meeting(501, first, "09:30", "10:20"), meeting(501, first + timedelta(days=1), "09:30", "10:20"),
                    meeting(501, first + timedelta(days=2), "13:00", "13:50"),
                    meeting(502, first + timedelta(days=1), "10:30", "11:20", room="110", block="D")]
    return first


def run(app, **kw):
    return cc.run(app, task=0, tasks=1, execution=kw.pop("execution", "x"), **kw)


def test_the_plan_is_series_of_meetings_by_slot_and_month():
    sections = {1: {"id": 1, "course": "Chemistry", "code": "SCI2", "identifier": "SCI2-1",
                    "teachers": [{"email": "t@s.test", "name": "Tia Teacher"}],
                    "students": [{"email": "a@s.test", "enrolled": "2027-09-01", "left": ""},
                                 {"email": "b@s.test", "enrolled": "", "left": "2027-09-03"},
                                 {"email": "c@s.test", "enrolled": "", "left": ""}]}}
    ms = [{"section": 1, "day": d, "start": "1900-01-01T09:30:00-08:00", "end": "1900-01-01T10:20:00-08:00", "block": "C", "room": "204"}
          for d in ("2027-09-01", "2027-09-02", "2027-09-06", "2027-10-04")]
    cfg = {**cc.DEFAULTS, "skip": ["c@s.test"], "rules": [{"match": "SCI", "color": "10"}]}
    p = cc.plan(ms, sections, cfg, "America/Los_Angeles")
    assert set(p) == {"t@s.test", "a@s.test", "b@s.test"}                  # c skipped
    sept = p["t@s.test"]["1|09:30|10:20|204|2027-09"]
    assert sept["summary"] == "Chemistry · C" and sept["location"] == "204" and sept["colorId"] == "10"
    assert sept["start"] == {"dateTime": "2027-09-01T09:30:00", "timeZone": "America/Los_Angeles"}
    assert sept["recurrence"] == ["RDATE;TZID=America/Los_Angeles:20270902T093000,20270906T093000"]
    assert sept["reminders"] == {"useDefault": False, "overrides": []} and "Tia Teacher" in sept["description"]
    assert len(p["t@s.test"]) == 2                                          # September and October
    b = list(p["b@s.test"].values())                                         # left on the 3rd: the 1st and 2nd
    assert len(b) == 1 and b[0]["recurrence"] == ["RDATE;TZID=America/Los_Angeles:20270902T093000"]
    a = list(p["a@s.test"].values())                                         # joined on the 1st
    assert len(a) == 2
    single = cc.plan(ms, sections, {**cfg, "mode": "single"}, "America/Los_Angeles")
    assert len(single["t@s.test"]) == 4
    ids = {b["id"] for b in p["t@s.test"].values()}
    assert all(len(i) > 5 and set(i) <= set("0123456789abcdefghijklmnopqrstuv") for i in ids)
    assert cc.color_for("Spanish 2", "SPA2", {**cc.DEFAULTS}) == cc.color_for("Spanish 2", "SPA2", {**cc.DEFAULTS})


def test_runs_make_change_and_put_back_only_what_they_need(bbapp, admin, cal):  # noqa: F811
    first = school(bbapp, admin)
    with bbapp.app_context():
        assert run(bbapp)["skipped"]                                        # off until switched on
    admin.post("/api/class-calendars", {"on": True})
    with bbapp.app_context():
        out = run(bbapp, mode="changes")
    assert out["ok"] and out["worked"] == 3 and out["made"] == 6
    ana = cal.live("ana@school.test")
    assert sorted(e["summary"] for e in ana) == ["Chemistry · C", "Chemistry · C", "Spanish 2 · D"]
    chem = next(e for e in ana if e["start"]["dateTime"].endswith("09:30:00"))
    assert chem["recurrence"][0].endswith((first + timedelta(days=1)).strftime("%Y%m%dT093000"))
    assert [e["summary"] for e in cal.live("sam@school.test")] == ["Spanish 2 · D"]

    # Nothing changed: no calls at all.
    calls = len(cal.calls)
    with bbapp.app_context():
        assert run(bbapp, mode="changes")["worked"] == 0
    assert len(cal.calls) == calls

    # A room change in Blackbaud: only Spanish's people are touched, with one update each.
    bbapp.extensions["sky"].meetings[3]["room_name"] = "112"
    with bbapp.app_context():
        out = run(bbapp, mode="changes")
    assert out["worked"] == 2 and out["made"] == 2 and out["removed"] == 2   # the room is part of the slot
    assert {e["location"] for e in cal.live("sam@school.test")} == {"112"}

    # Deleted by hand: a changes run doesn't look; the full run (each night) puts it back.
    eid = next(e["id"] for e in cal.live("sam@school.test"))
    cal.events["sam@school.test"][eid]["status"] = "cancelled"
    with bbapp.app_context():
        assert run(bbapp, mode="changes")["worked"] == 0
        out = run(bbapp, mode="full")
    assert out["made"] == 1 and len(cal.live("sam@school.test")) == 1

    # Edited by hand: put back as Blackbaud has it.
    ev = cal.live("head@school.test")[0]
    ev["summary"] = "Free!"
    ev["extendedProperties"]["private"]["hash"] = "edited"
    with bbapp.app_context():
        assert run(bbapp, mode="full")["changed"] == 1
    assert "Free!" not in {e["summary"] for e in cal.live("head@school.test")}

    # Events Insights didn't make are never touched.
    cal.events["ana@school.test"]["mine1"] = {"id": "mine1", "summary": "Dentist", "status": "confirmed"}
    with bbapp.app_context():
        run(bbapp, mode="full")
        run(bbapp, mode="remove")
    assert [e["summary"] for e in cal.live("ana@school.test")] == ["Dentist"]
    assert not cal.live("sam@school.test") and not cal.live("head@school.test")


def test_earlier_months_stay_and_leavers_lose_only_whats_ahead(bbapp, admin, cal):  # noqa: F811
    first = school(bbapp, admin)
    admin.post("/api/class-calendars", {"on": True})
    last_month = (first - timedelta(days=1)).strftime("%Y-%m")
    old_key = f"501|09:30|10:20|204|{last_month}"
    old_id = cc.event_id("ana@school.test", old_key)
    cal.events["ana@school.test"] = {old_id: {"id": old_id, "summary": "Chemistry · C", "status": "confirmed",
                                              "extendedProperties": {"private": {"insights": "class", "key": old_key, "hash": "h"}}}}
    with bbapp.app_context():
        run(bbapp, mode="full")
    assert old_id in {e["id"] for e in cal.live("ana@school.test")}
    # Ana leaves Chemistry on the 2nd: her Chemistry from then on goes, the 1st's stays.
    bbapp.extensions["sky"].sections[0]["roster"][1]["depart_date"] = (first + timedelta(days=1)).isoformat()
    with bbapp.app_context():
        run(bbapp, mode="changes")
    left = cal.live("ana@school.test")
    chem_now = [e for e in left if e["summary"].startswith("Chem") and e["id"] != old_id]
    assert len(chem_now) == 1 and "recurrence" not in chem_now[0] and chem_now[0]["start"]["dateTime"].startswith(first.isoformat())
    assert old_id in {e["id"] for e in left}


def test_slow_answers_are_retried_and_one_refusal_doesnt_stop_the_rest(bbapp, admin, cal):  # noqa: F811
    school(bbapp, admin)
    admin.post("/api/class-calendars", {"on": True})
    cal.slow_once.add("ana@school.test")
    cal.refuse.add("sam@school.test")
    with bbapp.app_context():
        out = run(bbapp, mode="changes")
    assert len(cal.live("ana@school.test")) == 3
    assert out["error_count"] == 1 and "sam@school.test" in out["errors"][0]["email"] and "delegation" in out["errors"][0]["error"]
    cal.refuse.clear()
    with bbapp.app_context():
        out = run(bbapp, mode="changes")                                    # people with an error are tried again
    assert out["worked"] == 1 and out["ok"]


def test_split_across_tasks_the_first_reads_and_shares(bbapp, admin, cal):  # noqa: F811
    school(bbapp, admin)
    admin.post("/api/class-calendars", {"on": True})
    with bbapp.app_context():
        a = cc.run(bbapp, mode="changes", task=0, tasks=2, execution="e1")
        b = cc.run(bbapp, mode="changes", task=1, tasks=2, execution="e1")
    assert a["worked"] + b["worked"] == 3 and a["made"] + b["made"] == 6
    assert {"ana@school.test", "sam@school.test", "head@school.test"} == {p for p in cal.events if cal.live(p)}


def test_the_page_previews_tries_one_person_and_asks_for_runs(bbapp, admin, cal):  # noqa: F811
    school(bbapp, admin)
    v = admin.get("/api/class-calendars").get_json()
    assert v["connected"] and not v["config"]["on"] and len(v["colors"]) == 11
    pv = admin.get("/api/class-calendars/preview?email=ana@school.test").get_json()
    assert [(c["title"], c["meetings"]) for c in pv["classes"]] == [("Chemistry · C", 3), ("Spanish 2 · D", 1)]
    assert not cal.calls                                                     # a preview never touches Google
    r = admin.post("/api/class-calendars/try", {"email": "ana@school.test"}).get_json()
    assert not r["status"]                                                   # the job's last run isn't replaced
    assert r["result"]["made"] == 3 and len(cal.live("ana@school.test")) == 3 and not cal.live("sam@school.test")
    r = admin.post("/api/class-calendars/run", {"mode": "full"}).get_json()
    assert r["asked"] == "full" and r["started"] is False and r["asked"]
    admin.post("/api/class-calendars", {"on": True})
    with bbapp.app_context():
        out = cc.run(bbapp, task=0, tasks=1, execution="x")                   # picks up what was asked
        assert out["mode"] == "full" and not bbapp.extensions["request_store"].get(*cc.ASKED)
    assert admin.post("/api/class-calendars", {"until": "June"}).status_code == 400
    assert admin.post("/api/class-calendars", {"rules": [{"match": "SPA", "color": "4"}, {"match": "x", "color": "99"}]}
                      ).get_json()["config"]["rules"] == [{"match": "SPA", "color": "4"}]


def test_the_setup_check_says_whether_the_job_runs(bbapp, admin, cal):  # noqa: F811
    from insights import setup_check

    school(bbapp, admin)
    admin.post("/api/class-calendars", {"on": True})
    with bbapp.test_request_context():
        line = setup_check._class_calendars_line()
        assert line["status"] == "fail" and "setup.py calendars" in line["fix"]
    cal.refuse.add("sam@school.test")
    with bbapp.app_context():
        run(bbapp, mode="changes")
    with bbapp.test_request_context():
        assert "sam@school.test" in setup_check._class_calendars_line()["detail"]
    cal.refuse.clear()
    with bbapp.app_context():
        run(bbapp, mode="changes")
    with bbapp.test_request_context():
        assert setup_check._class_calendars_line()["status"] == "ok"
