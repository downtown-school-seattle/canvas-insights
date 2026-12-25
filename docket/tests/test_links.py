"""Add to Docket: tasks made from something in Insights, and Docket on Home."""

import inspect

import pytest

from docket import links
from docket.dates import today
from insights import catalog, course_setup, handover, rollover, runbook

from .test_api import ADMIN, SAME, as_, canvas_id, make, store, world  # noqa: F401  (pytest fixtures)
from datetime import timedelta

EVERY = ["runbook:d1", "rollover:2027-28", "course_setup:2026-27", "handover:9", "catalog:"]


class Page:
    """Insights' own pages talking to /api/docket."""

    def __init__(self, client):
        self.c, self.app = client.c, client.application

    def get(self, path):
        return self.c.get("/api/docket" + path)

    def add(self, **data):
        return self.c.post("/api/docket/add", json=data, headers=SAME)


@pytest.fixture
def fill(store, world):   # noqa: F811
    """Someone's pages, with a duty of Lee's in the runbook and a colleague handing over."""
    def _fill(address, **kw):
        client = make(store, address, **kw)
        db = client.application.extensions["request_store"]
        db.put("runbook_duties", "d1", {"title": "Roll over courses", "month": 8, "day": 20, "lead_days": 7, "notes": "Ask the dean",
                                        "owners": [{"id": canvas_id("lee@school.org"), "name": "Lee"}], "link": "/rollover"})
        db.put("people", str(canvas_id("lee@school.org")), {"name": "Lee", "email": "lee@school.org", "student": False})
        db.put("people", "9", {"name": "Riley Advisor", "email": "riley@school.org", "student": False})
        db.put("people", "1003", {"name": "Devon Dogwood", "email": "devon@school.org", "student": True})
        return Page(client)
    return _fill


def test_a_duty_becomes_a_task_with_steps_and_shows_where_it_is(fill, as_):   # noqa: F811
    admin = fill("admin@school.org")
    s = admin.get("/item?ref=runbook:d1").json
    assert s["title"] == "Roll over courses" and s["due"].endswith("-08-20") and s["likely"] == ["lee@school.org"]
    assert s["note"] == "Ask the dean" and {"key": "SYS", "name": "Systems", "open": True} in s["places"]
    r = admin.add(ref="runbook:d1", project="SYS", title=s["title"], due=s["due"], steps="Make a list\n\n  Copy the content \n",
                  **{"for": "lee@school.org"})
    assert r.status_code == 201, r.json
    key = r.json["task"]["key"]
    lee = as_("lee@school.org").get(f"/api/tasks/{key}").json
    assert lee["task"]["source"] == {"label": "School-year runbook", "href": "/runbook"}
    assert [x["title"] for x in lee["subtasks"]] == ["Make a list", "Copy the content"] and lee["task"]["assignees"] == ["lee@school.org"]
    with admin.app.app_context():
        year = runbook.year_label(runbook._today())
    [seen] = fill("lee@school.org").get("/from/runbook").json["made"][f"d1@{year}"]   # subtasks aren't counted
    assert seen["key"] == key and seen["status_label"] == "To do" and seen["href"] == f"/docket/t/{key}"
    # Finishing the task changes nothing in the runbook.
    as_("lee@school.org").patch(f"/api/tasks/{key}", {"status": "done"})
    assert admin.app.extensions["request_store"].all(runbook.DONE) == []


def test_only_what_you_can_see_in_insights_can_be_added(fill):
    lee, kim, student = fill("lee@school.org"), fill("kim@school.org"), fill("devon@school.org", staff=False)
    assert lee.get("/item?ref=runbook:d1").status_code == 200          # Lee's own duty
    for ref in EVERY[1:]:
        assert lee.get(f"/item?ref={ref}").status_code == 404, ref       # the rest is for admins and the people named
    for ref in EVERY + ["runbook:nope", "support:1", "students:1003", "", "runbook"]:
        assert kim.get(f"/item?ref={ref}").status_code == 404, ref
        assert kim.add(ref=ref, title="x").status_code == 404, ref
        assert student.get(f"/item?ref={ref}").status_code == 403, ref
        assert student.add(ref=ref, title="x").status_code == 403, ref
    admin = fill("admin@school.org")
    for ref in EVERY:
        assert admin.get(f"/item?ref={ref}").status_code == 200, ref
    assert admin.get("/item?ref=handover:1003").status_code == 404       # a student isn't handing anything over
    assert admin.get("/item?ref=rollover:../2027").status_code == 404


