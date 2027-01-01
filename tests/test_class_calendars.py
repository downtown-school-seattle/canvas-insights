"""Class calendars: everyone's classes (and activities and advisory) from Blackbaud in their Google Calendar.

Read the way the school's own sync script learned to: one day and one offering type a request, checked against
the rosters and the Academic Master Schedule (meetings Blackbaud left out are added back; data that doesn't add
up stops the run), never emptying calendars because Blackbaud went quiet. Written as series of meetings,
changed only where Blackbaud changed, put back when edited by hand, coloured by rules (the school's own colours
as custom labels), never touching earlier months or anyone else's events, and taking over from the old script.
"""

from datetime import date, timedelta

import pytest

from insights import calendar_source as src
from insights import class_calendars as cc

from .fake_calendar import CALENDAR_HOST, FakeCalendar
from .fake_sky import person, section
from .test_blackbaud import admin, bbapp, connect  # noqa: F401

TZ = "America/Los_Angeles"


@pytest.fixture()
def cal(bbapp, monkeypatch):  # noqa: F811
    monkeypatch.setattr("insights.google.GoogleAuth.delegated_token", lambda self, subject, scope: f"tok-{subject}-{scope[-10:]}")
    monkeypatch.setattr(cc.time, "sleep", lambda s: None)
    fake = FakeCalendar()
    bbapp.extensions["http"].mount(CALENDAR_HOST, fake)
    return fake


def weekdays(app) -> list[date]:
    with app.test_request_context():
        first = cc.today().replace(day=1)
    out, d = [], first
    while len(out) < 3:
        if d.weekday() < 5:
            out.append(d)
        d += timedelta(days=1)
    return out


def meeting(sid, day, start, end, room="204", block="Block 2", t=1, teachers=None):
    return {"section_id": sid, "block_name": block, "room_name": room, "meeting_date": day.isoformat() + "T00:00:00+00:00",
            "start_time": f"1900-01-01T{start}:00-08:00", "end_time": f"1900-01-01T{end}:00-08:00", "offering_type": t,
            **({"teachers": teachers} if teachers is not None else {})}


def with_block(sec, block, room="204"):
    sec["section"]["block"] = {"id": len(block), "name": block}
    sec["section"]["room"] = {"name": room}
    return sec


def school(app, admin, **cfg):  # noqa: F811
    """Chemistry (Block 2) and Spanish 2 (Block 4) for Ana; Avery and Sam teach; Lunch is an activity for all."""
    assert connect(app, admin).status_code == 200
    d = weekdays(app)
    sky = app.extensions["sky"]
    sky.sections = [
        with_block(section(501, 501, "SCI2", "Chemistry", "1", 77, "Full Year",
                           [person(1, "Avery", "Admin", "head@school.test", leader=True), person(2, "Ana", "Aspen", "ana@school.test")]), "Block 2"),
        with_block(section(502, 502, "SPA2", "Spanish 2", "3", 77, "Full Year",
                           [person(3, "Sam", "Rivera", "sam@school.test", leader=True), person(2, "Ana", "Aspen", "ana@school.test")]), "Block 4", "110"),
    ]
    sky.activities = [section(601, 601, "", "Lunch", "", 77, "Full Year",
                              [person(1, "Avery", "Admin", "head@school.test", leader=True), person(2, "Ana", "Aspen", "ana@school.test")])]
    sky.activities[0]["section"]["name"] = "Lunch"
    sky.meetings = [meeting(501, d[0], "09:30", "10:20"), meeting(501, d[1], "09:30", "10:20"),
                    meeting(501, d[2], "13:00", "13:50"),
                    meeting(502, d[1], "10:30", "11:20", room="110", block="Block 4"),
                    meeting(601, d[0], "12:00", "12:30", room="Commons", block="Lunch", t=2)]
    sky.master = [{"calendar_day": x.isoformat() + "T00:00:00", "offering_type": 1, "blocks": [
        {"block": "Block 2", "start_time": "09:30", "end_time": "10:20"} if x != d[2] else {"block": "Block 2", "start_time": "13:00", "end_time": "13:50"},
        {"block": "Block 4", "start_time": "10:30", "end_time": "11:20"}]} for x in d[1:]] + [
        {"calendar_day": d[0].isoformat() + "T00:00:00", "offering_type": 1, "blocks": [{"block": "Block 2", "start_time": "09:30", "end_time": "10:20"}]}]
    # Spanish only meets on d[1] in Blackbaud's meetings; its roster starts then (so no recovery on d[2]).
    for ru in sky.sections[1]["roster"]:
        ru["enroll_date"] = d[1].isoformat()
        ru["depart_date"] = d[2].isoformat()
    admin.post("/api/class-calendars", {"until": d[2].isoformat(), **cfg})
    return d


