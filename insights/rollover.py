"""Course rollover: next year's Canvas courses start with the right content.

Courses & rosters makes the courses (from Blackbaud) and enrolls people; it
can also copy last year's course of the same code into each new course
("Start new courses with last year's course"). Rollover adds what that copy
alone doesn't do:

* **Teachers choose** what each of their courses starts with: last year's
  course (the default), one of their own earlier courses, or nothing. With
  **Ask teachers first** on for a year, Courses & rosters leaves that year's
  new courses empty and teachers choose here; a teacher copying from their own
  course can do it straight away, and the rest are copied by whoever runs
  Canvas (**Copy**), as are courses whose teachers didn't choose by the date.
  With it off, Courses & rosters still copies when it makes a course, and
  follows any choice already made.
* **Dates move** with the copy: due dates and availability shift from the
  old course's dates to the new one's (`date_shift_options`), or are removed
  when either course has no dates, so nothing arrives due last year.
* **Every copy is followed** to done or failed, whoever started it.
* **Courses already made** (before the setting was on, or empty for any
  reason) can be filled.

Rollover never creates, renames or deletes a course, and never touches
sections or enrollments: those are Courses & rosters'. It copies only into a
course that's empty (no modules or assignments) and isn't getting a
blueprint, so it never doubles content.

Kept: `app_meta/rollover` (the year, Ask teachers first, the date), each
choice (`rollover_choices`), each copy and its state (`rollover_copies`),
and the year's courses with their teachers (`rollover_targets`, for Home).
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import date

from flask import Blueprint, copy_current_request_context, jsonify, render_template, request, session

from . import settings_store as ss
from .canvas import CanvasClient, CanvasError
from .canvas_tools import Refusal, _client, _guard, _me, _now, _store, _today
from .canvas_tools import can_use as can_manage
from .store import StoreError

bp = Blueprint("rollover", __name__)

CONFIG = ("app_meta", "rollover")
CHOICES = "rollover_choices"
COPIES = "rollover_copies"
TARGETS = "rollover_targets"
DEFAULTS = {"year": "", "ask": False, "deadline": "", "no_dates": "remove"}
DONE = ("completed",)
FAILED = ("failed",)
READERS = 6


def _each(fn, items: list) -> list:
    """fn over items, a few at once, each with this request's context."""
    calls = [(copy_current_request_context(fn), x) for x in items]
    with ThreadPoolExecutor(max_workers=READERS) as pool:
        return list(pool.map(lambda p: p[0](p[1]), calls))


def config() -> dict:
    return {**DEFAULTS, **(_store().get(*CONFIG) or {})}


def _staff() -> bool:
    return bool(session.get("user") and session.get("desk")) and not session.get("student")


def _year_terms(year: str) -> set[int]:
    from .rosters import config as rosters_config

    return {int(t) for t in ((rosters_config().get("terms") or {}).get(year) or {}).values() if t}


def years() -> list[str]:
    from .rosters import config as rosters_config

    return sorted([y for y, m in (rosters_config().get("terms") or {}).items() if any((m or {}).values())], reverse=True)


# --- What Courses & rosters asks -------------------------------------------------------------


def teachers_choose(year: str) -> bool:
    """With Ask teachers first on for this year, Courses & rosters doesn't copy."""
    try:
        cfg = config()
        return bool(cfg["ask"] and cfg["year"] == year)
    except StoreError:
        return False


def choice_for(course_id) -> dict | None:
    if not course_id:
        return None
    try:
        return _store().get(CHOICES, str(course_id))
    except StoreError:
        return None


def copied(course_id) -> bool:
    if not course_id:
        return False
    try:
        d = _store().get(COPIES, str(course_id))
    except StoreError:
        return False
    return bool(d and d.get("state") not in FAILED)


def _dates(client: CanvasClient, cid: int) -> tuple[str, str]:
    c = client.get(f"/courses/{cid}", {"include[]": "term"}) or {}
    t = c.get("term") or {}
    start = c.get("start_at") or t.get("start_at") or ""
    end = c.get("end_at") or t.get("end_at") or ""
    return str(start)[:10], str(end)[:10]


