"""The school's student information system, whichever it is.

Insights reads the same few things from the school's records whether they're
in Blackbaud or Veracross: school years and terms, levels, students and staff,
class rosters, advisories, class meeting times, and what changed lately. Each
system has a provider here that answers in one shape; the rest of Insights
asks `sis.provider()` and doesn't need to know which system it's talking to.

An Insights admin chooses the system in Settings → What Insights does (Student
records). Some features need something only one system offers (Blackbaud's
advanced lists, writing attendance back): providers say what they support
with `supports(feature)`, and those features explain themselves when it's no.
"""

from __future__ import annotations

import re
from datetime import date

from flask import current_app

# What a provider can do beyond the basics (years, terms, levels, students, rosters).
FEATURES = {
    "advisories": "Advisors from the school's records",
    "meetings": "Class times",
    "staff": "Staff in the accounts check",
    "changes": "Noticing roster changes",
    "excuses": "Attendance excuse types",
    "attendance_write": "Recording planned absences in attendance",
    "lists": "Reading saved lists (academic records, official notes, class attendance)",
    "blocks": "Block names in Canvas section names",
    "incoming": "New students enrolled for next year, before their first day (accounts check)",
}


class SisError(Exception):
    """The school's records couldn't be read (not connected, refused, or down)."""

    def __init__(self, message: str, status: int = 502):
        super().__init__(message)
        self.message = message
        self.status = status


def choice() -> str:
    """"blackbaud" or "veracross", from Settings (Blackbaud until someone chooses)."""
    try:
        from . import settings_store as ss

        return getattr(ss.school(), "sis", "") or "blackbaud"
    except Exception:  # noqa: BLE001 - outside a request, or settings unreadable
        return "blackbaud"


def name() -> str:
    return {"blackbaud": "Blackbaud", "veracross": "Veracross"}.get(choice(), "Blackbaud")


def provider():
    """The provider for the school's system, ready to read with the school's connection."""
    if choice() == "veracross":
        from .veracross import VeracrossProvider

        return VeracrossProvider()
    return BlackbaudProvider()


def as_provider(x):
    """A provider, given a provider or (older callers, tests) a Blackbaud reader."""
    if x is None or hasattr(x, "academic_rosters"):
        return x
    return BlackbaudProvider(x)


def on() -> bool:
    """Is the chosen system set up and switched on?"""
    try:
        return provider().on()
    except Exception:  # noqa: BLE001 - never takes a page down
        return False


def connected() -> bool:
    try:
        return provider().connected()
    except Exception:  # noqa: BLE001
        return False


def supports(feature: str) -> bool:
    try:
        return feature in provider().features
    except Exception:  # noqa: BLE001
        return False


def year_label(year: str | None = None, today: date | None = None) -> str:
    """The system's label for an Insights school year ("2026-27"), the current one by default."""
    if not year:
        from .planner import year_of
        from .rosters import _today

        first = year_of(today or _today())
        year = f"{first}-{str(first + 1)[-2:]}"
    return provider().year_label(year)


# --- Blackbaud ------------------------------------------------------------------------------------