def run(app, **kw):
    return cc.run(app, task=0, tasks=1, execution=kw.pop("execution", "x"), **kw)


def test_the_plan_colours_frees_titles_and_finds_teachers():
    secs = {1: {"id": 1, "type": 1, "name": "Chemistry - 1", "course": "Chemistry", "code": "SCI2", "identifier": "1",
                "block": "Block 2", "block_id": "", "room": "204", "level_id": "1",
                "teachers": [{"id": "7", "email": "t@s.test", "name": "Tia Teacher"}],
                "students": [{"id": "8", "email": "a@s.test", "enrolled": "2027-09-01", "left": ""},
                             {"id": "9", "email": "b@s.test", "enrolled": "", "left": "2027-09-03"},
                             {"id": "10", "email": "c@s.test", "enrolled": "", "left": ""}]},
            2: {"id": 2, "type": 2, "name": "Lunch", "course": "Lunch", "code": "", "identifier": "", "block": "Lunch",
                "block_id": "", "room": "", "level_id": "1", "teachers": [], "students": []}}
    ms = [{"section": 1, "day": d, "start": "09:30", "end": "10:20", "block": "Block 2", "room": "204", "type": 1,
           "title": "", "teachers": [{"id": "7", "email": "", "name": ""}] if d != "2027-09-02" else []}
          for d in ("2027-09-01", "2027-09-02", "2027-09-06", "2027-10-04")]
    ms.append({"section": 2, "day": "2027-09-01", "start": "12:00", "end": "12:30", "block": "Lunch", "room": "", "type": 2,
               "title": "", "teachers": [{"id": "7", "email": "", "name": ""}]})
    cfg = {**cc.DEFAULTS, "skip": ["c@s.test"], "rules": [{"match": "ASB", "color": "5", "hex": ""},
                                                       {"match": "Block 2", "color": "7", "hex": "#006272"},
                                                       {"match": "Lunch", "color": "8", "hex": ""}]}
    p = cc.plan(ms, secs, cfg, TZ, {"7": "t@s.test"})
    assert set(p) == {"t@s.test", "a@s.test", "b@s.test"}                  # c skipped; teacher by Blackbaud user id
    sept = p["t@s.test"]["1|09:30|10:20|204|2027-09"]
    assert sept["summary"] == "Chemistry - 1" and sept["location"] == "204"
    assert sept["colorId"] == "7" and sept["eventLabelId"] == cc.label_id("#006272")
    assert sept["transparency"] == "opaque" and "Tia Teacher" in sept["description"]
    assert sept["recurrence"] == ["RDATE;TZID=America/Los_Angeles:20270902T093000,20270906T093000"]   # the 2nd: same-day? no, roster leader
    lunch = next(b for k, b in p["t@s.test"].items() if k.startswith("2|"))
    assert lunch["transparency"] == "transparent" and lunch["colorId"] == "8" and "eventLabelId" not in lunch
    assert all(b["transparency"] == "transparent" for b in p["a@s.test"].values())        # students' time is free
    b = list(p["b@s.test"].values())                                                         # left on the 3rd
    assert len(b) == 1 and b[0]["recurrence"] == ["RDATE;TZID=America/Los_Angeles:20270902T093000"]
    assert len(cc.plan(ms, secs, {**cfg, "mode": "single"}, TZ, {"7": "t@s.test"})["t@s.test"]) == 5
    assert cc.plan(ms, secs, {**cfg, "types": [1]}, TZ, {"7": "t@s.test"})["t@s.test"].keys() == {
        k for k in p["t@s.test"] if k.startswith("1|")}
    titled = cc.plan(ms, secs, {**cfg, "title": "course_section", "block_in_title": True}, TZ, {"7": "t@s.test"})
    assert next(iter(titled["a@s.test"].values()))["summary"] == "Chemistry (1) · Block 2"


