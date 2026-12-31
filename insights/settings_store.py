"""School settings that people can change from inside Insights.

The settings file (school.toml, see config.py) gives the starting values.
Canvas admins, and people they name for an area, can change the day-to-day
ones on the Settings page: they're kept as overrides in the same Firestore
database as requests, with a log of who changed what. Anything about the
deployment itself (Canvas address, keys, calendar, the menu label Canvas
shows) stays in the deployment settings.

Every part of Insights reads the school settings through ``school()``, which
applies the overrides. They're cached for a few seconds per server instance,
so a change shows up everywhere within half a minute.
"""

from __future__ import annotations

import dataclasses
import json
import re
import threading
import time
from datetime import date, datetime, timezone

from flask import current_app, g, session

from .config import SchoolSettings

COLLECTION = "app_settings"
DOC = "school"
CACHE_SECONDS = 20
HISTORY_KEEP = 200

AREAS = {
    # Who runs Insights. Its "editors" are the admins themselves.
    "admins": "Insights admins",
    "requests": "Requests",
    "support": "Student support and course views",
    "curriculum": "Scope & sequence",
    "planner": "4-year planner",
    "evals": "Course evaluations",
    "recovery": "Work recovery",
    "counseling": "College counseling",
    "eap": "Academic support",
    "scheduler": "Scheduler",
    "rosters": "Courses & rosters",
    "disclosures": "AI use disclosures",
    "expected": "What's expected",
}
# The parts of Insights an admin can switch off for the whole school.
FEATURES = {
    "absences": "Planned absences",
    "bookings": "Test accommodation bookings",
    "support": "Student support",
    "curriculum": "Scope & sequence",
    "planner": "4-year planner",
    "evals": "Course evaluations",
    "recovery": "Work recovery",
    "counseling": "College counseling",
    "eap": "Academic support (EAP)",
    "scheduler": "Scheduler (next year's master schedule)",
    "blackbaud": "Blackbaud (courses, rosters and attendance)",
    "disclosures": "AI use disclosures on assignments",
    "calendar_feed": "Calendar links (each person's Insights dates in Google Calendar)",
}
# People lists that aren't settings areas: who they are is still chosen on
# the Settings page, by admins. "advisors" can read every student's 4-year
# plan and approve plans.
PEOPLE_LISTS = {"advisors": "Advisors",
                "absence_viewers": "Can see every planned absence",
                "booking_viewers": "Can see every accommodation booking",
                "change_processors": "Processes schedule changes (makes them in Blackbaud)",
                "transitions": "Arrivals and exits (students joining or leaving mid-year)",
                "canvas_tools": "Canvas tools (earlier courses for teachers, Canvas check-up)",
                "attendance": "Attendance alerts (every student's class attendance)",
                "admits": "New students from Ravenna (Blackbaud import files for admitted students)",
                "advisory": "Advisory planning (next year's advisor pairings)",
                "signatures": "Email signatures (templates, campaigns and images)",
                "class_calendars": "Class calendars (everyone's classes in Google Calendar)",
                "signin": "Sign-in (who is and isn't signing in; told about students not signing in regularly)"}
# Which Settings area each people list is shown and logged with.
LIST_AREA = {"advisors": "planner", "absence_viewers": "requests", "booking_viewers": "requests",
             "change_processors": "requests", "transitions": "admins", "canvas_tools": "admins",
             "attendance": "admins", "admits": "admins", "advisory": "admins", "signatures": "admins", "class_calendars": "admins", "signin": "admins"}

_lock = threading.Lock()


def _cache() -> dict:
    # One per app, so tests (and several apps in one process) don't share it.
    return current_app.extensions.setdefault("settings_cache", {"at": 0.0, "doc": None})


class Invalid(ValueError):
    pass


# --- Reading ---------------------------------------------------------------------


def _raw() -> dict:
    """The stored document (overrides, editors, history), cached briefly."""
    cache = _cache()
    with _lock:
        if cache["doc"] is not None and time.time() - cache["at"] < CACHE_SECONDS:
            return cache["doc"]
    try:
        doc = current_app.extensions["request_store"].get(COLLECTION, DOC) or {}
    except Exception as e:  # noqa: BLE001 - settings must never take a page down
        current_app.logger.error("couldn't read settings, using the file's: %s", e)
        doc = {}
    with _lock:
        cache.update(at=time.time(), doc=doc)
    return doc


