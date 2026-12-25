"""Veracross, read-only: the school's records for schools that use Veracross
instead of Blackbaud (chosen in Settings → What Insights does → Student records).

Talks to Veracross API v3 (https://api-docs.veracross.com):

- Sign-in is OAuth client credentials. An Insights admin pastes the school
  route, the client ID and secret of an OAuth application the school's
  Veracross admin made, and its scopes. The ID and secret are sealed
  (TokenBox) before they're stored. Tokens last an hour, can't be refreshed,
  and a school's application can hold at most ten, so Insights keeps one
  per instance and asks for a new one five minutes before it runs out.
- Every list is paged with X-Page-Number / X-Page-Size headers (1,000 a
  page, the most Veracross allows); the last page is the first short one.
- Only GET requests are ever sent to the Data API.

What it reads: classes, enrollments, students (with their advisor) and
staff. What it doesn't (yet): class meeting times, attendance, saved
lists. Features that need those say so (sis.FEATURES).

See docs/VERACROSS.md for what the school's Veracross admin sets up.
"""

from __future__ import annotations

import re
import threading
import time
from datetime import date, datetime, timezone

import requests
from flask import Blueprint, current_app, jsonify, request, session

from . import settings_store
from .security import TokenBox
from .sis import SisError
from .store import StoreError

bp = Blueprint("veracross", __name__)

COLLECTION = "veracross"
CONNECTION = "connection"
TOKEN_URL = "https://accounts.veracross.com/{route}/oauth/token"
API_URL = "https://api.veracross.com/{route}/v3"
PAGE = 1000
MAX_PAGES = 200            # 200,000 rows: far past any school; stops a runaway loop
RENEW_MARGIN = 300         # seconds before expiry to ask for a new token
# The scopes Insights reads with. The school's OAuth application must have each.
SCOPES = ("academics.classes:list", "academics.enrollments:list", "students:list", "staff_faculty:list")

_lock = threading.Lock()


class VeracrossError(SisError):
    pass


class NotConnected(VeracrossError):
    pass


# --- Storage -----------------------------------------------------------------------------------


def _store():
    return current_app.extensions["request_store"]


def _http() -> requests.Session:
    return current_app.extensions["http"]


def _box() -> TokenBox:
    return current_app.extensions.setdefault(
        "veracross_box", TokenBox(current_app.config["SETTINGS"].session_secret, purpose=b"veracross-token"))


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _route_ok(route: str) -> bool:
    return bool(re.fullmatch(r"[a-z0-9][a-z0-9_\-]{0,62}", route or ""))


def connection() -> dict | None:
    """What Setup shows about the connection (never the ID or secret)."""
    try:
        doc = _store().get(COLLECTION, CONNECTION)
    except StoreError:
        return None
    if not doc or not doc.get("sealed"):
        return None
    return {k: doc.get(k) for k in ("route", "scopes", "connected_by", "connected_at", "client_hint")}


def _credentials() -> dict:
    doc = _store().get(COLLECTION, CONNECTION) or {}
    creds = _box().open(doc.get("sealed")) if doc.get("sealed") else None
    if not creds or not _route_ok(doc.get("route", "")):
        raise NotConnected("Veracross isn't connected yet (Records → Veracross → Setup).", 409)
    return {**creds, "route": doc["route"], "scopes": doc.get("scopes") or " ".join(SCOPES)}


def _token_cache() -> dict:
    return current_app.extensions.setdefault("veracross_token", {})


def forget_cache() -> None:
    current_app.extensions.pop("veracross_cache", None)


