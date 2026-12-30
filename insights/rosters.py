"""Courses & rosters: Canvas courses, sections and enrollments checked
against Blackbaud, changed only where someone ticks a change.

Nothing runs on its own. Someone allowed (Insights admins, and the people
named for Courses & rosters on the Settings page) chooses a school year and
**Compare**: Insights reads that year's classes from Blackbaud (the school's
reading connection, blackbaud.py) and the Canvas courses in the matching
Canvas terms (with their own Canvas sign-in, so Canvas checks they may), and
lists what differs:

* courses and sections to create, for Blackbaud classes Canvas doesn't have;
* students and teachers to add, and enrollments to switch back on;
* students in Canvas who aren't in Blackbaud's class any more (unticked:
  removing someone is always a separate choice, and only makes the
  enrollment inactive, which can be undone);
* existing Canvas sections that look like a Blackbaud class (most of the same
  students), to link once so later compares know them;
* names that differ from the school's pattern (unticked).

They tick what to do and **Apply**. Each change is made through the Canvas
API as that person, so Canvas records who made it. Everything applied is
kept with the run; **Undo** switches off the enrollments it added, switches
back on the ones it made inactive, and puts names back. Courses and sections
it created are left (empty and unpublished) for someone to delete in Canvas.

Insights never deletes anything in Canvas, never changes a course's content,
publishing or settings, and never touches a course that isn't in the Canvas
terms chosen for the year.

How Blackbaud and Canvas are matched:

* A class is a Blackbaud section with its later terms (sections that share a
  lead section): one Canvas section, whose SIS ID is ``bb-`` and the lead
  section's ID, so it never changes when a section moves blocks.
* Classes of the same course and length share a Canvas course whose SIS ID is
  the year and the course code (``2027-28-ALG1``; a one-term course adds its
  term).
* Students: Canvas's SIS user ID is Blackbaud's student ID (its user ID or
  host ID; Insights works out which). Teachers: by email, so they need no SIS
  ID in Canvas.

Storage: the setup (``blackbaud``/``config``), links to existing Canvas
sections (``rosters_links``, one document per year) and each compare with
what was applied (``rosters_runs``). Names and Canvas IDs only, never grades.
"""

from __future__ import annotations

import hashlib
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from flask import Blueprint, current_app, jsonify, render_template, request, session

from . import blackbaud as bb
from . import settings_store, sis
from .canvas import CanvasAuthError, CanvasClient, CanvasError, CanvasPermissionError
from .store import StoreError

bp = Blueprint("rosters", __name__)

CONFIG = "config"
ACCESS_CHECK = "access_check"  # the last Check access: when, who, and whether every needed read worked
LINKS = "rosters_links"
RUNS = "rosters_runs"
WATCH = "watch"
RUNS_KEPT = 8
MAX_ROWS = 6000
APPLY_SECONDS = 45      # each Apply call stops after this; the page calls again
RECHECK = 3 * 3600      # how often Home asks Blackbaud whether rosters changed
READERS = 6             # Canvas courses read at once
TEMPLATE = "default"    # a blueprint's one template

ORDER = ["account", "link", "course", "section", "blueprint", "copy", "rename_course", "rename_section", "teacher",
         "enroll", "reactivate", "drop", "sync"]
DEFAULTS = {
    "levels": [],                       # Blackbaud school level IDs (empty: every level)
    "student_id": "",                   # "user_id", "host_id" or "student_id": what Canvas's SIS user ID holds
    "terms": {},                        # {"2027-28": {"Full year": canvas term id, "1st Semester": id, ...}}
    "account_id": 0,                    # Canvas account (or sub-account) new courses go in; 0: the root
    "course_name": "{course}",
    "course_code": "{code}",
    "section_name": "{course} ({label})",
    "skip": "",                         # a pattern: Blackbaud courses never brought into Canvas
    "new_accounts": False,              # create Canvas accounts for students who have none
    "auth_provider": "",                # the login method new accounts use (Canvas authentication provider ID)
    "excuse_type_id": 0,                # attendance: the excuse used for planned absences
    "excuse_comment": "Planned absence (Insights)",
    # Getting new courses ready for teachers:
    "blueprints": [],                   # [{"pattern", "course_id", "name"}]: courses whose code or name matches get that blueprint
    "record_attendance": False,         # planned absences can be recorded in Blackbaud's attendance (an admin turns it on)
    "copy_last_year": False,            # a new course without a blueprint starts with last year's course of the same code
    "course_dates": False,              # a one-term course opens and closes with its Blackbaud term
}
PLACEHOLDERS = ("course", "code", "label", "block", "identifier", "term", "teacher", "year")