def forget() -> None:
    with _lock:
        _cache().update(at=0.0, doc=None)


def base() -> SchoolSettings:
    return current_app.config["SETTINGS"].school


def apply(school: SchoolSettings, overrides: dict) -> SchoolSettings:
    """The settings file's values with the stored overrides on top. An
    override that no longer parses is skipped (and logged), never fatal."""
    changes = {}
    for name, value in (overrides or {}).items():
        field = FIELDS.get(name)
        if not field:
            continue
        try:
            changes[name] = field.to_setting(value)
        except (Invalid, TypeError, ValueError, KeyError, AttributeError) as e:
            try:
                current_app.logger.warning("ignoring stored setting %s: %s", name, e)
            except RuntimeError:
                pass
    return dataclasses.replace(school, **changes)


def school() -> SchoolSettings:
    """The school settings in effect, once per request."""
    try:
        cached = g.get("_school_settings")
    except RuntimeError:  # outside a request
        return apply(base(), _raw().get("overrides") or {})
    if cached is None:
        cached = apply(base(), _raw().get("overrides") or {})
        g._school_settings = cached
    return cached


def editors(area: str) -> list[dict]:
    """The people (Canvas user id and name) who can change an area. Matched
    on the Canvas user id from the launch, which people can't change
    themselves, never on an email address."""
    out = []
    for p in (_raw().get("editors") or {}).get(area) or []:
        if isinstance(p, dict) and str(p.get("id", "")).isdigit():
            out.append({"id": int(p["id"]), "name": str(p.get("name") or "")})
    return out


def editor_ids(area: str) -> set[int]:
    return {p["id"] for p in editors(area)}


def canvas_admin() -> bool:
    """Launched with any Canvas admin role (custom ones included)."""
    return bool((session.get("desk") or {}).get("admin"))


def owner_ids() -> set[int]:
    """Admins set when Insights was deployed (INSIGHTS_ADMINS): they can't
    be removed from the Settings page, so someone can always get back in."""
    return set(current_app.config["SETTINGS"].insights_admins)


def admin_ids() -> set[int]:
    return owner_ids() | editor_ids("admins")


def is_admin() -> bool:
    """An Insights admin: named on the Settings page or in INSIGHTS_ADMINS.
    Until anyone is named, every Canvas admin counts (any admin role).
    Checked on every request, so a change applies on the person's next click."""
    if not session.get("user"):
        return False
    ids = admin_ids()
    if ids:
        return my_id() > 0 and my_id() in ids
    return canvas_admin()


def my_id() -> int:
    uid = str((session.get("user") or {}).get("canvas_user_id") or "")
    return int(uid) if uid.isdigit() else 0


def can_edit(area: str) -> bool:
    if not session.get("user"):
        return False
    return is_admin() or (my_id() > 0 and my_id() in editor_ids(area))


def is_reviewer() -> bool:
    """Course evaluation reviewers: only the people named, never Canvas
    admins just for being admins (responses are confidential)."""
    return bool(session.get("user")) and my_id() > 0 and my_id() in editor_ids("evals")


def my_areas() -> list[str]:
    return [a for a in AREAS if can_edit(a) and (a not in FEATURES or feature_on(a)) and _area_in_use(a)]


def _area_in_use(area: str) -> bool:
    # Courses & rosters only once Blackbaud is set up (and switched on).
    if area == "rosters":
        return current_app.config["SETTINGS"].blackbaud_ready and feature_on("blackbaud")
    return True


def feature_on(name: str) -> bool:
    """Whether a part of Insights is switched on for the school."""
    try:
        return name not in school().features_off
    except RuntimeError:  # outside a request
        return True


def _features(v):
    if not isinstance(v, list):
        raise Invalid("should be a list")
    return sorted({str(x) for x in v if str(x) in FEATURES})


# --- What can be changed, and how each is checked ------------------------------


