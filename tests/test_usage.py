"""Usage: counts of page opens (never who) and outcomes from the records."""

from datetime import date, timedelta

from insights import usage

from .fake_canvas import TEACHER_ID
from .test_curriculum import INSTRUCTOR_ROLE
from .test_desk import DEVON, STUDENT_ROLE, Person
from .test_recovery_counseling import admin, rapp  # noqa: F401


def test_page_opens_are_counted_without_saying_who(rapp, fake, admin):  # noqa: F811
    teacher = Person(rapp, fake, TEACHER_ID, INSTRUCTOR_ROLE, "taylor@school.test", "Taylor Teacher")
    student = Person(rapp, fake, DEVON, STUDENT_ROLE, "devon@school.test", "Devon Dogwood")
    for _ in range(3):
        teacher.get("/home")
    student.get("/home")
    teacher.get("/api/home")  # data calls aren't counted
    store = rapp.extensions["request_store"]
    rows = {(r["area"], r["role"]): r for r in usage.weekly(store)}
    assert rows[("home", "staff")]["opens"] >= 3 and rows[("home", "student")]["people"] == 1
    codes = [c for d in store.all(usage.USAGE) for cs in d["people"].values() for c in cs]
    assert codes and all(len(c) == 10 and c not in (str(TEACHER_ID), str(DEVON)) for c in codes)
    assert "taylor" not in str(store.all(usage.USAGE)).lower()

    assert teacher.get("/api/usage").status_code == 403 and teacher.get("/usage").status_code == 403
    d = admin.get("/api/usage").get_json()
    assert d["weeks"] and any(o["area"] == "recovery" for o in d["outcomes"])


def test_outcomes_from_the_records(app):
    store = app.extensions["request_store"]
    store.put("recovery_plans", "p1", {"created_at": "2026-11-01T00:00:00Z", "status": "open",
                                       "courses": {"1": {"status": "done", "submitted_at": "2026-11-03T00:00:00Z"},
                                                   "2": {"status": "done", "submitted_at": "2026-11-05T00:00:00Z"}},
                                       "log": [{"what": "Reminded 1 teacher"}]})
    store.put("recovery_plans", "p2", {"created_at": "2026-11-10T00:00:00Z", "status": "open",
                                       "courses": {"1": {"status": "waiting"}}, "log": []})
    store.put("absences", "a1", {"created_at": "2026-11-01T00:00:00Z", "start": "2026-11-10", "status": "active",
                                 "courses": {"1": {"decided_at": "2026-11-02T00:00:00Z"}, "2": {"decided_at": "2026-11-12T00:00:00Z"}}})
    store.put("eap_cases", "e1", {"status": "open", "checkins": [{"snapshot": {"missing": 5, "late": 2}}, {"snapshot": {"missing": 1, "late": 0}}]})
    store.put("people_prefs", "7", {"digest": "off"})
    with app.app_context():
        out = {(o["area"], o["measure"]): o["value"] for o in usage.outcomes(store, date(2026, 12, 1))}
    assert out[("recovery", "Median days until every class filled in")] == 4.0
    assert out[("recovery", "Plans that needed a reminder")] == "1 of 2"
    assert out[("recovery", "Open plans still waiting on a teacher")] == 1
    assert out[("requests", "Decided before the absence")] == "50%"
    assert out[("eap", "Late and missing work down since the plan started")] == "1 of 1"
    assert out[("summary", "Turned the summary off")] == 1
    assert usage.week_of(date(2026, 12, 1)) == "2026-W49" and usage.week_of(date(2026, 12, 1) - timedelta(days=7)) == "2026-W48"


def test_first_visit_guide_shows_until_dismissed(rapp, fake):  # noqa: F811
    teacher = Person(rapp, fake, TEACHER_ID, INSTRUCTOR_ROLE, "taylor@school.test", "Taylor Teacher")
    teacher.get("/home")
    assert teacher.get("/api/home").get_json()["guide"] is True
    assert teacher.post("/api/home/guide", {}).status_code == 200
    assert teacher.get("/api/home").get_json()["guide"] is False
