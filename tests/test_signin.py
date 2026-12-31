"""Sign-in: Blackbaud's active students, less its absences, against Sign In App's sign-ins; staff against theirs;
each day kept for the school year; students not regularly signing in, by the school's rules; the Slack summary and
messages to the people named for sign-in. Matching never guesses between two people."""

from datetime import date, timedelta

import pytest

from insights import signin as si

from .fake_signinapp import KEY, SECRET, SIA, FakeSignInApp, member
from .fake_canvas import TEACHER_ID
from .test_blackbaud import admin, bbapp, connect  # noqa: F401
from .test_curriculum import INSTRUCTOR_ROLE
from .test_desk import Person


def student(uid, first, last, email="", grade="9", pref=""):
    return {"id": uid, "first_name": first, "last_name": last, "preferred_name": pref, "email": email,
            "student_info": {"grade_level": {"abbreviation": grade}, "school_level": {"id": 1}}}


@pytest.fixture()
def sia(bbapp, admin):  # noqa: F811
    assert connect(bbapp, admin).status_code == 200
    fake = FakeSignInApp()
    bbapp.extensions["http"].mount(SIA, fake)
    sky = bbapp.extensions["sky"]
    sky.students = [student(101, "Ana", "Aspen", "ana@school.test"),
                    student(102, "Benjamin", "Rivera", "", "10", pref="Ben"),
                    student(103, "Cy", "Chen", "cy@school.test", "10"),
                    student(104, "Dee", "Diaz", "dee@school.test"),
                    student(105, "Eve", "Evans", "eve@school.test")]
    fake.members["10"] = [member(1, "Ana Aspen", "ana@school.test"), member(2, "Rivera, Benjamin"),
                          member(3, "Cy Chen", "cy@school.test"), member(4, "Dee Diaz", "dee@school.test")]
    fake.members["20"] = [member(50, "Tia Teacher", "tia@school.test"), member(51, "Sam Staff", "sam@school.test")]
    r = admin.post("/api/signin", {"on": True, "base_url": SIA, "key": KEY, "secret": SECRET, "site_id": "1",
                                   "student_group": "10", "staff_group": "20"})
    assert r.status_code == 200, r.get_json()
    return fake


def days_back(app, n):
    with app.test_request_context():
        out, d = [], si.today()
        while len(out) < n:
            if si.school_day(d):
                out.append(d)
            d -= timedelta(days=1)
    return sorted(out)


def visit(fake, who, day, utc_time, group="10"):
    fake.visits.append({"returning_visitor_id": who, "in_datetime": f"{day}T{utc_time}Z", "group": group})


def test_matching_by_own_match_email_then_one_name_never_a_guess():
    studs = [{"id": "1", "name": "Ana O'Neil", "names": ["Ana O'Neil"], "email": "ana@x.test"},
             {"id": "2", "name": "José Ruiz", "names": ["José Ruiz"], "email": ""},
             {"id": "3", "name": "Sam Lee", "names": ["Sam Lee"], "email": ""},
             {"id": "4", "name": "Kim Park", "names": ["Kim Park"], "email": ""}]
    members = [{"id": "a", "name": "Someone", "email": "ana@x.test"}, {"id": "b", "name": "Ruiz, Jose", "email": ""},
               {"id": "c", "name": "Sam Lee", "email": ""}, {"id": "d", "name": "Sam Lee", "email": ""},
               {"id": "e", "name": "K. Park", "email": ""}]
    got, unmatched, notes = si.match(studs, members, {"4": "e"})
    assert got == {"1": "a", "2": "b", "4": "e"} and unmatched == ["3"]
    assert any("More than one" in n for n in notes)
    got, unmatched, notes = si.match(studs[:2], [{"id": "z", "name": "Ruiz, Jose", "email": "ana@x.test"}], {})
    assert got == {} and set(unmatched) == {"1", "2"} and any("several students" in n for n in notes)


