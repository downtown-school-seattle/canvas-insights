"""A fake Canvas (API, OAuth and LTI key set) for tests and the local demo.

It plugs into ``requests`` as a transport adapter, so the app's real HTTP code
runs unchanged. All names are invented.
"""

from __future__ import annotations

import copy
import json
import re
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse

import jwt
import requests
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

CANVAS = "https://canvas.test"
SSO = "https://sso.test"
ISSUER = "https://canvas.instructure.com"
CLIENT_ID = "10000000000042"
API_CLIENT_ID = "10000000000043"
DEPLOYMENT_ID = "1:abcdef"
COURSE_ID = 101
SECOND_COURSE_ID = 102
ACCOUNT_ID = 1
TEACHER_ID = 7

FIRST = ["Avery", "Blake", "Casey", "Devon", "Emerson", "Finley", "Gray", "Harper", "Indigo", "Jordan", "Kai", "Logan",
         "Morgan", "Noel", "Oakley", "Parker", "Quinn", "Reese"]
LAST = ["Ash", "Birch", "Cedar", "Dogwood", "Elm", "Fir", "Ginkgo", "Hazel", "Ivy", "Juniper", "Kapok", "Larch",
        "Maple", "Nutmeg", "Olive", "Pine", "Quince", "Rowan"]


COMMENTS = [
    "Strong work. Show each step so I can follow your thinking.",
    "Check your signs in the second problem.",
    "Nice graph. Remember to label both axes.",
    "Let's talk in office hours about isolating the variable.",
    "Great improvement from last week!",
]
GROUPS = [{"id": 21, "name": "Homework"}, {"id": 22, "name": "Assessments (S)"}, {"id": 23, "name": "Projects"}]


def make_key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def pem(key) -> str:
    return key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    ).decode()


def iso(dt: datetime | None) -> str | None:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ") if dt else None


