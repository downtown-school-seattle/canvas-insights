"""Google Workspace's directory and JumpCloud, for Account changes and Data
retention: reading accounts and groups, and the few changes those pages make.

Google is reached as a Workspace admin the school names, through the same
domain-wide delegation as the accounts check (google.py), one scope at a
time, so each part asks only for what it does:

* reading users: ``admin.directory.user.readonly`` (as the accounts check);
* making, suspending and moving users: ``admin.directory.user``;
* adding and removing group members: ``admin.directory.group.member``;
* handing a former person's Drive files to someone: ``admin.datatransfer``.

Nothing here deletes a Google account except ``delete_user``, which only
Data retention calls, only for accounts suspended longer than the school's
policy, after an admin types the number to confirm (Google keeps a deleted
account restorable for 20 days).

JumpCloud (optional, for schools whose staff accounts start there and flow
to Google) is reached with an API key an admin pastes once; it's sealed
before it's stored, like the Slack token.

Every change either side accepts is noted in the one history of changes
Insights made outside itself (outside.py).
"""

from __future__ import annotations

import secrets
import string
import time
from urllib.parse import quote

from flask import current_app

DIRECTORY = "https://admin.googleapis.com/admin/directory/v1"
TRANSFER = "https://admin.googleapis.com/admin/datatransfer/v1"
READ_USERS = "https://www.googleapis.com/auth/admin.directory.user.readonly"
WRITE_USERS = "https://www.googleapis.com/auth/admin.directory.user"
GROUP_MEMBERS = "https://www.googleapis.com/auth/admin.directory.group.member"
DATA_TRANSFER = "https://www.googleapis.com/auth/admin.datatransfer"
SCOPES = {"read": READ_USERS, "users": WRITE_USERS, "groups": GROUP_MEMBERS, "transfer": DATA_TRANSFER}
USER_FIELDS = ("nextPageToken,users(id,primaryEmail,name/fullName,name/givenName,name/familyName,suspended,archived,"
               "orgUnitPath,lastLoginTime,creationTime,recoveryEmail)")

JUMPCLOUD = "https://console.jumpcloud.com/api"


class DirectoryError(Exception):
    def __init__(self, message: str, status: int = 502):
        super().__init__(message)
        self.message = message
        self.status = status


def _http():
    return current_app.extensions["http"]


def _record(system: str, method: str, path: str, data: dict | None = None) -> None:
    from .outside import record

    record(system, method, path, data)


def temporary_password(n: int = 16) -> str:
    """A password nobody keeps: the person changes it when they first sign in."""
    pool = string.ascii_letters + string.digits
    while True:
        p = "".join(secrets.choice(pool) for _ in range(n))
        if any(c.isdigit() for c in p) and any(c.isupper() for c in p) and any(c.islower() for c in p):
            return p


# --- Google Workspace -----------------------------------------------------------------------------


