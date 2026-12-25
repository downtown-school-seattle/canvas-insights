"""Project templates: the built-in ones check out, their dates land where a school
expects, and starting one makes a whole project (or adds to one) behind the
usual walls, telling each person once."""

import json
import re
from datetime import date

import pytest

from docket import project_templates as pt
from docket.model import Invalid

from docket.tests.test_api import SAME, as_, make, store, world  # noqa: F401  (pytest fixtures)


# --- The library -------------------------------------------------------------------------------

def test_every_built_in_template_checks_out():
    found = pt.built_in()
    assert {"safety-drills", "blackbaud-rollover", "vendor-management", "device-lifecycle", "network-lifecycle",
            "accounts-rollover", "staff-onboarding", "staff-departure"} <= set(found)
    for t in found.values():
        assert t["built_in"] and t["roles"] and t["sections"] and t["summary"]
        assert all(x["role"] for x in t["tasks"]), f"{t['name']}: every task has a role"


def test_built_in_templates_name_no_one_and_hold_no_secrets():
    """The repository is public: templates use roles, never people, addresses or codes."""
    for path in pt.LIBRARY.glob("*.json"):
        raw = path.read_text(encoding="utf-8")
        assert not re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", raw), f"{path.name} has an email address"
        assert not re.search(r"\d{5,}", raw), f"{path.name} has a long number (an account or code?)"
        assert not re.search(r"https?://", raw), f"{path.name} links somewhere"
        json.loads(raw)


@pytest.mark.parametrize("change, problem", [
    ({"name": ""}, "needs a name"),
    ({"dates": "weekly"}, "school_year or from_start"),
    ({"tasks": []}, "between 1 and"),
    ({"tasks": [{"title": "A", "due": "13-01"}]}, "month and day"),
    ({"tasks": [{"title": "A", "role": "nobody"}]}, "no role nobody"),
    ({"tasks": [{"title": "A", "section": "Elsewhere"}]}, "no section"),
    ({"tasks": [{"title": "A", "repeat": "monthly"}]}, "needs a date"),
    ({"tasks": [{"title": "A", "labels": ["Not OK!"]}]}, "lowercase labels"),
    ({"tasks": [{"id": "a", "title": "A", "waits_on": ["b"]}, {"id": "b", "title": "B", "waits_on": ["a"]}]}, "loop"),
    ({"tasks": [{"id": "a", "title": "A", "waits_on": ["zzz"]}]}, "isn't another task"),
    ({"dates": "from_start", "tasks": [{"title": "A", "due": "09-01"}]}, "days from the start"),
])
def test_check_refuses_broken_templates(change, problem):
    base = {"name": "Test", "roles": [{"id": "r", "name": "Someone"}], "sections": ["One"],
            "tasks": [{"title": "A", "due": "09-01"}]}
    with pytest.raises(Invalid, match=problem):
        pt.check({**base, **change})


def test_school_year_dates_land_in_the_right_year_and_never_on_a_weekend():
    t = pt.check({"name": "T", "cycle_start": 7, "tasks": [{"title": "A"}]})
    assert pt.place(t, "09-14", 2027, None) == "2027-09-14"      # a Tuesday, in the year chosen
    assert pt.place(t, "01-12", 2027, None) == "2028-01-12"      # before July: the next calendar year
    assert pt.place(t, "08-14", 2027, None) == "2027-08-13"      # Saturday moves to Friday
    assert pt.place(t, "08-15", 2027, None) == "2027-08-13"      # so does Sunday
    assert pt.place(t, "02-29", 2026, None) == "2027-02-26"      # no 29th: the 28th, a Sunday, so the Friday
    assert pt.place(t, "02-29", 2027, None) == "2028-02-29"      # a leap year keeps it
    assert pt.place(t, None, 2027, None) is None
    assert [y["label"] for y in pt.years_for(t, date(2026, 12, 24))] == ["2026-27", "2027-28", "2028-29"]
    assert pt.years_for(t, date(2027, 7, 1))[0]["label"] == "2027-28"


def test_the_suggested_year_is_one_mostly_still_ahead():
    drills = pt.built_in()["safety-drills"]          # August to June
    assert pt.suggested_year(drills, date(2026, 7, 20)) == 2026
    assert pt.suggested_year(drills, date(2026, 12, 24)) == 2027  # this year's is half over
    rollover = pt.built_in()["blackbaud-rollover"]   # February to August, labelled with the year rolled into
    assert pt.suggested_year(rollover, date(2027, 1, 10)) == 2027
    assert pt.place(rollover, "08-10", 2027, None) == "2027-08-10"
    assert pt.suggested_year(pt.built_in()["staff-onboarding"], date(2026, 12, 24)) is None


