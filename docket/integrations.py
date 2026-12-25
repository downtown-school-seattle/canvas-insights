"""Slack messages, Google Calendar sync, Google Docs made from tasks, and which
notifications also come by email. Each is off until an admin sets it up, and
bridge.py decides which are on.

Slack: Docket posts through the Slack app Insights is connected to. It writes
in a team's channel when a task in an open project is created or finished
(the app has to be invited to the channel), and sends direct messages when
someone is assigned or mentioned. Private projects never post to channels.

Google (DOCKET_GOOGLE_CLIENT_ID and DOCKET_GOOGLE_CLIENT_SECRET): each person
connects their own Google account once, for:
- Calendar: a calendar called Docket in their Google Calendar, with an all-day
  event on the due date of each open task assigned to them.
- Files: a new Google Doc, Sheet or Slides from a task, uploads into their
  Drive (in a folder called Docket), and finding a file in Drive to attach.
Docket can manage calendars and files it made itself, and see the names and
links of other files, never what's in them. Each person's permission is
stored encrypted with a key derived from Insights' session secret, and
Disconnect revokes it.

Email: queued through Insights' own outbox (bridge.Mail).

A failure in any of these never stops the change being saved; it's logged.
"""

from __future__ import annotations

import base64
import hashlib
import json as jsonlib
import logging
import re
import secrets
from datetime import timedelta, timezone
from urllib.parse import urlencode

import requests
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from . import dates
from .model import Invalid, assignees_of, now

log = logging.getLogger(__name__)


def _slack_escape(value: str) -> str:
    return value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


class Slack:
    API = "https://slack.com/api/"

    def __init__(self, token: str, session=None, timeout: float = 4):
        self.token, self.timeout = token, timeout
        self.session = session or requests.Session()
        self._ids: dict[str, str | None] = {}

    def _call(self, method: str, **payload) -> dict:
        r = self.session.post(self.API + method, json=payload, timeout=self.timeout,
                              headers={"Authorization": f"Bearer {self.token}"})
        body = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
        if not body.get("ok"):
            raise RuntimeError(f"Slack {method} failed: {body.get('error', r.status_code)}")
        return body

    def post(self, channel: str, message: str) -> None:
        self._call("chat.postMessage", channel=channel, text=message, unfurl_links=False)

    def dm(self, address: str, message: str) -> bool:
        if address not in self._ids:
            r = self.session.get(self.API + "users.lookupByEmail", params={"email": address}, timeout=self.timeout,
                                 headers={"Authorization": f"Bearer {self.token}"})
            body = r.json() if r.status_code == 200 else {}
            self._ids[address] = (body.get("user") or {}).get("id") if body.get("ok") else None
        user_id = self._ids[address]
        if not user_id:
            return False  # not in this Slack, e.g. a guest
        self._call("chat.postMessage", channel=user_id, text=message, unfurl_links=False)
        return True


class TokenBox:
    """Encrypts each person's Google permission so the database alone is useless."""

    def __init__(self, key_b64: str):
        key = base64.b64decode(key_b64)
        if len(key) != 32:
            raise ValueError("the key must be 32 bytes, base64-encoded")
        self._aes = AESGCM(key)

    def seal(self, value: str, who: str) -> str:
        nonce = secrets.token_bytes(12)
        return base64.b64encode(nonce + self._aes.encrypt(nonce, value.encode(), who.encode())).decode()

    def open(self, sealed: str, who: str) -> str:
        raw = base64.b64decode(sealed)
        return self._aes.decrypt(raw[:12], raw[12:], who.encode()).decode()


FILE_KINDS = {"doc": ("application/vnd.google-apps.document", "Google Doc"),
              "sheet": ("application/vnd.google-apps.spreadsheet", "Google Sheet"),
              "slides": ("application/vnd.google-apps.presentation", "Google Slides")}
MAX_SHARES = 60  # people a new file is shared with at once; more can ask for access in Drive