def _ask_token(route: str, client_id: str, secret: str, scopes: str) -> dict:
    try:
        resp = _http().post(TOKEN_URL.format(route=route), timeout=20, data={
            "grant_type": "client_credentials", "client_id": client_id, "client_secret": secret, "scope": scopes})
    except requests.RequestException:
        raise VeracrossError("Couldn't reach Veracross. Try again in a minute.", 502) from None
    if resp.status_code in (400, 401, 403):
        raise VeracrossError("Veracross didn't accept the client ID, secret or scopes. Check them against the "
                             "OAuth application in Veracross (each scope must be approved there).", 400)
    if resp.status_code != 200:
        raise VeracrossError(f"Veracross's sign-in answered {resp.status_code}. Try again later.", 502)
    body = resp.json()
    if not body.get("access_token"):
        raise VeracrossError("Veracross's sign-in gave no token.", 502)
    return {"access": body["access_token"], "expires_at": time.time() + int(body.get("expires_in") or 3600)}


# --- Reading -----------------------------------------------------------------------------------


class Reader:
    """GETs from the Data API, every page, cached for the request's lifetime."""

    def __init__(self, route: str, token: str, http: requests.Session, cache: dict):
        self.route, self.token, self.http, self.cache = route, token, http, cache
        self.calls = 0

    def values(self, path: str, params: dict | None = None, value_lists: bool = False) -> list[dict]:
        rows, _ = self.read(path, params, value_lists)
        return rows

    def read(self, path: str, params: dict | None = None, value_lists: bool = False) -> tuple[list[dict], list[dict]]:
        if not re.fullmatch(r"/[a-z_]+(/[a-z_]+)*", path or ""):
            raise VeracrossError("Not a Veracross path", 500)
        key = (path, tuple(sorted((params or {}).items())), value_lists)
        if key in self.cache:
            return self.cache[key]
        rows, lists = [], []
        for page in range(1, MAX_PAGES + 1):
            headers = {"Authorization": f"Bearer {self.token}", "Accept": "application/json",
                       "X-Page-Number": str(page), "X-Page-Size": str(PAGE)}
            if value_lists and page == 1:
                headers["X-API-Value-Lists"] = "include"
            try:
                resp = self.http.get(API_URL.format(route=self.route) + path, params=params or {}, headers=headers,
                                     timeout=30)
            except requests.RequestException:
                raise VeracrossError("Couldn't reach Veracross. Try again in a minute.", 502) from None
            self.calls += 1
            if resp.status_code == 401:
                _token_cache().clear()
                raise VeracrossError("Veracross's token was refused. Try again; if it keeps happening, check the "
                                     "connection in Setup.", 502)
            if resp.status_code == 403:
                raise VeracrossError(f"Veracross won't share {path} with Insights. Add the scope for it to the "
                                     "school's OAuth application in Veracross.", 403)
            if resp.status_code == 429:
                raise VeracrossError("Veracross asked Insights to slow down. Try again in a few minutes.", 429)
            if resp.status_code != 200:
                raise VeracrossError(f"Veracross answered {resp.status_code} for {path}.", 502)
            body = resp.json() or {}
            data = body.get("data") or []
            if isinstance(data, dict):
                data = [data]
            rows.extend(data)
            if page == 1:
                lists = body.get("value_lists") or []
            if len(data) < PAGE:
                break
        self.cache[key] = (rows, lists)
        return rows, lists


def reader() -> Reader:
    creds = _credentials()
    with _lock:
        tok = _token_cache()
        if tok.get("route") != creds["route"] or not tok.get("access") or tok.get("expires_at", 0) - RENEW_MARGIN < time.time():
            tok.clear()
            tok.update(_ask_token(creds["route"], creds["client_id"], creds["client_secret"], creds["scopes"]), route=creds["route"])
        access = tok["access"]
    return Reader(creds["route"], access, _http(), current_app.extensions.setdefault("veracross_cache", {}))


def _labels(lists: list[dict], field: str) -> dict[str, str]:
    """{id: description} from a response's value lists, for one field."""
    out = {}
    for vl in lists or []:
        if field in (vl.get("fields") or []):
            for item in vl.get("items") or []:
                out[str(item.get("id"))] = str(item.get("description") or "")
    return out


def _name(first: str, last: str) -> str:
    return f"{first or ''} {last or ''}".strip()