def test_dates_from_a_start_date_count_days_and_skip_weekends():
    t = pt.built_in()["staff-onboarding"]
    first_day = date(2027, 8, 16)  # a Monday
    assert pt.place(t, 0, None, first_day) == "2027-08-16"
    assert pt.place(t, -21, None, first_day) == "2027-07-26"
    assert pt.place(t, -2, None, first_day) == "2027-08-13"     # Saturday the 14th: the Friday
    assert pt.place(t, 30, None, first_day) == "2027-09-15"


# --- Previewing and starting ----------------------------------------------------------------------

def test_the_list_and_a_preview_write_nothing(as_, world):
    lee = as_("lee@school.org")
    listed = lee.get("/api/templates").json["templates"]
    drills = next(t for t in listed if t["id"] == "safety-drills")
    assert drills["built_in"] and not drills["can_delete"] and drills["tasks"] == 25 and "Safety lead" in drills["roles"]
    store = lee.application.extensions["docket"]["store"]
    before = len(store.find("tasks"))
    r = lee.post("/api/templates/preview", {"template": "safety-drills", "year": 2027, "new": {"team_id": world["it"]["id"]}})
    assert r.status_code == 200, r.json
    p = r.json
    assert p["template"]["name"] == "Safety drills and emergency readiness" and p["counts"]["tasks"] == 25
    assert [y["year"] for y in p["years"]][:2] == [2026, 2027]
    sep = next(x for x in p["tasks"] if x["id"] == "d-sep-evac")
    assert sep["due"] == "2027-09-14" and sep["checklist"] > 0 and not sep["already_here"]
    assert next(x for x in p["tasks"] if x["id"] == "d-jan-lockdown")["due"] == "2028-01-12"
    assert any(m["name"].startswith("Great ShakeOut") and m["date"] == "2027-10-15" for m in p["milestones"])
    assert "kim@school.org" in p["candidates"] and "rosa@northbuild.com" not in p["candidates"]
    undated = lee.post("/api/templates/preview", {"template": "safety-drills", "project": "SYS"}).json
    assert all(x["due"] is None for x in undated["tasks"])
    assert len(store.find("tasks")) == before


def test_starting_a_template_makes_a_whole_project(as_, world):
    lee = as_("lee@school.org")
    r = lee.post("/api/templates/start", {
        "template": "safety-drills", "year": 2027,
        "new": {"team_id": world["it"]["id"], "key": "SAFE", "name": "Safety 2027-28"},
        "people": {"safety": "kim@school.org", "tech": "lee@school.org", "head": None}})
    assert r.status_code == 201, r.json
    assert r.json == {"project": "SAFE", "created": 25, "subtasks": 0, "skipped": 0, "notified": 1}
    data = lee.get("/api/projects/SAFE").json
    assert [s["name"] for s in data["project"]["sections"]] == [
        "Before school starts", "Drills", "Plans and training", "End of year"]
    store = lee.application.extensions["docket"]["store"]
    tasks = {t["template_task"].split("/")[1]: t for t in store.find("tasks") if t.get("template_task")}
    sep = tasks["d-sep-evac"]
    assert sep["due"] == "2027-09-14" and sep["assignees"] == ["kim@school.org"] and sep["checklist"][0]["done"] is False
    assert set(sep["waits_on"]) == {tasks["calendar"]["id"], tasks["training"]["id"]}
    assert tasks["notify"]["assignees"] == ["lee@school.org"] and tasks["eop"]["assignees"] == ["kim@school.org"]
    assert tasks["aed"]["repeat"] == "monthly"
    sections = {s["id"]: s["name"] for s in data["project"]["sections"]}
    assert sections[sep["section_id"]] == "Drills"
    assert any(m["name"].startswith("Great ShakeOut") and m["date"] == "2027-10-15" for m in data["milestones"])
    # Kim hears once, not once for each of her tasks; Lee gave himself his.
    kim_heard = [i for i in as_("kim@school.org").get("/api/inbox").json["items"] if i["task_key"].startswith("SAFE")]
    assert len(kim_heard) == 1 and "gave you" in kim_heard[0]["text"]
    # Starting it again in the same project adds nothing.
    again = lee.post("/api/templates/start", {"template": "safety-drills", "year": 2027, "project": "SAFE"}).json
    assert again["created"] == 0 and again["skipped"] == 25
    assert lee.post("/api/templates/preview", {"template": "safety-drills", "year": 2027,
                                               "project": "SAFE"}).json["counts"]["already_here"] == 25
    assert len(lee.get("/api/projects/SAFE").json["project"]["sections"]) == 4
    assert len([m for m in store.find("milestones") if m["name"].startswith("Great ShakeOut")]) == 1


