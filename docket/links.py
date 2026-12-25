"""Docket inside Insights' own pages: tasks made from something in Insights,
and Docket's place on Home, in the bell and in Find.

An **Add to Docket** button on a page in Insights (frontend/src/ui/docket.tsx)
names the thing it's on, like ``runbook:abc`` or ``rollover:2027-28``. The
server looks that thing up itself, checks this person can see it, and
suggests a title, a date and who it's for; the person changes what they like
and adds it. The task keeps where it came from, so the page can show it's
already in Docket and how it's going, and the task can link back.

What this keeps to:

- **Nothing about students.** SOURCES lists the only pages a task can be made
  from, and none of them is about a student. Adding one that is needs a
  neutral title, a private task by default, and care with what the title and
  link give away: open projects are read by all staff.
- **A link back gives nothing away.** It's the page's address, without whose or
  which it's about if that's private; the page still decides who may open it.
- **Notices stay in Docket.** The bell reads them from Docket's own database
  and marks them read there, so its Inbox and the bell always agree.
- **Nothing is made or finished by itself.** Finishing a task never changes
  the thing it came from.
- **Only tasks this person can see are counted**, so a private task stays
  private here too.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import timedelta

from flask import Blueprint, current_app, jsonify, request

from insights.store import StoreError

from . import bridge
from .model import OWN_KEY, STATUS_LABEL, Forbidden, Invalid, NotFound, at_least
from .together import address_of

links = Blueprint("docket_links", __name__, url_prefix="/api/docket")
MAX_STEPS = 30
MAX_DUTIES = 60
BELL = 30
YEAR = re.compile(r"\d{4}-\d{2}")


# --- What a task can be made from ------------------------------------------------------------


@dataclass
class Source:
    id: str                       # which one, unique within its kind
    label: str                    # where it's from, shown on the task
    href: str                     # the page in Insights
    title: str                    # suggested, like everything below
    due: str = ""
    note: str = ""
    people: list[int] = field(default_factory=list)  # Canvas user ids of whoever it's likely for
    private: bool = False         # start as a task only its maker and whoever it's for can see


def _runbook(ref: str) -> Source | None:
    from insights import runbook

    today = runbook._today()
    mine = None if runbook.editor() else runbook.ss.my_id()
    duty = next((d for d in runbook.duties(today, mine) if d["id"] == ref), None)
    return _duty(duty, today) if duty else None


def _duty(duty: dict, today) -> Source:
    """A duty comes round every year, so each year's is its own. One that's done for
    this year, or doesn't start until next, means next year's."""
    from insights import runbook

    due, year = duty["due"], runbook.year_label(today)
    if duty["state"] in ("done", "next_year"):
        start = runbook.year_start(today)
        then = start.replace(year=start.year + 1)
        due, year = runbook.due_in_year(int(duty["month"]), int(duty["day"]), then).isoformat(), runbook.year_label(then)
    return Source(f"{duty['id']}@{year}", "School-year runbook", "/runbook", duty["title"], due,
                  duty["notes"], [o["id"] for o in duty["owners"]])


def _for_year(ref: str) -> str:
    return ref if YEAR.fullmatch(ref) else ""


def _rollover(ref: str) -> Source | None:
    from insights import rollover

    year = _for_year(ref)
    if not year or not rollover.can_manage():
        return None
    cfg = rollover.config()
    return Source(year, "Course rollover", "/rollover", f"Get {year}'s courses their content",
                  cfg["deadline"] if cfg["year"] == year else "")


def _course_setup(ref: str) -> Source | None:
    from insights import course_setup

    year = _for_year(ref)
    if not year or not course_setup.can_manage():
        return None
    return Source(year, "Course setup", "/course-setup", f"Get {year}'s courses set up", course_setup.config()["due"])


def _handover(ref: str) -> Source | None:
    from insights import handover

    person = handover._store().get("people", ref) if ref.isdigit() and handover.can_use() else None
    if not person or person.get("student"):
        return None
    # News that someone is leaving isn't Docket's to share: neither the title nor the link says who, and it starts private.
    return Source(ref, "Hand over work", "/handover", "Hand over a colleague's work", private=True)


def _catalog(ref: str) -> Source | None:
    from insights import catalog

    if not catalog.can_edit():
        return None
    year = _for_year(str(catalog.config()["year"]))
    return Source(year or "next", "Course catalog", "/catalog", f"Finish the {year + ' ' if year else ''}course catalog")


SOURCES = {"runbook": _runbook, "rollover": _rollover, "course_setup": _course_setup, "handover": _handover,
           "catalog": _catalog}


NEW = "new"   # Find's "New Docket task": not from anything


def find(ref) -> tuple[str, Source]:
    kind, _, rest = str(ref or "")[:120].partition(":")
    source = SOURCES[kind](rest) if kind in SOURCES else None
    if source is None:
        raise NotFound("That isn't here any more, or you can't see it.")
    return kind, source


# --- Plumbing ------------------------------------------------------------------------------------


@links.before_request
def gate():
    no = bridge.refusal()
    if no:
        return jsonify(error=no[0], message=no[1]), no[2]
    if request.method != "GET" and not (bridge.csrf_ok() and request.is_json):
        return jsonify(error="csrf", message="Reload the page and try again."), 400
    if not bridge.docket().can_use():
        return jsonify(error="not_added", message="An admin has taken you off Docket."), 403


@links.after_request
def after(response):
    response.headers["Cache-Control"] = "no-store"
    bridge.send_queued_email()
    return response


@links.errorhandler(Invalid)
def _invalid(e):
    return jsonify(error="bad", message=str(e)), 400


@links.errorhandler(Forbidden)
def _forbidden(e):
    return jsonify(error="forbidden", message=str(e) or "Not allowed."), 403


@links.errorhandler(NotFound)
def _missing(e):
    return jsonify(error="missing", message=str(e) or "Not found."), 404


@links.errorhandler(StoreError)
def _store(e):
    current_app.logger.error("docket store: %s", e)
    return jsonify(error="store", message="Docket couldn't save or read just now. Try again in a minute."), 503


def _kept(kind: str, source: Source | None) -> dict | None:
    return {"kind": kind, "id": source.id, "label": source.label, "href": source.href} if source else None


def _brief(t: dict) -> dict:
    p = t["project"]
    return {"key": t["key"], "title": t["title"], "status": t["status"], "status_label": STATUS_LABEL[t["status"]],
            "due": t.get("due") or "", "href": f"/docket/t/{t['key']}",
            "project": "" if p.get("own") else p["name"]}


# --- Routes ----------------------------------------------------------------------------------------


@links.get("/item")
def item():
    """What Add to Docket starts with: the suggestions, and where it could go."""
    d = bridge.docket()
    ref = request.args.get("ref")
    source = Source("", "", "", "") if ref == NEW else find(ref)[1]
    places = [{"key": OWN_KEY, "name": "", "open": False}]
    places += [{"key": p["key"], "name": p["name"], "open": p.get("visibility", "staff") == "staff"}
               for p in d.projects() if not p.get("archived") and at_least(p["level"], "edit")]
    likely = [address_of(d, i) for i in source.people]
    return jsonify({"title": source.title, "due": source.due, "note": source.note, "from": source.label,
                    "private": source.private, "places": places, "likely": [a for a in likely if a], "me": d.me})


@links.get("/people")
def people():
    """Who a task in this project can be for."""
    d = bridge.docket()
    key = str(request.args.get("project") or OWN_KEY).upper()
    p = {"own": True} if key == OWN_KEY else d.project(key)
    return jsonify({"people": [{"email": a, "name": d.full_name(a)} for a in d.assignable(p)]})


@links.post("/add")
def add():
    d = bridge.docket()
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise Invalid("Expected a JSON object.")
    kind, source = (NEW, None) if data.get("ref") == NEW else find(data.get("ref"))
    steps = [s.strip() for s in str(data.get("steps") or "").splitlines() if s.strip()]
    if len(steps) > MAX_STEPS:
        raise Invalid(f"That's {len(steps)} steps; add up to {MAX_STEPS} here, and more in Docket.")
    if any(len(s) > 200 for s in steps):
        raise Invalid("Keep each step to 200 characters.")
    who = [str(data["for"])] if data.get("for") else []
    t = d.create_task(data.get("project") or OWN_KEY, data.get("title"), due=data.get("due") or None, assignees=who,
                      description=str(data.get("note") or ""),
                      source=_kept(kind, source))
    for step in steps:
        d.create_task(None, step, parent=t["key"], assignees=[])
    return jsonify({"task": _brief(d.task(t["key"]))}), 201


@links.get("/from/<kind>")
def made(kind):
    """The tasks made from one kind of thing that this person can see, by the thing they're from."""
    if kind not in SOURCES:
        raise NotFound("Docket doesn't keep tasks from there.")
    out: dict[str, list] = {}
    for t in bridge.docket().tasks_from(kind):
        out.setdefault(t["source"]["id"], []).append(_brief(t))
    return jsonify({"made": out})