def _ids(v):
    if not isinstance(v, list):
        raise Invalid("should be a list of courses")
    try:
        return sorted({int(x) for x in v})
    except (TypeError, ValueError):
        raise Invalid("should be a list of courses")


def _parts(v):
    if not isinstance(v, list):
        raise Invalid("should be a list")
    known = ("questionnaires", "lists", "letters", "notes")
    return [p for p in known if p in {str(x) for x in v}]


def _grades(v):
    if not isinstance(v, list):
        raise Invalid("should be a list of grades")
    try:
        out = sorted({int(g) for g in v})
    except (TypeError, ValueError):
        raise Invalid("should be grades from 6 to 12")
    if any(not 6 <= g <= 12 for g in out):
        raise Invalid("should be grades from 6 to 12")
    return out


def _int(lo, hi):
    def check(v):
        try:
            n = int(v)
        except (TypeError, ValueError):
            raise Invalid("should be a whole number")
        if not lo <= n <= hi:
            raise Invalid(f"should be between {lo} and {hi}")
        return n
    return check


def _choice(*options):
    def check(v):
        if v not in options:
            raise Invalid("should be one of " + ", ".join(options))
        return v
    return check


def _canvas_link(v):
    from .share import parse_canvas_link

    v = _text(v, 500).strip()
    if v and not parse_canvas_link(v):
        raise Invalid("should be the address Canvas shows when Insights is open from its left-hand menu, "
                      "with /accounts/…/external_tools/… in it")
    return v


def _timezone(v):
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

    v = _text(v, 60).strip()
    try:
        ZoneInfo(v)
    except (ZoneInfoNotFoundError, ValueError):
        raise Invalid("should be a time zone like America/Los_Angeles")
    return v


def _required_text(limit):
    def check(v):
        v = _text(v, limit).strip()
        if not v:
            raise Invalid("can't be empty")
        return v
    return check


def _bool(v):
    if isinstance(v, bool):
        return v
    if v in (0, 1, "true", "false"):
        return v in (1, "true")
    raise Invalid("should be on or off")


def _num(lo, hi):
    def check(v):
        try:
            n = float(v)
        except (TypeError, ValueError):
            raise Invalid("should be a number")
        if not lo <= n <= hi:
            raise Invalid(f"should be between {lo:g} and {hi:g}")
        return n
    return check


def _text(v, limit=200) -> str:
    return str(v or "").strip()[:limit]


def _ai_form_shown(v: str) -> dict:
    """The wording in effect, for the Settings page: saved over the defaults."""
    from .disclosures import FORM_TEXT

    saved = json.loads(v) if v else {}
    return {k: saved.get(k) or default for k, (default, _) in FORM_TEXT.items()}


def _ai_form(v) -> dict:
    """The AI use disclosure form's wording (disclosures.FORM_TEXT); blank
    keeps the school's default."""
    from .disclosures import FORM_TEXT

    if not isinstance(v, dict):
        raise Invalid("should be the form's wording")
    out = {}
    for key, (_, limit) in FORM_TEXT.items():
        text = _text(v.get(key), limit)
        if text:
            out[key] = text
    return out


def _names(v, limit=40) -> list[str]:
    if not isinstance(v, list):
        raise Invalid("should be a list")
    out = []
    for item in v or []:
        t = _text(item)
        if t and t not in out:
            out.append(t)
    if len(out) > limit:
        raise Invalid(f"can have up to {limit} entries")
    return out


# A repeated group that itself repeats or has alternatives, like (a+)+,
# (\w*)* or (a|ab)+, can take exponentially long on some text; so can a
# backreference. Such patterns
# are refused rather than allowed to freeze pages that read titles.
_NESTED = re.compile(r"\((?:[^()\\]|\\.)*[+*}|](?:[^()\\]|\\.)*\)\s*(?:[+*]|\{\d)")
_BACKREF = re.compile(r"\\[1-9]|\(\?P=")
MAX_PATTERN = 200


def safe_regex(p: str):
    if len(p) > MAX_PATTERN:
        raise Invalid(f"is too long (keep it under {MAX_PATTERN} characters)")
    if _NESTED.search(p) or _BACKREF.search(p):
        raise Invalid("repeats a group that already repeats, which can freeze Insights; simplify it")
    try:
        return re.compile(p, re.I)
    except re.error as e:
        raise Invalid(f"isn't a valid pattern ({e})")