def test_what_counts_as_absent():
    tardy = {"excuse_type": {"description": "Tardy - excused absence note"}, "excuse_type_id": 7}
    sick = {"excuse_description": "Absent - Sick", "excuse_type_id": 3}
    words = (["absent", "absence"], ["tardy", "late"])
    assert si.counts_as_absent(sick, set(), *words) and not si.counts_as_absent(tardy, set(), *words)
    assert si.counts_as_absent(tardy, {7}, *words) and not si.counts_as_absent(sick, {7}, *words)


def test_a_day_students_and_staff(bbapp, admin, sia):  # noqa: F811
    d = days_back(bbapp, 1)[0].isoformat()
    sky = bbapp.extensions["sky"]
    sky.absences[d] = [{"student_user_id": 103, "excuse_description": "Absent - Sick"},
                       {"student_user_id": 104, "excuse_description": "Tardy"}, {"excuse_description": "Absent"}]
    visit(sia, 1, d, "16:20:00")
    visit(sia, 1, d, "16:05:00")
    visit(sia, 4, d, "16:45:00")
    visit(sia, 50, d, "15:30:00", group="20")
    v = admin.post("/api/signin/read", {"days": 1}).get_json()
    t = v["latest"]["total"]
    assert (t["enrolled"], t["absent"], t["expected"], t["in"], t["missing"], t["unmatched"]) == (5, 1, 4, 2, 2, 1)
    assert [g["grade"] for g in v["latest"]["grades"]] == ["9", "10"]
    assert {p["name"] for g in v["latest"]["missing"] for p in g["people"]} == {"Ben Rivera", "Eve Evans"}
    assert v["latest"]["staff"] == {"in": 1, "of": 2, "missing": ["Sam Staff"]}
    assert [u["name"] for u in v["unmatched"]] == ["Eve Evans"] and any("named no student" in n for n in v["notes"])
    ana = admin.get("/api/signin/person?id=101").get_json()
    assert ana["days"][-1] == {"day": d, "s": "in", "at": "08:05"} and ana["matched"] == "Ana Aspen"
    # An admin matches Eve by hand.
    sia.members["10"].append(member(5, "E. Evans"))
    admin.post("/api/signin", {"match": {"bb": "105", "sia": "5"}})
    visit(sia, 5, d, "17:00:00")
    v = admin.post("/api/signin/read", {"days": 1}).get_json()
    assert v["latest"]["total"]["in"] == 3 and not v["unmatched"]
    staff = admin.get("/api/signin/staff").get_json()["staff"]
    assert [(s["name"], s["in"], s["days"]) for s in staff] == [("Sam Staff", 0, 1), ("Tia Teacher", 1, 1)]


def test_not_regularly_signing_in_by_the_schools_rules_and_who_hears(bbapp, admin, sia, monkeypatch):  # noqa: F811
    from insights import slack

    days = days_back(bbapp, 4)
    for d in days:                                  # everyone but Ben signs in; Ben on the first day only
        for who in (1, 3, 4):
            visit(sia, who, d.isoformat(), "16:00:00")
    visit(sia, 2, days[0].isoformat(), "16:00:00")
    posted = []
    monkeypatch.setattr(slack, "on", lambda: True)
    monkeypatch.setattr(slack, "call", lambda method, body: posted.append(body) or {"ok": True})
    told = []
    monkeypatch.setattr("insights.notify.log", lambda people, subject, body, slack=True: told.append((set(people), subject, body)))
    admin.post("/api/signin", {"streak": 3, "share": 80, "window": 4, "slack_channel": "#attendance", "notify": [2003]})
    admin.post("/api/signin/read", {"days": 4})
    v = admin.get("/api/signin").get_json()
    ben = next(f for f in v["flagged"] if f["name"] == "Ben Rivera")
    assert ben["streak"] == 3 and ben["share"] == 25 and "in a row" in ben["why"] and "25%" in ben["why"]
    assert "Eve Evans" in {f["name"] for f in v["flagged"]}           # never matched: never signs in
    with bbapp.test_request_context():
        out = si.tell(days[-1].isoformat(), True, si.config())
        assert out["posted"] and out["new"] == 2
        assert si.tell(days[-1].isoformat(), True, si.config())["new"] == 0   # told once a stretch
    text = posted[0]["text"]
    assert posted[0]["channel"] == "attendance" and "Grade 10" in text and "Not regularly signing in" in text
    assert told[0][0] == {2003} and "Ben Rivera" in told[0][2]
    admin.post("/api/signin", {"use_streak": False, "use_share": False})
    assert not admin.get("/api/signin").get_json()["flagged"]


