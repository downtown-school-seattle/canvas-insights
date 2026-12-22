"""Support meetings (an agenda gathered from what Insights keeps, decisions,
asks that reach people's Home) and accommodations read at the start of term."""

from datetime import datetime, timedelta, timezone

from insights import accommodation_tags as at
from insights.workload import COURSES

from .fake_canvas import TEACHER_ID
from .test_curriculum import INSTRUCTOR_ROLE
from .test_desk import DEVON, STUDENT_ROLE, Person
from .test_recovery_counseling import admin, name_people, rapp, today  # noqa: F401

DEAN, ADVISOR, BEA = 2003, 2004, 1004


def _seed(app):
    store = app.extensions["request_store"]
    now = datetime.now(timezone.utc).isoformat()
    store.put("class_attendance", str(DEVON), {
        "student_id": DEVON, "name": "Devon Dogwood", "flags": {"k1": {"at": now}},
        "classes": [{"key": "k1", "course": "Chemistry", "term": "Fall", "level": "alert", "alert": 6, "watch": 4,
                     "absent": 5, "excused": 1, "tardy": 0}]})
    store.put("eap_cases", "c1", {"student_id": BEA, "student_name": "Bea Birch", "status": "open", "kind": "eap",
                                  "next_checkin": str(today() - timedelta(days=1)), "opened_at": "2026-01-01T00:00:00+00:00"})
    store.put("planner_meta", "advisees", {"map": {str(DEVON): {"id": ADVISOR, "name": "Ari Advisor"}}})
    store.put(at.COLLECTION, at.CATALOG, {"tags": [{"key": "t1", "label": "Extended time"}, {"key": "t9", "label": "Seat near the front"}]})
    store.put(at.COLLECTION, at.HOLDERS, {"students": {str(DEVON): ["t1", "t9"]}, "read_at": 1})


def test_the_agenda_gathers_itself_and_asks_reach_people(rapp, fake, admin):  # noqa: F811
    _seed(rapp)
    name_people(rapp, admin, "support", [{"id": DEAN, "name": "Dana Dean"}])
    dean = Person(rapp, fake, DEAN, INSTRUCTOR_ROLE, "dean@school.test", "Dana Dean")
    advisor = Person(rapp, fake, ADVISOR, INSTRUCTOR_ROLE, "ari@school.test", "Ari Advisor")
    student = Person(rapp, fake, DEVON, STUDENT_ROLE, "devon@school.test", "Devon Dogwood")
    assert advisor.get("/api/meetings").status_code == 403 and student.get("/api/meetings").status_code == 403
    assert advisor.post("/api/meetings/start", {}).status_code == 403

    # Added by hand before the meeting: waits for the next one.
    assert dean.post("/api/meetings/add", {"sid": 3005, "name": "Cam Cedar", "note": "Seemed withdrawn"}).get_json()["added"] == "next"
    d = dean.get("/api/meetings").get_json()
    assert d["team"] and d["meeting"] is None
    why = {it["name"]: [r["source"] for r in it["reasons"]] for it in d["preview"]}
    assert why == {"Devon Dogwood": ["attendance"], "Bea Birch": ["eap"], "Cam Cedar": ["added"]}
    assert not any(r["source"] == "tags" for it in d["preview"] for r in it["reasons"])   # no tag news before a first meeting

    m = dean.post("/api/meetings/start", {"date": str(today())})
    assert m.status_code == 201
    m = m.get_json()
    assert dean.post("/api/meetings/start", {}).status_code == 409
    devon = next(it for it in m["items"] if it["sid"] == DEVON)
    assert {"id": ADVISOR, "name": "Ari Advisor", "role": "Advisor"} in devon["people"]
    assert "Seemed withdrawn" in next(it for it in m["items"] if it["sid"] == 3005)["reasons"][0]["text"]

    mid = m["id"]
    dean.post(f"/api/meetings/{mid}/item", {"sid": DEVON, "decision": "Advisor to check in with family", "discussed": True})
    assert dean.post(f"/api/meetings/{mid}/ask", {"sid": DEVON, "to": {"id": ADVISOR, "name": "Ari Advisor"}, "text": ""}).status_code == 400
    r = dean.post(f"/api/meetings/{mid}/ask", {"sid": DEVON, "to": {"id": ADVISOR, "name": "Ari Advisor"},
                                               "text": "Call home about Chemistry attendance", "due": str(today() + timedelta(days=1))})
    assert r.status_code == 201
    assert any(a["text"].startswith("Call home") for it in r.get_json()["items"] for a in it["asks"])

    # The person asked sees it on Home and on the page (without the team's notes), and marks it done.
    card = next(i for i in advisor.get("/api/home").get_json()["items"] if i["area"] == "meetings")
    assert card["title"] == "Devon Dogwood: asked of you" and card["urgent"]
    mine = advisor.get("/api/meetings").get_json()
    assert mine["team"] is False and [a["text"] for a in mine["mine"]] == ["Call home about Chemistry attendance"]
    assert "meeting" not in mine and advisor.get(f"/api/meetings/{mid}").status_code == 403
    aid = mine["mine"][0]["id"]
    assert advisor.post(f"/api/meetings/asks/{aid}", {"done": True, "note": "Spoke with mum"}).get_json()["status"] == "done"
    assert not any(i["area"] == "meetings" for i in advisor.get("/api/home").get_json()["items"])
    told = rapp.extensions["request_store"].query("inbox", "to_id", "==", DEAN)
    assert any(t["subject"] == "Done: Devon Dogwood" for t in told)

    # Closing keeps it; anyone not discussed comes back next time; new tags are news after that.
    assert dean.post(f"/api/meetings/{mid}/close").get_json()["carried"] == 2
    rapp.extensions["request_store"].put(at.COLLECTION, at.HOLDERS, {"students": {str(DEVON): ["t1", "t9"], str(BEA): ["t1"]}})
    d = dean.get("/api/meetings").get_json()
    assert d["past"][0]["discussed"] == 1
    bea = next(it for it in d["preview"] if it["sid"] == BEA)
    assert {r["source"] for r in bea["reasons"]} >= {"carried", "tags"}
    assert any("Extended time" in r["text"] for r in bea["reasons"])
    assert dean.post(f"/api/meetings/{mid}/item", {"sid": DEVON, "decision": "x"}).status_code == 409


