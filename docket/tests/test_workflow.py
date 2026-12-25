"""Sections, custom order, bulk changes, rich text, attachments and dashboards, through
the API, with the same walls as everything else: guests see only their projects, and
people can only change what their level allows."""

import io

from docket.model import Invalid

from docket.tests.test_api import SAME, as_, make, store, world  # noqa: F401  (pytest fixtures)


def keys_in_order(c, project="SYS"):
    tasks = c.get(f"/api/projects/{project}").json["tasks"]
    return [t["key"] for t in sorted(tasks, key=lambda t: t["rank"])]


# --- Sections ------------------------------------------------------------------------------

def test_sections_can_be_added_renamed_moved_and_deleted(as_, world):
    lee = as_("lee@school.org")
    r = lee.post("/api/projects/SYS/sections", {"name": "Planning"})
    assert r.status_code == 201
    plan = r.json["section"]["id"]
    later = lee.post("/api/projects/SYS/sections", {"name": "Later"}).json["section"]["id"]
    assert [s["name"] for s in lee.get("/api/projects/SYS").json["project"]["sections"]] == ["Planning", "Later"]
    lee.post(f"/api/projects/SYS/sections/{later}/move", {"before": plan})
    lee.patch(f"/api/projects/SYS/sections/{plan}", {"name": "Plan"})
    assert [s["name"] for s in lee.get("/api/projects/SYS").json["project"]["sections"]] == ["Later", "Plan"]
    lee.patch("/api/tasks/SYS-1", {"section_id": plan})
    assert lee.get("/api/tasks/SYS-1").json["task"]["section_id"] == plan
    assert "moved this to Plan" in [h["text"] for h in lee.get("/api/tasks/SYS-1").json["history"]]
    lee.delete(f"/api/projects/SYS/sections/{plan}")
    assert lee.get("/api/tasks/SYS-1").json["task"]["section_id"] is None  # the task stays, without a section


def test_tasks_can_only_go_in_their_own_projects_sections(as_, world):
    lee, ray = as_("lee@school.org"), as_("ray@school.org")
    gym = ray.post("/api/projects/GYM/sections", {"name": "Floors"}).json["section"]["id"]
    assert lee.patch("/api/tasks/SYS-1", {"section_id": gym}).status_code == 400
    r = lee.post("/api/tasks", {"project": "SYS", "title": "x", "section_id": gym, "assignees": []})
    assert r.status_code == 400


def test_only_editors_change_sections_and_guests_never_reach_others(as_, world):
    rosa = as_("rosa@northbuild.com")  # comment-level guest on GYM
    assert rosa.post("/api/projects/GYM/sections", {"name": "Mine"}).status_code == 403
    assert rosa.post("/api/projects/SYS/sections", {"name": "Mine"}).status_code == 403
    assert as_("ray@school.org").post("/api/projects/SYS/sections", {"name": "x"}).status_code == 403  # Ops can comment on SYS only


# --- Custom order -------------------------------------------------------------------------

def test_moving_a_task_changes_the_custom_order(as_, world):
    lee = as_("lee@school.org")
    lee.post("/api/tasks", {"project": "SYS", "title": "Third", "assignees": []})
    assert keys_in_order(lee) == ["SYS-1", "SYS-2", "SYS-3"]
    lee.post("/api/tasks/SYS-3/move", {"before": "SYS-1"})
    assert keys_in_order(lee) == ["SYS-3", "SYS-1", "SYS-2"]
    lee.post("/api/tasks/SYS-3/move", {"after": "SYS-1"})
    assert keys_in_order(lee) == ["SYS-1", "SYS-3", "SYS-2"]
    lee.post("/api/tasks/SYS-1/move", {"after": "SYS-2", "status": "doing"})  # a drag to another column
    assert keys_in_order(lee) == ["SYS-3", "SYS-2", "SYS-1"]
    assert lee.get("/api/tasks/SYS-1").json["task"]["status"] == "doing"


def test_many_moves_in_one_spot_stay_in_order(as_, world):
    lee = as_("lee@school.org")
    for _ in range(60):  # halving the gap 60 times wears it out; Docket spaces things out again
        lee.post("/api/tasks/SYS-2/move", {"before": "SYS-1"})
        lee.post("/api/tasks/SYS-2/move", {"after": "SYS-1"})
    assert keys_in_order(lee) == ["SYS-1", "SYS-2"]


def test_quick_add_can_go_in_the_middle(as_, world):
    lee = as_("lee@school.org")
    lee.post("/api/tasks", {"project": "SYS", "title": "Between", "assignees": [], "after": "SYS-1"})
    assert keys_in_order(lee) == ["SYS-1", "SYS-3", "SYS-2"]


