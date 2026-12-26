"""Docket's JSON API (docket/api.py), signed in as different people the way a
launch from Canvas signs them in. Every screen's data should load, and
students, families, people taken off Docket, and other sites should hit walls.
The rules themselves are tested in test_docket.py; this checks the API passes
them through and leaks nothing."""

import re
import zlib

import pytest

from docket.school import StaticGroups
from docket.store import MemoryStore
from insights import create_app
from insights import settings_store
from insights.config import SchoolSettings
from tests.conftest import https_client, make_settings
from tests.fake_canvas import make_key, pem

GROUPS = StaticGroups({"it@school.org": {"lee@school.org", "kim@school.org"},
                       "ops@school.org": {"ray@school.org"}})
KEY = pem(make_key())
ADMIN = 1
SAME = {"X-CSRF-Token": "csrf-1"}  # what Docket's own page sends


def canvas_id(address):
    return ADMIN if address == "admin@school.org" else 1000 + zlib.crc32(address.encode()) % 10**6


class Client:
    """A signed-in person talking to the API like the React app does."""

    def __init__(self, app, address, staff):
        self.application, self.c = app, https_client(app)
        with self.c.session_transaction() as s:
            s["user"] = {"canvas_user_id": str(canvas_id(address)), "name": "", "email": address}
            # Everyone here holds an admin role in Canvas, as at schools that give one to all staff.
            s["desk"], s["student"], s["docket_staff"], s["csrf"] = {"account_id": "1", "admin": staff}, not staff, staff, "csrf-1"

    def get(self, url, **kw):
        return self.c.get("/docket" + url.rstrip("/"), **kw)

    def _send(self, method, url, data, **kw):
        return self.c.open("/docket" + url, method=method, json=data if data is not None else {}, headers=SAME, **kw)

    def post(self, url, data=None, **kw):
        return self._send("POST", url, data, **kw)

    def patch(self, url, data, **kw):
        return self._send("PATCH", url, data, **kw)

    def put(self, url, data, **kw):
        return self._send("PUT", url, data, **kw)

    def delete(self, url, **kw):
        return self._send("DELETE", url, None, **kw)


def make(store, address, calendar=None, mailer=None, staff=None, **settings):
    values = dict(insights_admins=(ADMIN,), docket_domains=("school.org",), school=SchoolSettings(docket_on=True))
    app = create_app(make_settings(KEY, **{**values, **settings}))
    app.testing = True
    parts = app.extensions["docket"] = {"store": store, "groups": GROUPS, "calendar": calendar}
    if mailer:
        parts["mail"] = mailer
    return Client(app, address, address.endswith("@school.org") if staff is None else staff)


@pytest.fixture
def store():
    return MemoryStore()


@pytest.fixture
def as_(store):
    return lambda address, **extra: make(store, address, **extra)


@pytest.fixture
def world(as_):
    admin = as_("admin@school.org")
    assert admin.post("/api/teams", {"name": "IT", "group": "it@school.org", "slack": "#it"}).status_code == 201
    admin.post("/api/teams", {"name": "Ops", "group": "ops@school.org", "guests_allowed": True})
    teams = admin.application.extensions["docket"]["store"].find("teams")
    it = next(t for t in teams if t["name"] == "IT")
    ops = next(t for t in teams if t["name"] == "Ops")
    lee = as_("lee@school.org")
    assert lee.post("/api/projects", {"team": it["id"], "key": "sys", "name": "Systems"}).status_code == 201
    lee.post("/api/tasks", {"project": "SYS", "title": "Renew <b>certificate</b>", "assignees": ["kim@school.org"],
                            "due": "2026-12-09"})
    lee.post("/api/tasks", {"project": "SYS", "title": "Install firewall", "assignees": []})
    ray = as_("ray@school.org")
    ray.post("/api/projects", {"team": ops["id"], "key": "GYM", "name": "Gym renovation", "visibility": "private"})
    ray.post("/api/tasks", {"project": "GYM", "title": "Pick floor finish", "assignees": []})
    return {"it": it, "ops": ops}


# --- Every screen loads ---------------------------------------------------------------------

