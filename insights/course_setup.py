"""Course setup: the school's checklist for getting a Canvas course ready,
inside each course.

Insights admins and the Canvas tools people write the checklist (Academics →
**Course setup**): each item has a title, a line of help, where in Canvas to
do it, and either a check Insights makes itself or a tick the teacher gives.
The checks Insights makes, with the teacher's own Canvas sign-in:

* **syllabus**: the Syllabus page has something on it;
* **home_page**: the course's home is a page the teacher wrote (Canvas's
  "Pages front page");
* **modules**: at least one module is published;
* **grading_scheme**: a grading scheme is turned on;
* **weights**: assignment groups are weighted;
* **published**: the course is published.

Teachers see it as **Setup**, the first tab of Insights in each course,
opened by itself while the course has items left before the school's date.
Admins see every course's progress for a year (each course read once, with
their sign-in), and can remind teachers with a Canvas message listing what's
left (a preview first).

Kept: the checklist (`app_meta/course_setup`) and, per course
(`course_setup`), the teacher's ticks, the last checks, its teachers and
when it was last read. Nothing about students.
"""

from __future__ import annotations

import re
import secrets
from datetime import date, timedelta

from flask import Blueprint, current_app, jsonify, render_template, request, session

from . import settings_store as ss
from .canvas import CanvasAuthError, CanvasClient, CanvasError, CanvasPermissionError
from .canvas_tools import Refusal, _client, _me, _now, _store, _today
from .canvas_tools import can_use as can_manage
from .store import StoreError

bp = Blueprint("course_setup", __name__)

CONFIG = ("app_meta", "course_setup")
COLL = "course_setup"
CHECKS = {
    "syllabus": ("The Syllabus page has something on it", "/assignments/syllabus"),
    "home_page": ("The home page is a page you wrote", "/pages"),
    "modules": ("At least one module is published", "/modules"),
    "grading_scheme": ("A grading scheme is turned on", "/settings"),
    "weights": ("Assignment groups are weighted", "/assignments"),
    "published": ("The course is published", ""),
    "expected_times": ("Assignments due in the next two weeks say about how long they take (What's expected)", "/assignments"),
}
DEFAULT_ITEMS = [
    {"id": "syllabus", "title": "Post your syllabus", "help": "Course description, expectations, grading, and how to reach you.", "auto": "syllabus"},
    {"id": "home", "title": "Give the course a home page", "help": "Students should land on a page you wrote, not the activity stream: Pages → make one the front page, then Home → Choose home page.", "auto": "home_page"},
    {"id": "modules", "title": "Publish your first unit", "help": "At least the first module, with what students need in week one.", "auto": "modules"},
    {"id": "grading", "title": "Turn on the school's grading scheme", "help": "Settings → Grading scheme → the school's scheme.", "auto": "grading_scheme"},
    {"id": "roster", "title": "Check your class list", "help": "Compare People with your schedule; tell the registrar about anyone missing or extra.", "auto": ""},
    {"id": "publish", "title": "Publish the course", "help": "On the course's home page, Publish. Students can't see anything until you do.", "auto": "published"},
]
MAX_ITEMS = 25
FOCUS_DAYS = 21          # the Setup tab opens by itself this long before the date (and after it, until done)


def config() -> dict:
    doc = _store().get(*CONFIG) or {}
    return {"items": doc.get("items") or DEFAULT_ITEMS, "due": doc.get("due") or "", "on": doc.get("on", True),
            "by": doc.get("by", ""), "at": doc.get("at", "")}


def _strip(html: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html or "")).strip()


def checks(client: CanvasClient, cid: int) -> dict:
    """What Insights can see in Canvas for the checklist."""
    c = client.get(f"/courses/{cid}", {"include[]": ["syllabus_body", "teachers"]}) or {}
    try:
        mods = client.get(f"/courses/{cid}/modules", {"per_page": 50}) or []
    except CanvasPermissionError:
        mods = []
    return {
        "name": c.get("name") or "", "code": c.get("course_code") or "",
        "teacher_ids": [int(t["id"]) for t in c.get("teachers") or [] if str(t.get("id", "")).isdigit()],
        "teachers": [t.get("display_name") or "" for t in c.get("teachers") or []],
        "auto": {"syllabus": bool(_strip(c.get("syllabus_body") or "")) or "<img" in (c.get("syllabus_body") or ""),
                 "home_page": c.get("default_view") == "wiki",
                 "modules": any(m.get("published") for m in mods if isinstance(m, dict)),
                 "grading_scheme": bool(c.get("grading_standard_id")),
                 "weights": bool(c.get("apply_assignment_group_weights")),
                 "published": c.get("workflow_state") == "available",
                 "expected_times": _times_said(client, cid)},
    }


