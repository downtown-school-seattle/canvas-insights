"""Blackbaud Education Management, through Blackbaud's SKY API.

Insights reads Blackbaud to check Canvas against it (Courses & rosters,
advisors for the 4-year planner) and makes two kinds of change there: an
attendance record for a planned absence, and (from Account changes) a
person's school email once Insights has made their Google account. Each is
made by the person who chooses to, with their own Blackbaud sign-in.

Two connections, kept apart on purpose:

* **The school's connection, for reading.** An Insights admin connects once,
  signed in to Blackbaud as an account made for Insights (see
  docs/BLACKBAUD.md). Its tokens are encrypted and kept in Firestore
  (collection ``blackbaud``, document ``connection``), and are only ever
  used through ``Reader``, which can only send GET requests.
* **A person's own sign-in, for the one change.** Someone recording
  attendance signs in to Blackbaud as themselves, so Blackbaud checks their
  own role (Attendance Manager) and records the change as theirs. Only the
  short-lived access token is kept, encrypted, for an hour; nothing that
  could renew it.

Every change Insights may make is listed in ``ALLOWED_WRITES``; ``Writer``
refuses anything else, and tests/test_blackbaud.py checks that the code
asks for nothing more. There's one PATCH (a user's email, in
``Writer.update``) and no PUT or DELETE anywhere. Adding new students from
Ravenna directly (users, candidate records, relationships) is off unless a
school turns it on, and each POST sends only the fields POST_FIELDS lists.

SKY API limits: 10 calls a second and 25,000 a day per subscription. Reads
are cached for ten minutes, and throttled calls wait and try again.
"""

from __future__ import annotations

from .sis import SisError

import re
import threading
import time
from datetime import datetime, timezone
from typing import Callable
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

import requests
from flask import Blueprint, current_app, jsonify, redirect, render_template, request, session

from . import settings_store
from .security import TokenBox
from .store import StoreError

bp = Blueprint("blackbaud", __name__)

AUTHORIZE_URL = "https://app.blackbaud.com/oauth/authorize"
TOKEN_URL = "https://oauth2.sky.blackbaud.com/token"
API_URL = "https://api.sky.blackbaud.com/school"

COLLECTION = "blackbaud"
CONNECTION = "connection"
PEOPLE = "blackbaud_people"     # a person's own sign-in, for the one change
STATE_MAX_AGE = 900
REFRESH_MARGIN = 120
PERSONAL_MAX_AGE = 3600         # a person's sign-in is kept at most an hour
CACHE_SECONDS = 600
RETRY_DELAYS = (1, 2, 4, 8)

# Every change Insights may make in Blackbaud, as (method, path). Nothing
# else is ever sent. Add to this only with a second maintainer's review.
ALLOWED_WRITES = frozenset({
    ("POST", "/v1/attendance"),   # one attendance record for a planned absence
    ("PATCH", "/v1/users"),       # a person's school email, after Account changes made their Google account
    # New students from Ravenna, only when a school turns on adding them directly (admits.py; off by default):
    ("POST", "/v1/users"),                              # the student, and each parent new to Blackbaud
    ("POST", "/v1/admissions/candidates"),              # the student's candidate record (year, grade, checklist)
    ("POST", "/v1/users/{id}/relationships"),           # student and parent, and two parents as spouses
})
# The only fields a POST may send, by path (attendance's are set in attendance.py and checked there).
POST_FIELDS = {
    "/v1/users": frozenset({"host_id", "student_id", "first_name", "middle_name", "preferred_name", "last_name",
                            "gender", "dob", "email"}),
    "/v1/admissions/candidates": frozenset({"user_id", "entering_year", "entering_grade_id", "checklist_id"}),
    "/v1/users/{id}/relationships": frozenset({"left_user", "relationship_type", "resides_with", "list_as_parent",
                                               "give_parental_access", "primary"}),
}
# The only fields a PATCH may send, by path: a user's email and nothing else about them.
PATCH_FIELDS = {"/v1/users": frozenset({"id", "email"})}


class BlackbaudError(SisError):
    pass


class NotConnected(BlackbaudError):
    """Nobody has connected Blackbaud yet, or the connection has lapsed."""


class BlackbaudRefused(BlackbaudError):
    """Blackbaud said no: usually a role the signed-in account doesn't have."""


