"""4-year planner: each student's path to graduation.

Students see what they've taken (read from their Canvas courses), what
they're taking now, and plan the years ahead from the school's course list;
advisors approve each year's plan. Course requests still happen in the SIS
(the school information system): this is the planning and tracking, not registration.

Credits count toward the graduation requirements (set by curriculum leads,
starting from the family handbook's): each course credit goes to its subject
until that subject is met, and anything beyond goes to electives. Things
Canvas doesn't know are recorded by the people named for the planner on the
Settings page: transfer credit, PE activities (hours become credit), service
learning hours, health, waivers, and corrections to a course's subject or
credit.

Who sees what: a student sees only their own plan; advisors (named on the
Settings page) see every student and approve plans; people named for the
planner also record credits and change the requirements; Canvas admins can
do everything and read every student's courses from Canvas at once. Other
staff and students can't open anyone else's plan.

Sample plans: advisors can make plans that aren't anyone's (a transfer into
10th grade, say), to plan out with a family what the years could look like.
They have negative ids, live in their own collection (planner_samples) so
nothing that reads students sees them, and never send anything.

Storage: one Firestore document per student (planner_students), and one for
the requirements and course list (planner_meta/config). Nothing about grades
is read or kept: a course counts when its term is over, unless someone marks
it "no credit".
"""

from __future__ import annotations

import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

from flask import Blueprint, current_app, jsonify, render_template, request, session, url_for

from . import settings_store
from .canvas import CanvasAuthError, CanvasClient, CanvasError, CanvasPermissionError
from .oauth import clear_token, current_token
from .settings_store import school as school_settings
from .sources import parse_time
from .store import StoreError, new_id

bp = Blueprint("planner", __name__)

STUDENTS = "planner_students"
SAMPLES = "planner_samples"  # sample plans for families (negative ids), see is_sample
META = "planner_meta"
STALE = 6 * 3600
PARALLEL = 6
MAX_TEXT = 1000
HISTORY_KEEP = 200

# Typical graduation requirements, as a starting point; people named for the planner change them.
# "core" requirements (the academic core) show first; the rest (art, PE, health
# and the like) show apart from them.
DEFAULT_REQUIREMENTS = [
    {"id": "english", "name": "English", "credits": 4, "core": True},
    {"id": "language", "name": "Language", "credits": 2, "note": "One credit at level 3 or higher",
     "level_min": 3, "level_credits": 1, "core": True},
    {"id": "math", "name": "Math", "credits": 3, "core": True},
    {"id": "science", "name": "Science", "credits": 3, "note": "Two credits lab-based", "lab_credits": 2, "core": True},
    {"id": "history", "name": "History", "credits": 3, "core": True},
    {"id": "art", "name": "Art", "credits": 1},
    {"id": "health", "name": "Health", "credits": 0.5},
    {"id": "pe", "name": "Physical education", "credits": 1.5, "note": "30 hours of a class or sport is half a credit"},
    {"id": "interdisciplinary", "name": "Interdisciplinary", "credits": 1, "note": "From intensives"},
    {"id": "electives", "name": "Electives", "credits": 5, "note": "Any department, or approved outside courses"},
]
DEFAULT_RULES = {
    "service_hours_per_year": 10,
    "pe_hours_per_half_credit": 30,
    # A student's class year from their school email, e.g. chloes28@ -> 2028.
    "class_year_pattern": r"(\d{2})@",
    # Which subject a course code belongs to, tried in order.
    "subjects": [
        {"pattern": r"^E\d", "subject": "english"},
        {"pattern": r"^L(\d)", "subject": "language"},
        {"pattern": r"^M\d", "subject": "math"},
        {"pattern": r"^S\d", "subject": "science", "lab": True},
        {"pattern": r"^(SHW|W\s?\d)", "subject": "health"},
        {"pattern": r"^H\d", "subject": "history"},
        {"pattern": r"^(A|AD)\s?\d", "subject": "art"},
        {"pattern": r"^ID\s?\d", "subject": "interdisciplinary"},
    ],
}
RECORD_KINDS = {
    "transfer": "Transfer or outside credit",
    "pe": "PE activity",
    "service": "Service learning",
    "credit": "Other credit",
    "goa": "Global Online Academy course",
    "summer": "Summer course",
    "waiver": "Waiver",
}
PROVIDERS = {"goa": "GOA"}  # courses taken outside the school's own Canvas
DEFAULT_CORE = {r["id"] for r in DEFAULT_REQUIREMENTS if r.get("core")}