def sample_course(now: datetime) -> dict:
    """A small course with every case the views care about."""
    d = lambda days: now + timedelta(days=days)  # noqa: E731
    sections = [
        {"id": 501, "name": "Algebra 1 (Block 2)", "sis_section_id": "2026-ALG1-Block 2"},
        {"id": 502, "name": "Algebra 1 (Block 5)", "sis_section_id": "2026-ALG1-Block 5"},
    ]
    students = []
    for i in range(18):
        uid = 1000 + i
        students.append(
            {
                "user_id": uid,
                "course_section_id": 501 if i < 9 else 502,
                "user": {"id": uid, "name": f"{FIRST[i]} {LAST[i]}", "sortable_name": f"{LAST[i]}, {FIRST[i]}"},
                "grades": {"current_score": [91.5, 84.0, 64.2, 58.9, 88.0, 79.5, 93.1, 72.0, 85.5,
                                             90.2, 77.7, 61.0, 86.4, 95.0, 81.3, 74.8, 89.9, 83.3][i]},
            }
        )
    assignments = [
        # Online work, graded, with feedback
        {"id": 1, "name": "(F) Linear equations practice", "assignment_group_id": 21, "due_at": iso(d(-20)), "points_possible": 10,
         "submission_types": ["online_upload"], "published": True, "grading_type": "points", "all_dates": []},
        {"id": 2, "name": "(F) Slope investigation", "assignment_group_id": 21,
         "rubric": [{"id": "c1", "description": "Reasoning"}, {"id": "c2", "description": "Communication"}], "due_at": iso(d(-9)), "points_possible": 20,
         "submission_types": ["online_text_entry"], "published": True, "grading_type": "points", "all_dates": []},
        {"id": 3, "name": "Systems of equations quiz", "assignment_group_id": 22, "due_at": iso(d(-4)), "points_possible": 15,
         "submission_types": ["online_quiz"], "published": True, "grading_type": "points", "all_dates": []},
        {"id": 4, "name": "Graphing project draft", "assignment_group_id": 23, "due_at": iso(d(-2)), "points_possible": 25,
         "submission_types": ["online_upload"], "published": True, "grading_type": "points", "all_dates": []},
        # Different due dates per section: top-level due_at is empty
        {"id": 5, "name": "Inequalities homework", "assignment_group_id": 21, "due_at": None, "points_possible": 10,
         "submission_types": ["online_upload"], "published": True, "grading_type": "points",
         "all_dates": [{"due_at": iso(d(-6))}, {"due_at": iso(d(-5))}]},
        # Paper work, past due, nothing marked missing: blind spot
        {"id": 6, "name": "Factoring worksheet (paper)", "assignment_group_id": 21, "due_at": iso(d(-7)), "points_possible": 10,
         "submission_types": ["on_paper"], "published": True, "grading_type": "points", "all_dates": []},
        # Paper work where the teacher marked missing by hand: tracked
        {"id": 7, "name": "(S) Unit 2 test (in class)", "assignment_group_id": 22, "due_at": iso(d(-12)), "points_possible": 50,
         "submission_types": ["on_paper"], "published": True, "grading_type": "points", "all_dates": []},
        # No due date: blind spot
        {"id": 8, "name": "Exit tickets", "assignment_group_id": 21, "due_at": None, "points_possible": 5,
         "submission_types": ["none"], "published": True, "grading_type": "points", "all_dates": []},
        # Unpublished, past due: blind spot
        {"id": 9, "name": "Polynomials reflection", "assignment_group_id": 23, "due_at": iso(d(-3)), "points_possible": 10,
         "submission_types": ["online_text_entry"], "published": False, "grading_type": "points", "all_dates": []},
        # Not graded: ignored
        {"id": 10, "name": "Class survey", "assignment_group_id": 21, "due_at": iso(d(-15)), "points_possible": 0,
         "submission_types": ["not_graded"], "published": True, "grading_type": "not_graded", "all_dates": []},
        # Future
        {"id": 11, "name": "Quadratics project", "assignment_group_id": 23, "due_at": iso(d(10)), "points_possible": 40,
         "submission_types": ["online_upload"], "published": True, "grading_type": "points", "all_dates": []},
    ]
    for a in assignments:
        a["html_url"] = f"{CANVAS}/courses/{COURSE_ID}/assignments/{a['id']}"

    subs = []

    def sub(a_id, uid, state="unsubmitted", submitted=None, graded=None, score=None, late=False, missing=False,
            lps=None, excused=False, comments=0, due=None, rubric=None):
        subs.append({
            "assignment_id": a_id, "user_id": uid, "workflow_state": state,
            "submitted_at": iso(submitted), "graded_at": iso(graded), "score": score, "late": late,
            "missing": missing, "late_policy_status": lps, "excused": excused, "cached_due_date": iso(due),
            "submission_comments": [
                {"author_id": TEACHER_ID, "author_name": "Taylor Teacher", "created_at": iso(graded or d(-1)),
                 "comment": COMMENTS[(a_id * 7 + uid + k) % len(COMMENTS)]}
                for k in range(comments)
            ],
            "rubric_assessment": rubric,
        })

    for i, st in enumerate(students):
        uid = st["user_id"]
        struggling = i in (2, 3, 11)
        # 1: everyone submitted, graded within ~2 days, most with comments
        if i == 3:
            sub(1, uid, missing=True, due=d(-20))
        else:
            sub(1, uid, "graded", d(-20.5), d(-18.4), 8, comments=1 if i % 3 else 0, due=d(-20))
        # 2: graded slower
        if struggling:
            sub(2, uid, missing=True, due=d(-9))
        else:
            sub(2, uid, "graded", d(-9.2), d(-4.1 + (i % 3) * 0.3), 17 if i % 4 else 11, late=(i == 5),
                comments=1 if i % 2 else 0, due=d(-9),
                rubric={"c1": {"points": 4, "comments": "Clear steps"},
                        "c2": {"points": 3, "comments": "Label your axes" if i % 2 else ""}})
        # 3: quiz auto-graded
        if struggling:
            sub(3, uid, missing=True, due=d(-4))
        else:
            sub(3, uid, "graded", d(-4.2), d(-4.2), 12, due=d(-4))
        # 4: submitted, mostly awaiting grading
        if struggling or i == 7:
            sub(4, uid, missing=True, due=d(-2))
        elif i < 6:
            sub(4, uid, "graded", d(-2.3), d(-0.5), 22, comments=1, due=d(-2))
        else:
            sub(4, uid, "submitted", d(-2.1 - (i % 4) * 0.2), due=d(-2))
        # 5: section-specific due dates
        due5 = d(-6) if st["course_section_id"] == 501 else d(-5)
        if struggling:
            sub(5, uid, missing=True, due=due5)
        else:
            sub(5, uid, "graded", due5 - timedelta(hours=3), due5 + timedelta(days=1), 9, due=due5)
        # 6: paper, only half graded, nothing marked missing
        if i % 2 == 0:
            sub(6, uid, "graded", None, d(-3), 8, due=d(-7))
        else:
            sub(6, uid, due=d(-7))
        # 7: paper test, graded, absences marked missing by hand
        if i in (3, 11):
            sub(7, uid, lps="missing", missing=True, due=d(-12))
        else:
            sub(7, uid, "graded", None, d(-8), 40, due=d(-12))
        # 8: no due date
        sub(8, uid, "graded" if i % 3 else "unsubmitted", None, d(-1) if i % 3 else None, 5 if i % 3 else None)
        # 11: future
        sub(11, uid, due=d(10))
    # An excused student on assignment 2
    for s in subs:
        if s["assignment_id"] == 2 and s["user_id"] == 1016:
            s.update(excused=True, workflow_state="graded", missing=False)

    return {
        "course": {"id": COURSE_ID, "name": "Algebra 1", "course_code": "MATH-ALG1"},
        "term": {"name": "2026-27", "start_at": iso(d(-90)), "end_at": iso(d(200))},
        "sections": sections,
        "enrollments": students,
        "assignments": assignments,
        "submissions": subs,
        "groups": GROUPS,
        # Q1 ended 10 days ago; Q2 is in progress.
        "grading_periods": [
            {"id": 31, "title": "Q1", "start_date": iso(d(-80)), "end_date": iso(d(-10))},
            {"id": 32, "title": "Q2", "start_date": iso(d(-10) + timedelta(seconds=1)), "end_date": iso(d(60))},
        ],
        # Differentiation tags: a single tag, a tag set with two tags, and an
        # ordinary (collaborative) group set that must be ignored.
        "categories": [
            {"id": 81, "name": "Extended time", "non_collaborative": True},
            {"id": 82, "name": "Reading support", "non_collaborative": True},
            {"id": 83, "name": "Project teams", "non_collaborative": False},
        ],
        "cat_groups": {
            81: [{"id": 901, "name": "Extended time"}],
            82: [{"id": 902, "name": "Level 1"}, {"id": 903, "name": "Level 2"}],
            83: [{"id": 904, "name": "Team A"}],
        },
        "group_users": {
            901: [{"id": 1002}, {"id": 1003}, {"id": 1011}, {"id": 1099}],  # 1099: not in the course
            902: [{"id": 1002}, {"id": 1005}],
            903: [{"id": 1008}],
            904: [{"id": 1000}],
        },
    }