def _settings():
    return current_app.config["SETTINGS"]


def _store():
    return current_app.extensions["request_store"]


def _http() -> requests.Session:
    return current_app.extensions["http"]


def _box() -> TokenBox:
    return current_app.extensions.setdefault(
        "blackbaud_box", TokenBox(_settings().session_secret, purpose=b"blackbaud-token"))


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _sleep() -> Callable[[float], None]:
    return current_app.extensions.get("sleep") or time.sleep


def ready() -> bool:
    """The deployment has the SKY application's ID, secret and key."""
    return _settings().blackbaud_ready


def on() -> bool:
    return ready() and settings_store.feature_on("blackbaud")


# --- Talking to the SKY API ------------------------------------------------------------------


def _clean_path(path: str) -> str:
    if not re.fullmatch(r"/v1/[A-Za-z0-9_/\-]+", path or "") or ".." in path:
        raise BlackbaudError("Not a School API path", 500)
    return path


def _retry_after(resp: requests.Response, fallback: float) -> float:
    try:
        return min(30.0, max(0.5, float(resp.headers.get("Retry-After", fallback))))
    except ValueError:
        return fallback


def _throttled(resp: requests.Response) -> bool:
    # 429: too many a second. 403 with Retry-After: the day's quota.
    return resp.status_code == 429 or (resp.status_code == 403 and "Retry-After" in resp.headers)


def _message(resp: requests.Response) -> str:
    try:
        body = resp.json()
    except ValueError:
        return resp.text[:200]
    if isinstance(body, dict):
        for k in ("message", "title", "error_description", "error"):
            if body.get(k):
                return str(body[k])[:200]
        if isinstance(body.get("errors"), list) and body["errors"]:
            e = body["errors"][0]
            return str(e.get("message") if isinstance(e, dict) else e)[:200]
    return str(body)[:200]


def _check(resp: requests.Response, path: str):
    if resp.status_code == 401:
        raise NotConnected("Blackbaud didn't accept the sign-in. Connect again.", 401)
    if resp.status_code in (403, 404):
        raise BlackbaudRefused(f"Blackbaud refused {path} (HTTP {resp.status_code}): {_message(resp)}", resp.status_code)
    if resp.status_code >= 400:
        raise BlackbaudError(f"Blackbaud returned HTTP {resp.status_code} for {path}: {_message(resp)}", 502)
    if not resp.content:
        return {}
    try:
        return resp.json()
    except ValueError as e:
        raise BlackbaudError("Blackbaud sent something other than JSON", 502) from e


class Reader:
    """Reads the School API. It has no way to send anything but GET."""

    def __init__(self, token: str, key: str, http: requests.Session, sleep: Callable[[float], None] = time.sleep,
                 cache: dict | None = None):
        self._headers = {"Authorization": f"Bearer {token}", "Bb-Api-Subscription-Key": key,
                         "Accept": "application/json"}
        self._http = http
        self._sleep = sleep
        self._cache = cache
        self.calls = 0

    def read(self, path: str, params: dict | None = None):
        path = _clean_path(path)
        key = (path, tuple(sorted((params or {}).items())))
        if self._cache is not None:
            hit = self._cache.get(key)
            if hit and time.time() - hit[1] < CACHE_SECONDS:
                return hit[0]
        url = API_URL + path
        resp = None
        for delay in (*RETRY_DELAYS, None):
            try:
                resp = self._http.get(url, params=params, headers=self._headers, timeout=60)
            except requests.RequestException as e:
                if delay is None:
                    raise BlackbaudError(f"Couldn't reach Blackbaud ({type(e).__name__})", 504) from e
                self._sleep(delay)
                continue
            self.calls += 1
            if (_throttled(resp) or resp.status_code in (500, 502, 503)) and delay is not None:
                self._sleep(_retry_after(resp, delay))
                continue
            break
        body = _check(resp, path)
        if self._cache is not None:
            self._cache[key] = (body, time.time())
        return body

    def values(self, path: str, params: dict | None = None) -> list:
        """A collection's items: {"count", "value": [...]} or a bare list."""
        body = self.read(path, params)
        if isinstance(body, list):
            return body
        return list((body or {}).get("value") or [])

    def users_extended(self, base_role_ids: str) -> list[dict]:
        """GET /v1/users/extended: up to 1000 users a page; the marker is the
        last user's ID. (Blackbaud has been known to repeat that user on the
        next page, so repeats are dropped.)"""
        out, seen, marker = [], set(), None
        for _ in range(100):
            params = {"base_role_ids": base_role_ids, **({"marker": marker} if marker else {})}
            page = self.values("/v1/users/extended", params)
            new = [u for u in page if u.get("id") is not None and u["id"] not in seen]
            seen.update(u["id"] for u in new)
            out += new
            if len(page) < 1000 or not new:
                break
            marker = page[-1]["id"]
        return out


