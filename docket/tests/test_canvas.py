"""Docket inside Insights: opening it from Canvas, who gets in, its menu item,
links that open in Canvas, connecting Google, and its own database."""

import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

import pytest

from docket import bridge
from docket.school import GoogleGroups, GroupLookupError
from docket.store import FirestoreStore, MemoryStore, decode, encode
from insights.config import SchoolSettings, Settings
from insights.lti import CLAIM
from insights.store import StoreError
from tests.conftest import Flow, TOOL, https_client, make_settings
from tests.fake_canvas import CANVAS, CLIENT_ID

from .test_api import make

PERSON = "http://purl.imsglobal.org/vocab/lis/v2/institution/person#"
ON = SchoolSettings(docket_on=True)


def custom(**more):
    return {"canvas_user_id": "2001", "canvas_root_account_id": "1", "canvas_tool_id": "10000000000077", **more}


def open_docket(app, fake, roles, go="", **claims):
    c = https_client(app)
    link = f"{TOOL}/lti/launch?view=docket" + (f"&go={go}" if go else "")
    r = Flow(c, fake).launch(**{CLAIM + "roles": roles, CLAIM + "custom": custom(), CLAIM + "target_link_uri": link,
                                "name": "Taylor Teacher", "email": "taylor@school.org", **claims})
    return c, r


def target(r):
    return re.search(rb'url=([^"]+)"', r.data).group(1).decode()


@pytest.mark.parametrize("roles, staff", [
    ([PERSON + "Administrator"], True), ([PERSON + "Instructor"], True), ([PERSON + "Staff"], True),
    ([PERSON + "Administrator", PERSON + "Student"], True),   # staff who are also enrolled in a course
    ([PERSON + "Instructor", PERSON + "Student"], False),     # a student who helps teach a course
    ([PERSON + "Student"], False), ([PERSON + "Observer"], False), ([PERSON + "Guest"], False),
    (["http://purl.imsglobal.org/vocab/lis/v2/system/person#User"], False), ([], False), (None, False)])
def test_only_faculty_and_staff_count_as_staff(roles, staff):
    assert bridge.is_staff(roles) is staff


def test_opening_docket_from_canvas(make_app, fake):
    app = make_app(school=ON)
    c, r = open_docket(app, fake, [PERSON + "Administrator"])
    assert r.status_code == 200 and target(r) == "/docket"
    page = c.get("/docket")
    assert page.status_code == 200 and f"frame-ancestors 'self' {CANVAS}" in page.headers["Content-Security-Policy"]
    assert "X-Frame-Options" not in page.headers   # it opens inside Canvas, and nowhere else
    me = c.get("/docket/api/me").json
    assert me["me"] == "taylor@school.org" and me["my_name"] == "Taylor Teacher" and me["admin"] is False


@pytest.mark.parametrize("role", ["Student", "Observer"])
def test_students_and_families_cant_open_it(make_app, fake, role):
    app = make_app(school=ON)
    c, r = open_docket(app, fake, [PERSON + role])
    assert r.status_code == 403 and b"faculty and staff" in r.data
    assert c.get("/docket").status_code == 403 and c.get("/docket/api/me").status_code == 403


def test_insights_menu_links_to_docket_for_staff_only(make_app, fake):
    app = make_app(school=ON)
    for role, there in (("Administrator", True), ("Student", False), ("Observer", False)):
        c = https_client(app)
        Flow(c, fake).launch(**{CLAIM + "roles": [PERSON + role], CLAIM + "custom": custom(),
                                CLAIM + "target_link_uri": f"{TOOL}/lti/launch?view=support"})
        assert (b'href="/docket"' in c.get("/home").data) is there, role
    c = https_client(make_app())   # switched off, as it starts
    Flow(c, fake).launch(**{CLAIM + "roles": [PERSON + "Administrator"], CLAIM + "custom": custom(),
                            CLAIM + "target_link_uri": f"{TOOL}/lti/launch?view=support"})
    assert b'href="/docket"' not in c.get("/home").data and c.get("/docket").status_code == 404