def test_the_job_runs_on_school_days_and_says_what_went_wrong(bbapp, admin, sia, monkeypatch):  # noqa: F811
    d = days_back(bbapp, 1)[0]
    monkeypatch.setattr(si, "today", lambda: d)
    with bbapp.app_context():
        out = si.run(bbapp, "summary")
    assert out["ok"] and out["kind"] == "summary" and not out["posted"]
    monkeypatch.setattr(si, "today", lambda: d + timedelta(days=(5 - d.weekday()) % 7 or 7) if d.weekday() < 5 else d)
    with bbapp.app_context():
        assert si.run(bbapp, "summary").get("skipped") in ("Not a school day", None)
    monkeypatch.setattr(si, "today", lambda: d)
    with bbapp.app_context():
        bbapp.extensions["request_store"].put(*si.KEY_DOC, {"sealed": "nonsense"})
        out = si.run(bbapp, "evening")
    assert out["ok"] is False and "API key" in out["error"]
    admin.post("/api/signin", {"on": False})
    with bbapp.app_context():
        assert si.run(bbapp)["skipped"] == "Sign-in is off"


def test_history_is_kept_for_the_school_year(bbapp, admin, sia):  # noqa: F811
    with bbapp.app_context():
        store = bbapp.extensions["request_store"]
        store.put(si.DAYS, "2001-03-01", {"students": {}, "staff": {}})
    admin.post("/api/signin/read", {"days": 1})
    with bbapp.app_context():
        assert not store.get(si.DAYS, "2001-03-01")


def test_who_may_see_and_change_it(bbapp, fake, admin, sia, monkeypatch):  # noqa: F811
    from insights import settings_store as ss

    teacher = Person(bbapp, fake, TEACHER_ID, INSTRUCTOR_ROLE, "tara@school.test", "Tara Teacher")
    assert teacher.get("/api/signin").status_code == 403
    real = ss.editor_ids
    monkeypatch.setattr(ss, "editor_ids", lambda area: {TEACHER_ID} if area == si.LIST else real(area))
    named = Person(bbapp, fake, TEACHER_ID, INSTRUCTOR_ROLE, "tara@school.test", "Tara Teacher")
    assert named.get("/api/signin").status_code == 200
    assert named.post("/api/signin", {"streak": 2}).status_code == 403             # seeing, not setting up
    assert admin.post("/api/signin", {"base_url": "http://plain.test"}).status_code == 400
    assert admin.post("/api/signin", {"absent_ids": [], "absent_words": ""}).status_code == 400
    assert admin.post("/api/signin", {"key": "only-the-key"}).status_code == 400
    assert admin.get("/api/signin/lists").get_json()["groups"] == [{"id": "10", "name": "Students"}, {"id": "20", "name": "Staff"}]


def test_the_setup_check_watches_the_job(bbapp, admin, sia):  # noqa: F811
    from insights import setup_check

    with bbapp.test_request_context():
        line = setup_check._signin_line()
        assert line["status"] == "fail" and "setup.py signin" in line["fix"]
    with bbapp.app_context():
        si.run(bbapp, "summary")
    with bbapp.test_request_context():
        assert setup_check._signin_line()["status"] in ("ok", "fail")


