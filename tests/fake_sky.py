"""A fake of Blackbaud's SKY API: sign-in, the School API reads Insights
uses, and attendance records. Every call is logged, so tests can check
Insights never sends anything it shouldn't."""

from __future__ import annotations

import json
from urllib.parse import parse_qs, urlparse

import requests

SKY_TOKEN = "https://oauth2.sky.blackbaud.com"
SKY_API = "https://api.sky.blackbaud.com"
KEY = "sub-key-1"
CLIENT = "0a1b2c3d-1111-2222-3333-444455556666"
SECRET = "bb-secret"


class FakeSky(requests.adapters.BaseAdapter):
    def __init__(self, first_year: int):
        super().__init__()
        self.first = first_year
        self.calls: list[tuple[str, str]] = []
        self.attendance: list[dict] = []
        self.absences: dict[str, list[dict]] = {}   # GET /v1/attendance by day
        self.service_roles = ["SKY API Data Sync", "Schedule Manager"]
        self.sections: list[dict] = []      # SectionRosterModel items
        self.advisories: list[dict] = []
        self.changed: list[dict] = []       # what last_modified returns
        self.students: list[dict] = []      # /v1/users/extended for base role 14 (students)
        self.repeat_marker = False          # Blackbaud's habit of repeating the marker user on the next page
        self.blocks: dict[int, str] = {}
        self.meetings: list[dict] = []     # /v1/schedules/meetings with times; blocks alone otherwise
        self.activities: list[dict] = []   # /v1/activities/rosters
        self.master: list[dict] = []       # /v1/academics/schedules/master rows: {"calendar_day", "offering_type", "blocks": [...]}
        self.drop_meetings: set = set()    # (section_id, day) pairs schedules/meetings leaves out, as Blackbaud can
        self.roster_pages = 0              # serve rosters in pages of this many (next_link), 0 for one page
        self.refreshes = 0

    def _resp(self, request, status=200, body=None, headers=None):
        r = requests.Response()
        r.status_code = status
        r.url = request.url
        r.request = request
        r.headers.update({"Content-Type": "application/json", **(headers or {})})
        r._content = json.dumps(body).encode() if body is not None else b""
        return r

    def terms(self):
        y = self.first
        return [{"id": 11, "description": "1st Semester", "begin_date": f"{y}-07-01T00:00:00",
                 "end_date": f"{y + 1}-01-15T00:00:00", "offering_type": 1, "level_id": 1},
                {"id": 12, "description": "2nd Semester", "begin_date": f"{y + 1}-01-16T00:00:00",
                 "end_date": f"{y + 1}-06-30T00:00:00", "offering_type": 1, "level_id": 1}]

    def send(self, request, **kwargs):
        url = urlparse(request.url)
        q = parse_qs(url.query)
        self.calls.append((request.method, url.path))
        if request.url.startswith(SKY_TOKEN) and url.path == "/token":
            form = {k: v[0] for k, v in parse_qs(request.body if isinstance(request.body, str) else request.body.decode()).items()}
            if form.get("client_id") != CLIENT or form.get("client_secret") != SECRET:
                return self._resp(request, 401, {"error": "invalid_client"})
            if form.get("grant_type") == "authorization_code" and form.get("code") in ("bb-good", "bb-me"):
                who = "me" if form["code"] == "bb-me" else "service"
                return self._resp(request, 200, {"access_token": f"bb-access-{who}", "refresh_token": f"bb-refresh-{who}",
                                                 "expires_in": 3600, "refresh_token_expires_in": 31536000,
                                                 "environment_name": "Test School"})
            if form.get("grant_type") == "refresh_token" and form.get("refresh_token", "").startswith("bb-refresh-service"):
                self.refreshes += 1
                return self._resp(request, 200, {"access_token": f"bb-access-service-{self.refreshes}",
                                                 "refresh_token": f"bb-refresh-service-{self.refreshes}",
                                                 "expires_in": 3600, "refresh_token_expires_in": 31536000})
            return self._resp(request, 400, {"error": "invalid_grant"})
        if not request.url.startswith(SKY_API + "/school/v1/"):
            return self._resp(request, 404, {"message": "unknown"})
        if request.headers.get("Bb-Api-Subscription-Key") != KEY:
            return self._resp(request, 401, {"message": "Access denied due to missing subscription key."})
        token = (request.headers.get("Authorization") or "").removeprefix("Bearer ")
        if not token.startswith("bb-access-"):
            return self._resp(request, 401, {"message": "Unauthorized"})
        me = token == "bb-access-me"
        path = url.path.removeprefix("/school")
        if request.method == "POST" and path == "/v1/attendance":
            if not me:
                return self._resp(request, 403, {"message": "Requires the Attendance Manager role"})
            self.attendance.append(json.loads(request.body))
            return self._resp(request, 200, None)
        if request.method != "GET":
            return self._resp(request, 405, {"message": "not allowed in the fake"})
        if path == "/v1/users/me":
            if me:
                return self._resp(request, 200, {"id": 950, "first_name": "Ari", "last_name": "Attendance",
                                                 "roles": [{"name": "Attendance Manager"}]})
            return self._resp(request, 200, {"id": 900, "first_name": "Insights", "last_name": "Integration",
                                             "roles": [{"name": r} for r in self.service_roles]})
        y = self.first
        if path == "/v1/years":
            return self._resp(request, 200, {"count": 2, "value": [
                {"id": 1, "school_year_label": f"{y} - {y + 1}", "current_year": True},
                {"id": 2, "school_year_label": f"{y + 1} - {y + 2}"}]})
        if path == "/v1/levels":
            return self._resp(request, 200, {"count": 1, "value": [{"id": 1, "name": "Upper School", "abbreviation": "US"}]})
        if path == "/v1/terms":
            return self._resp(request, 200, {"count": 2, "value": self.terms()})
        if path == "/v1/roles":
            extra = [{"id": 60475, "base_role_id": 9, "name": "Candidate"}] if getattr(self, "candidate_users", None) else []
            extra += [{"id": 60480 + base, "base_role_id": base, "name": name}
                      for name, (base, _) in getattr(self, "role_users", {}).items()]
            return self._resp(request, 200, {"count": 2 + len(extra), "value": [{"id": 60473, "base_role_id": 14, "name": "Student"},
                                                                   {"id": 60474, "base_role_id": 15, "name": "Teacher"}, *extra]})
        if path == "/v1/users":   # Blackbaud's plain list leaves host and student IDs out
            return self._resp(request, 200, {"count": len(self.students), "value": [
                {k: v for k, v in u.items() if k not in ("host_id", "student_id")} for u in self.students[:100]]})
        roles = {str(base): people for base, people in getattr(self, "role_users", {}).values()}
        if path == "/v1/users/extended" and q.get("base_role_ids", [""])[0] in roles:
            people = roles[q["base_role_ids"][0]]
            return self._resp(request, 200, {"count": len(people), "value": people})
        if path == "/v1/users/extended" and q.get("base_role_ids") == ["9"]:
            people = getattr(self, "candidate_users", [])
            return self._resp(request, 200, {"count": len(people), "value": people})
        if path == "/v1/users/extended" and q.get("base_role_ids") == ["15"]:
            staff = getattr(self, "staff", [])
            return self._resp(request, 200, {"count": len(staff), "value": staff})
        if path == "/v1/users/extended":
            if q.get("base_role_ids") != ["14"]:
                return self._resp(request, 200, {"count": 0, "value": []})
            ids = [u["id"] for u in self.students]
            marker = int(q["marker"][0]) if q.get("marker") else None
            start = 0 if marker is None else ids.index(marker) + (0 if self.repeat_marker else 1)
            return self._resp(request, 200, {"count": len(self.students), "value": self.students[start:start + 1000]})
        if path in ("/v1/academics/rosters", "/v1/activities/rosters") and not q.get("last_modified"):
            rows = self.sections if path == "/v1/academics/rosters" else self.activities
            if self.roster_pages:
                page = int((q.get("page") or ["1"])[0])
                part = rows[(page - 1) * self.roster_pages:page * self.roster_pages]
                more = page * self.roster_pages < len(rows)
                nxt = f"https://api.sky.blackbaud.com/school{path}?school_year={q['school_year'][0]}&page={page + 1}" if more else None
                return self._resp(request, 200, {"count": len(part), "value": part, **({"next_link": nxt} if nxt else {})})
            return self._resp(request, 200, rows)
        if path == "/v1/academics/rosters":
            return self._resp(request, 200, self.changed if q.get("last_modified") else self.sections)
        if path == "/v1/academics/schedules/master":
            lo, hi = q["start_date"][0][:10], q["end_date"][0][:10]
            t = int(q.get("offering_type", ["1"])[0])
            return self._resp(request, 200, [d for d in self.master if lo <= d["calendar_day"][:10] <= hi
                                             and d.get("offering_type", 1) == t])
        if path == "/v1/attendance" and request.method == "GET":
            return self._resp(request, 200, {"count": 0, "value": self.absences.get(q["day"][0], [])})
        if path == "/v1/advisories/rosters":
            return self._resp(request, 200, self.advisories)
        if path == "/v1/schedules/meetings" and self.meetings:
            lo, hi = q["start_date"][0], (q.get("end_date") or q["start_date"])[0]
            types = set((q.get("offering_types") or ["1"])[0].split(","))
            got = [m for m in self.meetings if lo <= m["meeting_date"][:10] <= hi
                   and str(m.get("offering_type", 1)) in types
                   and (m["section_id"], m["meeting_date"][:10]) not in self.drop_meetings]
            return self._resp(request, 200, {"count": len(got), "value": got})
        if path == "/v1/schedules/meetings":
            return self._resp(request, 200, {"count": len(self.blocks), "value": [
                {"section_id": sid, "block_name": b} for sid, b in self.blocks.items()]})
        if path == "/v1/lists":
            return self._resp(request, 200, {"count": len(getattr(self, "lists", {})), "value": [
                {"id": lid, "name": l["name"], "category": "Registrar", "type": "Advanced"} for lid, l in getattr(self, "lists", {}).items()]})
        if (m := __import__("re").fullmatch(r"/v1/lists/advanced/(\d+)", path)):
            lst = getattr(self, "lists", {}).get(int(m.group(1)))
            if not lst:
                return self._resp(request, 404, {"message": "Not found"})
            page = int((q.get("page") or ["1"])[0])
            rows = lst["rows"][(page - 1) * 1000:page * 1000]
            return self._resp(request, 200, {"count": len(rows), "page": page, "results": {"rows": [
                {"columns": [{"name": k, "value": v} for k, v in r.items()]} for r in rows]}})
        if path == "/v1/types/excusedtypes":
            return self._resp(request, 200, {"count": 2, "value": [
                {"excuse_type_id": 3, "excuse_description": "Excused - planned", "category_description": "Absent", "excused": True},
                {"excuse_type_id": 4, "excuse_description": "Unexcused", "category_description": "Absent", "excused": False}]})
        return self._resp(request, 404, {"message": "Not found"})

    def close(self):
        pass


def person(uid, first, last, email="", leader=False):
    return {"user": {"id": uid, "first_name": first, "last_name": last, "email": email},
            "leader": {"is_leader": leader, "is_faculty": leader}, "enroll_date": None, "depart_date": None}


def section(sid, lead, code, course, identifier, term_id, term, roster):
    return {"section": {"id": sid, "name": f"{course} - {identifier}", "identifier": identifier, "lead_section_id": lead,
                        "offering": {"id": sid * 10, "name": course, "course_code": code,
                                     "school_level": {"id": 1, "name": "Upper School"}},
                        "duration": {"id": term_id, "name": term}},
            "roster": roster}