def test_its_own_canvas_menu_item(make_app):
    c = https_client(make_app())
    conf = c.get("/lti/docket.json").json
    [place] = conf["extensions"][0]["settings"]["placements"]
    assert place["placement"] == "global_navigation" and place["visibility"] == "admins" and place["text"] == "Docket"
    assert bridge.is_docket_launch(place["target_link_uri"]) and conf["scopes"] == []
    assert conf["public_jwk_url"] == f"{TOOL}/lti/jwks"
    assert c.get(urlparse(place["icon_url"]).path).status_code == 200


def test_a_second_developer_key_can_open_it(make_app, fake):
    app = make_app(school=ON, lti_client_id=f"{CLIENT_ID}, 555")
    r = https_client(app).post("/lti/login", data={"iss": "https://canvas.instructure.com", "login_hint": "h", "client_id": "555"})
    assert r.status_code in (302, 400)  # the issuer is the test's own; the key itself is known
    assert b"doesn&#39;t recognize" not in r.data and b"doesn't recognize" not in r.data


def test_links_from_email_and_slack_open_in_canvas(make_app, fake):
    app = make_app(school=ON)
    open_docket(app, fake, [PERSON + "Administrator"])   # Docket learns where it lives in Canvas
    c = https_client(app)                                # the same person's browser tab, with no sign-in
    r = c.get("/docket/t/SYS-12")
    assert r.status_code == 302 and r.headers["Location"].startswith(f"{CANVAS}/accounts/1/external_tools/77?")
    launch = parse_qs(urlparse(r.headers["Location"]).query)["launch_url"][0]
    assert bridge.is_docket_launch(launch) and unquote(launch).endswith("go=/docket/t/SYS-12")
    # Canvas launches with that address, and they land on the task.
    _, r = open_docket(app, fake, [PERSON + "Administrator"], go="%2Fdocket%2Ft%2FSYS-12")
    assert target(r) == "/docket/t/SYS-12"
    # Inside a frame, say so instead: Canvas won't open there, and it could go round in circles.
    assert c.get("/docket/t/SYS-12", headers={"Sec-Fetch-Dest": "iframe"}).status_code == 401


@pytest.mark.parametrize("path", ["https://evil.example", "//evil.example", "/docket/../settings", "/docket//evil.example",
                                  "/settings", "/docketx", "/docket/api/me", "/docket/google/callback", "/docket/\n", ""])
def test_links_only_ever_open_docket(path):
    assert bridge.safe_path(path) == ""


def test_connecting_google_comes_back_without_a_sign_in(make_app):
    class Google:
        def finish(self, state, code):
            assert (state, code) == ("s1", "c1")
            return "lee@school.org"

        def put(self, *a): pass

    app = make_app(school=ON)
    app.extensions["docket"] = {"calendar": Google()}
    r = https_client(app).get("/docket/google/callback?state=s1&code=c1")
    assert r.status_code == 200 and b"Google is connected" in r.data
    assert https_client(app).get("/docket/google/callback?error=access_denied").status_code == 200


def test_email_goes_through_insights_outbox():
    class Notices:
        enabled, sender, started = True, "insights@school.org", 0

        def start(self):
            self.started += 1

    lee = make(MemoryStore(), "lee@school.org")
    app = lee.application
    app.extensions["notices"] = notices = Notices()
    lee.get("/api/me")
    make_kim = {"email": "kim@school.org", "member": True, "guest": False}
    app.extensions["docket"]["store"].set("people", "kim@school.org", make_kim)
    t = lee.post("/api/tasks", {"title": "Order\r\nBcc: x@evil.example", "assignees": ["kim@school.org"]})
    assert t.status_code == 201, t.json
    [mail] = app.extensions["request_store"].all("outbox")
    assert mail["to"] == "kim@school.org" and "\n" not in mail["subject"] and "/docket/t/TASK-1" in mail["body"]
    assert notices.started == 1