class Google:
    """The directory, read and changed as one Workspace admin."""

    def __init__(self, admin: str, http=None, auth=None, sleep=time.sleep):
        if not admin or "@" not in admin:
            raise DirectoryError("Name a Google Workspace admin to act as first.", 409)
        from .google import GoogleAuth

        self.admin = admin
        self.http = http or _http()
        self.auth = auth or GoogleAuth(self.http)
        self.sleep = sleep

    def _token(self, what: str) -> str:
        from .google import GoogleError

        try:
            return self.auth.delegated_token(self.admin, SCOPES[what])
        except GoogleError as e:
            raise DirectoryError(str(e), 409) from e

    def _call(self, what: str, method: str, url: str, **kw):
        headers = {"Authorization": f"Bearer {self._token(what)}"}
        resp = None
        for delay in (1, 2, 4, None):
            resp = self.http.request(method, url, headers=headers, timeout=30, **kw)
            if resp.status_code in (429, 503) and delay is not None and method == "GET":
                self.sleep(delay)
                continue
            break
        if resp.status_code >= 400:
            raise DirectoryError(_refused(resp, self.admin, SCOPES[what]), 502 if resp.status_code >= 500 else 409)
        if resp.status_code == 204 or not resp.content:
            return {}
        return resp.json()

    # Reading.
    def users(self) -> list[dict]:
        out, page = [], None
        for _ in range(200):
            params = {"customer": "my_customer", "maxResults": 500, "projection": "basic", "viewType": "admin_view",
                      "fields": USER_FIELDS, **({"pageToken": page} if page else {})}
            body = self._call("read", "GET", f"{DIRECTORY}/users", params=params)
            for u in body.get("users") or []:
                name = u.get("name") or {}
                out.append({"id": str(u.get("id") or ""), "email": str(u.get("primaryEmail") or "").lower(),
                            "name": name.get("fullName", ""), "suspended": bool(u.get("suspended") or u.get("archived")),
                            "unit": u.get("orgUnitPath") or "/", "last_login": u.get("lastLoginTime") or "",
                            "created": u.get("creationTime") or ""})
            page = body.get("nextPageToken")
            if not page:
                break
        return out

    def members(self, group: str) -> set[str]:
        out, page = set(), None
        for _ in range(100):
            params = {"maxResults": 200, "fields": "nextPageToken,members(email,type)", **({"pageToken": page} if page else {})}
            body = self._call("groups", "GET", f"{DIRECTORY}/groups/{quote(group)}/members", params=params)
            out |= {str(m.get("email") or "").lower() for m in body.get("members") or [] if m.get("email")}
            page = body.get("nextPageToken")
            if not page:
                break
        return out

    # Changing.
    def create_user(self, email: str, first: str, last: str, unit: str, recovery: str = "", employee_id: str = "") -> str:
        """Makes the account with a password nobody keeps (changed at first
        sign-in) and returns that password, for the one person who asked to see it."""
        password = temporary_password()
        body = {"primaryEmail": email, "name": {"givenName": first or email.split("@")[0], "familyName": last or "-"},
                "password": password, "changePasswordAtNextLogin": True, "orgUnitPath": unit or "/"}
        if recovery:
            body["recoveryEmail"] = recovery
        if employee_id:     # Google's "Employee ID": the student's ID from the school's records, the same everywhere
            body["externalIds"] = [{"type": "organization", "value": employee_id}]
        self._call("users", "POST", f"{DIRECTORY}/users", json=body)
        _record("google", "POST", "/users", {"email": email, "unit": unit})
        return password

    def suspend(self, email: str, unit: str = "") -> None:
        body = {"suspended": True, **({"orgUnitPath": unit} if unit else {})}
        self._call("users", "PUT", f"{DIRECTORY}/users/{quote(email)}", json=body)
        _record("google", "PUT", "/users/suspend", {"email": email, "unit": unit})

    def unsuspend(self, email: str, unit: str = "") -> None:
        body = {"suspended": False, **({"orgUnitPath": unit} if unit else {})}
        self._call("users", "PUT", f"{DIRECTORY}/users/{quote(email)}", json=body)
        _record("google", "PUT", "/users/unsuspend", {"email": email, "unit": unit})

    def move(self, email: str, unit: str) -> None:
        self._call("users", "PUT", f"{DIRECTORY}/users/{quote(email)}", json={"orgUnitPath": unit})
        _record("google", "PUT", "/users/move", {"email": email, "unit": unit})

    def add_member(self, group: str, email: str) -> None:
        try:
            self._call("groups", "POST", f"{DIRECTORY}/groups/{quote(group)}/members", json={"email": email, "role": "MEMBER"})
        except DirectoryError as e:
            if "already exists" in e.message.lower() or "duplicate" in e.message.lower():
                return
            raise
        _record("google", "POST", "/groups/members", {"group": group, "email": email})

    def remove_member(self, group: str, email: str) -> None:
        try:
            self._call("groups", "DELETE", f"{DIRECTORY}/groups/{quote(group)}/members/{quote(email)}")
        except DirectoryError as e:
            if "not found" in e.message.lower() or "does not exist" in e.message.lower():
                return
            raise
        _record("google", "DELETE", "/groups/members", {"group": group, "email": email})

    def delete_user(self, email: str) -> None:
        """Deletes an account. Only Data retention calls this, after an admin confirms."""
        self._call("users", "DELETE", f"{DIRECTORY}/users/{quote(email)}")
        _record("google", "DELETE", "/users", {"email": email})

    def transfer_drive(self, from_id: str, to_id: str) -> str:
        """Hands every Drive file a (former) person owns to someone else. Returns the transfer's ID."""
        apps = self._call("transfer", "GET", f"{TRANSFER}/applications", params={"customerId": "my_customer"})
        drive = next((a for a in apps.get("applications") or [] if "drive" in str(a.get("name", "")).lower()), None)
        if not drive:
            raise DirectoryError("Google didn't list Drive among the apps whose data can be transferred.", 502)
        body = {"oldOwnerUserId": from_id, "newOwnerUserId": to_id, "applicationDataTransfers": [{
            "applicationId": drive["id"],
            "applicationTransferParams": [{"key": "PRIVACY_LEVEL", "value": ["SHARED", "PRIVATE"]}]}]}
        out = self._call("transfer", "POST", f"{TRANSFER}/transfers", json=body)
        _record("google", "POST", "/transfers", {"from": from_id, "to": to_id})
        return str(out.get("id") or "")