def second_course(now: datetime) -> dict:
    """Chemistry: twelve of the same students, different results. Devon
    (1003) is doing fine here; Gray (1006) is struggling only here."""
    d = copy.deepcopy(sample_course(now))
    d["course"] = {"id": SECOND_COURSE_ID, "name": "Chemistry", "course_code": "SCI-CHEM"}
    d["term"] = {**d["term"], "name": "2026-27 Fall Semester"}
    keep = {1000 + i for i in range(6, 18)} | {1003}
    d["enrollments"] = [e for e in d["enrollments"] if e["user_id"] in keep]
    for e in d["enrollments"]:
        e["grades"]["current_score"] = {1003: 88.0, 1006: 62.5}.get(e["user_id"], 85.0)
    d["sections"] = [{"id": 601, "name": "Chemistry (Block 3)", "sis_section_id": "2026-CHEM-Block 3"}]
    for e in d["enrollments"]:
        e["course_section_id"] = 601
    for a in d["assignments"]:
        a["id"] += 100
        a["html_url"] = f"{CANVAS}/courses/{SECOND_COURSE_ID}/assignments/{a['id']}"
    points = {a["id"]: a["points_possible"] for a in d["assignments"]}
    subs = []
    for sub in d["submissions"]:
        if sub["user_id"] not in keep:
            continue
        sub["assignment_id"] += 100
        if sub["user_id"] == 1003 and sub["missing"]:  # Devon is fine in Chemistry
            sub.update(missing=False, workflow_state="graded", score=round(0.85 * (points[sub["assignment_id"]] or 10), 1),
                       graded_at=sub["cached_due_date"],
                       submitted_at=sub["cached_due_date"], late_policy_status=None, excused=False)
        if sub["user_id"] == 1006 and sub["assignment_id"] in (102, 103, 104, 105):  # Gray struggles here
            sub.update(missing=True, workflow_state="unsubmitted", score=None, graded_at=None, submitted_at=None)
        subs.append(sub)
    d["submissions"] = subs
    d["cat_groups"] = {85: [{"id": 951, "name": "Extended time"}]}
    d["categories"] = [{"id": 85, "name": "Extended time", "non_collaborative": True}]
    d["group_users"] = {951: [{"id": 1003}, {"id": 1006}]}
    d["grading_periods"] = []
    return d


