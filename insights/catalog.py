"""Course catalog: the program of studies, made from what Insights keeps.

Each course comes from the 4-year planner's course list (code, name,
department, credits, lab, level, what it comes after, notes: the same list
students plan from) and its description and units from Scope & sequence.
The registrar (whoever can change the 4-year planner's settings) writes the
title and introduction, chooses which departments and courses are in it, and
gets:

* a **print-ready page** (Print, then Save as PDF), with the school's logo and
  colour, a contents list, and each department's courses; and
* optionally a **public link** for families and applicants, readable without
  signing in. It shows only the catalog; making a new link turns the old one
  off.

Kept (`app_meta/catalog`): the title, introduction, the year it's for, the
departments and courses left out, and the public link's token. Nothing about
students.
"""

from __future__ import annotations

import secrets

from flask import Blueprint, abort, current_app, jsonify, render_template, request, session

from . import settings_store as ss
from .store import StoreError

bp = Blueprint("catalog", __name__)

CONFIG = ("app_meta", "catalog")


class Refusal(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


def _store():
    return current_app.extensions["request_store"]


def config() -> dict:
    from .curriculum import current_year

    y = current_year()
    nxt = f"{int(y[:4]) + 1}-{(int(y[:4]) + 2) % 100:02d}"
    return {"title": "Program of studies", "year": nxt, "intro": "", "hidden_subjects": [], "hidden_courses": [],
            "token": "", "updated_by": "", "updated_at": "", **(_store().get(*CONFIG) or {})}


def can_edit() -> bool:
    return bool(session.get("user") and session.get("desk")) and not session.get("student") and ss.can_edit("planner")


def build(cfg: dict, include_hidden: bool = False) -> dict:
    """Departments in the planner's requirement order, each with its courses."""
    from . import planner
    from .curriculum import PAGES, course_key, current_year

    pcfg = planner.config()
    courses = planner.catalog(pcfg)
    names = {r["id"]: r["name"] for r in pcfg["requirements"]}
    order = [r["id"] for r in pcfg["requirements"]]
    by_code = {c["code"].lower(): c for c in courses}
    year = current_year()
    hidden_s, hidden_c = set(cfg["hidden_subjects"]), {c.lower() for c in cfg["hidden_courses"]}
    groups: dict[str, list] = {}
    for c in courses:
        if not include_hidden and (c["subject"] in hidden_s or c["code"].lower() in hidden_c):
            continue
        page = _store().get(PAGES, f"{year}_{course_key(c['code'])}") or {}
        units = [u.get("title") or u.get("name") or "" for u in page.get("units") or []]
        after = [by_code[a.lower()]["name"] if a.lower() in by_code else a for a in c.get("after") or []]
        groups.setdefault(c["subject"], []).append({
            "code": c["code"], "name": c["name"], "credits": c["credits"], "lab": c["lab"], "level": c["level"],
            "note": c.get("note") or "", "provider": c.get("provider") or "", "after": after,
            "description": page.get("description") or "", "units": [u for u in units if u][:12],
            "hidden": c["code"].lower() in hidden_c, "subject_hidden": c["subject"] in hidden_s})
    for g in groups.values():
        g.sort(key=lambda c: (c["level"] or 0, c["name"].lower()))
    subjects = [s for s in order if s in groups] + sorted(s for s in groups if s not in order)
    return {"departments": [{"id": s, "name": names.get(s, s.title()), "courses": groups[s],
                             "hidden": s in hidden_s} for s in subjects],
            "requirements": [{"name": r["name"], "credits": r["credits"], "note": r.get("note", "")}
                             for r in pcfg["requirements"] if r.get("credits")]}


# --- Pages -----------------------------------------------------------------------------


def _render(cfg: dict, public: bool):
    data = build(cfg)
    return render_template("catalog_view.html", school_name=ss.school().name, cfg=cfg, data=data, public=public,
                           missing=sum(1 for d in data["departments"] for c in d["courses"] if not c["description"]))


@bp.route("/catalog")
def editor():
    if not (session.get("user") and session.get("desk")):
        return render_template("message.html", title="Open Insights from Canvas",
                               message="Open Insights from the left-hand menu in Canvas."), 401
    if not can_edit():
        return render_template("message.html", title="Course catalog",
                               message="The course catalog is made by Insights admins and the people who can change the 4-year planner's settings."), 403
    from .desk import csrf_token

    from . import spa

    return spa.page("catalog", "Course catalog") or render_template("catalog.html", school_name=ss.school().name, csrf=csrf_token())


@bp.route("/catalog/view")
def view():
    if not (session.get("user") and session.get("desk")) or session.get("student"):
        return render_template("message.html", title="Open Insights from Canvas",
                               message="Open Insights from the left-hand menu in Canvas."), 401
    return _render(config(), public=False)


@bp.route("/catalog/p/<token>")
def public(token):
    try:
        cfg = config()
    except StoreError:
        abort(503)
    if not cfg["token"] or not secrets.compare_digest(str(token), cfg["token"]):
        abort(404)
    resp = current_app.make_response(_render(cfg, public=True))
    resp.headers["Cache-Control"] = "public, max-age=300"
    resp.headers["X-Robots-Tag"] = "noindex"
    return resp


# --- API -------------------------------------------------------------------------------------


def _guard(fn):
    def wrapper(*a, **kw):
        from .desk import _csrf_ok

        if not can_edit():
            return jsonify({"error": "forbidden", "message": "Only Insights admins and the 4-year planner's editors can change the catalog."}), 403
        if request.method != "GET" and not _csrf_ok():
            return jsonify({"error": "csrf", "message": "Reload the page and try again."}), 400
        try:
            return fn(*a, **kw)
        except Refusal as e:
            return jsonify({"error": "refused", "message": e.message}), e.status
        except StoreError:
            return jsonify({"error": "store", "message": "Couldn't save just now. Try again in a minute."}), 503

    wrapper.__name__ = fn.__name__
    return wrapper


def _out(cfg: dict) -> dict:
    base = current_app.config["SETTINGS"].public_url
    return {"config": {k: v for k, v in cfg.items() if k != "token"},
            "public_url": f"{base}/catalog/p/{cfg['token']}" if cfg["token"] else "", **build(cfg, include_hidden=True)}


@bp.route("/api/catalog")
@_guard
def get():
    return jsonify(_out(config()))


@bp.route("/api/catalog", methods=["POST"])
@_guard
def save():
    import re

    body = request.get_json(silent=True) or {}
    cfg = config()
    if "title" in body:
        cfg["title"] = str(body["title"] or "").strip()[:120] or "Program of studies"
    if "year" in body:
        y = str(body["year"] or "").strip()
        if y and not re.fullmatch(r"\d{4}-\d{2}", y):
            raise Refusal(400, "Write the year like 2027-28.")
        cfg["year"] = y
    if "intro" in body:
        cfg["intro"] = str(body["intro"] or "").strip()[:6000]
    for k in ("hidden_subjects", "hidden_courses"):
        if k in body:
            cfg[k] = [str(x)[:60] for x in (body[k] or [])][:600]
    if body.get("link") == "new":
        cfg["token"] = secrets.token_urlsafe(18)
    elif body.get("link") == "off":
        cfg["token"] = ""
    me = (session.get("user") or {}).get("name", "")
    cfg.update(updated_by=me, updated_at=__import__("datetime").datetime.now().isoformat(timespec="seconds"))
    _store().put(*CONFIG, cfg)
    ss.record("planner", "Course catalog changed" + (" (public link)" if "link" in body else ""))
    return jsonify(_out(cfg))