def _times_said(client: CanvasClient, cid: int) -> bool:
    """Every assignment due in the next two weeks has a What's expected time."""
    from datetime import datetime, timedelta, timezone

    from .expected import CARDS

    try:
        upcoming = client.get_all(f"/courses/{cid}/assignments", {"bucket": "upcoming"})
    except (CanvasError, CanvasPermissionError):
        return False
    until = (datetime.now(timezone.utc) + timedelta(days=14)).isoformat()
    soon = [int(a["id"]) for a in upcoming if str(a.get("id", "")).isdigit() and a.get("published", True)
            and a.get("due_at") and a["due_at"] <= until]
    if not soon:
        return True
    try:
        timed = {int(d.get("assignment_id") or 0) for d in _store().query(CARDS, "course_id", "==", cid) if d.get("minutes")}
    except StoreError:
        return False
    return all(a in timed for a in soon)


def progress(cid: int, items: list[dict], doc: dict) -> dict:
    """Each item's state for one course, from its last checks and ticks."""
    auto = doc.get("auto") or {}
    ticks = doc.get("ticks") or {}
    rows = []
    for it in items:
        if it.get("auto"):
            done = bool(auto.get(it["auto"]))
            who = None
        else:
            t = ticks.get(it["id"])
            done, who = bool(t), t
        path = CHECKS.get(it.get("auto") or "", ("", ""))[1]
        link = it.get("link") or ""
        if not link and it.get("auto"):
            link = path
        rows.append({**it, "done": done, "ticked": who, "check": CHECKS.get(it.get("auto") or "", ("", ""))[0],
                     "link": link})
    req = [r for r in rows if r.get("required", True)]
    return {"items": rows, "done": sum(1 for r in req if r["done"]), "total": len(req),
            "left": [r["title"] for r in req if not r["done"]]}


def _save_course(cid: int, read: dict | None = None, **changes) -> dict:
    doc = _store().get(COLL, str(cid)) or {"course_id": cid, "ticks": {}}
    if read:
        doc.update({"name": read["name"], "code": read["code"], "teacher_ids": read["teacher_ids"],
                    "teachers": read["teachers"], "auto": read["auto"], "checked_at": _now()})
    doc.update(changes)
    p = progress(cid, config()["items"], doc)
    doc.update({"done": p["done"], "total": p["total"], "left": p["left"]})
    _store().put(COLL, str(cid), doc)
    return doc


def _focus(cfg: dict, p: dict) -> bool:
    if not cfg["on"] or not p["total"] or p["done"] >= p["total"]:
        return False
    if not cfg["due"]:
        return True
    try:
        return _today() >= date.fromisoformat(cfg["due"]) - timedelta(days=FOCUS_DAYS)
    except ValueError:
        return False


# --- In a course (the teacher's Insights tab) -----------------------------------------------


def _in_course(cid: int) -> bool:
    return bool(session.get("user")) and str(cid) in (session.get("courses") or {})


def _course_guard(fn):
    def wrapper(cid, *args, **kwargs):
        from .oauth import clear_token
        from .desk import _csrf_ok

        if not (_in_course(cid) or (can_manage())):
            return jsonify({"error": "launch", "message": "Open Insights from this course's navigation in Canvas."}), 401
        if request.method != "GET" and not _csrf_ok():
            return jsonify({"error": "csrf", "message": "Reload the page and try again."}), 400
        try:
            return fn(cid, *args, **kwargs)
        except Refusal as e:
            return jsonify({"error": "refused", "message": e.message}), e.status
        except CanvasAuthError:
            clear_token()
            from flask import url_for

            return jsonify({"error": "reauth", "message": "Canvas needs you to sign in again.",
                            "reauth_url": url_for("oauth.start", course=cid)}), 401
        except CanvasError:
            return jsonify({"error": "canvas", "message": "Canvas didn't respond as expected. Try again in a minute."}), 502
        except StoreError as e:
            current_app.logger.error("course setup: %s", e)
            return jsonify({"error": "store", "message": "Couldn't save just now. Try again in a minute."}), 503

    wrapper.__name__ = fn.__name__
    return wrapper