def test_settings_come_from_the_environment(tool_key_pem):
    env = {"SESSION_SECRET": "s" * 40, "TOOL_PRIVATE_KEY": tool_key_pem, "API_CLIENT_SECRET": "x", "TOOL_BASE_URL": TOOL,
           "CANVAS_BASE_URL": CANVAS, "LTI_CLIENT_ID": "1", "API_CLIENT_ID": "2", "DOCKET_DATABASE": "docket",
           "DOCKET_DOMAINS": "@School.org, other.org"}
    s = Settings.from_env(env)
    assert s.docket_database == "docket" and s.docket_domains == ("school.org", "other.org")
    assert make_settings(tool_key_pem).school.docket_on is False


# --- The school's look -------------------------------------------------------------------------


def test_docket_wears_the_schools_colors_logo_and_each_persons_theme(monkeypatch):
    monkeypatch.setattr(bridge, "bundle", lambda: {"js": "app-1.js", "css": "app-1.css"})  # built or not
    store = MemoryStore()
    lee = make(store, "lee@school.org", school=SchoolSettings(docket_on=True, brand_color="#14532d", accent_color="#c99700",
                                                              logo_source="upload"))
    meta = lee.application.extensions["request_store"]
    meta.put("app_meta", "logo", {"data": "aGk=", "type": "image/png", "etag": "e1", "source": "upload"})
    lee.patch("/api/me", {"theme": "dark"})
    page = lee.get("/").text
    assert 'data-theme="dark"' in page and "/school/theme.css?v=" in page and "/school/logo?v=e1" in page
    # The theme comes after Docket's own styles, so the school's colors win.
    assert page.index("/static/docket/app-1.css") < page.index("/school/theme.css")
    me = lee.get("/api/me").json
    assert me["logo"] == "/school/logo?v=e1" and me["theme"] == "dark"
    [prefs] = meta.all("people_prefs")   # the one choice Insights' Your settings shows too
    assert prefs["theme"] == "dark"
    plain = make(store, "lee@school.org").get("/").text
    assert "/school/theme.css" not in plain and 'data-theme="light"' in plain   # light, as Insights starts


def test_dockets_colors_are_insights_colors():
    """Docket repeats Insights' color names and values; this keeps the two the same."""
    root = Path(__file__).resolve().parents[2]
    ours = (root / "docket/web/src/styles/tailwind.css").read_text()
    theirs = (root / "insights/static/app.css").read_text()

    def colors(css, start):
        block = css[css.index(start):]
        return dict(re.findall(r"--([a-z-]+): (#[0-9a-f]{6});", block[:block.index("}")]))

    for start in (":root {", 'html[data-theme="dark"] {', 'html[data-theme="system"] {'):
        mine, insights = colors(ours, start), colors(theirs, start)
        assert len(mine) >= 17
        assert mine == {k: insights[k] for k in mine}, start


# --- Its own database, against a small stand-in for Firestore's REST API -----------------------