def _refused(resp, admin: str, scope: str) -> str:
    try:
        err = (resp.json() or {}).get("error") or {}
    except Exception:  # noqa: BLE001
        err = {}
    why = str(err.get("message") or "")[:300] if isinstance(err, dict) else ""
    if "has not been used" in why or "is disabled" in why:
        return ("Google said no: the Admin SDK API is off in Insights' Google Cloud project. Turn it on "
                "(gcloud services enable admin.googleapis.com), wait a minute, and try again.")
    return (f"Google said no (HTTP {resp.status_code}){': ' + why if why else ''}. {admin} must be a Workspace admin "
            f"allowed to do this, and domain-wide delegation must include {scope}.")


# --- JumpCloud --------------------------------------------------------------------------------------

JC_DOC = ("app_meta", "jumpcloud")


def jumpcloud_key() -> str:
    from .security import TokenBox

    doc = current_app.extensions["request_store"].get(*JC_DOC) or {}
    if not doc.get("key"):
        return ""
    try:
        return str((TokenBox(current_app.config["SETTINGS"].session_secret, b"jumpcloud-key").open(doc["key"]) or {}).get("key") or "")
    except Exception:  # noqa: BLE001 - a key sealed with another secret
        return ""


def save_jumpcloud_key(key: str, by: str) -> None:
    from datetime import datetime, timezone

    from .security import TokenBox

    store = current_app.extensions["request_store"]
    if not key:
        store.delete(*JC_DOC)
        return
    sealed = TokenBox(current_app.config["SETTINGS"].session_secret, b"jumpcloud-key").seal({"key": key})
    store.put(*JC_DOC, {"key": sealed, "by": by, "at": datetime.now(timezone.utc).isoformat(timespec="seconds")})


class JumpCloud:
    """Staff identities in JumpCloud, which pushes them on to Google Workspace."""

    def __init__(self, key: str = "", http=None):
        self.key = key or jumpcloud_key()
        if not self.key:
            raise DirectoryError("Paste a JumpCloud API key first (Account changes → Setup).", 409)
        self.http = http or _http()

    def _call(self, method: str, path: str, **kw):
        resp = self.http.request(method, JUMPCLOUD + path, headers={"x-api-key": self.key, "Accept": "application/json",
                                                                    "Content-Type": "application/json"}, timeout=30, **kw)
        if resp.status_code >= 400:
            raise DirectoryError(f"JumpCloud said no (HTTP {resp.status_code}): {resp.text[:200]}",
                                 502 if resp.status_code >= 500 else 409)
        return resp.json() if resp.content else {}

    def users(self) -> list[dict]:
        out, skip = [], 0
        for _ in range(100):
            body = self._call("GET", "/systemusers", params={"limit": 100, "skip": skip,
                                                              "fields": "email username firstname lastname suspended state"})
            rows = body.get("results") or []
            for u in rows:
                out.append({"id": str(u.get("_id") or u.get("id") or ""), "email": str(u.get("email") or "").lower(),
                            "suspended": bool(u.get("suspended")) or str(u.get("state") or "").upper() == "SUSPENDED"})
            skip += len(rows)
            if len(rows) < 100:
                break
        return out

    def create(self, email: str, first: str, last: str) -> str:
        username = email.split("@")[0]
        body = self._call("POST", "/systemusers", json={"email": email, "username": username, "firstname": first,
                                                        "lastname": last, "activated": False})
        _record("jumpcloud", "POST", "/systemusers", {"email": email})
        return str(body.get("_id") or body.get("id") or "")

    def suspend(self, user_id: str, email: str = "") -> None:
        self._call("PUT", f"/systemusers/{quote(user_id)}", json={"suspended": True, "state": "SUSPENDED"})
        _record("jumpcloud", "PUT", "/systemusers/suspend", {"email": email})

    def unsuspend(self, user_id: str, email: str = "") -> None:
        self._call("PUT", f"/systemusers/{quote(user_id)}", json={"suspended": False, "state": "ACTIVATED"})
        _record("jumpcloud", "PUT", "/systemusers/unsuspend", {"email": email})

    def add_to_group(self, group_id: str, user_id: str, email: str = "") -> None:
        self._call("POST", f"/v2/usergroups/{quote(group_id)}/members", json={"op": "add", "type": "user", "id": user_id})
        _record("jumpcloud", "POST", "/v2/usergroups/members", {"group": group_id, "email": email})