@bp.route("/api/course-setup/<int:cid>")
@_course_guard
def course_view(cid):
    cfg = config()
    if not cfg["on"]:
        return jsonify({"on": False})
    doc = _save_course(cid, checks(_client(), cid))
    p = progress(cid, cfg["items"], doc)
    canvas = current_app.config["SETTINGS"].canvas_base_url.rstrip("/") + f"/courses/{cid}"
    for r in p["items"]:
        if r["link"].startswith("/"):
            r["link"] = canvas + r["link"]
        elif r["auto"] == "published" and not r["link"]:
            r["link"] = canvas
    return jsonify({"on": True, **p, "due": cfg["due"], "focus": _focus(cfg, p), "canvas": canvas})


@bp.route("/api/course-setup/<int:cid>/tick", methods=["POST"])
@_course_guard
def tick(cid):
    body = request.get_json(silent=True) or {}
    item = str(body.get("item") or "")
    cfg = config()
    it = next((i for i in cfg["items"] if i["id"] == item), None)
    if not it or it.get("auto"):
        raise Refusal(400, "Insights checks that one in Canvas itself.")
    doc = _store().get(COLL, str(cid)) or {"course_id": cid, "ticks": {}}
    ticks = dict(doc.get("ticks") or {})
    if body.get("done"):
        ticks[item] = {"by": _me()["name"], "at": _now()}
    else:
        ticks.pop(item, None)
    doc = _save_course(cid, None, ticks=ticks)
    return jsonify(progress(cid, cfg["items"], doc))


# --- For whoever runs Canvas ---------------------------------------------------------------


def _admin_guard(fn):
    from .canvas_tools import _guard

    return _guard()(fn)


@bp.route("/course-setup")
def page():
    if not (session.get("user") and session.get("desk")):
        return render_template("message.html", title="Open Insights from Canvas",
                               message="Open Insights from the left-hand menu in Canvas."), 401
    if not can_manage():
        return render_template("message.html", title="Course setup",
                               message="Course setup is for Insights admins and the people named for Canvas tools."), 403
    from .desk import csrf_token

    from . import spa

    return spa.page("course_setup", "Course setup") or render_template("course_setup.html", school_name=ss.school().name, csrf=csrf_token())


def _clean_items(raw) -> list[dict]:
    items, seen = [], set()
    for r in list(raw or [])[:MAX_ITEMS]:
        if not isinstance(r, dict):
            continue
        title = str(r.get("title") or "").strip()[:140]
        if not title:
            continue
        auto = str(r.get("auto") or "")
        if auto and auto not in CHECKS:
            raise Refusal(400, "That isn't a check Insights can make.")
        link = str(r.get("link") or "").strip()[:300]
        if link and not (link.startswith("https://") or link.startswith("/")):
            raise Refusal(400, f"The link for “{title}” should start with https:// (or / for a place in the course).")
        iid = re.sub(r"[^a-z0-9_-]", "", str(r.get("id") or "").lower())[:40] or secrets.token_hex(4)
        while iid in seen:
            iid += "x"
        seen.add(iid)
        items.append({"id": iid, "title": title, "help": str(r.get("help") or "").strip()[:400], "auto": auto,
                      "link": link, "required": bool(r.get("required", True))})
    if not items:
        raise Refusal(400, "Keep at least one item.")
    return items


@bp.route("/api/course-setup")
@_admin_guard
def admin_view():
    from . import rollover

    cfg = config()
    years = rollover.years()
    year = request.args.get("year") or (years[0] if years else "")
    rows = []
    if year in years:
        courses = rollover.target_courses(_client(), year)
        kept = {str(d.get("course_id")): d for d in _store().all(COLL)}
        for c in courses:
            d = kept.get(str(c["id"])) or {}
            p = progress(c["id"], cfg["items"], d) if d else None
            rows.append({"id": c["id"], "name": c["name"], "code": c["code"], "term": c["term"], "teachers": c["teachers"],
                         "checked_at": d.get("checked_at", ""), "done": p["done"] if p else None,
                         "total": p["total"] if p else len([i for i in cfg["items"] if i.get("required", True)]),
                         "left": p["left"] if p else [], "reminded_at": d.get("reminded_at", "")})
    canvas = current_app.config["SETTINGS"].canvas_base_url.rstrip("/")
    return jsonify({"config": cfg, "checks": {k: v[0] for k, v in CHECKS.items()}, "years": years, "year": year,
                    "courses": rows, "canvas": canvas})