@links.get("/week")
def week():
    """For Home: this person's open tasks that are overdue or due in the next seven days."""
    d = bridge.docket()
    until = (d.today + timedelta(days=7)).isoformat()
    open_ = [t for t in d.my_tasks("assigned") if t["status"] != "done"]
    soon = sorted((t for t in open_ if t.get("due") and t["due"] <= until), key=lambda t: t["due"])
    return jsonify({"tasks": [_brief(t) for t in soon[:6]], "soon": len(soon), "open": len(open_),
                    "today": d.today.isoformat()})


@links.route("/bell", methods=["GET", "POST"])
def bell():
    """This person's Docket notices, for Insights' bell. Opening it marks the ones shown as read."""
    d = bridge.docket()
    if request.method == "POST":
        ids = (request.get_json(silent=True) or {}).get("ids")
        if not isinstance(ids, list) or len(ids) > BELL:
            raise Invalid("Expected the notices to mark as read.")
        for i in ids:
            d.mark_one_read(str(i))
        return jsonify({"ok": True})
    bridge.daily_jobs(d)   # the day's due-tomorrow reminders, if nobody has opened Docket yet today
    if request.args.get("count"):
        return jsonify({"unread": d.unread()})
    return jsonify({"unread": d.unread(), "items": [
        {"id": n["id"], "subject": n["text"], "body": n.get("title", ""), "link": f"/docket/t/{n['task_key']}",
         "at": n["at"].isoformat(), "read": bool(n.get("read"))} for n in d.inbox()[:BELL]]})