def test_every_screen_loads_for_an_admin(as_, world):
    admin = as_("admin@school.org")
    it = world["it"]["id"]
    for url in ["/api/me", "/api/my-tasks", "/api/my-tasks?tab=watching", "/api/my-tasks?tab=created", "/api/inbox",
                "/api/search?q=firewall", "/api/admin/teams", f"/api/teams/{it}", f"/api/teams/{it}/timeline",
                "/api/projects/SYS", "/api/projects/SYS?done=1", "/api/projects/SYS/timeline",
                "/api/projects/SYS/timeline?who=me&label=x", "/api/projects/SYS/access", "/api/tasks/SYS-1",
                "/api/goals", "/api/workload", "/api/admin/people", "/api/projects/GYM"]:
        r = admin.get(url)
        assert r.status_code == 200, (url, r.json)


def test_the_app_page_is_served_for_every_address_and_holds_no_data(as_, world):
    lee = as_("lee@school.org")
    for url in ["/", "/p/SYS", "/t/SYS-1", "/settings", "/admin/people"]:
        r = lee.get(url)
        assert r.status_code == 200 and 'id="root"' in r.text, url
        assert "Install firewall" not in r.text and "Systems" not in r.text
    assert lee.get("/api/nothing-here").status_code == 404 and lee.get("/api/nothing-here").is_json


def test_security_headers_and_no_inline_script_or_style(as_, world):
    r = as_("lee@school.org").get("/p/SYS")
    assert "default-src 'self'" in r.headers["Content-Security-Policy"]
    assert " style=" not in r.text and "<script>" not in r.text  # both would be blocked by the headers
    assert as_("lee@school.org").get("/api/projects/SYS").headers["Cache-Control"] == "no-store"


def test_titles_come_back_as_text_for_react_to_escape(as_, world):
    t = as_("lee@school.org").get("/api/tasks/SYS-1").json["task"]
    assert t["title"] == "Renew <b>certificate</b>"


# --- Changes must come from this app, as JSON -------------------------------------------------

def test_changes_from_other_sites_or_forms_are_refused(as_, world):
    lee = as_("lee@school.org").c
    # No token from Docket's own page: a request from another site.
    assert lee.patch("/docket/api/tasks/SYS-1", json={"status": "done"}).status_code == 400
    assert lee.patch("/docket/api/tasks/SYS-1", json={"status": "done"}, headers={"X-CSRF-Token": "guess"}).status_code == 400
    # A form post rather than JSON: what a page elsewhere could make a browser send.
    assert lee.post("/docket/api/tasks", data={"title": "x"}, headers=SAME).status_code == 415
    assert lee.patch("/docket/api/tasks/SYS-1", data={"status": "done"}, headers=SAME).status_code == 415
    assert as_("lee@school.org").get("/api/tasks/SYS-1").json["task"]["status"] == "todo"


# --- People outside faculty and staff, and people taken off Docket -----------------------------

SCREENS = ["/api/me", "/api/my-tasks", "/api/projects/SYS", "/api/projects/GYM", "/api/tasks/SYS-1", "/api/goals",
           "/api/workload", "/api/search?q=firewall", "/api/admin/people", "/api/admin/teams"]


def test_students_and_families_are_refused_everywhere(as_, world):
    student = as_("devon@school.org", staff=False)   # same email domain as staff
    for url in SCREENS:
        r = student.get(url)
        assert r.status_code == 403 and r.json["code"] == "staff_only" and "firewall" not in r.text, url
    assert student.get("/").status_code == 403 and student.get("/p/SYS").status_code == 403
    assert student.post("/api/tasks", {"title": "x"}).status_code == 403
    assert student.application.extensions["docket"]["store"].get("people", "devon@school.org") is None


def test_no_session_means_no_data(as_, world):
    c = https_client(as_("lee@school.org").application)
    for url in SCREENS:
        assert c.get("/docket" + url).status_code == 401, url
    assert c.get("/docket").status_code == 401


def test_staff_join_on_their_first_visit_and_stay_off_once_taken_off(as_, world):
    sam, admin = as_("sam@school.org"), as_("admin@school.org")
    assert sam.get("/api/projects/SYS").json["project"]["level"] == "comment"   # an open project
    assert sam.get("/api/projects/GYM").status_code == 404                       # a private one
    assert "sam@school.org" in [r["email"] for r in admin.get("/api/admin/people").json["members"]]
    admin.delete("/api/admin/people/sam@school.org")
    for url in SCREENS[:6]:
        r = sam.get(url)
        assert r.status_code == 403 and r.json["code"] == "not_added" and "firewall" not in r.text, url
    assert sam.get("/").status_code == 200                                      # the page, which shows the notice
    assert "sam@school.org" in [r["email"] for r in admin.get("/api/admin/people").json["waiting"]]
    admin.post("/api/admin/people", {"email": "sam@school.org"})
    assert sam.get("/api/me").status_code == 200