def _d(v) -> str:
    return str(v or "")[:10]


def _short(day: str) -> str:
    try:
        d = date.fromisoformat(day)
    except ValueError:
        return day
    return f"{d:%b} {d.day}"


# --- The provider ------------------------------------------------------------------------------


class VeracrossProvider:
    key = "veracross"
    label = "Veracross"
    section_prefix = "vc-"
    setup_href = "/veracross/setup"
    features = {"advisories", "staff", "changes"}

    def __init__(self, reader_: Reader | None = None):
        self._r = reader_

    @property
    def r(self) -> Reader:
        if self._r is None:
            self._r = reader()
        return self._r

    @property
    def calls(self) -> int:
        return self._r.calls if self._r is not None else 0

    def on(self) -> bool:
        return self.connected()

    def connected(self) -> bool:
        return connection() is not None

    def forget_cache(self) -> None:
        forget_cache()

    # Years: Veracross numbers a school year by the year it starts (2026 is 2026-27).
    def year_label(self, year: str) -> str:
        return str(int(year[:4]))

    def years(self) -> list[str]:
        y = date.today().year
        return [str(x) for x in range(y - 3, y + 2)]

    def _classes(self, label: str, level_ids: list | None = None) -> tuple[list[dict], dict[str, str]]:
        rows, lists = [], {}
        for lv in level_ids or [None]:
            params = {"school_year": label}
            if lv is not None:
                params["school_level"] = lv
            data, vl = self.r.read("/academics/classes", params, value_lists=True)
            rows.extend(data)
            lists.update(_labels(vl, "school_level"))
        return rows, lists

    def levels(self) -> list[dict]:
        from .planner import _today, year_of

        rows, names = self._classes(self.year_label(str(year_of(_today()))))
        ids = sorted({c.get("school_level") for c in rows if c.get("school_level") is not None}, key=str)
        return [{"id": i, "name": names.get(str(i)) or str(i)} for i in ids]

    def _term_of(self, c: dict, year_span: tuple[str, str]) -> tuple[str, str]:
        begin, end = _d(c.get("begin_date")), _d(c.get("end_date"))
        tid = f"{begin}~{end}"
        if (begin, end) == year_span:
            return tid, "Full year"
        return tid, f"{_short(begin)} – {_short(end)}" if begin and end else "Dates not set"

    def _spans(self, rows: list[dict]) -> tuple[str, str]:
        begins = [_d(c.get("begin_date")) for c in rows if c.get("begin_date")]
        ends = [_d(c.get("end_date")) for c in rows if c.get("end_date")]
        return (min(begins) if begins else "", max(ends) if ends else "")

    def terms(self, label: str) -> list[dict]:
        """Veracross has no single list of terms classes hang on: each class
        has its own dates. Insights treats each distinct pair of dates as a
        term ("Full year" when a class runs the whole year)."""
        rows, _ = self._classes(label)
        span = self._spans(rows)
        seen: dict[str, dict] = {}
        for c in rows:
            tid, name = self._term_of(c, span)
            if tid not in seen:
                seen[tid] = {"id": tid, "name": name, "begin": _d(c.get("begin_date")), "end": _d(c.get("end_date")),
                             "level_id": None}
        return sorted(seen.values(), key=lambda t: (t["begin"], t["end"]))

    def students(self) -> dict[int, dict]:
        out = {}
        for s in self.r.values("/students"):
            if s.get("id") is None:
                continue
            first = s.get("preferred_name") or s.get("first_name") or ""
            out[int(s["id"])] = {"host_id": str(s.get("username") or "").strip(), "student_id": "",
                                 "email": str(s.get("email_1") or "").strip().lower(),
                                 "first_name": first, "last_name": s.get("last_name") or "",
                                 "name": _name(first, s.get("last_name") or ""),
                                 "advisor": (s.get("advisor") or {}), "grade_level": s.get("grade_level"),
                                 "school_level": s.get("school_level")}
        return out

    def _staff_by_id(self) -> dict[int, dict]:
        today = date.today().isoformat()
        out = {}
        for u in self.r.values("/staff_faculty"):
            if u.get("id") is None:
                continue
            if u.get("date_terminated") and _d(u["date_terminated"]) < today:
                continue
            first = u.get("preferred_name") or u.get("first_name") or ""
            out[int(u["id"])] = {"id": str(u["id"]), "email": str(u.get("email_1") or "").strip().lower(),
                                 "name": _name(first, u.get("last_name") or "")}
        return out

    def staff(self, role_names: list[str] | None = None) -> list[dict]:
        """Current staff and faculty (Veracross's own staff roles; role_names is Blackbaud's and not used)."""
        return list(self._staff_by_id().values())

    def academic_rosters(self, label: str, levels: list) -> list[dict]:
        classes, level_names = self._classes(label, levels)
        span = self._spans(classes)
        students = self.students()
        staff = self._staff_by_id()
        by_class: dict[int, list[dict]] = {}
        for e in self.r.values("/academics/enrollments", {"school_year": label}):
            if e.get("internal_class_id") is None or e.get("person_id") is None:
                continue
            pid = int(e["person_id"])
            s = students.get(pid) or {}
            by_class.setdefault(int(e["internal_class_id"]), []).append({
                "id": pid, "email": s.get("email", ""), "name": s.get("name") or str(e.get("person_name") or ""),
                "first_name": s.get("first_name", ""), "last_name": s.get("last_name", ""),
                "enrolled": _d(e.get("late_date_enrolled")), "left": _d(e.get("date_withdrawn"))})
        out = []
        for c in classes:
            if c.get("id") is None:
                continue
            cid = int(c["id"])
            course = c.get("course") or {}
            teachers = []
            if c.get("primary_teacher_id"):
                tid = int(c["primary_teacher_id"])
                t = staff.get(tid) or {}
                teachers.append({"id": tid, "email": t.get("email", ""), "name": t.get("name") or str(c.get("primary_teacher_name") or ""),
                                 "first_name": "", "last_name": "", "enrolled": "", "left": ""})
            term_id, term = self._term_of(c, span)
            out.append({"id": cid, "lead": cid, "identifier": str(c.get("class_id") or ""),
                        "name": str(c.get("description") or ""),
                        "course": str(course.get("course_name") or c.get("description") or ""),
                        "code": str(course.get("course_id") or ""), "term": term, "term_id": term_id,
                        "level": level_names.get(str(c.get("school_level")), ""),
                        "teachers": teachers, "students": by_class.get(cid, [])})
        return out

    def advisories(self, label: str, levels: list) -> list[dict]:
        """Advisories from each student's advisor (Veracross keeps the advisor on the student)."""
        staff = self._staff_by_id()
        groups: dict[int, dict] = {}
        for sid, s in self.students().items():
            a = s.get("advisor") or {}
            if not a.get("id"):
                continue
            if levels and s.get("school_level") not in levels:
                continue
            aid = int(a["id"])
            t = staff.get(aid) or {}
            g = groups.setdefault(aid, {"name": str(a.get("name") or t.get("name") or ""),
                                        "advisors": [{"id": aid, "email": t.get("email", ""), "name": t.get("name") or str(a.get("name") or "")}],
                                        "students": []})
            g["students"].append({"id": sid, "email": s["email"], "name": s["name"]})
        return list(groups.values())

    def changed_since(self, label: str, since: str, levels: list) -> int:
        """Enrollments changed since a time (Veracross filters on the whole time)."""
        return len(self.r.values("/academics/enrollments", {"school_year": label, "on_or_after_last_modified_date": since}))

    def blocks(self, start: str, end: str) -> dict[int, str]:
        return {}

    def meetings(self, start: str, end: str) -> list[dict]:
        raise VeracrossError("Class times from Veracross aren't available in Insights yet.", 409)

    def excuse_types(self) -> list[dict]:
        raise VeracrossError("Attendance excuses come from Blackbaud; Veracross isn't supported for attendance yet.", 409)