@links.get("/find")
def find_tasks():
    """For Find (Ctrl K): tasks and projects this person can see, by name."""
    q = str(request.args.get("q") or "")[:100]
    if len(q.strip()) < 2:
        return jsonify({"tasks": [], "projects": []})
    got = bridge.docket().search(q)
    tasks = [got["exact"]] if got["exact"] else got["tasks"]
    return jsonify({"tasks": [_brief(t) for t in tasks[:6]],
                    "projects": [{"key": p["key"], "name": p["name"], "href": f"/docket/p/{p['key']}"}
                                 for p in got["projects"] if not p.get("archived")][:4]})


# --- Several runbook duties as one project ----------------------------------------------------------


def _coming() -> dict[str, tuple[dict, Source]]:
    """The runbook duties this person can see, each at its next date."""
    from insights import runbook

    today = runbook._today()
    rows = [(d, _duty(d, today)) for d in runbook.duties(today, None if runbook.editor() else runbook.ss.my_id())]
    return {d["id"]: (d, s) for d, s in sorted(rows, key=lambda x: x[1].due)}


@links.get("/season")
def season():
    d = bridge.docket()
    made: dict[str, dict] = {}
    for t in d.tasks_from("runbook"):
        made.setdefault(t["source"]["id"], _brief(t))
    return jsonify({
        "duties": [{"id": i, "title": s.title, "due": s.due, "owners": [o["name"] for o in duty["owners"]], "task": made.get(s.id)}
                   for i, (duty, s) in _coming().items()],
        "teams": [{"id": t["id"], "name": t["name"]} for t in d.teams() if d.can_create_project(t)]})


@links.post("/season")
def make_season():
    """One project with a task for each duty chosen, for its owners, on its date."""
    d, data = bridge.docket(), request.get_json(silent=True)
    if not isinstance(data, dict) or not isinstance(data.get("duties"), list):
        raise Invalid("Expected the duties to use.")
    ids = list(dict.fromkeys(str(i) for i in data["duties"]))
    if not ids:
        raise Invalid("Tick at least one duty.")
    if len(ids) > MAX_DUTIES:
        raise Invalid(f"Choose up to {MAX_DUTIES} duties at a time.")
    known = _coming()
    if any(i not in known for i in ids):
        raise NotFound("A duty you ticked isn't here any more. Close this and look again.")
    p = d.create_project(str(data.get("team") or ""), data.get("key"), data.get("name"), "From the school-year runbook.",
                         "private" if data.get("private") else "staff")
    chosen = [known[i] for i in known if i in ids]   # in date order
    owners = {o["id"]: address_of(d, o["id"]) for duty, _ in chosen for o in duty["owners"]}
    listed = {a for a, person in d.people().items() if person.get("member") and not person.get("guest")}
    if p["visibility"] == "private":   # whoever has a task in it has to be able to see it
        for a in sorted(set(owners.values()) & listed - {d.me}):
            d.add_member(p["key"], a, "edit")
    can = set(d.project_people(d.project(p["key"])))
    left, failed, made = [], [], 0
    with d.in_bulk():
        for duty, s in chosen:
            missing = [o["name"] for o in duty["owners"] if owners[o["id"]] not in can]
            try:
                d.create_task(p["key"], s.title, due=s.due, description=s.note, source=_kept("runbook", s),
                              assignees=[owners[o["id"]] for o in duty["owners"] if owners[o["id"]] in can])
            except StoreError as e:
                current_app.logger.error("docket: season: %s", e)
                failed.append(s.title)
                continue
            made += 1
            left += missing
    return jsonify({"project": {"key": p["key"], "name": p["name"], "href": f"/docket/p/{p['key']}"}, "made": made,
                    "failed": failed, "not_on_docket": sorted(set(left))}), 201
