"""Home: putting items away, pins, and what's new."""

from .test_desk import DEVON
from .test_curriculum import admin, cmap_app, teacher  # noqa: F401


def _start(admin):
    return admin.post("/api/transitions", {"kind": "arrival", "student_id": DEVON, "student_name": "Devon Dogwood", "date": "2027-01-05"})


def test_put_away_items_come_back_when_they_change(admin):
    assert _start(admin).status_code == 201
    items = admin.get("/api/home").get_json()["items"]
    it = next(i for i in items if i["area"] == "transitions")
    assert it["key"] and it["sig"]
    assert admin.post("/api/home/triage", {"key": it["key"], "sig": it["sig"], "why": "maybe"}).status_code == 400
    assert admin.post("/api/home/triage", {"key": it["key"], "sig": it["sig"], "why": "done"}).status_code == 200
    home = admin.get("/api/home").get_json()
    assert not [i for i in home["items"] if i["key"] == it["key"]] and home["put_away"][0]["key"] == it["key"]
    # A ticked step changes the card ("4 steps left"), so it's back.
    cid = admin.get("/api/transitions").get_json()["cases"][0]["id"] if "cases" in admin.get("/api/transitions").get_json() else None
    if cid:
        admin.post(f"/api/transitions/{cid}", {"tick": "welcome"})
        assert [i for i in admin.get("/api/home").get_json()["items"] if i["key"] == it["key"]]
    # Snoozed: away until tomorrow; and it can be brought back at once.
    admin.post("/api/home/triage", {"key": it["key"], "sig": "x", "why": "snooze", "for": "day"})
    assert not [i for i in admin.get("/api/home").get_json()["items"] if i["key"] == it["key"]]
    admin.post("/api/home/triage", {"restore": it["key"]})
    assert [i for i in admin.get("/api/home").get_json()["items"] if i["key"] == it["key"]]


def test_pins_and_whats_new_on_home(admin):
    admin.post("/api/prefs", {"pins": [{"href": "/planner", "text": "4-year plans"}]})
    home = admin.get("/api/home").get_json()
    assert home["pins"] == [{"href": "/planner", "text": "4-year plans"}]
    assert home["news"] and home["news"]["entries"][0]["title"]
    # The newest section with changes (Unreleased may be empty after a
    # release), never its upgrade steps.
    assert not any(e["title"].startswith(("Canvas, the", "Google Cloud")) for e in home["news"]["entries"])
    admin.post("/api/home/news", {"sig": home["news"]["sig"]})
    assert admin.get("/api/home").get_json()["news"] is None
