"""Class times from Blackbaud (Home's day sheet by period, where a student is
now) and each person's calendar link."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from insights import periods

from .fake_canvas import TEACHER_ID
from .fake_sky import person, section
from .test_blackbaud import admin, bbapp, connect  # noqa: F401
from .test_records import course, plan_student

ANA = 3001


def _today(app):
    with app.test_request_context():
        return periods.today()


def setup(app, admin, now_at="09:00"):
    assert connect(app, admin).status_code == 200
    today = _today(app)
    sky = app.extensions["sky"]
    sky.sections = [
        section(501, 501, "SCI2", "Chemistry", "1", 77, "Full Year",
                [person(1, "Avery", "Admin", "head@school.test", leader=True), person(2, "Ana", "Aspen", "ana@school.test")]),
        section(502, 502, "SPA2", "Spanish 2", "3", 77, "Full Year",
                [person(3, "Sam", "Rivera", "sam@school.test", leader=True), person(2, "Ana", "Aspen", "ana@school.test")]),
    ]
    day = today.isoformat() + "T00:00:00+00:00"
    sky.meetings = [
        {"section_id": 501, "block_name": "C", "room_name": "204", "meeting_date": day,
         "start_time": "1900-01-01T09:30:00-05:00", "end_time": "1900-01-01T10:20:00-05:00"},
        {"section_id": 502, "block_name": "D", "room_name": "110", "meeting_date": day,
         "start_time": "1900-01-01T10:30:00-05:00", "end_time": "1900-01-01T11:20:00-05:00"},
        {"section_id": 501, "block_name": "C", "room_name": "204",
         "meeting_date": (today + timedelta(days=1)).isoformat() + "T00:00:00+00:00",
         "start_time": "1900-01-01T09:30:00-05:00", "end_time": "1900-01-01T10:20:00-05:00"},
    ]
    now = (str(today - timedelta(days=90)), str(today + timedelta(days=120)))
    plan_student(app, ANA, "Ana Aspen", "ana@school.test", [{**course(1, "SCI2", "Chemistry", *now), "completed": False}],
                 today.year + 2)
    store = app.extensions["request_store"]
    t = today.isoformat()
    store.put("absences", "abs1", {"student_id": ANA, "student_name": "Ana Aspen", "start": t, "end": t, "status": "approved",
                                   "teacher_ids": [TEACHER_ID], "reasons": ["Family"],
                                   "courses": {"101": {"name": "Chemistry", "teacher_ids": [TEACHER_ID], "status": "approved"}}})
    store.put("bookings", "bk1", {"student_id": ANA, "student_name": "Ana Aspen", "date": t, "start": "13:00", "second_start": "",
                                  "status": "scheduled", "teacher_ids": [TEACHER_ID], "course_name": "Chemistry",
                                  "assessment": {"name": "Unit 3 test"}, "accommodations": ["Extended time"], "blocks": [75]})
    return today


def test_class_times_are_read_and_lay_out_the_day(bbapp, admin):
    today = setup(bbapp, admin)
    r = admin.post("/api/periods/read")
    assert r.status_code == 200 and r.get_json()["read"] and r.get_json()["days"] == 2
    assert admin.post("/api/periods/read").get_json()["read"] is False  # fresh: no second read
    store = bbapp.extensions["request_store"]
    assert store.get("periods_sections", "501")["students"] == ["ana@school.test"]
    assert [m["start"] for m in store.get("periods_days", today.isoformat())["meetings"]] == ["09:30", "10:30"]

    day = admin.get("/api/home").get_json()["day"]
    assert [(p["course"], p["start"], p["end"], p["block"], p["room"]) for p in day["periods"]] == [
        ("Chemistry", "09:30", "10:20", "C", "204")]                     # only the class Avery teaches
    chem = day["periods"][0]
    assert [a["name"] for a in chem["away"]] == ["Ana Aspen"] and day["away"] == []   # set under the class
    assert [t["name"] for t in chem["tests"]] == ["Ana Aspen"] and day["tests"] == []
    assert day["times"]["known"] and not day["times"]["stale"]


def test_where_a_student_is_now(bbapp, admin):
    today = setup(bbapp, admin)
    admin.post("/api/periods/read")
    tz = ZoneInfo("America/Los_Angeles")
    with bbapp.test_request_context():
        tz = ZoneInfo(__import__("insights").settings_store.school().timezone)
        at = lambda h, m: datetime(today.year, today.month, today.day, h, m, tzinfo=tz)  # noqa: E731
        assert periods.where_now("ana@school.test", at(8, 0))["state"] == "free"
        assert periods.where_now("ana@school.test", at(8, 0))["first"] is True
        now = periods.where_now("ana@school.test", at(9, 45))
        assert now["state"] == "in" and now["course"] == "Chemistry" and now["room"] == "204" and now["until"] == "10:20"
        between = periods.where_now("ana@school.test", at(10, 25))
        assert between["state"] == "free" and between["course"] == "Spanish 2" and not between["first"]
        assert periods.where_now("ana@school.test", at(15, 0))["state"] == "done"
        assert periods.where_now("ana@school.test", at(9, 0) + timedelta(days=5)) is None   # no times for that day
    assert "now" in admin.get(f"/api/students/{ANA}").get_json()


def test_course_names_match_across_canvas_and_blackbaud():
    assert periods.same_course("Algebra 1", "Algebra 1 - 2 (Full Year)")
    assert periods.same_course("Chemistry", "chemistry")
    assert not periods.same_course("Algebra 1", "Algebra 2")
    assert not periods.same_course("Art", "Art History")


def test_a_calendar_link_for_each_person(bbapp, admin):
    today = setup(bbapp, admin)
    admin.post("/api/periods/read")
    r = admin.get("/api/feed").get_json()
    assert r["on"] is False and "classes" in {c["key"] for c in r["choices"]}
    r = admin.post("/api/feed", {"action": "make"}).get_json()
    assert r["on"] and r["url"].startswith("https://tool.test/feed/") and r["names"] is False
    path = r["url"].removeprefix("https://tool.test")

    from .conftest import https_client

    cal = https_client(bbapp)   # a calendar app: no Insights cookie
    got = cal.get(path)
    assert got.status_code == 200 and got.mimetype == "text/calendar"
    text = got.get_data(as_text=True)
    assert text.startswith("BEGIN:VCALENDAR") and text.rstrip().endswith("END:VCALENDAR")
    assert "SUMMARY:Accommodated test (Chemistry)" in text and "Ana Aspen" not in text   # no names unless chosen
    assert "SUMMARY:A student away (Chemistry)" in text
    assert f"DTSTART;VALUE=DATE:{today:%Y%m%d}" in text
    assert "SUMMARY:Chemistry\r\n" not in text            # class times are off unless chosen

    admin.post("/api/feed", {"names": True, "parts": ["tests", "classes"]})
    text = cal.get(path).get_data(as_text=True)
    assert "Accommodated test: Ana Aspen (Chemistry)" in text and "away" not in text
    assert "LOCATION:C\\, 204" in text and text.count("SUMMARY:Chemistry") == 2   # today and tomorrow
    assert all(len(line.encode()) <= 75 for line in text.split("\r\n"))

    new = admin.post("/api/feed", {"action": "new"}).get_json()["url"]
    assert cal.get(path).status_code == 404 and cal.get(new.removeprefix("https://tool.test")).status_code == 200
    admin.post("/api/feed", {"action": "off"})
    assert cal.get(new.removeprefix("https://tool.test")).status_code == 404
    assert cal.get("/feed/short.ics").status_code == 404
    assert admin.post("/api/feed", {"parts": []}).status_code == 400


def test_calendar_links_are_kept_only_as_a_hash_and_end_when_someone_goes(bbapp, admin):  # noqa: F811
    from insights import feed

    setup(bbapp, admin)
    store = bbapp.extensions["request_store"]
    url = admin.post("/api/feed", {"action": "make"}).get_json()["url"]
    path = url.removeprefix("https://tool.test")
    token = path.removeprefix("/feed/").removesuffix(".ics")
    prefs = store.get("people_prefs", str(TEACHER_ID))
    assert token not in str(prefs) and prefs["feed"]["key"] == feed._hash(token)
    again = admin.get("/api/feed").get_json()
    assert again["on"] and again["url"] == ""       # shown once, when it's made

    from .conftest import https_client

    cal = https_client(bbapp)
    assert cal.get(path).status_code == 200
    # Not seen in Insights for over 60 days: the link pauses (and comes back on the next visit).
    seen = store.get("people", str(TEACHER_ID))
    store.put("people", str(TEACHER_ID), {**seen, "seen_at": "2020-01-01T00:00:00+00:00"})
    paused = cal.get(path)
    assert paused.status_code == 404 and "paused" in paused.get_data(as_text=True)
    store.put("people", str(TEACHER_ID), seen)
    assert cal.get(path).status_code == 200

    # Handing over someone's work (or the accounts check finding they've left) turns their link off.
    with bbapp.app_context():
        assert feed.turn_off(user=str(TEACHER_ID)) == 1
    assert cal.get(path).status_code == 404 and admin.get("/api/feed").get_json()["on"] is False


def test_an_old_link_kept_in_full_is_moved_to_a_hash(bbapp, admin):  # noqa: F811
    from insights import feed

    setup(bbapp, admin)
    store = bbapp.extensions["request_store"]
    admin.get("/api/feed")
    store.put(feed.FEEDS, feed._hash("x" * 40), {"user": str(TEACHER_ID), "email": "head@school.test", "made_at": "2026-12-01T00:00:00+00:00"})
    prefs = store.get("people_prefs", str(TEACHER_ID)) or {}
    store.put("people_prefs", str(TEACHER_ID), {**prefs, "feed": {"token": "x" * 40, "parts": ["due"]}})
    from .conftest import https_client

    assert https_client(bbapp).get("/feed/" + "x" * 40 + ".ics").status_code == 200
    assert admin.get("/api/feed").get_json()["on"] is True
    assert "x" * 40 not in str(store.get("people_prefs", str(TEACHER_ID)))