class Writer(Reader):
    """A person's own Blackbaud sign-in: reads, plus the changes listed in
    ALLOWED_WRITES and nothing else."""

    def create(self, path: str, body: dict, summary: dict | None = None) -> dict:
        """One POST from ALLOWED_WRITES, with only the fields POST_FIELDS lists for it. `summary` is what the
        history of outside changes keeps instead of the body (no birthdays there)."""
        path = _clean_path(path)
        shape = re.sub(r"/\d+(?=/|$)", "/{id}", path)
        if ("POST", shape) not in ALLOWED_WRITES:
            raise BlackbaudError(f"Insights doesn't make changes at {path} in Blackbaud", 500)
        if shape in POST_FIELDS and not set(body) <= POST_FIELDS[shape]:
            raise BlackbaudError(f"Insights sends only {', '.join(sorted(POST_FIELDS[shape]))} to {shape} in Blackbaud", 500)
        resp = None
        for delay in (*RETRY_DELAYS, None):
            try:
                resp = self._http.post(API_URL + path, json=body, headers=self._headers, timeout=60)
            except requests.RequestException as e:
                # Not tried again: Blackbaud may have made the change.
                raise BlackbaudError(f"Couldn't reach Blackbaud ({type(e).__name__}); check whether it went through",
                                     504) from e
            self.calls += 1
            if resp.status_code == 429 and delay is not None:  # refused before anything was done
                self._sleep(_retry_after(resp, delay))
                continue
            break
        out = _check(resp, path)
        from .outside import record  # every change Blackbaud accepted, in one history (outside.py)

        record("blackbaud", "POST", path, summary if summary is not None else body)
        return out

    def update(self, path: str, body: dict) -> dict:
        """One PATCH from ALLOWED_WRITES. Not tried again: Blackbaud may have made the change."""
        path = _clean_path(path)
        if ("PATCH", path) not in ALLOWED_WRITES:
            raise BlackbaudError(f"Insights doesn't make changes at {path} in Blackbaud", 500)
        if not set(body) <= PATCH_FIELDS.get(path, frozenset()):
            raise BlackbaudError(f"Insights changes only {', '.join(sorted(PATCH_FIELDS.get(path, ())))} at {path} in Blackbaud", 500)
        try:
            resp = self._http.patch(API_URL + path, json=body, headers=self._headers, timeout=60)
        except requests.RequestException as e:
            raise BlackbaudError(f"Couldn't reach Blackbaud ({type(e).__name__}); check whether it went through", 504) from e
        self.calls += 1
        out = _check(resp, path)
        from .outside import record

        record("blackbaud", "PATCH", path, body)
        return out


# --- Tokens ----------------------------------------------------------------------------------


def _token_request(data: dict) -> dict:
    s = _settings()
    try:
        resp = _http().post(TOKEN_URL, data={"client_id": s.blackbaud_client_id,
                                             "client_secret": s.blackbaud_client_secret, **data}, timeout=30)
    except requests.RequestException as e:
        raise BlackbaudError(f"Couldn't reach Blackbaud's sign-in ({type(e).__name__})", 504) from e
    if resp.status_code != 200:
        current_app.logger.warning("Blackbaud token request failed: HTTP %s %s", resp.status_code, _message(resp))
        raise NotConnected("Blackbaud didn't issue a sign-in. Connect again.", 401)
    return resp.json()


_lock = threading.Lock()


def _cached_token() -> dict:
    return current_app.extensions.setdefault("blackbaud_token", {})


def connection() -> dict | None:
    """What the Settings page shows about the school's connection (no tokens)."""
    doc = _store().get(COLLECTION, CONNECTION)
    if not doc or not doc.get("sealed"):
        return None
    return {k: doc.get(k) for k in ("user", "roles", "environment", "connected_by", "connected_at", "refreshed_at",
                                    "refresh_expires_at")}