def test_adding_to_a_project_already_going_and_leaving_tasks_out(as_, world):
    lee = as_("lee@school.org")
    r = lee.post("/api/templates/start", {"template": "staff-onboarding", "start": "2027-08-16", "project": "SYS",
                                          "skip": ["space", "keys"]})
    assert r.status_code == 201, r.json
    assert r.json["created"] == 10 and r.json["notified"] == 0
    titles = [t["title"] for t in lee.get("/api/projects/SYS").json["tasks"]]
    assert "Install firewall" in titles and "Create their accounts" in titles and "Get their workspace ready" not in titles
    store = lee.application.extensions["docket"]["store"]
    accounts = next(t for t in store.find("tasks") if t.get("template_task") == "staff-onboarding/accounts")
    assert accounts["due"] == "2027-08-09" and accounts["assignees"] == []
    # A template that runs from a date needs that date.
    r = lee.post("/api/templates/start", {"template": "staff-departure", "project": "SYS"})
    assert r.status_code == 400 and "last day" in r.json["error"]


def test_template_walls(as_, world):
    rosa = as_("rosa@northbuild.com")
    assert rosa.get("/api/templates").status_code == 403  # from outside school
    assert rosa.post("/api/templates/preview", {"template": "safety-drills", "project": "GYM"}).status_code == 403
    ray = as_("ray@school.org")  # not in IT
    assert ray.post("/api/templates/start", {"template": "safety-drills", "year": 2027,
                                             "project": "SYS"}).status_code in (403, 404)
    assert ray.post("/api/templates/start", {"template": "safety-drills", "year": 2027,
                                             "new": {"team_id": world["it"]["id"]}}).status_code == 403
    lee = as_("lee@school.org")
    r = lee.post("/api/templates/start", {"template": "safety-drills", "year": 2027, "project": "SYS",
                                          "people": {"safety": "rosa@northbuild.com"}})
    assert r.status_code == 400 and "can't be given tasks" in r.json["error"]
    assert lee.post("/api/templates/start", {"template": "nope", "year": 2027, "project": "SYS"}).status_code == 404
    assert lee.post("/api/templates/start", {"template": "safety-drills", "project": "SYS"}).status_code == 400
    assert lee.post("/api/templates/start", {"template": "safety-drills", "year": 2027}).status_code == 400
    assert lee.delete("/api/templates/safety-drills").status_code == 404  # built in: nothing to delete


# --- The school's own templates ----------------------------------------------------------------------

def test_saving_a_project_as_the_schools_own_template(as_, world):
    lee = as_("lee@school.org")
    lee.post("/api/tasks", {"project": "SYS", "title": "Check the backups", "assignees": ["kim@school.org"],
                            "due": "2026-12-14"})
    store = lee.application.extensions["docket"]["store"]
    backups = next(t for t in store.find("tasks") if t["title"] == "Check the backups")
    store.update("tasks", backups["id"], {"checklist": [{"text": "Mail server", "done": True}, {"text": "Files", "done": False}]})
    kim = as_("kim@school.org")
    assert kim.post("/api/projects/SYS/template", {"name": "Systems year"}).status_code == 403  # leads only
    assert lee.post("/api/projects/SYS/template", {"name": ""}).status_code == 400
    r = lee.post("/api/projects/SYS/template", {"name": "Systems year", "summary": "Our version"})
    assert r.status_code == 201, r.json
    tid = r.json["id"]
    ours = next(t for t in lee.get("/api/templates").json["templates"] if t["id"] == tid)
    assert not ours["built_in"] and ours["can_delete"] and ours["tasks"] == 3
    # Everyone on staff sees it; the person on it comes back as a role matched to them.
    assert any(t["id"] == tid for t in as_("ray@school.org").get("/api/templates").json["templates"])
    p = lee.post("/api/templates/preview", {"template": tid, "year": 2026, "new": {"team_id": world["it"]["id"]}}).json
    assert [(r["name"], r["hint"], r["match"]) for r in p["roles"]] == [("Kim", "kim@school.org", "kim@school.org")]
    backups = next(x for x in p["tasks"] if x["title"] == "Check the backups")
    assert backups["due"] == "2026-12-14" and backups["checklist"] == 2
    # Only whoever saved it, or an admin, deletes it.
    assert as_("ray@school.org").delete(f"/api/templates/{tid}").status_code == 403
    assert lee.delete(f"/api/templates/{tid}").status_code == 200
    assert not any(t["id"] == tid for t in lee.get("/api/templates").json["templates"])