class BlackbaudProvider:
    """Blackbaud Education Management through SKY API (see blackbaud.py)."""

    key = "blackbaud"
    label = "Blackbaud"
    section_prefix = "bb-"
    setup_href = "/blackbaud/setup"
    features = {"advisories", "meetings", "staff", "changes", "excuses", "attendance_write", "lists", "blocks", "incoming"}

    def __init__(self, reader=None):
        self._r = reader

    @property
    def r(self):
        if self._r is None:
            from . import blackbaud as bb

            self._r = bb.reader()
        return self._r

    @property
    def calls(self) -> int:
        return getattr(self._r, "calls", 0) if self._r is not None else 0

    def on(self) -> bool:
        from . import blackbaud as bb

        return bb.on()

    def connected(self) -> bool:
        from . import blackbaud as bb

        return bb.on() and bb.connection() is not None

    def year_label(self, year: str) -> str:
        from . import blackbaud as bb

        return bb.year_label(self.r, year)

    def years(self) -> list[str]:
        return [str(y.get("school_year_label") or "") for y in self.r.values("/v1/years")]

    def levels(self) -> list[dict]:
        from . import blackbaud as bb

        return bb.levels(self.r)

    def terms(self, label: str) -> list[dict]:
        from . import blackbaud as bb

        return bb.terms(self.r, label)

    def students(self) -> dict[int, dict]:
        from . import blackbaud as bb

        return bb.students(self.r)

    def incoming(self, year: str, status: str) -> list[dict]:
        """Admissions candidates for a school year ("2027-28") whose status is `status` (say "Enrolled"):
        [{"id", "email", "first_name", "last_name", "name", "grade"}]. Only names, email and the entering
        grade are kept; the rest of the candidate record (504/IEP flags, family, decisions) is dropped here."""
        want = status.strip().lower()
        out = []
        for c in self.r.values("/v1/admissions/candidates", {"school_year": self.year_label(year)}):
            if str(c.get("current_status") or "").strip().lower() != want or not c.get("user_id"):
                continue
            first = c.get("preferred_name") or c.get("nickname") or c.get("first_name") or ""
            m = re.search(r"\d+", str(c.get("entering_grade") or ""))
            out.append({"id": str(c["user_id"]), "email": str(c.get("email") or "").strip().lower(),
                        "first_name": first, "last_name": c.get("last_name") or "",
                        "name": f"{first} {c.get('last_name') or ''}".strip(),
                        "grade": int(m.group()) if m and 1 <= int(m.group()) <= 12 else None})
        return out

    def staff(self, role_names: list[str]) -> list[dict]:
        wanted = {x.lower() for x in role_names}
        base = sorted({str(x["base_role_id"]) for x in self.r.values("/v1/roles")
                       if str(x.get("name") or "").strip().lower() in wanted and x.get("base_role_id")})
        out = []
        if base:
            for u in self.r.users_extended(",".join(base)):
                first = u.get("preferred_name") or u.get("first_name") or ""
                out.append({"id": str(u.get("id")), "email": str(u.get("email") or "").lower(),
                            "name": f"{first} {u.get('last_name') or ''}".strip()})
        return out

    def academic_rosters(self, label: str, levels: list) -> list[dict]:
        from . import blackbaud as bb

        return bb.academic_rosters(self.r, label, levels)

    def advisories(self, label: str, levels: list) -> list[dict]:
        from . import blackbaud as bb

        return bb.advisories(self.r, label, levels)

    def blocks(self, start: str, end: str) -> dict[int, str]:
        from . import blackbaud as bb

        return bb.blocks(self.r, start, end)

    def meetings(self, start: str, end: str) -> list[dict]:
        """Class meetings between two dates: {section, day, start, end, block, room}."""
        out = []
        for m in self.r.values("/v1/schedules/meetings", {"start_date": start, "end_date": end, "offering_types": "1"}):
            sid, day = m.get("section_id"), str(m.get("meeting_date") or "")[:10]
            if sid and day:
                out.append({"section": int(sid), "day": day, "start": m.get("start_time"), "end": m.get("end_time"),
                            "block": str(m.get("block_name") or ""), "room": str(m.get("room_name") or "")})
        return out

    def excuse_types(self) -> list[dict]:
        from . import blackbaud as bb

        return bb.excuse_types(self.r)

    def changed_since(self, label: str, since: str, levels: list) -> int:
        """How many class rosters changed since a time (for the roster watch)."""
        changed = 0
        for lv in levels or [None]:
            params = {"school_year": label, "last_modified": since}
            if lv is not None:
                params["school_level"] = lv
            changed += len(self.r.values("/v1/academics/rosters", params))
        return changed

    def forget_cache(self) -> None:
        from . import blackbaud as bb

        bb.forget_cache()


def forget_cache() -> None:
    try:
        provider().forget_cache()
    except Exception:  # noqa: BLE001
        pass


def logger():
    return current_app.logger