def copy_data(client: CanvasClient, source_id: int, target_id: int) -> tuple[dict, str]:
    """The content migration's settings: the source, and how dates move."""
    data = {"migration_type": "course_copy_importer", "settings[source_course_id]": source_id}
    try:
        os_, oe = _dates(client, source_id)
        ns, ne = _dates(client, target_id)
    except CanvasError:
        os_ = oe = ns = ne = ""
    if os_ and oe and ns and ne:
        data.update({"date_shift_options[shift_dates]": "true", "date_shift_options[old_start_date]": os_,
                     "date_shift_options[old_end_date]": oe, "date_shift_options[new_start_date]": ns,
                     "date_shift_options[new_end_date]": ne})
        return data, f"dates moved from {os_} to {ns}"
    if config()["no_dates"] == "remove":
        data["date_shift_options[remove_dates]"] = "true"
        return data, "dates removed (a course had no start and end dates)"
    return data, "dates kept as they were"


def record_copy(course_id: int, source_id: int, source_name: str, migration_id, dates: str, by: str, via: str,
                year: str = "") -> dict:
    doc = {"course_id": int(course_id), "source_id": int(source_id), "source_name": source_name,
           "migration_id": migration_id, "state": "queued", "dates": dates, "at": _now(), "by": by, "via": via,
           "year": year}
    _store().put(COPIES, str(course_id), doc)
    return doc


def start_copy(client: CanvasClient, course_id: int, source_id: int, source_name: str, by: str, via: str,
               year: str = "") -> dict:
    data, dates = copy_data(client, source_id, course_id)
    m = client.post(f"/courses/{course_id}/content_migrations", data) or {}
    return record_copy(course_id, source_id, source_name, m.get("id"), dates, by, via, year)


def follow(client: CanvasClient, docs: list[dict]) -> None:
    """Ask Canvas how unfinished copies are going."""
    def one(d):
        if d.get("state") in DONE + FAILED or not d.get("migration_id"):
            return
        try:
            m = client.get(f"/courses/{d['course_id']}/content_migrations/{d['migration_id']}") or {}
        except CanvasError:
            return
        st = m.get("workflow_state") or d.get("state")
        if st != d.get("state"):
            d["state"] = st
            _store().update(COPIES, str(d["course_id"]), lambda x: {**x, "state": st})
            if st in DONE:
                from . import expected

                try:   # last year's What's expected cards come with it
                    if expected.teachers_on():
                        expected.carry_over(client, int(d["course_id"]))
                except (CanvasError, StoreError):
                    pass

    _each(one, docs)


# --- The year's courses ---------------------------------------------------------------------


def _row(c: dict) -> dict:
    return {"id": c["id"], "name": c.get("name") or "", "code": c.get("course_code") or "",
            "term": (c.get("term") or {}).get("name") or "", "sis_id": c.get("sis_course_id") or "",
            "teachers": [t.get("display_name") or "" for t in c.get("teachers") or []],
            "teacher_ids": [int(t["id"]) for t in c.get("teachers") or [] if str(t.get("id", "")).isdigit()],
            "blueprint": bool(c.get("blueprint"))}


def target_courses(client: CanvasClient, year: str) -> list[dict]:
    from .canvas_tools import _account

    out = []
    for tid in sorted(_year_terms(year)):
        out += client.get_all(f"/accounts/{_account()}/courses", {"enrollment_term_id": tid, "include[]": ["teachers", "term"],
                                                                 "per_page": 100})
    return [_row(c) for c in out if c.get("workflow_state") != "deleted" and not c.get("blueprint")]


def my_target_courses(client: CanvasClient, year: str) -> list[dict]:
    terms = _year_terms(year)
    out = {}
    for kind in ("teacher", "ta"):
        for c in client.get_all("/courses", {"enrollment_type": kind, "state[]": ["unpublished", "available"],
                                             "include[]": ["term", "teachers"]}):
            if c.get("enrollment_term_id") in terms:
                out[c["id"]] = _row(c)
    return list(out.values())


