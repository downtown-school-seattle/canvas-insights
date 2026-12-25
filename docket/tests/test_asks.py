"""Requests to a team, and approvals (docket/asks.py), through the API the way the
React app uses them. The person who asks and the approver may not be able to open
the project; they must see only the few fields Requests shows, nothing else."""

import pytest

from docket.tests.test_api import as_, store, world  # noqa: F401  (fixtures)


@pytest.fixture(autouse=True)
def leads(as_, world):
    """Lee leads IT and Ray leads Ops (both are members through the teams' groups)."""
    admin = as_("admin@school.org")
    for team, who in (("it", "lee@school.org"), ("ops", "ray@school.org")):
        assert admin.post(f"/api/teams/{world[team]['id']}/members", {"email": who, "lead": True}).status_code == 200
    # Only IT can open Systems, so Ray (Ops) can't.
    assert as_("lee@school.org").patch("/api/projects/SYS", {"visibility": "private"}).status_code == 200


def forms(lead, team_id, *rows):
    r = lead.put(f"/api/teams/{team_id}/forms", {"forms": list(rows)})
    assert r.status_code == 200, r.json
    return r.json["forms"]


def test_anyone_on_staff_asks_a_team_and_follows_it_without_seeing_the_project(as_, world):
    lee, kim = as_("lee@school.org"), as_("kim@school.org")
    it = world["it"]["id"]
    [form] = forms(lee, it, {"name": "Tech help", "intro": "Say which room.", "project": "SYS"})
    ray = as_("ray@school.org")  # Ops, not IT: can't open SYS
    assert ray.get("/api/projects/SYS").status_code in (403, 404)
    page = ray.get("/api/requests").json
    assert [f["name"] for f in page["forms"]] == ["Tech help"] and "approver" not in page["forms"][0]
    r = ray.post("/api/requests", {"team": it, "form": form["id"], "title": "Projector in 204 flickers",
                                   "details": "Since Monday.", "needed_by": "2026-12-18"})
    assert r.status_code == 201, r.json
    made = r.json["request"]
    assert made["status"] == "todo" and made["team"] == "IT" and made["due"] == "2026-12-18"
    assert set(made) == {"key", "title", "form", "team", "status", "status_label", "people", "due", "asked", "done_at",
                         "approval"}
    key = made["key"]
    assert key.startswith("SYS-")
    # The team sees a real task, labelled, with who asked; the asker still can't open it.
    t = lee.get(f"/api/tasks/{key}").json["task"]
    assert t["requested_by"] == "ray@school.org" and "request" in t["labels"] and "Since Monday." in t["description"]
    assert ray.get(f"/api/tasks/{key}").status_code in (403, 404)
    assert any(n["kind"] == "request" for n in lee.get("/api/inbox").json["items"])
    # When the team takes it on, the asker hears and sees who has it.
    assert lee.patch(f"/api/tasks/{key}", {"status": "doing", "assignees": ["kim@school.org"]}).status_code == 200
    mine = ray.get("/api/requests").json["mine"]
    assert mine[0]["status_label"] == "In progress" and len(mine[0]["people"]) == 1
    notes = ray.get("/api/inbox").json["items"]
    assert notes and notes[0]["kind"] == "request" and "In progress".lower() in notes[0]["text"]
    assert "Since Monday." not in str(ray.get("/api/requests").json)
    assert kim.get("/api/requests").json["mine"] == []


def test_only_leads_set_forms_and_forms_send_to_the_teams_own_projects(as_, world):
    it, ops = world["it"]["id"], world["ops"]["id"]
    kim = as_("kim@school.org")  # in IT through its group, not a lead
    assert kim.put(f"/api/teams/{it}/forms", {"forms": [{"name": "X", "project": "SYS"}]}).status_code == 403
    lee = as_("lee@school.org")
    assert lee.put(f"/api/teams/{it}/forms", {"forms": [{"name": "X", "project": "GYM"}]}).status_code == 400
    assert lee.put(f"/api/teams/{it}/forms", {"forms": [{"name": "X", "project": "SYS",
                                                         "approver": "someone@gmail.com"}]}).status_code == 400
    assert lee.put(f"/api/teams/{ops}/forms", {"forms": []}).status_code == 403  # not Lee's team
    kept = forms(lee, it, {"name": "Tech help", "project": "SYS"})
    again = forms(lee, it, {"id": kept[0]["id"], "name": "Tech help!", "project": "SYS"}, {"name": "New", "project": "SYS"})
    assert again[0]["id"] == kept[0]["id"] and again[1]["id"] != kept[0]["id"]
    # A made-up form can't be used to drop a task into any project.
    assert as_("ray@school.org").post("/api/requests", {"team": it, "form": "nope", "title": "Hi"}).status_code == 404


