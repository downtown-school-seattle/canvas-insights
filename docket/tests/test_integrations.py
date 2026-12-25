"""Slack and Google Calendar, against fake versions of their APIs."""

import base64
import json
import secrets
from datetime import timedelta
from urllib.parse import parse_qs, urlsplit

import pytest

from docket.integrations import Calendar, Hooks, Slack, TokenBox
from docket.model import Invalid, now
from docket.store import MemoryStore


class Response:
    def __init__(self, status=200, body=None):
        self.status_code = status
        self._body = body if body is not None else {}
        self.content = json.dumps(self._body).encode() if body is not None else b""
        self.headers = {"content-type": "application/json"}

    def json(self):
        return self._body


class FakeHTTP:
    def __init__(self, handler):
        self.handler, self.calls = handler, []

    def request(self, method, url, **kw):
        self.calls.append((method, url, kw))
        return self.handler(method, url, kw)

    def post(self, url, **kw):
        return self.request("POST", url, **kw)

    def get(self, url, **kw):
        return self.request("GET", url, **kw)


TASK = {"id": "t1", "key": "SYS-14", "title": "Renew <cert> & test", "status": "todo", "due": "2026-12-09",
        "assignee": "kim@school.org"}
OPEN = {"key": "SYS", "visibility": "staff", "team": {"slack": "#it"}}
PRIVATE = {"key": "HR", "visibility": "private", "team": {"slack": "#it"}}


def slack_and_calls():
    def handler(method, url, kw):
        if url.endswith("users.lookupByEmail"):
            known = {"kim@school.org": "U1"}
            email = kw["params"]["email"]
            return Response(200, {"ok": email in known, "user": {"id": known.get(email)}})
        return Response(200, {"ok": True})
    http = FakeHTTP(handler)
    return Slack("xoxb-test", session=http), http


def test_slack_posts_to_channels_for_open_projects_only_and_escapes():
    slack, http = slack_and_calls()
    hooks = Hooks(slack, None, "https://docket.example/", lambda a: a.split("@")[0].title())
    hooks.on("task_created", task=TASK, project=OPEN, actor="lee@school.org")
    hooks.on("task_created", task={**TASK, "key": "HR-1"}, project=PRIVATE, actor="lee@school.org")
    posts = [c for c in http.calls if c[1].endswith("chat.postMessage")]
    assert len(posts) == 1
    message = posts[0][2]["json"]
    assert message["channel"] == "#it"
    assert "<https://docket.example/t/SYS-14|SYS-14 Renew &lt;cert&gt; &amp; test>" in message["text"]


def test_slack_dms_people_in_slack_and_skips_guests():
    slack, http = slack_and_calls()
    hooks = Hooks(slack, None, "https://docket.example", lambda a: a)
    hooks.on("notified", to="kim@school.org", text="Lee assigned you SYS-14", task=TASK, kind="assigned")
    hooks.on("notified", to="rosa@northbuild.com", text="Lee assigned you SYS-14", task=TASK, kind="assigned")
    dms = [c[2]["json"] for c in http.calls if c[1].endswith("chat.postMessage")]
    assert [d["channel"] for d in dms] == ["U1"]
    assert dms[0]["text"].startswith("Lee assigned you SYS-14: <https://docket.example/t/SYS-14|")


def test_slack_messages_follow_each_persons_choices():
    slack, http = slack_and_calls()
    prefs = {"kim@school.org": {"slack_prefs": {"assigned": False, "comment": True}}}
    hooks = Hooks(slack, None, "https://d", lambda a: a, people=prefs.get)
    hooks.on("notified", to="kim@school.org", text="Lee assigned you SYS-14", task=TASK, kind="assigned")
    hooks.on("notified", to="kim@school.org", text="Lee commented on SYS-14", task=TASK, kind="comment", detail="Done <now>")
    dms = [c[2]["json"]["text"] for c in http.calls if c[1].endswith("chat.postMessage")]
    assert len(dms) == 1 and dms[0].endswith("\n>Done &lt;now&gt;")
    prefs["kim@school.org"]["slack_prefs"]["off"] = True
    hooks.on("notified", to="kim@school.org", text="Lee commented on SYS-14", task=TASK, kind="comment")
    assert len([c for c in http.calls if c[1].endswith("chat.postMessage")]) == 1


