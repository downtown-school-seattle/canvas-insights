"""Fakes of Google Workspace's Admin SDK (users, group members, data
transfers), JumpCloud and Ravenna ADMIT: just the calls Insights makes, each
logged, so tests can check what was sent and that nothing else was."""

from __future__ import annotations

import json
import re
from urllib.parse import parse_qs, unquote, urlparse

import requests

GOOGLE = "https://admin.googleapis.com"
JUMPCLOUD = "https://console.jumpcloud.com"
RAVENNA = "https://www.ravenna-admit.com"


def _resp(request, status=200, body=None, headers=None):
    r = requests.Response()
    r.status_code, r.url, r.request = status, request.url, request
    r.headers.update({"Content-Type": "application/json", **(headers or {})})
    r._content = json.dumps(body).encode() if body is not None else b""
    return r


class FakeGoogle(requests.adapters.BaseAdapter):
    def __init__(self, users=None, groups=None):
        super().__init__()
        self.users = {u["primaryEmail"]: {"id": str(abs(hash(u["primaryEmail"])) % 10**9), "suspended": False,
                                          "orgUnitPath": "/", **u} for u in users or []}
        self.groups: dict[str, set[str]] = {g: set(m) for g, m in (groups or {}).items()}
        self.calls: list[tuple[str, str, dict]] = []
        self.transfers: list[dict] = []
        self.refuse = set()       # (method, path prefix) to answer 403

    def send(self, request, **kwargs):
        url = urlparse(request.url)
        path = unquote(url.path)
        body = json.loads(request.body) if request.body else {}
        self.calls.append((request.method, path, body))
        for m, prefix in self.refuse:
            if request.method == m and path.startswith(prefix):
                return _resp(request, 403, {"error": {"code": 403, "message": "Not Authorized to access this resource/api"}})
        base = "/admin/directory/v1"
        if path == f"{base}/users" and request.method == "GET":
            out = []
            for u in self.users.values():
                out.append({**u, "name": {"fullName": u.get("fullName") or u["primaryEmail"].split("@")[0].replace(".", " ")}})
            return _resp(request, 200, {"users": out})
        if path == f"{base}/users" and request.method == "POST":
            if body["primaryEmail"] in self.users:
                return _resp(request, 409, {"error": {"message": "Entity already exists."}})
            self.users[body["primaryEmail"]] = {"primaryEmail": body["primaryEmail"], "id": str(len(self.users) + 1000),
                                                "suspended": False, "orgUnitPath": body.get("orgUnitPath", "/"),
                                                "fullName": f"{body['name']['givenName']} {body['name']['familyName']}",
                                                **({"externalIds": body["externalIds"]} if body.get("externalIds") else {})}
            return _resp(request, 200, {"primaryEmail": body["primaryEmail"]})
        m = re.fullmatch(rf"{base}/users/([^/]+)", path)
        if m and request.method == "GET":
            u = self.users.get(m.group(1))
            return _resp(request, 200, {**u, "name": {"fullName": u.get("fullName") or ""}}) if u else _resp(request, 404, {"error": {"message": "Resource Not Found: userKey"}})
        if m and request.method == "PUT":
            u = self.users.get(m.group(1))
            if not u:
                return _resp(request, 404, {"error": {"message": "Resource Not Found: userKey"}})
            u.update({k: v for k, v in body.items() if k in ("suspended", "orgUnitPath")})
            return _resp(request, 200, u)
        if m and request.method == "DELETE":
            self.users.pop(m.group(1), None)
            return _resp(request, 204)
        m = re.fullmatch(rf"{base}/groups/([^/]+)/members", path)
        if m and request.method == "GET":
            if m.group(1) not in self.groups:
                return _resp(request, 404, {"error": {"message": "Resource Not Found: groupKey"}})
            return _resp(request, 200, {"members": [{"email": e, "type": "USER"} for e in sorted(self.groups[m.group(1)])]})
        if m and request.method == "POST":
            self.groups.setdefault(m.group(1), set()).add(body["email"])
            return _resp(request, 200, {"email": body["email"]})
        m = re.fullmatch(rf"{base}/groups/([^/]+)/members/([^/]+)", path)
        if m and request.method == "DELETE":
            self.groups.get(m.group(1), set()).discard(m.group(2))
            return _resp(request, 204)
        if path == "/admin/datatransfer/v1/applications":
            return _resp(request, 200, {"applications": [{"id": "55656082996", "name": "Drive and Docs"},
                                                         {"id": "435070579839", "name": "Calendar"}]})
        if path == "/admin/datatransfer/v1/transfers" and request.method == "POST":
            self.transfers.append(body)
            return _resp(request, 200, {"id": f"t{len(self.transfers)}"})
        return _resp(request, 404, {"error": {"message": f"fake: no {request.method} {path}"}})

    def close(self):
        pass