class Calendar:
    """A person's Google connection: their Docket calendar, and files Docket makes for them."""

    AUTH = "https://accounts.google.com/o/oauth2/v2/auth"
    TOKEN = "https://oauth2.googleapis.com/token"
    REVOKE = "https://oauth2.googleapis.com/revoke"
    API = "https://www.googleapis.com/calendar/v3"
    DRIVE = "https://www.googleapis.com/drive/v3"
    SCOPE = "https://www.googleapis.com/auth/calendar.app.created"
    DRIVE_SCOPE = "https://www.googleapis.com/auth/drive.file"
    # Names and links of files the person can already open, so they can find one to attach.
    # Not their contents, and not a way to change or share them.
    SEARCH_SCOPE = "https://www.googleapis.com/auth/drive.metadata.readonly"

    def __init__(self, store, client_id: str, client_secret: str, box: TokenBox, session=None, timeout: float = 6):
        self.store, self.client_id, self.client_secret, self.box = store, client_id, client_secret, box
        self.session = session or requests.Session()
        self.timeout = timeout
        self._access: dict[str, tuple[str, float]] = {}

    # Connecting

    def start(self, who: str, redirect_uri: str) -> str:
        state = secrets.token_urlsafe(24)
        self.store.set("oauth_states", state, {"email": who, "at": now(), "redirect_uri": redirect_uri})
        return self.AUTH + "?" + urlencode({
            "client_id": self.client_id, "redirect_uri": redirect_uri, "response_type": "code",
            "scope": f"openid email {self.SCOPE} {self.DRIVE_SCOPE} {self.SEARCH_SCOPE}", "access_type": "offline", "prompt": "consent", "state": state,
            "login_hint": who, "include_granted_scopes": "false"})

    def finish(self, state: str, code: str) -> str:
        """Connect the account Google sent back. Returns whose it is: the person who
        started, and only if the Google account is theirs too (this page has no
        sign-in of its own to check, and nobody should be able to talk a colleague
        into connecting the colleague's account to them)."""
        state = state if re.fullmatch(r"[A-Za-z0-9_-]{20,80}", state or "") else ""
        saved = self.store.get("oauth_states", state) if state else None
        if saved:
            self.store.delete("oauth_states", state)
        if not saved or (now() - _aware(saved["at"])).total_seconds() > 600:
            raise Invalid("That sign-in link has expired. Go back to Docket and connect again.")
        who = saved["email"]
        r = self.session.post(self.TOKEN, timeout=self.timeout, data={
            "code": code, "client_id": self.client_id, "client_secret": self.client_secret,
            "redirect_uri": saved["redirect_uri"], "grant_type": "authorization_code"})
        body = r.json()
        if r.status_code != 200 or "refresh_token" not in body:
            raise Invalid("Google didn't confirm the connection. Try again.")
        account = _id_token_email(body.get("id_token", ""))
        if account != who:
            self._revoke(body["refresh_token"])
            raise Invalid(f"That Google account isn't {who}, the one Docket knows you by. Go back to Docket, connect again "
                          "and choose your school account.")
        granted = [x for x in (self.SCOPE, self.DRIVE_SCOPE, self.SEARCH_SCOPE) if x in body.get("scope", "").split()]
        if not set(granted) & {self.SCOPE, self.DRIVE_SCOPE}:
            self._revoke(body["refresh_token"])
            raise Invalid("Docket needs permission for its own calendar or its own files. Try again and allow one.")
        self._access[who] = (body["access_token"], now().timestamp() + int(body.get("expires_in", 3000)) - 60)
        existing = self.store.get("calendar_links", who) or {}
        calendar_id = existing.get("calendar_id")
        if not calendar_id and self.SCOPE in granted:
            made = self._api("POST", "/calendars", who, token=body["access_token"], json={
                "summary": "Docket", "description": "Due dates of tasks assigned to you in Docket.",
                "timeZone": str(dates.school_tz())})
            calendar_id = made["id"]
        self.store.set("calendar_links", who, {"token": self.box.seal(body["refresh_token"], who),
                                               "calendar_id": calendar_id, "scopes": granted,
                                               "folder_id": existing.get("folder_id"), "connected": now()})
        return who

    def connected(self, who: str) -> bool:
        return self.store.get("calendar_links", who) is not None

    def _has(self, link: dict | None, scope: str) -> bool:
        # Links made before Docs existed only ever had the calendar permission.
        return bool(link) and scope in link.get("scopes", [self.SCOPE])

    def syncs_calendar(self, who: str) -> bool:
        return self._has(self.store.get("calendar_links", who), self.SCOPE)

    def can_make_files(self, who: str) -> bool:
        return self._has(self.store.get("calendar_links", who), self.DRIVE_SCOPE)

    def can_search(self, who: str) -> bool:
        return self._has(self.store.get("calendar_links", who), self.SEARCH_SCOPE)

    FILE_FIELDS = "id,name,mimeType,webViewLink,modifiedTime,shared,owners(displayName,emailAddress)"

    def search_files(self, who: str, words: str, limit: int = 20) -> list[dict]:
        """Files in the person's Drive (and shared drives) whose names contain the words,
        newest first; with no words, the ones they opened most recently."""
        if not self.can_search(who):
            raise Invalid("Connect Google again in Docket's Settings and allow Docket to search your Drive.")
        q = "trashed = false and mimeType != 'application/vnd.google-apps.folder'"
        words = " ".join(str(words or "").split())[:100]
        for word in words.split(" ")[:6] if words else []:
            q += " and name contains '" + word.replace("\\", "\\\\").replace("'", "\\'") + "'"
        params = urlencode({"q": q, "fields": f"files({self.FILE_FIELDS})", "pageSize": limit,
                            "orderBy": "modifiedTime desc" if words else "viewedByMeTime desc",
                            "corpora": "allDrives", "includeItemsFromAllDrives": "true", "supportsAllDrives": "true"})
        found = self._drive("GET", "/files?" + params, who).get("files", [])
        return [f for f in (self._file(x) for x in found) if f]

    def drive_file(self, who: str, file_id: str) -> dict:
        """One file the person can open, by its Drive ID (as search returned it)."""
        if not self.can_search(who):
            raise Invalid("Connect Google again in Docket's Settings and allow Docket to search your Drive.")
        if not re.fullmatch(r"[A-Za-z0-9_-]{10,200}", str(file_id or "")):
            raise Invalid("Choose a file from the list.")
        try:
            found = self._file(self._drive("GET", f"/files/{file_id}?fields={self.FILE_FIELDS}&supportsAllDrives=true", who))
        except LookupError:
            found = None
        if not found:
            raise Invalid("That file isn't in your Drive any more, or you can't open it.")
        return found

    @staticmethod
    def _file(f: dict) -> dict | None:
        url = f.get("webViewLink") or ""
        if not f.get("id") or not url.startswith(("https://docs.google.com/", "https://drive.google.com/")):
            return None
        owner = (f.get("owners") or [{}])[0]
        return {"id": f["id"], "name": str(f.get("name") or "File")[:200], "mime": str(f.get("mimeType") or "")[:100],
                "url": url, "modified": f.get("modifiedTime"), "shared": bool(f.get("shared")),
                "owner": owner.get("emailAddress") or owner.get("displayName") or ""}

    def disconnect(self, who: str, remove_calendar: bool) -> None:
        link = self.store.get("calendar_links", who)
        if not link:
            return
        try:
            refresh = self._refresh_token(who, link)
        except LookupError:
            return
        if remove_calendar and link.get("calendar_id"):
            try:
                self._api("DELETE", f"/calendars/{link['calendar_id']}", who)
            except Exception as e:  # still revoke and forget below
                log.warning("calendar: couldn't remove calendar for %s: %s", who, e)
        self._revoke(refresh)
        self.store.delete("calendar_links", who)
        self._access.pop(who, None)

    def _revoke(self, token: str) -> None:
        try:
            self.session.post(self.REVOKE, data={"token": token}, timeout=self.timeout)
        except requests.RequestException as e:
            log.warning("calendar: revoke failed: %s", e)

    # Events

    @staticmethod
    def event_id(task_id: str) -> str:
        # Calendar event ids use 0-9 and a-v; hex digits fit.
        return "dk" + hashlib.sha256(task_id.encode()).hexdigest()[:40]

    def put(self, who: str, task: dict, url: str) -> None:
        link = self.store.get("calendar_links", who)
        if not self._has(link, self.SCOPE) or not link.get("calendar_id") or not task.get("due"):
            return
        due = dates.parse(task["due"])
        event = {"id": self.event_id(task["id"]), "summary": f"{task['key']} {task['title']}",
                 "description": f"{url}\n\nAdded by Docket. Change the date in Docket; changes here are overwritten.",
                 "start": {"date": due.isoformat()}, "end": {"date": (due + timedelta(days=1)).isoformat()},
                 "transparency": "transparent", "source": {"title": "Docket", "url": url}}
        path = f"/calendars/{link['calendar_id']}/events"
        try:
            self._api("PUT", f"{path}/{event['id']}", who, json=event)
        except LookupError:
            self._api("POST", path, who, json=event)

    def remove(self, who: str, task_id: str) -> None:
        link = self.store.get("calendar_links", who)
        if not self._has(link, self.SCOPE) or not link.get("calendar_id"):
            return
        try:
            self._api("DELETE", f"/calendars/{link['calendar_id']}/events/{self.event_id(task_id)}", who)
        except LookupError:
            pass

    # Files

    def create_file(self, who: str, kind: str, name: str, description: str) -> dict:
        """Make a Google Doc, Sheet or Slides in the person's Drive, in their Docket folder.
        Returns {"id", "url"}."""
        if kind not in FILE_KINDS:
            raise Invalid("Choose a Doc, Sheet or Slides.")
        if not self.can_make_files(who):
            raise Invalid("Connect your Google account in Settings first, and allow Docket to make files.")
        body = {"name": name[:200], "mimeType": FILE_KINDS[kind][0], "description": description[:1000]}
        folder = self._folder(who)
        if folder:
            body["parents"] = [folder]
        try:
            made = self._drive("POST", "/files?fields=id,webViewLink", who, json=body)
        except LookupError:  # they deleted the Docket folder: make the file at the top, and a new folder next time
            self.store.update("calendar_links", who, {"folder_id": None})
            body.pop("parents", None)
            made = self._drive("POST", "/files?fields=id,webViewLink", who, json=body)
        url = made.get("webViewLink") or ""
        if not url.startswith(("https://docs.google.com/", "https://drive.google.com/")):
            raise RuntimeError("Drive returned an unexpected address for the new file")
        return {"id": made["id"], "url": url}

    UPLOAD = "https://www.googleapis.com/upload/drive/v3/files"

    def upload_file(self, who: str, name: str, mime: str, data: bytes, description: str) -> dict:
        """Put a file from someone's computer in their Drive's Docket folder. Returns {"id", "url"}."""
        if not self.can_make_files(who):
            raise Invalid("Connect your Google account in Settings first, and allow Docket to make files.")
        meta = {"name": name[:200], "description": description[:1000]}
        folder = self._folder(who)
        if folder:
            meta["parents"] = [folder]
        boundary = "docket" + secrets.token_hex(12)
        body = (f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n{jsonlib.dumps(meta)}\r\n"
                f"--{boundary}\r\nContent-Type: {mime}\r\n\r\n").encode() + data + f"\r\n--{boundary}--".encode()
        r = self.session.post(self.UPLOAD + "?uploadType=multipart&fields=id,webViewLink", data=body,
                              timeout=max(self.timeout, 60), headers={"Authorization": f"Bearer {self._token(who)}",
                                                                      "Content-Type": f"multipart/related; boundary={boundary}"})
        if r.status_code >= 300:
            raise RuntimeError(f"Drive upload: HTTP {r.status_code}")
        made = r.json()
        url = made.get("webViewLink") or ""
        if not url.startswith(("https://docs.google.com/", "https://drive.google.com/")):
            raise RuntimeError("Drive returned an unexpected address for the uploaded file")
        return {"id": made["id"], "url": url}

    def _folder(self, who: str) -> str | None:
        """The person's "Docket" folder in their Drive, made once. Best effort: files go in
        the top of their Drive if it can't be made."""
        link = self.store.get("calendar_links", who) or {}
        if link.get("folder_id"):
            return link["folder_id"]
        try:
            made = self._drive("POST", "/files?fields=id", who, json={
                "name": "Docket", "mimeType": "application/vnd.google-apps.folder",
                "description": "Files made from tasks in Docket."})
        except Exception as e:
            log.warning("drive: couldn't make the Docket folder for %s: %s", who, e)
            return None
        self.store.update("calendar_links", who, {"folder_id": made["id"]})
        return made["id"]

    def share(self, who: str, file_id: str, people: list[tuple[str, str]]) -> tuple[int, list[str]]:
        """Share a file Docket made with (email, role) pairs, role being writer, commenter or
        reader. Returns how many were shared and who couldn't be (for example, someone
        outside the school when the school's Drive doesn't allow it)."""
        done, failed = 0, []
        for address, role in people[:MAX_SHARES]:
            try:
                self._drive("POST", f"/files/{file_id}/permissions?sendNotificationEmail=false", who,
                            json={"type": "user", "role": role, "emailAddress": address})
                done += 1
            except Exception as e:
                log.warning("drive: couldn't share %s with %s: %s", file_id, address, e)
                failed.append(address)
        failed += [a for a, _ in people[MAX_SHARES:]]
        return done, failed

    def _drive(self, method: str, path: str, who: str, json=None) -> dict:
        r = self.session.request(method, self.DRIVE + path, json=json, timeout=self.timeout,
                                 headers={"Authorization": f"Bearer {self._token(who)}"})
        if r.status_code in (404, 410):
            raise LookupError(path)
        if r.status_code >= 300:
            raise RuntimeError(f"Drive {method}: HTTP {r.status_code}")
        return r.json() if r.content else {}

    def _refresh_token(self, who: str, link: dict) -> str:
        try:
            return self.box.open(link["token"], who)
        except InvalidTag:  # Insights' session secret was changed: they connect again
            self.store.delete("calendar_links", who)
            raise LookupError("the saved permission can't be read any more") from None

    def _token(self, who: str) -> str:
        cached = self._access.get(who)
        if cached and cached[1] > now().timestamp():
            return cached[0]
        link = self.store.get("calendar_links", who)
        if not link:
            raise LookupError("not connected")
        r = self.session.post(self.TOKEN, timeout=self.timeout, data={
            "client_id": self.client_id, "client_secret": self.client_secret,
            "refresh_token": self._refresh_token(who, link), "grant_type": "refresh_token"})
        body = r.json()
        if r.status_code == 400 and body.get("error") == "invalid_grant":
            self.store.delete("calendar_links", who)  # they revoked it in their Google account
            raise LookupError("permission was withdrawn")
        if r.status_code != 200:
            raise RuntimeError(f"token refresh failed: HTTP {r.status_code}")
        self._access[who] = (body["access_token"], now().timestamp() + int(body.get("expires_in", 3000)) - 60)
        return body["access_token"]

    def _api(self, method: str, path: str, who: str, token: str | None = None, json=None) -> dict:
        r = self.session.request(method, self.API + path, json=json, timeout=self.timeout,
                                 headers={"Authorization": f"Bearer {token or self._token(who)}"})
        if r.status_code in (404, 410):
            raise LookupError(path)
        if r.status_code >= 300:
            raise RuntimeError(f"Calendar {method} {path.split('/')[1]}: HTTP {r.status_code}")
        return r.json() if r.content else {}


