"""Docket inside Insights: the bell, Find, handing over, school dates, calendar links and runbook projects."""

from datetime import timedelta

import pytest

from docket.dates import today
from insights import handover, runbook
from insights.config import SchoolSettings

from .test_api import GROUPS, SAME, as_, canvas_id, make, store, world  # noqa: F401  (pytest fixtures)

LEE, KIM, RAY = "lee@school.org", "kim@school.org", "ray@school.org"


class Page:
    def __init__(self, client):
        self.c, self.app = client.c, client.application
        self.db = self.app.extensions["request_store"]

    def get(self, path):
        return self.c.get(path)

    def post(self, path, **data):
        return self.c.post(path, json=data, headers=SAME)


@pytest.fixture
def page(store, world):   # noqa: F811
    def _page(address, **kw):
        p = Page(make(store, address, **kw))
        for a in (LEE, KIM, RAY):
            p.db.put("people", str(canvas_id(a)), {"name": a.split("@")[0].title(), "email": a, "student": False})
        return p
    return _page


# --- The bell ------------------------------------------------------------------------------------


def test_the_bell_shows_dockets_notices_and_reading_them_counts_in_both(page, as_):   # noqa: F811
    kim = page(KIM)
    d = kim.get("/api/docket/bell").json
    assert d["unread"] == 1 and d["items"][0]["link"] == "/docket/t/SYS-1" and d["items"][0]["body"] == "Renew <b>certificate</b>"
    assert kim.get("/api/docket/bell?count=1").json == {"unread": 1}
    mine = d["items"][0]["id"]
    assert page(LEE).post("/api/docket/bell", ids=[mine]).status_code == 404      # not Lee's to read
    assert page(LEE).get("/api/docket/bell").json["items"] == []
    assert kim.c.post("/api/docket/bell", json={"ids": [mine]}).status_code == 400   # no token
    assert kim.post("/api/docket/bell", ids="all").status_code == 400
    assert kim.post("/api/docket/bell", ids=[mine]).json == {"ok": True}
    assert as_(KIM).get("/api/inbox").json["items"][0]["read"] and kim.get("/api/docket/bell?count=1").json["unread"] == 0


def test_the_bell_brings_the_days_reminders(page, as_, store):   # noqa: F811
    as_(KIM).post("/api/tasks", {"title": "Book the hall", "due": (today() + timedelta(days=1)).isoformat()})
    store.delete("meta", "reminders")   # a new day, and nobody has opened Docket yet
    [n] = [n for n in page(KIM).get("/api/docket/bell").json["items"] if "tomorrow" in n["subject"]]
    assert n["body"] == "Book the hall"


# --- Find ------------------------------------------------------------------------------------------


def test_find_shows_only_what_you_can_see(page):
    lee, ray = page(LEE), page(RAY)
    assert [t["key"] for t in lee.get("/api/docket/find?q=firewall").json["tasks"]] == ["SYS-2"]
    assert [t["key"] for t in lee.get("/api/docket/find?q=sys-1").json["tasks"]] == ["SYS-1"]
    assert lee.get("/api/docket/find?q=gym").json == {"tasks": [], "projects": []}
    assert lee.get("/api/docket/find?q=GYM-1").json["tasks"] == [] and lee.get("/api/docket/find?q=floor").json["tasks"] == []
    assert ray.get("/api/docket/find?q=gym").json["projects"] == [{"key": "GYM", "name": "Gym renovation", "href": "/docket/p/GYM"}]
    assert lee.get("/api/docket/find?q=f").json["tasks"] == []


def test_a_new_task_from_find_isnt_from_anything(page, as_):   # noqa: F811
    lee = page(LEE)
    assert lee.get("/api/docket/item?ref=new").json["title"] == ""
    r = lee.post("/api/docket/add", ref="new", title="Order badges", **{"for": LEE})
    assert r.status_code == 201 and as_(LEE).get(f"/api/tasks/{r.json['task']['key']}").json["task"]["source"] is None


def test_students_and_the_off_switch(page, store):   # noqa: F811
    student = Page(make(store, "devon@school.org", staff=False))
    for path in ("bell", "find?q=firewall", "season"):
        assert student.get("/api/docket/" + path).status_code == 403
        assert page(LEE, school=SchoolSettings()).get("/api/docket/" + path).status_code == 404
    assert student.post("/api/docket/season", duties=["d1"]).status_code == 403


# --- Handing over ----------------------------------------------------------------------------------


def person(address):
    return {"id": canvas_id(address), "name": address.split("@")[0].title()}


