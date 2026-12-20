"""New staff onboarding, as a kind of Arrivals & exits checklist."""

from datetime import date, timedelta

from .fake_canvas import TEACHER_ID
from .test_curriculum import admin, cmap_app, teacher  # noqa: F401

NEW = 555


def test_a_new_teacher_checklist(admin, teacher, fake):
    fake.histories[NEW] = [{"id": 900, "name": "Chemistry", "type": "teacher"}]
    start = date.today() + timedelta(days=3)
    r = admin.post("/api/transitions", {"kind": "staff", "student_id": NEW, "student_name": "Nia Newcomer", "date": str(start)})
    assert r.status_code == 201, r.get_json()
    c = r.get_json()
    st = {s["key"]: s for s in c["steps"]}
    assert st["account"]["state"] == "done" and st["courses"]["state"] == "done" and "Chemistry" in st["courses"]["detail"]
    assert st["mentor"]["state"] == "todo" and st["earlier"]["optional"]
    assert [st[f"check{d}"]["state"] for d in (30, 60, 90)] == ["later", "later", "later"]
    assert st["check30"]["due"] == str(start + timedelta(days=30))
    items = admin.get("/api/home").get_json()["items"]
    assert any(i["title"] == "New staff: Nia Newcomer" for i in items)
    assert admin.post("/api/transitions", {"kind": "staff", "student_id": NEW, "student_name": "Nia Newcomer",
                                           "date": str(start)}).status_code == 409

    c = admin.post(f"/api/transitions/{c['id']}", {"mentor": {"id": TEACHER_ID, "name": "Taylor Teacher"}}).get_json()
    assert {s["key"]: s for s in c["steps"]}["mentor"]["state"] == "done"
    assert not [i for i in teacher.get("/api/home").get_json()["items"] if i.get("kind") == "mentor"]   # nothing due yet
    # A month in: the 30-day check-in is due, and the mentor hears.
    c = admin.post(f"/api/transitions/{c['id']}", {"date": str(date.today() - timedelta(days=28))}).get_json()
    assert {s["key"]: s for s in c["steps"]}["check30"]["state"] == "todo"
    mine = [i for i in teacher.get("/api/home").get_json()["items"] if i.get("kind") == "mentor"]
    assert mine and "30-day check-in with Nia Newcomer" in mine[0]["title"]
    c = admin.post(f"/api/transitions/{c['id']}", {"tick": "check30"}).get_json()
    assert not [i for i in teacher.get("/api/home").get_json()["items"] if i.get("kind") == "mentor"]


def test_someone_not_in_canvas_yet(admin):
    r = admin.post("/api/transitions", {"kind": "staff", "student_id": 0, "student_name": "Pat Pending", "date": "2027-08-20"})
    st = {s["key"]: s for s in r.get_json()["steps"]}
    assert st["account"]["state"] == "todo" and st["account"]["manual"]