class FakeJumpCloud(requests.adapters.BaseAdapter):
    def __init__(self, users=None):
        super().__init__()
        self.users = {u["email"]: {"_id": f"jc{i}", "suspended": False, **u} for i, u in enumerate(users or [])}
        self.calls: list[tuple[str, str, dict, str]] = []
        self.members: list[tuple[str, str]] = []

    def send(self, request, **kwargs):
        url = urlparse(request.url)
        body = json.loads(request.body) if request.body else {}
        self.calls.append((request.method, url.path, body, request.headers.get("x-api-key", "")))
        if request.headers.get("x-api-key") != "jc-key":
            return _resp(request, 401, {"message": "Unauthorized"})
        if url.path == "/api/systemusers" and request.method == "GET":
            return _resp(request, 200, {"results": list(self.users.values()), "totalCount": len(self.users)})
        if url.path == "/api/systemusers" and request.method == "POST":
            uid = f"jc{len(self.users) + 10}"
            self.users[body["email"]] = {"_id": uid, "suspended": False, **body}
            return _resp(request, 200, {"_id": uid})
        m = re.fullmatch(r"/api/systemusers/([^/]+)", url.path)
        if m and request.method == "PUT":
            for u in self.users.values():
                if u["_id"] == m.group(1):
                    u["suspended"] = body.get("suspended", u["suspended"])
            return _resp(request, 200, {})
        m = re.fullmatch(r"/api/v2/usergroups/([^/]+)/members", url.path)
        if m and request.method == "POST":
            self.members.append((m.group(1), body["id"]))
            return _resp(request, 204)
        return _resp(request, 404, {"message": "fake: no such path"})

    def close(self):
        pass


class FakeRavenna(requests.adapters.BaseAdapter):
    def __init__(self, applicants=None, households=None):
        super().__init__()
        self.applicants = applicants or []
        self.households = households or {}
        self.calls: list[tuple[str, dict, str]] = []

    def send(self, request, **kwargs):
        url = urlparse(request.url)
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        self.calls.append((url.path, q, request.headers.get("Authorization", "")))
        if request.method != "GET":
            return _resp(request, 405, {"error": "read only"})
        if request.headers.get("Authorization") != "apikey rv-key":
            return _resp(request, 401, {"error": "bad key"})
        if url.path == "/api/v1/applicants":
            rows = [a for a in self.applicants if str(int(bool(a.get("is_matriculating")))) == q.get("is_matriculating", "1")]
            fields = q.get("fieldList", "").split(",")
            return _resp(request, 200, [{k: v for k, v in a.items() if k in fields} for a in rows])
        m = re.fullmatch(r"/api/v1/applicants/(\d+)/households", url.path)
        if m:
            return _resp(request, 200, self.households.get(int(m.group(1)), []))
        return _resp(request, 404, {"error": "fake: no such path"})

    def close(self):
        pass


WORKSPACE_HOSTS = ("https://gmail.googleapis.com", "https://www.googleapis.com")


