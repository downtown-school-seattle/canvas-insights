"""Importing a Jira export: reading Jira's CSV, then making tasks through the API with
the usual walls. Nobody is notified by an import."""

import csv
import io

import pytest

from docket import jira
from docket.model import MAX_IMPORT, Invalid

from docket.tests.test_api import SAME, as_, make, store, world  # noqa: F401  (pytest fixtures)

HEADER = ["Summary", "Issue key", "Issue id", "Issue Type", "Status", "Project key", "Project name", "Priority",
          "Assignee", "Reporter", "Created", "Resolved", "Due date", "Labels", "Labels", "Description", "Parent",
          "Status Category", "Sprint", "Comment", "Comment", "Attachment"]


def row(**kw):
    values = {h: "" for h in HEADER}
    labels = kw.pop("labels", [])
    comments = kw.pop("comments", [])
    values.update({"Project key": "HELP", "Project name": "Help desk", **kw})
    out = []
    seen = {"Labels": 0, "Comment": 0}
    for h in HEADER:
        if h in seen:
            pool = labels if h == "Labels" else comments
            out.append(pool[seen[h]] if seen[h] < len(pool) else "")
            seen[h] += 1
        else:
            out.append(values[h])
    return out


def export(*rows):
    f = io.StringIO()
    w = csv.writer(f)
    w.writerow(HEADER)
    for r in rows:
        w.writerow(r)
    return "\ufeff" + f.getvalue()  # Jira starts its files with a byte-order mark


SAMPLE = export(
    row(**{"Summary": "Wifi upgrade", "Issue key": "HELP-1", "Issue id": "10001", "Issue Type": "Epic", "Status": "In Progress"}),
    row(**{"Summary": "Replace access points", "Issue key": "HELP-2", "Issue id": "10002", "Issue Type": "Story",
           "Status": "In Review", "Status Category": "In Progress", "Priority": "Highest", "Assignee": "Kim Park",
           "Created": "02/Dec/26 9:15 AM", "Due date": "18/Dec/26", "Parent": "10001",
           "Description": "h2. Plan\n* order *six* units\n* see [the quote|https://vendor.example/q]\n{code}ssid=staff{code}",
           "Sprint": "Sprint 4", "Attachment": "02/Dec/26 9:20 AM;557058:abc;floor.png;https://jira.example/secure/attachment/1/floor.png"},
        labels=["network", "Winter_2026"], comments=["03/Dec/26 1:00 PM;557058:abc;Ordered. [~accountid:557058:abc] please check."]),
    row(**{"Summary": "Mount the new units", "Issue key": "HELP-3", "Issue id": "10003", "Issue Type": "Sub-task",
           "Status": "To Do", "Assignee": "Somebody Else", "Parent": "10002", "Created": "2026-12-03 10:00"}),
    row(**{"Summary": "Printer jams in room 12", "Issue key": "HELP-4", "Issue id": "10004", "Issue Type": "Task",
           "Status": "Done", "Status Category": "Done", "Priority": "Low", "Created": "20/Nov/26 8:00 AM",
           "Resolved": "21/Nov/26 3:30 PM", "Sprint": "Sprint 3", "Due date": "not a date"}),
)


# --- Reading the export ----------------------------------------------------------------------

def test_reads_jiras_repeated_columns_dates_and_parents():
    e = jira.read(SAMPLE)
    assert [i.key for i in e.issues] == ["HELP-1", "HELP-2", "HELP-3", "HELP-4"]
    assert (e.project_key, e.project_name, e.bad_dates) == ("HELP", "Help desk", 1)
    story = e.issues[1]
    assert story.labels == ["network", "Winter_2026"] and story.due == "2026-12-18"
    assert story.created.isoformat().startswith("2026-12-02T09:15") and story.parent == "10001"
    assert story.comments[0][1].startswith("Ordered.") and story.attachments == [
        ("floor.png", "https://jira.example/secure/attachment/1/floor.png")]
    assert jira.status_of(story) == "doing" and jira.priority_of(story) == "high"
    assert jira.status_of(e.issues[3]) == "done" and jira.priority_of(e.issues[3]) == "low"
    assert jira.label_of("Winter_2026") == "winter_2026" and jira.label_of("???") is None


def test_jira_markup_becomes_a_safe_document():
    doc = jira.markup_doc("h2. Plan\n* order *six* units\n* see [the quote|https://vendor.example/q]\n{code}ssid=staff{code}\n"
                          "[click|javascript:alert(1)] and _soon_")
    kinds = [b["type"] for b in doc["content"]]
    assert kinds == ["heading", "bulletList", "codeBlock", "paragraph"]
    items = doc["content"][1]["content"]
    assert {"type": "text", "text": "six", "marks": [{"type": "bold"}]} in items[0]["content"][0]["content"]
    link = items[1]["content"][0]["content"][1]
    assert link["marks"] == [{"type": "link", "attrs": {"href": "https://vendor.example/q"}}]
    last = doc["content"][3]["content"]
    assert not any(m.get("type") == "link" for n in last for m in n.get("marks", []))  # javascript: stays text
    assert jira.markup_doc("") is None


@pytest.mark.parametrize("raw, problem", [
    ("", "empty"), ("name,email\nKim,kim@school.org\n", "doesn't look like a Jira export"),
    (",".join(HEADER) + "\n", "no issues"),
])
def test_refuses_what_isnt_a_jira_export(raw, problem):
    with pytest.raises(Invalid, match=problem):
        jira.read(raw)


def test_refuses_huge_exports():
    big = export(*[row(**{"Summary": f"Issue {n}", "Issue key": f"HELP-{n}"}) for n in range(MAX_IMPORT + 1)])
    with pytest.raises(Invalid, match="up to"):
        jira.read(big)