def _pattern(groups: int | None = None, allow_empty: bool = True):
    def check(v):
        p = _text(v, 300)
        if not p:
            if allow_empty:
                return ""
            raise Invalid("can't be empty")
        rx = safe_regex(p)
        if groups is not None and rx.groups != groups:
            raise Invalid("needs exactly one part in brackets, the label to show")
        return p
    return check


MARK_KINDS = ("break", "exams", "event")


def _marks(v):
    """Dates on the year ribbon: [{name, kind, start, end}], start on or before end."""
    if not isinstance(v, list):
        raise Invalid("should be a list of dates")
    out = []
    for row in v[:60]:
        if not isinstance(row, dict):
            raise Invalid("should be a list of dates")
        name = _text(row.get("name"), 80)
        kind = row.get("kind") if row.get("kind") in MARK_KINDS else "event"
        start, end = _text(row.get("start"), 10), _text(row.get("end") or row.get("start"), 10)
        if not name and not start:
            continue
        try:
            a, b = date.fromisoformat(start), date.fromisoformat(end)
        except ValueError:
            raise Invalid(f"“{name or 'A date'}” needs a start date")
        if b < a:
            raise Invalid(f"“{name}” ends before it starts")
        out.append({"name": name or "Marked", "kind": kind, "start": a.isoformat(), "end": b.isoformat()})
    return sorted(out, key=lambda r: r["start"])


def _times(v):
    if not isinstance(v, list):
        raise Invalid("should be a list of times")
    out, seen = [], set()
    for row in v:
        if not isinstance(row, dict):
            raise Invalid("should be a list of times")
        t = _text((row or {}).get("time"), 5)
        if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", t):
            raise Invalid(f"“{t}” isn't a time like 08:25")
        if t in seen:
            continue
        seen.add(t)
        out.append({"time": t, "label": _text((row or {}).get("label"), 80) or t})
    if not out:
        raise Invalid("needs at least one start time")
    return sorted(out, key=lambda r: r["time"])


def _blocks(v):
    if not isinstance(v, dict):
        raise Invalid("should list sittings for each accommodation")
    out = {}
    for name, mins in (v or {}).items():
        name = _text(name)
        if not name:
            continue
        mins = [_int(10, 300)(m) for m in (mins or [])]
        if len(mins) not in (1, 2):
            raise Invalid(f"“{name}” should be one longer sitting or two sittings")
        out[name] = mins
    return out


def _tag_map(v):
    """Differentiation tags that count as accommodations: [{key, label, as}]."""
    if not isinstance(v, list):
        raise Invalid("should be a list of tags")
    out, seen = [], set()
    for row in v:
        if not isinstance(row, dict):
            raise Invalid("should be a list of tags")
        key, label, acc = _text(row.get("key"), 300).lower(), _text(row.get("label"), 300), _text(row.get("as"))
        if not key or key in seen:
            continue
        if not acc:
            raise Invalid(f"say which accommodation “{label or key}” counts as")
        seen.add(key)
        out.append({"key": key, "label": label or key, "as": acc})
    if len(out) > 60:
        raise Invalid("can have up to 60 tags")
    return out


def _notes(v):
    if not isinstance(v, dict):
        raise Invalid("should be a note for each accommodation")
    return {_text(k): _text(t, 600) for k, t in (v or {}).items() if _text(k) and _text(t, 600)}


def _departments(v):
    if not isinstance(v, list):
        raise Invalid("should be a list of departments")
    out, seen = [], set()
    for row in v:
        if not isinstance(row, dict):
            raise Invalid("should be a list of departments")
        name = _text((row or {}).get("name"), 80)
        if not name or name.lower() in seen:
            continue
        seen.add(name.lower())
        out.append({"name": name, "pattern": _pattern(allow_empty=False)((row or {}).get("pattern"))})
    return out