def test_blackbaud_is_read_a_day_and_a_type_at_a_time_with_roster_pages(bbapp, admin, cal):  # noqa: F811
    d = school(bbapp, admin)
    sky = bbapp.extensions["sky"]
    sky.roster_pages = 1
    with bbapp.test_request_context():
        s = cc.read_school(cc.config(), refresh="full")
    assert set(s["sections"]) == {501, 502, 601}                              # both pages; activities too
    asked = [c for c in sky.calls if c[1].endswith("/v1/schedules/meetings")]
    assert len(asked) == 3 * len([x for x in (d[0] + timedelta(days=i) for i in range((d[2] - d[0]).days + 1)) if x.weekday() < 5])
    assert src.room("-2147483648.0") == "" and src.room("112.0") == "112" and src.room("Lab 2") == "Lab 2"


def test_meetings_blackbaud_leaves_out_are_added_back_from_the_master_schedule(bbapp, admin, cal):  # noqa: F811
    d = school(bbapp, admin)
    bbapp.extensions["sky"].drop_meetings.add((501, d[1].isoformat()))        # as Blackbaud can
    with bbapp.test_request_context():
        s = cc.read_school(cc.config(), refresh="full")
    back = [m for m in s["meetings"] if m.get("recovered")]
    assert [(m["section"], m["day"], m["start"]) for m in back] == [(501, d[1].isoformat(), "09:30")]
    assert back[0]["teachers"][0]["email"] == "head@school.test" and not s["issues"]


def test_data_that_doesnt_add_up_stops_before_google_unless_the_check_is_relaxed(bbapp, admin, cal):  # noqa: F811
    d = school(bbapp, admin, on=True)
    for day in bbapp.extensions["sky"].master:
        day["blocks"] = [b for b in day["blocks"] if b["block"] != "Block 4"]
    with bbapp.app_context():
        out = run(bbapp, mode="full")                                         # Spanish meets, but Block 4 has no times
    assert out["ok"] is False and "didn't check out" in out["error"] and out["issues"][0]["kind"] == "not_in_master"
    assert not cal.calls
    with bbapp.test_request_context():
        assert cc.status()["issue_count"] == 1
    admin.post("/api/class-calendars", {"check": "audit"})
    with bbapp.app_context():
        out = run(bbapp, mode="full")
    assert out["ok"] and out["issue_count"] == 1 and out["made"]


def test_a_quiet_blackbaud_never_empties_calendars(bbapp, admin, cal):  # noqa: F811
    school(bbapp, admin, on=True)
    with bbapp.app_context():
        assert run(bbapp, mode="full")["made"] == 8
    bbapp.extensions["sky"].meetings = []
    bbapp.extensions["sky"].master = []
    with bbapp.app_context():
        out = run(bbapp, mode="full")
    assert out["ok"] is False and "no meetings" in out["error"]
    assert len(cal.live("ana@school.test")) == 4


def test_runs_make_change_and_put_back_only_what_they_need(bbapp, admin, cal):  # noqa: F811
    d = school(bbapp, admin)
    with bbapp.app_context():
        assert run(bbapp)["skipped"]                                        # off until switched on
    admin.post("/api/class-calendars", {"on": True})
    with bbapp.app_context():
        out = run(bbapp, mode="changes")
    assert out["ok"] and out["worked"] == 3 and out["made"] == 8
    assert sorted(e["summary"] for e in cal.live("ana@school.test")) == ["Chemistry - 1", "Chemistry - 1", "Lunch", "Spanish 2 - 3"]
    assert [e["summary"] for e in cal.live("sam@school.test")] == ["Spanish 2 - 3"]
    lunch = next(e for e in cal.live("head@school.test") if e["summary"] == "Lunch")
    assert lunch["transparency"] == "transparent" and lunch["location"] == "Commons"

    # Nothing changed: no Google calls at all.
    calls = len(cal.calls)
    with bbapp.app_context():
        assert run(bbapp, mode="changes")["worked"] == 0
    assert len(cal.calls) == calls

    # A room change: only Spanish's people are touched.
    bbapp.extensions["sky"].meetings[3]["room_name"] = "112"
    with bbapp.app_context():
        out = run(bbapp, mode="full")
    assert out["made"] == 2 and out["removed"] == 2                          # the room is part of the slot
    assert {e["location"] for e in cal.live("sam@school.test")} == {"112"}

    # Deleted by hand: the full run (each night) puts it back.
    eid = next(e["id"] for e in cal.live("sam@school.test"))
    cal.events["sam@school.test"][eid]["status"] = "cancelled"
    with bbapp.app_context():
        assert run(bbapp, mode="changes")["worked"] == 0
        assert run(bbapp, mode="full")["made"] == 1

    # Events Insights didn't make are never touched; taking it all out leaves them.
    cal.events["ana@school.test"]["mine1"] = {"id": "mine1", "summary": "Dentist", "status": "confirmed"}
    with bbapp.app_context():
        run(bbapp, mode="full")
        run(bbapp, mode="remove")
    assert [e["summary"] for e in cal.live("ana@school.test")] == ["Dentist"]