def reader() -> Reader:
    """A Reader with the school's connection, renewed if it's near expiry."""
    if not ready():
        raise NotConnected("Blackbaud isn't set up for this copy of Insights (see docs/BLACKBAUD.md).", 409)
    with _lock:
        tok = _cached_token()
        if not tok.get("access") or tok.get("expires_at", 0) - REFRESH_MARGIN < time.time():
            tok.clear()
            tok.update(_renew())
    cache = current_app.extensions.setdefault("blackbaud_cache", {})
    return Reader(tok["access"], _settings().blackbaud_subscription_key, _http(), _sleep(), cache)


def _renew() -> dict:
    doc = _store().get(COLLECTION, CONNECTION)
    sealed = _box().open((doc or {}).get("sealed"))
    if not sealed or not sealed.get("refresh"):
        raise NotConnected("Blackbaud isn't connected. An Insights admin can connect it under Blackbaud → Setup.", 409)
    if sealed.get("access") and sealed.get("expires_at", 0) - REFRESH_MARGIN > time.time():
        return {"access": sealed["access"], "expires_at": sealed["expires_at"]}
    try:
        fresh = _token_request({"grant_type": "refresh_token", "refresh_token": sealed["refresh"]})
    except NotConnected:
        # Another copy of Insights may have just renewed it: read it again once.
        again = _box().open((_store().get(COLLECTION, CONNECTION) or {}).get("sealed")) or {}
        if again.get("refresh") and again["refresh"] != sealed["refresh"]:
            fresh = _token_request({"grant_type": "refresh_token", "refresh_token": again["refresh"]})
        else:
            raise NotConnected("Blackbaud's connection has lapsed. An Insights admin can connect it again under "
                               "Blackbaud → Setup.", 409)
    new = {"access": fresh["access_token"], "expires_at": time.time() + int(fresh.get("expires_in", 3600)),
           "refresh": fresh.get("refresh_token") or sealed["refresh"]}
    used = sealed["refresh"]

    def change(d):
        current = _box().open(d.get("sealed")) or {}
        if current.get("refresh") not in (None, used):
            return d  # someone else renewed it first: keep theirs
        d["sealed"] = _box().seal(new)
        d["refreshed_at"] = _now()
        if fresh.get("refresh_token_expires_in"):
            d["refresh_expires_at"] = datetime.fromtimestamp(
                time.time() + int(fresh["refresh_token_expires_in"]), timezone.utc).isoformat(timespec="seconds")
        return d

    _store().update(COLLECTION, CONNECTION, change)
    return {"access": new["access"], "expires_at": new["expires_at"]}


def forget_cache() -> None:
    current_app.extensions.pop("blackbaud_cache", None)


def _save_connection(tok: dict, me: dict, by: dict) -> None:
    new = {"access": tok["access_token"], "refresh": tok.get("refresh_token"),
           "expires_at": time.time() + int(tok.get("expires_in", 3600))}
    expires = ""
    if tok.get("refresh_token_expires_in"):
        expires = datetime.fromtimestamp(time.time() + int(tok["refresh_token_expires_in"]),
                                         timezone.utc).isoformat(timespec="seconds")
    _store().put(COLLECTION, CONNECTION, {
        "sealed": _box().seal(new),
        "user": {"id": me.get("id"), "name": " ".join(x for x in (me.get("first_name"), me.get("last_name")) if x)
                 or tok.get("email", "")},
        "roles": sorted({str(r.get("name") or "") for r in me.get("roles") or [] if r.get("name")}),
        "environment": tok.get("environment_name", ""),
        "connected_by": by.get("name", ""), "connected_at": _now(), "refreshed_at": _now(),
        "refresh_expires_at": expires,
    })
    with _lock:
        _cached_token().clear()
    forget_cache()


def disconnect(who: str) -> None:
    _store().delete(COLLECTION, CONNECTION)
    with _lock:
        _cached_token().clear()
    forget_cache()
    settings_store.record("admins", f"Disconnected Blackbaud ({who})")


# A person's own sign-in, for recording attendance.