def _words(v):
    """The school's instruction words: a word, its other forms and what it means."""
    if not isinstance(v, list):
        raise Invalid("should be a list of words")
    out, seen = [], set()
    for row in v[:80]:
        if not isinstance(row, dict):
            raise Invalid("should be a list of words")
        word = _text(row.get("word"), 40)
        if not word or word.lower() in seen:
            continue
        seen.add(word.lower())
        also = row.get("also") or []
        if isinstance(also, str):
            also = also.split(",")
        forms = []
        for a in also[:12]:
            a = " ".join(str(a).split())[:40]
            if a and a.lower() != word.lower() and a.lower() not in (f.lower() for f in forms):
                forms.append(a)
        meaning = _text(row.get("meaning"), 300)
        if not meaning:
            raise Invalid(f"say what “{word}” means")
        out.append({"word": word, "also": forms, "meaning": meaning})
    return out


def _phrases(v):
    if isinstance(v, str):
        v = v.split(",")
    if not isinstance(v, list):
        raise Invalid("should be a list of words")
    out = []
    for x in v[:60]:
        x = " ".join(str(x).lower().split())[:40]
        if x and x not in out:
            out.append(x)
    return out


def _tag_keys(v):
    if not isinstance(v, list):
        raise Invalid("should be a list of tags")
    return sorted({" ".join(str(x).split())[:300] for x in v[:40] if str(x).strip()})


def _brand_color(v):
    from .branding import check_color

    return check_color(v)


def _accent_color(v):
    from .branding import check_accent

    return check_accent(v)


def _logo_link(v):
    from .branding import check_link

    return check_link(v)


@dataclasses.dataclass(frozen=True)
class Field:
    area: str
    label: str
    check: object                    # stored value -> cleaned stored value (raises Invalid)
    to_setting: object = None        # cleaned stored value -> SchoolSettings value
    from_setting: object = None      # SchoolSettings value -> stored shape, for the page

    def __post_init__(self):
        if self.to_setting is None:
            object.__setattr__(self, "to_setting", lambda v: self.check(v))
        if self.from_setting is None:
            object.__setattr__(self, "from_setting", lambda v: v)