def test_a_failing_hook_never_breaks_saving():
    def broken(method, url, kw):
        raise ConnectionError("Slack is down")
    hooks = Hooks(Slack("x", session=FakeHTTP(broken)), None, "https://d", lambda a: a)
    hooks.on("task_created", task=TASK, project=OPEN, actor="lee@school.org")  # no exception


def test_token_box_binds_tokens_to_their_owner():
    box = TokenBox(base64.b64encode(secrets.token_bytes(32)).decode())
    sealed = box.seal("refresh-123", "kim@school.org")
    assert "refresh-123" not in sealed
    assert box.open(sealed, "kim@school.org") == "refresh-123"
    with pytest.raises(Exception):
        box.open(sealed, "lee@school.org")
    with pytest.raises(ValueError):
        TokenBox(base64.b64encode(b"short").decode())


def id_token(email, verified=True):
    claims = base64.urlsafe_b64encode(json.dumps({"email": email, "email_verified": verified}).encode()).decode().rstrip("=")
    return f"h.{claims}.sig"


class FakeGoogle:
    def __init__(self, scope=Calendar.SCOPE, email="kim@school.org"):
        self.email = email
        self.scope, self.events, self.calendars, self.revoked = scope, {}, [], []

    def __call__(self, method, url, kw):
        if url == Calendar.TOKEN:
            data = kw["data"]
            if data["grant_type"] == "authorization_code":
                return Response(200, {"access_token": "a1", "refresh_token": "r1", "expires_in": 3600, "scope": self.scope,
                                      "id_token": id_token(self.email)})
            return Response(200, {"access_token": "a2", "expires_in": 3600})
        if url == Calendar.REVOKE:
            self.revoked.append(kw["data"]["token"])
            return Response(200, {})
        path = url.replace(Calendar.API, "")
        if method == "POST" and path == "/calendars":
            self.calendars.append(kw["json"]["summary"])
            return Response(200, {"id": "cal1"})
        if path.startswith("/calendars/cal1/events"):
            event_id = path.rsplit("/", 1)[-1]
            if method == "PUT":
                if event_id not in self.events:
                    return Response(404, {})
                self.events[event_id] = kw["json"]
                return Response(200, kw["json"])
            if method == "POST":
                self.events[kw["json"]["id"]] = kw["json"]
                return Response(200, kw["json"])
            if method == "DELETE":
                return Response(204) if self.events.pop(event_id, None) else Response(404, {})
        if method == "DELETE" and path == "/calendars/cal1":
            return Response(204)
        return Response(500, {})


def make_calendar(google):
    store = MemoryStore()
    box = TokenBox(base64.b64encode(secrets.token_bytes(32)).decode())
    return Calendar(store, "client", "secret", box, session=FakeHTTP(google)), store


def connect(cal, who="kim@school.org"):
    url = cal.start(who, "https://docket.example/calendar/callback")
    assert "calendar.app.created" in url and "access_type=offline" in url
    state = url.split("state=")[1].split("&")[0]
    assert cal.finish(state, "code") == who


def test_calendar_connect_creates_its_own_calendar_and_stores_the_token_sealed():
    google = FakeGoogle()
    cal, store = make_calendar(google)
    connect(cal)
    assert google.calendars == ["Docket"] and cal.connected("kim@school.org")
    assert store.get("calendar_links", "kim@school.org")["token"] != "r1"


def test_calendar_refuses_someone_elses_account_or_an_old_sign_in():
    # Lee sends Kim the link Google gave Lee, and Kim signs in: Kim's account must not end up connected to Lee.
    google = FakeGoogle(email="kim@school.org")
    cal, store = make_calendar(google)
    state = cal.start("lee@school.org", "https://d/cb").split("state=")[1].split("&")[0]
    with pytest.raises(Invalid):
        cal.finish(state, "code")
    assert google.revoked == ["r1"] and not cal.connected("lee@school.org") and not cal.connected("kim@school.org")
    with pytest.raises(Invalid):
        cal.finish(state, "code")  # and each link works once
    state = cal.start("kim@school.org", "https://d/cb").split("state=")[1].split("&")[0]
    store.update("oauth_states", state, {"at": now() - timedelta(minutes=20)})
    for old in (state, "", "../people/kim@school.org"):
        with pytest.raises(Invalid):
            cal.finish(old, "code")


def test_calendar_refuses_and_revokes_a_too_narrow_grant():
    google = FakeGoogle(scope="openid")
    cal, _ = make_calendar(google)
    with pytest.raises(Invalid):
        connect(cal)
    assert google.revoked == ["r1"] and not cal.connected("kim@school.org")