class FakeFirestore:
    """Just enough of the REST API: documents by address, masks, preconditions and queries."""

    def __init__(self, database="docket"):
        self.docs, self.root, self.clock, self.before_patch = {}, f"/databases/{database}/documents", 0, None

    def request(self, method, url, headers=None, timeout=None, params=(), json=None):
        assert headers["Authorization"] == "Bearer t"
        path = urlparse(url).path
        if self.root not in path:
            return Answer(404, {})
        key = unquote(path.split(self.root, 1)[1])
        params = list(params or [])
        if key == ":runQuery":
            q = json["structuredQuery"]
            prefix, where = "/" + q["from"][0]["collectionId"] + "/", q.get("where", {})
            tests = where.get("compositeFilter", {}).get("filters", []) or ([where] if where else [])
            if any("fieldFilter" in t and "nullValue" in t["fieldFilter"]["value"] for t in tests):
                return Answer(400, {"error": {"message": "null in a field filter: use a unary filter (IS_NULL)"}})
            return Answer(200, [{"document": d} for k, d in self.docs.items()
                                if k.startswith(prefix) and all(self.ok(d, t) for t in tests)] or [{"readTime": "x"}])
        doc = self.docs.get(key)
        if method == "GET":
            return Answer(200, doc) if doc else Answer(404, {})
        if method == "DELETE":
            self.docs.pop(key, None)
            return Answer(200, {})
        if self.before_patch:
            self.before_patch, go = None, self.before_patch
            go()
            doc = self.docs.get(key)
        asked = dict(p for p in params if p[0].startswith("currentDocument"))
        if asked.get("currentDocument.exists") == "true" and not doc:
            return Answer(404, {})
        if "currentDocument.updateTime" in asked and asked["currentDocument.updateTime"] != doc["updateTime"]:
            return Answer(400, {"error": "FAILED_PRECONDITION"})
        mask = [v for k, v in params if k == "updateMask.fieldPaths"]
        fields = {**(doc["fields"] if doc and mask else {}), **json["fields"]}
        self.clock += 1
        self.docs[key] = {"name": "projects/p" + self.root + key, "fields": fields, "updateTime": f"t{self.clock}"}
        return Answer(200, self.docs[key])

    @staticmethod
    def ok(doc, t):
        if "unaryFilter" in t:
            u = t["unaryFilter"]
            assert u["op"] == "IS_NULL"
            return doc["fields"].get(u["field"]["fieldPath"]) == {"nullValue": None}
        t = t["fieldFilter"]
        have = doc["fields"].get(t["field"]["fieldPath"])
        if t["op"] == "ARRAY_CONTAINS":
            return t["value"] in ((have or {}).get("arrayValue") or {}).get("values", [])
        if t["op"] == "IN":
            return have in t["value"]["arrayValue"]["values"]
        return have == t["value"]


class Answer:
    def __init__(self, status, body):
        self.status_code, self._body, self.text = status, body, str(body)

    def json(self):
        return self._body


class Auth:
    def token(self):
        return "t"


@pytest.fixture(params=["memory", "firestore"])
def any_store(request):
    if request.param == "memory":
        return MemoryStore()
    return FirestoreStore(FakeFirestore(), Auth(), "p", "docket")


def test_both_stores_behave_the_same(any_store):
    s, when = any_store, datetime(2026, 12, 24, 16, 42, 1, 123456, tzinfo=timezone.utc)
    doc = {"a": 1, "b": 1.5, "c": None, "d": True, "at": when, "tags": ["x", "y"], "deep": {"k": [{"n": 1}]}, "empty": [], "none": {}}
    s.set("tasks", "lee@school.org", doc)
    assert s.get("tasks", "lee@school.org") == {**doc, "id": "lee@school.org"}
    assert s.get("tasks", "nope") is None
    s.update("tasks", "lee@school.org", {"deep": {"only": 1}, "a": 2})
    got = s.get("tasks", "lee@school.org")
    assert got["deep"] == {"only": 1} and got["a"] == 2 and got["b"] == 1.5 and got["at"] == when
    with pytest.raises(KeyError):
        s.update("tasks", "nope", {"a": 1})
    assert s.get("tasks", "nope") is None
    other = s.add("tasks", {"a": 2, "tags": ["y"]})
    assert {d["id"] for d in s.find("tasks")} == {"lee@school.org", other}
    assert [d["id"] for d in s.find("tasks", ("a", "==", 2), ("tags", "array_contains", "x"))] == ["lee@school.org"]
    assert len(s.find("tasks", ("a", "in", [2, 3]))) == 2 and s.find("tasks", ("a", "in", [])) == []
    assert [d["id"] for d in s.find("tasks", ("c", "==", None), ("a", "==", 2))] == ["lee@school.org"]  # a null field
    assert s.increment("tasks", other, "count") == 1 and s.increment("tasks", other, "count") == 2
    s.delete("tasks", other)
    assert s.get("tasks", other) is None