def my_writer() -> Writer | None:
    me = settings_store.my_id()
    if not me or not ready():
        return None
    doc = _store().get(PEOPLE, str(me)) or {}
    tok = _box().open(doc.get("sealed"))
    if not tok or tok.get("canvas_user_id") != me or tok.get("expires_at", 0) - 60 < time.time():
        return None
    return Writer(tok["access"], _settings().blackbaud_subscription_key, _http(), _sleep())


def my_signin() -> dict | None:
    """Who the signed-in person is in Blackbaud, if they've signed in this hour."""
    me = settings_store.my_id()
    doc = _store().get(PEOPLE, str(me)) or {} if me else {}
    tok = _box().open(doc.get("sealed"))
    if not tok or tok.get("canvas_user_id") != me or tok.get("expires_at", 0) - 60 < time.time():
        return None
    return {"name": tok.get("name", ""), "blackbaud_id": tok.get("blackbaud_id"), "roles": tok.get("roles") or [],
            "until": datetime.fromtimestamp(tok["expires_at"], timezone.utc).isoformat(timespec="seconds")}


def sign_out_me() -> None:
    me = settings_store.my_id()
    if me:
        _store().delete(PEOPLE, str(me))


# --- Connecting: Blackbaud's sign-in opens in its own tab ---------------------------------------
# Blackbaud's sign-in page can't show inside Canvas's frame, and a new tab
# doesn't carry Insights' (partitioned) session cookie. So the page asks for
# a signed, 15-minute link that says who's connecting and why; the tab then
# needs no cookie at all, and the result is kept in Firestore for the page
# to pick up.


def start_link(purpose: str) -> str:
    me = session.get("user") or {}
    st = current_app.extensions["state_signer"].dumps(
        {"u": settings_store.my_id(), "n": me.get("name", ""), "p": purpose})
    return f"{_settings().tool_base_url}/blackbaud/start?{urlencode({'s': st})}"


def _state(value: str) -> dict | None:
    st = current_app.extensions["state_signer"].loads(value or "", max_age=STATE_MAX_AGE)
    if not isinstance(st, dict) or st.get("p") not in ("connect", "me") or not st.get("u"):
        return None
    return st


def _page(title: str, message: str, status: int = 200):
    return render_template("message.html", title=title, message=message), status


@bp.route("/blackbaud/start")
def start():
    if not ready():
        return _page("Blackbaud isn't set up", "This copy of Insights doesn't have Blackbaud's keys yet. "
                     "See docs/BLACKBAUD.md in the Insights repository.", 409)
    st = _state(request.args.get("s", ""))
    if st is None:
        return _page("This link has expired", "Go back to Insights and choose the Blackbaud button again.", 400)
    query = {"client_id": _settings().blackbaud_client_id, "response_type": "code",
             "redirect_uri": _settings().blackbaud_redirect_url, "state": request.args["s"]}
    url = f"{AUTHORIZE_URL}?{urlencode(query)}"
    if request.args.get("go") == "1":
        return redirect(url)
    # Say whose sign-in this is before going on, so a link passed to someone
    # else can't quietly attach their Blackbaud account to another person.
    who = st.get("n") or "someone"
    if st["p"] == "connect":
        title, message = "Connect Blackbaud", (
            f"{who} is connecting Insights to Blackbaud. On the next page, sign in as the account made for "
            "Insights (not your own), then allow access.")
    else:
        title, message = "Sign in to Blackbaud", (
            f"This signs {who} in to Blackbaud for an hour, so Insights can record attendance as them. "
            f"If you aren't {who}, close this tab.")
    return render_template("message.html", title=title, message=message,
                           action_url=f"/blackbaud/start?{urlencode({'s': request.args['s'], 'go': '1'})}",
                           action_text="Continue to Blackbaud")