# --- Setup (Insights admins) -------------------------------------------------------------------


def _need_admin():
    if not (session.get("user") and session.get("desk")) or session.get("student"):
        return jsonify({"error": "forbidden", "message": "Open Insights from Canvas first."}), 403
    from .desk import _csrf_ok

    if request.method != "GET" and not _csrf_ok():
        return jsonify({"error": "csrf", "message": "Reload the page and try again."}), 400
    if not settings_store.is_admin():
        return jsonify({"error": "forbidden", "message": "Only Insights admins set up Veracross."}), 403
    return None


def _view() -> dict:
    return {"connection": connection(), "chosen": settings_store.school().sis == "veracross",
            "default_scopes": " ".join(SCOPES)}


@bp.route("/api/veracross/setup", methods=["GET", "POST"])
def setup():
    refused = _need_admin()
    if refused:
        return refused
    if request.method == "GET":
        return jsonify(_view())
    body = request.get_json(silent=True) or {}
    route = str(body.get("route") or "").strip().lower()
    client_id = str(body.get("client_id") or "").strip()
    secret = str(body.get("client_secret") or "").strip()
    scopes = " ".join(str(body.get("scopes") or " ".join(SCOPES)).split())[:500]
    if not _route_ok(route):
        return jsonify({"error": "bad", "message": "The school route is the short name in your Veracross web "
                        "address (accounts.veracross.com/<route>/…): letters, numbers and dashes."}), 400
    if not (0 < len(client_id) <= 200 and 0 < len(secret) <= 400):
        return jsonify({"error": "bad", "message": "Paste the client ID and client secret from the OAuth application."}), 400
    try:
        _ask_token(route, client_id, secret, scopes)
    except VeracrossError as e:
        return jsonify({"error": "veracross", "message": e.message}), e.status if e.status < 500 else 502
    me = session.get("user") or {}
    try:
        _store().put(COLLECTION, CONNECTION, {
            "sealed": _box().seal({"client_id": client_id, "client_secret": secret}), "route": route,
            "scopes": scopes, "client_hint": client_id[-4:], "connected_by": me.get("name", ""),
            "connected_at": _now()})
    except StoreError:
        return jsonify({"error": "store", "message": "Couldn't save just now. Try again."}), 503
    _token_cache().clear()
    forget_cache()
    return jsonify(_view())