def test_guests_and_viewers_cant_reorder(as_, world):
    assert as_("rosa@northbuild.com").post("/api/tasks/GYM-1/move", {"before": "GYM-1"}).status_code == 403
    assert as_("rosa@northbuild.com").post("/api/tasks/SYS-1/move", {"before": "SYS-2"}).status_code == 403
    assert as_("lee@school.org").post("/api/tasks/SYS-1/move", {"before": "GYM-1"}).status_code == 400


# --- Bulk changes ---------------------------------------------------------------------------

def test_bulk_changes_apply_to_each_task_the_person_may_change(as_, world):
    lee = as_("lee@school.org")
    r = lee.post("/api/tasks/bulk", {"keys": ["SYS-1", "SYS-2", "GYM-1", "NOPE-9"],
                                     "changes": {"priority": "high", "add_label": "winter"}})
    assert r.status_code == 200
    assert r.json["done"] == ["SYS-1", "SYS-2"]
    assert {f["key"] for f in r.json["failed"]} == {"GYM-1", "NOPE-9"}  # private project, and nonsense: not found
    for k in ("SYS-1", "SYS-2"):
        t = lee.get(f"/api/tasks/{k}").json["task"]
        assert t["priority"] == "high" and "winter" in t["labels"]
    r = lee.post("/api/tasks/bulk", {"keys": ["SYS-1", "SYS-2"], "changes": {"add_assignee": "lee@school.org"}})
    assert all("lee@school.org" in lee.get(f"/api/tasks/{k}").json["task"]["assignees"] for k in ("SYS-1", "SYS-2"))


def test_bulk_delete_and_limits(as_, world):
    lee = as_("lee@school.org")
    assert lee.post("/api/tasks/bulk", {"keys": []}).status_code == 400
    assert lee.post("/api/tasks/bulk", {"keys": [f"SYS-{n}" for n in range(1, 300)]}).status_code == 400
    r = lee.post("/api/tasks/bulk", {"keys": ["SYS-2"], "delete": True})
    assert r.json["done"] == ["SYS-2"] and lee.get("/api/tasks/SYS-2").status_code == 404
    rosa = as_("rosa@northbuild.com")
    r = rosa.post("/api/tasks/bulk", {"keys": ["GYM-1", "SYS-1"], "changes": {"status": "done"}})
    assert r.status_code == 403
    r = as_("kim@school.org").post("/api/tasks/bulk", {"keys": ["GYM-1"], "changes": {"status": "done"}})  # private to Ops
    assert r.json["done"] == [] and len(r.json["failed"]) == 1


# --- Rich text ---------------------------------------------------------------------------

DOC = {"type": "doc", "content": [
    {"type": "paragraph", "content": [
        {"type": "text", "text": "Ask ", "marks": [{"type": "bold"}]},
        {"type": "mention", "attrs": {"id": "kim@school.org", "label": "Kim"}},
        {"type": "text", "text": " to check ", "marks": [{"type": "link", "attrs": {"href": "javascript:alert(1)"}}]},
        {"type": "text", "text": "the vendor page", "marks": [{"type": "link", "attrs": {"href": "https://example.com"}}]}]},
    {"type": "bulletList", "content": [{"type": "listItem", "content": [
        {"type": "paragraph", "content": [{"type": "text", "text": "renew by Friday"}]}]}]}]}


def test_descriptions_keep_safe_formatting_and_a_plain_copy(as_, world):
    lee = as_("lee@school.org")
    assert lee.patch("/api/tasks/SYS-1", {"description_doc": DOC}).status_code == 200
    t = lee.get("/api/tasks/SYS-1").json["task"]
    assert t["description"] == "Ask @Kim to check the vendor page\n- renew by Friday"
    marks = [m for n in t["description_doc"]["content"][0]["content"] for m in n.get("marks", [])]
    assert {"type": "link", "attrs": {"href": "https://example.com"}} in marks
    assert all(m.get("attrs", {}).get("href", "").startswith("https") for m in marks if m["type"] == "link")
    assert lee.get("/api/search?q=vendor").json["tasks"][0]["key"] == "SYS-1"


def test_unknown_content_is_refused(as_, world):
    lee = as_("lee@school.org")
    bad = {"type": "doc", "content": [{"type": "image", "attrs": {"src": "https://evil.example/x.png"}}]}
    assert lee.patch("/api/tasks/SYS-1", {"description_doc": bad}).status_code == 400
    assert lee.post("/api/tasks/SYS-1/comments", {"doc": bad}).status_code == 400
    assert lee.patch("/api/tasks/SYS-1", {"description_doc": "<script>x</script>"}).status_code == 400