class Refusal(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


# --- Plumbing ---------------------------------------------------------------------


def _settings():
    return current_app.config["SETTINGS"]


def _store():
    return current_app.extensions["request_store"]


def _now() -> datetime:
    clock = current_app.extensions.get("clock")
    return clock() if clock else datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _today() -> date:
    return _now().astimezone(ZoneInfo(school_settings().timezone)).date()


def year_label(first: int) -> str:
    return f"{first}-{str(first + 1)[-2:]}"


def year_of(d: date) -> int:
    """The first calendar year of the school year containing d."""
    start = school_settings().year_start_month
    return d.year if d.month >= start else d.year - 1


def _client() -> CanvasClient:
    token = current_token()
    if token is None:
        raise CanvasAuthError("no token", 401)
    s = _settings()
    return CanvasClient(s.canvas_base_url, token, current_app.extensions["http"],
                        sleep=current_app.extensions.get("sleep") or time.sleep)


def _me() -> dict:
    user = session.get("user") or {}
    uid = str(user.get("canvas_user_id") or "")
    return {"id": int(uid) if uid.isdigit() else 0, "name": user.get("name", ""),
            "email": (user.get("email") or "").lower()}


def _text(value, limit: int = MAX_TEXT) -> str:
    return str(value or "").replace("\r\n", "\n").strip()[:limit]


def _num(value, lo: float, hi: float, what: str) -> float:
    try:
        n = float(value)
    except (TypeError, ValueError):
        raise Refusal(400, f"{what} should be a number.")
    if not lo <= n <= hi:
        raise Refusal(400, f"{what} should be between {lo:g} and {hi:g}.")
    return round(n * 4) / 4  # quarter credits at most


def _error(status: int, code: str, message: str, **extra):
    return jsonify({"error": code, "message": message, **extra}), status


# --- Who can do what ----------------------------------------------------------------


def access() -> dict:
    admin = settings_store.is_admin()
    me = _me()["id"]
    editor = admin or settings_store.can_edit("planner")
    advisor = editor or (me > 0 and me in settings_store.editor_ids("advisors"))
    # Advisors see every student unless the school limits them to their own.
    all_students = editor or (advisor and school_settings().advisors_see_all)
    return {"admin": admin, "editor": editor, "advisor": advisor, "me": me, "all": all_students}


def _people(v) -> list[dict]:
    """A student's advisors as a list (one advisor was once saved on its own)."""
    if isinstance(v, dict):
        v = [v]
    return [{"id": int(a["id"]), "name": a.get("name", "")} for a in v or [] if isinstance(a, dict) and a.get("id")]


def advisees() -> dict[str, list[dict]]:
    """Who advises whom: {student id: [{"id", "name"}, ...]}, set on the
    Settings page (the school's information system is where advisories
    really live). A student can have more than one advisor."""
    m = (_store().get(META, "advisees") or {}).get("map") or {}
    return {sid: _people(v) for sid, v in m.items() if _people(v)}


def advisors_of(student_id: int) -> list[dict]:
    return advisees().get(str(student_id)) or []


def advisor_of(student_id: int) -> dict | None:
    """All of a student's advisors in one: "name" reads "Riley Advisor and
    Sam Rivera"; "ids" lists them all."""
    people = advisors_of(student_id)
    if not people:
        return None
    from .notify import join

    return {"id": people[0]["id"], "ids": [a["id"] for a in people], "name": join([a["name"] for a in people]),
            "people": people}


def advises(me: int, student_id: int) -> bool:
    return any(a["id"] == me for a in advisors_of(student_id))


def my_advisees(me: int) -> set[int]:
    return {int(sid) for sid, people in advisees().items() if any(a["id"] == me for a in people)}


def is_sample(student_id: int) -> bool:
    return student_id < 0


def _coll(student_id: int) -> str:
    return SAMPLES if is_sample(student_id) else STUDENTS


def _can_see(acc: dict, student_id: int) -> bool:
    if is_sample(student_id):
        return acc["advisor"]
    if acc["me"] > 0 and acc["me"] == student_id:
        return True
    if acc["all"]:
        return True
    return acc["advisor"] and student_id in my_advisees(acc["me"])


def _guard(fn):
    def wrapper(*args, **kwargs):
        if not (session.get("user") and session.get("desk")):
            return _error(403, "forbidden", "Open Insights from Canvas first.")
        if request.method != "GET":
            from .desk import _csrf_ok

            if not _csrf_ok():
                return _error(400, "csrf", "Reload the page and try again.")
        try:
            return fn(access(), *args, **kwargs)
        except Refusal as e:
            return _error(e.status, "refused", e.message)
        except CanvasAuthError:
            clear_token()
            return _error(401, "reauth", "Canvas needs you to sign in again.",
                          reauth_url=url_for("oauth.start", next="planner"))
        except CanvasPermissionError as e:
            current_app.logger.warning("planner: %s", e)
            return _error(403, "forbidden", "Canvas didn't allow that. " + str(e))
        except CanvasError as e:
            current_app.logger.warning("planner: %s", e)
            return _error(502, "canvas", "Canvas didn't respond as expected. Try again in a minute.")
        except StoreError as e:
            current_app.logger.error("planner store: %s", e)
            return _error(503, "store", "Couldn't save or read plans just now. Try again in a minute.")

    wrapper.__name__ = fn.__name__
    return wrapper


# --- The requirements and the course list ---------------------------------------------


def _default_requirements() -> list[dict]:
    notes = dict(school_settings().planner_notes)
    return [{**r, "note": notes.get(r["id"], r.get("note", ""))} for r in DEFAULT_REQUIREMENTS]


def _with_core(reqs: list[dict]) -> list[dict]:
    """Requirements saved before the academic core was marked: the usual
    core subjects are core."""
    return [r if "core" in r else {**r, "core": r.get("id") in DEFAULT_CORE} for r in reqs]


def config() -> dict:
    doc = _store().get(META, "config") or {}
    rules = {**DEFAULT_RULES, **(doc.get("rules") or {})}
    return {
        "requirements": _with_core(doc.get("requirements") or _default_requirements()),
        # {code, name, subject, credits, lab, level, offered, before_entry, note, after, provider}
        "catalog": doc.get("catalog") or [],
        "rules": rules,
        "updated_by": doc.get("updated_by", ""),
        "updated_at": doc.get("updated_at", ""),
    }


def classify(code: str, name: str, cfg: dict) -> dict:
    """A course's subject, level and lab flag: the course list first, then
    the code rules. Unknown courses count as electives."""
    for c in cfg["catalog"]:
        if c.get("code") and c["code"].lower() == (code or "").lower():
            return {"subject": c.get("subject") or "electives", "lab": bool(c.get("lab")),
                    "level": c.get("level"), "credits": c.get("credits")}
    for rule in cfg["rules"].get("subjects") or []:
        try:
            m = re.search(rule["pattern"], code or "", re.I)
        except re.error:
            continue
        if m:
            level = None
            if rule["subject"] == "language" and m.groups() and (m.group(1) or "").isdigit():
                level = int(m.group(1))
            return {"subject": rule["subject"], "lab": bool(rule.get("lab")), "level": level, "credits": None}
    return {"subject": "electives", "lab": False, "level": None, "credits": None}


def term_credits(term_name: str, start: date | None, end: date | None) -> float:
    """A year-long course is a credit; a semester or shorter one is half."""
    t = (term_name or "").lower()
    if any(w in t for w in ("semester", "fall", "spring", "winter", "quarter", "trimester", "summer")):
        return 0.5
    if start and end and (end - start).days < 200:
        return 0.5
    return 1.0


def before_entry(cfg: dict) -> list[dict]:
    """Courses students take before they join (Algebra 1, say): the school
    doesn't give credit for them and Canvas doesn't have them, so they're never
    offered, and everyone counts as having taken them when the planner works
    out what comes next."""
    return [{"code": c["code"], "name": c.get("name") or c["code"], "subject": c.get("subject") or "electives"}
            for c in cfg["catalog"] if c.get("code") and c.get("before_entry")]


def catalog(cfg: dict) -> list[dict]:
    """What students can plan: the course list leads keep, plus every course
    in this year's scope & sequence, without duplicates. Courses not offered,
    or taken before joining, are left out."""
    from .curriculum import EVIDENCE, current_year

    out: dict[str, dict] = {}
    try:
        evidence = _store().query(EVIDENCE, "year", "==", current_year())
    except StoreError:
        evidence = []
    for e in evidence:
        code = e.get("code") or ""
        if not code or code.lower() in out:
            continue
        info = classify(code, e.get("name", ""), cfg)
        out[code.lower()] = {"code": code, "name": e.get("name") or code, "subject": info["subject"],
                             "credits": info["credits"] or term_credits(e.get("term", ""), None, None),
                             "lab": info["lab"], "level": info["level"], "note": "", "after": [], "provider": ""}
    for c in cfg["catalog"]:
        if not c.get("code"):
            continue
        if c.get("offered") is False or c.get("before_entry"):
            out.pop(c["code"].lower(), None)
            continue
        out[c["code"].lower()] = {"code": c["code"], "name": c.get("name") or c["code"],
                                  "subject": c.get("subject") or "electives", "credits": float(c.get("credits") or 1),
                                  "lab": bool(c.get("lab")), "level": c.get("level"), "note": c.get("note", ""),
                                  "after": c.get("after") or [], "provider": c.get("provider") or ""}
    return sorted(out.values(), key=lambda c: (c["subject"], c["code"]))


# --- Students' courses from Canvas -------------------------------------------------------


def _student_courses(client: CanvasClient, who: str) -> list[dict]:
    """Every course this person is (or was) a student in, with its term."""
    seen: dict[int, dict] = {}
    for state in ("active", "completed"):
        for c in client.get_all(f"/users/{who}/courses", {"enrollment_state": state, "include[]": ["term"],
                                                           "per_page": 100}):
            if c.get("id") in seen:
                continue
            if not any(e.get("type") in ("student", "StudentEnrollment") for e in c.get("enrollments") or []):
                continue
            term = c.get("term") or {}
            start, end = parse_time(term.get("start_at")), parse_time(term.get("end_at"))
            if not start and not end:
                continue  # the undated default term: sandboxes, not classes
            # A course's own dates, when it has them (a fall semester course
            # in a year-long term), say when it's really running.
            cstart, cend = parse_time(c.get("start_at")), parse_time(c.get("end_at"))
            seen[c["id"]] = {
                "course_id": c["id"], "code": c.get("course_code") or "", "name": c.get("name") or "",
                "term": term.get("name") or "",
                "start": start.date().isoformat() if start else "",
                "end": end.date().isoformat() if end else "",
                "course_start": cstart.date().isoformat() if cstart else "",
                "course_end": cend.date().isoformat() if cend else "",
                "completed": state == "completed",
            }
    return sorted(seen.values(), key=lambda c: (c["start"] or c["end"], c["code"]))


def _not_current_courses() -> set[int]:
    """Courses an admin said don't count (Settings > Insights admins > Former
    students), such as a Health course students are never taken out of."""
    try:
        return set(school_settings().not_current_courses)
    except RuntimeError:  # outside the app
        return set()


def active_course(c: dict, today: date) -> bool:
    """A course the student is in right now: not concluded, and its term
    (and its own dates, if it has them) cover today."""
    if c.get("completed"):
        return False
    if c.get("course_id") and int(c["course_id"]) in _not_current_courses():
        return False
    for lo, hi in ((c.get("start"), c.get("end")), (c.get("course_start"), c.get("course_end"))):
        if lo and date.fromisoformat(lo) > today:
            return False
        if hi and date.fromisoformat(hi) < today:
            return False
    return True


def is_current(doc_or_courses, today: date) -> bool:
    """A current student: in at least one active course, and not marked by an
    admin as having left (for someone Canvas still has enrolled)."""
    if isinstance(doc_or_courses, dict) and doc_or_courses.get("left_on") and doc_or_courses["left_on"] <= today.isoformat():
        return False
    courses = doc_or_courses.get("history") if isinstance(doc_or_courses, dict) else doc_or_courses
    return any(active_course(c, today) for c in courses or [])


def _class_of(email: str, cfg: dict) -> int | None:
    try:
        m = re.search(cfg["rules"].get("class_year_pattern") or "", email or "", re.I)
    except re.error:
        return None
    if m and m.groups() and (m.group(1) or "").isdigit():
        n = int(m.group(1))
        return 2000 + n if n < 100 else n
    return None


def _save_history(student_id: int, name: str, email: str, courses: list[dict]) -> dict:
    store = _store()
    doc_id = str(student_id)
    now = _iso(_now())
    if store.get(STUDENTS, doc_id) is None:
        store.put(STUDENTS, doc_id, {"student_id": student_id, "name": name, "email": email, "plans": {},
                                     "records": [], "overrides": {}, "notes": [], "log": []})

    def change(doc):
        doc["history"] = courses
        doc["fetched_at"] = now
        if name:
            doc["name"] = name
        if email:
            doc["email"] = email
        return doc

    return store.update(STUDENTS, doc_id, change)


def refresh_self() -> dict:
    me = _me()
    courses = _student_courses(_client(), "self")
    return _save_history(me["id"], me["name"], me["email"], courses)


def refresh_student(student_id: int) -> dict:
    """Read one student's courses as an admin."""
    client = _client()
    profile = client.get(f"/users/{student_id}/profile") or {}
    courses = _student_courses(client, str(student_id))
    return _save_history(student_id, profile.get("name") or "",
                         (profile.get("primary_email") or profile.get("login_id") or "").lower(), courses)


def refresh_everyone() -> dict:
    """Every current student, read from Canvas as an admin."""
    s = _settings()
    account = session["desk"]["account_id"]
    client = _client()
    students = client.get_all(f"/accounts/{account}/users", {"enrollment_type": "student", "per_page": 100,
                                                             "include[]": ["email"]})
    token, http = current_token(), current_app.extensions["http"]
    sleep = current_app.extensions.get("sleep") or time.sleep

    def one(u):
        c = CanvasClient(s.canvas_base_url, token, http, sleep=sleep)
        return _student_courses(c, str(u["id"]))

    done, skipped, not_current = 0, [], 0
    today = _today()
    with ThreadPoolExecutor(max_workers=PARALLEL) as pool:
        futures = [(u, pool.submit(one, u)) for u in students]
        for u, fut in futures:
            try:
                courses = fut.result()
            except CanvasAuthError:
                raise
            except CanvasError:
                skipped.append(u.get("name") or str(u["id"]))
                continue
            if not is_current(courses, today):
                not_current += 1  # graduated, left, or not in a class right now
                continue
            if courses:
                _save_history(int(u["id"]), u.get("name") or "", (u.get("email") or u.get("login_id") or "").lower(),
                              courses)
                done += 1
    return {"students": done, "skipped": skipped, "not_current": not_current}


# --- Adding it all up ---------------------------------------------------------------------


STATUS_ORDER = {"earned": 0, "current": 1, "planned": 2}


def summarize(doc: dict, cfg: dict) -> dict:
    """The student's four years and where they stand on each requirement."""
    reqs = [dict(r) for r in cfg["requirements"]]
    by_id = {r["id"]: r for r in reqs}
    rules = cfg["rules"]
    today = _today()
    this_year = year_of(today)
    class_of = doc.get("class_of") or _class_of(doc.get("email", ""), cfg)
    first_year = (class_of - 4) if class_of else None
    entered = int(doc.get("entered_grade") or 9)

    # Courses from Canvas, sorted into school years and grades.
    overrides = doc.get("overrides") or {}
    items = []
    for c in doc.get("history") or []:
        start = date.fromisoformat(c["start"]) if c.get("start") else None
        end = date.fromisoformat(c["end"]) if c.get("end") else None
        yr = year_of(start or end)
        info = classify(c.get("code", ""), c.get("name", ""), cfg)
        o = overrides.get(str(c["course_id"])) or {}
        credits = o.get("credits") if o.get("credits") is not None else (info["credits"] or term_credits(c.get("term", ""), start, end))
        status = "earned" if (c.get("completed") or (end and end < today)) else "current"
        items.append({"id": f"c{c['course_id']}", "course_id": c["course_id"], "code": c.get("code", ""),
                      "name": c.get("name", ""), "term": c.get("term", ""), "year": yr,
                      "subject": o.get("subject") or info["subject"], "lab": bool(o.get("lab", info["lab"])),
                      "level": o.get("level", info["level"]), "credits": float(credits),
                      "status": "none" if o.get("no_credit") else status, "source": "canvas",
                      "no_credit": bool(o.get("no_credit")), "note": o.get("note", "")})
    # Planned courses, for years that haven't started yet (and this year's
    # second semester, if a student plans one).
    taken_codes = {(i["code"] or "").lower() for i in items}
    plans = doc.get("plans") or {}
    for label, plan in plans.items():
        try:
            yr = int(label[:4])
        except ValueError:
            continue
        for p in plan.get("courses") or []:
            if yr <= this_year and (p.get("code") or "").lower() in taken_codes:
                continue  # it's in Canvas now
            info = classify(p.get("code", ""), p.get("name", ""), cfg)
            items.append({"id": p.get("id") or new_id(), "code": p.get("code", ""), "name": p.get("name", ""),
                          "year": yr, "subject": p.get("subject") or info["subject"],
                          "lab": bool(p.get("lab", info["lab"])), "level": p.get("level", info["level"]),
                          "credits": float(p.get("credits") or info["credits"] or 1), "status": "planned",
                          "source": "plan", "note": p.get("note", ""), "provider": p.get("provider", ""),
                          "summer": bool(p.get("summer")), "where": p.get("where", ""), "auto": bool(p.get("auto"))})
    # Records: transfer and other credit, PE, service, waivers.
    service_by_year: dict[int, float] = {}
    pe_hours = 0.0
    waived: dict[str, float] = {}
    for r in doc.get("records") or []:
        kind = r.get("kind")
        yr = r.get("year")
        if kind == "service":
            service_by_year[int(yr or this_year)] = service_by_year.get(int(yr or this_year), 0) + float(r.get("hours") or 0)
        elif kind == "pe":
            pe_hours += float(r.get("hours") or 0)
            items.append({"id": r["id"], "code": "", "name": r.get("title") or "PE", "year": int(yr or this_year),
                          "subject": "pe", "lab": False, "level": None,
                          "credits": round(float(r.get("hours") or 0) / float(rules["pe_hours_per_half_credit"]) * 0.5 * 4) / 4,
                          "status": "earned", "source": "record", "record": True, "note": r.get("note", ""),
                          "hours": float(r.get("hours") or 0)})
        elif kind == "waiver":
            waived[r.get("subject")] = waived.get(r.get("subject"), 0) + float(r.get("credits") or 0)
        elif kind in ("transfer", "credit", "goa", "summer"):
            items.append({"id": r["id"], "code": r.get("code", ""), "name": r.get("title") or RECORD_KINDS[kind],
                          "year": int(yr) if yr else (first_year or this_year), "subject": r.get("subject") or "electives",
                          "lab": bool(r.get("lab")), "level": r.get("level"), "credits": float(r.get("credits") or 0),
                          "status": "earned", "source": "record", "record": True, "kind": kind,
                          "note": r.get("note", ""), "school": r.get("school", ""),
                          "provider": "goa" if kind == "goa" else ""})

    # Fill each requirement, earned first; extra credit becomes electives.
    fill = {r["id"]: {"earned": 0.0, "current": 0.0, "planned": 0.0} for r in reqs}
    fill.setdefault("electives", {"earned": 0.0, "current": 0.0, "planned": 0.0})
    level_ok = {"earned": 0.0, "current": 0.0, "planned": 0.0}
    lab_ok = {"earned": 0.0, "current": 0.0, "planned": 0.0}
    for it in sorted(items, key=lambda i: (STATUS_ORDER.get(i["status"], 9), i["year"])):
        if it["status"] not in STATUS_ORDER:
            continue
        subj = it["subject"] if it["subject"] in fill else "electives"
        need = max(0.0, float(by_id.get(subj, {}).get("credits", 0)) - waived.get(subj, 0))
        have = sum(fill[subj].values())
        into = min(it["credits"], max(0.0, need - have)) if subj != "electives" else it["credits"]
        fill[subj][it["status"]] += into
        rest = it["credits"] - into
        if rest > 0 and subj not in ("pe", "health"):
            fill["electives"][it["status"]] += rest
            it["counts_as"] = "electives"
        if subj == "language" and (it.get("level") or 0) >= int(by_id.get("language", {}).get("level_min") or 99):
            level_ok[it["status"]] += it["credits"]
        if subj == "science" and it.get("lab"):
            lab_ok[it["status"]] += it["credits"]

    requirements = []
    total_req = total_earned = total_current = total_planned = 0.0
    for r in reqs:
        need = max(0.0, float(r.get("credits") or 0) - waived.get(r["id"], 0))
        f = fill.get(r["id"], {"earned": 0, "current": 0, "planned": 0})
        earned, current, planned = (min(need, f["earned"]), min(max(0, need - f["earned"]), f["current"]),
                                    min(max(0, need - f["earned"] - f["current"]), f["planned"]))
        checks = []
        if r.get("level_credits"):
            got = level_ok["earned"] + level_ok["current"] + level_ok["planned"]
            checks.append({"label": r.get("note") or "Level requirement", "met": got >= float(r["level_credits"]),
                           "state": "earned" if level_ok["earned"] >= float(r["level_credits"]) else
                           ("current" if level_ok["earned"] + level_ok["current"] >= float(r["level_credits"]) else
                            ("planned" if got >= float(r["level_credits"]) else "missing"))})
        if r.get("lab_credits"):
            got = lab_ok["earned"] + lab_ok["current"] + lab_ok["planned"]
            checks.append({"label": r.get("note") or "Lab requirement", "met": got >= float(r["lab_credits"]),
                           "state": "earned" if lab_ok["earned"] >= float(r["lab_credits"]) else
                           ("current" if lab_ok["earned"] + lab_ok["current"] >= float(r["lab_credits"]) else
                            ("planned" if got >= float(r["lab_credits"]) else "missing"))})
        missing = max(0.0, need - earned - current - planned)
        requirements.append({"id": r["id"], "name": r["name"], "credits": need, "note": r.get("note", ""),
                             "core": bool(r.get("core")),
                             "waived": waived.get(r["id"], 0), "earned": earned, "current": current,
                             "planned": planned, "missing": missing, "checks": checks})
        total_req += need
        total_earned += earned
        total_current += current
        total_planned += planned

    # Service learning: so many hours each year enrolled.
    per_year = float(rules["service_hours_per_year"])
    years = []
    if first_year:
        for g in range(entered, 13):
            years.append(first_year + (g - 9))
    service = [{"year": year_label(y), "grade": 9 + (y - first_year) if first_year else None,
                "hours": service_by_year.get(y, 0.0), "needed": per_year,
                "past": y < this_year, "current": y == this_year} for y in years]
    service_needed = per_year * len(years)
    service_done = sum(min(per_year, s["hours"]) for s in service)

    # The four columns, each in the order of the requirements: the academic
    # core first, then everything else (art, PE, health...).
    order = {r["id"]: n for n, r in enumerate(reqs)}
    core = {r["id"] for r in reqs if r.get("core")}
    for it in items:
        it["core"] = it["subject"] in core
    columns = []
    for g in range(9, 13):
        yr = (first_year + g - 9) if first_year else this_year + (g - 12)
        col_items = sorted([i for i in items if i["year"] == yr],
                           key=lambda i: (not i.get("summer"), not i["core"], STATUS_ORDER.get(i["status"], 9), order.get(i["subject"], 99),
                                          i["code"], i["name"]))
        plan = plans.get(year_label(yr)) or {}
        columns.append({
            "grade": g, "year": year_label(yr), "when": "past" if yr < this_year else ("now" if yr == this_year else "future"),
            "items": col_items, "credits": sum(i["credits"] for i in col_items if i["status"] in STATUS_ORDER),
            "plan": {"status": plan.get("status") or ("" if yr < this_year else "draft"), "note": plan.get("note", ""),
                     "decided_by": plan.get("decided_by", ""), "decided_at": plan.get("decided_at", ""),
                     "submitted_at": plan.get("submitted_at", ""), "no_flow": plan.get("no_flow") or []},
            "before_entry": g < entered,
        })
    other = [i for i in items if first_year and not (first_year <= i["year"] <= first_year + 3)]

    gaps = [r for r in requirements if r["missing"] > 0] + \
           [{"id": r["id"] + "-check", "name": r["name"] + ": " + c["label"][:1].lower() + c["label"][1:]} for r in requirements for c in r["checks"] if not c["met"]]
    awaiting = [c["year"] for c in columns if c["plan"]["status"] == "submitted"]
    return {
        "student": {"id": doc.get("student_id"), "name": doc.get("name", ""), "class_of": class_of,
                    "class_of_set": bool(doc.get("class_of")), "entered_grade": entered,
                    "fetched_at": doc.get("fetched_at", "")},
        "columns": columns,
        "other": other,
        "requirements": requirements,
        "totals": {"required": total_req, "earned": total_earned, "current": total_current,
                   "planned": total_planned},
        "service": {"years": service, "needed": service_needed, "done": service_done},
        "pe_hours": pe_hours,
        "records": doc.get("records") or [],
        "notes": doc.get("notes") or [],
        "gaps": [{"id": g["id"], "name": g["name"], "missing": g.get("missing")} for g in gaps],
        "awaiting": awaiting,
        "on_track": not gaps,
    }


def list_row(doc: dict, cfg: dict) -> dict:
    s = summarize(doc, cfg)
    this_year = year_of(_today())
    nxt = year_label(this_year + 1)
    col = next((c for c in s["columns"] if c["year"] == nxt), None)
    planned = bool(col and any(i["source"] == "plan" for i in col["items"]))
    return {"senior": s["student"]["class_of"] == this_year + 1,
            "next_year": nxt if col else "", "next_status": (col["plan"]["status"] if planned else "none") if col else "",
            "gap_names": [g["name"] for g in s["gaps"]],
            "id": s["student"]["id"], "name": s["student"]["name"], "class_of": s["student"]["class_of"],
            "advisor": (advisor_of(s["student"]["id"]) or {}).get("name", ""),
            "advisor_ids": (advisor_of(s["student"]["id"]) or {}).get("ids", []),
            "totals": s["totals"], "gaps": len(s["gaps"]), "awaiting": s["awaiting"], "on_track": s["on_track"],
            "service": s["service"], "fetched_at": s["student"]["fetched_at"],
            "bricks": [{"id": r["id"], "earned": r["earned"], "current": r["current"], "planned": r["planned"],
                        "missing": r["missing"]} for r in s["requirements"]]}


# --- Pages ---------------------------------------------------------------------------------


@bp.route("/planner")
def page():
    if not (session.get("user") and session.get("desk")):
        return render_template("message.html", title="Open Insights from Canvas",
                               message="Open Insights from the left-hand menu in Canvas, then choose 4-year plan."), 401
    from .desk import csrf_token

    from . import spa

    return spa.page("planner", "4-year plan") or render_template("planner.html", school_name=school_settings().name, csrf=csrf_token())


def _student_doc(student_id: int) -> dict:
    doc = _store().get(_coll(student_id), str(student_id))
    if doc is None and is_sample(student_id):
        raise Refusal(404, "That sample plan has been deleted.")
    if doc is None:
        raise Refusal(404, "There's no plan for that student yet. It starts the first time they open it, or an admin reads every student from Canvas.")
    return doc


def _payload(doc: dict, acc: dict, cfg: dict) -> dict:
    out = summarize(doc, cfg)
    sid = doc.get("student_id") or 0
    if is_sample(sid):
        out["advisor"] = None
        out["sample"] = {"by": doc.get("by", ""), "created_at": doc.get("created_at", "")}
        out["can"] = {"plan": acc["advisor"], "approve": False, "record": acc["advisor"], "refresh": False,
                      "note": acc["advisor"], "sample": True}
        out["log"] = list(reversed(doc.get("log") or []))[:40]
        out["fit_years"] = _fit_years()
        return out
    out["advisor"] = advisor_of(sid)
    if acc["advisor"]:
        out["fit_years"] = _fit_years()
    try:
        from .records import window

        out["requests_window"] = window()
    except Exception:  # noqa: BLE001 - the plan never waits on this
        out["requests_window"] = None
    mine = acc["me"] == doc.get("student_id")
    out["can"] = {"plan": mine, "approve": acc["advisor"] and not mine, "record": acc["editor"],
                  "refresh": acc["admin"] or mine, "note": mine or acc["advisor"]}
    if not acc["advisor"]:
        out["log"] = []
    else:
        out["log"] = list(reversed(doc.get("log") or []))[:40]
    return out


def _fit_years() -> list[str]:
    """Years with a schedule built in the Scheduler, to check plans against."""
    if not settings_store.feature_on("scheduler"):
        return []
    from .scheduler import fit_years

    try:
        return fit_years()
    except StoreError:
        return []


@bp.route("/api/planner/students/<int(signed=True):student_id>/fit")
@_guard
def plan_fit(acc, student_id):
    """Whether a plan's courses for a year fit that year's schedule (the one
    chosen in the Scheduler): a section of each with a seat, none at once.
    For advisors, to tell a family or a student what's possible."""
    if not acc["advisor"] or not _can_see(acc, student_id):
        raise Refusal(403, "Only advisors can check a plan against the schedule.")
    if not settings_store.feature_on("scheduler"):
        raise Refusal(404, "The scheduler is switched off.")
    label = _text(request.args.get("year"), 7)
    doc = _student_doc(student_id)
    plan = (doc.get("plans") or {}).get(label) or {}
    if not plan.get("courses"):
        raise Refusal(400, f"Add courses to the {label} plan first.")
    cfg = config()
    from .scheduler import check_plan

    out = check_plan(label, plan["courses"], {r["id"] for r in cfg["requirements"] if r.get("core")},
                     lambda code, name: classify(code, name, cfg)["subject"])
    if out["build"] is None:
        raise Refusal(404, f"There's no schedule for {label} yet.")
    return jsonify(out)


@bp.route("/api/planner")
@_guard
def overview(acc):
    """Who's asking and what they can do; a student's own plan comes with it."""
    me = _me()
    cfg = config()
    out = {"me": {"id": me["id"], "name": me["name"], **{k: acc[k] for k in ("admin", "editor", "advisor", "all")},
                  "advisees": len(my_advisees(me["id"])) if acc["advisor"] else 0},
           "requirements": cfg["requirements"], "rules": cfg["rules"], "record_kinds": RECORD_KINDS,
           "this_year": year_label(year_of(_today())), "catalog": catalog(cfg), "before_entry": before_entry(cfg),
           "plan": None,
           "goa": bool(school_settings().planner_goa)}
    if acc["editor"]:
        out["own_catalog"] = cfg["catalog"]
    out["me"]["student"] = bool(session.get("student"))
    doc = _store().get(STUDENTS, str(me["id"]))
    if session.get("student") or (doc and doc.get("history")):
        fetched = parse_time((doc or {}).get("fetched_at"))
        if not doc or not fetched or (_now() - fetched).total_seconds() > STALE:
            try:
                fresh = refresh_self()
                doc = fresh if fresh.get("history") or doc is None else doc
            except CanvasPermissionError:
                pass
        if doc and (doc.get("history") or doc.get("records")):
            out["plan"] = _payload(doc, acc, cfg)
    return jsonify(out)


@bp.route("/api/planner/students")
@_guard
def students(acc):
    if not acc["advisor"]:
        raise Refusal(403, "Only advisors can see every student's plan.")
    cfg = config()
    # Only current students: in at least one active course. Plans of
    # students who've graduated or left stay stored, and still open by link.
    today = _today()
    docs = [d for d in _store().all(STUDENTS) if d.get("history") or d.get("records")]
    if not acc["all"]:
        mine = my_advisees(acc["me"])
        docs = [d for d in docs if d.get("student_id") in mine]
    current = [d for d in docs if is_current(d, today)]
    rows = [list_row(d, cfg) for d in current]
    rows.sort(key=lambda r: (r["class_of"] or 9999, (r["name"] or "").lower()))
    return jsonify({"students": rows, "not_current": len(docs) - len(current),
                    "mine": sorted(my_advisees(acc["me"])), "all": acc["all"]})


@bp.route("/api/planner/students/<int(signed=True):student_id>")
@_guard
def student(acc, student_id):
    if not _can_see(acc, student_id):
        raise Refusal(403, "You can only see your own plan.")
    return jsonify(_payload(_student_doc(student_id), acc, config()))


def _log(doc: dict, what: str) -> list:
    me = _me()
    log = list(doc.get("log") or [])
    log.append({"at": _iso(_now()), "by": me["name"], "what": what})
    return log[-HISTORY_KEEP:]


def _change(student_id: int, fn, what: str) -> dict:
    def change(doc):
        fn(doc)
        doc["log"] = _log(doc, what)
        return doc

    return _store().update(_coll(student_id), str(student_id), change)


def _auto(p: dict) -> dict:
    """A course the planner filled in as the usual next step (sample plans),
    rather than one someone chose: it's redone when what comes before changes."""
    return {"auto": True} if p.get("auto") else {}


def _summer(p: dict) -> dict:
    """A course taken for credit over the summer before the year (Algebra 2
    so that Precalculus comes next, say), and where."""
    if not p.get("summer"):
        return {}
    return {"summer": True, "where": _text(p.get("where"), 120)}


@bp.route("/api/planner/students/<int(signed=True):student_id>/plan", methods=["POST"])
@_guard
def save_plan(acc, student_id):
    """A student changes the courses planned for a future year."""
    if acc["me"] != student_id and not (is_sample(student_id) and acc["advisor"]):
        raise Refusal(403, "Only the student can change their plan. Advisors approve it or ask for changes.")
    body = request.get_json(silent=True) or {}
    label = _text(body.get("year"), 7)
    if not re.fullmatch(r"\d{4}-\d{2}", label) or int(label[:4]) < year_of(_today()):
        raise Refusal(400, "Plan this year or a year ahead.")
    cfg = config()
    known = {c["code"].lower(): c for c in catalog(cfg)}
    courses = []
    for p in (body.get("courses") or [])[:12]:
        if not isinstance(p, dict):
            continue
        code = _text(p.get("code"), 40)
        name = _text(p.get("name"), 160)
        if code.lower() in known:
            c = known[code.lower()]
            courses.append({"id": _text(p.get("id"), 40) or new_id(), "code": c["code"], "name": c["name"],
                            "subject": c["subject"], "credits": c["credits"], "lab": c["lab"], "level": c["level"],
                            "provider": c.get("provider", ""), **_summer(p), **_auto(p)})
        elif name:  # something not on the list yet: a GOA or summer course, say
            subject = _text(p.get("subject"), 40)
            courses.append({"id": _text(p.get("id"), 40) or new_id(), "code": code, "name": name,
                            "subject": subject if subject in {r["id"] for r in cfg["requirements"]} else "electives",
                            "credits": _num(p.get("credits") or 1, 0.25, 2, "Credits"), "lab": False, "level": None,
                            "note": _text(p.get("note"), 200),
                            "provider": p.get("provider") if p.get("provider") in PROVIDERS else "", **_summer(p),
                            **_auto(p)})
    subjects = {r["id"] for r in cfg["requirements"]}
    no_flow = None
    if isinstance(body.get("no_flow"), list):
        no_flow = sorted({x for x in body["no_flow"] if x in subjects})
    _student_doc(student_id)

    def fn(doc):
        plans = dict(doc.get("plans") or {})
        old = plans.get(label) or {}
        plans[label] = {**old, "courses": courses, "status": "draft",
                        "note": old.get("note", "") if old.get("status") != "approved" else ""}
        if no_flow is not None:
            plans[label]["no_flow"] = no_flow
        doc["plans"] = plans

    saved = _change(student_id, fn, f"Changed the {label} plan")
    return jsonify(_payload(saved, acc, cfg))


@bp.route("/api/planner/students/<int(signed=True):student_id>/plan/submit", methods=["POST"])
@_guard
def submit_plan(acc, student_id):
    if acc["me"] != student_id:
        raise Refusal(403, "Only the student can send their plan.")
    label = _text((request.get_json(silent=True) or {}).get("year"), 7)
    doc = _student_doc(student_id)
    plan = (doc.get("plans") or {}).get(label)
    if not plan or not plan.get("courses"):
        raise Refusal(400, "Add courses to that year first.")

    def fn(d):
        d["plans"][label] = {**d["plans"][label], "status": "submitted", "submitted_at": _iso(_now()), "note": ""}

    adv = advisor_of(student_id)
    saved = _change(student_id, fn, f"Sent the {label} plan to " + (adv["name"] if adv and adv.get("name") else "an advisor"))
    from . import notify

    if adv and notify.first_right_away():
        # Straight to the student's own advisors.
        notify.to_staff(_client(), adv["ids"], f"4-year plan: {doc.get('name', '')}, {label}",
                    f"{doc.get('name', '')} sent their {label} plan for you to approve, in "
                    f"{school_settings().menu_label} > 4-year plan.")
    return jsonify(_payload(saved, acc, config()))


@bp.route("/api/planner/students/<int(signed=True):student_id>/plan/decision", methods=["POST"])
@_guard
def decide_plan(acc, student_id):
    if not acc["advisor"] or acc["me"] == student_id or not _can_see(acc, student_id) or is_sample(student_id):
        raise Refusal(403, "Only advisors can approve plans, and sample plans aren't approved.")
    body = request.get_json(silent=True) or {}
    label = _text(body.get("year"), 7)
    decision = body.get("decision")
    if decision not in ("approve", "changes"):
        raise Refusal(400, "Approve the plan or ask for changes.")
    note = _text(body.get("note"), 1000)
    if decision == "changes" and not note:
        raise Refusal(400, "Say what should change.")
    doc = _student_doc(student_id)
    if label not in (doc.get("plans") or {}):
        raise Refusal(404, "There's no plan for that year.")
    me = _me()

    def fn(d):
        d["plans"][label] = {**d["plans"][label], "status": "approved" if decision == "approve" else "changes",
                             "note": note, "decided_by": me["name"], "decided_at": _iso(_now())}

    saved = _change(student_id, fn, ("Approved" if decision == "approve" else "Asked for changes to") + f" the {label} plan")
    return jsonify(_payload(saved, acc, config()))


@bp.route("/api/planner/plans/approve", methods=["POST"])
@_guard
def approve_plans(acc):
    """Approve several sent plans at once: {"plans": [{"student_id", "year"}]}.
    Plans this advisor can't see, or that aren't waiting, are skipped."""
    if not acc["advisor"]:
        raise Refusal(403, "Only advisors can approve plans.")
    want = (request.get_json(silent=True) or {}).get("plans") or []
    if not isinstance(want, list) or not want:
        raise Refusal(400, "Choose the plans to approve.")
    me, approved, skipped = _me(), [], []
    for w in want[:200]:
        sid = w.get("student_id") if isinstance(w, dict) else None
        label = _text((w or {}).get("year"), 7) if isinstance(w, dict) else ""
        if not str(sid).isdigit() or int(sid) == acc["me"] or not _can_see(acc, int(sid)):
            skipped.append(sid)
            continue
        doc = _student_doc(int(sid))
        if ((doc.get("plans") or {}).get(label) or {}).get("status") != "submitted":
            skipped.append(sid)
            continue

        def fn(d, label=label):
            d["plans"][label] = {**d["plans"][label], "status": "approved", "note": "", "decided_by": me["name"],
                                 "decided_at": _iso(_now())}

        _change(int(sid), fn, f"Approved the {label} plan")
        approved.append(int(sid))
    return jsonify({"approved": approved, "skipped": skipped})


@bp.route("/api/planner/students/<int(signed=True):student_id>/records", methods=["POST"])
@_guard
def add_record(acc, student_id):
    """Credit and hours Canvas doesn't know about."""
    if not _may_record(acc, student_id):
        raise Refusal(403, "Only people named for the planner can record credit.")
    body = request.get_json(silent=True) or {}
    kind = body.get("kind")
    if kind not in RECORD_KINDS:
        raise Refusal(400, "Choose what kind of record this is.")
    cfg = config()
    subjects = {r["id"] for r in cfg["requirements"]}
    rec = {"id": new_id(), "kind": kind, "note": _text(body.get("note"), 600), "by": _me()["name"], "at": _iso(_now())}
    year = _text(body.get("year"), 7)
    if year:
        if not re.fullmatch(r"\d{4}(-\d{2})?", year):
            raise Refusal(400, "Choose a school year.")
        rec["year"] = int(year[:4])
    if kind in ("pe", "service"):
        rec["hours"] = _num(body.get("hours"), 0.25, 1000, "Hours")
        rec["title"] = _text(body.get("title"), 160) or RECORD_KINDS[kind]
        rec.setdefault("year", year_of(_today()))
    else:
        subject = body.get("subject")
        if subject not in subjects:
            raise Refusal(400, "Choose which requirement it counts toward.")
        rec["subject"] = subject
        rec["credits"] = _num(body.get("credits"), 0.25, 10, "Credits")
        if kind != "waiver":
            code = _text(body.get("code"), 40)
            if code:  # the same as one of ours, so what comes next follows from it
                ours = next((c for c in catalog(cfg) + before_entry(cfg) if c["code"].lower() == code.lower()), None)
                if not ours:
                    raise Refusal(400, "That course isn't on the course list.")
                rec["code"] = ours["code"]
                if not _text(body.get("title"), 160):
                    body = {**body, "title": ours.get("name") or ours["code"]}
            rec["title"] = _text(body.get("title"), 160)
            if not rec["title"]:
                raise Refusal(400, "Name the course.")
            rec["school"] = _text(body.get("school"), 160)
            rec["lab"] = bool(body.get("lab"))
            if body.get("level") not in (None, ""):
                rec["level"] = int(_num(body.get("level"), 1, 6, "Level"))
        elif not rec["note"]:
            raise Refusal(400, "Say why it's waived.")
    _student_doc(student_id)
    saved = _change(student_id, lambda d: d.__setitem__("records", (d.get("records") or []) + [rec]),
                    f"Recorded {RECORD_KINDS[kind].lower()}: {rec.get('title') or rec.get('subject')}")
    return jsonify(_payload(saved, acc, cfg))


@bp.route("/api/planner/students/<int(signed=True):student_id>/records/<rid>/delete", methods=["POST"])
@_guard
def delete_record(acc, student_id, rid):
    if not _may_record(acc, student_id):
        raise Refusal(403, "Only people named for the planner can change records.")
    doc = _student_doc(student_id)
    rec = next((r for r in doc.get("records") or [] if r.get("id") == rid), None)
    if not rec:
        raise Refusal(404, "That record is already gone.")
    saved = _change(student_id, lambda d: d.__setitem__("records", [r for r in d.get("records") or [] if r.get("id") != rid]),
                    f"Removed {RECORD_KINDS.get(rec.get('kind'), 'a record').lower()}: {rec.get('title') or rec.get('subject')}")
    return jsonify(_payload(saved, acc, config()))


@bp.route("/api/planner/students/<int(signed=True):student_id>/courses/<int:course_id>", methods=["POST"])
@_guard
def override_course(acc, student_id, course_id):
    """Correct how one Canvas course counts for this student."""
    if not acc["editor"]:
        raise Refusal(403, "Only people named for the planner can change how a course counts.")
    body = request.get_json(silent=True) or {}
    cfg = config()
    o = {}
    if body.get("subject"):
        if body["subject"] not in {r["id"] for r in cfg["requirements"]}:
            raise Refusal(400, "Choose a requirement.")
        o["subject"] = body["subject"]
    if body.get("credits") not in (None, ""):
        o["credits"] = _num(body["credits"], 0, 4, "Credits")
    if body.get("no_credit"):
        o["no_credit"] = True
    if "lab" in body:
        o["lab"] = bool(body["lab"])
    if body.get("note"):
        o["note"] = _text(body["note"], 300)
    doc = _student_doc(student_id)
    course = next((c for c in doc.get("history") or [] if c["course_id"] == course_id), None)
    if not course:
        raise Refusal(404, "That course isn't in this student's Canvas history.")

    def fn(d):
        ov = dict(d.get("overrides") or {})
        if o:
            ov[str(course_id)] = o
        else:
            ov.pop(str(course_id), None)
        d["overrides"] = ov

    saved = _change(student_id, fn, f"{'Changed' if o else 'Reset'} how {course['name']} counts")
    return jsonify(_payload(saved, acc, cfg))


@bp.route("/api/planner/students/<int(signed=True):student_id>/profile", methods=["POST"])
@_guard
def profile(acc, student_id):
    if not _may_record(acc, student_id):
        raise Refusal(403, "Only people named for the planner can change this.")
    body = request.get_json(silent=True) or {}
    changes = {}
    if body.get("class_of") not in (None, ""):
        changes["class_of"] = int(_num(body["class_of"], 2000, 2100, "Class year"))
    if body.get("entered_grade") not in (None, ""):
        changes["entered_grade"] = int(_num(body["entered_grade"], 9, 12, "Grade they joined in"))
    _student_doc(student_id)
    saved = _change(student_id, lambda d: d.update(changes), "Changed class year or the grade they joined in")
    return jsonify(_payload(saved, acc, config()))


@bp.route("/api/planner/students/<int(signed=True):student_id>/notes", methods=["POST"])
@_guard
def add_note(acc, student_id):
    if not (acc["advisor"] or acc["me"] == student_id) or not _can_see(acc, student_id):
        raise Refusal(403, "You can only write on your own plan.")
    text = _text((request.get_json(silent=True) or {}).get("text"), 1500)
    if not text:
        raise Refusal(400, "Write a note first.")
    me = _me()
    note = {"id": new_id(), "at": _iso(_now()), "by": me["name"], "by_id": me["id"],
            "from_student": acc["me"] == student_id, "text": text}
    _student_doc(student_id)
    saved = _change(student_id, lambda d: d.__setitem__("notes", (d.get("notes") or []) + [note]), "Added a note")
    return jsonify(_payload(saved, acc, config()))


@bp.route("/api/planner/students/<int(signed=True):student_id>/refresh", methods=["POST"])
@_guard
def refresh_one(acc, student_id):
    if is_sample(student_id):
        raise Refusal(400, "A sample plan has no Canvas courses to read.")
    if acc["me"] == student_id:
        doc = refresh_self()
    elif acc["admin"]:
        doc = refresh_student(student_id)
    else:
        raise Refusal(403, "Only Canvas admins can read another student's courses from Canvas.")
    return jsonify(_payload(doc, acc, config()))


@bp.route("/api/planner/refresh", methods=["POST"])
@_guard
def refresh_all(acc):
    if not acc["admin"]:
        raise Refusal(403, "Only Canvas admins can read every student from Canvas.")
    return jsonify(refresh_everyone())


@bp.route("/api/planner/config", methods=["POST"])
@_guard
def save_config(acc):
    """Requirements, the course list and the counting rules."""
    if not acc["editor"]:
        raise Refusal(403, "Only people named for the planner can change the requirements.")
    body = request.get_json(silent=True) or {}
    cfg = config()
    changes = {}
    if "requirements" in body:
        reqs, seen = [], set()
        for r in body["requirements"] or []:
            name = _text(r.get("name"), 80)
            if not name:
                continue
            rid = re.sub(r"[^a-z0-9-]+", "-", _text(r.get("id"), 40).lower()).strip("-") or re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
            if rid in seen:
                raise Refusal(400, f"“{name}” is on the list twice.")
            seen.add(rid)
            row = {"id": rid, "name": name, "credits": _num(r.get("credits"), 0, 12, f"Credits for {name}"),
                   "note": _text(r.get("note"), 200),
                   "core": bool(r["core"]) if "core" in r else rid in DEFAULT_CORE}
            for k in ("level_min", "level_credits", "lab_credits"):
                if r.get(k) not in (None, ""):
                    row[k] = _num(r[k], 0, 12, k)
            reqs.append(row)
        if "electives" not in seen:
            raise Refusal(400, "Keep an Electives requirement: credit beyond a subject's requirement goes there.")
        changes["requirements"] = reqs
    if "catalog" in body:
        subjects = {r["id"] for r in changes.get("requirements", cfg["requirements"])}
        cat = []
        for c in (body["catalog"] or [])[:300]:
            code = _text(c.get("code"), 40)
            name = _text(c.get("name"), 160)
            if not code:
                continue
            cat.append({"code": code, "name": name or code,
                        "subject": c.get("subject") if c.get("subject") in subjects else "electives",
                        "credits": _num(c.get("credits") or 1, 0.25, 4, f"Credits for {code}"),
                        "lab": bool(c.get("lab")), "offered": c.get("offered") is not False,
                        # Taken before students join, without credit here (Algebra 1, say).
                        "before_entry": bool(c.get("before_entry")),
                        "level": int(c["level"]) if str(c.get("level") or "").isdigit() else None,
                        "note": _text(c.get("note"), 200),
                        "provider": c.get("provider") if c.get("provider") in PROVIDERS else "",
                        # Courses that usually come first, e.g. "M200, M210".
                        "after": [x for x in re.split(r"[,\s]+", _text(c.get("after") if isinstance(c.get("after"), str)
                                                                         else ", ".join(c.get("after") or []), 200)) if x][:8]})
        changes["catalog"] = cat
    if "rules" in body:
        r = body["rules"] or {}
        rules = dict(cfg["rules"])
        if "service_hours_per_year" in r:
            rules["service_hours_per_year"] = _num(r["service_hours_per_year"], 0, 200, "Service hours a year")
        if "pe_hours_per_half_credit" in r:
            rules["pe_hours_per_half_credit"] = _num(r["pe_hours_per_half_credit"], 1, 200, "PE hours for half a credit")
        if "class_year_pattern" in r:
            p = _text(r["class_year_pattern"], 100)
            try:
                settings_store.safe_regex(p)
            except settings_store.Invalid as e:
                raise Refusal(400, f"Class-year pattern {e}.")
            rules["class_year_pattern"] = p
        if "subjects" in r:
            subjects_ok = {x["id"] for x in changes.get("requirements", cfg["requirements"])}
            rows = []
            for row in (r["subjects"] or [])[:40]:
                pat = _text((row or {}).get("pattern"), 100)
                if not pat:
                    continue
                try:
                    settings_store.safe_regex(pat)
                except settings_store.Invalid as e:
                    raise Refusal(400, f"Pattern “{pat}” {e}.")
                subject = (row or {}).get("subject")
                if subject not in subjects_ok:
                    raise Refusal(400, f"Choose what “{pat}” counts toward.")
                rows.append({"pattern": pat, "subject": subject, **({"lab": True} if row.get("lab") else {})})
            rules["subjects"] = rows
        changes["rules"] = rules
    store = _store()
    if store.get(META, "config") is None:
        store.put(META, "config", {})
    me = _me()
    store.update(META, "config", lambda d: {**d, **changes, "updated_by": me["name"], "updated_at": _iso(_now())})
    current_app.logger.info("planner config changed by user %s: %s", me["id"], sorted(changes))
    return jsonify({"ok": True})


# --- Advisees: who advises whom ------------------------------------------------------


SAMPLE_KEEP = 200


@bp.route("/api/planner/samples")
@_guard
def samples(acc):
    """Sample plans, newest first. Every advisor sees them all."""
    if not acc["advisor"]:
        raise Refusal(403, "Only advisors can use sample plans.")
    rows = []
    for d in _store().all(SAMPLES):
        rows.append({"id": d.get("student_id"), "name": d.get("name", ""), "class_of": d.get("class_of"),
                     "entered_grade": d.get("entered_grade") or 9, "by": d.get("by", ""),
                     "created_at": d.get("created_at", ""), "changed_at": (d.get("log") or [{}])[-1].get("at", "")})
    rows.sort(key=lambda r: r["changed_at"] or r["created_at"], reverse=True)
    return jsonify({"samples": rows})


@bp.route("/api/planner/samples", methods=["POST"])
@_guard
def new_sample(acc):
    """A plan that isn't anyone's yet: for showing a family (a possible
    transfer, say) what the years could look like. Name it by situation."""
    if not acc["advisor"]:
        raise Refusal(403, "Only advisors can make sample plans.")
    body = request.get_json(silent=True) or {}
    name = _text(body.get("name"), 120)
    if not name:
        raise Refusal(400, "Give the sample a name, like “Transfer into 10th grade”.")
    class_of = int(_num(body.get("class_of"), 2000, 2100, "Class year"))
    entered = int(_num(body.get("entered_grade") or 9, 9, 12, "Grade they'd join in"))
    store = _store()
    if len(store.all(SAMPLES)) >= SAMPLE_KEEP:
        raise Refusal(400, "There are too many sample plans. Delete some you're done with first.")
    import secrets

    sid = -secrets.randbelow(10**12) - 1
    me = _me()
    store.put(SAMPLES, str(sid), {"student_id": sid, "name": name, "class_of": class_of, "entered_grade": entered,
                                  "sample": True, "by": me["name"], "by_id": me["id"], "created_at": _iso(_now()),
                                  "plans": {}, "records": [], "overrides": {}, "notes": [], "history": [],
                                  "log": [{"at": _iso(_now()), "by": me["name"], "what": "Made this sample plan"}]})
    current_app.logger.info("planner: sample plan %s made by user %s", sid, me["id"])
    return jsonify({"id": sid}), 201


@bp.route("/api/planner/samples/<int(signed=True):student_id>/delete", methods=["POST"])
@_guard
def delete_sample(acc, student_id):
    if not acc["advisor"] or not is_sample(student_id):
        raise Refusal(403, "Only advisors can delete sample plans.")
    _student_doc(student_id)
    _store().delete(SAMPLES, str(student_id))
    return jsonify({"ok": True})


def _may_record(acc: dict, student_id: int) -> bool:
    """Credit, class year and corrections: people named for the planner, or
    any advisor on a sample plan."""
    return acc["editor"] or (is_sample(student_id) and acc["advisor"])


def _need_editor(acc):
    if not acc["editor"]:
        raise Refusal(403, "Only Insights admins and people named for the 4-year planner set advisees.")


def _advisor_list() -> list[dict]:
    return sorted(settings_store.editors("advisors"), key=lambda p: p["name"].lower())


def _current_students() -> list[dict]:
    today = _today()
    cfg = config()
    out = []
    for d in _store().all(STUDENTS):
        if not d.get("student_id") or not is_current(d, today):
            continue
        out.append({"id": int(d["student_id"]), "name": d.get("name", ""), "email": (d.get("email") or "").lower(),
                    "class_of": d.get("class_of") or _class_of(d.get("email", ""), cfg)})
    return sorted(out, key=lambda s: (s["name"] or "").lower())


def _save_advisees(changes: dict[str, list[dict] | None]) -> dict:
    """Each student's full list of advisors (None or [] for none)."""
    store = _store()
    if store.get(META, "advisees") is None:
        store.put(META, "advisees", {"map": {}})
    me = _me()

    def fn(d):
        m = dict(d.get("map") or {})
        for sid, people in changes.items():
            people = _people(people)
            if people:
                m[sid] = people
            else:
                m.pop(sid, None)
        d["map"] = m
        d["updated_by"] = me["name"]
        d["updated_at"] = _iso(_now())
        return d

    return (store.update(META, "advisees", fn).get("map") or {})


@bp.route("/api/planner/advisees")
@_guard
def advisee_list(acc):
    _need_editor(acc)
    m = advisees()
    return jsonify({"students": [{**s, "advisor_ids": [a["id"] for a in m.get(str(s["id"])) or []],
                                  "advisor_names": {str(a["id"]): a["name"] for a in m.get(str(s["id"])) or []}}
                                 for s in _current_students()],
                    "advisors": _advisor_list(), "see_all": school_settings().advisors_see_all})


@bp.route("/api/planner/advisees", methods=["POST"])
@_guard
def set_advisees(acc):
    """{"set": {student id: [advisor ids] (or one id, or null)}} replaces a
    student's advisors; {"add": {student id: advisor id}} and {"remove":
    {...}} change one advisor and leave the others."""
    _need_editor(acc)
    advisors = {p["id"]: p for p in _advisor_list()}
    body = request.get_json(silent=True) or {}
    current = advisees()

    def person(aid):
        if str(aid).isdigit() and int(aid) in advisors:
            return {"id": int(aid), "name": advisors[int(aid)]["name"]}
        raise Refusal(400, "Choose an advisor from the Advisors list.")

    changes: dict[str, list] = {}
    for sid, ids in (body.get("set") or {}).items():
        if str(sid).isdigit():
            ids = [] if ids in (None, "", 0, "0") else ids if isinstance(ids, list) else [ids]
            changes[str(sid)] = [person(a) for a in ids]
    for sid, aid in (body.get("add") or {}).items():
        if str(sid).isdigit():
            have = changes.get(str(sid), current.get(str(sid), []))
            new = person(aid)
            changes[str(sid)] = have + ([new] if all(a["id"] != new["id"] for a in have) else [])
    for sid, aid in (body.get("remove") or {}).items():
        if str(sid).isdigit():
            have = changes.get(str(sid), current.get(str(sid), []))
            changes[str(sid)] = [a for a in have if str(a["id"]) != str(aid)]
    _save_advisees(changes)
    return advisee_list()


def _norm(name: str) -> str:
    """'Okafor, Maya' and 'Maya Okafor' both become 'maya okafor'."""
    name = (name or "").strip().lower()
    if "," in name:
        last, first = [p.strip() for p in name.split(",", 1)]
        name = f"{first} {last}"
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9@.' -]", " ", name)).strip()


@bp.route("/api/planner/advisees/import", methods=["POST"])
@_guard
def import_advisees(acc):
    """Pasted rows, as exported from the school's information system: each
    line a student (email or name) and their advisor (email or name),
    separated by a tab or a comma. `apply` saves; otherwise it's a preview."""
    _need_editor(acc)
    body = request.get_json(silent=True) or {}
    text = str(body.get("text") or "")[:200000]
    students = _current_students()
    by_email = {s["email"]: s for s in students if s["email"]}
    by_name: dict[str, list] = {}
    for s in students:
        by_name.setdefault(_norm(s["name"]), []).append(s)
    advisors = _advisor_list()
    emails = {}
    for p in advisors:
        person = _store().get("people", str(p["id"])) or {}
        if person.get("email"):
            emails[person["email"].lower()] = p
    adv_by_name = {}
    for p in advisors:
        n = _norm(p["name"])
        adv_by_name[n] = p
        parts = n.split()
        if len(parts) > 1:
            adv_by_name.setdefault(parts[-1], p)  # a last name alone, if it's unique
    matched, problems = {}, []
    for n, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        cells = [c.strip().strip('"') for c in (line.split("\t") if "\t" in line else _csv_cells(line))]
        cells = [c for c in cells if c]
        if len(cells) < 2:
            problems.append({"line": n, "text": line[:120], "why": "Needs a student and an advisor"})
            continue

        def find_adv(key):
            return emails.get(key.lower()) or adv_by_name.get(_norm(key))

        # Advisors from the right: one per cell (or several in a cell, split by
        # ";" or "/"), and a "Last, First" advisor split across two cells.
        found, unknown = [], []
        while len(cells) > 1:
            last = cells[-1]
            parts = [x.strip() for x in re.split(r"[;/]", last) if x.strip()]
            hits = [find_adv(x) for x in parts]
            if parts and all(hits):
                found = hits + found
                cells.pop()
                continue
            if len(cells) > 2 and "@" not in last and find_adv(f"{cells[-2]}, {last}"):
                found = [find_adv(f"{cells[-2]}, {last}")] + found
                del cells[-2:]
                continue
            break
        if not found:
            unknown.append(cells[-1])
            cells = cells[:-1]
        # What's left is the student, a "Last, First" name split across two cells too.
        stu_key = ", ".join(cells[:2]) if len(cells) > 1 and "@" not in cells[0] else cells[0]
        stu = by_email.get(stu_key.lower())
        if not stu:
            hits = by_name.get(_norm(stu_key)) or []
            stu = hits[0] if len(hits) == 1 else None
        if not stu:
            if n == 1:
                continue  # a header row
            problems.append({"line": n, "text": line[:120], "why": "Student not found among current students"})
            continue
        if not found:
            problems.append({"line": n, "text": line[:120], "why": f"“{unknown[0]}” isn't on the Advisors list"})
            continue
        # A student on several lines gets every advisor named.
        m = matched.setdefault(str(stu["id"]), {"student": stu["name"], "advisors": []})
        for a in found:
            if all(x["id"] != a["id"] for x in m["advisors"]):
                m["advisors"].append(a)
    if body.get("apply") and matched:
        _save_advisees({sid: m["advisors"] for sid, m in matched.items()})
    from .notify import join

    return jsonify({"matched": [{"student_id": int(sid), "student": m["student"],
                                 "advisor": join([a["name"] for a in m["advisors"]])}
                                for sid, m in matched.items()],
                    "problems": problems, "applied": bool(body.get("apply") and matched)})


def _csv_cells(line: str) -> list[str]:
    import csv

    return next(csv.reader([line]), [])