def test_frequent_runs_read_the_next_days_and_keep_the_rest(bbapp, admin, cal):  # noqa: F811
    d = school(bbapp, admin, on=True)
    with bbapp.app_context():
        run(bbapp, mode="full")
        store = bbapp.extensions["request_store"]
        store.put(*cc.CONFIG, {**cc.config(), "near_days": 0})
    with bbapp.test_request_context():
        today = cc.today()
    far = next((i for i, x in enumerate(bbapp.extensions["sky"].meetings[:3]) if x["meeting_date"][:10] != today.isoformat()), 0)
    bbapp.extensions["sky"].meetings[far]["room_name"] = "999"
    before = len([c for c in bbapp.extensions["sky"].calls if c[1].endswith("/v1/schedules/meetings")])
    with bbapp.app_context():
        out = run(bbapp, mode="changes")
    after = len([c for c in bbapp.extensions["sky"].calls if c[1].endswith("/v1/schedules/meetings")])
    assert after - before <= 3 and out["worked"] == 0                         # the other days came from what was kept
    with bbapp.app_context():
        assert run(bbapp, mode="full")["worked"] >= 1                         # the nightly run reads them all


def test_the_schools_own_colours_are_custom_labels_with_googles_as_fallback(bbapp, admin, cal):  # noqa: F811
    school(bbapp, admin, on=True, rules=[{"match": "Block 2", "color": "7", "hex": "#006272"},
                                         {"match": "Block 4", "color": "6", "hex": "#ff6a13"}])
    cal.no_labels.add("sam@school.test")
    with bbapp.app_context():
        out = run(bbapp, mode="full")
    assert out["ok"], out["errors"]
    assert {x["backgroundColor"] for x in cal.labels["ana@school.test"]} == {"#006272", "#ff6a13"}
    assert all(e.get("eventLabelId") for e in cal.live("ana@school.test") if e["summary"] != "Lunch")
    sam = cal.live("sam@school.test")[0]
    assert "eventLabelId" not in sam and sam["colorId"] == "6"                # couldn't add labels: Google's colour
    assert admin.post("/api/class-calendars", {"rules": [{"match": "x", "color": "1", "hex": "teal"}]}).status_code == 400


def test_without_the_calendar_settings_scope_events_keep_googles_colours(bbapp, admin, cal, monkeypatch):  # noqa: F811
    from insights.google import GoogleError

    asked = []

    def token(self, subject, scope):
        asked.append(scope)
        if scope == cc.LABEL_SCOPE:
            raise GoogleError("unauthorized_client: Client is unauthorized to retrieve access tokens using this method")
        return f"tok-{subject}-{scope[-10:]}"
    monkeypatch.setattr("insights.google.GoogleAuth.delegated_token", token)
    school(bbapp, admin, on=True, rules=[{"match": "Block 2", "color": "7", "hex": "#006272"}])
    with bbapp.app_context():
        out = run(bbapp, mode="full")
    assert out["ok"], out["errors"]                                          # every calendar still done
    assert cc.LABEL_SCOPE in asked and cc.SCOPE in asked
    ev = next(e for e in cal.live("ana@school.test") if e["summary"] != "Lunch")
    assert "eventLabelId" not in ev and ev["colorId"]