def test_two_people_adding_a_task_at_once_get_different_numbers():
    fire = FakeFirestore()
    a, b = (FirestoreStore(fire, Auth(), "p", "docket") for _ in range(2))
    a.set("projects", "p1", {"counter": 4})
    seen = []
    fire.before_patch = lambda: seen.append(b.increment("projects", "p1", "counter"))
    assert a.increment("projects", "p1", "counter") == 6 and seen == [5]


def test_a_missing_database_is_an_error_not_an_empty_docket():
    s = FirestoreStore(FakeFirestore("another"), Auth(), "p", "docket")
    with pytest.raises(StoreError):
        s.find("tasks")
    with pytest.raises(StoreError):
        s.set("tasks", "x", {})


def test_docket_works_end_to_end_on_firestore():
    store = FirestoreStore(FakeFirestore(), Auth(), "p", "docket")
    admin, lee = make(store, "admin@school.org"), make(store, "lee@school.org")
    team = admin.post("/api/teams", {"name": "IT", "group": "it@school.org"}).json["id"]
    assert lee.post("/api/projects", {"team": team, "key": "SYS", "name": "Systems"}).status_code == 201
    for title in ("One", "Two"):
        assert lee.post("/api/tasks", {"project": "SYS", "title": title, "due": "2027-01-04"}).status_code == 201
    lee.post("/api/tasks/SYS-1/comments", {"body": "Started"})
    assert lee.patch("/api/tasks/SYS-1", {"status": "done"}).status_code == 200
    assert {t["key"]: t["status"] for t in lee.get("/api/projects/SYS?done=1").json["tasks"]} == {"SYS-1": "done", "SYS-2": "todo"}
    assert lee.get("/api/projects/SYS/dashboard").json["stats"]["done"] == 1
    # A task of your own, outside any project, opens too (its lookup asks for a null project).
    mine = lee.post("/api/tasks", {"title": "Investigate devices"})
    assert mine.status_code == 201
    key = mine.json["task"]["key"]
    got = lee.get(f"/api/tasks/{key}")
    assert got.status_code == 200 and got.json["task"]["title"] == "Investigate devices"


def test_values_survive_the_trip():
    long = {"timestampValue": "2026-12-24T16:42:01.123456789Z"}   # Firestore keeps nanoseconds
    assert decode(long) == datetime(2026, 12, 24, 16, 42, 1, 123456, tzinfo=timezone.utc)
    with pytest.raises(StoreError):
        encode(object())


# --- Teams made from a Google Group ---------------------------------------------------------------


def test_google_groups_are_read_page_by_page_and_failures_deny():
    calls = []

    class Http:
        broken = False

        def get(self, url, params=None, **kw):
            calls.append(url)
            if self.broken:
                return Answer(403, {})
            if url.endswith("groups:lookup"):
                return Answer(200, {"name": "groups/g1"})
            if not params.get("pageToken"):
                return Answer(200, {"memberships": [{"type": "USER", "preferredMemberKey": {"id": "Lee@School.org"}},
                                                    {"type": "GROUP", "preferredMemberKey": {"id": "all@school.org"}}],
                                    "nextPageToken": "2"})
            return Answer(200, {"memberships": [{"preferredMemberKey": {"id": "kim@school.org"}}]})

    http = Http()
    groups = GoogleGroups(http, lambda: "t")
    assert groups.members("it@school.org") == ["kim@school.org", "lee@school.org"] and len(calls) == 3
    assert groups.is_member("lee@school.org", "IT@school.org") and len(calls) == 3   # remembered
    http.broken = True
    for _ in range(2):
        with pytest.raises(GroupLookupError):
            groups.is_member("lee@school.org", "ops@school.org")
    assert len(calls) == 4   # asked once, not on every check