@bp.route("/api/course-setup/config", methods=["POST"])
@_admin_guard
def save_config():
    body = request.get_json(silent=True) or {}
    due = str(body.get("due") or "")
    if due:
        try:
            date.fromisoformat(due)
        except ValueError:
            raise Refusal(400, "Choose a date.")
    doc = {"items": _clean_items(body.get("items")), "due": due, "on": bool(body.get("on", True)),
           "by": _me()["name"], "at": _now()}
    _store().put(*CONFIG, doc)
    ss.record("admins", "Course setup checklist changed")
    return jsonify({"config": config()})


@bp.route("/api/course-setup/check", methods=["POST"])
@_admin_guard
def check_all():
    """Read each course once (with this person's sign-in) and keep its progress."""
    from .rollover import _each

    body = request.get_json(silent=True) or {}
    ids = [int(i) for i in (body.get("course_ids") or []) if str(i).isdigit()][:300]
    client = _client()

    def one(cid):
        try:
            _save_course(cid, checks(client, cid))
            return True
        except CanvasError:
            return False

    ok = _each(one, ids)
    return jsonify({"checked": sum(1 for x in ok if x), "failed": sum(1 for x in ok if not x)})


def _reminders(ids: list[int]) -> list[dict]:
    cfg = config()
    canvas = current_app.config["SETTINGS"].canvas_base_url.rstrip("/")
    by_teacher: dict[int, dict] = {}
    for cid in ids:
        d = _store().get(COLL, str(cid)) or {}
        p = progress(cid, cfg["items"], d) if d else None
        if not p or not p["left"]:
            continue
        for i, tid in enumerate(d.get("teacher_ids") or []):
            t = by_teacher.setdefault(tid, {"teacher_id": tid, "name": (d.get("teachers") or [""] * (i + 1))[i] if i < len(d.get("teachers") or []) else "", "courses": []})
            t["courses"].append({"id": cid, "name": d.get("name") or str(cid), "left": p["left"]})
    out = []
    for t in by_teacher.values():
        lines = []
        for c in t["courses"]:
            lines.append(f"{c['name']} ({canvas}/courses/{c['id']}):\n" + "\n".join(f"  • {x}" for x in c["left"]))
        due = f" by {cfg['due']}" if cfg["due"] else ""
        body = (f"Hi {t['name'].split(' ')[0] if t['name'] else 'there'},\n\nA reminder to finish setting up your Canvas "
                f"course{'s' if len(t['courses']) != 1 else ''}{due}. What's left:\n\n" + "\n\n".join(lines)
                + "\n\nOpen Insights in each course (Setup) for the details and where to do each one.")
        out.append({"teacher_id": t["teacher_id"], "name": t["name"], "course_ids": [c["id"] for c in t["courses"]],
                    "subject": "Getting your Canvas courses ready", "body": body})
    return out


@bp.route("/api/course-setup/remind", methods=["POST"])
@_admin_guard
def remind():
    """Preview the messages; with confirm, send them (one per teacher) as this person."""
    from .notify import send

    body = request.get_json(silent=True) or {}
    ids = [int(i) for i in (body.get("course_ids") or []) if str(i).isdigit()][:300]
    msgs = _reminders(ids)
    if not body.get("confirm"):
        return jsonify({"messages": msgs})
    client = _client()
    sent = 0
    for m in msgs:
        if send(client, [str(m["teacher_id"])], m["subject"], m["body"]):
            sent += 1
            for cid in m["course_ids"]:
                _store().update(COLL, str(cid), lambda d: {**d, "reminded_at": _now()})
    return jsonify({"sent": sent, "of": len(msgs)})


def home_items() -> list[dict]:
    """A teacher's courses with setup left, from the date's three weeks before."""
    if not (session.get("user") and session.get("desk")) or session.get("student"):
        return []
    try:
        cfg = config()
        if not cfg["on"] or not cfg["due"]:
            return []
        if _today() < date.fromisoformat(cfg["due"]) - timedelta(days=FOCUS_DAYS):
            return []
        me = _me()["id"]
        canvas = current_app.config["SETTINGS"].canvas_base_url.rstrip("/")
        items = []
        for d in _store().query(COLL, "teacher_ids", "array-contains", me):
            p = progress(int(d["course_id"]), cfg["items"], d)
            if p["left"]:
                items.append({"area": "setup_course", "kind": "teacher", "href": f"{canvas}/courses/{d['course_id']}",
                              "title": f"Finish setting up {d.get('name') or 'your course'}",
                              "detail": f"{p['done']} of {p['total']} done · left: " + ", ".join(p["left"][:3])
                              + f" · by {cfg['due']}", "urgent": str(_today()) >= cfg["due"]})
        return items
    except (StoreError, ValueError):
        return []