class FakeWorkspace(requests.adapters.BaseAdapter):
    """Gmail signatures, shared drives and calendar lists: the calls Account changes' extras make."""

    def __init__(self):
        super().__init__()
        self.signatures: dict[str, str] = {}        # by the address it's on
        self.aliases: dict[str, list[str]] = {}
        self.drives: dict[str, dict] = {}            # id -> {"name", "members": {email: role}}
        self.calendars: dict[str, set[str]] = {}
        self.calls: list[tuple[str, str, dict]] = []

    def send(self, request, **kwargs):
        url = urlparse(request.url)
        path = unquote(url.path)
        q = parse_qs(url.query)
        body = json.loads(request.body) if request.body else {}
        self.calls.append((request.method, path, body))
        m = re.fullmatch(r"/gmail/v1/users/([^/]+)/settings/sendAs", path)
        if m and request.method == "GET":
            me = m.group(1)
            return _resp(request, 200, {"sendAs": [{"sendAsEmail": me, "isPrimary": True},
                                                   *[{"sendAsEmail": a} for a in self.aliases.get(me, [])]]})
        m = re.fullmatch(r"/gmail/v1/users/([^/]+)/settings/sendAs/([^/]+)", path)
        if m and request.method == "PATCH":
            self.signatures[m.group(2)] = body["signature"]
            return _resp(request, 200, {"sendAsEmail": m.group(2), "signature": body["signature"]})
        if path == "/drive/v3/drives" and request.method == "POST":
            rid = q["requestId"][0]
            did = next((k for k, v in self.drives.items() if v["request"] == rid), None)
            if not did:
                did = f"drive{len(self.drives) + 1}"
                self.drives[did] = {"name": body["name"], "members": {}, "request": rid}
            return _resp(request, 200, {"id": did, "name": body["name"]})
        m = re.fullmatch(r"/drive/v3/files/([^/]+)/permissions", path)
        if m and m.group(1) in self.drives:
            d = self.drives[m.group(1)]
            if request.method == "POST":
                d["members"][body["emailAddress"]] = body["role"]
                return _resp(request, 200, {"id": "p", "role": body["role"]})
            return _resp(request, 200, {"permissions": [{"emailAddress": e, "role": r, "type": "user"} for e, r in d["members"].items()]})
        if path == "/calendar/v3/users/me/calendarList" and request.method == "POST":
            who = request.headers.get("Authorization", "").split("-")[1]
            self.calendars.setdefault(who, set()).add(body["id"])
            return _resp(request, 200, {"id": body["id"]})
        return _resp(request, 404, {"error": {"message": f"fake: no {request.method} {path}"}})

    def close(self):
        pass


UNIFI = "https://doors.school.test"


class FakeUniFi(requests.adapters.BaseAdapter):
    def __init__(self, users=None):
        super().__init__()
        self.users = {f"u{i}": {"id": f"u{i}", "user_email": u["email"], "status": u.get("status", "ACTIVE"), "policies": []}
                      for i, u in enumerate(users or [])}
        self.calls: list[tuple[str, str, dict, str]] = []

    def send(self, request, **kwargs):
        url = urlparse(request.url)
        path = unquote(url.path)
        body = json.loads(request.body) if request.body else {}
        self.calls.append((request.method, path, body, request.headers.get("Authorization", "")))
        ok = lambda data: _resp(request, 200, {"code": "SUCCESS", "msg": "success", "data": data})  # noqa: E731
        if path == "/api/v1/developer/users" and request.method == "GET":
            return ok(list(self.users.values()))
        if path == "/api/v1/developer/users" and request.method == "POST":
            uid = f"u{len(self.users)}"
            self.users[uid] = {"id": uid, "user_email": body["user_email"], "status": "ACTIVE", "policies": [],
                               "first_name": body["first_name"], "employee_number": body.get("employee_number", "")}
            return ok({"id": uid, "user_email": body["user_email"]})
        m = re.fullmatch(r"/api/v1/developer/users/([^/]+)/access_policies", path)
        if m and request.method == "PUT":
            self.users[m.group(1)]["policies"] = body["access_policy_ids"]
            return ok(None)
        m = re.fullmatch(r"/api/v1/developer/users/([^/]+)", path)
        if m and request.method == "PUT":
            self.users[m.group(1)]["status"] = body["status"]
            return ok(None)
        return _resp(request, 404, {"code": "CODE_NOT_FOUND", "msg": f"fake: no {request.method} {path}"})

    def close(self):
        pass