@bp.route("/blackbaud/callback")
def callback():
    st = _state(request.args.get("state", ""))
    if st is None:
        return _page("This sign-in has expired", "Go back to Insights and choose the Blackbaud button again.", 400)
    if request.args.get("error"):
        return _page("Blackbaud wasn't connected", "Blackbaud says the sign-in was cancelled or not allowed: "
                     f"{request.args.get('error_description') or request.args['error']}. "
                     "If your school hasn't connected the Insights application in Blackbaud yet, see the guide.", 403)
    if st["p"] == "connect":
        ids = settings_store.admin_ids()
        if ids and int(st["u"]) not in ids:
            return _page("Only Insights admins connect Blackbaud", "Ask an Insights admin to connect it.", 403)
    code = request.args.get("code")
    if not code:
        return _page("Blackbaud wasn't connected", "Blackbaud didn't send a sign-in code. Try again.", 400)
    try:
        tok = _token_request({"grant_type": "authorization_code", "code": code,
                              "redirect_uri": _settings().blackbaud_redirect_url})
        who = Reader(tok["access_token"], _settings().blackbaud_subscription_key, _http(), _sleep()).read("/v1/users/me")
    except BlackbaudError as e:
        return _page("Blackbaud wasn't connected", e.message, 502)
    if st["p"] == "connect":
        _save_connection(tok, who, {"name": st.get("n", "")})
        settings_store.record("admins", f"Connected Blackbaud as {who.get('first_name', '')} {who.get('last_name', '')}"
                              .strip() + f" ({st.get('n', '')})")
        return _page("Blackbaud is connected", "Insights can now read Blackbaud as "
                     f"{who.get('first_name', '')} {who.get('last_name', '')}. Close this tab and go back to Insights.")
    # A person's own sign-in: only the hour-long access token is kept.
    sealed = _box().seal({"canvas_user_id": int(st["u"]), "access": tok["access_token"],
                          "expires_at": time.time() + min(PERSONAL_MAX_AGE, int(tok.get("expires_in", 3600))),
                          "blackbaud_id": who.get("id"),
                          "name": f"{who.get('first_name', '')} {who.get('last_name', '')}".strip(),
                          "roles": sorted({str(r.get('name') or '') for r in who.get("roles") or [] if r.get("name")})})
    _store().put(PEOPLE, str(int(st["u"])), {"sealed": sealed, "at": _now()})
    return _page("Signed in to Blackbaud", "For the next hour, Insights can make the Blackbaud changes you choose "
                 "(attendance, school emails) as you. Close this tab and go back to Insights.")


# --- Reading what Insights needs ------------------------------------------------------------------


def year_label(r: Reader, year: str) -> str:
    """Blackbaud's label for an Insights school year ("2027-28")."""
    first = int(year[:4])
    for y in r.values("/v1/years"):
        label = str(y.get("school_year_label") or "")
        if label[:4] == str(first):
            return label
    return f"{first} - {first + 1}"


def levels(r: Reader) -> list[dict]:
    return [{"id": lv.get("id"), "name": lv.get("name") or lv.get("abbreviation") or str(lv.get("id"))}
            for lv in r.values("/v1/levels") if lv.get("id") is not None]


def terms(r: Reader, label: str) -> list[dict]:
    """Academic terms of a school year, with their dates."""
    out = []
    for t in r.values("/v1/terms", {"school_year": label, "offering_type": 1}):
        out.append({"id": t.get("id"), "name": t.get("description") or "", "begin": str(t.get("begin_date") or "")[:10],
                    "end": str(t.get("end_date") or "")[:10], "level_id": t.get("level_id")})
    return out


def role_ids(r: Reader, name: str) -> str:
    ids = [str(x["id"]) for x in r.values("/v1/roles") if str(x.get("name") or "").strip().lower() == name.lower()
           and x.get("id") is not None]
    return ",".join(ids)


STUDENT_BASE_ROLE = 14   # Blackbaud's base role for students


def student_base_roles(r: Reader) -> str:
    """The base role(s) of the Student role (14 at every school we know of)."""
    ids = sorted({str(x["base_role_id"]) for x in r.values("/v1/roles")
                  if str(x.get("name") or "").strip().lower() == "student" and x.get("base_role_id")})
    return ",".join(ids) or str(STUDENT_BASE_ROLE)


def students(r: Reader) -> dict[int, dict]:
    """Every student in Blackbaud: {user id: {"host_id", "student_id",
    "email", "name"}}. Read from the extended user list: the plain one
    (/v1/users) leaves host and student IDs out. Needs only SKY API Data Sync."""
    return _people(r.users_extended(student_base_roles(r)))