def test_plain_descriptions_still_work_and_become_documents(as_, world):
    lee = as_("lee@school.org")
    lee.patch("/api/tasks/SYS-1", {"description": "line one\nline two"})
    t = lee.get("/api/tasks/SYS-1").json["task"]
    assert [p["content"][0]["text"] for p in t["description_doc"]["content"]] == ["line one", "line two"]


def test_rich_comments_notify_whoever_is_mentioned(as_, world):
    lee, kim = as_("lee@school.org"), as_("kim@school.org")
    assert lee.post("/api/tasks/SYS-2/comments", {"doc": DOC}).status_code == 200
    c = lee.get("/api/tasks/SYS-2").json["comments"][-1]
    assert c["body"].startswith("Ask @Kim") and c["doc"]["content"][0]["content"][1]["type"] == "mention"
    assert any("mentioned you on SYS-2" in i["text"] for i in kim.get("/api/inbox").json["items"])


def test_mentions_of_people_outside_the_project_tell_no_one(as_, world):
    ray = as_("ray@school.org")
    doc = {"type": "doc", "content": [{"type": "paragraph", "content": [
        {"type": "mention", "attrs": {"id": "kim@school.org", "label": "Kim"}}]}]}
    ray.post("/api/tasks/GYM-1/comments", {"doc": doc})  # Kim isn't on the private GYM project
    assert not [i for i in as_("kim@school.org").get("/api/inbox").json["items"] if i["kind"] == "mentioned"]


# --- Attachments ------------------------------------------------------------------------------

class FakeDrive:
    def __init__(self):
        self.uploaded, self.shared = [], []

    def can_make_files(self, who):
        return True

    def connected(self, who):
        return True

    def upload_file(self, who, name, mime, data, description):
        self.uploaded.append((who, name, mime, len(data)))
        return {"id": "f1", "url": "https://drive.google.com/file/d/f1/view"}

    def share(self, who, file_id, people):
        self.shared.append(people)
        return len(people), []


class FakeSearch:
    def __init__(self, can=True):
        self.can, self.asked = can, []

    def can_search(self, who):
        return self.can

    def can_make_files(self, who):
        return True

    def connected(self, who):
        return True

    def search_files(self, who, words):
        self.asked.append((who, words))
        return [{"id": "doc12345678", "name": "Wifi plan", "mime": "application/vnd.google-apps.document",
                 "url": "https://docs.google.com/document/d/doc12345678/edit", "modified": None, "shared": True, "owner": who}]

    def drive_file(self, who, file_id):
        if file_id != "doc12345678":
            raise Invalid("That file isn't in your Drive any more, or you can't open it.")
        return {"id": file_id, "name": "Wifi plan", "mime": "application/vnd.google-apps.document",
                "url": "https://docs.google.com/document/d/doc12345678/edit", "shared": False, "owner": who}


def test_drive_search_finds_and_attaches_files(store, world):
    drive = FakeSearch()
    lee = make(store, "lee@school.org", calendar=drive)
    r = lee.get("/api/tasks/SYS-1/drive?q=wifi")
    assert r.status_code == 200 and r.json["can_search"] and r.json["files"][0]["name"] == "Wifi plan"
    assert "url" not in r.json["files"][0] and drive.asked == [("lee@school.org", "wifi")]
    r = lee.post("/api/tasks/SYS-1/drive", {"file_id": "doc12345678"})
    assert r.status_code == 200, r.json
    link = r.json["task"]["links"][-1]
    assert link["from_drive"] and link["title"] == "Wifi plan" and link["url"].startswith("https://docs.google.com/")
    assert "Only you can open" in r.json["note"]
    assert "already attached" in lee.post("/api/tasks/SYS-1/drive", {"file_id": "doc12345678"}).json["error"]
    assert lee.post("/api/tasks/SYS-1/drive", {"file_id": "nope12345678"}).status_code == 400


def test_drive_search_walls(store, world):
    drive = FakeSearch()
    kim = make(store, "kim@school.org", calendar=drive)  # not on GYM, a private project
    assert kim.get("/api/tasks/GYM-1/drive?q=x").status_code == 404
    assert kim.post("/api/tasks/GYM-1/drive", {"file_id": "doc12345678"}).status_code == 404
    assert not drive.asked
    lee = make(store, "lee@school.org", calendar=FakeSearch(can=False))
    assert lee.get("/api/tasks/SYS-1/drive").json == {"can_search": False, "files": []}