FIELDS: dict[str, Field] = {
    # Requests
    "accommodations": Field("requests", "Accommodations", lambda v: _names(v),
                            lambda v: tuple(_names(v)), list),
    "accommodation_notes": Field("requests", "Notes shown to students", _notes,
                                 lambda v: tuple(_notes(v).items()), dict),
    "test_blocks": Field("requests", "Extended-time sittings", _blocks,
                         lambda v: tuple((k, tuple(m)) for k, m in _blocks(v).items()),
                         lambda v: {k: list(m) for k, m in v}),
    "accommodation_tags": Field("requests", "Accommodations from differentiation tags", _tag_map,
                                lambda v: tuple((r["key"], r["label"], r["as"]) for r in _tag_map(v)),
                                lambda v: [{"key": k, "label": label, "as": a} for k, label, a in v]),
    "test_start_times": Field("requests", "Test start times", _times,
                              lambda v: tuple((r["time"], r["label"]) for r in _times(v)),
                              lambda v: [{"time": t, "label": label} for t, label in v]),
    "test_minutes": Field("requests", "Standard test length", _int(10, 300)),
    "min_gap_minutes": Field("requests", "Gap between two sittings", _int(0, 240)),
    "booking_notice_hours": Field("requests", "Notice needed to book", _int(0, 336)),
    "absence_reasons": Field("requests", "Absence reasons", lambda v: _names(v, 30),
                             lambda v: tuple(_names(v, 30)), list),
    "absence_lookahead_days": Field("requests", "Days of work shown after an absence", _int(0, 30)),
    "requests_keep_days": Field("requests", "How long requests are kept", _int(0, 3650)),
    # Student support and course views
    "low_grade_threshold": Field("support", "Low grade", _num(0, 100)),
    "low_summative_threshold": Field("support", "Low summative average", _num(0, 100)),
    "missing_flag_threshold": Field("support", "Missing work", _int(1, 50)),
    "recent_window_days": Field("support", "Recent window", _int(3, 90)),
    "late_threshold": Field("support", "Late work", _int(1, 50)),
    "decline_points": Field("support", "Drop in recent scores", _num(1, 100)),
    "decline_window": Field("support", "Recent scores compared", _int(2, 20)),
    "summative_pattern": Field("support", "How summatives are marked", _pattern()),
    "formative_pattern": Field("support", "How formatives are marked", _pattern()),
    "section_label_pattern": Field("support", "Block labels from sections", _pattern(groups=1)),
    "diff_tags_active_only": Field("support", "Tags only needed in active courses", _bool),
    "diff_tags_skip_pattern": Field("support", "Courses that never need tags", _pattern()),
    "features_off": Field("admins", "Switched off", _features, lambda v: tuple(_features(v)), list),
    "teacher_reminders": Field("admins", "Daily summary email to teachers", _bool),
    "new_look": Field("admins", "The new look", _bool),
    "docket_on": Field("admins", "Docket", _bool),
    "docket_in_menu": Field("admins", "Docket in Insights' menu", _bool),
    "sis": Field("admins", "Student records", _choice("blackbaud", "veracross")),
    "year_marks": Field("admins", "Dates on the year ribbon", _marks,
                        lambda v: tuple((r["name"], r["kind"], r["start"], r["end"]) for r in _marks(v)),
                        lambda v: [{"name": n, "kind": k, "start": s, "end": e} for n, k, s, e in v]),
    "student_messages": Field("admins", "Messages and calendar invites to students", _bool),
    "first_notice": Field("admins", "First messages to teachers", _choice("now", "digest")),
    "canvas_link": Field("admins", "Insights' link in Canvas", lambda v: _canvas_link(v)),
    "name": Field("admins", "School name", _required_text(120)),
    "timezone": Field("admins", "Time zone", _timezone),
    "menu_label": Field("admins", "What Insights is called", _required_text(40)),
    "year_start_month": Field("admins", "School year starts in", _int(1, 12)),
    "brand_color": Field("admins", "School color", lambda v: _brand_color(v)),
    "accent_color": Field("admins", "Second color", lambda v: _accent_color(v)),
    "logo_source": Field("admins", "Logo", _choice("", "upload", "link")),
    "logo_link": Field("admins", "Logo's web address", lambda v: _logo_link(v)),
    "counseling_parts": Field("counseling", "Parts in use", lambda v: _parts(v), lambda v: tuple(_parts(v)), list),
    "counseling_feedback": Field("counseling", "Notes for the Insights admins", lambda v: _text(v, 4000)),
    "counseling_grades": Field("counseling", "Grades that see College counseling", lambda v: _grades(v),
                               lambda v: tuple(_grades(v)), list),
    "ai_form": Field("disclosures", "The form", lambda v: _ai_form(v), lambda v: json.dumps(_ai_form(v), sort_keys=True),
                     lambda v: _ai_form_shown(v)),
    "ai_reminders": Field("disclosures", "Remind students the next morning", _bool),
    "expected_teachers": Field("expected", "Teachers' tools", _bool),
    "expected_students": Field("expected", "What students see", _bool),
    "expected_words": Field("expected", "Instruction words", _words,
                            lambda v: tuple((r["word"], tuple(r["also"]), r["meaning"]) for r in _words(v)),
                            lambda v: [{"word": w, "also": list(a), "meaning": m} for w, a, m in v]),
    "expected_checks": Field("expected", "Words that get a second look", _phrases, lambda v: tuple(_phrases(v)), list),
    "expected_tags": Field("expected", "Tags that mean clear, explicit directions", _tag_keys,
                           lambda v: tuple(_tag_keys(v)), list),
    "eap_low_cutoff": Field("eap", "C- or lower means below", _num(0, 100)),
    "eap_teachers_see": Field("eap", "Teachers see their students' plans", _bool),
    "advisors_see_all": Field("planner", "Advisors see every student", _bool),
    "planner_goa": Field("planner", "Global Online Academy courses", _bool),
    "not_current_courses": Field("planner", "Courses that don't make a student current", lambda v: _ids(v),
                                 lambda v: tuple(_ids(v)), list),
    "test_time_note": Field("requests", "Note under the start times", lambda v: _text(v, 300)),
    # Scope & sequence
    "departments": Field("curriculum", "Departments from course codes", _departments,
                         lambda v: tuple((r["name"], r["pattern"]) for r in _departments(v)),
                         lambda v: [{"name": n, "pattern": p} for n, p in v]),
}