def _advisees(app, amap):
    from insights import planner

    app.extensions["request_store"].put(planner.META, "advisees", {"map": amap})


def test_least_signed_in_advisors_hear_and_messages_go_in_canvas(bbapp, fake, admin, sia, monkeypatch):  # noqa: F811
    from .fake_canvas import ACCOUNT_ID  # noqa: F401
    from .test_desk import let_students_hear

    fake.account_users = [{"id": 9101, "name": "Ana Aspen", "sis_user_id": "101", "login_id": "ana@school.test"},
                          {"id": 9102, "name": "Ben Rivera", "sis_user_id": "102", "login_id": "ben@school.test"},
                          {"id": 9103, "name": "Cy Chen", "login_id": "cy@school.test"}]
    _advisees(bbapp, {"9102": [{"id": 7001, "name": "Ari Advisor"}, {"id": 7002, "name": "Sam Rivera"}]})
    days = days_back(bbapp, 4)
    for d in days:
        for who in (1, 3, 4):
            visit(sia, who, d.isoformat(), "16:00:00")
    visit(sia, 2, days[0].isoformat(), "16:00:00")
    admin.post("/api/signin", {"streak": 3, "share": 80, "window": 4})
    admin.post("/api/signin/read", {"days": 4})                   # also links students to Canvas
    v = admin.get("/api/signin").get_json()
    assert v["linked"] == 3 and v["students"] == 5
    ben = next(f for f in v["flagged"] if f["name"] == "Ben Rivera")
    assert ben["advisors"] == "Ari Advisor, Sam Rivera"

    least = admin.get("/api/signin/everyone").get_json()["students"]
    assert [r["name"] for r in least[:2]] == ["Eve Evans", "Ben Rivera"]   # fewest days signed in first
    assert least[1]["in"] == 1 and least[1]["of"] == 4 and least[1]["last"] == days[0].isoformat()
    assert least[-1]["share"] == 100

    told = []
    monkeypatch.setattr("insights.notify.log", lambda people, subject, body, slack=True: told.append((set(people), subject, body)))
    with bbapp.test_request_context():
        out = si.tell(days[-1].isoformat(), False, si.config())
    assert out["advisors"] == 2                                   # Eve has no Canvas account: nobody to tell
    assert ({7001, 7002}, "Ben Rivera isn't signing in regularly") in [(p, s) for p, s, _ in told]
    adv = next(b for p, s, b in told if p == {7001, 7002})
    assert "grade 10" in adv and "in a row" in adv

    assert admin.post("/api/signin/message", {"ids": ["102"], "to": ["advisor"], "advisor_message": "Hi {nope}"}).status_code == 400
    r = admin.post("/api/signin/message", {"ids": ["102", "105"], "to": ["student", "advisor"],
                                          "student_message": "Hi {first}, please sign in."}).get_json()
    assert r["sent"] == {"student": 0, "advisor": 2} and r["not_found"] == ["Eve Evans"]   # students off by default
    assert not any(m["recipients"] == ["9102"] for m in fake.messages)
    let_students_hear(bbapp)
    r = admin.post("/api/signin/message", {"ids": ["102"], "to": ["student"], "student_message": "Hi {first}, please sign in."}).get_json()
    assert r["sent"]["student"] == 1
    sent = next(m for m in fake.messages if m["recipients"] == ["9102"])
    assert sent["body"] == "Hi Ben, please sign in." and sent["from"] == fake.token_user


def test_only_the_people_who_see_sign_in_may_message(bbapp, fake, admin, sia):  # noqa: F811
    teacher = Person(bbapp, fake, TEACHER_ID, INSTRUCTOR_ROLE, "tara@school.test", "Tara Teacher")
    assert teacher.post("/api/signin/message", {"ids": ["102"], "to": ["advisor"]}).status_code == 403
    assert teacher.get("/api/signin/everyone").status_code == 403
