"""Notifications panel and new-since-your-last-visit marks."""

from insights import notify

from .fake_canvas import TEACHER_ID
from .test_curriculum import admin, cmap_app, teacher  # noqa: F401


def test_notices_land_in_the_panel_and_are_read_when_opened(cmap_app, admin, teacher, fake):
    with cmap_app.test_request_context():
        notify.log([TEACHER_ID], "Approve an absence", "Jordan will miss Chemistry. https://canvas.test/x")
    page = teacher.get("/home").get_data(as_text=True)
    assert 'id="navBell"' in page and "1 unread" in page
    assert teacher.get("/api/inbox?count=1").get_json() == {"unread": 1}   # the bell's quiet refresh
    out = teacher.get("/api/inbox").get_json()
    assert out["unread"] == 1 and out["items"][0]["subject"] == "Approve an absence" and out["items"][0]["link"] == "https://canvas.test/x"
    assert teacher.post("/api/inbox", {}).get_json()["unread"] == 0
    assert "unread" not in teacher.get("/home").get_data(as_text=True).split('id="navBell"')[1][:200]


def test_home_marks_cards_new_since_the_last_visit(admin):
    from .test_desk import DEVON

    first = admin.get("/api/home").get_json()["items"]
    assert not any(i.get("new") for i in first)                     # the first visit: nothing is "new"
    admin.post("/api/transitions", {"kind": "arrival", "student_id": DEVON, "student_name": "Devon Dogwood", "date": "2027-01-05"})
    items = admin.get("/api/home").get_json()["items"]
    assert [i for i in items if i["area"] == "transitions"][0]["new"]
    again = [i for i in admin.get("/api/home").get_json()["items"] if i["area"] == "transitions"][0]
    assert not again["new"]