def test_people_from_outside_school_cant_be_invited(as_, world):
    assert not any(t["guests_allowed"] for t in as_("admin@school.org").get("/api/admin/teams").json["teams"])
    ray = as_("ray@school.org")
    assert ray.patch("/api/projects/GYM", {"guests_allowed": True}).status_code == 400
    assert ray.post("/api/projects/GYM/members", {"email": "rosa@northbuild.com", "can": "view",
                                                  "until": "2099-01-01"}).status_code == 400


def test_a_canvas_admin_role_alone_isnt_a_docket_admin(store, world):
    lee = make(store, "lee@school.org")   # desk.admin is set, as for every member of staff
    assert lee.get("/api/me").json["admin"] is False
    # Nobody named yet: Insights lets every Canvas admin in, and Docket lets none.
    lee = make(store, "lee@school.org", insights_admins=())
    with lee.application.app_context():
        assert settings_store.admin_ids() == set()
    assert lee.get("/api/me").json["admin"] is False and lee.get("/api/admin/people").status_code == 403
    assert make(store, "admin@school.org").get("/api/me").json["admin"] is True


def test_changing_your_email_in_canvas_doesnt_make_you_someone_else(store, world):
    make(store, "lee@school.org").get("/api/me")
    imposter = make(store, "sam@school.org")
    with imposter.c.session_transaction() as s:
        s["user"] = {**s["user"], "email": "lee@school.org"}
    assert imposter.get("/api/my-tasks").status_code == 403 and imposter.get("/").status_code == 403


def test_off_until_switched_on_and_until_it_has_a_database(store, world):
    off = make(store, "lee@school.org", school=SchoolSettings())
    assert off.get("/api/me").status_code == 404 and off.get("/").status_code == 404
    bare = make(store, "lee@school.org", requests_store="firestore")
    assert bare.get("/api/me").status_code == 503


def test_only_admins_manage_people_and_teams(as_, world):
    for who in ("lee@school.org",):
        c = as_(who)
        assert c.get("/api/admin/people").status_code == 403, who
        assert c.post("/api/admin/people", {"email": "x@school.org"}).status_code == 403, who
        assert c.post("/api/teams", {"name": "Mine"}).status_code == 403, who
    assert as_("lee@school.org").patch(f"/api/teams/{world['it']['id']}", {"name": "Taken"}).status_code == 403


# --- Tasks ---------------------------------------------------------------------------------

def test_kim_sees_her_assignment(as_, world):
    tasks = as_("kim@school.org").get("/api/my-tasks").json["tasks"]
    assert [t["key"] for t in tasks] == ["SYS-1"]


def test_search_finds_a_task_key_exactly(as_, world):
    assert as_("kim@school.org").get("/api/search?q=sys-1").json["exact"] == "SYS-1"


def test_status_and_dates_change(as_, world):
    lee = as_("lee@school.org")
    r = lee.patch("/api/tasks/SYS-1", {"status": "doing"})
    assert r.status_code == 200 and r.json["task"]["status"] == "doing"
    assert lee.patch("/api/tasks/SYS-1", {"status": "nope"}).status_code == 400
    lee.patch("/api/tasks/SYS-2", {"waits_on": ["SYS-1"]})
    lee.patch("/api/tasks/SYS-1", {"start": "2026-12-08", "due": "2026-12-09"})
    lee.patch("/api/tasks/SYS-2", {"start": "2026-12-10", "due": "2026-12-11"})
    r = lee.patch("/api/tasks/SYS-1", {"start": "2026-12-09", "due": "2026-12-12", "move": True})
    assert r.status_code == 200 and "Moved 1 waiting task too" in r.json["note"]
    rows = {x["key"]: x for x in lee.get("/api/projects/SYS/timeline").json["timeline"]["rows"] if x["kind"] == "task"}
    assert rows["SYS-1"]["due_iso"] == "2026-12-12" and rows["SYS-2"]["start_iso"] > "2026-12-12"
    r = lee.patch("/api/tasks/SYS-2", {"start": "2026-12-20", "due": "2026-12-12"})
    assert r.status_code == 400 and "start date" in r.json["error"]