def upload(c, key, data=b"hello", name="plan.pdf", header=True):
    headers = {**SAME, **({"X-Docket-Upload": "1"} if header else {})}
    return c.c.post(f"/docket/api/tasks/{key}/upload", data={"file": (io.BytesIO(data), name, "application/pdf")},
                    headers=headers, content_type="multipart/form-data")


def test_uploads_go_to_drive_shared_and_attached(store, world):
    drive = FakeDrive()
    lee = make(store, "lee@school.org", calendar=drive)
    r = upload(lee, "SYS-1")
    assert r.status_code == 200, r.json
    assert drive.uploaded == [("lee@school.org", "plan.pdf", "application/pdf", 5)]
    link = r.json["task"]["links"][-1]
    assert link["uploaded"] and link["title"] == "plan.pdf" and link["size"] == 5
    assert "kim@school.org" in dict(drive.shared[0])  # shared with the team, like Docs made here


def test_uploads_need_the_apps_own_header_and_a_level(store, world):
    drive = FakeDrive()
    lee = make(store, "lee@school.org", calendar=drive)
    assert upload(lee, "SYS-1", header=False).status_code == 415  # what another site's form would send
    r = lee.c.post("/docket/api/tasks/SYS-1/upload", data={"file": (io.BytesIO(b"x"), "x.txt")},
                   headers={"Origin": "https://evil.example", "X-Docket-Upload": "1"}, content_type="multipart/form-data")
    assert r.status_code in (400, 403)  # no token from Docket's own page
    assert upload(make(store, "kim@school.org", calendar=drive), "GYM-1").status_code == 404
    assert not drive.uploaded


def test_uploads_have_a_size_limit(store, world, monkeypatch):
    import sys
    monkeypatch.setattr(sys.modules["docket.api"], "MAX_UPLOAD", 10)
    lee = make(store, "lee@school.org", calendar=FakeDrive())
    assert upload(lee, "SYS-1", data=b"x" * 11).status_code == 400


def test_uploads_over_two_megabytes_get_through(store, world):
    # The sign-in library's default limit is 2 MB; uploads have their own, bigger one.
    lee = make(store, "lee@school.org", calendar=FakeDrive())
    assert upload(lee, "SYS-1", data=b"x" * (5 * 1024 * 1024)).status_code == 200


# --- Dashboards --------------------------------------------------------------------------------

def test_dashboard_counts(as_, world):
    lee = as_("lee@school.org")
    lee.patch("/api/tasks/SYS-2", {"status": "done"})
    r = lee.get("/api/projects/SYS/dashboard")
    assert r.status_code == 200
    s = r.json["stats"]
    assert (s["total"], s["open"], s["done"], s["done_this_week"]) == (2, 1, 1, 1)
    assert s["by_status"] == {"todo": 1, "done": 1}
    assert s["weeks"][-1]["completed"] == 1 and len(s["weeks"]) == 10
    assert s["by_person"][0]["email"] == "kim@school.org"
    assert "kim@school.org" in r.json["names"]


def test_dashboards_follow_the_project_walls(as_, world):
    assert as_("kim@school.org").get("/api/projects/GYM/dashboard").status_code == 404
    assert as_("ray@school.org").get("/api/projects/GYM/dashboard").status_code == 200
    assert as_("kim@school.org").get("/api/projects/GYM/dashboard").status_code == 404


# --- Inbox and settings ---------------------------------------------------------------------

def test_one_notification_can_be_marked_read_by_its_owner_only(as_, world):
    kim, lee = as_("kim@school.org"), as_("lee@school.org")
    item = kim.get("/api/inbox").json["items"][0]
    assert lee.post(f"/api/inbox/{item['id']}/read").status_code == 404
    assert kim.post(f"/api/inbox/{item['id']}/read").status_code == 200
    assert kim.get("/api/inbox").json["items"][0]["read"]


def test_theme_choice_is_kept(as_, world):
    lee = as_("lee@school.org")
    assert lee.patch("/api/me", {"theme": "dark"}).json["theme"] == "dark"
    assert lee.patch("/api/me", {"theme": "neon"}).status_code == 400


def test_slack_choices_are_saved_per_person(as_, world):
    lee = as_("lee@school.org")
    me = lee.get("/api/me").json
    assert me["slack"]["prefs"]["assigned"] and not me["slack"]["prefs"]["comment"]
    assert lee.patch("/api/me", {"slack_prefs": {"comment": True, "anything": True}}).status_code == 200
    prefs = lee.get("/api/me").json["slack"]["prefs"]
    assert prefs["comment"] and not prefs["assigned"] and "anything" not in prefs
    assert lee.patch("/api/me", {"slack_prefs": "on"}).status_code == 400