def test_handing_over_moves_docket_tasks_and_can_be_undone(page, as_, store):   # noqa: F811
    lee = as_(LEE)
    lee.post("/api/tasks", {"project": "SYS", "title": "Order laptops", "assignees": [KIM, LEE]})
    lee.post("/api/tasks", {"project": "SYS", "title": "Long finished", "assignees": [KIM], "status": "done"})
    as_(KIM).post("/api/tasks", {"title": "Kim's secret plan"})
    ray = as_(RAY)
    ray.get("/api/me")
    admin = page("admin@school.org")
    d = admin.get(f"/api/handover/preview?from={canvas_id(KIM)}").json
    assert [i["key"] for i in d["items"]] == ["docket:SYS-1", "docket:SYS-3"] and all(i["ticked"] for i in d["items"])
    assert "1 open Docket task you can't move" in d["docket_note"] and "secret" not in str(d)
    told = len(store.find("notifications", ("to", "==", RAY)))
    r = admin.post("/api/handover/apply", **{"from": person(KIM), "to": person(RAY)}, keys=["docket:SYS-1", "docket:SYS-3"])
    assert len(r.json["done"]) == 2 and not r.json["failed"]
    assert lee.get("/api/tasks/SYS-1").json["task"]["assignees"] == [RAY]
    assert lee.get("/api/tasks/SYS-3").json["task"]["assignees"] == [RAY, LEE]
    new = store.find("notifications", ("to", "==", RAY))
    assert len(new) == told + 1 and any("2 tasks, starting with SYS-1" in n["text"] for n in new)   # told once, not twice
    # Undone, except what's been changed since.
    lee.patch("/api/tasks/SYS-3", {"assignees": [LEE]})
    out = admin.post(f"/api/handover/{r.json['id']}/undo").json
    assert out["problems"] == ["Changed since, so left as it is now: Docket SYS-3"]
    assert lee.get("/api/tasks/SYS-1").json["task"]["assignees"] == [KIM]
    assert lee.get("/api/tasks/SYS-3").json["task"]["assignees"] == [LEE]


def test_a_private_task_cant_be_moved_by_asking_for_it(page, as_):   # noqa: F811
    key = as_(KIM).post("/api/tasks", {"title": "Kim's secret plan"}).json["task"]["key"]
    admin = page("admin@school.org")
    r = admin.post("/api/handover/apply", **{"from": person(KIM), "to": person(RAY)}, keys=[f"docket:{key}"])
    assert r.status_code == 400
    assert as_(KIM).get(f"/api/tasks/{key}").json["task"]["assignees"] == [KIM]


def test_someone_handing_over_moves_only_what_they_could_change_in_docket(page, monkeypatch):
    # Handles arrivals and exits, but isn't a Docket admin or on the IT team.
    monkeypatch.setattr(handover, "can_use", lambda: True)
    d = page(RAY).get(f"/api/handover/preview?from={canvas_id(KIM)}").json
    assert d["items"] == [] and "1 open Docket task" in d["docket_note"]


def test_handing_over_works_when_docket_doesnt(page, monkeypatch):
    from docket import bridge
    from insights.store import StoreError

    admin = page("admin@school.org")
    admin.db.put("runbook_duties", "d1", {"title": "Roll over", "month": 8, "day": 1, "owners": [person(KIM)]})

    def down():
        raise StoreError("down")
    monkeypatch.setattr(bridge, "docket", down)
    d = admin.get(f"/api/handover/preview?from={canvas_id(KIM)}").json
    assert [i["key"] for i in d["items"]] == ["duties:d1"] and "couldn't be read" in d["docket_note"]
    r = admin.post("/api/handover/apply", **{"from": person(KIM), "to": person(RAY)}, keys=["duties:d1"])
    assert r.status_code == 200 and len(r.json["done"]) == 1
    off = page("admin@school.org", school=SchoolSettings())
    assert off.get(f"/api/handover/preview?from={canvas_id(KIM)}").json == {"items": [], "docket_note": ""}


# --- School dates and calendar links ------------------------------------------------------------------


def test_docket_has_the_schools_dates(as_, world):   # noqa: F811
    marks = (("Spring break", "break", "2027-03-23", "2027-03-27"), ("Conferences", "event", "2026-10-16", "2026-10-16"))
    me = as_(LEE, school=SchoolSettings(docket_on=True, year_marks=marks)).get("/api/me").json
    assert [d["name"] for d in me["school_dates"]] == ["Conferences", "Spring break"]
    assert me["school_dates"][1] == {"name": "Spring break", "kind": "break", "start": "2027-03-23", "end": "2027-03-27"}


def _calendar(p, **body):
    url = p.post("/api/feed", action="make", **body).json["url"]
    return p.app.test_client().get("/feed/" + url.rsplit("/", 1)[1])


def test_a_calendar_link_has_docket_dates_only_when_chosen(page, as_, store):   # noqa: F811
    soon = (today() + timedelta(days=5)).isoformat()
    as_(KIM).post("/api/tasks", {"title": "Book the hall", "due": soon})
    as_(KIM).post("/api/tasks", {"title": "Done already", "due": soon, "status": "done"})
    as_(LEE).post("/api/tasks", {"title": "Lee's own", "due": soon})
    kim = page(KIM)
    kim.db.put("people", str(canvas_id(KIM)), {"name": "Kim", "email": KIM, "seen_at": today().isoformat() + "T12:00:00Z"})
    choices = kim.get("/api/feed").json
    assert "docket" in [c["key"] for c in choices["choices"]] and "docket" not in choices["parts"]
    assert "Book the hall" not in _calendar(kim).text
    text = _calendar(kim, parts=["school", "docket"]).text
    assert "SUMMARY:Book the hall (TASK-1)" in text and f"DTSTART;VALUE=DATE:{soon.replace('-', '')}" in text
    assert "Done already" not in text and "Lee's own" not in text
    # Taken off Docket, and nothing more comes through the link.
    store.update("people", KIM, {"member": False})
    from docket.school import StaticGroups
    kim.app.extensions["docket"]["groups"] = StaticGroups({})
    assert "Book the hall" not in _calendar(kim, parts=["school", "docket"]).text