def test_task_details_checklist_links_and_comments(as_, world):
    lee = as_("lee@school.org")
    lee.patch("/api/tasks/SYS-2", {"priority": "high", "labels": ["network", "urgent"], "repeat": "weekly",
                                   "due": "2026-12-12", "description": "Quote first"})
    lee.post("/api/tasks/SYS-2/checklist", {"text": "Get quote"})
    r = lee.post("/api/tasks/SYS-2/checklist/0/toggle")
    assert r.json["task"]["checklist"] == [{"text": "Get quote", "done": True}]
    r = lee.post("/api/tasks/SYS-2/links", {"url": "https://docs.google.com/document/d/x/edit", "title": "Plan"})
    assert r.json["task"]["links"][0]["label"] == "DOC"
    assert lee.post("/api/tasks/SYS-2/links", {"url": "javascript:alert(1)"}).status_code == 400
    r = lee.post("/api/tasks/SYS-2/comments", {"body": "Typo hree"})
    cid = r.json["comments"][0]["id"]
    assert lee.patch(f"/api/tasks/SYS-2/comments/{cid}", {"body": "Typo here"}).json["comments"][0]["edited"]
    assert as_("kim@school.org").patch(f"/api/tasks/SYS-2/comments/{cid}", {"body": "Mine"}).status_code == 403
    assert lee.delete(f"/api/tasks/SYS-2/comments/{cid}").json["comments"] == []
    t = lee.get("/api/tasks/SYS-2").json
    assert t["task"]["labels"] == ["network", "urgent"] and t["task"]["repeat"] == "weekly"
    assert t["names"]["lee@school.org"]["name"] == "Lee"
    assert any("labelled" in h["text"] for h in t["history"])


def test_own_tasks_and_their_privacy(as_, world):
    kim = as_("kim@school.org")
    r = kim.post("/api/tasks", {"title": "Book the hall", "due": "2026-12-10"})
    assert r.status_code == 201 and r.json["task"]["key"] == "TASK-1" and r.json["task"]["assignees"] == ["kim@school.org"]
    assert "Book the hall" in str(kim.get("/api/my-tasks").json)
    for who in ("lee@school.org", "admin@school.org"):
        c = as_(who)
        assert c.get("/api/tasks/TASK-1").status_code == 404, who
        assert c.patch("/api/tasks/TASK-1", {"status": "done"}).status_code == 404, who
        assert c.post("/api/tasks/TASK-1/comments", {"body": "hi"}).status_code == 404, who
        assert c.get("/api/search?q=hall").json["tasks"] == [], who


def test_assignees_and_subtasks(as_, world):
    lee = as_("lee@school.org")
    r = lee.post("/api/tasks/SYS-1/assignees", {"action": "add", "email": "lee@school.org"})
    assert r.json["task"]["assignees"] == ["kim@school.org", "lee@school.org"]
    assert lee.post("/api/tasks/SYS-1/assignees", {"action": "add", "email": "rosa@northbuild.com"}).status_code == 400
    r = lee.post("/api/tasks", {"title": "Order the cert", "parent": "SYS-1", "assignees": ["kim@school.org"]})
    sub = r.json["task"]["key"]
    t = lee.get("/api/tasks/SYS-1").json
    assert [s["key"] for s in t["subtasks"]] == [sub]
    assert lee.get(f"/api/tasks/{sub}").json["parent"]["key"] == "SYS-1"
    tasks = {x["key"]: x for x in lee.get("/api/projects/SYS").json["tasks"]}
    assert tasks["SYS-1"]["subtasks_total"] == 1 and tasks[sub]["parent_key"] == "SYS-1"
    r = lee.post("/api/tasks/SYS-1/assignees", {"action": "remove", "email": "kim@school.org"})
    assert r.json["task"]["assignees"] == ["lee@school.org"]


def test_deleting(as_, world):
    lee, kim = as_("lee@school.org"), as_("kim@school.org")
    assert kim.delete("/api/tasks/SYS-2").status_code == 403  # Lee made it
    r = lee.delete("/api/tasks/SYS-2")
    assert r.status_code == 200 and r.json["project"] == "SYS"
    assert lee.get("/api/tasks/SYS-2").status_code == 404


