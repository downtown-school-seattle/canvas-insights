"""A fake of Veracross API v3, as documented at api-docs.veracross.com:
client-credentials tokens (one hour, at most ten live per application),
paging by X-Page-Number / X-Page-Size headers (default 100, at most 1,000),
{"data": [...]} bodies with value lists on request, and the four lists
Insights reads. Every call is logged, so tests can check Insights only reads."""

from __future__ import annotations

import json
from urllib.parse import parse_qs, urlparse

import requests

ROUTE = "lakeside"
CLIENT = "vc-client-0001"
SECRET = "vc-secret"
ACCOUNTS = "https://accounts.veracross.com"
API = "https://api.veracross.com"


class FakeVeracross(requests.adapters.BaseAdapter):
    def __init__(self, first_year: int):
        super().__init__()
        self.first = first_year
        self.calls: list[tuple[str, str, dict]] = []
        self.tokens: list[str] = []
        self.allowed_scopes = {"academics.classes:list", "academics.enrollments:list", "students:list", "staff_faculty:list"}
        self.classes: list[dict] = []
        self.enrollments: list[dict] = []
        self.students: list[dict] = []
        self.staff: list[dict] = []
        self.levels = {"3": "Upper School", "2": "Middle School"}

    def _resp(self, request, status=200, body=None):
        r = requests.Response()
        r.status_code = status
        r.url = request.url
        r.request = request
        r.headers.update({"Content-Type": "application/json"})
        r._content = json.dumps(body).encode() if body is not None else b""
        return r

    def send(self, request, **kwargs):
        url = urlparse(request.url)
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        self.calls.append((request.method, url.path, dict(request.headers)))
        if url.netloc == "accounts.veracross.com":
            if url.path != f"/{ROUTE}/oauth/token" or request.method != "POST":
                return self._resp(request, 404, {"errors": [{"title": "Not found"}]})
            body = request.body if isinstance(request.body, str) else request.body.decode()
            form = {k: v[0] for k, v in parse_qs(body).items()}
            if form.get("grant_type") != "client_credentials" or form.get("client_id") != CLIENT \
                    or form.get("client_secret") != SECRET:
                return self._resp(request, 401, {"error": "invalid_client"})
            if not set((form.get("scope") or "").split()) <= self.allowed_scopes:
                return self._resp(request, 400, {"error": "invalid_scope"})
            tok = f"vc-token-{len(self.tokens) + 1}"
            self.tokens.append(tok)
            return self._resp(request, 200, {"access_token": tok, "token_type": "Bearer", "expires_in": 3600,
                                             "scope": form.get("scope"), "created_at": 0})
        if request.method != "GET":
            return self._resp(request, 405, {"errors": [{"title": "Insights should only read"}]})
        if request.headers.get("Authorization") not in {f"Bearer {t}" for t in self.tokens[-10:]}:
            return self._resp(request, 401, {"errors": [{"title": "Unauthorized"}]})
        prefix = f"/{ROUTE}/v3"
        if not url.path.startswith(prefix):
            return self._resp(request, 404, {})
        path = url.path[len(prefix):]
        year = int(q.get("school_year") or self.first)
        if path == "/academics/classes":
            rows = [c for c in self.classes if c["school_year"] == year
                    and ("school_level" not in q or str(c["school_level"]) == q["school_level"])]
            vl = [{"fields": ["school_level"], "items": [{"id": k, "description": v} for k, v in self.levels.items()],
                   "categories": []}]
        elif path == "/academics/enrollments":
            rows = [e for e in self.enrollments if e.get("school_year", self.first) == year
                    and e.get("last_modified_date", "") >= q.get("on_or_after_last_modified_date", "")]
            vl = []
        elif path == "/students":
            rows, vl = self.students, []
        elif path == "/staff_faculty":
            rows, vl = self.staff, []
        else:
            return self._resp(request, 404, {"errors": [{"title": "Not found"}]})
        page = int(request.headers.get("X-Page-Number") or 1)
        size = min(int(request.headers.get("X-Page-Size") or 100), 1000)
        out = {"data": rows[(page - 1) * size: page * size]}
        if request.headers.get("X-API-Value-Lists") == "include":
            out["value_lists"] = vl
        return self._resp(request, 200, out)

    def close(self):
        pass


def klass(cid: int, year: int, code: str, name: str, teacher: int, begin: str, end: str, level: int = 3) -> dict:
    return {"id": cid, "class_id": f"{code}-{cid}", "description": f"{name} ({cid})", "status": 1, "school_year": year,
            "begin_date": begin, "end_date": end, "school_level": level,
            "course": {"id": cid * 10, "course_id": code, "course_name": name},
            "primary_teacher_id": teacher, "primary_teacher_name": f"Teacher {teacher}"}


def enrol(eid: int, cid: int, pid: int, withdrawn: str | None = None, modified: str = "2020-01-01T00:00:00Z") -> dict:
    return {"id": eid, "internal_class_id": cid, "person_id": pid, "person_name": f"Person {pid}",
            "late_date_enrolled": None, "date_withdrawn": withdrawn, "currently_enrolled": withdrawn is None,
            "last_modified_date": modified}


def student(pid: int, first: str, last: str, email: str, advisor: tuple[int, str] | None = None, level: int = 3) -> dict:
    return {"id": pid, "first_name": first, "last_name": last, "preferred_name": "", "email_1": email,
            "username": f"u{pid}", "school_level": level, "grade_level": 10,
            "advisor": {"id": advisor[0], "name": advisor[1]} if advisor else {"id": None, "name": None}}


def staffer(pid: int, first: str, last: str, email: str, terminated: str | None = None) -> dict:
    return {"id": pid, "first_name": first, "last_name": last, "preferred_name": "", "email_1": email,
            "username": f"t{pid}", "date_terminated": terminated, "roles": "Faculty"}