def test_approvals_hold_a_task_until_the_approver_says_yes(as_, world):
    lee, ray = as_("lee@school.org"), as_("ray@school.org")
    r = lee.put("/api/tasks/SYS-2/approval", {"to": "ray@school.org", "note": "Costs $900."})
    assert r.status_code == 200 and r.json["task"]["approval"]["state"] == "waiting"
    assert lee.patch("/api/tasks/SYS-2", {"status": "done"}).status_code == 400
    # Ray can't open SYS, but sees what he's asked to approve, and only that.
    assert ray.get("/api/tasks/SYS-2").status_code in (403, 404)
    [row] = ray.get("/api/requests").json["to_approve"]
    assert row["key"] == "SYS-2" and row["note"] == "Costs $900." and row["project"] == "Systems"
    assert "Renew" not in str(ray.get("/api/requests").json)  # nothing else from the project
    assert any(n["kind"] == "approval" for n in ray.get("/api/inbox").json["items"])
    # Only the approver decides, and sending back needs a reason.
    assert as_("kim@school.org").post("/api/approvals/SYS-2", {"approve": True}).status_code == 404
    assert ray.post("/api/approvals/SYS-2", {"approve": False}).status_code == 400
    assert ray.post("/api/approvals/SYS-2", {"approve": False, "reply": "Get a second quote."}).status_code == 200
    t = lee.get("/api/tasks/SYS-2").json["task"]
    assert t["approval"]["state"] == "sent_back" and t["approval"]["reply"] == "Get a second quote."
    assert ray.post("/api/approvals/SYS-2", {"approve": True}).status_code == 404  # decided already
    assert any("sent back" in n["text"] for n in lee.get("/api/inbox").json["items"])
    lee.put("/api/tasks/SYS-2/approval", {"to": "ray@school.org", "note": "Second quote: $700."})
    assert ray.post("/api/approvals/SYS-2", {"approve": True}).status_code == 200
    assert lee.patch("/api/tasks/SYS-2", {"status": "done"}).status_code == 200
    assert ray.get("/api/requests").json["decided"][0]["state"] == "approved"


def test_a_form_with_an_approver_starts_its_requests_waiting(as_, world):
    lee, ray, kim = as_("lee@school.org"), as_("ray@school.org"), as_("kim@school.org")
    it = world["it"]["id"]
    [form] = forms(lee, it, {"name": "Purchase", "project": "SYS", "approver": "ray@school.org"})
    assert form["approver"] == "ray@school.org"
    assert "approver" not in kim.get("/api/requests").json["forms"][0]  # only leads see who approves
    key = kim.post("/api/requests", {"team": it, "form": form["id"], "title": "New keyboard"}).json["request"]["key"]
    assert kim.get("/api/requests").json["mine"][0]["approval"]["state"] == "waiting"
    assert [r["key"] for r in ray.get("/api/requests").json["to_approve"]] == [key]
    ray.post("/api/approvals/" + key, {"approve": True})
    assert kim.get("/api/requests").json["mine"][0]["approval"]["state"] == "approved"


def test_people_off_docket_and_students_cant_ask_or_approve(as_, world):
    admin = as_("admin@school.org")
    lee = as_("lee@school.org")
    [form] = forms(lee, world["it"]["id"], {"name": "Tech help", "project": "SYS"})
    lee.put("/api/tasks/SYS-2/approval", {"to": "pat@school.org"})
    pat = as_("pat@school.org")
    pat.get("/api/me")
    assert admin.delete("/api/admin/people/pat@school.org").status_code in (200, 204)
    assert pat.get("/api/requests").status_code == 403
    assert pat.post("/api/approvals/SYS-2", {"approve": True}).status_code == 403
    student = as_("sam@school.org", staff=False)
    for r in (student.get("/api/requests"), student.post("/api/requests", {"team": world["it"]["id"], "form": form["id"],
                                                                             "title": "x"})):
        assert r.status_code in (401, 403)


def test_requests_gather_in_a_requests_section_and_approvals_count_on_the_menu(as_, world):
    lee, ray = as_("lee@school.org"), as_("ray@school.org")
    it = world["it"]["id"]
    lee.post("/api/projects/SYS/sections", {"name": "This term"})
    [form] = forms(lee, it, {"name": "Tech help", "project": "SYS", "approver": "ray@school.org"})
    key = as_("kim@school.org").post("/api/requests", {"team": it, "form": form["id"], "title": "Mouse"}).json["request"]["key"]
    p = lee.get("/api/projects/SYS").json["project"]
    assert p["sections"][0]["name"] == "Requests"
    assert lee.get(f"/api/tasks/{key}").json["task"]["section_id"] == p["sections"][0]["id"]
    # A second request uses the same section.
    again = as_("kim@school.org").post("/api/requests", {"team": it, "form": form["id"], "title": "Cable"}).json["request"]["key"]
    assert [s["name"] for s in lee.get("/api/projects/SYS").json["project"]["sections"]].count("Requests") == 1
    assert lee.get(f"/api/tasks/{again}").json["task"]["section_id"] == p["sections"][0]["id"]
    assert ray.get("/api/me").json["to_approve"] == 2 and lee.get("/api/me").json["to_approve"] == 0


def test_a_project_without_sections_keeps_none(as_, world):
    lee = as_("lee@school.org")
    [form] = forms(lee, world["it"]["id"], {"name": "Tech help", "project": "SYS"})
    key = as_("kim@school.org").post("/api/requests", {"team": world["it"]["id"], "form": form["id"], "title": "Mouse"}).json["request"]["key"]
    assert lee.get("/api/projects/SYS").json["project"]["sections"] == []
    assert lee.get(f"/api/tasks/{key}").json["task"]["section_id"] is None