# --- Projects, teams, access ------------------------------------------------------------------

def test_projects_and_archiving(as_, world):
    lee, kim = as_("lee@school.org"), as_("kim@school.org")
    assert kim.post("/api/projects/SYS/archive", {"archived": True}).status_code == 403
    lee.post("/api/projects/SYS/archive", {"archived": True})
    assert kim.get("/api/projects/SYS").json["project"]["archived"]
    assert kim.post("/api/tasks", {"project": "SYS", "title": "x"}).status_code == 403
    lee.post("/api/projects/SYS/archive", {"archived": False})
    assert kim.post("/api/tasks", {"project": "SYS", "title": "x"}).status_code == 201
    assert lee.post("/api/projects/SYS/milestones", {"name": "Break", "date": "2026-12-18"}).status_code == 201
    m = lee.get("/api/projects/SYS").json["milestones"][0]
    assert lee.delete(f"/api/projects/SYS/milestones/{m['id']}").status_code == 200


def test_access_list_is_for_leads_only(as_, world):
    ray = as_("ray@school.org")
    rows = ray.get("/api/projects/GYM/access").json["rows"]
    assert rows == [{"email": "ray@school.org", "can": "lead", "guest": False, "until": None, "expired": False}]
    assert as_("kim@school.org").get("/api/projects/SYS/access").status_code == 403


def test_teams_people_and_new_projects(as_, world):
    admin = as_("admin@school.org")
    team = f"/api/teams/{world['it']['id']}"
    r = admin.post(team + "/members", {"email": "sam@school.org", "lead": True})
    assert any(m["email"] == "sam@school.org" and m["lead"] for m in r.json["members"])
    assert as_("lee@school.org").post(team + "/members", {"email": "x@school.org"}).status_code == 403
    sam = as_("sam@school.org")
    assert sam.post("/api/projects", {"team": world["it"]["id"], "key": "NET", "name": "Network"}).json["key"] == "NET"
    me = sam.get("/api/me").json
    assert any(t["lead"] and t["can_manage"] for t in me["teams"])
    assert admin.delete(team + "/members/sam@school.org").status_code == 200


def test_goals(as_, world):
    lee = as_("lee@school.org")
    goal_id = lee.post("/api/goals", {"title": "No surprise outages", "due": "2027-06-12"}).json["id"]
    lee.put(f"/api/goals/{goal_id}/projects", {"projects": ["SYS"]})
    r = lee.post(f"/api/goals/{goal_id}/updates", {"status": "at_risk", "body": "Firewall is late"})
    g = r.json["goal"]
    assert g["latest"]["status"] == "at_risk" and g["projects"][0]["key"] == "SYS" and g["total"] == 2


def test_a_task_links_to_goals(as_, world):
    lee = as_("lee@school.org")
    goal_id = lee.post("/api/goals", {"title": "No surprise outages", "due": "2027-06-12"}).json["id"]
    t = lee.get("/api/tasks/SYS-1").json
    assert t["goals"] == [] and t["goal_choices"] == [{"id": goal_id, "title": "No surprise outages"}]
    t = lee.patch("/api/tasks/SYS-1", {"goal_ids": [goal_id]}).json
    assert t["goals"] == [{"id": goal_id, "title": "No surprise outages"}] and "goal_ids" not in t["task"]
    g = lee.get(f"/api/goals/{goal_id}").json["goal"]
    assert g["total"] == 1 and g["tasks"][0]["key"] == "SYS-1"
    assert lee.patch("/api/tasks/SYS-1", {"goal_ids": ["nope"]}).status_code == 400


def test_workload_for_leads_only(as_, world):
    data = as_("lee@school.org").get("/api/workload").json
    assert "kim@school.org" in [p["email"] for p in data["people"]]
    assert as_("kim@school.org").get("/api/workload").status_code == 403


def test_settings(as_, world):
    lee = as_("lee@school.org")
    r = lee.patch("/api/me", {"name": "Lee Park", "email_prefs": {"assigned": True, "comment": True}})
    assert r.json["my_name"] == "Lee Park" and r.json["email_prefs"]["comment"] and not r.json["email_prefs"]["mentioned"]
    assert lee.post("/api/me/google/connect").status_code == 404  # Google isn't set up in tests
    assert lee.post("/api/me/google/disconnect").status_code == 404
    assert not lee.get("/api/me").json["google"]["enabled"]