def test_due_dates_follow_the_task_between_calendars():
    google = FakeGoogle()
    cal, _ = make_calendar(google)
    connect(cal)
    hooks = Hooks(None, cal, "https://docket.example", lambda a: a)
    hooks.on("task_created", task=TASK, project=OPEN, actor="lee@school.org")
    event = google.events[Calendar.event_id("t1")]
    assert event["start"] == {"date": "2026-12-09"} and event["end"] == {"date": "2026-12-10"}
    assert event["summary"] == "SYS-14 Renew <cert> & test"
    moved = {**TASK, "due": "2026-12-11"}
    hooks.on("task_changed", before=TASK, task=moved, project=OPEN, actor="lee@school.org")
    assert google.events[Calendar.event_id("t1")]["start"] == {"date": "2026-12-11"}
    hooks.on("task_changed", before=moved, task={**moved, "status": "done"}, project=OPEN, actor="kim@school.org")
    assert google.events == {}


def test_disconnect_revokes_and_forgets():
    google = FakeGoogle()
    cal, store = make_calendar(google)
    connect(cal)
    cal.disconnect("kim@school.org", remove_calendar=True)
    assert google.revoked == ["r1"] and not cal.connected("kim@school.org")


# --- Google Docs made from tasks -------------------------------------------------------

class FakeDrive(FakeGoogle):
    def __init__(self, scope=f"{Calendar.SCOPE} {Calendar.DRIVE_SCOPE}", folder_gone=False, bad_url=False):
        super().__init__(scope)
        self.files, self.shares, self.folder_gone, self.bad_url = [], [], folder_gone, bad_url

    def __call__(self, method, url, kw):
        if url.startswith(Calendar.DRIVE):
            path = url.replace(Calendar.DRIVE, "")
            if method == "GET" and path.startswith("/files?"):
                self.searched = parse_qs(urlsplit(url).query)
                return Response(200, {"files": [
                    {"id": "doc12345678", "name": "Wifi plan", "mimeType": "application/vnd.google-apps.document",
                     "webViewLink": "https://docs.google.com/document/d/doc12345678/edit", "shared": True,
                     "owners": [{"emailAddress": "lee@school.org"}]},
                    {"id": "bad12345678", "name": "Odd", "webViewLink": "https://evil.example/x"}]})
            if method == "GET" and path.startswith("/files/"):
                fid = path.split("/")[2].split("?")[0]
                if fid != "doc12345678":
                    return Response(404, {})
                return Response(200, {"id": fid, "name": "Wifi plan", "mimeType": "application/vnd.google-apps.document",
                                      "webViewLink": "https://docs.google.com/document/d/doc12345678/edit", "shared": False})
            if path.startswith("/files?"):
                body = kw["json"]
                if body["mimeType"].endswith("folder"):
                    return Response(200, {"id": "folder1"})
                if self.folder_gone and body.get("parents"):
                    self.folder_gone = False
                    return Response(404, {})
                self.files.append(body)
                link = "https://evil.example/x" if self.bad_url else f"https://docs.google.com/document/d/f{len(self.files)}/edit"
                return Response(200, {"id": f"f{len(self.files)}", "webViewLink": link})
            if "/permissions" in path:
                if kw["json"]["emailAddress"].endswith("@northbuild.com"):
                    return Response(403, {})
                self.shares.append((path.split("/")[2], kw["json"]["emailAddress"], kw["json"]["role"]))
                return Response(200, {"id": "p"})
        return super().__call__(method, url, kw)


def test_connecting_asks_for_calendar_own_files_and_file_names_only():
    google = FakeDrive()
    cal, _ = make_calendar(google)
    scopes = parse_qs(urlsplit(cal.start("kim@school.org", "https://d/cb")).query)["scope"][0].split()
    assert sorted(scopes) == sorted(["openid", "email", Calendar.SCOPE, Calendar.DRIVE_SCOPE, Calendar.SEARCH_SCOPE])
    assert "drive.metadata.readonly" in Calendar.SEARCH_SCOPE  # names and links, never contents
    connect(cal)
    assert cal.can_make_files("kim@school.org") and cal.syncs_calendar("kim@school.org")
    assert not cal.can_search("kim@school.org")  # this fake Google didn't grant search