def my_sources(client: CanvasClient, year: str) -> list[dict]:
    """The signed-in teacher's earlier courses: what they can copy from themselves."""
    from .curriculum import _my_canvas_courses

    return sorted([c for c in _my_canvas_courses(client) if c["year"] and c["year"] < year],
                  key=lambda c: (c["year"], c["name"].lower()), reverse=True)


def _blueprinted(code: str, name: str) -> bool:
    from .rosters import _blueprint_for, config as rosters_config

    return bool(_blueprint_for(rosters_config(), code, name))


def _snapshot(year: str, courses: list[dict]) -> None:
    _store().put(TARGETS, year, {"year": year, "at": _now(),
                                 "courses": [{"id": c["id"], "name": c["name"], "teacher_ids": c["teacher_ids"]} for c in courses]})


def overview(client: CanvasClient, year: str) -> list[dict]:
    """Every course of the year, with what it has and what it'll start with."""
    from .canvas_tools import _has_content
    from .rosters import _last_year_course

    courses = target_courses(client, year)
    _snapshot(year, courses)
    copies = {str(d["course_id"]): d for d in _store().all(COPIES) if d.get("course_id")}
    follow(client, [copies[str(c["id"])] for c in courses if str(c["id"]) in copies])
    choices = {str(d["course_id"]): d for d in _store().all(CHOICES) if d.get("course_id")}
    skip = _year_terms(year)
    cache: dict = {}

    def one(c):
        cp = copies.get(str(c["id"]))
        ch = choices.get(str(c["id"]))
        if _blueprinted(c["code"], c["name"]):
            state = "blueprint"
        elif cp and cp.get("state") not in FAILED:
            state = "copied" if cp.get("state") in DONE else "copying"
        else:
            has = _has_content(client, c["id"])
            state = "content" if has else ("unknown" if has is None else ("failed" if cp else "empty"))
        default = None
        if state in ("empty", "failed") and not (ch and (ch.get("blank") or ch.get("source_id"))):
            try:
                default = _last_year_course(client, [c["code"]], skip, cache)
            except CanvasError:
                default = None
        return {**c, "state": state, "copy": cp, "choice": ch, "default": default}

    rows = _each(one, courses)
    order = {"failed": 0, "empty": 1, "copying": 2, "unknown": 3, "copied": 4, "content": 5, "blueprint": 6}
    return sorted(rows, key=lambda r: (order.get(r["state"], 9), r["name"].lower()))


# --- Pages and API ------------------------------------------------------------------------------


@bp.route("/rollover")
def page():
    if not (session.get("user") and session.get("desk")):
        return render_template("message.html", title="Open Insights from Canvas",
                               message="Open Insights from the left-hand menu in Canvas."), 401
    if not _staff():
        return render_template("message.html", title="Course rollover", message="Course rollover is for staff."), 403
    from .desk import csrf_token

    from . import spa

    return spa.page("rollover", "Course rollover") or render_template("rollover.html", school_name=ss.school().name, csrf=csrf_token())


def _year_arg(raw) -> str:
    ys = years()
    y = str(raw or "") or config()["year"] or (ys[0] if ys else "")
    if y not in ys:
        raise Refusal(409, "Choose that year's Canvas terms on Blackbaud → Setup first (Courses & rosters uses them too).")
    return y


@bp.route("/api/rollover")
@_guard(staff_ok=True)
def get_overview():
    cfg = config()
    ys = years()
    manage = can_manage()
    if not ys:
        return jsonify({"manage": manage, "years": [], "settings": cfg, "courses": []})
    year = _year_arg(request.args.get("year"))
    client = _client()
    if manage and request.args.get("view") != "mine":
        return jsonify({"manage": True, "years": ys, "year": year, "settings": cfg, "courses": overview(client, year)})
    mine = my_target_courses(client, year)
    copies = {str(d["course_id"]): d for d in _store().all(COPIES) if d.get("course_id")}
    follow(client, [copies[str(c["id"])] for c in mine if str(c["id"]) in copies])
    from .canvas_tools import _has_content

    rows = []
    for c in mine:
        cp = copies.get(str(c["id"]))
        if cp and cp.get("state") not in FAILED:
            state = "copied" if cp.get("state") in DONE else "copying"
        elif _blueprinted(c["code"], c["name"]):
            state = "blueprint"
        else:
            state = "content" if _has_content(client, c["id"]) else ("failed" if cp else "empty")
        rows.append({**c, "state": state, "copy": cp, "choice": choice_for(c["id"])})
    return jsonify({"manage": manage, "years": ys, "year": year, "settings": cfg, "courses": rows,
                    "sources": my_sources(client, year)})