@bp.route("/api/veracross/disconnect", methods=["POST"])
def disconnect():
    refused = _need_admin()
    if refused:
        return refused
    try:
        _store().delete(COLLECTION, CONNECTION)
    except StoreError:
        return jsonify({"error": "store", "message": "Couldn't save just now. Try again."}), 503
    _token_cache().clear()
    forget_cache()
    return jsonify(_view())


@bp.route("/api/veracross/check", methods=["POST"])
def check():
    """Reads each thing Insights uses once and says what it found."""
    refused = _need_admin()
    if refused:
        return refused
    from .planner import _today, year_of

    forget_cache()
    rows = []

    def attempt(name, fn):
        try:
            rows.append({"name": name, "ok": True, "detail": fn()})
        except SisError as e:
            rows.append({"name": name, "ok": False, "detail": e.message})

    p = VeracrossProvider()
    label = p.year_label(str(year_of(_today())))
    attempt("Sign-in", lambda: "Veracross gave Insights a token." if p.r else "")
    if not rows[-1]["ok"]:
        return jsonify({"rows": rows})
    attempt(f"Classes in {label}", lambda: f"{len(p._classes(label)[0])} classes")
    attempt("Enrollments", lambda: f"{len(p.r.values('/academics/enrollments', {'school_year': label}))} enrollments")
    attempt("Students", lambda: f"{len(p.students())} students")
    attempt("Staff and faculty", lambda: f"{len(p.staff())} people")
    return jsonify({"rows": rows, "calls": p.calls})