def test_searching_drive_lists_only_google_links():
    google = FakeDrive(scope=f"{Calendar.SCOPE} {Calendar.DRIVE_SCOPE} {Calendar.SEARCH_SCOPE}")
    cal, _ = make_calendar(google)
    connect(cal)
    found = cal.search_files("kim@school.org", "kim's  wifi")
    assert [f["id"] for f in found] == ["doc12345678"]  # the odd address is dropped
    q = google.searched["q"][0]
    assert "name contains 'kim\\'s'" in q and "name contains 'wifi'" in q and "trashed = false" in q
    assert google.searched["orderBy"] == ["modifiedTime desc"]
    cal.search_files("kim@school.org", "")
    assert google.searched["orderBy"] == ["viewedByMeTime desc"] and "name contains" not in google.searched["q"][0]
    assert cal.drive_file("kim@school.org", "doc12345678")["shared"] is False
    with pytest.raises(Invalid):
        cal.drive_file("kim@school.org", "gone12345678")
    with pytest.raises(Invalid):
        cal.drive_file("kim@school.org", "../../files")


def test_searching_needs_the_permission():
    google = FakeDrive()
    cal, _ = make_calendar(google)
    connect(cal)
    with pytest.raises(Invalid):
        cal.search_files("kim@school.org", "wifi")


def test_allowing_only_files_skips_the_calendar():
    google = FakeDrive(scope=Calendar.DRIVE_SCOPE)
    cal, _ = make_calendar(google)
    connect(cal)
    assert google.calendars == [] and cal.can_make_files("kim@school.org") and not cal.syncs_calendar("kim@school.org")
    Hooks(None, cal, "https://d", lambda a: a).on("task_created", task=TASK, project=OPEN, actor="lee@school.org")
    assert google.events == {}  # no calendar permission, so nothing is put on one


def test_files_go_in_the_docket_folder_and_are_shared():
    google = FakeDrive()
    cal, _ = make_calendar(google)
    connect(cal)
    made = cal.create_file("kim@school.org", "doc", "SYS-14 Renew", "Made from SYS-14")
    assert made == {"id": "f1", "url": "https://docs.google.com/document/d/f1/edit"}
    assert google.files[0]["parents"] == ["folder1"] and google.files[0]["mimeType"].endswith("document")
    done, failed = cal.share("kim@school.org", "f1", [("lee@school.org", "writer"), ("rosa@northbuild.com", "commenter")])
    assert done == 1 and failed == ["rosa@northbuild.com"]
    assert google.shares == [("f1", "lee@school.org", "writer")]


def test_a_deleted_folder_or_odd_answer_is_handled():
    google = FakeDrive(folder_gone=True)
    cal, store = make_calendar(google)
    connect(cal)
    cal.create_file("kim@school.org", "sheet", "x", "y")  # folder gone: made at the top instead
    assert "parents" not in google.files[0] and store.get("calendar_links", "kim@school.org")["folder_id"] is None
    google.bad_url = True
    with pytest.raises(RuntimeError):
        cal.create_file("kim@school.org", "doc", "x", "y")
    with pytest.raises(Invalid):
        cal.create_file("kim@school.org", "pdf", "x", "y")


def test_files_need_the_files_permission():
    cal, _ = make_calendar(FakeGoogle())  # calendar only
    connect(cal)
    assert not cal.can_make_files("kim@school.org")
    with pytest.raises(Invalid):
        cal.create_file("kim@school.org", "doc", "x", "y")



# --- Email ---------------------------------------------------------------

class FakeMail:
    title = "Docket"

    def __init__(self):
        self.queued = []

    def queue(self, to, subject, body):
        self.queued.append((to, subject, body))
        return str(len(self.queued))


def test_emails_follow_each_persons_choices():
    mail = FakeMail()
    prefs = {"kim@school.org": {"email_prefs": {"comment": True}}, "lee@school.org": {"email_prefs": {"off": True}}}
    hooks = Hooks(None, None, "https://insights.example/docket", lambda a: a, mailer=mail, people=prefs.get)
    hooks.on("notified", to="kim@school.org", text="Lee commented on SYS-14", task=TASK, kind="comment", detail="Looks good")
    hooks.on("notified", to="lee@school.org", text="Kim assigned you SYS-14", task=TASK, kind="assigned")
    hooks.on("notified", to="ray@school.org", text="Kim finished SYS-14", task=TASK, kind="done")  # off by default
    [(to, subject, body)] = mail.queued
    assert to == "kim@school.org" and subject.startswith("[Docket] Lee commented on SYS-14")
    assert "> Looks good" in body and "https://insights.example/docket/t/SYS-14" in body and "/settings/notifications" in body