def test_handing_over_starts_private_and_names_nobody(fill, as_):   # noqa: F811
    admin = fill("admin@school.org")
    s = admin.get("/item?ref=handover:9").json
    assert s["private"] and "Riley" not in str(s)
    r = admin.add(ref="handover:9", title=s["title"])                    # where nothing is chosen, on its own
    assert r.json["task"]["key"].startswith("TASK-")
    assert fill("lee@school.org").get("/from/handover").json["made"] == {}   # and nobody else learns of it
    assert "9" in admin.get("/from/handover").json["made"]
    # Put in a project everyone can read, it still doesn't say who.
    key = admin.add(ref="handover:9", title=s["title"], project="SYS").json["task"]["key"]
    assert as_("lee@school.org").get(f"/api/tasks/{key}").json["task"]["source"] == {"label": "Hand over work", "href": "/handover"}


def test_the_page_cant_say_where_a_task_is_from(fill, as_):   # noqa: F811
    admin = fill("admin@school.org")
    r = admin.add(ref="catalog:", title="x", project="SYS", source={"href": "https://evil.example"}, href="https://evil.example")
    source = as_("lee@school.org").get(f"/api/tasks/{r.json['task']['key']}").json["task"]["source"]
    assert source == {"label": "Course catalog", "href": "/catalog"}


def test_dockets_own_rules_still_hold(fill):
    lee = fill("lee@school.org")
    assert [p["key"] for p in lee.get("/item?ref=runbook:d1").json["places"]] == ["TASK", "SYS"]   # not Ops' private project
    assert lee.add(ref="runbook:d1", title="x", project="GYM").status_code == 404
    assert lee.get("/people?project=GYM").status_code == 404
    assert lee.add(ref="runbook:d1", title="").status_code == 400
    assert lee.add(ref="runbook:d1", title="x", steps="a\n" * 31).status_code == 400
    assert lee.add(ref="runbook:d1", title="x", **{"for": "someone@elsewhere.com"}).status_code == 400
    assert lee.c.post("/api/docket/add", json={"ref": "runbook:d1", "title": "x"}).status_code == 400   # no token
    assert lee.get("/from/support").status_code == 404
    assert lee.get("/from/runbook").json["made"] == {}                  # none of those made anything


def test_home_shows_what_is_due_this_week(fill, as_):   # noqa: F811
    kim, now = as_("kim@school.org"), today()
    for title, days in (("Late", -2), ("Soon", 3), ("Later", 20)):
        kim.post("/api/tasks", {"title": title, "due": (now + timedelta(days=days)).isoformat()})
    kim.post("/api/tasks", {"title": "Someday"})
    d = fill("kim@school.org").get("/week").json
    mine = [t["title"] for t in d["tasks"]]
    assert "Late" in mine and "Soon" in mine and "Later" not in mine and "Someday" not in mine
    assert d["soon"] == len(mine) and d["open"] >= 4


def test_off_means_off(fill):
    from insights.config import SchoolSettings

    off = fill("lee@school.org", school=SchoolSettings())
    assert off.get("/week").status_code == 404 and off.get("/item?ref=runbook:d1").status_code == 404


def test_nothing_about_students_can_become_a_task_yet():
    """Adding a source that's about a student is a decision (see links.py), not a slip."""
    assert set(links.SOURCES) == {"runbook", "rollover", "course_setup", "handover", "catalog"}
    # The checks these lean on are Insights' own.
    for part, name in ((runbook, "editor"), (rollover, "can_manage"), (course_setup, "can_manage"), (handover, "can_use"), (catalog, "can_edit")):
        assert callable(inspect.unwrap(getattr(part, name)))