@bp.route("/api/rollover/settings", methods=["POST"])
@_guard()
def save_settings():
    body = request.get_json(silent=True) or {}
    year = _year_arg(body.get("year"))
    deadline = str(body.get("deadline") or "")
    if deadline:
        try:
            date.fromisoformat(deadline)
        except ValueError:
            raise Refusal(400, "Choose a date for teachers to choose by.")
    no_dates = body.get("no_dates", "remove")
    if no_dates not in ("remove", "keep"):
        raise Refusal(400, "Choose what happens to dates.")
    doc = {"year": year, "ask": bool(body.get("ask")), "deadline": deadline, "no_dates": no_dates,
           "by": _me()["name"], "at": _now()}
    _store().put(*CONFIG, doc)
    ss.record("admins", "Course rollover settings changed")
    return jsonify({"settings": config()})


def _teaches(client: CanvasClient, course_id: int, year: str) -> dict | None:
    return next((c for c in my_target_courses(client, year) if c["id"] == course_id), None)


@bp.route("/api/rollover/choice", methods=["POST"])
@_guard(staff_ok=True)
def choose():
    body = request.get_json(silent=True) or {}
    year = _year_arg(body.get("year"))
    try:
        cid = int(body.get("course_id") or 0)
        src = int(body.get("source_id") or 0)
    except (TypeError, ValueError):
        raise Refusal(400, "Choose a course.")
    client = _client()
    course = _teaches(client, cid, year)
    if not course and not can_manage():
        raise Refusal(403, "You can choose only for courses you teach.")
    me = _me()
    if body.get("default"):
        _store().delete(CHOICES, str(cid))
        return jsonify({"choice": None})
    source_name = ""
    if src:
        own = {c["id"]: c for c in my_sources(client, year)}
        if src not in own and not can_manage():
            raise Refusal(403, "Choose one of your own earlier courses.")
        source_name = (own.get(src) or {}).get("name") or str(body.get("source_name") or "")[:160]
    doc = {"course_id": cid, "year": year, "source_id": src, "source_name": source_name, "blank": not src,
           "by": me["name"], "by_id": me["id"], "at": _now()}
    _store().put(CHOICES, str(cid), doc)
    return jsonify({"choice": doc})


def _refuse_if_filled(client: CanvasClient, cid: int, code: str = "", name: str = "") -> None:
    from .canvas_tools import _has_content

    if copied(cid):
        raise Refusal(409, "Content is already being copied into it.")
    if code and _blueprinted(code, name):
        raise Refusal(409, "It gets its blueprint's content instead.")
    if _has_content(client, cid):
        raise Refusal(409, "It already has modules or assignments, so nothing was copied (copying would double them).")


@bp.route("/api/rollover/copy-mine", methods=["POST"])
@_guard(staff_ok=True)
def copy_mine():
    """A teacher copies one of their own earlier courses into a course they teach."""
    body = request.get_json(silent=True) or {}
    year = _year_arg(body.get("year"))
    cid, src = int(body.get("course_id") or 0), int(body.get("source_id") or 0)
    client = _client()
    course = _teaches(client, cid, year)
    own = {c["id"]: c for c in my_sources(client, year)}
    if not course or src not in own:
        raise Refusal(403, "Copy from one of your own earlier courses into a course you teach.")
    _refuse_if_filled(client, cid, course["code"], course["name"])
    me = _me()
    _store().put(CHOICES, str(cid), {"course_id": cid, "year": year, "source_id": src, "source_name": own[src]["name"],
                                     "blank": False, "by": me["name"], "by_id": me["id"], "at": _now()})
    copy = start_copy(client, cid, src, own[src]["name"], me["name"], "teacher", year)
    return jsonify({"copy": copy, "task": _track([cid], f"Copying {own[src]['name']} into {course['name']}")})