def _aware(when):
    return when if when.tzinfo else when.replace(tzinfo=timezone.utc)


class Hooks:
    """Turns Docket's events into Slack messages and calendar updates."""

    def __init__(self, slack: Slack | None, calendar: Calendar | None, base_url: str, names, mailer=None,
                 people=None):
        self.slack, self.calendar, self.base_url, self.names = slack, calendar, base_url.rstrip("/"), names
        self.mailer, self.people = mailer, people or (lambda address: None)
        self.quiet = False           # while several tasks are made or moved at once (Docket.in_bulk)
        self.queued: list[str] = []  # emails to send once the page has answered

    def url(self, task: dict) -> str:
        return f"{self.base_url}/t/{task['key']}"

    def on(self, event: str, **data) -> None:
        try:
            getattr(self, "_" + event)(**data)
        except Exception:
            log.exception("docket: %s hook failed", event)

    def _link(self, task: dict) -> str:
        return f"<{self.url(task)}|{_slack_escape(task['key'] + ' ' + task['title'])}>"

    def _channel(self, project: dict) -> str | None:
        if project.get("visibility") != "staff":
            return None  # private projects never post to a channel
        return (project.get("team") or {}).get("slack")

    def _task_created(self, task, project, actor):
        if self.slack and not self.quiet and (channel := self._channel(project)):
            extra = []
            if assignees_of(task):
                extra.append("Assigned to " + _slack_escape(", ".join(self.names(a) for a in assignees_of(task))))
            if task.get("due"):
                extra.append(f"due {dates.long(task['due'])}")
            self.slack.post(channel, f"{_slack_escape(self.names(actor))} created {self._link(task)}"
                            + (("\n" + " · ".join(extra)) if extra else ""))
        if self.calendar and task["status"] != "done":
            for person in assignees_of(task):
                self.calendar.put(person, task, self.url(task))

    def _task_done(self, task, project, actor):
        if self.slack and (channel := self._channel(project)):
            self.slack.post(channel, f"{_slack_escape(self.names(actor))} finished {self._link(task)}")

    def _assigned(self, task, project, to, actor):
        pass  # a Slack message, if they chose one, comes with the inbox notification (_notified)

    def _mentioned(self, task, project, to, actor, body):
        pass  # likewise

    def _notified(self, to, text, task, kind, detail=""):
        """Every inbox notification: also a Slack message and an email, for each kind
        the person chose. Only called for people who can still see the task."""
        if self.slack:
            chosen = slack_prefs(self.people(to))
            if not chosen["off"] and chosen.get(kind):
                due = f" · due {dates.long(task['due'])}" if kind == "assigned" and task.get("due") else ""
                message = f"{_slack_escape(text)}: {self._link(task)}{due}"
                if detail:
                    quote = _slack_escape(detail[:300] + ("…" if len(detail) > 300 else "")).replace("\n", "\n>")
                    message += "\n>" + quote
                self.slack.dm(to, message)
        if not self.mailer:
            return
        prefs = email_prefs(self.people(to))
        if prefs["off"] or not prefs.get(kind):
            return
        title = self.mailer.title
        body = f"{text}:\n\n{task['key']} {task['title']}\n{self.url(task)}\n"
        if detail:
            body += "\n" + "\n".join("> " + line for line in detail.strip().splitlines()[:40]) + "\n"
        body += (f"\n--\nYou get this because of your email choices in {title}. To change them: "
                 f"{self.base_url}/settings/notifications\n")
        queued = self.mailer.queue(to, f"[{title}] {text}: {task['title']}", body)
        if queued:
            self.queued.append(queued)

    def _reminder(self, task, project, to):
        pass  # the "due" notification carries the Slack message (_notified)

    def _task_deleted(self, task, project, actor):
        if self.calendar:
            for person in assignees_of(task):
                self.calendar.remove(person, task["id"])

    def _task_changed(self, before, task, project, actor):
        if not self.calendar:
            return
        old, new = assignees_of(before), assignees_of(task)
        for person in old:
            if person not in new:
                self.calendar.remove(person, task["id"])
        for person in new:  # everyone it's assigned to has it on their own Docket calendar
            if task.get("due") and task["status"] != "done":
                self.calendar.put(person, task, self.url(task))
            else:
                self.calendar.remove(person, task["id"])


