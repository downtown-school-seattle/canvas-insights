"""Official notes from Blackbaud: read into the support meeting and profiles,
seen only by those who should, medical notes left out, text never kept."""

import json
from datetime import timedelta

from insights import notes
from insights.workload import COURSES

from .fake_canvas import TEACHER_ID
from .test_blackbaud import admin, bbapp, connect  # noqa: F401
from .test_curriculum import INSTRUCTOR_ROLE
from .test_desk import Person
from .test_records import course, plan_student

ANA, BEN = 3001, 3002
TEACHER2, ADVISOR, OTHER = 2010, 2004, 2099


def _day(app, n):
    with app.test_request_context():
        return (notes._today() - timedelta(days=n))


def setup_notes(app, admin):
    assert connect(app, admin).status_code == 200
    t = _day(app, 0)
    now = (str(t - timedelta(days=90)), str(t + timedelta(days=120)))
    plan_student(app, ANA, "Ana Aspen", "ana@school.test", [{**course(1, "SCI2", "Chemistry", *now), "completed": False}], t.year + 2)
    plan_student(app, BEN, "Ben Birch", "ben@school.test", [{**course(2, "SPA2", "Spanish 2", *now), "completed": False}], t.year + 2)
    st = app.extensions["request_store"]
    st.put("planner_meta", "advisees", {"map": {str(ANA): {"id": ADVISOR, "name": "Ari Advisor"}}})
    st.put(COURSES, "101", {"course_id": 101, "name": "Chemistry", "teacher_ids": [TEACHER2], "students": [ANA], "items": []})
    d = lambda n: _day(app, n).strftime("%m/%d/%Y 10:30 AM")  # noqa: E731
    row = lambda email, kind, author, n, text: {"Student Email": email, "Note Type": kind, "Author": author,  # noqa: E731
                                                "Note Date": d(n), "Subject": f"{kind} note", "Note": text}
    app.extensions["sky"].lists = {701: {"name": "Official notes", "rows": [
        row("ana@school.test", "Academic Concern", "Taylor Teacher", 2, "Missed two labs."),
        row("ana@school.test", "Behavioral Concern", "Sam Rivera", 5, "Off task in class."),
        row("ana@school.test", "Learning Support Update", "Lee Learning", 6, "New plan for reading."),
        row("ana@school.test", "Medical Update", "Nurse Nora", 1, "Private medical detail."),
        row("ana@school.test", "Kudos", "Sam Rivera", 3, "Great presentation!"),
        row("ben@school.test", "Academic Concern", "Taylor Teacher", 4, "One late essay."),
        row("ben@school.test", "Academic Concern", "Taylor Teacher", 40, "Old note."),
    ]}}


def test_official_notes_come_in_for_the_right_people(bbapp, fake, admin):  # noqa: F811
    setup_notes(bbapp, admin)
    cols = admin.get("/api/notes/setup/columns/701").get_json()
    assert cols["found"]["email"] == "Student Email" and cols["found"]["type"] == "Note Type" and cols["found"]["text"] == "Note"
    groups = {t["value"]: t["group"] for t in cols["types"]}
    assert groups == {"Academic Concern": "academic", "Behavioral Concern": "behavioral", "Learning Support Update": "learning",
                      "Medical Update": "medical", "Kudos": "kudos"}
    assert admin.get(f"/api/notes/student/{ANA}").get_json() == {"notes": [], "on": False}   # not set up yet
    admin.post("/api/notes/setup", {"list_id": 701, "name": "Official notes", "columns": cols["found"], "groups": groups})

    every = admin.get(f"/api/notes/student/{ANA}").get_json()["notes"]
    assert [n["group"] for n in every] == ["academic", "kudos", "behavioral", "learning"]      # newest first; no medical
    assert "Private medical detail." not in json.dumps(every)

    teacher = Person(bbapp, fake, TEACHER2, INSTRUCTOR_ROLE, "t2@school.test", "Tess Teacher")
    advisor = Person(bbapp, fake, ADVISOR, INSTRUCTOR_ROLE, "ari@school.test", "Ari Advisor")
    other = Person(bbapp, fake, OTHER, INSTRUCTOR_ROLE, "o@school.test", "Olly Other")
    assert {n["group"] for n in teacher.get(f"/api/notes/student/{ANA}").get_json()["notes"]} == {"academic", "behavioral", "kudos"}
    assert {n["group"] for n in advisor.get(f"/api/notes/student/{ANA}").get_json()["notes"]} == {"academic", "behavioral", "learning", "kudos"}
    assert other.get(f"/api/notes/student/{ANA}").get_json()["notes"] == []
    assert teacher.get("/api/notes/agenda").status_code == 403 and teacher.post("/api/notes/setup", {"list_id": 1}).status_code == 403

    # Only dates and authors of concerns are kept, never text.
    kept = bbapp.extensions["request_store"].get(*notes.COUNTS)
    assert "Missed two labs" not in json.dumps(kept) and "Great presentation" not in json.dumps(kept)
    assert len(kept["students"][str(ANA)]) == 2 and len(kept["students"][str(BEN)]) == 1      # the 40-day-old note is gone

    # Two teachers' concerns in two weeks put Ana on the support meeting's agenda; one teacher's doesn't put Ben there.
    d = admin.get("/api/meetings").get_json()
    ana = next(it for it in d["preview"] if it["sid"] == ANA)
    assert ana["reasons"][0]["source"] == "notes" and "2 teachers" in ana["reasons"][0]["text"]
    assert not any(it["sid"] == BEN for it in d["preview"])
    got = admin.get("/api/notes/agenda").get_json()["notes"]
    assert {n["group"] for n in got[str(ANA)]} == {"academic", "behavioral", "learning", "kudos"} and len(got[str(BEN)]) == 1


def test_a_type_can_be_left_out(bbapp, fake, admin):  # noqa: F811
    setup_notes(bbapp, admin)
    admin.post("/api/notes/setup", {"list_id": 701, "groups": {"Kudos": "ignore", "Medical Update": "medical"}})
    got = admin.get(f"/api/notes/student/{ANA}").get_json()["notes"]
    assert "kudos" not in {n["group"] for n in got}
    with bbapp.app_context():
        assert notes.guess_group("Health Office") == "medical" and notes.guess_group("Shout-out") == "kudos"
        assert notes._date("2026-12-14T10:30:00") == "2026-12-14" and notes._date("1/5/2027 9:00 AM") == "2027-01-05"


def test_a_medical_type_stays_out_even_when_mapped_to_show(bbapp, fake, admin):  # noqa: F811
    setup_notes(bbapp, admin)
    admin.post("/api/notes/setup", {"list_id": 701, "groups": {"Medical Update": "academic"}})   # a mistaken mapping
    got = admin.get(f"/api/notes/student/{ANA}").get_json()["notes"]
    assert "Private medical detail." not in json.dumps(got)
    cols = admin.get("/api/notes/setup/columns/701").get_json()
    medical = next(t for t in cols["types"] if t["value"] == "Medical Update")
    assert medical["group"] == "medical" and medical["locked"] is True