def _track(course_ids: list[int], title: str) -> dict | None:
    """Canvas copies in the background: Running now follows them, and says when they're done."""
    from . import tasks

    if not course_ids:
        return None
    return tasks.view(tasks.start("rollover", title, link="/rollover", total=len(course_ids), unit="courses",
                                  refs=[int(c) for c in course_ids], stage="Canvas is copying"))


@bp.route("/api/rollover/copy", methods=["POST"])
@_guard()
def copy_many():
    """Whoever runs Canvas copies into the courses ticked: each teacher's choice, else last year's course."""
    from .rosters import _last_year_course

    body = request.get_json(silent=True) or {}
    year = _year_arg(body.get("year"))
    ids = [int(i) for i in (body.get("course_ids") or []) if str(i).isdigit()][:200]
    if not ids:
        raise Refusal(400, "Tick at least one course.")
    client = _client()
    courses = {c["id"]: c for c in target_courses(client, year)}
    me = _me()
    done, skipped, cache = [], [], {}
    for cid in ids:
        c = courses.get(cid)
        if not c:
            skipped.append({"id": cid, "why": "It isn't one of this year's courses."})
            continue
        ch = choice_for(cid) or {}
        if ch.get("blank"):
            skipped.append({"id": cid, "name": c["name"], "why": "Its teacher chose to start blank."})
            continue
        try:
            _refuse_if_filled(client, cid, c["code"], c["name"])
        except Refusal as e:
            skipped.append({"id": cid, "name": c["name"], "why": e.message})
            continue
        if ch.get("source_id"):
            src = {"id": ch["source_id"], "name": ch.get("source_name") or ""}
        else:
            src = _last_year_course(client, [c["code"]], _year_terms(year), cache)
        if not src:
            skipped.append({"id": cid, "name": c["name"], "why": "No earlier course has its code."})
            continue
        try:
            done.append(start_copy(client, cid, int(src["id"]), src["name"], me["name"], "rollover", year))
        except CanvasError as e:
            skipped.append({"id": cid, "name": c["name"], "why": "Canvas refused: " + str(e)})
    n = len(done)
    task = _track([d["course_id"] for d in done], f"Copying {n} course{'s' if n != 1 else ''} from earlier years")
    return jsonify({"copied": done, "skipped": skipped, "task": task})


# --- Home -----------------------------------------------------------------------------------


def sees_nav() -> bool:
    if not _staff():
        return False
    if can_manage():
        return True
    try:
        cfg = config()
        if not cfg["ask"]:
            return False
        snap = _store().get(TARGETS, cfg["year"]) or {}
    except StoreError:
        return False
    me = _me()["id"]
    return any(me in c.get("teacher_ids", []) for c in snap.get("courses") or [])


def home_items() -> list[dict]:
    if not _staff():
        return []
    try:
        cfg = config()
        items = []
        me = _me()["id"]
        if cfg["ask"] and cfg["year"]:
            snap = _store().get(TARGETS, cfg["year"]) or {}
            mine = [c for c in snap.get("courses") or [] if me in c.get("teacher_ids", [])]
            open_ = [c for c in mine if not choice_for(c["id"]) and not copied(c["id"])]
            past = cfg["deadline"] and cfg["deadline"] < str(_today())
            if open_ and not past:
                items.append({"area": "rollover", "kind": "teacher", "href": "/rollover",
                              "title": f"Choose what your {cfg['year']} course{'s start' if len(open_) != 1 else ' starts'} with",
                              "detail": ", ".join(c["name"] for c in open_[:4]) + (f" · by {cfg['deadline']}" if cfg["deadline"] else ""),
                              "urgent": bool(cfg["deadline"]) and cfg["deadline"] <= str(_today())})
        if can_manage():
            failed = [d for d in _store().all(COPIES) if d.get("state") in FAILED]
            if failed:
                items.append({"area": "rollover", "kind": "staff", "href": "/rollover",
                              "title": f"{len(failed)} course cop{'ies' if len(failed) != 1 else 'y'} failed in Canvas",
                              "detail": "Try them again from Course rollover.", "urgent": False})
        return items
    except StoreError:
        return []