# --- Previewing and importing ----------------------------------------------------------------

def test_preview_writes_nothing_and_suggests_people(as_, world):
    lee = as_("lee@school.org")
    lee.patch("/api/me", {"name": "Lee Wong"})
    kim = as_("kim@school.org")
    kim.patch("/api/me", {"name": "Kim Park"})
    before = len(lee.application.extensions["docket"]["store"].find("tasks"))
    r = lee.post("/api/import/jira/preview", {"csv": SAMPLE, "new": {"team_id": world["it"]["id"]}})
    assert r.status_code == 200, r.json
    p = r.json
    assert p["issues"] == 4 and p["epics"] == ["Wifi upgrade"] and p["sprints"] == ["Sprint 4", "Sprint 3"]
    assert p["subtasks"] == 1 and p["comments"] == 1 and p["suggested"] == {"key": "HELP", "name": "Help desk"}
    assert {x["name"]: x["match"] for x in p["people"]} == {"Kim Park": "kim@school.org", "Somebody Else": None}
    assert "kim@school.org" in p["candidates"] and "rosa@northbuild.com" not in p["candidates"]
    assert len(lee.application.extensions["docket"]["store"].find("tasks")) == before


def test_import_into_a_new_project(as_, world):
    lee = as_("lee@school.org")
    r = lee.post("/api/import/jira", {"csv": SAMPLE, "new": {"team_id": world["it"]["id"], "key": "HELP", "name": "Help desk"},
                                      "people": {"Kim Park": "kim@school.org", "Somebody Else": None}, "sections": "epic"})
    assert r.status_code == 200, r.json
    assert r.json == {"project": "HELP", "created": 3, "subtasks": 1, "skipped": 0, "sections": 1}
    data = lee.get("/api/projects/HELP").json
    assert [s["name"] for s in data["project"]["sections"]] == ["Wifi upgrade"]
    tasks = {t["title"]: t for t in data["tasks"]}
    assert "Wifi upgrade" not in tasks  # the epic became the section
    story = lee.get("/api/tasks/" + tasks["Replace access points"]["key"]).json
    assert story["task"]["status"] == "doing" and story["task"]["priority"] == "high"
    assert story["task"]["assignees"] == ["kim@school.org"] and story["task"]["due"] == "2026-12-18"
    assert story["task"]["labels"] == ["network", "winter_2026"]
    assert story["task"]["section_id"] == data["project"]["sections"][0]["id"]
    assert story["task"]["description_doc"]["content"][0]["type"] == "heading"
    assert story["task"]["links"][0]["title"] == "floor.png"
    assert story["comments"][0]["body"].startswith("From Jira, 3 Dec 2026: Ordered. @someone in Jira")
    assert [s["title"] for s in story["subtasks"]] == ["Mount the new units"]
    sub = lee.get("/api/tasks/" + story["subtasks"][0]["key"]).json["task"]
    assert sub["assignees"] == [] and sub["section_id"] == story["task"]["section_id"]
    key = next(t["key"] for t in lee.application.extensions["docket"]["store"].find("tasks") if t.get("jira_key") == "HELP-4")
    done = lee.get("/api/tasks/" + key).json["task"]  # finished long ago, so the list hides it
    assert done["status"] == "done" and done["due"] is None
    # Nobody hears about hundreds of imported tasks.
    assert not [i for i in as_("kim@school.org").get("/api/inbox").json["items"] if i["task_key"].startswith("HELP")]


def test_importing_again_skips_what_came_before_and_sprints_make_sections(as_, world):
    lee = as_("lee@school.org")
    first = lee.post("/api/import/jira", {"csv": SAMPLE, "project": "SYS", "sections": "sprint"}).json
    assert first["created"] == 4 and first["sections"] == 2  # with sprints, the epic is a task too
    names = [s["name"] for s in lee.get("/api/projects/SYS").json["project"]["sections"]]
    assert names == ["Sprint 4", "Sprint 3"]
    again = lee.post("/api/import/jira", {"csv": SAMPLE, "project": "SYS", "sections": "sprint"}).json
    assert again["created"] == 0 and again["skipped"] == 4
    preview = lee.post("/api/import/jira/preview", {"csv": SAMPLE, "project": "SYS"}).json
    assert preview["already_here"] == 4


def test_import_walls(as_, world):
    rosa = as_("rosa@northbuild.com")
    assert rosa.post("/api/import/jira/preview", {"csv": SAMPLE, "project": "GYM"}).status_code == 403
    assert rosa.post("/api/import/jira", {"csv": SAMPLE, "project": "SYS"}).status_code == 403
    ray = as_("ray@school.org")  # not in IT
    assert ray.post("/api/import/jira", {"csv": SAMPLE, "project": "SYS"}).status_code in (403, 404)
    lee = as_("lee@school.org")
    r = lee.post("/api/import/jira", {"csv": SAMPLE, "project": "SYS", "people": {"Kim Park": "rosa@northbuild.com"}})
    assert r.status_code == 400 and "can't be given tasks" in r.json["error"]
    assert lee.post("/api/import/jira", {"csv": "nope", "project": "SYS"}).status_code == 400
    assert lee.post("/api/import/jira", {"csv": SAMPLE}).status_code == 400


def test_request_size_limits_follow_the_address(store, world):
    lee = make(store, "lee@school.org")
    big = "x" * (3 * 1024 * 1024)
    assert lee.post("/api/tasks", {"project": "SYS", "title": big}).status_code == 413  # 2 MB for ordinary changes
    r = lee.post("/api/import/jira/preview", {"csv": export(row(**{"Summary": "A", "Issue key": "HELP-1",
                                                                     "Description": "y" * (3 * 1024 * 1024)})), "project": "SYS"})
    assert r.status_code == 200  # exports can be bigger
