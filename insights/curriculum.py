"""Scope & sequence (once called the curriculum map): course pages, vertical alignment and themes.

What the school teaches, kept in one place for curriculum review and
accreditation. Two kinds of information:

* **Written by teachers** (kept in Firestore, see store.py): for each course
  and school year, a description and its units. Each unit has the fields the
  Academic Leadership Team chose: a description, about how many class
  sessions, essential questions (or enduring understandings), example
  summatives, materials and texts, and checks against the shared lists
  (skills, themes, or any other list the team defines), each with a sentence
  on how it shows up. Curriculum leads keep those lists, for each school
  year: items can be renamed, retired or merged, and an earlier year keeps
  the lists it had.
* **Read from Canvas** as evidence: each course's summative assignments
  (title, due date and type). Never grades,
  submissions or anything about students. Canvas only lets a teacher read
  their own courses, so a copy of each course's summatives is kept with the
  map, refreshed when its teacher or an admin opens the map.

Who sees what: every teacher can read the map, ready course pages and the
alignment grid (the point is seeing across courses). A draft page, and the
comments on a course, stay within its department (plus curriculum leads)
until the teacher marks it ready.

Review: a page goes draft -> ready for review (its teacher) -> reviewed (a
curriculum lead). A lead can instead send it back to draft with a comment.
Changing a reviewed page sends it back to ready for review. Completion figures and the self-study
documents are for curriculum leads. Students never see any of it.

Nothing here is generated or guessed by AI: types come from simple keyword
rules on the title (teachers can correct them), and list items are checked
by teachers.
"""

from __future__ import annotations

import html
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

from flask import Blueprint, Response, current_app, jsonify, render_template, request, session, url_for

from . import curriculum_docs, settings_store
from .settings_store import school as school_settings
from .analytics import assignment_kind
from .canvas import CanvasAuthError, CanvasClient, CanvasError, CanvasPermissionError
from .oauth import clear_token, current_token
from .sources import parse_time
from .store import StoreError, new_id

bp = Blueprint("curriculum", __name__)

META = "cmap_meta"          # one document, "lists": shared lists and settings
PAGES = "cmap_pages"        # one document per course per year: "<year>_<key>"
EVIDENCE = "cmap_evidence"  # one document per Canvas course: its summatives and linked documents
DRIVE = "cmap_drive"        # Drive details of a linked document, as one person saw them: "<user id>-<file id>"

TEACHER_STALE = 6 * 3600    # a teacher's own courses refresh after this long
ADMIN_STALE = 12 * 3600     # and every course, when an admin opens the map
TEACHING_SECONDS = 600
MAX_TEXT = 4000
MAX_UNITS = 30
MAX_ITEMS = 60
MAX_UNIT_DOCS = 40
DRIVE_STALE = 24 * 3600     # Drive details are read again after this long
DRIVE_LOOKUPS = 150         # at most this many Drive files read at once
HISTORY_KEEP = 100
PARALLEL = 6

BIG_IDEA_LABELS = ("Essential questions", "Enduring understandings")
TYPES = {"test": "Test or quiz", "lab": "Lab", "project": "Project", "oral": "Oral or presentation",
         "writing": "Writing", "other": "Other"}
# Tried in order on the summative's title; the first match wins.
TYPE_RULES = (
    ("lab", re.compile(r"\blabs?\b|\blaboratorio", re.I)),
    ("project", re.compile(r"\bprojects?\b|\bproyectos?\b|portfolio|installment|exhibition", re.I)),
    ("oral", re.compile(r"present|speech|\boral\b|socratic|seminar|debate|podcast|interview|recitation|defense", re.I)),
    ("test", re.compile(r"\b(test|tests|quiz|quizzes|exam|exams|midterm|quest|examen|prueba)\b", re.I)),
    ("writing", re.compile(r"essay|paper|draft|writing|explication|analy|narrative|story|poem|journal|letter|"
                           r"reflection|abstract|ensayo|composici", re.I)),
)
KIND_PREFIX = re.compile(r"^\s*\((S|F)\)\s*", re.I)


