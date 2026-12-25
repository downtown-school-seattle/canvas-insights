"""People, roles and Google Groups, as Docket's rules (docket.py) see them.

Who someone is and which role they hold is decided in bridge.py, from their
Canvas sign-in; nothing here can sign anyone in.
"""

from __future__ import annotations

import json
import sys
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from urllib.parse import quote

GUEST = "guest"


@dataclass(frozen=True)
class User:
    """The signed-in person and the roles they hold in Docket."""

    email: str
    roles: frozenset[str] = field(default_factory=frozenset)

    def has_role(self, *names: str) -> bool:
        return bool(self.roles.intersection(names))

    @property
    def is_guest(self) -> bool:
        return GUEST in self.roles


def audit(actor: str, action: str, target: str = "", **details) -> dict:
    """A record of who changed what, as a structured line in Cloud Logging
    (jsonPayload.audit=true). Ids and setting names only, never free text."""
    entry = {"severity": "NOTICE", "audit": True, "app": "docket", "actor": actor, "action": action, "target": target,
             "time": datetime.now(timezone.utc).isoformat(timespec="seconds"),
             "message": f"docket: {actor} {action} {target}".strip()}
    if details:
        entry["details"] = details
    print(json.dumps(entry, default=str), file=sys.stdout, flush=True)
    return entry


# --- Google Groups: a team can be everyone in a group ------------------------------------

API = "https://cloudidentity.googleapis.com/v1"


class GroupLookupError(Exception):
    """The group couldn't be checked (not found, or no permission)."""


class NoGroups:
    def is_member(self, email: str, group: str) -> bool:
        return False

    def members(self, group: str) -> list[str]:
        return []


class StaticGroups:
    """Fixed memberships, for the demo and tests: {group: {emails}}."""

    def __init__(self, members: dict[str, set[str]]):
        self._members = {g.lower(): {e.lower() for e in es} for g, es in members.items()}

    def is_member(self, email: str, group: str) -> bool:
        return email.lower() in self._members.get(group.lower(), set())

    def members(self, group: str) -> list[str]:
        return sorted(self._members.get(group.lower(), set()))


class GoogleGroups:
    """A group's direct members, from the Cloud Identity API, remembered for ten
    minutes. The service account Insights runs as needs the "Groups Reader"
    admin role in Google Workspace; without it, teams made from a group are
    empty and people are added to teams in Docket instead."""

    def __init__(self, http, token, ttl: float = 600, clock=time.monotonic):
        self._http, self._token, self._ttl, self._clock = http, token, ttl, clock
        self._lists: dict[str, tuple[list[str] | None, float]] = {}
        self._lock = threading.Lock()

    def _get(self, path: str, params: dict) -> dict:
        try:
            r = self._http.get(API + path, params=params, timeout=10, headers={"Authorization": f"Bearer {self._token()}"})
        except Exception as e:  # noqa: BLE001 - no token, or the network
            raise GroupLookupError(f"Couldn't reach Google Groups: {e}") from e
        if r.status_code != 200:
            raise GroupLookupError(f"Google Groups answered HTTP {r.status_code}. Check the group's address, and that "
                                   "Insights' service account has the Groups Reader admin role.")
        return r.json()

    def _read(self, group: str) -> list[str]:
        name = self._get("/groups:lookup", {"groupKey.id": group})["name"]
        found, token = set(), None
        for _ in range(50):  # at most 10,000 members
            page = self._get(f"/{quote(name, safe='/')}/memberships",
                             {"pageSize": 200, **({"pageToken": token} if token else {})})
            for m in page.get("memberships", []):
                address = (m.get("preferredMemberKey") or {}).get("id", "").lower()
                if m.get("type", "USER") == "USER" and "@" in address:
                    found.add(address)
            token = page.get("nextPageToken")
            if not token:
                break
        return sorted(found)

    def members(self, group: str) -> list[str]:
        group = group.lower()
        now = self._clock()
        with self._lock:
            hit = self._lists.get(group)
            if hit and now - hit[1] < self._ttl:
                if hit[0] is None:
                    raise GroupLookupError(f"{group} couldn't be read a moment ago.")
                return list(hit[0])
        try:
            found = self._read(group)
        except GroupLookupError:
            with self._lock:  # a failure is remembered too, so a page doesn't ask Google again and again
                self._lists[group] = (None, now)
            raise
        with self._lock:
            self._lists[group] = (found, now)
        return list(found)

    def is_member(self, email: str, group: str) -> bool:
        return email.lower() in self.members(group)