def values(area: str) -> dict:
    """The current value of every field in an area, in the shape the page edits."""
    current = school()
    defaults = base()
    overridden = set((_raw().get("overrides") or {}))
    out = {}
    for name, f in FIELDS.items():
        if f.area != area:
            continue
        out[name] = {"label": f.label, "value": f.from_setting(getattr(current, name)),
                     "default": f.from_setting(getattr(defaults, name)), "changed": name in overridden}
    return out


def _check_requests(new: dict, current: SchoolSettings) -> None:
    accs = new.get("accommodations", list(current.accommodations))
    if not accs:
        raise Invalid("Accommodations: keep at least one.")
    # Notes and sittings only for accommodations still on the list.
    if "accommodation_notes" in new:
        new["accommodation_notes"] = {k: v for k, v in new["accommodation_notes"].items() if k in accs}
    if "test_blocks" in new:
        new["test_blocks"] = {k: v for k, v in new["test_blocks"].items() if k in accs}
    # Each chosen tag must count as an accommodation that's on the list.
    tagmap = new.get("accommodation_tags", [{"key": k, "label": label, "as": a} for k, label, a in current.accommodation_tags])
    lost = [t["label"] for t in tagmap if t["as"] not in accs]
    if lost:
        raise Invalid("Accommodations from differentiation tags: " + ", ".join(f"“{x}”" for x in lost)
                      + " counts as an accommodation that isn't on the list any more.")
    if "absence_reasons" in new and not new["absence_reasons"]:
        raise Invalid("Absence reasons: keep at least one.")


def save(area: str, changes: dict, who: str) -> list[str]:
    """Check and store changes to one area. A value equal to the settings
    file's goes back to following the file. Returns the changed labels."""
    if area not in AREAS:
        raise Invalid("Unknown area.")
    cleaned, errors = {}, []
    for name, value in (changes or {}).items():
        f = FIELDS.get(name)
        if not f or f.area != area:
            continue
        try:
            cleaned[name] = f.check(value)
        except Invalid as e:
            errors.append(f"{f.label}: {e}")
    if errors:
        raise Invalid(" ".join(errors))
    if area == "requests":
        _check_requests(cleaned, school())
    defaults = base()
    store = current_app.extensions["request_store"]
    now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    labels = []

    def change(doc):
        labels.clear()  # the store may run this again if someone else saved first
        overrides = dict(doc.get("overrides") or {})
        for name, value in cleaned.items():
            f = FIELDS[name]
            before = overrides.get(name, f.from_setting(getattr(defaults, name)))
            if f.from_setting(f.to_setting(value)) == f.from_setting(getattr(defaults, name)):
                overrides.pop(name, None)
            else:
                overrides[name] = value
            if before != value:
                labels.append(f.label)
        doc["overrides"] = overrides
        if labels:
            history = list(doc.get("history") or [])
            history.append({"at": now, "by": who, "area": area, "what": ", ".join(labels)})
            doc["history"] = history[-HISTORY_KEEP:]
        return doc

    if store.get(COLLECTION, DOC) is None:
        store.put(COLLECTION, DOC, {})
    store.update(COLLECTION, DOC, change)
    forget()
    return labels


# --- Choices that only the deployment holds -----------------------------------------
# SCHOOL_PROFILE / SCHOOL_SETTINGS in deploy/env.yaml (or a profile file) can
# set choices the Settings page also edits. Kept only there, a redeploy
# without them quietly loses them, so an admin can copy them into Insights.


def deployment_choices() -> list[dict]:
    """Settings whose value comes from the deployment, not the Settings page
    or Insights' defaults: {name, label, area}."""
    from .config import SchoolSettings

    defaults, b = SchoolSettings(), base()
    overrides = _raw().get("overrides") or {}
    out = []
    for name, f in FIELDS.items():
        if name in overrides:
            continue
        if f.from_setting(getattr(b, name)) != f.from_setting(getattr(defaults, name)):
            out.append({"name": name, "label": f.label, "area": f.area})
    extra = []
    if b.evals_intro and current_app.extensions["request_store"].get("evals_meta", "form") is None:
        extra.append({"name": "evals_intro", "label": "Course evaluation introduction", "area": "evals"})
    if b.planner_notes and not (current_app.extensions["request_store"].get("planner_meta", "config") or {}).get("requirements"):
        extra.append({"name": "planner_notes", "label": "Notes on graduation requirements", "area": "planner"})
    return out + extra