def role_people(r: Reader, role_name: str) -> dict[int, dict]:
    """Everyone with a role of this name (Candidate, say), in the same shape as students(). Empty if the school
    has no role by that name."""
    base = sorted({str(x["base_role_id"]) for x in r.values("/v1/roles")
                   if str(x.get("name") or "").strip().lower() == role_name.strip().lower() and x.get("base_role_id")})
    return _people(r.users_extended(",".join(base))) if base else {}


def _people(users: list[dict]) -> dict[int, dict]:
    out = {}
    for u in users:
        first = u.get("preferred_name") or u.get("nick_name") or u.get("first_name") or ""
        info = u.get("student_info") if isinstance(u.get("student_info"), dict) else {}
        grad = str(u.get("grad_year") or u.get("graduation_year") or info.get("grad_year") or info.get("graduation_year") or "").strip()
        out[int(u["id"])] = {"host_id": str(u.get("host_id") or "").strip(),
                             "student_id": str(u.get("student_id") or "").strip(),
                             "email": str(u.get("email") or "").lower(),
                             "first_name": first, "last_name": u.get("last_name") or "",
                             "name": f"{first} {u.get('last_name') or ''}".strip(),
                             "grad_year": grad[:4] if grad[:4].isdigit() else ""}
    return out


def blocks(r: Reader, start: str, end: str) -> dict[int, str]:
    """Each section's block, from its meetings between two dates (at most 30
    days apart). Empty if Blackbaud won't say: the block is only a label."""
    out: dict[int, str] = {}
    try:
        for m in r.values("/v1/schedules/meetings", {"start_date": start, "end_date": end, "offering_types": "1"}):
            if m.get("section_id") and m.get("block_name"):
                out.setdefault(int(m["section_id"]), str(m["block_name"]))
    except BlackbaudError as e:
        current_app.logger.info("blackbaud: no blocks (%s)", e.message)
    return out


def _person_name(u: dict) -> str:
    first = u.get("preferred_name") or u.get("first_name") or ""
    return f"{first} {u.get('last_name') or ''}".strip()


def academic_rosters(r: Reader, label: str, level_ids: list[int]) -> list[dict]:
    """Every academic section of a year: its course, term, lead section,
    teachers and students (with when they joined or left)."""
    out = []
    for lv in level_ids or [None]:
        params = {"school_year": label}
        if lv is not None:
            params["school_level"] = lv
        for item in r.values("/v1/academics/rosters", params):
            sec = item.get("section") or {}
            off = sec.get("offering") or {}
            if sec.get("id") is None:
                continue
            teachers, studs = [], []
            for ru in item.get("roster") or []:
                u = ru.get("user") or {}
                if u.get("id") is None:
                    continue
                lead = ru.get("leader") or {}
                row = {"id": int(u["id"]), "email": str(u.get("email") or "").lower(), "name": _person_name(u),
                       "first_name": u.get("preferred_name") or u.get("first_name") or "",
                       "last_name": u.get("last_name") or "",
                       "enrolled": str(ru.get("enroll_date") or "")[:10], "left": str(ru.get("depart_date") or "")[:10]}
                (teachers if lead.get("is_leader") or lead.get("is_faculty") else studs).append(row)
            out.append({"id": int(sec["id"]), "lead": int(sec.get("lead_section_id") or sec["id"]),
                        "identifier": str(sec.get("identifier") or ""), "name": str(sec.get("name") or ""),
                        "course": str(off.get("name") or sec.get("name") or ""), "code": str(off.get("course_code") or ""),
                        "term": str((sec.get("duration") or {}).get("name") or ""),
                        "term_id": (sec.get("duration") or {}).get("id"),
                        "level": ((off.get("school_level") or {}).get("name") or ""),
                        "teachers": teachers, "students": studs})
    return out


def advisories(r: Reader, label: str, level_ids: list[int]) -> list[dict]:
    """Advisory sections: {"advisors": [{"id", "name", "email"}], "students": [...]}."""
    out = []
    for lv in level_ids or [None]:
        params = {"school_year": label}
        if lv is not None:
            params["school_level"] = lv
        for item in r.values("/v1/advisories/rosters", params):
            advisors, studs = [], []
            for ru in item.get("roster") or []:
                u = ru.get("user") or {}
                if u.get("id") is None or (ru.get("depart_date") and str(ru["depart_date"])[:10] < _today_iso()):
                    continue
                lead = ru.get("leader") or {}
                row = {"id": int(u["id"]), "email": str(u.get("email") or "").lower(), "name": _person_name(u)}
                (advisors if lead.get("is_leader") or lead.get("is_faculty") else studs).append(row)
            out.append({"name": str((item.get("section") or {}).get("name") or ""), "advisors": advisors,
                        "students": studs})
    return out