class Refusal(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


# --- Plumbing ------------------------------------------------------------------


def _settings():
    return current_app.config["SETTINGS"]


def _store():
    return current_app.extensions["request_store"]


def _now() -> datetime:
    clock = current_app.extensions.get("clock")
    return clock() if clock else datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def school_year(d: date, start_month: int) -> str:
    first = d.year if d.month >= start_month else d.year - 1
    return f"{first}-{str(first + 1)[-2:]}"


def current_year() -> str:
    s = school_settings()
    return school_year(_now().astimezone(ZoneInfo(s.timezone)).date(), s.year_start_month)


def course_key(code: str, canvas_id: int | None = None) -> str:
    key = re.sub(r"[^A-Za-z0-9_-]+", "-", code or "").strip("-")[:40]
    return key or (f"c{canvas_id}" if canvas_id else "")


def summative_type(name: str) -> str:
    for kind, rx in TYPE_RULES:
        if rx.search(name or ""):
            return kind
    return "other"


def department_of(code: str, departments) -> str:
    for name, pattern in departments:
        try:
            if re.search(pattern, code or "", re.I):
                return name
        except re.error:
            continue
    return "Other"


def _me() -> dict:
    user = session.get("user") or {}
    return {"id": int(user.get("canvas_user_id") or 0), "name": user.get("name", ""),
            "email": (user.get("email") or "").lower()}


def _admin() -> bool:
    # Insights admins only (INSIGHTS_ADMINS), not every Canvas admin role.
    from . import settings_store

    return settings_store.is_admin()


def _client() -> CanvasClient:
    token = current_token()
    if token is None:
        raise CanvasAuthError("no token", 401)
    s = _settings()
    return CanvasClient(s.canvas_base_url, token, current_app.extensions["http"],
                        sleep=current_app.extensions.get("sleep") or time.sleep)


def _error(status: int, code: str, message: str, **extra):
    return jsonify({"error": code, "message": message, **extra}), status


def _text(value, limit: int = MAX_TEXT) -> str:
    return str(value or "").replace("\r\n", "\n").strip()[:limit]


# --- Who can see and change what ----------------------------------------------------


DEFAULT_KINDS = [
    {"id": "skills", "name": "Skills", "per_department": True},
    {"id": "themes", "name": "Themes", "per_department": False},
]


def _lists_id(year: str) -> str:
    return f"lists-{year}"


def lists_doc(year: str | None = None) -> dict:
    """The shared lists for a school year. Each year keeps its own copy: the
    first time a new year's lists are read, last year's are copied forward,
    so renaming or merging later never rewrites an earlier year's record."""
    year = year or current_year()
    store = _store()
    doc = store.get(META, _lists_id(year))
    if doc is None:
        doc = {}
        first = int(year[:4]) if re.fullmatch(r"\d{4}-\d{2}", year) else 0
        for back in range(1, 8):
            prior = store.get(META, _lists_id(f"{first - back}-{str(first - back + 1)[-2:]}"))
            if prior is not None:
                doc = {k: v for k, v in prior.items() if k != "id"}
                break
        if doc and year == current_year():
            store.put(META, _lists_id(year), doc)
    return {
        "big_idea_label": doc.get("big_idea_label") or BIG_IDEA_LABELS[0],
        "kinds": doc.get("kinds") or [dict(k) for k in DEFAULT_KINDS],
        "items": doc.get("items") or [],            # {id, kind, name, description, department, retired}
        "courses": doc.get("courses") or {},        # key -> {department, grades, order, hidden}
        "manual": doc.get("manual") or [],          # hand-entered courses
        "departments": doc.get("departments") or [],  # departments leads added
        "earlier": doc.get("earlier") or [],        # Canvas courses from earlier years, added to this year
        "catalog": doc.get("catalog") or {},        # key -> the course's published description (pasted by a lead)
    }


def item_names(lists: dict) -> dict[str, str]:
    return {i["id"]: i["name"] for i in lists["items"]}


def _teaching() -> dict:
    """The current courses the signed-in person teaches in Canvas, kept in
    the session for a few minutes."""
    cached = session.get("cmap_teaching")
    if cached and time.time() - cached.get("at", 0) < TEACHING_SECONDS:
        return cached
    client = _client()
    courses = {}
    for kind in ("teacher", "ta"):
        for c in client.get_all("/courses", {"enrollment_type": kind, "enrollment_state": "active",
                                             "state[]": ["available"], "include[]": ["term"]}):
            end = parse_time((c.get("term") or {}).get("end_at"))
            if end and end < _now():
                continue
            courses[c["id"]] = {"id": c["id"], "key": course_key(c.get("course_code") or "", c["id"])}
    cached = {"at": time.time(), "courses": list(courses.values())}
    session["cmap_teaching"] = cached
    return cached


def _access(lists: dict | None = None) -> dict:
    """What the signed-in person may do. Students never see the map."""
    lists = lists if lists is not None else lists_doc()
    me = _me()
    admin = _admin()
    lead = admin or (me["id"] > 0 and me["id"] in settings_store.editor_ids("curriculum"))
    teaching = _teaching()
    keys = sorted({c["key"] for c in teaching["courses"]})
    if admin or lead or keys:
        session["staff"] = True
    return {"admin": admin, "lead": lead, "teacher": bool(keys), "staff": admin or lead or bool(keys),
            "keys": keys, "canvas_ids": [c["id"] for c in teaching["courses"]]}


def _guard(fn):
    def wrapper(*args, **kwargs):
        if not (session.get("user") and session.get("desk")):
            return _error(403, "forbidden", "Open Scope & sequence from Canvas.")
        if request.method != "GET":
            from .desk import _csrf_ok

            if not _csrf_ok():
                return _error(400, "csrf", "Reload the page and try again.")
        try:
            access = _access()
            if not access["staff"]:
                return _error(403, "forbidden", "Scope & sequence is for teachers and staff.")
            return fn(access, *args, **kwargs)
        except Refusal as e:
            return _error(e.status, "refused", e.message)
        except CanvasAuthError:
            clear_token()
            session.pop("cmap_teaching", None)
            return _error(401, "reauth", "Canvas needs you to sign in again.",
                          reauth_url=url_for("oauth.start", next="curriculum"))
        except CanvasPermissionError as e:
            current_app.logger.warning("curriculum: %s", e)
            return _error(403, "forbidden", "Canvas didn't allow that. " + str(e))
        except CanvasError as e:
            current_app.logger.warning("curriculum: %s", e)
            return _error(502, "canvas", "Canvas didn't respond as expected. Try again in a minute.")
        except StoreError as e:
            current_app.logger.error("curriculum store: %s", e)
            return _error(503, "store", "Couldn't save or read the map just now. Try again in a minute.")

    wrapper.__name__ = fn.__name__
    return wrapper


def _editor_ids(course_or_manual: dict) -> set[int]:
    """Canvas user ids of the people named to edit a course that isn't in Canvas."""
    return {int(e["id"]) for e in (course_or_manual or {}).get("editors") or []
            if isinstance(e, dict) and str(e.get("id", "")).isdigit()}


def _my_departments(access: dict, courses: list[dict]) -> set[str]:
    """The departments of the courses this person teaches or edits."""
    me = _me()["id"]
    return {c["department"] for c in courses
            if c["key"] in access["keys"] or me in _editor_ids(c)}


def _in_department(access: dict, key: str, year: str, lists: dict) -> bool:
    if access["lead"] or key in access["keys"]:
        return True
    built = build_map(year, lists)
    course = next((c for c in built["courses"] if c["key"] == key), None)
    return bool(course) and course["department"] in _my_departments(access, built["courses"])


def _can_edit(access: dict, key: str, year: str, page: dict | None, manual: dict | None) -> bool:
    if year != current_year():
        return False  # earlier years are the record; they don't change
    if access["lead"]:
        return True
    if key in access["keys"]:
        return True
    me = _me()["id"]
    if any(e.get("key") == key and me in _editor_ids(e) for e in lists_doc(year)["earlier"]):
        return True  # a course from an earlier year, added by or taught by them
    return bool(manual) and me in _editor_ids(manual)


# --- Canvas evidence: each course's summatives -------------------------------------


def _course_evidence(client: CanvasClient, course: dict, year: str, who: str, s, now: datetime) -> dict:
    groups = {g["id"]: g.get("name", "") for g in client.get_all(f"/courses/{course['id']}/assignment_groups")}
    items = []
    assignments = client.get_all(f"/courses/{course['id']}/assignments", {"order_by": "due_at"})
    for a in assignments:
        if not a.get("published", True):
            continue
        name = a.get("name") or ""
        if assignment_kind(name, groups.get(a.get("assignment_group_id"), ""), s) != "S":
            continue
        clean = KIND_PREFIX.sub("", name).strip() or name
        due = parse_time(a.get("due_at"))
        items.append({
            "id": a["id"],
            "name": clean,
            "due_at": _iso(due) if due else "",
            "type": summative_type(clean),
            "url": a.get("html_url") or "",
        })
    documents, skipped = curriculum_docs.collect(client, course["id"], assignments)
    return {
        "canvas_id": course["id"],
        "key": course_key(course.get("code") or "", course["id"]),
        "code": course.get("code") or "",
        "name": course.get("name") or "",
        "term": course.get("term") or "",
        "teachers": course.get("teachers") or [],
        "year": year,
        "summatives": items,
        "documents": documents,
        "documents_skipped": skipped,
        "fetched_at": _iso(now),
        "fetched_by": who,
    }


def _save_evidence(courses: list[dict], year: str) -> list[str]:
    """Read each course's summatives from Canvas, as the signed-in person,
    and keep them. Returns the names of courses Canvas wouldn't show."""
    if not courses:
        return []
    who, s, now, sch = _me()["name"], _settings(), _now(), school_settings()
    token, http = current_token(), current_app.extensions["http"]
    sleep = current_app.extensions.get("sleep") or time.sleep
    if token is None:
        raise CanvasAuthError("no token", 401)

    def one(course):  # runs in a worker thread: no Flask context here
        client = CanvasClient(s.canvas_base_url, token, http, sleep=sleep)
        return _course_evidence(client, course, year, who, sch, now)

    skipped = []
    with ThreadPoolExecutor(max_workers=PARALLEL) as pool:
        futures = [(c, pool.submit(one, c)) for c in courses]
        for course, fut in futures:
            try:
                _store().put(EVIDENCE, str(course["id"]), fut.result())
            except CanvasAuthError:
                raise
            except CanvasError:
                skipped.append(course.get("name") or str(course["id"]))
    return skipped


def course_year(c: dict) -> str:
    """The school year a Canvas course ran in, from its term's dates (or its
    own), or "" when it has none (the Default Term: sandboxes)."""
    term = c.get("term") or {}
    when = (parse_time(term.get("start_at")) or parse_time(c.get("start_at"))
            or parse_time(term.get("end_at")) or parse_time(c.get("end_at")))
    if when is None:
        return ""
    s = school_settings()
    return school_year(when.astimezone(ZoneInfo(s.timezone)).date(), s.year_start_month)


def _course_row(c: dict) -> dict:
    return {"id": c["id"], "name": c.get("name") or "", "code": c.get("course_code") or "",
            "term": (c.get("term") or {}).get("name") or "", "year": course_year(c),
            "teachers": [t.get("display_name") or "" for t in c.get("teachers") or []],
            "teacher_ids": [int(t["id"]) for t in c.get("teachers") or [] if str(t.get("id", "")).isdigit()]}


def _my_canvas_courses(client: CanvasClient) -> list[dict]:
    """Every course the signed-in person teaches or taught, any year."""
    out = {}
    for kind in ("teacher", "ta"):
        for state in ("active", "completed"):
            for c in client.get_all("/courses", {"enrollment_type": kind, "enrollment_state": state,
                                                 "state[]": ["available", "completed"],
                                                 "include[]": ["term", "teachers"]}):
                out[c["id"]] = _course_row(c)
    return list(out.values())


def _teacher_courses(client: CanvasClient, year: str) -> list[dict]:
    """The signed-in person's courses this school year, including a
    semester that's already over."""
    return [c for c in _my_canvas_courses(client) if c["year"] == year]


def _account_courses(client: CanvasClient, extra: dict | None = None) -> list[dict]:
    account_id = session["desk"]["account_id"]
    rows = client.get_all(f"/accounts/{account_id}/courses", {
        "with_enrollments": "true", "published": "true", "state[]": ["available", "completed"],
        "include[]": ["term", "teachers", "total_students"], **(extra or {})})
    return [_course_row(c) for c in rows if (c.get("total_students") or 0) > 0]


def _all_courses(client: CanvasClient, year: str) -> list[dict]:
    """Every course with students this school year (admins only), with its
    teachers, including a semester that's already over."""
    return [c for c in _account_courses(client) if c["year"] == year]


def refresh(access: dict, everything: bool, year: str) -> dict:
    client = _client()
    courses = None
    if everything and access["admin"]:
        try:
            courses = _all_courses(client, year)
        except CanvasPermissionError as e:  # an admin role that can't list courses
            current_app.logger.warning("curriculum: can't list every course: %s", e)
    if courses is None:
        courses = _teacher_courses(client, year)
    skipped = _save_evidence(courses, year)
    return {"courses": len(courses) - len(skipped), "skipped": skipped}


def _stale(evidence: list[dict], ids, seconds: int) -> bool:
    by_id = {e["canvas_id"]: e for e in evidence}
    now = _now()
    for cid in ids:
        e = by_id.get(cid)
        if not e or (now - (parse_time(e.get("fetched_at")) or now)).total_seconds() > seconds:
            return True
    return False


# --- Building the map ------------------------------------------------------------


def _pages(year: str) -> dict[str, dict]:
    return {p["key"]: p for p in _store().query(PAGES, "year", "==", year)}


def build_map(year: str, lists: dict, include_hidden: bool = False) -> dict:
    s = school_settings()
    evidence = _store().query(EVIDENCE, "year", "==", year)
    pages = _pages(year)
    courses: dict[str, dict] = {}
    for e in sorted(evidence, key=lambda e: e.get("term") or ""):
        key = e["key"]
        c = courses.setdefault(key, {"key": key, "code": e.get("code") or "", "name": e.get("name") or "",
                                     "source": "canvas", "terms": [], "teachers": [], "canvas_ids": [],
                                     "summatives": [], "documents": [], "fetched_at": ""})
        c["canvas_ids"].append(e["canvas_id"])
        c["documents"] = merge_documents(c["documents"], e.get("documents") or [])
        if e.get("term") and e["term"] not in c["terms"]:
            c["terms"].append(e["term"])
        for t in e.get("teachers") or []:
            if t and t not in c["teachers"]:
                c["teachers"].append(t)
        c["summatives"].extend({**it, "canvas_id": e["canvas_id"]} for it in e.get("summatives") or [])
        c["fetched_at"] = max(c["fetched_at"], e.get("fetched_at") or "")
        if e.get("earlier"):
            c["earlier"] = e.get("from_year") or True
    for e in lists["earlier"]:  # who can write the page for a course from an earlier year
        if e.get("key") in courses:
            c = courses[e["key"]]
            c["editors"] = (c.get("editors") or []) + [x for x in e.get("editors") or []
                                                       if x not in (c.get("editors") or [])]
    for m in lists["manual"]:
        courses.setdefault(m["key"], {"key": m["key"], "code": "", "name": m.get("name") or "", "source": "manual",
                                      "terms": [], "teachers": m.get("teachers") or [], "canvas_ids": [],
                                      "summatives": [], "documents": [], "fetched_at": "",
                                      "editors": m.get("editors") or []})
    # A page written in this year for a course Canvas no longer lists.
    for key, p in pages.items():
        if key not in courses:
            courses[key] = {"key": key, "code": p.get("code") or "", "name": p.get("name") or key, "source": "page",
                            "terms": [], "teachers": [], "canvas_ids": [], "summatives": [], "documents": [],
                            "fetched_at": ""}

    dept_order = [name for name, _ in s.departments] + [d for d in lists["departments"]
                                                         if d not in [n for n, _ in s.departments]]
    out = []
    for key, c in courses.items():
        meta = lists["courses"].get(key) or {}
        if meta.get("hidden") and not include_hidden:
            continue
        manual = next((m for m in lists["manual"] if m["key"] == key), None)
        department = meta.get("department") or (manual or {}).get("department") or department_of(c["code"], s.departments)
        page = pages.get(key) or {}
        types = page.get("types") or {}
        for it in c["summatives"]:
            it["type"] = types.get(str(it["id"])) or it["type"]
        c["summatives"].sort(key=lambda it: (it.get("due_at") or "9999", it["name"].lower()))
        out.append({
            **c,
            "department": department,
            "grades": meta.get("grades") or (manual or {}).get("grades") or "",
            "order": meta.get("order"),
            "hidden": bool(meta.get("hidden")),
            "catalog": lists["catalog"].get(key, ""),
            "page": _public_page(page),
        })
    depts = dept_order + sorted({c["department"] for c in out} - set(dept_order) - {"Other"})
    if any(c["department"] == "Other" for c in out):
        depts.append("Other")

    def sort_key(c):
        order = c["order"] if isinstance(c["order"], (int, float)) else 999
        return (order, c["code"] or "~", c["name"].lower())

    out.sort(key=sort_key)
    shown = [c for c in out if not c["hidden"]]
    return {"courses": out, "departments": depts, "repeats": repeats(shown), "shared_docs": shared_documents(shown)}


def merge_documents(into: list[dict], more: list[dict]) -> list[dict]:
    """One list of linked documents, each once (by its key), with every
    place in Canvas it was found."""
    by_key = {d["key"]: d for d in into}
    out = list(into)
    for d in more:
        if not isinstance(d, dict) or not d.get("key"):
            continue
        have = by_key.get(d["key"])
        if have is None:
            have = {**d, "places": list(d.get("places") or []), "module_ids": list(d.get("module_ids") or [])}
            by_key[d["key"]] = have
            out.append(have)
            continue
        have["text"] = have.get("text") or d.get("text") or ""
        for p in d.get("places") or []:
            if p not in have["places"] and len(have["places"]) < curriculum_docs.MAX_PLACES:
                have["places"].append(p)
        for m in d.get("module_ids") or []:
            if m not in have["module_ids"]:
                have["module_ids"].append(m)
    return out


def shared_documents(courses: list[dict]) -> list[dict]:
    """Documents linked from (or attached to units in) more than one course:
    a connection between courses that nobody had to write down."""
    seen: dict[str, dict] = {}
    for c in courses:
        # Drafts' own attachments stay out until the page is shared.
        page_docs = [d for u in c["page"]["units"] for d in u.get("documents") or []] \
            if c["page"].get("status") in SHARED else []
        for d in list(c.get("documents") or []) + page_docs:
            entry = seen.setdefault(d["key"], {"key": d["key"], "url": d.get("url") or "", "kind": d.get("kind") or "link",
                                               "title": "", "keys": []})
            entry["title"] = entry["title"] or d.get("title") or d.get("text") or ""
            if c["key"] not in entry["keys"]:
                entry["keys"].append(c["key"])
    out = [d for d in seen.values() if len(d["keys"]) > 1]
    out.sort(key=lambda d: (-len(d["keys"]), d["title"].lower()))
    return out[:200]


def _public_page(page: dict) -> dict:
    if not page:
        return {"exists": False, "description": "", "units": [], "status": "", "updated_at": "", "updated_by": ""}
    return {
        "exists": True,
        "description": page.get("description") or "",
        "units": page.get("units") or [],
        "status": page.get("status") or "draft",
        "updated_at": page.get("updated_at") or "",
        "updated_by": page.get("updated_by") or "",
        "reviewed_at": page.get("reviewed_at") or "",
        "reviewed_by": page.get("reviewed_by") or "",
        "comment_count": len(page.get("comments") or []),
    }


SHARED = ("ready", "reviewed")  # statuses everyone can read


STOP_WORDS = set("""a an and the of to in on for from with by at as or is are be it its this that
your our their complete final unit units chapter part phase stage section sections
q1 q2 q3 q4 worksheet assignment due draft""".split())


def _words(title: str) -> set[str]:
    words = re.findall(r"[a-z]+", (title or "").lower())
    return {w for w in words if len(w) > 2 and w not in STOP_WORDS}


def repeats(courses: list[dict]) -> list[dict]:
    """Summatives in different courses this year that look like the same
    task: titles sharing nearly all their distinctive words (at least four),
    so "From Close Reading to Thesis Statement - Complete the Worksheet" and
    "Unit 1, From Close Reading to Thesis Statement Worksheet" match, but
    "Q1 Vocabulary Test" or "Chapter 1 Test" don't."""
    found: list[dict] = []
    items = [(c["key"], it["name"], _words(it["name"])) for c in courses for it in c["summatives"]]
    for i, (key, name, words) in enumerate(items):
        if len(words) < 4:
            continue
        for other_key, _, other in items[i + 1:]:
            if other_key == key or len(other) < 4:
                continue
            if len(words & other) / min(len(words), len(other)) >= 0.85:
                entry = next((f for f in found if key in f["keys"] and f["title"] == name), None)
                if entry is None:
                    entry = {"title": name, "keys": [key]}
                    found.append(entry)
                if other_key not in entry["keys"]:
                    entry["keys"].append(other_key)
    return found


def _years(year: str) -> list[str]:
    years = {year, current_year()}
    try:
        for p in _store().query(PAGES, "kind", "==", "page"):
            if p.get("year"):
                years.add(p["year"])
    except StoreError:
        pass
    return sorted(years, reverse=True)


# --- Pages ------------------------------------------------------------------------


@bp.route("/curriculum")
def page():
    if not (session.get("user") and session.get("desk")):
        return render_template("message.html", title="Open Scope & sequence from Canvas",
                               message="Open Scope & sequence from the left-hand menu in Canvas."), 401
    from .desk import csrf_token

    from . import spa

    shown = spa.page("curriculum", "Scope & sequence")
    if shown:
        return shown
    s = _settings()
    return render_template("curriculum.html", school_name=school_settings().name, csrf=csrf_token(),
                           admin=_admin(), menu_label=school_settings().menu_label)


@bp.route("/api/curriculum")
@_guard
def overview(access):
    year = request.args.get("year") or current_year()
    if not re.fullmatch(r"\d{4}-\d{2}", year):
        raise Refusal(400, "Choose a school year.")
    lists = lists_doc(year)
    refreshed = None
    if year == current_year():
        evidence = [e for e in _store().query(EVIDENCE, "year", "==", year) if not e.get("earlier")]
        if access["admin"] and (not evidence or _stale(evidence, [e["canvas_id"] for e in evidence], ADMIN_STALE)):
            refreshed = refresh(access, True, year)
        elif access["canvas_ids"] and _stale(evidence, access["canvas_ids"], TEACHER_STALE):
            refreshed = refresh(access, False, year)
    built = build_map(year, lists, include_hidden=access["lead"])
    me = _me()
    mine = _my_departments(access, built["courses"])
    for c in built["courses"]:
        manual = next((m for m in lists["manual"] if m["key"] == c["key"]), None)
        c["can_edit"] = _can_edit(access, c["key"], year, None, manual)
        c["mine"] = c["key"] in access["keys"] or me["id"] in _editor_ids(c)
        c["in_department"] = access["lead"] or c["mine"] or c["department"] in mine
        if not c["in_department"] and c["page"]["status"] not in SHARED:
            # A draft is the department's until its teacher marks it ready.
            c["page"] = {**_public_page({}), "exists": c["page"]["exists"], "private": c["page"]["exists"],
                         "status": c["page"]["status"]}
        if not c["in_department"]:
            c["page"].pop("comment_count", None)
        c.pop("editors", None)
        c["doc_count"] = len(c.pop("documents", None) or [])
    return jsonify({
        "year": year,
        "current_year": current_year(),
        "years": _years(year),
        "me": {"name": me["name"], "lead": access["lead"], "admin": access["admin"], "keys": access["keys"],
               "settings": bool(settings_store.my_areas())},
        "lists": {**{k: lists[k] for k in ("big_idea_label", "kinds", "items")},
                  "manual": lists["manual"] if access["lead"] else [],
                  "extra_departments": lists["departments"] if access["lead"] else []},
        "big_idea_labels": list(BIG_IDEA_LABELS),
        "types": TYPES,
        "refreshed": refreshed,
        "canvas_url": _settings().canvas_base_url,
        "year_start": _year_start(year),
        "prereqs": prerequisites(built["courses"], _planner_after()),
        "drive_titles": bool(getattr(current_app.extensions.get("drive"), "enabled", False)),
        **built,
    })


def _year_start(year: str) -> str:
    """The first day of a school year, for the timeline."""
    try:
        return date(int(year[:4]), school_settings().year_start_month, 1).isoformat()
    except (ValueError, TypeError):
        return ""


@bp.route("/api/curriculum/courses/<key>")
@_guard
def course_detail(access, key):
    year = request.args.get("year") or current_year()
    if not re.fullmatch(r"\d{4}-\d{2}", year):
        raise Refusal(400, "Choose a school year.")
    doc = _store().get(PAGES, f"{year}_{key}") or {}
    last = _last_year(year)
    prior = _store().get(PAGES, f"{last}_{key}") if last else None
    lists = lists_doc(year)
    manual = next((m for m in lists["manual"] if m["key"] == key), None)
    inside = _in_department(access, key, year, lists)
    return jsonify({
        "key": key,
        "year": year,
        "can_edit": _can_edit(access, key, year, doc, manual),
        "can_comment": inside and year == current_year(),
        "comments": (doc.get("comments") or []) if inside else None,
        "history": list(reversed(doc.get("history") or []))[:30] if inside else [],
        "types": doc.get("types") or {},
        "last_year": {"year": last, "units": len(prior.get("units") or [])} if prior else None,
        "earlier_years": earlier_years(key, year),
        "earlier_read_at": (_store().get(META, EARLIER_READ) or {}).get(key, ""),
        "review_record": sorted(
            ({**r, "year": p["year"]} for p in _store().query(PAGES, "key", "==", key) if p.get("year")
             for r in _reviews(p)), key=lambda r: r["at"], reverse=True) if inside else [],
    })


def _last_year(year: str) -> str:
    try:
        first = int(year[:4]) - 1
    except ValueError:
        return ""
    return f"{first}-{str(first + 1)[-2:]}"


def _clean_units(raw, lists: dict) -> list[dict]:
    if not isinstance(raw, list):
        raise Refusal(400, "Units must be a list.")
    if len(raw) > MAX_UNITS:
        raise Refusal(400, f"A course can have up to {MAX_UNITS} units.")
    kinds = {k["id"] for k in lists["kinds"]}
    units = []
    for u in raw:
        if not isinstance(u, dict):
            continue
        title = _text(u.get("title"), 200)
        sessions = u.get("sessions")
        try:
            sessions = int(sessions) if sessions not in (None, "") else None
        except (TypeError, ValueError):
            raise Refusal(400, f"Class sessions for “{title or 'a unit'}” should be a number.")
        if sessions is not None and not 0 < sessions <= 200:
            raise Refusal(400, f"Class sessions for “{title or 'a unit'}” should be between 1 and 200.")

        def notes(items):
            out = []
            for it in (items or [])[:MAX_ITEMS]:
                if isinstance(it, dict) and it.get("id"):
                    out.append({"id": _text(it["id"], 40), "note": _text(it.get("note"), 600)})
            return out

        examples = []
        for x in (u.get("examples") or [])[:MAX_ITEMS]:
            try:
                examples.append(int(x))
            except (TypeError, ValueError):
                continue
        units.append({
            "id": _text(u.get("id"), 40) or new_id(),
            "title": title,
            "sessions": sessions,
            "description": _text(u.get("description")),
            "big_ideas": _text(u.get("big_ideas")),
            "checks": {kind: notes(items) for kind, items in (u.get("checks") or {}).items()
                       if kind in kinds and isinstance(items, list)},
            "examples": examples,
            "materials": _text(u.get("materials")),
            "links": [_text(k, 40) for k in (u.get("links") or [])[:MAX_ITEMS] if k],
            "documents": _clean_documents(u.get("documents"), title),
        })
    return units


def _clean_documents(raw, unit: str) -> list[dict]:
    """A unit's documents: links to Google Drive documents found in Canvas,
    or any web link a teacher pastes."""
    out, keys = [], set()
    for d in (raw if isinstance(raw, list) else [])[:MAX_UNIT_DOCS]:
        if not isinstance(d, dict):
            continue
        url = _text(d.get("url"), 500)
        if not re.match(r"^https://[^\s/]+\.[^\s]+$", url):
            raise Refusal(400, f"A document on “{unit or 'a unit'}” needs a web address starting with https://.")
        g = curriculum_docs.parse_google(url)
        key = g["key"] if g else "u:" + url.lower()[:300]
        if key in keys:
            continue
        keys.add(key)
        kind = _text(d.get("kind"), 20)
        out.append({"key": key, "url": url, "title": _text(d.get("title"), 200) or url,
                    "kind": kind if kind in curriculum_docs.KIND_NAMES else (g["kind"] if g else "link")})
    return out


def _history(doc: dict, what: str) -> list[dict]:
    me = _me()
    h = list(doc.get("history") or [])
    h.append({"at": _iso(_now()), "by": me["name"], "what": what})
    return h[-HISTORY_KEEP:]


# The review record: every review, send-back and change after review, kept
# for good (history is trimmed), so a school can show how its program is
# looked at and refined year over year.
REVIEW_KINDS = {"Marked reviewed": "reviewed", "Sent back to the teacher": "sent_back",
                "Edited after review, so it's back to ready for review": "changed"}


def _log_review(doc: dict, outcome: str, note: str = "") -> list[dict]:
    me = _me()
    log = list(_reviews(doc))
    log.append({"at": _iso(_now()), "by": me["name"], "by_id": me["id"], "outcome": outcome, "note": note})
    return log


def _reviews(doc: dict) -> list[dict]:
    """A page's review record; pages reviewed before it was kept are read
    from their change history."""
    if "reviews" in doc:
        return doc["reviews"]
    return [{"at": h["at"], "by": h.get("by", ""), "outcome": REVIEW_KINDS[h["what"]], "note": ""}
            for h in doc.get("history") or [] if h.get("what") in REVIEW_KINDS]


def review_record(keys: set | None = None) -> dict:
    """Every course page's reviews across school years, newest year first."""
    pages = [p for p in _store().all(PAGES) if p.get("year") and (keys is None or p.get("key") in keys)]
    years = sorted({p["year"] for p in pages}, reverse=True)
    about: dict[str, dict] = {}
    for y in sorted(years):  # later years' names win
        try:
            for c in build_map(y, lists_doc(y))["courses"]:
                about[c["key"]] = {"name": c["name"], "department": c["department"], "code": c.get("code") or ""}
        except StoreError:
            continue
    courses: dict[str, dict] = {}
    for p in pages:
        key = p.get("key") or p["id"].split("_", 1)[-1]
        known = about.get(key) or {"name": p.get("name") or key, "code": p.get("code") or "",
                                   "department": department_of(p.get("code") or "", school_settings().departments)}
        c = courses.setdefault(key, {"key": key, **known, "years": {}, "last": None})
        log = _reviews(p)
        c["years"][p["year"]] = {"status": p.get("status") or "draft", "reviews": log}
        for r in log:
            if r["outcome"] == "reviewed" and (not c["last"] or r["at"] > c["last"]["at"]):
                c["last"] = {"at": r["at"], "by": r.get("by", ""), "year": p["year"]}
    rows = sorted(courses.values(), key=lambda c: (c["department"].lower(), c["name"].lower()))
    return {"years": years, "courses": rows}


def _dated(record: dict, year: str) -> dict:
    """For the document: readable dates, and courses not reviewed this
    school year or last."""
    recent = (year, _last_year(year))
    record["stale"] = [c["name"] for c in record["courses"] if not c["last"] or c["last"]["year"] not in recent]
    tz = ZoneInfo(school_settings().timezone)
    for c in record["courses"]:
        for y in c["years"].values():
            for r in y["reviews"]:
                t = parse_time(r.get("at"))
                r["day"] = f"{t.astimezone(tz):%b} {t.astimezone(tz).day}, {t.astimezone(tz).year}" if t else ""
    return record


@bp.route("/api/curriculum/reviews")
@_guard
def reviews(access):
    """The program's review record, for curriculum leads."""
    if not access["lead"]:
        raise Refusal(403, "The review record is for curriculum leads.")
    return jsonify(review_record())


def _known_course(key: str, year: str, lists: dict) -> dict:
    built = build_map(year, lists)
    c = next((c for c in built["courses"] if c["key"] == key), None)
    if not c:
        raise Refusal(404, "That course isn't on this year's map.")
    return c


@bp.route("/api/curriculum/courses/<key>", methods=["POST"])
@_guard
def save_course(access, key):
    body = request.get_json(silent=True) or {}
    year = current_year()
    lists = lists_doc()
    course = _known_course(key, year, lists)
    manual = next((m for m in lists["manual"] if m["key"] == key), None)
    if not _can_edit(access, key, year, None, manual):
        raise Refusal(403, "Only this course's teachers and curriculum leads can change its page.")
    units = _clean_units(body.get("units"), lists)
    description = _text(body.get("description"))
    status = "ready" if body.get("status") in SHARED else "draft"
    ids = {it["id"] for it in course["summatives"]}
    types = {str(k): v for k, v in (body.get("types") or {}).items()
             if v in TYPES and str(k).isdigit() and int(k) in ids}
    doc_id = f"{year}_{key}"
    store = _store()
    fields = {"description": description, "units": units, "status": status, "types": types,
              "updated_at": _iso(_now()), "updated_by": _me()["name"]}
    if store.get(PAGES, doc_id) is None:
        store.put(PAGES, doc_id, {"kind": "page", "key": key, "year": year, "code": course["code"],
                                  "name": course["name"], "comments": [], "history": [], "status": "draft"})

    def change(doc):
        before = doc.get("status") or "draft"
        def bare(us):  # unit ids don't count as a change
            return [{k: v for k, v in u.items() if k != "id"} for u in us]
        same = (doc.get("description") or "") == description and bare(doc.get("units") or []) == bare(units) \
            and (doc.get("types") or {}) == types
        new = status
        if status == "ready" and before == "reviewed" and same:
            new = "reviewed"  # saved without changes: the review still stands
        if status == "ready" and before == "reviewed" and not same:
            what = "Edited after review, so it's back to ready for review"
            doc["reviews"] = _log_review(doc, "changed")
        elif status == "ready" and before not in SHARED:
            what = "Marked ready for review"
        else:
            what = "Edited"
        doc.update({**fields, "status": new})
        if new != "reviewed":
            doc.pop("reviewed_at", None)
            doc.pop("reviewed_by", None)
        doc["history"] = _history(doc, what)
        return doc

    saved = store.update(PAGES, doc_id, change)
    current_app.logger.info("curriculum page %s saved by user %s", doc_id, _me()["id"])
    return jsonify({"page": _public_page(saved)})


@bp.route("/api/curriculum/courses/<key>/copy", methods=["POST"])
@_guard
def copy_last_year(access, key):
    year = current_year()
    lists = lists_doc()
    course = _known_course(key, year, lists)
    manual = next((m for m in lists["manual"] if m["key"] == key), None)
    if not _can_edit(access, key, year, None, manual):
        raise Refusal(403, "Only this course's teachers and curriculum leads can change its page.")
    store = _store()
    if (store.get(PAGES, f"{year}_{key}") or {}).get("units"):
        raise Refusal(409, "This year's page already has units.")
    prior = store.get(PAGES, f"{_last_year(year)}_{key}")
    if not prior:
        raise Refusal(404, "There's no page for this course last year.")
    units = [dict(u) for u in prior.get("units") or []]  # examples stay: last year's summatives are still shown
    doc = {"kind": "page", "key": key, "year": year, "code": course["code"], "name": course["name"],
           "description": prior.get("description") or "", "units": units, "status": "draft", "types": {},
           "comments": [], "updated_at": _iso(_now()), "updated_by": _me()["name"]}
    doc["history"] = _history({}, f"Started from {_last_year(year)}")
    store.put(PAGES, f"{year}_{key}", doc)
    return jsonify({"page": _public_page(doc)})


@bp.route("/api/curriculum/courses/<key>/review", methods=["POST"])
@_guard
def review(access, key):
    """A curriculum lead marks a page reviewed, or sends it back with a comment."""
    if not access["lead"]:
        raise Refusal(403, "Curriculum leads review course pages.")
    body = request.get_json(silent=True) or {}
    action = body.get("action")
    text = _text(body.get("comment"), 2000)
    if action not in ("reviewed", "send_back"):
        raise Refusal(400, "Mark it reviewed or send it back.")
    if action == "send_back" and not text:
        raise Refusal(400, "Say what to change, so the teacher knows.")
    year = current_year()
    store = _store()
    doc_id = f"{year}_{key}"
    page = store.get(PAGES, doc_id)
    if not page or page.get("status") not in SHARED:
        raise Refusal(409, "This page isn't ready for review. Its teacher marks it ready first.")
    if action == "reviewed" and page.get("status") == "reviewed":
        raise Refusal(409, "This page is already reviewed.")
    me = _me()
    now = _iso(_now())

    def change(doc):
        doc["reviews"] = _log_review(doc, "reviewed" if action == "reviewed" else "sent_back", text)
        if action == "reviewed":
            doc.update({"status": "reviewed", "reviewed_at": now, "reviewed_by": me["name"]})
            doc["history"] = _history(doc, "Marked reviewed")
        else:
            doc["status"] = "draft"
            doc.pop("reviewed_at", None)
            doc.pop("reviewed_by", None)
            doc["history"] = _history(doc, "Sent back to the teacher")
        if text:
            doc["comments"] = (doc.get("comments") or []) + [
                {"id": new_id(), "at": now, "by": me["name"], "by_id": me["id"], "text": text}]
        return doc

    saved = store.update(PAGES, doc_id, change)
    current_app.logger.info("curriculum page %s %s by user %s", doc_id, action, me["id"])
    return jsonify({"page": _public_page(saved), "comments": saved.get("comments") or []})


def home_items() -> list[dict]:
    """For Home: course pages waiting for a curriculum lead. Store reads only."""
    if not settings_store.feature_on("curriculum"):
        return []
    me = _me()
    if not (_admin() or (me["id"] > 0 and me["id"] in settings_store.editor_ids("curriculum"))):
        return []
    waiting = [p for p in _store().query(PAGES, "year", "==", current_year()) if p.get("status") == "ready"]
    if not waiting:
        return []
    n = len(waiting)
    return [{"area": "curriculum", "kind": "lead", "href": "/curriculum#progress",
             "title": f"{n} course page{'s' if n != 1 else ''} to review",
             "detail": "Marked ready by " + ("its teacher" if n == 1 else "their teachers") + " for Scope & sequence",
             "urgent": False}]


@bp.route("/api/curriculum/courses/<key>/comments", methods=["POST"])
@_guard
def comment(access, key):
    text = _text((request.get_json(silent=True) or {}).get("text"), 2000)
    if not text:
        raise Refusal(400, "Write a comment first.")
    year = current_year()
    lists = lists_doc()
    course = _known_course(key, year, lists)
    if not _in_department(access, key, year, lists):
        raise Refusal(403, "Comments on a course are for its department and curriculum leads.")
    store = _store()
    doc_id = f"{year}_{key}"
    if store.get(PAGES, doc_id) is None:
        store.put(PAGES, doc_id, {"kind": "page", "key": key, "year": year, "code": course["code"],
                                  "name": course["name"], "description": "", "units": [], "status": "draft",
                                  "types": {}, "comments": [], "history": [], "updated_at": "", "updated_by": ""})
    me = _me()
    entry = {"id": new_id(), "at": _iso(_now()), "by": me["name"], "by_id": me["id"], "text": text}

    def change(doc):
        doc["comments"] = (doc.get("comments") or []) + [entry]
        return doc

    saved = store.update(PAGES, doc_id, change)
    return jsonify({"comments": saved["comments"]})


# --- Shared lists (curriculum leads) -------------------------------------------------


def _uses(year: str) -> dict[str, int]:
    """How many of this year's units check each list item."""
    counts: dict[str, int] = {}
    for p in _pages(year).values():
        for u in p.get("units") or []:
            for items in (u.get("checks") or {}).values():
                for it in items:
                    counts[it["id"]] = counts.get(it["id"], 0) + 1
    return counts


def _clean_kinds(raw, current: list[dict]) -> list[dict]:
    out, seen = [], set()
    for k in (raw or [])[:12]:
        if not isinstance(k, dict):
            continue
        name = _text(k.get("name"), 60)
        if not name or name.lower() in seen:
            continue
        seen.add(name.lower())
        kid = re.sub(r"[^a-z0-9-]+", "-", _text(k.get("id"), 40).lower()).strip("-") or "k-" + new_id()[:8]
        out.append({"id": kid, "name": name, "per_department": bool(k.get("per_department"))})
    if not out:
        raise Refusal(400, "Keep at least one list.")
    return out


def _clean_items(raw, kinds: set[str]) -> list[dict]:
    out, seen = [], set()
    for it in (raw or [])[:600]:
        if not isinstance(it, dict):
            continue
        name = _text(it.get("name"), 120)
        kind = _text(it.get("kind"), 40)
        dept = _text(it.get("department"), 80)
        if not name or kind not in kinds:
            continue
        sig = (kind, dept.lower(), name.lower())
        if sig in seen:
            raise Refusal(400, f"“{name}” is on the list twice. Merge them instead.")
        seen.add(sig)
        out.append({"id": _text(it.get("id"), 40) or new_id(), "kind": kind, "name": name,
                    "description": _text(it.get("description"), 600), "department": dept,
                    "retired": bool(it.get("retired"))})
    return out


@bp.route("/api/curriculum/lists", methods=["POST"])
@_guard
def save_lists(access):
    """Change this year's shared lists. Earlier years keep their own."""
    if not access["lead"]:
        raise Refusal(403, "Only curriculum leads can change the shared lists.")
    body = request.get_json(silent=True) or {}
    year = current_year()
    lists = lists_doc(year)
    changes: dict = {}
    kinds = lists["kinds"]
    if "kinds" in body:
        kinds = _clean_kinds(body["kinds"], lists["kinds"])
        kept = {k["id"] for k in kinds}
        for k in lists["kinds"]:
            if k["id"] not in kept and any(i["kind"] == k["id"] for i in lists["items"]):
                raise Refusal(400, f"“{k['name']}” still has items. Remove or move them first.")
        changes["kinds"] = kinds
    if "items" in body:
        items = _clean_items(body["items"], {k["id"] for k in kinds})
        kept = {i["id"] for i in items}
        uses = _uses(year)
        names = item_names(lists)
        gone = [i for i in lists["items"] if i["id"] not in kept and uses.get(i["id"])]
        if gone:
            raise Refusal(400, "“" + names[gone[0]["id"]] + f"” is checked on {uses[gone[0]['id']]} unit(s). "
                          "Retire it, or merge it into another item, instead of removing it.")
        changes["items"] = items
    if "big_idea_label" in body:
        label = _text(body["big_idea_label"], 60)
        if not label:
            raise Refusal(400, "Name the big-idea field.")
        changes["big_idea_label"] = label
    if "departments" in body:
        changes["departments"] = [d for d in (_text(x, 80) for x in body["departments"] or []) if d][:30]
    if "courses" in body:
        cleaned = {}
        for key, meta in (body["courses"] or {}).items():
            if not isinstance(meta, dict):
                continue
            row = {}
            if meta.get("department"):
                row["department"] = _text(meta["department"], 80)
            if meta.get("grades"):
                row["grades"] = _text(meta["grades"], 40)
            if isinstance(meta.get("order"), (int, float)):
                row["order"] = int(meta["order"])
            if meta.get("hidden"):
                row["hidden"] = True
            if row:
                cleaned[_text(key, 40)] = row
        changes["courses"] = cleaned
    if "manual" in body:
        manual = []
        for m in (body["manual"] or [])[:60]:
            if not isinstance(m, dict) or not _text(m.get("name"), 120):
                continue
            manual.append({
                "key": _text(m.get("key"), 40) or "m-" + new_id()[:8],
                "name": _text(m.get("name"), 120),
                "department": _text(m.get("department"), 80),
                "grades": _text(m.get("grades"), 40),
                "teachers": [_text(t, 80) for t in m.get("teachers") or [] if _text(t, 80)][:10],
                "editors": [{"id": int(e["id"]), "name": _text(e.get("name"), 120)} for e in m.get("editors") or []
                            if isinstance(e, dict) and str(e.get("id", "")).isdigit()][:10],
            })
        changes["manual"] = manual
    _save_lists(year, changes)
    current_app.logger.info("curriculum lists changed by user %s: %s", _me()["id"], sorted(changes))
    return jsonify({"ok": True})


CATALOG_TEXT = 4000


def read_catalog(text: str, courses: list[dict]) -> tuple[dict[str, str], list[str]]:
    """Descriptions pasted from the course catalog (the school's information
    system or website), matched to this year's courses. Each row is a course
    code or name and its description, separated by a tab (copied from a
    spreadsheet) or a comma (a CSV export, quoted as usual). A header row
    naming the columns (Code, Name or Title, Description) is followed;
    otherwise the first column names the course and the last describes it.
    Returns {course key: description} and the rows that matched no course."""
    import csv
    import io

    text = (text or "").strip()
    if not text:
        return {}, []
    delim = "\t" if "\t" in text.split("\n", 1)[0] else ","
    rows = [[c.strip() for c in r] for r in csv.reader(io.StringIO(text), delimiter=delim) if any(c.strip() for c in r)]
    by_key = {c["key"].lower(): c["key"] for c in courses}
    by_code = {(c.get("code") or "").strip().lower(): c["key"] for c in courses if c.get("code")}
    by_name = {}
    for c in courses:
        by_name.setdefault(re.sub(r"\s+", " ", c["name"]).strip().lower(), c["key"])
    ids, desc_col = [0], -1
    head = [h.lower() for h in rows[0]] if rows else []
    if head and all(len(h) <= 40 for h in head) and any("descri" in h for h in head):  # a header row
        desc_col = next(i for i, h in enumerate(head) if "descri" in h)
        ids = [i for i, h in enumerate(head) if i != desc_col and any(w in h for w in ("code", "number", "id", "name",
                                                                                       "title", "course"))] or [0]
        rows = rows[1:]
    found: dict[str, str] = {}
    missed: list[str] = []
    for r in rows:
        if len(r) < 2:
            continue
        description = _text(r[desc_col], CATALOG_TEXT)
        names = [r[i] for i in ids if i < len(r) and r[i]]
        key = None
        for n in names:
            low = re.sub(r"\s+", " ", n).strip().lower()
            key = by_code.get(low) or by_key.get(course_key(n).lower()) or by_name.get(low)
            if key:
                break
        if key and description:
            found[key] = description
        elif description:
            missed.append(" / ".join(names) or r[0])
    return found, missed


@bp.route("/api/curriculum/catalog", methods=["POST"])
@_guard
def save_catalog(access):
    """Leads paste the published course descriptions; each course page that
    has none yet starts from its catalog text (teachers can change it)."""
    if not access["lead"]:
        raise Refusal(403, "Only curriculum leads can add catalog descriptions.")
    body = request.get_json(silent=True) or {}
    year = current_year()
    lists = lists_doc(year)
    if body.get("clear"):
        _save_lists(year, {"catalog": {}})
        return jsonify({"ok": True, "matched": 0, "missed": [], "count": 0})
    courses = build_map(year, lists, include_hidden=True)["courses"]
    found, missed = read_catalog(str(body.get("text") or "")[:400_000], courses)
    if not found and not missed:
        raise Refusal(400, "Paste rows with a course code or name and its description.")
    catalog = {**lists["catalog"], **found}
    _save_lists(year, {"catalog": catalog})
    current_app.logger.info("curriculum catalog: %s descriptions added by user %s", len(found), _me()["id"])
    return jsonify({"ok": True, "matched": len(found), "missed": missed[:50], "count": len(catalog)})


def _save_lists(year: str, changes: dict) -> None:
    store = _store()
    lists_doc(year)  # makes sure this year's copy exists
    if store.get(META, _lists_id(year)) is None:
        store.put(META, _lists_id(year), {})
    store.update(META, _lists_id(year), lambda doc: {**doc, **changes})


@bp.route("/api/curriculum/lists/merge", methods=["POST"])
@_guard
def merge_items(access):
    """Fold some list items into one: every unit that checked any of them
    now checks the one kept, and their sentences are combined."""
    if not access["lead"]:
        raise Refusal(403, "Only curriculum leads can change the shared lists.")
    body = request.get_json(silent=True) or {}
    year = current_year()
    lists = lists_doc(year)
    by_id = {i["id"]: i for i in lists["items"]}
    keep = by_id.get(_text(body.get("keep"), 40))
    merging = [by_id.get(_text(x, 40)) for x in body.get("merge") or []]
    if not keep or not merging or None in merging or keep in merging:
        raise Refusal(400, "Choose the item to keep and at least one other to merge into it.")
    if any(m["kind"] != keep["kind"] for m in merging):
        raise Refusal(400, "Only items in the same list can be merged.")
    gone = {m["id"] for m in merging}
    store = _store()
    changed_units = 0
    for doc_id in [f"{year}_{k}" for k in _pages(year)]:
        def change(doc):
            nonlocal changed_units
            for u in doc.get("units") or []:
                items = (u.get("checks") or {}).get(keep["kind"]) or []
                if not any(it["id"] in gone for it in items):
                    continue
                changed_units += 1
                notes = [it.get("note", "") for it in items if it["id"] == keep["id"] or it["id"] in gone]
                note = " ".join(dict.fromkeys(n.strip() for n in notes if n and n.strip()))
                rest = [it for it in items if it["id"] != keep["id"] and it["id"] not in gone]
                u["checks"][keep["kind"]] = rest + [{"id": keep["id"], "note": note[:600]}]
            return doc
        store.update(PAGES, doc_id, change)
    names = ", ".join(m["name"] for m in merging)
    _save_lists(year, {"items": [i for i in lists["items"] if i["id"] not in gone]})
    current_app.logger.info("curriculum: user %s merged %s into %s", _me()["id"], sorted(gone), keep["id"])
    return jsonify({"ok": True, "units": changed_units, "message": f"Merged {names} into {keep['name']}."})


# --- Courses from earlier years ----------------------------------------------------
# A course that isn't running this school year (taught every other year, or
# last offered a while ago) can still go on this year's map: its Canvas
# course from an earlier year supplies the summatives, and its teachers (and
# whoever added it) can write the page.


def _earlier_choices(client: CanvasClient, access: dict, q: str) -> list[dict]:
    year = current_year()
    rows = None
    if access["admin"] or access["lead"]:
        try:
            rows = _account_courses(client, {"search_term": q} if len(q) >= 3 else None)
        except CanvasPermissionError:
            rows = None  # a lead whose Canvas role can't list every course: their own
    if rows is None:
        rows = _my_canvas_courses(client)
    ql = q.lower()
    rows = [c for c in rows if c["year"] and c["year"] < year
            and (not ql or ql in c["name"].lower() or ql in c["code"].lower())]
    rows.sort(key=lambda c: (c["year"], c["term"]), reverse=True)
    return rows


@bp.route("/api/curriculum/earlier")
@_guard
def earlier_courses(access):
    """Canvas courses from earlier school years to add to this year's map:
    any course for admins and curriculum leads, a teacher's own for teachers."""
    if not access["staff"]:
        raise Refusal(403, "Only teachers and curriculum leads can add courses.")
    q = _text(request.args.get("q"), 80).strip()
    rows = _earlier_choices(_client(), access, q)[:40]
    added = {e["canvas_id"] for e in lists_doc()["earlier"]}
    return jsonify({"courses": [{**{k: c[k] for k in ("id", "name", "code", "term", "year", "teachers")},
                                 "added": c["id"] in added} for c in rows]})


@bp.route("/api/curriculum/earlier", methods=["POST"])
@_guard
def add_earlier(access):
    """{"canvas_id", "q"}: put an earlier year's Canvas course on this year's map."""
    if not access["staff"]:
        raise Refusal(403, "Only teachers and curriculum leads can add courses.")
    body = request.get_json(silent=True) or {}
    cid = body.get("canvas_id")
    if not str(cid).isdigit():
        raise Refusal(400, "Choose a course.")
    client = _client()
    q = _text(body.get("q"), 80).strip()
    course = next((c for c in _earlier_choices(client, access, q) if c["id"] == int(cid)), None)
    if course is None and q:
        course = next((c for c in _earlier_choices(client, access, "") if c["id"] == int(cid)), None)
    if course is None:
        raise Refusal(404, "That course isn't one you can add. Courses from this school year are on the map already.")
    year = current_year()
    me = _me()
    ev = _course_evidence(client, course, year, me["name"], school_settings(), _now())
    ev["earlier"] = True
    ev["from_year"] = course["year"]
    _store().put(EVIDENCE, f"{year}_{course['id']}", ev)
    editors = [{"id": t, "name": n} for t, n in zip(course["teacher_ids"], course["teachers"])]
    if not access["lead"] and me["id"] not in {e["id"] for e in editors}:
        editors.append({"id": me["id"], "name": me["name"]})
    entry = {"canvas_id": course["id"], "key": ev["key"], "name": course["name"], "code": course["code"],
             "term": course["term"], "from_year": course["year"], "editors": editors,
             "added_by": me["name"], "added_at": _iso(_now())}
    rest = [e for e in lists_doc(year)["earlier"] if e["canvas_id"] != course["id"]]
    _save_lists(year, {"earlier": rest + [entry]})
    current_app.logger.info("curriculum: user %s added earlier course %s", me["id"], course["id"])
    return jsonify({"ok": True, "key": ev["key"], "summatives": len(ev["summatives"])})


@bp.route("/api/curriculum/earlier/remove", methods=["POST"])
@_guard
def remove_earlier(access):
    """{"canvas_id"}: take an earlier year's course back off this year's map.
    A page already written for it stays."""
    year = current_year()
    body = request.get_json(silent=True) or {}
    cid = int(body["canvas_id"]) if str(body.get("canvas_id", "")).isdigit() else 0
    entries = lists_doc(year)["earlier"]
    entry = next((e for e in entries if e["canvas_id"] == cid), None)
    if entry is None:
        raise Refusal(404, "That course isn't on this year's map.")
    if not (access["lead"] or _me()["id"] in _editor_ids(entry)):
        raise Refusal(403, "Only curriculum leads, or the course's teachers, can take it off the map.")
    _store().delete(EVIDENCE, f"{year}_{cid}")
    _save_lists(year, {"earlier": [e for e in entries if e["canvas_id"] != cid]})
    return jsonify({"ok": True})


# --- Earlier years of the same course -------------------------------------------------
# A course code (M500) that ran before, with whichever teacher, is the same
# course. Its earlier Canvas courses are read on request and kept like any
# year's evidence, so a course page can pick example summatives from any year.

EARLIER_YEARS = 8   # how far back to look
EARLIER_READ = "earlier-read"  # META doc: course key -> when its earlier years were read


def _past_same_code(client: CanvasClient, access: dict, keys: set[str], search: str = "") -> list[dict]:
    year = current_year()
    oldest = f"{int(year[:4]) - EARLIER_YEARS}"
    rows = None
    if access["admin"] or access["lead"]:
        try:
            rows = _account_courses(client, {"search_term": search} if len(search) >= 3 else None)
        except CanvasPermissionError:
            rows = None  # a lead whose Canvas role can't list every course: their own
    if rows is None:
        rows = _my_canvas_courses(client)
    return [c for c in rows if c["code"] and c["year"] and oldest <= c["year"] < year
            and course_key(c["code"], c["id"]) in keys]


def read_earlier_years(access: dict, keys: set[str], search: str = "") -> dict:
    client = _client()
    found = _past_same_code(client, access, keys, search)
    by_year: dict[str, list[dict]] = {}
    for c in found:
        by_year.setdefault(c["year"], []).append(c)
    skipped = []
    for y, courses in by_year.items():
        skipped += _save_evidence(courses, y)
    stamp = _iso(_now())
    store = _store()
    if store.get(META, EARLIER_READ) is None:
        store.put(META, EARLIER_READ, {})
    store.update(META, EARLIER_READ, lambda d: {**d, **{k: stamp for k in keys}})
    return {"courses": len(found) - len(skipped), "skipped": skipped}


def earlier_years(key: str, before: str) -> list[dict]:
    """This course's Canvas courses from years before `before`, newest first."""
    out = [{"year": e["year"], "term": e.get("term") or "", "teachers": e.get("teachers") or [],
            "canvas_id": e["canvas_id"], "fetched_at": e.get("fetched_at") or "",
            "summatives": e.get("summatives") or []}
           for e in _store().query(EVIDENCE, "key", "==", key)
           if e.get("year") and e["year"] < before and not e.get("earlier")]
    out.sort(key=lambda e: (e["year"], e["term"]), reverse=True)
    return out


@bp.route("/api/curriculum/courses/<key>/earlier-years", methods=["POST"])
@_guard
def read_course_earlier(access, key):
    """Read this course code's Canvas courses from earlier years: every one
    for admins and leads, a teacher's own otherwise."""
    if not access["staff"]:
        raise Refusal(403, "Only teachers and curriculum leads can read courses from Canvas.")
    course = _known_course(key, current_year(), lists_doc())
    out = read_earlier_years(access, {key}, course.get("code") or "")
    return jsonify({**out, "earlier_years": earlier_years(key, current_year())})


@bp.route("/api/curriculum/earlier-years", methods=["POST"])
@_guard
def read_all_earlier(access):
    """Leads: read earlier years for every course on this year's map."""
    if not access["lead"]:
        raise Refusal(403, "Only curriculum leads can read every course's earlier years.")
    keys = {c["key"] for c in build_map(current_year(), lists_doc(), include_hidden=True)["courses"] if c.get("code")}
    return jsonify(read_earlier_years(access, keys))


# --- Canvas modules, to start units from -----------------------------------------
# Teachers who organize Canvas by unit can start their page from it: each
# module they tick becomes a unit, in order, titled like the module, with the
# summatives inside it as the unit's examples. Only module and item titles
# are read. Modules named like weeks or resources aren't ticked to start.

NOT_A_UNIT = re.compile(r"^\s*(week|wk|day)\b|start here|getting started|welcome|resources|syllabus|course info"
                        r"|course materials|announcements|orientation|templates?\b|archive", re.I)


def _norm_title(t: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", KIND_PREFIX.sub("", t or "").lower()).strip()


def _modules(client: CanvasClient, canvas_id: int, summatives: list[dict]) -> list[dict]:
    by_id = {s["id"]: s["id"] for s in summatives}
    by_title = {_norm_title(s["name"]): s["id"] for s in summatives}
    out = []
    for m in client.get_all(f"/courses/{canvas_id}/modules", {"include[]": ["items"]}):
        items = m.get("items")
        if items is None:
            items = client.get_all(f"/courses/{canvas_id}/modules/{m['id']}/items")
        sums = []
        for it in items or []:
            sid = by_id.get(it.get("content_id")) if it.get("type") == "Assignment" else None
            sid = sid or by_title.get(_norm_title(it.get("title") or ""))
            if sid and sid not in sums:
                sums.append(sid)
        name = (m.get("name") or "").strip()
        out.append({"id": m["id"], "name": name, "position": m.get("position") or 0,
                    "items": len(items or []), "summatives": sums,
                    "unit_like": bool(name) and bool(items) and not NOT_A_UNIT.search(name)})
    out.sort(key=lambda m: m["position"])
    return out


@bp.route("/api/curriculum/courses/<key>/modules")
@_guard
def course_modules(access, key):
    """This course's Canvas modules, this year's and earlier years', for
    starting units from them. Courses Canvas won't show this person are
    listed as skipped (a teacher can read only their own)."""
    year = current_year()
    lists = lists_doc(year)
    manual = next((m for m in lists["manual"] if m["key"] == key), None)
    if not _can_edit(access, key, year, None, manual):
        raise Refusal(403, "Only this course's teachers and curriculum leads can change its page.")
    course = _known_course(key, year, lists)
    sources = [{"canvas_id": e["canvas_id"], "year": e["year"], "term": e.get("term") or "",
                "teachers": e.get("teachers") or [], "summatives": e.get("summatives") or []}
               for e in _store().query(EVIDENCE, "key", "==", key) if e.get("year") and e["year"] <= year]
    if not sources and not course.get("canvas_ids"):
        return jsonify({"sources": [], "skipped": []})
    sources.sort(key=lambda s: (s["year"], s["term"]), reverse=True)
    client = _client()
    out, skipped = [], []
    for s in sources[:12]:
        label = f"{s['year']}" + (f", {s['term']}" if s["term"] else "") + (f" ({', '.join(s['teachers'])})" if s["teachers"] else "")
        try:
            mods = _modules(client, s["canvas_id"], s["summatives"])
        except CanvasAuthError:
            raise
        except CanvasError:
            skipped.append(label)
            continue
        if mods:
            out.append({"canvas_id": s["canvas_id"], "year": s["year"], "label": label, "modules": mods})
    return jsonify({"sources": out, "skipped": skipped})


# --- Documents linked from Canvas ---------------------------------------------
# Google Drive documents linked in a course's Canvas modules, assignments,
# pages and syllabus (collected when its summatives are read), for teachers to
# attach to units. See curriculum_docs.py.


def course_documents(key: str, year: str) -> list[dict]:
    """This course's linked documents: this year's Canvas courses first, then
    earlier years' (each document once)."""
    rows = [e for e in _store().query(EVIDENCE, "key", "==", key) if e.get("year") and e["year"] <= year]
    rows.sort(key=lambda e: (e["year"] == year, e["year"], e.get("term") or ""), reverse=True)
    out: list[dict] = []
    for e in rows:
        label = e["year"] + (f", {e['term']}" if e.get("term") else "")
        for d in e.get("documents") or []:
            d = {**d, "places": [{**p, "course": label} for p in d.get("places") or []],
                 "module_ids": [f"{e['canvas_id']}:{m}" for m in d.get("module_ids") or []]}
            out = merge_documents(out, [d])
        for d in out:
            d.setdefault("years", [])
            if any(p.get("course") == label for p in d["places"]) and e["year"] not in d["years"]:
                d["years"].append(e["year"])
    return out


def drive_details(file_ids: list[str]) -> tuple[dict[str, dict], str]:
    """Drive details for these files, as the signed-in person sees them,
    from Insights' copy when it's under a day old. Returns ({file id: details
    or {"open": False}}, a problem to show, if any)."""
    drive = current_app.extensions.get("drive")
    if not getattr(drive, "enabled", False) or not file_ids:
        return {}, ""
    me = _me()
    if not me["email"] or not me["id"]:
        return {}, "Insights doesn't know your Google account yet. Open Insights from Canvas again."
    store, now = _store(), _now()
    found: dict[str, dict] = {}
    todo = []
    for fid in dict.fromkeys(file_ids):
        doc = store.get(DRIVE, f"{me['id']}-{fid}")
        looked = parse_time((doc or {}).get("looked_at"))
        if doc and looked and (now - looked).total_seconds() < DRIVE_STALE:
            found[fid] = doc
        else:
            todo.append(fid)
    todo = todo[:DRIVE_LOOKUPS]

    def one(fid):  # in a worker thread: no Flask context
        raw = drive.file(me["email"], fid)
        if raw is None:
            return {"open": False}
        out = {"open": True, **curriculum_docs.details(raw)}
        if out["kind"] == "folder":
            out["children"] = [{"key": "g:" + f["id"], "file_id": f["id"], "title": (f.get("name") or "")[:200],
                                "kind": curriculum_docs.kind_of_mime(f.get("mimeType") or ""),
                                "url": f.get("webViewLink") or ""} for f in drive.folder(me["email"], fid)]
        return out

    problem = ""
    if todo:
        from .google import GoogleError

        with ThreadPoolExecutor(max_workers=PARALLEL) as pool:
            futures = [(fid, pool.submit(one, fid)) for fid in todo]
            for fid, fut in futures:
                try:
                    got = fut.result()
                except GoogleError as e:
                    current_app.logger.warning("curriculum drive: %s", e)
                    problem = "Google Drive didn't answer, so some titles are the words of the Canvas link."
                    continue
                got.update({"looked_at": _iso(now), "file_id": fid})
                found[fid] = got
                store.put(DRIVE, f"{me['id']}-{fid}", got)
    return found, problem


@bp.route("/api/curriculum/courses/<key>/documents")
@_guard
def documents(access, key):
    """The Google documents linked from this course in Canvas, for its
    teachers and curriculum leads, with Drive's titles where they're on."""
    year = current_year()
    lists = lists_doc(year)
    manual = next((m for m in lists["manual"] if m["key"] == key), None)
    if not _can_edit(access, key, year, None, manual):
        raise Refusal(403, "Only this course's teachers and curriculum leads can see its documents from Canvas.")
    built = build_map(year, lists)
    course = next((c for c in built["courses"] if c["key"] == key), None)
    if not course:
        raise Refusal(404, "That course isn't on this year's map.")
    docs = course_documents(key, year)
    details, problem = drive_details([d["file_id"] for d in docs if d.get("file_id")])
    names = {c["key"]: c["name"] for c in built["courses"]}
    also = {d["key"]: [names.get(k, k) for k in d["keys"] if k != key] for d in built["shared_docs"] if key in d["keys"]}
    out = []
    for d in docs:
        info = details.get(d.get("file_id") or "") or {}
        out.append({
            "key": d["key"], "url": info.get("url") or d["url"], "kind": info.get("kind") or d.get("kind") or "link",
            "title": info.get("name") or d.get("text") or "", "link_text": d.get("text") or "",
            "places": d.get("places") or [], "module_ids": d.get("module_ids") or [], "years": d.get("years") or [],
            "open": info.get("open"), "access": info.get("access") or "", "modified": info.get("modified") or "",
            "owner": info.get("owner") or "", "children": info.get("children") or [],
            "also_in": also.get(d["key"], []),
        })
    skipped = sorted({p for e in _store().query(EVIDENCE, "key", "==", key) if e.get("year") == year
                      for p in e.get("documents_skipped") or []})
    return jsonify({"documents": out, "drive": bool(getattr(current_app.extensions.get("drive"), "enabled", False)),
                    "problem": problem, "skipped": skipped, "fetched_at": course.get("fetched_at") or ""})


@bp.route("/api/curriculum/refresh", methods=["POST"])
@_guard
def refresh_now(access):
    year = current_year()
    return jsonify(refresh(access, bool(access["admin"]), year))


# --- Documents for the self-study ----------------------------------------------------


def _code_step(code: str):
    m = re.match(r"^([A-Za-z]+)\s?(\d)", code or "")
    return (m.group(1).upper(), int(m.group(2))) if m else None


def _prereqs_in(dc: list[dict], after: dict[str, list[str]]) -> tuple[dict[str, list[dict]], list[dict]]:
    """What each of one department's courses comes after (see pathways), and
    the courses that can't be placed."""
    by_code = {(c.get("code") or "").lower(): c for c in dc if c.get("code")}
    prereqs: dict[str, list[dict]] = {}
    loose = []
    for c in dc:
        code = (c.get("code") or "").lower()
        if code and after.get(code):
            prereqs[c["key"]] = [by_code[x.lower()] for x in after[code] if x.lower() in by_code]
            if not prereqs[c["key"]]:
                prereqs[c["key"]] = [{"key": "", "name": x} for x in after[code]]  # not on this year's map
            continue
        st = _code_step(c.get("code") or "")
        if not st:
            loose.append(c)
            continue
        lower = [(o, _code_step(o.get("code") or "")) for o in dc if o is not c]
        levels = [l for o, l in lower if l and l[0] == st[0] and l[1] < st[1]]
        if not levels:
            prereqs[c["key"]] = []
            continue
        top = max(l[1] for l in levels)
        prereqs[c["key"]] = [o for o, l in lower if l and l[0] == st[0] and l[1] == top]
    return prereqs, loose


def prerequisites(courses: list[dict], after: dict[str, list[str]] | None = None) -> dict[str, list[str]]:
    """Each course's key -> the keys of the courses it comes after, for the
    connections graph (the same rules as the course guide's pathways)."""
    after = {k.lower(): v for k, v in (after or {}).items()}
    out: dict[str, list[str]] = {}
    for dept in {c["department"] for c in courses}:
        prereqs, _ = _prereqs_in([c for c in courses if c["department"] == dept and not c.get("hidden")], after)
        for key, ps in prereqs.items():
            keys = [p["key"] for p in ps if p.get("key")]
            if keys:
                out[key] = keys
    return out


def pathways(courses: list[dict], departments: list[str], after: dict[str, list[str]] | None = None) -> dict:
    """Each department's courses in steps, for the course guide.

    A course comes after the codes set under "Comes after" in the 4-year
    planner's course list; otherwise after the courses one level down with the
    same letters (M300 after M200), or the nearest level below if none. Steps
    are how far along a course is, so two courses can share a step and a
    course can follow more than one. Courses with no code or number are listed
    apart, not placed in the sequence.
    """
    after = {k.lower(): v for k, v in (after or {}).items()}
    out = {}
    for dept in departments:
        dc = [c for c in courses if c["department"] == dept]
        prereqs, loose = _prereqs_in(dc, after)
        depth: dict[str, int] = {}

        def d(key, seen=()):
            if key in depth:
                return depth[key]
            if key in seen:
                return 0
            ps = [p for p in prereqs.get(key, []) if p.get("key") in prereqs]
            depth[key] = 1 + max((d(p["key"], seen + (key,)) for p in ps), default=-1) if ps else \
                (1 if prereqs.get(key) else 0)
            return depth[key]

        steps: dict[int, list] = {}
        for c in dc:
            if c["key"] in prereqs:
                steps.setdefault(d(c["key"]), []).append(
                    {"name": c["name"], "after": [p["name"] for p in prereqs[c["key"]]]})
        out[dept] = {"steps": [steps[k] for k in sorted(steps)], "loose": [c["name"] for c in loose]}
    return out


def _planner_after() -> dict[str, list[str]]:
    try:
        from . import planner

        return {c["code"]: c["after"] for c in planner.config()["catalog"] if c.get("code") and c.get("after")}
    except (StoreError, KeyError, TypeError):
        return {}


@bp.route("/api/curriculum/export/<doc>")
@_guard
def export(access, doc):
    if not access["lead"]:
        raise Refusal(403, "The self-study documents are for curriculum leads.")
    year = request.args.get("year") or current_year()
    if doc not in ("guide", "sequence", "themes", "reviews") or not re.fullmatch(r"\d{4}-\d{2}", year):
        raise Refusal(404, "No such document.")
    lists = lists_doc(year)
    built = build_map(year, lists)
    older: dict[str, dict] = {}
    for e in _store().all(EVIDENCE):
        if e.get("year") and e["year"] < year:
            older.setdefault(e.get("key") or "", {}).update({it["id"]: it["name"] for it in e.get("summatives") or []})
    for c in built["courses"]:
        names = {**older.get(c["key"], {}), **{it["id"]: it["name"] for it in c["summatives"]}}
        for u in c["page"]["units"]:
            u["example_names"] = [names[i] for i in u.get("examples") or [] if i in names]
    s = school_settings()
    from . import branding

    body = render_template("curriculum_doc.html", doc=doc, year=year, school_name=s.name, lists=lists,
                           brand_logo=branding.logo_data_uri(), brand_color=s.brand_color or "",
                           names_by_id=item_names(lists),
                           paths=pathways(built["courses"], built["departments"], _planner_after()),
                           record=_dated(review_record(), year) if doc == "reviews" else None,
                           names={c["key"]: c["name"] for c in built["courses"]}, **built)
    filename = {"guide": "course-guide", "sequence": "scope-and-sequence", "themes": "skills-and-themes",
                "reviews": "course-review-record"}[doc]
    return Response(body, mimetype="text/html", headers={
        "Content-Disposition": f'attachment; filename="{filename}-{html.escape(year)}.html"'})