def test_teachers_read_their_students_accommodations(rapp, fake, admin):  # noqa: F811
    _seed(rapp)
    store = rapp.extensions["request_store"]
    store.put(COURSES, "101", {"course_id": 101, "name": "Algebra 1", "teacher_ids": [ADVISOR],
                               "teachers": [{"id": ADVISOR, "name": "Ari Advisor"}], "students": [DEVON, BEA], "items": []})
    store.put(COURSES, "102", {"course_id": 102, "name": "Art", "teacher_ids": [ADVISOR],
                               "teachers": [{"id": ADVISOR, "name": "Ari Advisor"}], "students": [3009], "items": []})
    teacher = Person(rapp, fake, ADVISOR, INSTRUCTOR_ROLE, "ari@school.test", "Ari Advisor")
    student = Person(rapp, fake, DEVON, STUDENT_ROLE, "devon@school.test", "Devon Dogwood")
    assert teacher.get("/api/accommodations").status_code == 403       # nothing yet
    assert teacher.post("/api/accommodations/setup", {"tags": ["t1"]}).status_code == 403
    assert student.get("/api/accommodations").status_code == 403

    d = admin.get("/api/accommodations").get_json()
    assert [t["label"] for t in d["tags"]] == ["Extended time", "Seat near the front"]
    assert admin.post("/api/accommodations/setup", {"start": True, "name": "Fall"}).status_code == 400   # no tags chosen
    r = admin.post("/api/accommodations/setup", {"tags": ["t1"], "start": True, "name": "Fall", "due": str(today() + timedelta(days=7))})
    assert r.status_code == 200 and r.get_json()["told"] == 1
    assert r.get_json()["progress"] == [{"id": ADVISOR, "name": "Ari Advisor", "left": 1,
                                         "classes": [{"name": "Algebra 1", "state": "unread", "students": 1, "read_at": ""}]}]

    d = teacher.get("/api/accommodations").get_json()
    alg, art = d["classes"]
    assert alg["name"] == "Algebra 1" and [(s["name"], s["tags"]) for s in alg["students"]] == [("Devon Dogwood", ["Extended time"])]
    assert alg["state"] == "unread" and art["state"] == "none"             # only chosen tags; no one in Art has one
    card = next(i for i in teacher.get("/api/home").get_json()["items"] if i["area"] == "accommodations")
    assert card["title"] == "Read your students' accommodations" and "Algebra 1" in card["detail"]

    assert teacher.post("/api/accommodations/read", {"course_id": 101, "sig": "stale"}).status_code == 409
    states = teacher.post("/api/accommodations/read", {"course_id": 101, "sig": alg["sig"]}).get_json()["classes"]
    assert states[0]["state"] == "read"
    assert not any(i["area"] == "accommodations" for i in teacher.get("/api/home").get_json()["items"])

    # Bea gains extended time: Algebra 1 asks to be read again.
    store.put(at.COLLECTION, at.HOLDERS, {"students": {str(DEVON): ["t1"], str(BEA): ["t1"]}})
    assert teacher.get("/api/accommodations").get_json()["classes"][0]["state"] == "changed"
    card = next(i for i in teacher.get("/api/home").get_json()["items"] if i["area"] == "accommodations")
    assert card["title"] == "A class's accommodations changed" and card["urgent"]
    assert admin.post("/api/accommodations/remind").get_json()["told"] == 1
    assert admin.post("/api/accommodations/setup", {"end": True}).get_json()["round"] is None
    assert not any(i["area"] == "accommodations" for i in teacher.get("/api/home").get_json()["items"])