# What people can choose to get by email, and what they get until they choose.
EMAIL_KINDS = [("assigned", "Someone assigns me a task", True),
               ("mentioned", "Someone mentions me in a comment", True),
               ("due", "A task of mine is due tomorrow", True),
               ("comment", "Someone comments on a task I'm watching", False),
               ("done", "A task I'm watching is finished", False)]
EMAIL_DEFAULTS = {k: on for k, _, on in EMAIL_KINDS}


# Slack messages start with what Slack sent before people could choose.
SLACK_DEFAULTS = {"assigned": True, "mentioned": True, "due": True, "comment": False, "done": False}


def slack_prefs(person: dict | None) -> dict:
    saved = (person or {}).get("slack_prefs") or {}
    return {k: bool(saved.get(k, on)) for k, on in SLACK_DEFAULTS.items()} | {"off": bool(saved.get("off"))}


def email_prefs(person: dict | None) -> dict:
    saved = (person or {}).get("email_prefs") or {}
    return {k: bool(saved.get(k, on)) for k, on in EMAIL_DEFAULTS.items()} | {"off": bool(saved.get("off"))}


def _id_token_email(id_token: str) -> str | None:
    """The account's address from the ID token Google's token endpoint just returned to
    us directly over TLS (so, per OpenID Connect, its signature needn't be checked)."""
    try:
        payload = id_token.split(".")[1]
        claims = jsonlib.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    except Exception:
        return None
    address = str(claims.get("email") or "").lower()
    return address if claims.get("email_verified") and "@" in address else None