def test_it_takes_over_from_the_old_sync_script(bbapp, admin, cal):  # noqa: F811
    d = school(bbapp, admin, on=True)
    old = lambda i, day: {"id": f"old{i}", "summary": "Chemistry", "status": "confirmed",  # noqa: E731
                          "start": {"dateTime": f"{day}T09:30:00-08:00"},
                          "extendedProperties": {"private": {"hubSource": "hub", "blackbaudKey": "a" * 40}}}
    before = (d[0] - timedelta(days=3)).isoformat()
    cal.events["ana@school.test"] = {"old1": old(1, d[0].isoformat()), "old2": old(2, before)}
    with bbapp.app_context():
        run(bbapp, mode="full")
    assert {"old1", "old2"} <= {e["id"] for e in cal.live("ana@school.test")}  # off by default
    admin.post("/api/class-calendars", {"replace_old": True})
    with bbapp.app_context():
        out = run(bbapp, mode="full")
    left = {e["id"] for e in cal.live("ana@school.test")}
    assert out["replaced"] == 1 and "old1" not in left and "old2" in left    # last month's stay


def test_slow_answers_are_retried_and_one_refusal_doesnt_stop_the_rest(bbapp, admin, cal):  # noqa: F811
    school(bbapp, admin, on=True)
    cal.slow_once.add("ana@school.test")
    cal.refuse.add("sam@school.test")
    with bbapp.app_context():
        out = run(bbapp, mode="changes")
    assert len(cal.live("ana@school.test")) == 4
    assert out["error_count"] == 1 and out["errors"][0]["email"] == "sam@school.test" and "delegation" in out["errors"][0]["error"]
    cal.refuse.clear()
    with bbapp.app_context():
        out = run(bbapp, mode="changes")                                    # people with an error are tried again
    assert out["worked"] == 1 and out["ok"]


def test_split_across_tasks_the_first_reads_and_shares(bbapp, admin, cal):  # noqa: F811
    school(bbapp, admin, on=True)
    with bbapp.app_context():
        a = cc.run(bbapp, mode="changes", task=0, tasks=2, execution="e1")
        b = cc.run(bbapp, mode="changes", task=1, tasks=2, execution="e1")
    assert a["worked"] + b["worked"] == 3 and a["made"] + b["made"] == 8


def test_the_page_previews_tries_one_person_and_asks_for_runs(bbapp, admin, cal):  # noqa: F811
    school(bbapp, admin)
    v = admin.get("/api/class-calendars").get_json()
    assert v["connected"] and not v["config"]["on"] and len(v["colors"]) == 11
    pv = admin.get("/api/class-calendars/preview?email=ana@school.test").get_json()
    assert [(c["title"], c["meetings"]) for c in pv["classes"]] == [("Chemistry - 1", 3), ("Lunch", 1), ("Spanish 2 - 3", 1)]
    assert not cal.calls                                                     # a preview never touches Google
    r = admin.post("/api/class-calendars/try", {"email": "ana@school.test"}).get_json()
    assert not r["status"] and r["result"]["made"] == 4 and not cal.live("sam@school.test")
    r = admin.post("/api/class-calendars/run", {"mode": "full"}).get_json()
    assert r["asked"] == "full" and r["started"] is False
    admin.post("/api/class-calendars", {"on": True})
    with bbapp.app_context():
        out = cc.run(bbapp, task=0, tasks=1, execution="x")                   # picks up what was asked
        assert out["mode"] == "full" and not bbapp.extensions["request_store"].get(*cc.ASKED)
    assert admin.post("/api/class-calendars", {"until": "June"}).status_code == 400
    assert admin.post("/api/class-calendars", {"types": []}).status_code == 400
    got = admin.post("/api/class-calendars", {"rules": [{"match": "SPA", "color": "4"}, {"match": "x", "color": "99"}],
                                              "free_words": "lunch, Passing"}).get_json()["config"]
    assert got["rules"] == [{"match": "SPA", "color": "4", "hex": ""}] and got["free_words"] == ["lunch", "passing"]


def test_the_setup_check_says_whether_the_job_runs(bbapp, admin, cal):  # noqa: F811
    from insights import setup_check

    school(bbapp, admin, on=True)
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