# --- Google Docs, email and guests, with stand-ins for Google -------------------------------

class FakeGoogle:
    def __init__(self):
        self.made, self.shared = [], []

    def connected(self, who): return True
    def syncs_calendar(self, who): return True
    def can_make_files(self, who): return who != "ray@school.org"
    def put(self, *a, **k): pass
    def remove(self, *a, **k): pass

    def create_file(self, who, kind, name, description):
        self.made.append((who, kind, name))
        return {"id": f"f{len(self.made)}", "url": f"https://docs.google.com/document/d/f{len(self.made)}/edit"}

    def share(self, who, file_id, people):
        self.shared.append((file_id, people))
        return len(people), []


def test_making_a_google_doc(store, world):
    google = FakeGoogle()
    lee = make(store, "lee@school.org", calendar=google)
    assert lee.get("/api/tasks/SYS-1").json["can_make_files"]
    r = lee.post("/api/tasks/SYS-1/files", {"kind": "doc"})
    assert r.status_code == 200 and "Made it and shared it with 1 person" in r.json["note"]
    assert google.made == [("lee@school.org", "doc", "SYS-1 Renew <b>certificate</b>")]
    assert google.shared[0][1] == [("kim@school.org", "writer")]
    assert lee.post("/api/tasks/SYS-1/links/0/share").status_code == 200
    assert lee.post("/api/tasks/SYS-1/files", {"kind": "exe"}).status_code == 400
    assert make(store, "kim@school.org", calendar=google).post("/api/tasks/SYS-1/links/0/share").status_code == 403
    assert make(store, "kim@school.org", calendar=google).post("/api/tasks/GYM-1/files", {"kind": "doc"}).status_code == 404


class FakeMailer:
    title = "Docket"

    def __init__(self, connected=True):
        self.connected, self.outbox, self.sent = connected, {}, []

    def status(self):
        return {"address": "docket@school.org", "connected_by": "admin@school.org"} if self.connected else None

    def queue(self, to, subject, body):
        key = f"m{len(self.outbox)}"
        self.outbox[key] = (to, subject, body)
        return key

    def flush(self, ids=None, older_than=None, budget=3.0):
        for i in ids or []:
            self.sent.append(self.outbox.pop(i))



def test_a_mention_emails_people_as_the_answer_finishes(store, world):
    mailer = FakeMailer()
    kim = make(store, "kim@school.org", mailer=mailer)
    kim.patch("/api/me", {"email_prefs": {"mentioned": True}})
    lee = make(store, "lee@school.org", mailer=mailer)
    lee.post("/api/tasks/SYS-1/comments", {"body": "Over to @kim"})
    assert [(to, subject) for to, subject, _ in mailer.sent] == [
        ("kim@school.org", "[Docket] Lee mentioned you on SYS-1: Renew <b>certificate</b>")]


def _every_route(app):
    """Every address Docket's API and its links into Insights answer, with each
    method, filled in with a made-up value for each part."""
    for rule in app.url_map.iter_rules():
        if not rule.endpoint.startswith(("docket_api.", "docket_links.")):
            continue
        url = rule.rule
        for arg in rule.arguments:
            url = url.replace(f"<{arg}>", "X1").replace(f"<path:{arg}>", "X1").replace(f"<int:{arg}>", "1")
        url = re.sub(r"<[^>]+>", "X1", url)
        for method in sorted((rule.methods or set()) - {"HEAD", "OPTIONS"}):
            yield method, url


def test_no_docket_address_answers_a_student_or_a_forged_change(as_, world):
    """Swept rather than listed, so a new address can't be added without these walls."""
    student = as_("devon@school.org", staff=False)
    staff = as_("lee@school.org")
    routes = list(_every_route(student.application))
    assert len(routes) > 40
    for method, url in routes:
        r = student.c.open(url, method=method, json={}, headers=SAME)
        assert r.status_code in (401, 403), (method, url, r.status_code)
        if method != "GET":
            forged = staff.c.open(url, method=method, json={})          # no page token
            assert forged.status_code in (400, 403, 404, 405), (method, url, forged.status_code)
            assert forged.status_code != 200, (method, url)