class Refusal(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def _store():
    return current_app.extensions["request_store"]


def _settings():
    return current_app.config["SETTINGS"]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _today() -> date:
    clock = current_app.extensions.get("clock")
    now = clock() if clock else datetime.now(timezone.utc)
    return now.astimezone(ZoneInfo(settings_store.school().timezone)).date()


def _me() -> dict:
    user = session.get("user") or {}
    return {"id": settings_store.my_id(), "name": user.get("name", "")}


def can_run() -> bool:
    try:
        return settings_store.is_admin() or settings_store.can_edit("rosters")
    except Exception:  # noqa: BLE001 - the nav never breaks a page
        return False


def can_record() -> bool:
    """Who can record planned absences in Blackbaud: nobody unless an
    Insights admin has turned it on (families report absences to Blackbaud
    the usual way); then Insights admins, the people who run Requests, and
    those who can see every planned absence."""
    try:
        if not config()["record_attendance"]:
            return False
        return (settings_store.is_admin() or settings_store.can_edit("requests")
                or settings_store.my_id() in settings_store.editor_ids("absence_viewers"))
    except Exception:  # noqa: BLE001
        return False


def sees_page() -> bool:
    if not settings_store.feature_on("blackbaud") or not (session.get("user") and session.get("desk")) \
            or session.get("student"):
        return False
    if not bb.ready():
        # Not set up yet: only Insights admins, for the setup guide.
        return settings_store.is_admin()
    return can_run() or can_record()


def _client() -> CanvasClient:
    from .oauth import current_token

    token = current_token()
    if token is None:
        raise CanvasAuthError("no token", 401)
    return CanvasClient(_settings().canvas_base_url, token, current_app.extensions["http"],
                        sleep=current_app.extensions.get("sleep") or time.sleep)


def _account() -> str:
    return str((session.get("desk") or {}).get("account_id") or "1")


def _error(status: int, message: str, **extra):
    return jsonify({"error": "refused", "message": message, **extra}), status


def _guard(need: str = "run"):
    def deco(fn):
        def wrapper(*args, **kwargs):
            if not (session.get("user") and session.get("desk")) or session.get("student"):
                return _error(403, "Open Insights from Canvas first.")
            allowed = {"run": can_run, "record": can_record, "page": lambda: can_run() or can_record(),
                       "admin": settings_store.is_admin}[need]()
            if not allowed:
                return _error(403, "Only the people named for Courses & rosters on the Settings page can do this."
                              if need == "run" else "You can't do this here.")
            if request.method != "GET":
                from .desk import _csrf_ok

                if not _csrf_ok():
                    return _error(400, "Reload the page and try again.")
            try:
                return fn(*args, **kwargs)
            except Refusal as e:
                return _error(e.status, e.message)
            except bb.BlackbaudError as e:
                return _error(e.status if e.status < 500 else 502, e.message, source="blackbaud")
            except CanvasAuthError:
                from .oauth import clear_token

                clear_token()
                return _error(401, "Your Canvas sign-in has expired.", reauth_url="/oauth/start?next=home")
            except CanvasPermissionError as e:
                return _error(403, "Canvas didn't allow it with your sign-in: " + str(e), source="canvas")
            except CanvasError as e:
                return _error(502, str(e), source="canvas")
            except StoreError as e:
                current_app.logger.error("rosters store: %s", e)
                return _error(503, "Couldn't save or read just now. Try again in a minute.")

        wrapper.__name__ = fn.__name__
        return wrapper

    return deco


# --- The school's choices -------------------------------------------------------------------------


def config() -> dict:
    doc = _store().get(bb.COLLECTION, CONFIG) or {}
    return {**DEFAULTS, **{k: v for k, v in doc.items() if k in DEFAULTS}}


def _pattern_ok(text: str, what: str) -> str:
    text = str(text or "").strip()[:120]
    for name in re.findall(r"\{(\w+)\}", text):
        if name not in PLACEHOLDERS:
            raise Refusal(400, f"{what}: {{{name}}} isn't something Insights can fill in. "
                               f"Use {', '.join('{' + p + '}' for p in PLACEHOLDERS)}.")
    if not text:
        raise Refusal(400, f"{what} can't be empty.")
    return text


def clean_config(changes: dict, current: dict) -> dict:
    out = {}
    for k, v in (changes or {}).items():
        if k == "levels":
            out[k] = sorted({int(x) for x in v or [] if str(x).lstrip("-").isdigit()})
        elif k == "student_id":
            if v not in ("", *ID_FIELDS):
                raise Refusal(400, "Choose Blackbaud's user ID or host ID.")
            out[k] = v
        elif k == "terms":
            if not isinstance(v, dict):
                raise Refusal(400, "Choose a Canvas term for each Blackbaud term.")
            terms = dict(current.get("terms") or {})
            for year, mapping in v.items():
                if not re.fullmatch(r"\d{4}-\d{2}", str(year)) or not isinstance(mapping, dict):
                    raise Refusal(400, "Choose a school year like 2027-28.")
                terms[str(year)] = {str(n)[:80]: int(t) for n, t in mapping.items() if str(t).isdigit() and int(t) > 0}
            out[k] = terms
        elif k == "account_id":
            out[k] = int(v) if str(v).isdigit() else 0
        elif k in ("course_name", "course_code", "section_name"):
            out[k] = _pattern_ok(v, {"course_name": "Course names", "course_code": "Course codes",
                                     "section_name": "Section names"}[k])
        elif k == "skip":
            pattern = str(v or "").strip()[:200]
            if pattern:
                try:
                    settings_store.safe_regex(pattern)
                except settings_store.Invalid as e:
                    raise Refusal(400, f"Courses left out: the pattern {e}.")
            out[k] = pattern
        elif k in ("new_accounts",):
            out[k] = bool(v)
        elif k == "auth_provider":
            out[k] = str(v or "").strip()[:40]
        elif k == "excuse_type_id":
            out[k] = int(v) if str(v).isdigit() else 0
        elif k == "excuse_comment":
            out[k] = str(v or "").strip()[:200]
        elif k == "blueprints":
            rows = []
            for b in (v or [])[:40] if isinstance(v, list) else []:
                if not isinstance(b, dict) or not str(b.get("course_id", "")).isdigit():
                    continue
                pattern = str(b.get("pattern") or "").strip()[:120]
                if not pattern:
                    raise Refusal(400, "Blueprints: say which courses each one is for (a course code, or a pattern).")
                try:
                    settings_store.safe_regex(pattern)
                except settings_store.Invalid as e:
                    raise Refusal(400, f"Blueprints: the pattern {e}.")
                rows.append({"pattern": pattern, "course_id": int(b["course_id"]), "name": str(b.get("name") or "")[:120]})
            out[k] = rows
        elif k in ("copy_last_year", "course_dates"):
            out[k] = bool(v)
    return out


def save_config(changes: dict, who: str) -> dict:
    current = config()
    cleaned = clean_config(changes, current)
    if not cleaned:
        return current
    store = _store()
    if store.get(bb.COLLECTION, CONFIG) is None:
        store.put(bb.COLLECTION, CONFIG, {})
    store.update(bb.COLLECTION, CONFIG, lambda d: {**d, **cleaned, "updated_by": who, "updated_at": _now()})
    settings_store.record("rosters", "Blackbaud setup: " + ", ".join(sorted(cleaned)))
    return config()


# --- Names -----------------------------------------------------------------------------------------


def fill(pattern: str, values: dict) -> str:
    out = re.sub(r"\{(\w+)\}", lambda m: str(values.get(m.group(1), "") or ""), pattern)
    out = re.sub(r"\(\s*\)", "", out)            # "Art ()" when there's no label
    out = re.sub(r"\s+", " ", out).strip(" -·,")
    return out[:250]


def _slug(v: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "-", str(v or "")).strip("-")


def course_sis_id(year: str, code: str, span: str) -> str:
    base = f"{year}-{_slug(code)}"
    return base if span == "Full year" else f"{base}-{_slug(span)}"


def section_prefix() -> str:
    """Canvas section SIS IDs Insights makes start with this ("bb-" for Blackbaud)."""
    return sis.provider().section_prefix


def section_sis_id(lead: int) -> str:
    return f"{section_prefix()}{lead}"


def _row_id(*parts) -> str:
    return hashlib.sha1("|".join(str(p) for p in parts).encode()).hexdigest()[:16]


# --- Reading both sides ------------------------------------------------------------------------------


def _blackbaud_classes(r, year: str, cfg: dict, today: date) -> dict:
    """The school records' classes for a year, each with the students and teachers
    of the term that's on now (or the next one, before the year starts)."""
    p = sis.as_provider(r)
    label = p.year_label(year)
    terms = {t["id"]: t for t in p.terms(label) if t.get("id") is not None}
    sections = p.academic_rosters(label, cfg["levels"])
    try:
        skip = settings_store.safe_regex(cfg["skip"]) if cfg["skip"] else None
    except settings_store.Invalid:
        skip = None
    blocks: dict[int, str] = {}
    if ("{label}" in cfg["section_name"] or "{block}" in cfg["section_name"]) and "blocks" in p.features:
        for begin in sorted({t["begin"] for t in terms.values() if t["begin"]}):
            start = date.fromisoformat(begin)
            blocks.update(p.blocks(str(start), str(start + timedelta(days=20))))
    groups: dict[int, list] = {}
    skipped = []
    for s in sections:
        if skip and (skip.search(s["code"]) or skip.search(s["course"])):
            skipped.append(f"{s['course']} ({s['code']})")
            continue
        groups.setdefault(s["lead"], []).append(s)

    def window(s):
        t = terms.get(s["term_id"]) or {}
        return t.get("begin") or "", t.get("end") or "9999"

    classes = []
    for lead, group in groups.items():
        group.sort(key=window)
        now = [s for s in group if window(s)[0] <= str(today) <= window(s)[1]]
        upcoming = [s for s in group if window(s)[0] > str(today)]
        current = (now or upcoming or group[-1:])[0]
        names = {s["term"] for s in group if s["term"]}
        span = "Full year" if len(names) > 1 else (current["term"] or "Full year")
        block = next((blocks[s["id"]] for s in [current, *group] if s["id"] in blocks), "")
        studs = [x for x in current["students"] if not x["left"] or x["left"] > str(today)]
        spans = [window(x) for x in group if (terms.get(x["term_id"]) or {}).get("begin")]
        dates = (min(w[0] for w in spans), max(w[1] for w in spans)) if spans else ("", "")
        classes.append({
            "lead": lead, "section_id": current["id"], "course": current["course"], "code": current["code"],
            "identifier": current["identifier"], "term": current["term"], "span": span, "block": block,
            "label": block or current["identifier"], "level": current["level"],
            "teachers": current["teachers"], "students": studs,
            "terms": [s["term"] for s in group], "dates": dates,
        })
    classes.sort(key=lambda c: (c["course"].lower(), c["label"]))
    return {"label": label, "classes": classes, "skipped": sorted(set(skipped)),
            "terms": sorted({c["span"] for c in classes})}


def canvas_terms(client: CanvasClient) -> list[dict]:
    from .year import keep_terms

    body = client.get(f"/accounts/{_account()}/terms", {"per_page": 100}) or {}
    terms = [{"id": t["id"], "name": t.get("name") or "", "sis_id": t.get("sis_term_id") or "",
              "start": str(t.get("start_at") or "")[:10], "end": str(t.get("end_at") or "")[:10]}
             for t in body.get("enrollment_terms") or [] if t.get("id")]
    keep_terms(terms)  # for the year ribbon
    return terms


def blueprint_courses(client: CanvasClient) -> list[dict]:
    """The account's blueprint courses, for Setup to choose from."""
    return [{"id": c["id"], "name": c.get("name") or "", "code": c.get("course_code") or ""}
            for c in client.get_all(f"/accounts/{_account()}/courses", {"blueprint": "true", "per_page": 100})]


def _blueprint_for(cfg: dict, code: str, name: str) -> dict | None:
    for b in cfg.get("blueprints") or []:
        try:
            rx = settings_store.safe_regex(b["pattern"])
        except settings_store.Invalid:
            continue
        if rx.search(code or "") or rx.search(name or ""):
            return b
    return None


def _last_year_course(client: CanvasClient, codes: list[str], skip_terms: set[int], cache: dict) -> dict | None:
    """The newest Canvas course outside this year's terms with one of these
    course codes (ours, or Blackbaud's): what a new course copies from."""
    for code in [c for c in codes if c]:
        key = code.lower()
        if key not in cache:
            found = client.get_all(f"/accounts/{_account()}/courses", {"search_term": code, "include[]": "term",
                                                                         "per_page": 50})
            cache[key] = [c for c in found if (c.get("course_code") or "").strip().lower() == key
                          and c.get("enrollment_term_id") not in skip_terms and not c.get("blueprint")
                          and c.get("workflow_state") != "deleted"]
        if cache[key]:
            newest = max(cache[key], key=lambda c: ((c.get("term") or {}).get("start_at") or "", c.get("created_at") or "",
                                                    c["id"]))
            return {"id": newest["id"], "name": newest.get("name") or "",
                    "term": (newest.get("term") or {}).get("name") or ""}
    return None


def _canvas_side(client: CanvasClient, term_ids: set[int]) -> dict:
    courses = []
    for tid in sorted(term_ids):
        courses += client.get_all(f"/accounts/{_account()}/courses", {"enrollment_term_id": tid, "per_page": 100})
    courses = [c for c in courses if c.get("workflow_state") != "deleted"]

    def read(course):
        cid = course["id"]
        secs = client.get_all(f"/courses/{cid}/sections", {"per_page": 100})
        ens = client.get_all(f"/courses/{cid}/enrollments", {
            "type[]": ["StudentEnrollment", "TeacherEnrollment"], "state[]": ["active", "invited", "inactive"],
            "per_page": 100})
        return cid, secs, ens

    with ThreadPoolExecutor(max_workers=READERS) as pool:
        read_all = list(pool.map(read, courses))
    sections, enrollments = {}, {}
    for cid, secs, ens in read_all:
        for s in secs:
            sections[s["id"]] = {"id": s["id"], "course_id": cid, "name": s.get("name") or "",
                                 "sis_id": s.get("sis_section_id") or ""}
        for e in ens:
            if not e.get("id") or not e.get("user_id"):
                continue
            enrollments.setdefault(e.get("course_section_id"), []).append(
                {"id": e["id"], "user_id": e["user_id"], "type": e.get("type") or "StudentEnrollment",
                 "state": e.get("enrollment_state") or "active", "course_id": cid,
                 "name": (e.get("user") or {}).get("name") or ""})
    users = client.get_all(f"/accounts/{_account()}/users", {"include[]": "email", "per_page": 100})
    return {"courses": {c["id"]: {"id": c["id"], "name": c.get("name") or "", "code": c.get("course_code") or "",
                                  "sis_id": c.get("sis_course_id") or "", "term_id": c.get("enrollment_term_id")}
                        for c in courses},
            "sections": sections, "enrollments": enrollments, "users": users}


def _people_index(users: list[dict]) -> dict:
    by_sis, by_key, by_mail = {}, {}, {}
    for u in users:
        if u.get("sis_user_id"):
            by_sis[str(u["sis_user_id"]).strip()] = u
            by_key[id_key(u["sis_user_id"])] = u
        for key in (u.get("login_id"), u.get("email")):
            if key:
                by_mail.setdefault(str(key).strip().lower(), u)
    return {"sis": by_sis, "key": by_key, "mail": by_mail}


# What Canvas's SIS user ID can hold for a student.
ID_FIELDS = ("user_id", "host_id", "student_id")
ID_NAMES = {"user_id": "Blackbaud user IDs", "host_id": "Blackbaud host IDs", "student_id": "Blackbaud student IDs"}


def id_key(value) -> str:
    """An ID as compared: no spaces, any case, and a number without its
    leading zeros (Canvas "1234" matches Blackbaud "001234")."""
    s = str(value or "").strip().lower()
    return (s.lstrip("0") or "0") if s.isdigit() else s


def external_ids(r, field: str) -> dict[int, str]:
    """{school records' person id: its host ID or student ID}."""
    return {i: v[field] for i, v in sis.as_provider(r).students().items() if v.get(field)}


def detect_student_id(classes: list[dict], people: dict, r) -> tuple[str, dict]:
    """Which Blackbaud ID Canvas's SIS user IDs hold: the user ID (on every
    roster), or the host ID or student ID (read from the students' records,
    only if user IDs don't match)."""
    ids = {s["id"] for c in classes for s in c["students"]}
    if not ids:
        return "", {}
    by_user = sum(1 for i in ids if id_key(i) in people["key"])
    if by_user >= max(1, len(ids) // 2):
        return "user_id", {}
    if r is None:
        return "", {}
    found = sis.as_provider(r).students()
    best, best_n, best_map = ("user_id" if by_user else ""), by_user, {}
    for field in ("host_id", "student_id"):
        m = {i: v[field] for i, v in found.items() if v.get(field)}
        n = sum(1 for i in ids if m.get(i) and id_key(m[i]) in people["key"])
        if n > best_n:
            best, best_n, best_map = field, n, m
    return best, best_map


# --- The plan --------------------------------------------------------------------------------------


def build_plan(year: str, client: CanvasClient, r) -> dict:
    r = sis.as_provider(r)
    cfg = config()
    today = _today()
    side = _blackbaud_classes(r, year, cfg, today)
    mapping = (cfg["terms"] or {}).get(year) or {}
    term_ids = {t for t in mapping.values() if t}
    problems = []
    if not term_ids:
        raise Refusal(409, f"Choose the Canvas term for {year} first (Setup → Canvas terms).")
    cv = _canvas_side(client, term_ids)
    people = _people_index(cv["users"])
    # Which courses each chosen blueprint already has.
    linked_to: dict[int, set[int]] = {}
    for b in cfg["blueprints"]:
        try:
            linked_to[b["course_id"]] = {c["id"] for c in client.get_all(
                f"/courses/{b['course_id']}/blueprint_templates/{TEMPLATE}/associated_courses", {"per_page": 100})}
        except CanvasPermissionError:
            problems.append(f"Couldn't read the blueprint “{b['name'] or b['course_id']}” in Canvas.")
            linked_to[b["course_id"]] = set()
    copy_cache: dict = {}
    getting_ready: set[str] = set()   # course keys already given a blueprint or copy row
    field, hosts = cfg["student_id"], {}
    if not field:
        field, hosts = detect_student_id(side["classes"], people, r)
    elif field != "user_id":
        hosts = external_ids(r, field)

    def canvas_student(s: dict):
        key = str(s["id"]) if field == "user_id" else hosts.get(s["id"], "")
        return people["key"].get(id_key(key)) if key else None

    # If most students don't match, say so plainly: likely the wrong ID.
    everyone = {s["id"]: s for c in side["classes"] for s in c["students"]}
    if len(everyone) >= 5:
        matched = sum(1 for s in everyone.values() if canvas_student(s))
        if matched < len(everyone) // 2:
            problems.append(f"Only {matched} of {len(everyone)} Blackbaud students matched a Canvas SIS user ID "
                            f"(as {ID_NAMES.get(field, 'any Blackbaud ID')}). Check Setup → Your school's choices → "
                            "“Canvas's SIS user IDs are”, and Check access for students' host and student IDs.")

    links = (_store().get(LINKS, year) or {}).get("map") or {}
    by_sis_section = {s["sis_id"]: s for s in cv["sections"].values() if s["sis_id"]}
    by_sis_course = {c["sis_id"]: c for c in cv["courses"].values() if c["sis_id"]}
    linked_sections = {int(v["section"]) for v in links.values() if v.get("section")}
    claimed = set(linked_sections) | {s["id"] for s in cv["sections"].values() if s["sis_id"].startswith(section_prefix())}

    rows, classes = [], []

    def add(kind, cls, label, default=True, needs=(), **data):
        rid = _row_id(kind, cls["lead"] if cls else "", *[data.get(k, "") for k in sorted(data)])
        rows.append({"id": rid, "kind": kind, "lead": cls["lead"] if cls else 0,
                     "group": f"{cls['course']} · {cls['label']}" if cls else "", "label": label,
                     "default": default, "needs": [n for n in needs if n], **data})
        return rid

    course_of_key: dict[str, int] = {}
    course_needs: dict[str, str] = {}      # a course known only through a suggested link waits on that link
    pending_course_row: dict[str, str] = {}
    account_rows: dict[int, str] = {}

    def ready_rows(c, course_row, course_id, course_name, code):
        """A blueprint to link, or last year's content to copy, for a course
        Insights is making (or made)."""
        if c["key"] in getting_ready:
            return
        getting_ready.add(c["key"])
        bp = _blueprint_for(cfg, code, c["course"])
        if bp:
            if course_id and course_id in linked_to.get(bp["course_id"], set()):
                return
            add("blueprint", c, f"Link “{course_name}” to the blueprint “{bp['name'] or bp['course_id']}”",
                needs=[course_row], blueprint_id=bp["course_id"], blueprint=bp["name"], course_id=course_id,
                key=c["key"], name=course_name)
            return
        if cfg["copy_last_year"] and course_row:
            # Course rollover: teachers may choose first (then it copies), or
            # have chosen an earlier course of their own, or to start blank.
            from . import rollover

            if rollover.teachers_choose(year) or (course_id and rollover.copied(course_id)):
                return
            choice = rollover.choice_for(course_id) or {}
            if choice.get("blank"):
                return
            src = ({"id": choice["source_id"], "name": choice.get("source_name") or "", "term": ""} if choice.get("source_id")
                   else _last_year_course(client, [code, c["code"]], term_ids, copy_cache))
            if src:
                add("copy", c, f"Copy last year's content into “{course_name}” from “{src['name']}”"
                    + (f" ({src['term']})" if src["term"] else ""), needs=[course_row], source_id=src["id"],
                    source=src["name"], course_id=course_id, key=c["key"], name=course_name)

    # Classes already in Canvas first, so their courses are known to siblings.
    for c in side["classes"]:
        c["key"] = f"{c['code'] or c['course']}|{c['span']}"
        sis_id = section_sis_id(c["lead"])
        link = links.get(str(c["lead"])) or {}
        sec = by_sis_section.get(sis_id)
        if not sec and link.get("section") and int(link["section"]) in cv["sections"]:
            sec = cv["sections"][int(link["section"])]
        c["canvas_section"] = sec
        c["new"] = bool(link.get("new"))
        if sec:
            course_of_key.setdefault(c["key"], sec["course_id"])

    # Then an existing Canvas section with most of the same students, for
    # each class that isn't in Canvas yet: found before any new section is
    # planned, so a sibling class knows its course may come from that link.
    for c in side["classes"]:
        c["candidate"] = None
        if c["canvas_section"] or c["new"]:
            continue
        want = {u["id"] for u in (canvas_student(s) for s in c["students"]) if u}
        best, score = None, 0.0
        for s in cv["sections"].values() if want else []:
            if s["id"] in claimed:
                continue
            have = {e["user_id"] for e in cv["enrollments"].get(s["id"], []) if e["type"] == "StudentEnrollment"}
            if have:
                j = len(want & have) / len(want | have)
                if j > score:
                    best, score = s, j
        if best and score >= 0.5:
            claimed.add(best["id"])
            c["candidate"] = (best, score)

    # Classes with a suggested link first, so their rows exist when siblings need them.
    for c in sorted(side["classes"], key=lambda x: x["candidate"] is None):
        values = {"course": c["course"], "code": c["code"], "label": c["label"], "block": c["block"],
                  "identifier": c["identifier"], "term": c["span"], "year": year,
                  "teacher": ", ".join(t["name"] for t in c["teachers"])}
        want_section = fill(cfg["section_name"], values)
        want_course = fill(cfg["course_name"], values)
        want_code = fill(cfg["course_code"], values) or c["code"]
        sis_course = course_sis_id(year, c["code"] or c["course"], c["span"])
        canvas_term = mapping.get(c["span"]) or mapping.get("Full year") or 0
        info = {"lead": c["lead"], "course": c["course"], "code": c["code"], "label": c["label"], "span": c["span"],
                "students": len(c["students"]), "teachers": [t["name"] for t in c["teachers"]], "canvas": None,
                "link": None, "section_name": want_section}
        sec = c["canvas_section"]
        section_row = link_row = ""
        enrolled: dict[int, dict] = {}
        if sec:
            info["canvas"] = {"section_id": sec["id"], "course_id": sec["course_id"], "name": sec["name"],
                              "course": (cv["courses"].get(sec["course_id"]) or {}).get("name", "")}
            for e in cv["enrollments"].get(sec["id"], []):
                if e["type"] == "StudentEnrollment":
                    enrolled[e["user_id"]] = e
        else:
            best, score = c["candidate"] or (None, 0.0)
            if best:
                link_row = add("link", c, f"Link to the Canvas section “{best['name']}” "
                               f"({round(score * 100)}% the same students)", default=score >= 0.8,
                               section_id=best["id"], course_id=best["course_id"])
                info["link"] = {"section_id": best["id"], "name": best["name"], "share": round(score * 100)}
                sec = best
                if c["key"] not in course_of_key:
                    course_of_key[c["key"]] = best["course_id"]
                    course_needs[c["key"]] = link_row
                for e in cv["enrollments"].get(best["id"], []):
                    if e["type"] == "StudentEnrollment":
                        enrolled[e["user_id"]] = e
            else:
                course_id = course_of_key.get(c["key"]) or (by_sis_course.get(sis_course) or {}).get("id")
                course_row = ""
                if not course_id:
                    course_row = pending_course_row.get(c["key"], "")
                    if not course_row:
                        if not canvas_term:
                            problems.append(f"No Canvas term chosen for “{c['span']}”: {c['course']} can't be created.")
                            classes.append(info)
                            continue
                        dates = {}
                        if cfg["course_dates"] and c["span"] != "Full year" and all(c["dates"]):
                            dates = {"start_at": c["dates"][0], "end_at": c["dates"][1]}
                        course_row = add("course", c, f"Create the course “{want_course}” ({sis_course})"
                                         + (f", open {dates['start_at']} to {dates['end_at']}" if dates else ""),
                                         name=want_course, code=want_code, sis_id=sis_course, term_id=canvas_term,
                                         key=c["key"], **dates)
                        pending_course_row[c["key"]] = course_row
                        ready_rows(c, course_row, 0, want_course, want_code)
                into = (cv["courses"].get(course_id) or {}).get("name") if course_id else want_course
                section_row = add("section", c, f"Create the section “{want_section}” in “{into}”",
                                  needs=[course_row, course_needs.get(c["key"], "") if course_id else ""],
                                  name=want_section, sis_id=section_sis_id(c["lead"]), course_id=course_id or 0,
                                  key=c["key"])
        section_id = sec["id"] if sec else 0
        course_id = sec["course_id"] if sec else 0
        base_needs = [link_row or section_row]

        # Students.
        wanted = set()
        for s in c["students"]:
            u = canvas_student(s)
            if not u:
                if cfg["new_accounts"] and s["email"]:
                    if s["id"] not in account_rows:
                        account_rows[s["id"]] = add(
                            "account", None, f"Create a Canvas account for {s['name']} ({s['email']})",
                            bb_id=s["id"], name=s["name"], first=s["first_name"], last=s["last_name"],
                            email=s["email"], sis_id=str(s["id"]) if field in ("user_id", "") else hosts.get(s["id"], ""))
                    add("enroll", c, f"Add {s['name']}", needs=[*base_needs, account_rows[s["id"]]],
                        bb_id=s["id"], user_id=0, section_id=section_id, name=s["name"])
                else:
                    problems.append(f"{s['name']} ({c['course']}) has no Canvas account matching their Blackbaud ID.")
                continue
            wanted.add(u["id"])
            e = enrolled.get(u["id"])
            if not e:
                add("enroll", c, f"Add {u.get('name') or s['name']}", needs=base_needs, user_id=u["id"],
                    section_id=section_id, name=u.get("name") or s["name"])
            elif e["state"] == "inactive":
                add("reactivate", c, f"Switch {e['name'] or s['name']}'s enrollment back on", needs=base_needs,
                    enrollment_id=e["id"], course_id=e["course_id"], user_id=u["id"])
        if sec and not section_row:
            for uid, e in enrolled.items():
                if uid not in wanted and e["state"] in ("active", "invited"):
                    add("drop", c, f"Make {e['name']}'s enrollment inactive (not in Blackbaud's class)", default=False,
                        needs=[link_row], enrollment_id=e["id"], course_id=e["course_id"], user_id=uid)

        # Teachers: matched by email; never removed.
        course_teachers = {e["user_id"] for es in cv["enrollments"].values() for e in es
                           if e["type"] == "TeacherEnrollment" and e["course_id"] == course_id and course_id}
        for t in c["teachers"]:
            u = people["mail"].get(t["email"]) if t["email"] else None
            if not u:
                problems.append(f"Teacher {t['name']} ({c['course']}) isn't in Canvas under {t['email'] or 'an email'}.")
                continue
            if u["id"] not in course_teachers:
                add("teacher", c, f"Add {u.get('name') or t['name']} as a teacher", needs=base_needs,
                    user_id=u["id"], section_id=section_id, name=u.get("name") or t["name"])

        # A course Insights made earlier that isn't linked to its blueprint yet.
        made = cv["courses"].get(course_id) if course_id else None
        if made and made["sis_id"] == sis_course and c["key"] not in getting_ready:
            getting_ready.add(c["key"])
            bp = _blueprint_for(cfg, want_code, c["course"])
            if bp and course_id not in linked_to.get(bp["course_id"], set()):
                add("blueprint", c, f"Link “{made['name']}” to the blueprint “{bp['name'] or bp['course_id']}”",
                    blueprint_id=bp["course_id"], blueprint=bp["name"], course_id=course_id, key=c["key"],
                    name=made["name"])

        # Names, only for sections and courses Insights made.
        if sec and sec["sis_id"] == section_sis_id(c["lead"]) and sec["name"] != want_section:
            add("rename_section", c, f"Rename the section “{sec['name']}” to “{want_section}”", default=False,
                section_id=sec["id"], name=want_section, old=sec["name"])
        course = cv["courses"].get(course_id)
        if course and course["sis_id"] == sis_course and course["name"] != want_course \
                and not any(r["kind"] == "rename_course" and r.get("course_id") == course_id for r in rows):
            add("rename_course", c, f"Rename the course “{course['name']}” to “{want_course}”", default=False,
                course_id=course_id, name=want_course, old=course["name"])
        classes.append(info)

    # Syncing a blueprint pushes it to every course linked to it, so it's
    # its own choice, unticked.
    for bid in dict.fromkeys(r_["blueprint_id"] for r_ in rows if r_["kind"] == "blueprint"):
        bp = next((b for b in cfg["blueprints"] if b["course_id"] == bid), {"name": str(bid)})
        n = len(linked_to.get(bid, set()))
        add("sync", None, f"Sync the blueprint “{bp['name'] or bid}” now: copies it into the courses just linked"
            + (f", and pushes its latest changes to the {n} course{'s' if n != 1 else ''} already linked" if n else ""),
            default=False, blueprint_id=bid, blueprint=bp.get("name", ""))

    if len(rows) > MAX_ROWS:
        raise Refusal(413, f"That's {len(rows)} changes, more than Insights handles at once. "
                           "Choose fewer school levels on Setup and compare again.")
    rows.sort(key=lambda r: (ORDER.index(r["kind"]), r["group"], r["label"]))
    classes.sort(key=lambda i: (i["course"].lower(), i["label"]))
    counts: dict[str, int] = {}
    for r_ in rows:
        counts[r_["kind"]] = counts.get(r_["kind"], 0) + 1
    unlinked = [{"id": s["id"], "name": s["name"], "course": (cv["courses"].get(s["course_id"]) or {}).get("name", "")}
                for s in cv["sections"].values() if s["id"] not in claimed and not s["sis_id"].startswith(section_prefix())
                and any(e["type"] == "StudentEnrollment" for e in cv["enrollments"].get(s["id"], []))]
    return {"year": year, "blackbaud_year": side["label"], "student_id": field, "rows": rows, "classes": classes,
            "problems": sorted(set(problems)), "skipped": side["skipped"], "counts": counts,
            "unlinked": sorted(unlinked, key=lambda s: (s["course"], s["name"])),
            "terms": side["terms"], "blackbaud_calls": r.calls, "canvas_calls": client.requests_made}


# --- Applying ----------------------------------------------------------------------------------------


def _apply_row(row: dict, client: CanvasClient, ctx: dict, cfg: dict, year: str) -> dict:
    """Make one change. Returns what Canvas said, for the run's record."""
    kind = row["kind"]
    acct = str(cfg["account_id"] or _account())
    if kind == "link":
        def change(d):
            m = dict(d.get("map") or {})
            m[str(row["lead"])] = {"section": row["section_id"], "course": row["course_id"]}
            d["map"] = m
            return d

        if _store().get(LINKS, year) is None:
            _store().put(LINKS, year, {})
        _store().update(LINKS, year, change)
        ctx["sections"][row["lead"]] = row["section_id"]
        return {"section_id": row["section_id"]}
    if kind == "account":
        data = {"user[name]": row["name"], "user[sortable_name]": f"{row['last']}, {row['first']}".strip(", "),
                "pseudonym[unique_id]": row["email"], "pseudonym[sis_user_id]": row["sis_id"],
                "pseudonym[send_confirmation]": "false", "communication_channel[type]": "email",
                "communication_channel[address]": row["email"], "communication_channel[skip_confirmation]": "true"}
        if cfg["auth_provider"]:
            data["pseudonym[authentication_provider_id]"] = cfg["auth_provider"]
        if not row["sis_id"]:
            raise Refusal(409, "No student ID to give the account.")
        u = client.post(f"/accounts/{acct}/users", data)
        ctx["users"][row["bb_id"]] = u["id"]
        return {"user_id": u["id"]}
    if kind == "course":
        existing = ctx["course_by_sis"].get(row["sis_id"])
        if existing:
            ctx["courses"][row["key"]] = existing
            return {"course_id": existing, "existed": True}
        data = {"course[name]": row["name"], "course[course_code]": row["code"], "course[sis_course_id]": row["sis_id"],
                "course[term_id]": row["term_id"]}
        if row.get("start_at") and row.get("end_at"):
            data.update({"course[start_at]": row["start_at"], "course[end_at]": row["end_at"],
                         "course[restrict_enrollments_to_course_dates]": "true"})
        c = client.post(f"/accounts/{acct}/courses", data)
        ctx["courses"][row["key"]] = c["id"]
        ctx["course_by_sis"][row["sis_id"]] = c["id"]
        return {"course_id": c["id"]}
    if kind == "section":
        cid = row.get("course_id") or ctx["courses"].get(row["key"])
        if not cid:
            raise Refusal(409, "Its course hasn't been created yet: tick the course too.")
        for s in client.get_all(f"/courses/{cid}/sections", {"per_page": 100}):
            if s.get("sis_section_id") == row["sis_id"]:
                ctx["sections"][row["lead"]] = s["id"]
                return {"section_id": s["id"], "course_id": cid, "existed": True}
        s = client.post(f"/courses/{cid}/sections", {"course_section[name]": row["name"],
                                                    "course_section[sis_section_id]": row["sis_id"]})
        ctx["sections"][row["lead"]] = s["id"]
        return {"section_id": s["id"], "course_id": cid}
    if kind in ("blueprint", "copy"):
        cid = row.get("course_id") or ctx["courses"].get(row["key"])
        if not cid:
            raise Refusal(409, "Its course hasn't been created yet: tick the course too.")
        if kind == "blueprint":
            client.put(f"/courses/{row['blueprint_id']}/blueprint_templates/{TEMPLATE}/update_associations",
                       {"course_ids_to_add[]": cid})
            return {"course_id": cid, "blueprint_id": row["blueprint_id"]}
        from . import rollover

        data, dates = rollover.copy_data(client, int(row["source_id"]), int(cid))
        m = client.post(f"/courses/{cid}/content_migrations", data) or {}
        rollover.record_copy(cid, row["source_id"], row.get("source", ""), m.get("id"), dates,
                             _me()["name"], "rosters", year)
        return {"course_id": cid, "migration_id": m.get("id"), "dates": dates}
    if kind == "sync":
        m = client.post(f"/courses/{row['blueprint_id']}/blueprint_templates/{TEMPLATE}/migrations",
                        {"comment": "New courses from Courses & rosters", "send_notification": "false"})
        return {"migration_id": m.get("id")}
    if kind in ("enroll", "teacher"):
        sid = row.get("section_id") or ctx["sections"].get(row["lead"])
        uid = row.get("user_id") or ctx["users"].get(row.get("bb_id"))
        if not sid:
            raise Refusal(409, "Its section isn't in Canvas yet: tick the section (or link) too.")
        if not uid:
            raise Refusal(409, "The student has no Canvas account yet: tick the account too.")
        e = client.post(f"/sections/{sid}/enrollments", {
            "enrollment[user_id]": uid, "enrollment[type]": "TeacherEnrollment" if kind == "teacher" else "StudentEnrollment",
            "enrollment[enrollment_state]": "active", "enrollment[notify]": "false"})
        return {"enrollment_id": e.get("id"), "course_id": e.get("course_id"), "user_id": uid}
    if kind == "reactivate":
        client.put(f"/courses/{row['course_id']}/enrollments/{row['enrollment_id']}/reactivate")
        return {"enrollment_id": row["enrollment_id"], "course_id": row["course_id"]}
    if kind == "drop":
        # "inactivate" keeps the enrollment and everything in it; it can be switched back on.
        client.delete(f"/courses/{row['course_id']}/enrollments/{row['enrollment_id']}", {"task": "inactivate"})
        return {"enrollment_id": row["enrollment_id"], "course_id": row["course_id"]}
    if kind == "rename_section":
        client.put(f"/sections/{row['section_id']}", {"course_section[name]": row["name"]})
        return {"section_id": row["section_id"], "old": row["old"]}
    if kind == "rename_course":
        client.put(f"/courses/{row['course_id']}", {"course[name]": row["name"]})
        return {"course_id": row["course_id"], "old": row["old"]}
    raise Refusal(400, "Unknown change.")


def _undo_row(row: dict, done: dict, client: CanvasClient, year: str) -> str:
    kind = row["kind"]
    if kind in ("enroll", "teacher", "reactivate") and done.get("enrollment_id") and done.get("course_id"):
        client.delete(f"/courses/{done['course_id']}/enrollments/{done['enrollment_id']}", {"task": "inactivate"})
        return "made inactive again"
    if kind == "drop":
        client.put(f"/courses/{done['course_id']}/enrollments/{done['enrollment_id']}/reactivate")
        return "switched back on"
    if kind == "rename_section":
        client.put(f"/sections/{done['section_id']}", {"course_section[name]": done["old"]})
        return "name put back"
    if kind == "rename_course":
        client.put(f"/courses/{done['course_id']}", {"course[name]": done["old"]})
        return "name put back"
    if kind == "blueprint" and done.get("course_id"):
        client.put(f"/courses/{row['blueprint_id']}/blueprint_templates/{TEMPLATE}/update_associations",
                   {"course_ids_to_remove[]": done["course_id"]})
        return "unlinked from the blueprint (content it copied stays)"
    if kind in ("copy", "sync"):
        return "left: copied content stays"
    if kind == "link":
        def change(d):
            m = dict(d.get("map") or {})
            m.pop(str(row["lead"]), None)
            d["map"] = m
            return d

        if _store().get(LINKS, year) is not None:
            _store().update(LINKS, year, change)
        return "unlinked"
    return "left in Canvas"   # courses, sections, accounts: never deleted


# --- Routes ---------------------------------------------------------------------------------------------


def _year(v) -> str:
    from .planner import year_of

    y = str(v or "").strip()[:7]
    if not y:
        first = year_of(_today())
        y = f"{first}-{str(first + 1)[-2:]}"
    if not re.fullmatch(r"\d{4}-\d{2}", y):
        raise Refusal(400, "Choose a school year like 2027-28.")
    return y


def _run_meta(r: dict) -> dict:
    applied = r.get("applied") or {}
    return {"id": r["id"], "year": r.get("year"), "at": r.get("at"), "by": r.get("by"),
            "rows": len(r.get("rows") or []), "applied": sum(1 for a in applied.values() if a.get("ok")),
            "failed": sum(1 for a in applied.values() if not a.get("ok")), "undone": bool(r.get("undone_at"))}


@bp.route("/blackbaud")
def page():
    if not (session.get("user") and session.get("desk")) or session.get("student"):
        return render_template("message.html", title="Open Insights from Canvas",
                               message="Open Insights from the left-hand menu in Canvas, then choose Blackbaud."), 401
    if not (can_run() or can_record()):
        return render_template("message.html", title="Blackbaud",
                               message="This page is for Insights admins, the people named for Courses & rosters, "
                                       "and the people who record attendance."), 403
    from .desk import csrf_token

    from . import spa

    return spa.page("blackbaud", "Blackbaud") or render_template("blackbaud.html", school_name=settings_store.school().name, csrf=csrf_token())


@bp.route("/api/blackbaud")
@_guard("page")
def overview():
    conn = None
    try:
        conn = bb.connection()
    except StoreError:
        pass
    runs = sorted(_store().all(RUNS), key=lambda r: r.get("stamp", 0), reverse=True)[:10] if can_run() else []
    s = _settings()
    return jsonify({
        "ready": bb.ready(), "connection": conn, "admin": settings_store.is_admin(), "can_run": can_run(),
        "can_record": can_record(), "config": config(), "year": _year(""), "me": bb.my_signin(),
        "runs": [_run_meta(r) for r in runs], "watch": _store().get(bb.COLLECTION, WATCH) or {},
        "access_check": _store().get(bb.COLLECTION, ACCESS_CHECK),
        "setup": {"redirect_url": s.blackbaud_redirect_url, "application_id": s.blackbaud_client_id,
                  "tool_url": s.tool_base_url, "canvas_scopes": canvas_scopes_missing(),
                  "scopes_enforced": bool(s.api_scopes)},
        "roles": {"read": READ_ROLES, "attendance": ATTENDANCE_ROLE},
    })


# The Blackbaud roles the Insights account needs, and why (shown on Setup).
READ_ROLES = [
    {"name": "SKY API Data Sync", "why": "Lets an application read through the SKY API at all (school levels, roles, and students' host and student IDs)."},
    {"name": "Schedule Manager", "why": "Years, terms, class and advisory rosters, and which block each class meets in."},
]
ATTENDANCE_ROLE = {"name": "Attendance Manager",
                   "why": "For each person who records planned absences in Blackbaud, on their own account."}

# The Canvas API calls Courses & rosters adds, as developer key scopes.
CANVAS_SCOPES = [
    "url:GET|/api/v1/accounts/:account_id/terms",
    "url:POST|/api/v1/accounts/:account_id/terms",
    "url:POST|/api/v1/accounts/:account_id/courses",
    "url:POST|/api/v1/courses/:course_id/sections",
    "url:POST|/api/v1/sections/:section_id/enrollments",
    "url:PUT|/api/v1/courses/:course_id/enrollments/:id/reactivate",
    "url:DELETE|/api/v1/courses/:course_id/enrollments/:id",
    "url:PUT|/api/v1/courses/:id",
    "url:PUT|/api/v1/sections/:id",
    "url:POST|/api/v1/accounts/:account_id/users",
    "url:GET|/api/v1/courses/:course_id/blueprint_templates/:template_id/associated_courses",
    "url:PUT|/api/v1/courses/:course_id/blueprint_templates/:template_id/update_associations",
    "url:POST|/api/v1/courses/:course_id/blueprint_templates/:template_id/migrations",
    "url:POST|/api/v1/courses/:course_id/content_migrations",
]


def canvas_scopes_missing() -> list[str]:
    have = set(_settings().api_scopes)
    return [] if not have else [s for s in CANVAS_SCOPES if s not in have]


@bp.route("/api/blackbaud/config", methods=["POST"])
@_guard("run")
def save():
    body = request.get_json(silent=True) or {}
    changes = body.get("changes") or {}
    if any(k in changes for k in ("excuse_type_id", "excuse_comment")) and not can_record():
        raise Refusal(403, "Only the people who record attendance choose its excuse.")
    return jsonify({"config": save_config(changes, _me()["name"])})


@bp.route("/api/blackbaud/attendance-choice", methods=["POST"])
@_guard("record")
def save_attendance_choice():
    body = request.get_json(silent=True) or {}
    changes = {k: v for k, v in (body.get("changes") or {}).items() if k in ("excuse_type_id", "excuse_comment")}
    return jsonify({"config": save_config(changes, _me()["name"])})


@bp.route("/api/blackbaud/attendance-switch", methods=["POST"])
@_guard("admin")
def attendance_switch():
    """Insights admins only: allow (or stop) recording planned absences in
    Blackbaud's attendance. Off unless turned on."""
    on = (request.get_json(silent=True) or {}).get("on") is True
    store = _store()
    if store.get(bb.COLLECTION, CONFIG) is None:
        store.put(bb.COLLECTION, CONFIG, {})
    store.update(bb.COLLECTION, CONFIG, lambda d: {**d, "record_attendance": on, "updated_by": _me()["name"],
                                                    "updated_at": _now()})
    return jsonify({"config": config(), "can_record": can_record()})


@bp.route("/api/blackbaud/check", methods=["POST"])
@_guard("run")
def check_access():
    """Setup's "Check access": each read Insights needs, tried once, with
    what to do about any that fail. Nothing is changed anywhere."""
    lines = []
    try:
        r = bb.reader()
    except bb.BlackbaudError as e:
        return jsonify({"lines": [{"label": "Blackbaud connection", "status": "fail", "detail": e.message}]})
    year = _year((request.get_json(silent=True) or {}).get("year"))

    def attempt(label, fn, fix, optional=False):
        try:
            out = fn()
            lines.append({"label": label, "status": "ok", "detail": out})
            return True
        except bb.BlackbaudError as e:
            lines.append({"label": label, "status": "warn" if optional else "fail", "detail": e.message, "fix": fix})
            return False

    def n(count, one, many=None):
        return f"{count} {one if count == 1 else (many or one + 's')}"

    attempt("School levels", lambda: n(len(bb.levels(r)), "level"), "Give Insights' account the SKY API Data Sync role.")
    label = None
    if attempt("School years", lambda: bb.year_label(r, year), "Give Insights' account the Schedule Manager role."):
        label = bb.year_label(r, year)
    if label:
        attempt(f"Terms in {label}", lambda: ", ".join(t["name"] for t in bb.terms(r, label)) or "none yet",
                "Give Insights' account the Schedule Manager role.")
        attempt(f"Class rosters in {label}",
                lambda: n(len(bb.academic_rosters(r, label, config()['levels'])), "section"),
                "Give Insights' account the Schedule Manager (or Academic Group Manager) role.")
        attempt(f"Advisory rosters in {label}",
                lambda: n(len(bb.advisories(r, label, config()['levels'])), "advisory", "advisories"),
                "Give Insights' account the Schedule Manager (or Advisory Group Manager) role.", optional=True)
    def student_ids():
        found = bb.students(r)
        hosts = sum(1 for v in found.values() if v["host_id"])
        sids = sum(1 for v in found.values() if v["student_id"])
        return f"{n(len(found), 'student')}: {hosts} with a host ID, {sids} with a student ID"

    attempt("Students' host and student IDs", student_ids,
            "Only needed if Canvas's SIS user IDs are Blackbaud host or student IDs: give Insights' account the "
            "SKY API Data Sync role.", optional=True)
    attempt("Attendance excuses", lambda: n(len(bb.excuse_types(r)), "excuse"),
            "Give Insights' account the SKY API Basic or a manager role.", optional=True)
    try:
        terms = canvas_terms(_client())
        lines.append({"label": "Canvas terms", "status": "ok", "detail": n(len(terms), "term")})
    except (CanvasError, CanvasAuthError) as e:
        lines.append({"label": "Canvas terms", "status": "fail", "detail": str(e),
                      "fix": "Courses & rosters reads Canvas as you: you need a Canvas admin role, and the API key "
                             "needs the scopes listed on Setup."})
    lines.append({"label": "Blackbaud calls", "status": "ok",
                  "detail": f"This check used {n(r.calls, 'call')}; the subscription allows 25,000 a day."})
    result = {"at": _now(), "by": _me()["name"], "ok": not any(x["status"] == "fail" for x in lines)}
    try:
        _store().put(bb.COLLECTION, ACCESS_CHECK, result)
    except StoreError:
        pass  # the check itself still answered
    return jsonify({"lines": lines, "check": result})


@bp.route("/api/blackbaud/choices")
@_guard("page")
def choices():
    """What Setup offers to choose from: Blackbaud's levels, its terms for the
    year, Canvas's terms, and attendance excuses."""
    year = _year(request.args.get("year"))
    out = {"year": year, "levels": [], "blackbaud_terms": [], "canvas_terms": [], "blueprints": [], "excuses": [],
           "errors": []}
    try:
        r = bb.reader()
        out["levels"] = bb.levels(r)
        label = bb.year_label(r, year)
        out["blackbaud_year"] = label
        dates = term_dates(bb.terms(r, label))
        out["blackbaud_terms"] = list(dates)
        out["term_dates"] = dates
        try:
            out["excuses"] = bb.excuse_types(r)
        except bb.BlackbaudError as e:
            out["errors"].append("Attendance excuses: " + e.message)
    except bb.BlackbaudError as e:
        out["errors"].append(e.message)
    if can_run():
        try:
            out["canvas_terms"] = canvas_terms(_client())
            out["blueprints"] = blueprint_courses(_client())
        except (CanvasError, CanvasAuthError) as e:
            out["errors"].append("Canvas terms: " + str(e))
    return jsonify(out)


def term_dates(terms: list[dict]) -> dict[str, dict]:
    """Each Blackbaud term name (levels can share one) with its first and last day, Full year first: from the
    year's first day to its last."""
    out: dict[str, dict] = {}
    for t in terms:
        if not t["name"]:
            continue
        d = out.setdefault(t["name"], {"begin": "", "end": ""})
        if t["begin"] and (not d["begin"] or t["begin"] < d["begin"]):
            d["begin"] = t["begin"]
        if t["end"] and t["end"] > d["end"]:
            d["end"] = t["end"]
    begins = [d["begin"] for d in out.values() if d["begin"]]
    ends = [d["end"] for d in out.values() if d["end"]]
    return {"Full year": {"begin": min(begins, default=""), "end": max(ends, default="")}, **out}


def canvas_term_name(year: str, name: str) -> str:
    return f"{year} {name}"


def _local(day: str, end: bool) -> str:
    """A day's first (or last) minute in the school's time zone, as Canvas wants it."""
    from datetime import time as clock
    from zoneinfo import ZoneInfo

    at = datetime.combine(date.fromisoformat(day), clock(23, 59) if end else clock(0, 0),
                          ZoneInfo(settings_store.school().timezone))
    return at.isoformat()


@bp.route("/api/blackbaud/terms", methods=["POST"])
@_guard("run")
def make_terms():
    """Make the Canvas terms a school year is missing, from Blackbaud's terms and their dates, as the person
    (Canvas checks they may), and choose them for that year. A term Canvas already has by that name is chosen,
    not made again. Nothing else in Canvas changes."""
    body = request.get_json(silent=True) or {}
    if body.get("confirm") is not True:
        raise Refusal(400, "Confirm first.")
    year = _year(body.get("year"))
    r = bb.reader()
    dates = term_dates(bb.terms(r, bb.year_label(r, year)))
    wanted = [n for n in (body.get("names") or []) if n in dates][:12]
    if not wanted:
        raise Refusal(400, "Choose the Blackbaud terms to make in Canvas.")
    client = _client()
    have = {t["name"].strip().lower(): t["id"] for t in canvas_terms(client)}
    mapping = dict((config().get("terms") or {}).get(year) or {})
    made = []
    for name in wanted:
        title = canvas_term_name(year, name)
        tid = have.get(title.lower())
        if tid is None:
            d = dates[name]
            if not (d["begin"] and d["end"]):
                raise Refusal(409, f"Blackbaud has no dates for {name}, so its Canvas term can't be made yet.")
            got = client.post(f"/accounts/{_account()}/terms", {"enrollment_term[name]": title,
                                                                 "enrollment_term[start_at]": _local(d["begin"], False),
                                                                 "enrollment_term[end_at]": _local(d["end"], True)}) or {}
            tid = got.get("id")
            if not tid:
                raise Refusal(502, f"Canvas didn't return the new term for {name}.")
            made.append(title)
        mapping[name] = int(tid)
    cfg = save_config({"terms": {year: mapping}}, _me()["name"])
    if made:
        settings_store.record("rosters", f"Courses & rosters {year}: made Canvas terms " + ", ".join(made))
    canvas_terms(client)        # the year ribbon keeps the new terms' dates
    return jsonify({"made": made, "config": cfg})


@bp.route("/api/rosters/compare", methods=["POST"])
@_guard("run")
def compare():
    body = request.get_json(silent=True) or {}
    year = _year(body.get("year"))
    sis.forget_cache()  # always what the school's records have now, never a cached read
    plan = build_plan(year, _client(), sis.provider())
    me = _me()
    plan.update(at=_now(), stamp=time.time(), by=me["name"], by_id=me["id"], applied={})
    # What's new since the last compare of this year: rows are named by what
    # they do, so a row with the same id was on the list then too.
    earlier = [r for r in _store().all(RUNS) if r.get("year") == year]
    if earlier:
        last = max(earlier, key=lambda r: r.get("stamp", 0))
        seen = {r["id"] for r in last.get("rows") or []}
        plan["since"] = {"at": last.get("at"), "by": last.get("by")}
        for row in plan["rows"]:
            row["new"] = row["id"] not in seen
    cfg = config()
    if plan["student_id"] and not cfg["student_id"]:
        save_config({"student_id": plan["student_id"]}, "Insights (worked out from Canvas)")
    run_id = _store().create(RUNS, plan)
    # Keep the last few runs.
    runs = sorted(_store().all(RUNS), key=lambda r: r.get("stamp", 0), reverse=True)
    for old in runs[RUNS_KEPT:]:
        _store().delete(RUNS, old["id"])
    w = {"checked_at": time.time(), "year": year, "compared_at": plan["at"], "changed": 0}
    _store().put(bb.COLLECTION, WATCH, w)
    return jsonify({"id": run_id, **plan})


@bp.route("/api/rosters/runs/<run_id>")
@_guard("run")
def run(run_id):
    doc = _store().get(RUNS, run_id)
    if not doc:
        raise Refusal(404, "That comparison is gone. Compare again.")
    return jsonify(doc)


@bp.route("/api/rosters/runs/<run_id>/apply", methods=["POST"])
@_guard("run")
def apply(run_id):
    """Make the ticked changes, in order, for up to APPLY_SECONDS; the page
    calls again while any are left. A change already made is never repeated."""
    doc = _store().get(RUNS, run_id)
    if not doc:
        raise Refusal(404, "That comparison is gone. Compare again.")
    if doc.get("undone_at"):
        raise Refusal(409, "This comparison was undone. Compare again.")
    newest = max(_store().all(RUNS), key=lambda r: r.get("stamp", 0))
    if newest["id"] != run_id:
        raise Refusal(409, "There's a newer comparison. Apply from that one.")
    body = request.get_json(silent=True) or {}
    wanted = {str(x) for x in body.get("rows") or []}
    rows = [r for r in doc["rows"] if r["id"] in wanted]
    applied = dict(doc.get("applied") or {})
    # Each change is tried once; "retry" tries again the ones that didn't work.
    todo = [r for r in rows if r["id"] not in applied or (body.get("retry") and not applied[r["id"]].get("ok"))]
    cfg = config()
    client = _client()
    ctx = {"courses": {}, "sections": {}, "users": {}, "course_by_sis": {}}
    for r in doc["rows"]:  # what earlier Apply calls made
        a = applied.get(r["id"]) or {}
        if not a.get("ok"):
            continue
        if r["kind"] == "course":
            ctx["courses"][r["key"]] = a.get("course_id")
            ctx["course_by_sis"][r["sis_id"]] = a.get("course_id")
        elif r["kind"] in ("section", "link"):
            ctx["sections"][r["lead"]] = a.get("section_id")
        elif r["kind"] == "account":
            ctx["users"][r["bb_id"]] = a.get("user_id")
    if any(r["kind"] == "course" for r in todo):
        for tid in {r["term_id"] for r in todo if r["kind"] == "course"}:
            for c in client.get_all(f"/accounts/{_account()}/courses", {"enrollment_term_id": tid, "per_page": 100}):
                if c.get("sis_course_id"):
                    ctx["course_by_sis"][c["sis_course_id"]] = c["id"]
    by_id = {r["id"]: r for r in doc["rows"]}
    started = time.time()
    done = 0
    results = {}
    for r in todo:
        if time.time() - started > APPLY_SECONDS:
            break
        blocked = [n for n in r.get("needs") or [] if not (applied.get(n) or results.get(n) or {}).get("ok")]
        if blocked and any(n not in wanted for n in blocked):
            need = by_id.get(blocked[0], {})
            results[r["id"]] = {"ok": False, "at": _now(),
                                "message": f"Needs “{need.get('label', 'another change')}” first: tick it too."}
            continue
        try:
            out = _apply_row(r, client, ctx, cfg, doc["year"])
            results[r["id"]] = {"ok": True, "at": _now(), **out}
        except Refusal as e:
            results[r["id"]] = {"ok": False, "at": _now(), "message": e.message}
        except CanvasAuthError:
            raise
        except CanvasError as e:
            results[r["id"]] = {"ok": False, "at": _now(), "message": str(e)}
        done += 1
    me = _me()

    def change(d):
        a = dict(d.get("applied") or {})
        a.update(results)
        d["applied"] = a
        d["applied_by"] = me["name"]
        return d

    doc = _store().update(RUNS, run_id, change)
    left = sum(1 for r in todo if r["id"] not in results)
    made = sum(1 for v in results.values() if v.get("ok"))
    if made:
        settings_store.record("rosters", f"Courses & rosters {doc['year']}: {made} change{'s' if made != 1 else ''} "
                                         f"made in Canvas")
    return jsonify({"applied": doc["applied"], "left": left, "done": done})


@bp.route("/api/rosters/runs/<run_id>/undo", methods=["POST"])
@_guard("run")
def undo(run_id):
    """Undo what a run changed, newest first, for up to APPLY_SECONDS a call."""
    doc = _store().get(RUNS, run_id)
    if not doc:
        raise Refusal(404, "That comparison is gone.")
    applied = doc.get("applied") or {}
    undone = dict(doc.get("undone") or {})
    client = _client()
    started = time.time()
    rows = [r for r in reversed(doc["rows"]) if (applied.get(r["id"]) or {}).get("ok") and r["id"] not in undone]
    for r in rows:
        if time.time() - started > APPLY_SECONDS:
            break
        try:
            undone[r["id"]] = {"ok": True, "what": _undo_row(r, applied[r["id"]], client, doc["year"])}
        except CanvasAuthError:
            raise
        except CanvasError as e:
            undone[r["id"]] = {"ok": False, "what": str(e)}
    left = sum(1 for r in rows if r["id"] not in undone)

    def change(d):
        d["undone"] = undone
        if not left:
            d["undone_at"] = _now()
        return d

    _store().update(RUNS, run_id, change)
    if not left:
        settings_store.record("rosters", f"Courses & rosters {doc['year']}: undid a run")
    return jsonify({"undone": undone, "left": left})


@bp.route("/api/rosters/link", methods=["POST"])
@_guard("run")
def link():
    """Pair a Blackbaud class with a Canvas section by hand, or mark it as
    needing a new section ({"section_id": 0}). Takes effect at the next compare."""
    body = request.get_json(silent=True) or {}
    year = _year(body.get("year"))
    lead = str(body.get("lead") or "")
    if not lead.isdigit():
        raise Refusal(400, "Choose a Blackbaud class.")
    sid = body.get("section_id")

    def change(d):
        m = dict(d.get("map") or {})
        if sid is None:
            m.pop(lead, None)
        elif str(sid) == "0":
            m[lead] = {"new": True}
        else:
            m[lead] = {"section": int(sid), "course": int(body.get("course_id") or 0)}
        d["map"] = m
        return d

    if _store().get(LINKS, year) is None:
        _store().put(LINKS, year, {})
    _store().update(LINKS, year, change)
    settings_store.record("rosters", f"Courses & rosters {year}: paired a class by hand")
    return jsonify({"ok": True})


# --- Telling teachers their new courses are ready ------------------------------------------------------


def _new_courses_by_teacher(doc: dict) -> dict[int, dict]:
    """From what a run made: each teacher added to a new (or newly linked)
    course, and those courses, with where their content came from."""
    applied = doc.get("applied") or {}
    ok = {r["id"]: r for r in doc["rows"] if (applied.get(r["id"]) or {}).get("ok")}
    course_of_key, made = {}, {}
    for r in ok.values():
        if r["kind"] == "course":
            cid = applied[r["id"]].get("course_id")
            course_of_key[r["key"]] = cid
            made[cid] = {"id": cid, "name": r["name"], "content": "empty"}
    for r in ok.values():
        if r["kind"] == "section":
            cid = applied[r["id"]].get("course_id")
            course_of_key.setdefault(r["key"], cid)
    synced = {r["blueprint_id"] for r in ok.values() if r["kind"] == "sync"}
    for r in ok.values():
        if r["kind"] in ("blueprint", "copy"):
            cid = applied[r["id"]].get("course_id")
            entry = made.setdefault(cid, {"id": cid, "name": r.get("name", ""), "content": "empty"})
            if r["kind"] == "copy":
                entry["content"] = f"copied from “{r.get('source', '')}” (it can take a few minutes to arrive)"
            else:
                bp = r.get("blueprint") or r["blueprint_id"]
                entry["content"] = (f"linked to the blueprint “{bp}”, whose content is on its way" if r["blueprint_id"] in synced
                                    else f"linked to the blueprint “{bp}”; its content arrives when the blueprint is next synced")
    out: dict[int, dict] = {}
    for r in ok.values():
        if r["kind"] != "teacher":
            continue
        cid = applied[r["id"]].get("course_id")
        if cid not in made:
            continue
        t = out.setdefault(int(r["user_id"]), {"id": int(r["user_id"]), "name": r.get("name", ""), "courses": []})
        if all(c["id"] != cid for c in t["courses"]):
            t["courses"].append(made[cid])
    return out


@bp.route("/api/rosters/runs/<run_id>/teachers", methods=["POST"])
@_guard("run")
def tell_teachers(run_id):
    """One message to each teacher with new courses from this run: which,
    a link to each, and where its content came from. Without "confirm",
    what would be sent; a teacher is told once per run."""
    doc = _store().get(RUNS, run_id)
    if not doc:
        raise Refusal(404, "That comparison is gone.")
    told = doc.get("told") or {}
    base = _settings().canvas_base_url
    year = doc["year"]
    messages = []
    for t in _new_courses_by_teacher(doc).values():
        if str(t["id"]) in told:
            continue
        lines = "\n".join(f"- {c['name']}: {base}/courses/{c['id']} ({c['content']})" for c in t["courses"])
        body = (f"Your Canvas course{'s' if len(t['courses']) != 1 else ''} for {year} "
                f"{'are' if len(t['courses']) != 1 else 'is'} ready, with your students from Blackbaud:\n\n{lines}\n\n"
                "They're unpublished until you publish them. Changes to the class lists in Blackbaud come to Canvas "
                "whenever the registrar brings Canvas up to date in Insights.")
        messages.append({"teacher_id": t["id"], "teacher": t["name"], "subject": f"Your Canvas courses for {year}",
                         "body": body, "courses": len(t["courses"])})
    if not (request.get_json(silent=True) or {}).get("confirm"):
        return jsonify({"messages": messages, "already": len(told)})
    from . import notify

    client = _client()
    sent = notify.deliver(client, [(m["teacher_id"], m["subject"], m["body"], None) for m in messages])
    now = _now()

    def change(d):
        t = dict(d.get("told") or {})
        for tid in sent:
            t[str(tid)] = now
        d["told"] = t
        return d

    _store().update(RUNS, run_id, change)
    return jsonify({"sent": len(sent), "of": len(messages)})


# --- Home: has Blackbaud changed since the last compare? ------------------------------------------------


@bp.route("/api/rosters/check", methods=["POST"])
def check():
    """Home calls this after it's drawn, for the people who run Courses &
    rosters: at most every few hours, one call per school level asks
    Blackbaud which class rosters changed since the last compare."""
    from .desk import _csrf_ok

    if not (session.get("user") and session.get("desk")) or session.get("student") or not sis.on() or not can_run():
        return jsonify({"flagged": False})
    if not _csrf_ok():
        return jsonify({"error": "csrf", "message": "Reload the page and try again."}), 400
    w = _store().get(bb.COLLECTION, WATCH) or {}
    if not w.get("compared_at") or time.time() - float(w.get("checked_at") or 0) < RECHECK:
        return jsonify({"flagged": False})
    try:
        sis.forget_cache()
        p = sis.provider()
        changed = p.changed_since(p.year_label(w["year"]), w["compared_at"], config()["levels"])
    except sis.SisError as e:
        current_app.logger.info("rosters check: %s", e.message)
        return jsonify({"flagged": False})
    _store().put(bb.COLLECTION, WATCH, {**w, "checked_at": time.time(), "changed": changed})
    return jsonify({"flagged": changed > 0 and not w.get("changed")})


def home_items() -> list[dict]:
    """Store reads only, for Home."""
    if not sis.on() or session.get("student") or not can_run():
        return []
    w = _store().get(bb.COLLECTION, WATCH) or {}
    if not w.get("changed"):
        return []
    n = int(w["changed"])
    return [{"area": "rosters", "kind": "staff", "href": "/blackbaud#rosters",
             "title": f"Blackbaud class rosters changed ({w.get('year', '')})",
             "detail": f"{n} section{'s' if n != 1 else ''} changed in Blackbaud since the last compare. "
                       "Compare to see what that means for Canvas."}]
