"""Google Cloud and Google Calendar, over plain HTTPS.

On Cloud Run, Insights runs as a service account and gets its access tokens
from the metadata server, so no key files exist anywhere.

Calendar invites need one more step: a service account can't invite people
to events on its own. Insights acts as one Google Workspace account (the
"calendar organizer", e.g. forms@school.org, which owns or can edit the
accommodations calendar) through domain-wide delegation. A Workspace super
admin allows that once, for the Calendar scope only. The token for it is
signed by Google's IAM service rather than a downloaded key.
"""

from __future__ import annotations

import json
import threading
import time
from urllib.parse import quote

METADATA = "http://metadata.google.internal/computeMetadata/v1"
TOKEN_URL = "https://oauth2.googleapis.com/token"
IAM_SIGN = "https://iamcredentials.googleapis.com/v1/projects/-/serviceAccounts/{sa}:signJwt"
CALENDAR = "https://www.googleapis.com/calendar/v3"
CALENDAR_SCOPE = "https://www.googleapis.com/auth/calendar.events"


class GoogleError(RuntimeError):
    pass


class GoogleAuth:
    """Access tokens for the service account Insights runs as."""

    def __init__(self, http):
        self.http = http
        self._lock = threading.Lock()
        self._tokens: dict[str, tuple[str, float]] = {}
        self._email = ""
        self._project = ""

    def _metadata(self, path: str) -> str:
        resp = self.http.get(f"{METADATA}/{path}", headers={"Metadata-Flavor": "Google"}, timeout=5)
        if resp.status_code != 200:
            raise GoogleError(f"Couldn't read {path} from the metadata server (HTTP {resp.status_code}). "
                              "Is Insights running on Google Cloud?")
        return resp.text

    def project_id(self) -> str:
        if not self._project:
            self._project = self._metadata("project/project-id").strip()
        return self._project

    def region(self) -> str:
        """The region Insights runs in ("projects/123/regions/us-west1" -> "us-west1")."""
        return self._metadata("instance/region").strip().rsplit("/", 1)[-1]

    def email(self) -> str:
        if not self._email:
            self._email = self._metadata("instance/service-accounts/default/email").strip()
        return self._email

    def token(self) -> str:
        with self._lock:
            cached = self._tokens.get("")
            if cached and cached[1] > time.time() + 60:
                return cached[0]
            data = json.loads(self._metadata("instance/service-accounts/default/token"))
            self._tokens[""] = (data["access_token"], time.time() + int(data.get("expires_in", 3000)))
            return data["access_token"]

    def delegated_token(self, subject: str, scope: str) -> str:
        """A token for acting as ``subject`` (a Workspace user), with only
        ``scope``. Needs domain-wide delegation for this service account."""
        key = f"{subject} {scope}"
        with self._lock:
            cached = self._tokens.get(key)
            if cached and cached[1] > time.time() + 60:
                return cached[0]
        sa = self.email()
        now = int(time.time())
        claims = {"iss": sa, "sub": subject, "scope": scope, "aud": TOKEN_URL, "iat": now, "exp": now + 3600}
        resp = self.http.post(
            IAM_SIGN.format(sa=quote(sa)),
            json={"payload": json.dumps(claims)},
            headers={"Authorization": f"Bearer {self.token()}"},
            timeout=10,
        )
        if resp.status_code != 200:
            raise GoogleError("Couldn't sign the calendar sign-in (IAM signJwt returned "
                              f"HTTP {resp.status_code}). The service account needs the "
                              "Service Account Token Creator role on itself.")
        resp = self.http.post(
            TOKEN_URL,
            data={"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer", "assertion": resp.json()["signedJwt"]},
            timeout=10,
        )
        if resp.status_code != 200:
            raise GoogleError(f"Google refused to let {sa} act as {subject} with {scope} "
                              f"(HTTP {resp.status_code}: {resp.text[:200]}). In the Google Admin console, "
                              "domain-wide delegation needs this account's client ID (gcloud iam "
                              "service-accounts describe it, uniqueId) with exactly that scope.")
        data = resp.json()
        with self._lock:
            self._tokens[key] = (data["access_token"], time.time() + int(data.get("expires_in", 3000)))
        return data["access_token"]


class GoogleCalendar:
    """Creates, changes and cancels events on one shared calendar."""

    def __init__(self, http, auth: GoogleAuth, calendar_id: str, organizer: str):
        self.http = http
        self.auth = auth
        self.calendar_id = calendar_id
        self.organizer = organizer

    def _call(self, method: str, path: str, **kw):
        token = self.auth.delegated_token(self.organizer, CALENDAR_SCOPE)
        url = f"{CALENDAR}/calendars/{quote(self.calendar_id)}/events{path}"
        resp = self.http.request(method, url, headers={"Authorization": f"Bearer {token}"}, timeout=15, **kw)
        if resp.status_code == 410 or (method == "DELETE" and resp.status_code == 404):
            return {}  # already gone
        if resp.status_code >= 400:
            raise GoogleError(f"Google Calendar returned HTTP {resp.status_code}: {resp.text[:200]}")
        return resp.json() if resp.content else {}

    def create(self, event: dict) -> str:
        return self._call("POST", "?sendUpdates=all", json=event)["id"]

    def update(self, event_id: str, changes: dict) -> None:
        self._call("PATCH", f"/{quote(event_id)}?sendUpdates=all", json=changes)

    def cancel(self, event_id: str) -> None:
        self._call("DELETE", f"/{quote(event_id)}?sendUpdates=all")


class NoCalendar:
    """Calendar invites are turned off (no calendar configured)."""

    enabled = False

    def create(self, event: dict) -> str:
        return ""

    def update(self, event_id: str, changes: dict) -> None:
        pass

    def cancel(self, event_id: str) -> None:
        pass


def make_calendar(settings, http):
    if not (settings.calendar_id and settings.calendar_organizer):
        return NoCalendar()
    cal = GoogleCalendar(http, GoogleAuth(http), settings.calendar_id, settings.calendar_organizer)
    cal.enabled = True
    return cal
