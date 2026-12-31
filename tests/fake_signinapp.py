"""A fake of Sign In App's Client API: sites, groups, a group's members and a site's history, in pages."""

from __future__ import annotations

import base64
from urllib.parse import parse_qs, urlparse

import requests

from .fake_directory import _resp

SIA = "https://backend.signin.test"
KEY, SECRET = "sia-key", "sia-secret"


class FakeSignInApp(requests.adapters.BaseAdapter):
    def __init__(self):
        super().__init__()
        self.groups = {"10": "Students", "20": "Staff"}
        self.members: dict[str, list[dict]] = {"10": [], "20": []}
        self.visits: list[dict] = []        # {"returning_visitor_id", "in_datetime", "group": "10"}
        self.page = 2                        # members per page, to test following links.next
        self.calls: list[str] = []

    def send(self, request, **kwargs):
        u = urlparse(request.url)
        q = parse_qs(u.query)
        self.calls.append(u.path)
        auth = request.headers.get("Authorization", "")
        if auth != "Basic " + base64.b64encode(f"{KEY}:{SECRET}".encode()).decode():
            return _resp(request, 401, {"message": "Unauthenticated."})
        path = u.path.removeprefix("/client-api/v1/")
        if path == "sites":
            return _resp(request, 200, {"data": [{"id": 1, "name": "Main building"}]})
        if path == "groups":
            return _resp(request, 200, {"data": [{"id": int(k), "name": v} for k, v in self.groups.items()]})
        if path.startswith("groups/") and path.endswith("/members"):
            g = path.split("/")[1]
            n = int((q.get("page") or ["1"])[0])
            rows = self.members.get(g, [])
            part = rows[(n - 1) * self.page:n * self.page]
            nxt = f"{SIA}/client-api/v1/groups/{g}/members?page={n + 1}" if n * self.page < len(rows) else None
            return _resp(request, 200, {"data": part, "links": {"next": nxt}})
        if path == "sites/1/history":
            lo, hi, g = q["date_from"][0], q["date_to"][0], q["group_id"][0]
            got = [v for v in self.visits if v["group"] == g and lo[:10] <= v["in_datetime"][:10] <= hi[:10]]
            return _resp(request, 200, {"data": got, "links": {"next": None}})
        return _resp(request, 404, {"message": "Not found"})

    def close(self):
        pass


def member(mid, name, email=""):
    return {"id": mid, "personal_fields": {"name": name, "email": email}}