def test_students_arent_offered_docket_in_their_calendar(store):   # noqa: F811
    student = Page(make(store, "devon@school.org", staff=False))
    assert "docket" not in [c["key"] for c in student.get("/api/feed").json["choices"]]


# --- Runbook duties as a project ------------------------------------------------------------------------


@pytest.fixture
def duties(page):
    def _with(address):
        p = page(address)
        now = today()
        for i, title, days, who in (("d1", "Order the diplomas", 20, [KIM]), ("d2", "Book the hall", 10, [LEE, KIM]),
                                    ("d3", "Print programs", 30, ["new@school.org"])):
            when = now + timedelta(days=days)
            p.db.put("runbook_duties", i, {"title": title, "month": when.month, "day": min(when.day, 28), "lead_days": 7, "notes": f"About {title}",
                                           "owners": [person(a) for a in who]})
        return p
    return _with


def test_duties_become_a_project_for_their_owners(duties, as_, world, store):   # noqa: F811
    admin = duties("admin@school.org")
    d = admin.get("/api/docket/season").json
    assert {x["id"] for x in d["duties"]} == {"d1", "d2", "d3"} and all(x["task"] is None for x in d["duties"])
    assert [x["due"] for x in d["duties"]] == sorted(x["due"] for x in d["duties"]) and "IT" in [t["name"] for t in d["teams"]]
    as_(KIM).get("/api/me")
    before = len(store.find("notifications", ("to", "==", KIM)))
    ask = {"team": world["it"]["id"], "key": "grad", "name": "Graduation", "duties": ["d1", "d2", "d3"]}
    assert admin.post("/api/docket/season", **{**ask, "duties": []}).status_code == 400
    assert admin.post("/api/docket/season", **{**ask, "duties": ["d1", "nope"]}).status_code == 404
    assert as_("admin@school.org").get("/api/projects/GRAD").status_code == 404         # neither of those left a project behind
    r = admin.post("/api/docket/season", **ask)
    assert r.status_code == 201 and r.json["made"] == 3 and r.json["project"]["href"] == "/docket/p/GRAD"
    assert r.json["not_on_docket"] == ["New"] and r.json["failed"] == []
    tasks = {t["title"]: t for t in as_(LEE).get("/api/projects/GRAD").json["tasks"]}
    assert set(tasks["Book the hall"]["assignees"]) == {LEE, KIM} and tasks["Print programs"]["assignees"] == []
    assert tasks["Order the diplomas"]["due"] == next(x["due"] for x in d["duties"] if x["id"] == "d1")
    assert len(store.find("notifications", ("to", "==", KIM))) == before + 1
    assert all(x["task"] for x in admin.get("/api/docket/season").json["duties"])
    assert admin.post("/api/docket/season", **ask).status_code == 400                   # the short code is taken


def test_a_private_project_lets_its_owners_in(duties, as_, world):   # noqa: F811
    for a in (KIM, RAY):
        as_(a).get("/api/me")
    r = duties("admin@school.org").post("/api/docket/season", team=world["it"]["id"], key="GRAD", name="Graduation", duties=["d1"], private=True)
    assert r.status_code == 201 and as_(KIM).get("/api/projects/GRAD").status_code == 200
    assert as_(RAY).get("/api/projects/GRAD").status_code == 404


def test_you_can_only_use_duties_and_teams_that_are_yours(duties, world):
    lee = duties(LEE)
    assert [x["id"] for x in lee.get("/api/docket/season").json["duties"]] == ["d2"]
    ask = {"key": "GRAD", "name": "Graduation"}
    assert lee.post("/api/docket/season", **ask, team=world["it"]["id"], duties=["d1"]).status_code == 404
    assert lee.post("/api/docket/season", **ask, team=world["ops"]["id"], duties=["d2"]).status_code == 403
    assert lee.c.post("/api/docket/season", json={**ask, "team": world["it"]["id"], "duties": ["d2"]}).status_code == 400   # no token


def test_a_duty_done_this_year_is_offered_for_next(duties):
    admin = duties("admin@school.org")
    with admin.app.app_context():
        now = runbook._today()
        year, start = runbook.year_label(now), runbook.year_start(now)
    was = next(x["due"] for x in admin.get("/api/docket/season").json["duties"] if x["id"] == "d1")
    admin.db.put(runbook.DONE, "x", {"duty_id": "d1", "year": year, "by": "Kim", "at": now.isoformat()})
    d1 = next(x for x in admin.get("/api/docket/season").json["duties"] if x["id"] == "d1")
    assert int(d1["due"][:4]) == int(was[:4]) + 1 and d1["due"] >= start.replace(year=start.year + 1).isoformat()