def test_people_named_for_class_calendars_may_manage_them(bbapp, fake, admin, monkeypatch):  # noqa: F811
    from insights import settings_store as ss

    from .fake_canvas import TEACHER_ID
    from .test_curriculum import INSTRUCTOR_ROLE
    from .test_desk import Person

    teacher = Person(bbapp, fake, TEACHER_ID, INSTRUCTOR_ROLE, "tara@school.test", "Tara Teacher")
    assert teacher.get("/api/class-calendars").status_code == 403
    real = ss.editor_ids
    monkeypatch.setattr(ss, "editor_ids", lambda area: {TEACHER_ID} if area == cc.LIST else real(area))
    assert Person(bbapp, fake, TEACHER_ID, INSTRUCTOR_ROLE, "tara@school.test", "Tara Teacher").get("/api/class-calendars").status_code == 200


def test_big_runs_show_how_far_they_have_got_and_tell_whoever_asked(bbapp, admin, cal, monkeypatch):  # noqa: F811
    school(bbapp, admin, on=True)
    told = []
    monkeypatch.setattr("insights.notify.log", lambda people, subject, body, slack=True: told.append((set(people), subject, body)))
    r = admin.post("/api/class-calendars/run", {"mode": "full"}).get_json()
    assert r["asked"] == "full"
    seen = []
    real = cc._progress

    def watch(task, execution, fields, fresh=False):
        real(task, execution, fields, fresh)
        if fields.get("phase") == "writing" or "done" in fields:
            seen.append(admin.get("/api/class-calendars").get_json()["live"])
    monkeypatch.setattr(cc, "_progress", watch)
    with bbapp.app_context():
        a = cc.run(bbapp, task=0, tasks=2, execution="e9")
        assert not told                                               # one task still to go
        b = cc.run(bbapp, task=1, tasks=2, execution="e9")
    assert a["mode"] == b["mode"] == "full"
    assert seen[0]["running"] and seen[0]["phase"] == "writing" and seen[0]["mode"] == "full"
    live = admin.get("/api/class-calendars").get_json()["live"]
    assert not live["running"] and live["phase"] == "done" and live["done"] == live["total"] == 3 and live["made"] == 8
    assert len(told) == 1                                             # told once, by the last task to finish
    who, subject, body = told[0]
    assert len(who) == 1 and "done" in subject and "3 of 3 calendars" in body and "8 events made" in body
    with bbapp.app_context():                                         # people are saved as each finishes
        assert len(bbapp.extensions["request_store"].all(cc.STATE)) == 3


def test_a_scheduled_run_that_goes_wrong_tells_the_people_named(bbapp, admin, cal, monkeypatch):  # noqa: F811
    from insights import settings_store as ss

    school(bbapp, admin, on=True)
    told = []
    monkeypatch.setattr("insights.notify.log", lambda people, subject, body, slack=True: told.append((set(people), subject, body)))
    real = ss.editor_ids
    monkeypatch.setattr(ss, "editor_ids", lambda area: {4242} if area == cc.LIST else real(area))
    with bbapp.app_context():
        run(bbapp, mode="changes", execution="ok1")
    assert not told                                                   # a scheduled run that went well: quiet
    cal.refuse.add("sam@school.test")
    with bbapp.app_context():
        run(bbapp, mode="full", execution="bad1")
    assert told and told[0][0] == {4242} and "1 had a problem" in told[0][2]
    told.clear()
    monkeypatch.setattr(cc, "_wait_for_plan", lambda store, execution, **kw: (_ for _ in ()).throw(cc.CalendarError("no plan", 504)))
    with bbapp.app_context():
        bbapp.extensions["request_store"].put(*cc.LIVE, {"execution": "stop1", "mode": "full", "tasks": 2, "started": cc._now(),
                                                         "finished": [0], "told": False, "by_id": 0})
        with pytest.raises(cc.CalendarError):
            cc.run(bbapp, mode="full", task=1, tasks=2, execution="stop1")
    assert told and "stopped" in told[0][1] and "no plan" in told[0][2]
    assert admin.get("/api/class-calendars").get_json()["live"]["failed"] == ["no plan"]