def keep_in_insights(who: str) -> list[str]:
    """Copy every choice the deployment holds into Insights' own settings, so
    the deployment's TOML can be removed. Returns what was copied."""
    from datetime import datetime as _dt

    pending = deployment_choices()
    if not pending:
        return []
    b = base()
    store = current_app.extensions["request_store"]
    now = _dt.now(timezone.utc).isoformat().replace("+00:00", "Z")
    names = [c["name"] for c in pending if c["name"] in FIELDS]

    def change(doc):
        overrides = dict(doc.get("overrides") or {})
        for name in names:
            overrides.setdefault(name, FIELDS[name].from_setting(getattr(b, name)))
        doc["overrides"] = overrides
        history = list(doc.get("history") or [])
        history.append({"at": now, "by": who, "area": "admins",
                        "what": "Kept in Insights: " + ", ".join(c["label"] for c in pending)})
        doc["history"] = history[-HISTORY_KEEP:]
        return doc

    if store.get(COLLECTION, DOC) is None:
        store.put(COLLECTION, DOC, {})
    store.update(COLLECTION, DOC, change)
    forget()
    if any(c["name"] == "evals_intro" for c in pending):
        from .evals import current_form

        store.put("evals_meta", "form", {"form": current_form(), "updated_by": who, "updated_at": now})
    if any(c["name"] == "planner_notes" for c in pending):
        from .planner import _default_requirements

        if store.get("planner_meta", "config") is None:
            store.put("planner_meta", "config", {})
        reqs = _default_requirements()
        store.update("planner_meta", "config", lambda d: {**d, "requirements": reqs, "updated_by": who, "updated_at": now})
    return [c["label"] for c in pending]


def save_editors(area: str, people, who: str) -> list[dict]:
    """Set who can change an area (or who's on a people list): Canvas users, by id."""
    if area not in AREAS and area not in PEOPLE_LISTS:
        raise Invalid("Unknown area.")
    cleaned, seen = [], set()
    for p in people or []:
        if not isinstance(p, dict) or not str(p.get("id", "")).isdigit():
            raise Invalid("Choose people from the search, so they're matched to their Canvas account.")
        pid = int(p["id"])
        if pid not in seen:
            seen.add(pid)
            cleaned.append({"id": pid, "name": _text(p.get("name"), 120)})
    if len(cleaned) > 40:
        raise Invalid("Name up to 40 people.")
    store = current_app.extensions["request_store"]
    now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")

    def change(doc):
        eds = dict(doc.get("editors") or {})
        eds[area] = cleaned
        doc["editors"] = eds
        history = list(doc.get("history") or [])
        history.append({"at": now, "by": who, "area": area, "what": "Who can edit"})
        doc["history"] = history[-HISTORY_KEEP:]
        return doc

    if store.get(COLLECTION, DOC) is None:
        store.put(COLLECTION, DOC, {})
    store.update(COLLECTION, DOC, change)
    forget()
    return cleaned


def record(area: str, what: str) -> None:
    """Add a line to the Settings page's history (for actions that aren't a
    setting, such as deleting former students' records)."""
    store = current_app.extensions["request_store"]
    me = session.get("user") or {}
    entry = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "by": me.get("name", ""), "area": area,
             "what": what}

    def change(doc):
        doc["history"] = (list(doc.get("history") or []) + [entry])[-HISTORY_KEEP:]
        return doc

    if store.get(COLLECTION, DOC) is None:
        store.put(COLLECTION, DOC, {})
    store.update(COLLECTION, DOC, change)
    forget()


def history(areas) -> list[dict]:
    return [h for h in reversed(_raw().get("history") or []) if h.get("area") in areas][:60]