class FakeCanvas(requests.adapters.BaseAdapter):
    """Answers the handful of Canvas endpoints the tool uses."""

    def __init__(self, platform_key=None, now: datetime | None = None, page_size: int = 100):
        super().__init__()
        self.platform_key = platform_key or make_key()
        self.kid = "platform-key-1"
        now = now or datetime.now(timezone.utc)
        self.data = sample_course(now)
        self.courses = {COURSE_ID: self.data, SECOND_COURSE_ID: second_course(now)}
        self.page_size = page_size
        self.access_token = "access-1"
        self.refresh_token = "refresh-1"
        self.token_user = TEACHER_ID
        self.calendar_events: dict[int, dict] = {}
        self.expires_in = 3600
        self.revoked = False
        self.calls: list[str] = []
        self.writes: list[tuple] = []
        self.forbid_writes: set[int] = set()
        self.messages: list[dict] = []
        self.no_context_senders: set[int] = set()  # Canvas refuses these a course context
        self.overrides: dict[tuple, str] = {}
        self.excused: list[tuple] = []
        self.comments: list[dict] = []   # students' comments on their own submissions
        self.next_id = 5000
        self.throttle_next = 0
        self.forbid_path = ""
        self.hide_tags = False
        self.marker_field = False
        self.include_users = True
        # Students' course histories for the 4-year planner: {user id: [course]},
        # each course {"id", "course_code", "name", "term": {...}, "state": "active"|"completed"}.
        self.histories: dict[int, list[dict]] = {}
        self.students: list[dict] = []  # the account's students: {"id", "name", "email"}
        # Courses & rosters: the account's terms, and everyone in the account
        # ({"id", "name", "sis_user_id", "login_id", "email"}).
        self.terms: list[dict] = []
        self.account_users: list[dict] = []
        self.blueprint_links: dict[int, list[int]] = {}   # blueprint course id -> linked course ids
        self.migrations: list[tuple] = []                 # (kind, course id, detail)
        self.migration_forms: list[dict] = []             # each course copy's settings
        self.migration_states: dict[int, str] = {}        # migration id -> workflow_state (default completed)

    # -- helpers -----------------------------------------------------------
    def sign_launch(self, nonce: str, **overrides) -> str:
        now = int(time.time())
        claims = {
            "iss": ISSUER,
            "aud": CLIENT_ID,
            "sub": "lti-user-abc",
            "iat": now,
            "exp": now + 300,
            "nonce": nonce,
            "name": "Taylor Teacher",
            "https://purl.imsglobal.org/spec/lti/claim/version": "1.3.0",
            "https://purl.imsglobal.org/spec/lti/claim/message_type": "LtiResourceLinkRequest",
            "https://purl.imsglobal.org/spec/lti/claim/deployment_id": DEPLOYMENT_ID,
            "https://purl.imsglobal.org/spec/lti/claim/target_link_uri": "https://tool.test/lti/launch",
            "https://purl.imsglobal.org/spec/lti/claim/resource_link": {"id": "rl-1"},
            "https://purl.imsglobal.org/spec/lti/claim/roles": [
                "http://purl.imsglobal.org/vocab/lis/v2/membership#Instructor"
            ],
            "https://purl.imsglobal.org/spec/lti/claim/context": {"id": "ctx-1", "title": "Algebra 1", "label": "MATH-ALG1"},
            "https://purl.imsglobal.org/spec/lti/claim/custom": {
                "canvas_course_id": str(COURSE_ID),
                "canvas_user_id": str(TEACHER_ID),
                "canvas_api_domain": "canvas.test",
            },
        }
        key = overrides.pop("_key", self.platform_key)
        kid = overrides.pop("_kid", self.kid)
        claims.update(overrides)
        for k in [k for k, v in claims.items() if v is None]:
            del claims[k]
        return jwt.encode(claims, key, algorithm="RS256", headers={"kid": kid})

    def _response(self, request, status=200, body=None, headers=None):
        r = requests.Response()
        r.status_code = status
        r.url = request.url
        r.request = request
        r.headers.update({"Content-Type": "application/json", "X-Rate-Limit-Remaining": "700", **(headers or {})})
        r._content = json.dumps(body).encode() if not isinstance(body, (bytes, str)) else (
            body.encode() if isinstance(body, str) else body)
        r.encoding = "utf-8"
        return r

    def _subs(self, subs: list[dict], q: dict) -> list[dict]:
        """Like Canvas: only the students and assignments asked for ("self" is
        whoever's token it is; "all", or none given, is everyone)."""
        who = q.get("student_ids[]") or []
        if who and "all" not in who:
            ids = {self.token_user if w == "self" else int(w) for w in who if w == "self" or w.isdigit()}
            subs = [x for x in subs if int(x.get("user_id") or 0) in ids]
        wanted = {int(a) for a in q.get("assignment_ids[]") or [] if a.isdigit()}
        return [x for x in subs if not wanted or int(x.get("assignment_id") or 0) in wanted]

    def _paged(self, request, items):
        q = parse_qs(urlparse(request.url).query)
        page = int(q.get("page", ["1"])[0])
        size = self.page_size
        chunk = items[(page - 1) * size: page * size]
        headers = {}
        if page * size < len(items):
            base = request.url.split("?")[0]
            rest = "&".join(f"{k}={v}" for k, vals in q.items() if k != "page" for v in vals)
            headers["Link"] = f'<{base}?{rest}&page={page + 1}>; rel="next"'
        return self._response(request, 200, chunk, headers)

    # -- transport ---------------------------------------------------------
    def send(self, request, **kwargs):
        url = urlparse(request.url)
        path = url.path
        self.calls.append(f"{request.method} {path}")

        if request.url.startswith(SSO) and path == "/api/lti/security/jwks":
            jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(self.platform_key.public_key()))
            jwk.update(kid=self.kid, alg="RS256", use="sig")
            return self._response(request, 200, {"keys": [jwk]})

        if not request.url.startswith(CANVAS):
            return self._response(request, 404, {"errors": "unknown host"})

        if path == "/login/oauth2/token" and request.method == "POST":
            form = parse_qs(request.body if isinstance(request.body, str) else request.body.decode())
            if form.get("client_id") != [API_CLIENT_ID] or form.get("client_secret") != ["api-secret"]:
                return self._response(request, 401, {"error": "invalid_client"})
            grant = form.get("grant_type", [""])[0]
            if grant == "authorization_code" and form.get("code") == ["good-code"]:
                return self._response(request, 200, {
                    "access_token": self.access_token, "token_type": "Bearer",
                    "refresh_token": self.refresh_token, "expires_in": self.expires_in,
                    "user": {"id": self.token_user, "name": "Taylor Teacher"},
                })
            if grant == "refresh_token" and form.get("refresh_token") == [self.refresh_token]:
                self.access_token = "access-2"
                self.revoked = False
                return self._response(request, 200, {
                    "access_token": self.access_token, "token_type": "Bearer", "expires_in": 3600,
                    "user": {"id": self.token_user, "name": "Taylor Teacher"},
                })
            return self._response(request, 400, {"error": "invalid_grant"})

        if not path.startswith("/api/v1/"):
            return self._response(request, 404, {"errors": "not found"})
        if self.revoked or request.headers.get("Authorization") != f"Bearer {self.access_token}":
            return self._response(request, 401, {"errors": [{"message": "Invalid access token."}]},
                                  {"WWW-Authenticate": 'Bearer realm="canvas-lms"'})
        if getattr(self, "unscoped_path", None) and path.endswith(self.unscoped_path):
            # Enforce Scopes on the developer key, without this call's scope.
            return self._response(request, 401, {"errors": [{"message": "Insufficient scopes on access token."}]},
                                  {"WWW-Authenticate": 'Bearer realm="canvas-lms", error="insufficient_scope"'})
        if self.forbid_path and urlparse(request.url).path.endswith(self.forbid_path):
            return self._response(request, 401, {"status": "unauthorized",
                                                 "errors": [{"message": "user not authorized to perform that action"}]})
        if self.throttle_next:
            self.throttle_next -= 1
            return self._response(request, 403, "403 Forbidden (Rate Limit Exceeded)", {"Content-Type": "text/plain"})

        if request.method in ("POST", "PUT", "DELETE"):
            return self._write(request, path)

        if m := re.fullmatch(r"/api/v1/users/(self|\d+)/courses", path):
            who = self.token_user if m.group(1) == "self" else int(m.group(1))
            if m.group(1) != "self" and self.token_user != TEACHER_ID:
                return self._response(request, 403, {"errors": [{"message": "user not authorized to perform that action"}]})
            state = parse_qs(urlparse(request.url).query).get("enrollment_state", ["active"])[0]
            out = [{k: v for k, v in c.items() if k != "state"} | {"enrollments": [{"type": c.get("type", "student")}]}
                   for c in self.histories.get(who, []) if c.get("state", "active") == state]
            return self._paged(request, out)
        if m := re.fullmatch(r"/api/v1/users/(\d+)/profile", path):
            u = next((s for s in self.students if s["id"] == int(m.group(1))), None)
            return self._response(request, 200 if u else 404, {"id": u["id"], "name": u["name"], "primary_email": u["email"]} if u else {})
        if path == f"/api/v1/accounts/{ACCOUNT_ID}/users" and \
                parse_qs(urlparse(request.url).query).get("enrollment_type") == ["student"]:
            return self._paged(request, self.students)
        if path == f"/api/v1/accounts/{ACCOUNT_ID}/users" and self.account_users:
            return self._paged(request, self.account_users)
        if path == f"/api/v1/accounts/{ACCOUNT_ID}/terms":
            return self._response(request, 200, {"enrollment_terms": self.terms})

        if path == "/api/v1/courses":  # the signed-in person's own courses
            q = parse_qs(urlparse(request.url).query)
            kind = q.get("enrollment_type", ["student"])[0]
            teaching = self.token_user == TEACHER_ID
            out = []
            for d in self.courses.values():
                enrolled = any(e["user_id"] == self.token_user for e in d["enrollments"])
                if (kind == "teacher" and teaching) or (kind == "student" and enrolled):
                    out.append({**d["course"], "teachers": [{"id": TEACHER_ID, "display_name": "Taylor Teacher"}],
                                "term": d.get("term") or {}})
            return self._paged(request, out)

        if m := re.fullmatch(r"/api/v1/courses/\d+/content_migrations/(\d+)", path):
            mid = int(m.group(1))
            return self._response(request, 200, {"id": mid, "workflow_state": self.migration_states.get(mid, "completed")})
        m = re.match(r"/api/v1/courses/(\d+)", path)
        cid_in_path = int(m.group(1)) if m else COURSE_ID
        if cid_in_path not in self.courses:
            return self._response(request, 403, {"errors": [{"message": "user not authorized to perform that action"}]})
        data = self.courses[cid_in_path]
        c = f"/api/v1/courses/{cid_in_path}"
        routes = {
            c: lambda: self._response(request, 200, data["course"]),
            f"{c}/sections": lambda: self._paged(request, data["sections"]),
            f"{c}/enrollments": lambda: self._paged(request, [
                {"user_id": TEACHER_ID, "type": "TeacherEnrollment", "user": {"id": TEACHER_ID, "name": "Taylor Teacher"}}]
                if q.get("type[]") == ["TeacherEnrollment"] else data["enrollments"]),
            f"{c}/users": lambda: self._paged(request, [{"id": TEACHER_ID, "name": "Taylor Teacher"}]
                                              if q.get("enrollment_type[]") == ["teacher"] else [e["user"] for e in data["enrollments"]]),
            f"{c}/assignments": lambda: self._paged(request, [a for a in data["assignments"] if not q.get("assignment_ids[]")
                                                             or str(a["id"]) in q["assignment_ids[]"]]),
            f"{c}/students/submissions": lambda: self._paged(request, self._subs(data["submissions"], q)),
            f"{c}/assignment_groups": lambda: self._paged(request, data["groups"]),
            f"{c}/modules": lambda: self._paged(request, data.get("modules", [])),
            f"{c}/pages": lambda: self._paged(request, data.get("pages", [])),
            # The course's default due time (Canvas's own default unless a test sets one).
            f"{c}/settings": lambda: self._response(request, 200, {"default_due_time": data.get("default_due_time", "23:59:59")}),
        }
        q = parse_qs(urlparse(request.url).query)
        if am := re.fullmatch(rf"{c}/assignments/(\d+)", path):   # one assignment
            a = next((x for x in data["assignments"] if int(x["id"]) == int(am.group(1))), None)
            return self._response(request, 200 if a else 404, a or {"errors": [{"message": "not found"}]})
        state = q.get("collaboration_state", ["collaborative"])[0]

        def categories():
            if self.hide_tags and state == "non_collaborative":
                return self._response(request, 403, {"errors": [{"message": "user not authorized to perform that action"}]})
            cats = [cat for cat in data["categories"]
                    if state == "all" or cat["non_collaborative"] == (state == "non_collaborative")]
            if not self.marker_field:  # real Canvas may not echo the field
                cats = [{k: v for k, v in cat.items() if k != "non_collaborative"} for cat in cats]
            return self._paged(request, cats)

        def course_groups():
            nc = {cat["id"] for cat in data["categories"] if cat["non_collaborative"]}
            out = []
            for cid, groups in data["cat_groups"].items():
                if (cid in nc) != (state == "non_collaborative"):
                    continue
                for g in groups:
                    row = {**g, "group_category_id": cid}
                    if self.include_users and "users" in q.get("include[]", []):
                        row["users"] = data["group_users"].get(g["id"], [])
                    out.append(row)
            return self._paged(request, out)

        routes[f"{c}/grading_periods"] = lambda: self._response(request, 200, {"grading_periods": data["grading_periods"]})
        routes[f"{c}/group_categories"] = categories
        routes[f"{c}/groups"] = course_groups
        for d in self.courses.values():
            for cid, groups in d["cat_groups"].items():
                routes[f"/api/v1/group_categories/{cid}/groups"] = (lambda g=groups: self._paged(request, g))
            for gid, users in d["group_users"].items():
                routes[f"/api/v1/groups/{gid}/users"] = (lambda u=users: self._paged(request, u))
        def account_courses():
            out = []
            for d in self.courses.values():
                c = d["course"]
                if q.get("blueprint") == ["true"] and not c.get("blueprint"):
                    continue
                if q.get("search_term") and not any(q["search_term"][0].lower() in str(c.get(k, "")).lower()
                                                    for k in ("name", "course_code")):
                    continue
                if q.get("enrollment_term_id") and "enrollment_term_id" in c \
                        and str(c["enrollment_term_id"]) != q["enrollment_term_id"][0]:
                    continue
                out.append({**c, "term": d.get("term", {}), "total_students": len(d["enrollments"]),
                            "teachers": [{"id": TEACHER_ID, "display_name": "Taylor Teacher"}]})
            return self._paged(request, out)

        routes[f"/api/v1/accounts/{ACCOUNT_ID}/courses"] = account_courses
        routes[f"{c}/blueprint_templates/default/associated_courses"] = lambda: self._paged(request, [
            self.courses[i]["course"] for i in self.blueprint_links.get(cid_in_path, []) if i in self.courses])
        if path in routes:
            return routes[path]()
        if path.startswith("/api/v1/courses/"):
            return self._response(request, 403, {"errors": [{"message": "user not authorized to perform that action"}]})
        return self._response(request, 404, {"errors": "not found"})

    # --- Changes to differentiation tags -----------------------------------

    def _course_of(self, kind: str, ident: int):
        for d in self.courses.values():
            if kind == "category" and any(cat["id"] == ident for cat in d["categories"]):
                return d
            if kind == "group" and any(g["id"] == ident for gs in d["cat_groups"].values() for g in gs):
                return d
        return None

    @staticmethod
    def blank_course(course: dict) -> dict:
        return {"course": course, "sections": [], "enrollments": [], "assignments": [], "submissions": [],
                "groups": [], "categories": [], "cat_groups": {}, "group_users": {}, "grading_periods": [],
                "term": {}}

    def _rosters_write(self, request, path, form):
        """Courses & rosters' changes: courses, sections, enrollments, users."""
        ok = lambda body: self._response(request, 200, body)  # noqa: E731
        if path == f"/api/v1/accounts/{ACCOUNT_ID}/terms" and request.method == "POST":
            self.next_id += 1
            t = {"id": self.next_id, "name": form["enrollment_term[name]"], "start_at": form.get("enrollment_term[start_at]"),
                 "end_at": form.get("enrollment_term[end_at]")}
            self.terms.append(t)
            return ok(t)
        if path == f"/api/v1/accounts/{ACCOUNT_ID}/courses" and request.method == "POST":
            self.next_id += 1
            c = {"id": self.next_id, "name": form["course[name]"], "course_code": form.get("course[course_code]", ""),
                 "sis_course_id": form.get("course[sis_course_id]", ""),
                 "enrollment_term_id": int(form.get("course[term_id]") or 0), "workflow_state": "unpublished",
                 "start_at": form.get("course[start_at]"), "end_at": form.get("course[end_at]")}
            self.courses[c["id"]] = self.blank_course(c)
            return ok(c)
        if (m := re.fullmatch(r"/api/v1/courses/(\d+)/sections", path)) and request.method == "POST":
            self.next_id += 1
            sec = {"id": self.next_id, "name": form["course_section[name]"],
                   "sis_section_id": form.get("course_section[sis_section_id]", "")}
            self.courses[int(m.group(1))]["sections"].append(sec)
            return ok({**sec, "course_id": int(m.group(1))})
        if (m := re.fullmatch(r"/api/v1/sections/(\d+)/enrollments", path)) and request.method == "POST":
            sid = int(m.group(1))
            cid = next(c for c, d in self.courses.items() if any(x["id"] == sid for x in d["sections"]))
            self.next_id += 1
            uid = int(form["enrollment[user_id]"])
            name = next((u["name"] for u in self.account_users if u["id"] == uid), "")
            e = {"id": self.next_id, "user_id": uid, "course_section_id": sid, "type": form["enrollment[type]"],
                 "enrollment_state": form.get("enrollment[enrollment_state]", "active"), "user": {"id": uid, "name": name}}
            self.courses[cid]["enrollments"].append(e)
            return ok({**e, "course_id": cid})
        if m := re.fullmatch(r"/api/v1/courses/(\d+)/enrollments/(\d+)(/reactivate)?", path):
            d = self.courses[int(m.group(1))]
            e = next(x for x in d["enrollments"] if x.get("id") == int(m.group(2)))
            if m.group(3) and request.method == "PUT":
                e["enrollment_state"] = "active"
            elif request.method == "DELETE" and form.get("task") in ("inactivate", "deactivate"):
                e["enrollment_state"] = "inactive"
            elif request.method == "DELETE" and form.get("task") == "delete":
                e["enrollment_state"] = "deleted"
            else:
                return self._response(request, 400, {"errors": [{"message": "not a change the fake allows"}]})
            return ok({**e, "course_id": int(m.group(1))})
        if (m := re.fullmatch(r"/api/v1/courses/(\d+)", path)) and request.method == "DELETE" and form.get("event") == "delete":
            self.courses[int(m.group(1))]["course"]["workflow_state"] = "deleted"
            return ok({"delete": True})
        if (m := re.fullmatch(r"/api/v1/sections/(\d+)", path)) and request.method == "PUT":
            for d in self.courses.values():
                for sec in d["sections"]:
                    if sec["id"] == int(m.group(1)):
                        sec["name"] = form["course_section[name]"]
                        return ok(sec)
        if (m := re.fullmatch(r"/api/v1/courses/(\d+)", path)) and request.method == "PUT":
            course = self.courses[int(m.group(1))]["course"]
            if "course[name]" in form:
                course["name"] = form["course[name]"]
            if "course[restrict_enrollments_to_course_dates]" in form:
                course["restrict_enrollments_to_course_dates"] = form["course[restrict_enrollments_to_course_dates]"] == "true"
            if "course[term_id]" in form:
                course["enrollment_term_id"] = int(form["course[term_id]"] or 0)
            if "course[end_at]" in form:
                course["end_at"] = form["course[end_at]"] or None
            event = form.get("course[event]")
            if event == "undelete":
                course["workflow_state"] = "claimed"
            if event == "claim" and self.courses[int(m.group(1))]["submissions"]:
                return self._response(request, 400, {"errors": [{"message": "Can't unpublish if there are student submissions"}]})
            if event in ("offer", "claim"):
                course["workflow_state"] = "available" if event == "offer" else "claimed"
            return ok(course)
        if (m := re.fullmatch(r"/api/v1/courses/(\d+)/blueprint_templates/default/update_associations", path)) \
                and request.method == "PUT":
            links = self.blueprint_links.setdefault(int(m.group(1)), [])
            for k, vals in parse_qs(request.body or "").items():
                for v in vals:
                    if k == "course_ids_to_add[]" and int(v) not in links:
                        links.append(int(v))
                    elif k == "course_ids_to_remove[]" and int(v) in links:
                        links.remove(int(v))
            return ok({})
        if (m := re.fullmatch(r"/api/v1/courses/(\d+)/blueprint_templates/default/migrations", path)) \
                and request.method == "POST":
            self.migrations.append(("sync", int(m.group(1)), form.get("comment", "")))
            return ok({"id": len(self.migrations)})
        if (m := re.fullmatch(r"/api/v1/courses/(\d+)/content_migrations", path)) and request.method == "POST":
            self.migrations.append(("copy", int(m.group(1)), form.get("settings[source_course_id]")))
            self.migration_forms.append(dict(form))
            return ok({"id": len(self.migrations), "workflow_state": "running"})
        if path == f"/api/v1/accounts/{ACCOUNT_ID}/users" and request.method == "POST":
            self.next_id += 1
            u = {"id": self.next_id, "name": form["user[name]"], "sis_user_id": form["pseudonym[sis_user_id]"],
                 "login_id": form["pseudonym[unique_id]"], "email": form.get("communication_channel[address]", "")}
            self.account_users.append(u)
            return ok(u)
        return None

    def _write(self, request, path):
        form = {k: v[0] for k, v in parse_qs(request.body or "").items()}
        self.writes.append((request.method, path, form))
        done = self._rosters_write(request, path, form)
        if done is not None:
            return done
        denied = self._response(request, 401, {"status": "unauthorized",
                                               "errors": [{"message": "user not authorized to perform that action"}]})
        if path == "/api/v1/calendar_events" and request.method == "POST":
            # Only the person themselves can add to their own calendar here.
            if form.get("calendar_event[context_code]") != f"user_{self.token_user}":
                return denied
            ids = []
            for _ in range(int(form.get("calendar_event[duplicate][count]") or 0) + 1):
                self.next_id += 1
                self.calendar_events[self.next_id] = {**form, "owner": self.token_user}
                ids.append(self.next_id)
            return self._response(request, 201, {"id": ids[0], "duplicates": [{"calendar_event": {"id": i}} for i in ids[1:]]})
        if (m := re.fullmatch(r"/api/v1/calendar_events/(\d+)", path)) and request.method == "DELETE":
            ev = self.calendar_events.get(int(m.group(1)))
            if ev and ev["owner"] != self.token_user:
                return denied
            self.calendar_events.pop(int(m.group(1)), None)
            return self._response(request, 200, {"id": int(m.group(1))})
        if path == "/api/v1/conversations":
            if form.get("context_code") and self.token_user in self.no_context_senders:
                return self._response(request, 400, [{"attribute": "context_code", "type": "invalid",
                                                      "message": "Invalid context"}])
            self.messages.append({"from": self.token_user, **{k: v for k, v in form.items()},
                                  "recipients": parse_qs(request.body or "").get("recipients[]", [])})
            return self._response(request, 201, [{"id": len(self.messages)}])
        if m := re.fullmatch(r"/api/v1/courses/(\d+)/assignments/(\d+)/submissions/self", path):
            # A student commenting on their own submission.
            self.comments.append({"course": int(m.group(1)), "assignment": int(m.group(2)), "user": self.token_user,
                                  "text": form.get("comment[text_comment]", "")})
            return self._response(request, 200, {"id": 1})
        if m := re.fullmatch(r"/api/v1/courses/(\d+)/assignments/(\d+)/submissions/(\d+)", path):
            if self.token_user != TEACHER_ID:
                return denied
            self.excused.append((int(m.group(1)), int(m.group(2)), int(m.group(3))))
            return self._response(request, 200, {"excused": True})
        if m := re.fullmatch(r"/api/v1/courses/(\d+)/assignments/(\d+)/overrides", path):
            key = (int(m.group(1)), int(m.group(2)), form.get("assignment_override[student_ids][]"))
            if self.token_user != TEACHER_ID:
                return denied
            if key in self.overrides:
                return self._response(request, 400, {"errors": {"assignment_override_students": [
                    {"message": "already belongs to an assignment override"}]}})
            self.overrides[key] = form.get("assignment_override[due_at]")
            return self._response(request, 201, {"id": len(self.overrides)})
        if m := re.fullmatch(r"/api/v1/courses/(\d+)/group_categories", path):
            d = self.courses.get(int(m.group(1)))
            if d is None or d["course"]["id"] in self.forbid_writes:
                return denied
            self.next_id += 1
            cat = {"id": self.next_id, "name": form["name"], "non_collaborative": form.get("non_collaborative") == "true"}
            d["categories"].append(cat)
            d["cat_groups"][cat["id"]] = []
            return self._response(request, 200, cat)
        if m := re.fullmatch(r"/api/v1/group_categories/(\d+)/groups", path):
            cid = int(m.group(1))
            d = self._course_of("category", cid)
            if d is None or d["course"]["id"] in self.forbid_writes:
                return denied
            self.next_id += 1
            g = {"id": self.next_id, "name": form["name"]}
            d["cat_groups"][cid].append(g)
            d["group_users"][g["id"]] = []
            return self._response(request, 200, {**g, "group_category_id": cid})
        if m := re.fullmatch(r"/api/v1/groups/(\d+)/memberships", path):
            gid = int(m.group(1))
            d = self._course_of("group", gid)
            if d is None or d["course"]["id"] in self.forbid_writes:
                return denied
            users = d["group_users"].setdefault(gid, [])
            uid = int(form["user_id"])
            if all(u["id"] != uid for u in users):
                users.append({"id": uid})
            return self._response(request, 200, {"id": self.next_id, "group_id": gid, "user_id": uid})
        if m := re.fullmatch(r"/api/v1/groups/(\d+)/users/(\d+)", path):
            gid, uid = int(m.group(1)), int(m.group(2))
            d = self._course_of("group", gid)
            if d is None or d["course"]["id"] in self.forbid_writes:
                return denied
            d["group_users"][gid] = [u for u in d["group_users"].get(gid, []) if u["id"] != uid]
            return self._response(request, 200, {"ok": True})
        if m := re.fullmatch(r"/api/v1/groups/(\d+)", path):
            gid = int(m.group(1))
            d = self._course_of("group", gid)
            if d is None or d["course"]["id"] in self.forbid_writes:
                return denied
            for cid, groups in d["cat_groups"].items():
                for g in list(groups):
                    if g["id"] == gid:
                        if request.method == "PUT":
                            g["name"] = form["name"]
                        else:
                            groups.remove(g)
            if request.method == "DELETE":
                d["group_users"].pop(gid, None)
            return self._response(request, 200, {"id": gid})
        if m := re.fullmatch(r"/api/v1/group_categories/(\d+)", path):
            cid = int(m.group(1))
            d = self._course_of("category", cid)
            if d is None or d["course"]["id"] in self.forbid_writes:
                return denied
            if request.method == "PUT":
                next(c for c in d["categories"] if c["id"] == cid)["name"] = form["name"]
            else:
                d["categories"] = [c for c in d["categories"] if c["id"] != cid]
                d["cat_groups"].pop(cid, None)
            return self._response(request, 200, {"id": cid})
        return self._response(request, 404, {"errors": "not found"})

    def close(self):
        pass


def fake_session(fake: FakeCanvas) -> requests.Session:
    s = requests.Session()
    s.mount(CANVAS, fake)
    s.mount(SSO, fake)
    return s