def excuse_types(r: Reader) -> list[dict]:
    out = []
    for t in r.values("/v1/types/excusedtypes"):
        if t.get("excuse_type_id") is None:
            continue
        out.append({"id": int(t["excuse_type_id"]), "name": str(t.get("excuse_description") or ""),
                    "category": str(t.get("category_description") or ""), "excused": bool(t.get("excused"))})
    return out


def _today_iso() -> str:
    return datetime.now(ZoneInfo(settings_store.school().timezone)).date().isoformat()


# --- Small API for the pages -------------------------------------------------------------------


def _need_launch():
    if not (session.get("user") and session.get("desk")) or session.get("student"):
        return jsonify({"error": "forbidden", "message": "Open Insights from Canvas first."}), 403
    from .desk import _csrf_ok

    if request.method != "GET" and not _csrf_ok():
        return jsonify({"error": "csrf", "message": "Reload the page and try again."}), 400
    return None


@bp.route("/api/blackbaud/link", methods=["POST"])
def link():
    """A 15-minute link that opens Blackbaud's sign-in in a new tab:
    "connect" (Insights admins: the school's reading connection) or "me"
    (anyone recording attendance: their own sign-in, for an hour)."""
    refused = _need_launch()
    if refused:
        return refused
    purpose = (request.get_json(silent=True) or {}).get("purpose")
    if purpose == "connect" and not settings_store.is_admin():
        return jsonify({"error": "forbidden", "message": "Only Insights admins connect Blackbaud."}), 403
    if purpose not in ("connect", "me"):
        return jsonify({"error": "bad", "message": "Connect what?"}), 400
    if not ready():
        return jsonify({"error": "not_set_up", "message": "This copy of Insights doesn't have Blackbaud's keys yet "
                        "(see docs/BLACKBAUD.md)."}), 409
    return jsonify({"url": start_link(purpose)})


@bp.route("/api/blackbaud/disconnect", methods=["POST"])
def disconnect_route():
    refused = _need_launch()
    if refused:
        return refused
    body = request.get_json(silent=True) or {}
    if body.get("me"):
        sign_out_me()
        return jsonify({"ok": True})
    if not settings_store.is_admin():
        return jsonify({"error": "forbidden", "message": "Only Insights admins disconnect Blackbaud."}), 403
    try:
        disconnect((session.get("user") or {}).get("name", ""))
    except StoreError:
        return jsonify({"error": "store", "message": "Couldn't save just now. Try again."}), 503
    return jsonify({"ok": True})


@bp.route("/api/blackbaud/advisees")
def advisees():
    """Advisory rosters as lines for the 4-year planner's advisee import
    (Settings → 4-year planner → Advisees), which then shows what matched
    before anything is saved. Nothing is saved here."""
    refused = _need_launch()
    if refused:
        return refused
    if not settings_store.can_edit("planner"):
        return jsonify({"error": "forbidden", "message": "Only the people who keep the planner can do this."}), 403
    try:
        r = reader()
        from .planner import _today, year_of
        from .rosters import config as rosters_config

        y = year_of(_today())
        label = year_label(r, f"{y}-{str(y + 1)[-2:]}")
        groups = advisories(r, label, rosters_config().get("levels") or [])
    except BlackbaudError as e:
        return jsonify({"error": "blackbaud", "message": e.message}), e.status if e.status < 500 else 502
    # Advisors by email where the planner knows it (people who've opened
    # Insights), otherwise by name, as the import matches them.
    from . import planner

    known = set()
    for p in planner._advisor_list():
        email = ((_store().get("people", str(p["id"])) or {}).get("email") or "").lower()
        if email:
            known.add(email)
    lines = []
    for g in groups:
        names = [a["email"] if a["email"] in known else a["name"] for a in g["advisors"]]
        if not names:
            continue
        for s in g["students"]:
            lines.append("\t".join([s["email"] or s["name"], ";".join(names)]))
    return jsonify({"text": "\n".join(lines), "groups": len(groups), "students": len(lines), "year": label})
