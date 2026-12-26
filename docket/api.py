"""Docket's JSON API, which the React front end (web/) uses for everything.

Every answer comes from docket.py, which checks who may see and do what, so
this file only translates. Two rules keep it safe:

- **Only listed fields go out.** Store documents hold more than a screen needs
  (a project's guests and end dates, say). The out_* functions below copy just
  the fields each screen uses; nothing is passed through wholesale.
- **Changes come as JSON.** Writes must send Content-Type: application/json,
  which a form on another site can't do. With the sign-in library's
  same-origin check, that keeps other sites from making changes as you.
"""

from __future__ import annotations

import logging
from datetime import date, datetime

from flask import Blueprint, current_app, jsonify, request

from .school import audit

from . import asks, dates, filters, notes, timeline
from insights.store import StoreError

from . import bridge
from .integrations import EMAIL_KINDS, FILE_KINDS, email_prefs, slack_prefs
from .docket import rank_of
from .model import (GOAL_STATUSES, GUEST_LEVELS, LEVELS, MAX_BULK, MAX_IMPORT_BYTES, MAX_UPLOAD, OWN_KEY, PRIORITIES, REPEATS, SORTS,
                    STATUSES, THEMES, Forbidden, Invalid, NotFound, assignees_of, color_index, initials, iso_date, text_doc)

log = logging.getLogger(__name__)
api = Blueprint("docket_api", __name__, url_prefix="/docket/api")


docket = bridge.docket


# --- Plumbing -------------------------------------------------------------------------

# How big a request may be; everything else gets the default.
REQUEST_LIMITS = {
    "docket_api.upload_file": MAX_UPLOAD + 256 * 1024,  # a file from someone's computer, going on to Drive
    "docket_api.import_jira_preview": MAX_IMPORT_BYTES + 64 * 1024,  # a Jira export, as text
    "docket_api.import_jira": MAX_IMPORT_BYTES + 64 * 1024,
}


@api.before_request
def gate():
    no = bridge.refusal()
    if no:
        return jsonify(error=no[1], code=no[0]), no[2]
    limit = REQUEST_LIMITS.get(request.endpoint, 2 * 1024 * 1024)
    request.max_content_length = limit  # also stops a body that runs past what it declared
    if (request.content_length or 0) > limit:
        return jsonify(error="That's too big to send."), 413
    if request.method not in ("GET", "HEAD"):
        if not bridge.csrf_ok():
            return jsonify(error="Reload the page and try again.", code="csrf"), 400
        if not request.is_json and not _upload_request():
            return jsonify(error="Send changes as JSON."), 415
    d = docket()
    if not d.can_use():
        return jsonify(error="An admin has taken you off Docket. Ask them if you need to be on it.",
                       code="not_added", me=d.me), 403
    bridge.daily_jobs(d)


def _upload_request() -> bool:
    """File uploads are the one change not sent as JSON."""
    return (request.endpoint == "docket_api.upload_file" and request.headers.get("X-Docket-Upload") == "1"
            and (request.mimetype or "").startswith("multipart/form-data"))


@api.after_request
def after(response):
    response.headers["Cache-Control"] = "no-store"
    bridge.send_queued_email()
    return response


@api.errorhandler(StoreError)
def _no_store(e):
    current_app.logger.error("docket store: %s", e)
    return jsonify(error="Docket couldn't save or read just now. Try again in a minute."), 503


@api.errorhandler(Invalid)
def _invalid(e):
    return jsonify(error=str(e)), 400


@api.errorhandler(Forbidden)
def _forbidden(e):
    return jsonify(error=str(e) or "Not allowed."), 403


@api.errorhandler(NotFound)
def _not_found(e):
    return jsonify(error=str(e) or "Not found."), 404


@api.errorhandler(404)
def _no_route(e):
    return jsonify(error="Not found."), 404


@api.errorhandler(405)
def _no_method(e):
    return jsonify(error="Not allowed."), 405


def body() -> dict:
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise Invalid("Expected a JSON object.")
    return data


def clean(value):
    """JSON-friendly: dates and times as ISO strings."""
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, dict):
        return {k: clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [clean(v) for v in value]
    return value


class Names:
    """Collects every address an answer mentions, to send their names alongside."""

    def __init__(self, d):
        self.d = d
        self.seen: set[str] = set()

    def __call__(self, address):
        if address:
            self.seen.add(address)
        return address

    def many(self, addresses):
        for a in addresses or []:
            self(a)
        return list(addresses or [])

    def out(self) -> dict:
        return {a: {"name": self.d.full_name(a), "initials": initials(self.d.full_name(a)), "color": color_index(a)}
                for a in sorted(self.seen)}


def reply(data: dict, names: Names | None = None, status: int = 200):
    if names is not None:
        data = {**data, "names": names.out()}
    return jsonify(clean(data)), status


# --- What goes out ---------------------------------------------------------------------

def out_team(t: dict | None) -> dict | None:
    if not t:
        return None
    return {"id": t["id"], "name": t["name"], "slack": t.get("slack") or "", "guests_allowed": bool(t.get("guests_allowed"))}


def out_project(p: dict) -> dict:
    return {"key": p["key"], "name": p["name"], "own": bool(p.get("own")), "level": p.get("level"),
            "archived": bool(p.get("archived")), "visibility": p.get("visibility", "staff"),
            "guests_allowed": bool(p.get("guests_allowed")), "description": p.get("description", ""),
            "team": out_team(p.get("team")), "sections": [{"id": x["id"], "name": x["name"]} for x in p.get("sections") or []]}


def out_task(t: dict, names: Names, full: bool = False) -> dict:
    p = t["project"]
    links = t.get("links", [])
    row = {
        "id": t["id"], "key": t["key"], "title": t["title"], "status": t["status"],
        "priority": t.get("priority", "normal"), "assignees": names.many(assignees_of(t)),
        "start": t.get("start"), "due": t.get("due"), "labels": t.get("labels", []), "repeat": t.get("repeat") or "",
        "parent_id": t.get("parent_id"), "milestone_id": t.get("milestone_id"),
        "section_id": t.get("section_id"), "rank": rank_of(t),
        "checklist_done": sum(1 for c in t.get("checklist", []) if c.get("done")),
        "checklist_total": len(t.get("checklist", [])), "links_count": len(links),
        "updated": t.get("updated"), "created": t.get("created"), "done_at": t.get("done_at"),
        "project": {"key": p["key"], "name": p["name"], "own": bool(p.get("own")), "level": p.get("level"),
                    "archived": bool(p.get("archived"))},
    }
    if full:
        row.update({
            "description": t.get("description", ""),
            "description_doc": t.get("description_doc") or text_doc(t.get("description", "")),
            "checklist": t.get("checklist", []),
            "links": [{"url": x["url"], "title": x.get("title", ""), "label": x.get("label", ""), "kind": x.get("kind", ""),
                       "added_by": names(x.get("added_by")), "made_by_docket": bool(x.get("made_by_docket")),
                       "uploaded": bool(x.get("uploaded")), "from_drive": bool(x.get("from_drive")),
                       "mime": x.get("mime", ""), "size": x.get("size")}
                      for x in links],
            "watchers": names.many(t.get("watchers", [])), "created_by": names(t.get("created_by")),
            "repeated_to": t.get("repeated_to"),
            "source": {k: t["source"][k] for k in ("label", "href")} if t.get("source") else None,
            "requested_by": names(t.get("requested_by")), "request_form": t.get("request_form") or "",
            "approval": {"to": names(a["to"]), "asked_by": names(a.get("asked_by")), "asked_at": a.get("asked_at"),
                         "note": a.get("note", ""), "state": a.get("state"), "decided_at": a.get("decided_at"),
                         "reply": a.get("reply", "")} if (a := t.get("approval")) else None,
        })
    return row


def out_comment(c: dict, names: Names) -> dict:
    return {"id": c["id"], "author": names(c["author"]), "body": c["body"], "doc": c.get("doc") or text_doc(c["body"]),
            "created": c["created"], "edited": c.get("edited")}


# --- Who I am, and the menu --------------------------------------------------------------

@api.get("/me")
def me():
    d = docket()
    names = Names(d)
    calendar = bridge.calendar()
    mailer = bridge.mailer()
    teams = []
    for t in d.teams():
        teams.append({**out_team(t), "member": d.in_team(t), "lead": d.me in t.get("leads", []),
                      "can_manage": d.can_manage_team(t), "can_create": d.can_create_project(t)})
    projects = [out_project(p) for p in d.projects()]
    return reply({
        "me": names(d.me), "admin": d.admin, "guest": d.guest, "title": bridge.TITLE, "insights": bridge.insights_name(), "logo": bridge.logo(),
        "env": "live", "today": d.today, "unread": d.unread(), "to_approve": asks.waiting_on_me(d), "school_dates": bridge.school_dates(),
        "teams": teams, "projects": projects, "own_key": OWN_KEY,
        "can_start_project": not d.guest and any(t["can_create"] for t in teams),
        "google": {"enabled": bool(calendar), "connected": bool(calendar and calendar.connected(d.me)),
                   "calendar": bool(calendar and calendar.syncs_calendar(d.me)),
                   "files": bool(calendar and calendar.can_make_files(d.me)),
                   "search": bool(calendar and calendar.can_search(d.me))},
        "mail": {"enabled": bool(mailer), "on": bool(mailer and mailer.status())},
        "my_name": (d.people().get(d.me) or {}).get("name") or "",
        "theme": bridge.look()["theme"],
        "email_prefs": email_prefs(d.people().get(d.me)),
        "slack": {"enabled": bool(bridge.slack()), "prefs": slack_prefs(d.people().get(d.me))},
        "choices": {"statuses": STATUSES, "priorities": PRIORITIES, "repeats": REPEATS, "levels": LEVELS,
                    "guest_levels": GUEST_LEVELS, "goal_statuses": GOAL_STATUSES, "sorts": SORTS, "themes": THEMES,
                    "due": filters.DUE_CHOICES, "email_kinds": [[k, label] for k, label, _ in EMAIL_KINDS],
                    "file_kinds": [[k, v[1]] for k, v in FILE_KINDS.items()]},
    }, names)


@api.patch("/me")
def update_me():
    data, d = body(), docket()
    if "name" in data:
        d.set_my_name(data["name"])
    if "theme" in data:
        bridge.set_theme(data["theme"])
    if "slack_prefs" in data:
        if not isinstance(data["slack_prefs"], dict):
            raise Invalid("Slack choices must be a list of on and off switches.")
        d.set_slack_prefs(data["slack_prefs"])
    if "email_prefs" in data:
        if not isinstance(data["email_prefs"], dict):
            raise Invalid("Expected a set of email choices.")
        d.set_email_prefs(data["email_prefs"])
    return me()


@api.post("/me/google/connect")
def google_connect():
    """Where to send this person's new tab to connect their Google account."""
    calendar = bridge.calendar()
    if not calendar:
        raise NotFound("Google isn't set up for Docket.")
    return reply({"url": calendar.start(docket().me, bridge.google_return())})


@api.post("/me/google/disconnect")
def google_disconnect():
    calendar = bridge.calendar()
    if not calendar:
        raise NotFound("Google isn't set up for this app.")
    d = docket()
    calendar.disconnect(d.me, remove_calendar=bool(body().get("remove_calendar")))
    audit(d.me, "disconnected Google")
    return reply({"ok": True})


# --- My tasks, inbox, search ----------------------------------------------------------------

@api.get("/my-tasks")
def my_tasks():
    d = docket()
    names = Names(d)
    tab = request.args.get("tab", "assigned")
    if tab not in ("assigned", "watching", "created"):
        tab = "assigned"
    return reply({"tab": tab, "tasks": [out_task(t, names) for t in d.my_tasks(tab)]}, names)


@api.post("/tasks")
def quick_add():
    """A task of your own, or in a project, or (with parent) a subtask."""
    data, d = body(), docket()
    names = Names(d)
    assignees = data.get("assignees")
    if assignees is None and not data.get("parent"):
        assignees = [d.me]  # added from My tasks: yours unless you say otherwise
    t = d.create_task(data.get("project") or OWN_KEY, data.get("title"), due=data.get("due"),
                      status=data.get("status") or "todo", start=data.get("start"), assignees=assignees,
                      parent=data.get("parent"), section_id=data.get("section_id"),
                      priority=data.get("priority") or "normal")
    if data.get("after") or data.get("before"):  # added in the middle of a list
        d.move_task(t["key"], before=data.get("before"), after=data.get("after"))
    return reply({"task": out_task(d.task(t["key"]), names)}, names, 201)


@api.get("/inbox")
def inbox():
    d = docket()
    items = [{"id": n["id"], "text": n["text"], "task_key": n["task_key"], "at": n["at"], "read": bool(n.get("read")),
              "kind": n.get("kind", "")} for n in d.inbox()]
    return reply({"items": items})


@api.post("/inbox/<notification_id>/read")
def inbox_read_one(notification_id):
    docket().mark_one_read(notification_id)
    return reply({"ok": True})


@api.post("/inbox/read")
def inbox_read():
    docket().mark_read()
    return reply({"ok": True})


@api.get("/search")
def search():
    d = docket()
    names = Names(d)
    found = d.search(request.args.get("q", ""))
    return reply({"tasks": [out_task(t, names) for t in found["tasks"]],
                  "projects": [out_project(p) for p in found["projects"]],
                  "exact": found["exact"]["key"] if found.get("exact") else None}, names)


# --- Teams --------------------------------------------------------------------------------

@api.get("/teams/<team_id>")
def team(team_id):
    d = docket()
    names = Names(d)
    t = d.team(team_id)
    members = [{"email": names(m["email"]), "lead": m["lead"], "added": m["added"], "via_group": m["via_group"]}
               for m in d.team_members(t)]
    return reply({"team": {**out_team(t), "group": t.get("group") or ""}, "members": members,
                  "projects": [out_project(p) for p in d.projects(team_id)],
                  "can_manage": d.can_manage_team(t), "can_create": d.can_create_project(t),
                  "known": names.many(d.assignable({"own": True})),
                  "forms": [{"id": f["id"], "name": f["name"], "intro": f.get("intro", ""), "project": f["project"],
                             "approver": names(f.get("approver")) if d.can_manage_team(t) else None,
                             "approval": bool(f.get("approver"))} for f in asks.team_forms(d, t)]}, names)


@api.put("/teams/<team_id>/forms")
def set_team_forms(team_id):
    data, d = body(), docket()
    asks.set_forms(d, team_id, data.get("forms"))
    return team(team_id)


# --- Requests and approvals ------------------------------------------------------------------
# Only what asks.py chooses to show: the person who asked and the approver may not be able to open
# the project, so these never send a whole task.

@api.get("/requests")
def requests_page():
    return reply(asks.page(docket()))


@api.post("/requests")
def make_request():
    data, d = body(), docket()
    made = asks.submit(d, str(data.get("team") or ""), str(data.get("form") or ""), data.get("title"),
                       data.get("details"), data.get("needed_by"))
    return reply({"request": made, **asks.page(d)}, status=201)


@api.post("/approvals/<key>")
def decide_approval(key):
    data, d = body(), docket()
    asks.decide(d, key, data.get("approve") is True, data.get("reply"))
    return reply(asks.page(d))


@api.put("/tasks/<key>/approval")
def ask_for_approval(key):
    data, d = body(), docket()
    asks.ask_approval(d, key, data.get("to"), data.get("note"))
    return task(key)


@api.get("/teams/<team_id>/timeline")
def team_timeline(team_id):
    d = docket()
    names = Names(d)
    d.team(team_id)
    live = [p for p in d.projects(team_id) if not p.get("archived")]
    tasks = [t for p in live for t in d.project_tasks(p["key"]) if not t.get("parent_id")]
    milestones = [m for p in live for m in d.milestones(p["key"])]
    return reply({"timeline": out_timeline(timeline.layout(tasks, milestones, d.today, group_by_project=True), names)},
                 names)


@api.post("/teams/<team_id>/members")
def add_team_member(team_id):
    data = body()
    docket().add_team_member(team_id, data.get("email"), bool(data.get("lead")))
    return team(team_id)


@api.delete("/teams/<team_id>/members/<path:address>")
def remove_team_member(team_id, address):
    docket().remove_team_member(team_id, address)
    return team(team_id)


@api.get("/admin/teams")
def admin_teams():
    d = docket()
    if not d.admin:
        raise Forbidden("Only admins can manage teams.")
    return reply({"teams": [{**out_team(t), "group": t.get("group") or "", "people": len(d.team_members(t))}
                            for t in d.teams()]})


@api.post("/teams")
def create_team():
    data = body()
    t = docket().create_team(data.get("name"), data.get("group"), data.get("slack"), bool(data.get("guests_allowed")))
    return reply({"id": t["id"] if isinstance(t, dict) else t}, status=201)


@api.patch("/teams/<team_id>")
def update_team(team_id):
    data, d = body(), docket()
    d.update_team(team_id, data.get("name"), data.get("group"), data.get("slack"), bool(data.get("guests_allowed")))
    return admin_teams()


# --- Projects -----------------------------------------------------------------------------

@api.post("/projects")
def create_project():
    data = body()
    p = docket().create_project(data.get("team"), data.get("key"), data.get("name"), data.get("description", ""),
                                data.get("visibility", "staff"))
    return reply({"key": p["key"]}, status=201)


@api.get("/projects/<key>")
def project(key):
    d = docket()
    names = Names(d)
    p = d.project(key)
    tasks = d.project_tasks(key, include_old_done=request.args.get("done") == "1")
    everything = {t["id"]: t for t in d.project_tasks(key, include_old_done=True)}
    counts: dict[str, list[int]] = {}
    for t in everything.values():
        if t.get("parent_id"):
            c = counts.setdefault(t["parent_id"], [0, 0])
            c[0] += t["status"] == "done"
            c[1] += 1
    milestones = d.milestones(key)
    out = [{**out_task(t, names), "subtasks_done": counts.get(t["id"], [0, 0])[0],
            "subtasks_total": counts.get(t["id"], [0, 0])[1],
            "parent_key": everything[t["parent_id"]]["key"] if t.get("parent_id") in everything else None,
            "waits_on": [everything[i]["key"] for i in t.get("waits_on", []) if i in everything]}
           for t in tasks]
    return reply({"project": out_project(p), "tasks": out,
                  "milestones": [{"id": m["id"], "name": m["name"], "date": m["date"]} for m in milestones],
                  "people": names.many(d.project_people(p)), "labels": d.project_labels(key)}, names)


def out_timeline(tl: dict, names: Names) -> dict:
    rows = []
    for r in tl["rows"]:
        if r["kind"] == "task":
            rows.append({k: r[k] for k in ("kind", "key", "title", "status", "status_label", "start", "span", "clipped",
                                            "late", "at_risk", "start_iso", "due_iso", "waits_on")}
                        | {"assignees": names.many(r["assignees"])})
        else:
            rows.append({k: v for k, v in r.items() if k != "task"})
    return {**{k: v for k, v in tl.items() if k not in ("rows", "undated")}, "rows": rows,
            "undated": [{"key": t["key"], "title": t["title"], "status": t["status"]} for t in tl.get("undated", [])]}


@api.get("/projects/<key>/timeline")
def project_timeline(key):
    d = docket()
    names = Names(d)
    p = d.project(key)
    f = filters.read(request.args)
    tasks = [t for t in filters.apply(d.project_tasks(key), f, d.me, d.today) if not t.get("parent_id")]
    return reply({"timeline": out_timeline(timeline.layout(tasks, d.milestones(p["key"]), d.today, group_by_project=False), names)}, names)


@api.get("/projects/<key>/dashboard")
def project_dashboard(key):
    d = docket()
    names = Names(d)
    stats = d.project_stats(key)
    for row in stats["by_person"]:
        names(row["email"])
    return reply({"project": out_project(d.project(key)), "stats": stats,
                  "milestones": [{"id": m["id"], "name": m["name"], "date": m["date"]} for m in d.milestones(key)]}, names)


@api.post("/projects/<key>/sections")
def add_section(key):
    data = body()
    made = docket().add_section(key, data.get("name"), data.get("before"))
    return reply({"section": made, "project": out_project(docket().project(key))}, status=201)


@api.patch("/projects/<key>/sections/<section_id>")
def rename_section(key, section_id):
    d = docket()
    d.rename_section(key, section_id, body().get("name"))
    return reply({"project": out_project(d.project(key))})


@api.post("/projects/<key>/sections/<section_id>/move")
def move_section(key, section_id):
    d = docket()
    d.move_section(key, section_id, body().get("before"))
    return reply({"project": out_project(d.project(key))})


@api.delete("/projects/<key>/sections/<section_id>")
def delete_section(key, section_id):
    d = docket()
    d.delete_section(key, section_id)
    return reply({"project": out_project(d.project(key))})


@api.patch("/projects/<key>")
def update_project(key):
    data, d = body(), docket()
    p = d.project(key)
    d.update_project(key, data.get("name", p["name"]), data.get("description", p.get("description", "")),
                     data.get("visibility", p.get("visibility", "staff")),
                     bool(data.get("guests_allowed", p.get("guests_allowed"))))
    return access(key)


@api.post("/projects/<key>/notes/read")
def read_notes(key):
    """The action items in pasted meeting notes, to check before any are made. Nothing is stored."""
    data, d = body(), docket()
    p = d.project(key)
    d.need(p, "edit")
    names = Names(d)
    found = notes.read(str(data.get("notes") or ""), [(a, d.full_name(a)) for a in d.assignable(p)], d.today)
    return reply({"items": [{**i, "assignee": names(i["assignee"])} for i in found],
                  "people": names.many(d.assignable(p)),
                  "sections": [{"id": s["id"], "name": s["name"]} for s in d.sections(p)]}, names)


@api.post("/projects/<key>/notes")
def tasks_from_notes(key):
    data, d = body(), docket()
    items = data.get("items")
    if not isinstance(items, list) or not items or len(items) > notes.MAX_ITEMS:
        raise Invalid(f"Choose between 1 and {notes.MAX_ITEMS} tasks.")
    p = d.project(key)
    d.need(p, "edit")
    people = set(d.assignable(p))
    for i in items:  # check them all first, so it's all or nothing
        if not isinstance(i, dict) or not str(i.get("title") or "").strip():
            raise Invalid("Each task needs a title.")
        if i.get("assignee") and i["assignee"] not in people:
            raise Invalid(f"{i['assignee']} isn't on this project. Add them first, or leave the task for no one.")
        iso_date(i.get("due") or None, "Due date")
    section = d._section_id(p, data.get("section") or None)
    made = []
    with d.in_bulk():
        for i in items:
            made.append(d.create_task(key, i.get("title"), assignees=[i["assignee"]] if i.get("assignee") else [],
                                      due=i.get("due") or None, label_list=["meeting"], section_id=section))
    return reply({"made": [t["key"] for t in made]}, status=201)


@api.post("/projects/<key>/archive")
def archive_project(key):
    docket().archive_project(key, bool(body().get("archived")))
    return reply({"ok": True})


@api.get("/projects/<key>/access")
def access(key):
    d = docket()
    names = Names(d)
    p = d.project(key)
    d.need(p, "lead")
    rows = [{"email": names(r["email"]), "can": r["can"], "guest": bool(r.get("guest")), "until": r.get("until"),
             "expired": bool(r.get("expired"))} for r in d.access_list(key)]
    return reply({"project": out_project(p), "rows": rows}, names)


@api.post("/projects/<key>/members")
def add_member(key):
    data, d = body(), docket()
    d.add_member(key, data.get("email"), data.get("can"), data.get("until"))
    return access(key)


@api.delete("/projects/<key>/members/<path:address>")
def remove_member(key, address):
    d = docket()
    address = address.strip().lower()
    d.remove_member(key, address)
    return access(key)


@api.post("/projects/<key>/milestones")
def add_milestone(key):
    data = body()
    docket().add_milestone(key, data.get("name"), data.get("date"))
    return reply({"ok": True}, status=201)


@api.delete("/projects/<key>/milestones/<milestone_id>")
def remove_milestone(key, milestone_id):
    docket().remove_milestone(key, milestone_id)
    return reply({"ok": True})


# --- Tasks --------------------------------------------------------------------------------

@api.get("/tasks/<key>")
def task(key, note=None):
    d = docket()
    names = Names(d)
    t = d.task(key)
    p = t["project"]
    own = bool(p.get("own"))
    siblings = {} if own else {s["id"]: s for s in d.project_tasks(p["key"], include_old_done=True)}
    google = bridge.calendar()
    parent = d.parent(t)
    return reply({
        "task": out_task(t, names, full=True),
        "project": out_project(p),
        "parent": {"key": parent["key"], "title": parent["title"]} if parent else None,
        "subtasks": [out_task(s, names) for s in d.subtasks(t)],
        "waits_on": [{"key": siblings[i]["key"], "title": siblings[i]["title"], "status": siblings[i]["status"]}
                     for i in t.get("waits_on", []) if i in siblings],
        "comments": [out_comment(c, names) for c in d.comments(t)],
        "history": [{"actor": names(h["actor"]), "text": h["text"], "at": h["at"]} for h in d.history(t)],
        "people": names.many(d.assignable(p)),
        "milestones": [] if own else [{"id": m["id"], "name": m["name"], "date": m["date"]} for m in d.milestones(p["key"])],
        "labels": [] if own else d.project_labels(p["key"]),
        "goals": d.task_goals(t), "goal_choices": d.goal_choices(),
        "can_delete": d.can_delete(t), "watching": d.me in t.get("watchers", []),
        "can_make_files": bool(google and google.can_make_files(d.me)),
        "on_calendar": bool(google and t.get("due") and t["status"] != "done"
                            and any(google.connected(a) for a in assignees_of(t))),
        "note": note,
    }, names)


TASK_FIELDS = ("title", "description", "description_doc", "status", "priority", "assignees", "start", "due",
               "milestone_id", "waits_on", "labels", "repeat", "section_id", "goal_ids")


@api.post("/tasks/bulk")
def bulk():
    """Change or delete many tasks at once. Each is checked on its own; the answer
    says which worked and why any didn't."""
    data, d = body(), docket()
    keys = data.get("keys")
    if not isinstance(keys, list) or not keys or len(keys) > MAX_BULK:
        raise Invalid(f"Choose between 1 and {MAX_BULK} tasks.")
    changes = {f: v for f, v in (data.get("changes") or {}).items() if f in TASK_FIELDS + ("add_assignee", "add_label")}
    done, failed = [], []
    for key in dict.fromkeys(str(k).upper() for k in keys):
        try:
            if data.get("delete"):
                d.delete_task(key)
            else:
                these = dict(changes)
                t = d.task(key)
                if "add_assignee" in these:
                    these["assignees"] = assignees_of(t) + [these.pop("add_assignee")]
                if "add_label" in these:
                    these["labels"] = t.get("labels", []) + [these.pop("add_label")]
                d.update_task(key, these)
            done.append(key)
        except (Invalid, Forbidden, NotFound) as e:
            failed.append({"key": key, "error": str(e)})
    if done:
        audit(d.me, "bulk " + ("deleted" if data.get("delete") else "changed"), ", ".join(done[:20]), count=len(done))
    return reply({"done": done, "failed": failed})


@api.post("/tasks/<key>/move")
def move_task(key):
    """A drag in a list or board: a new place in the custom order, and maybe a new
    section, status, assignee, priority or due date (whatever the columns are)."""
    data, d = body(), docket()
    changes = {f: data[f] for f in ("section_id", "status", "assignees", "priority", "due") if f in data}
    d.move_task(key, before=data.get("before"), after=data.get("after"), changes=changes or None)
    return task(key)


@api.patch("/tasks/<key>")
def update_task(key):
    data, d = body(), docket()
    changes = {f: data[f] for f in TASK_FIELDS if f in data}
    if "start" in changes or "due" in changes:
        if set(changes) <= {"start", "due"} and data.get("move"):
            moved = d.move_dates(key, changes.get("start"), changes.get("due"))  # dependents follow
            return task(key, f"Moved {len(moved) - 1} waiting task{'s' if len(moved) != 2 else ''} too."
                        if len(moved) > 1 else None)
    if isinstance(changes.get("waits_on"), list):
        changes["waits_on"] = ", ".join(changes["waits_on"])
    d.update_task(key, changes)
    return task(key)


@api.delete("/tasks/<key>")
def delete_task(key):
    d = docket()
    t = d.task(key)
    d.delete_task(key)
    return reply({"ok": True, "project": t["project"]["key"] if not t["project"].get("own") else None})


@api.post("/tasks/<key>/assignees")
def change_assignees(key):
    data, d = body(), docket()
    if data.get("action") == "remove":
        d.remove_assignee(key, data.get("email"))
    else:
        d.add_assignee(key, data.get("email"))
    return task(key)


@api.post("/tasks/<key>/comments")
def add_comment(key):
    data = body()
    docket().add_comment(key, data.get("body"), data.get("doc"))
    return task(key)


@api.patch("/tasks/<key>/comments/<comment_id>")
def edit_comment(key, comment_id):
    data = body()
    docket().edit_comment(key, comment_id, data.get("body"), data.get("doc"))
    return task(key)


@api.delete("/tasks/<key>/comments/<comment_id>")
def delete_comment(key, comment_id):
    docket().delete_comment(key, comment_id)
    return task(key)


@api.post("/tasks/<key>/checklist")
def add_check(key):
    docket().add_check(key, body().get("text"))
    return task(key)


@api.post("/tasks/<key>/checklist/<int:index>/toggle")
def toggle_check(key, index):
    docket().toggle_check(key, index)
    return task(key)


@api.delete("/tasks/<key>/checklist/<int:index>")
def remove_check(key, index):
    docket().remove_check(key, index)
    return task(key)


@api.post("/tasks/<key>/links")
def add_link(key):
    data = body()
    docket().add_link(key, data.get("url"), data.get("title", ""))
    return task(key)


@api.delete("/tasks/<key>/links/<int:index>")
def remove_link(key, index):
    docket().remove_link(key, index)
    return task(key)


def _note(made: bool, shared: int, failed: int) -> str:
    people = f"{shared} {'person' if shared == 1 else 'people'}"
    if made:
        note = (f"Made it and shared it with {people} on this project." if shared
                else "Made it. Nobody else is on this project yet, so it isn't shared.")
    else:
        note = f"Shared with {people}."
    if failed:
        note += f" {failed} couldn't be shared from here; they can ask for access in Drive."
    return note


def _jira_request():
    from . import jira
    data = body()
    raw = data.get("csv")
    if not isinstance(raw, str):
        raise Invalid("Choose the CSV file you exported from Jira.")
    target = data.get("project") or None
    new = data.get("new") if not target else None
    if not target and not isinstance(new, dict):
        raise Invalid("Choose a project to import into, or a team for a new one.")
    return jira.read(raw), target, new, data


@api.post("/import/jira/preview")
def import_jira_preview():
    """What importing this Jira export would make, with nothing written yet."""
    export, target, new, _ = _jira_request()
    return reply(docket().jira_preview(export, target, new))


@api.post("/import/jira")
def import_jira():
    export, target, new, data = _jira_request()
    people = data.get("people") or {}
    if not isinstance(people, dict):
        raise Invalid("People must be a list of Jira names and Docket addresses.")
    done = docket().import_jira(export, target, new, people, data.get("sections") or "epic", bool(data.get("comments", True)))
    return reply(done)


# --- Templates (project_templates.py) ------------------------------------------------------

def _template_request() -> tuple[dict, str | None, dict | None]:
    data = body()
    target = data.get("project") or None
    new = data.get("new") if not target else None
    if not target and not isinstance(new, dict):
        raise Invalid("Choose a project to add these to, or a team for a new one.")
    return data, target, new


@api.get("/templates")
def templates():
    d = docket()
    return reply({"templates": [{"id": t["id"], "name": t["name"], "summary": t["summary"], "category": t["category"],
                                 "dates": t["dates"], "built_in": t["built_in"], "tasks": len(t["tasks"]),
                                 "roles": [r["name"] for r in t["roles"]], "sections": t["sections"],
                                 "can_delete": not t["built_in"] and (d.admin or t.get("saved_by") == d.me)}
                                for t in d.templates()]})


@api.post("/templates/preview")
def template_preview():
    data, target, new = _template_request()
    d = docket()
    names = Names(d)
    out = d.template_preview(str(data.get("template") or ""), data.get("year"), data.get("start"), target, new)
    names.many(out["candidates"])
    return reply(out, names)


@api.post("/templates/start")
def start_template():
    data, target, new = _template_request()
    people = data.get("people") or {}
    skip = data.get("skip") or []
    if not isinstance(people, dict) or not isinstance(skip, list):
        raise Invalid("People must be roles and addresses; skip a list of tasks.")
    done = docket().start_template(str(data.get("template") or ""), data.get("year"), data.get("start"), target, new,
                                   people, [str(x) for x in skip])
    return reply(done, status=201)


@api.post("/projects/<key>/template")
def save_template(key):
    data = body()
    return reply(docket().save_template(key, data.get("name"), data.get("summary", ""), data.get("dates", "school_year")),
                 status=201)


@api.delete("/templates/<template_id>")
def delete_template(template_id):
    docket().delete_template(template_id)
    return reply({"ok": True})


@api.get("/tasks/<key>/drive")
def search_drive(key):
    """Files in the person's own Google Drive to attach to this task: names and links only."""
    d = docket()
    d.need_to_upload(key)  # comment level on the task's project, and room for another file
    google = bridge.calendar()
    if not google or not google.can_search(d.me):
        return reply({"can_search": False, "files": []})
    try:
        found = google.search_files(d.me, request.args.get("q", ""))
    except Invalid:
        raise
    except Exception:
        log.exception("drive: search failed")
        raise Invalid("Google Drive didn't answer. Try again in a minute, or reconnect Google in Settings.")
    return reply({"can_search": True, "files": [{k: f[k] for k in ("id", "name", "mime", "modified", "shared", "owner")}
                                                for f in found]})


@api.post("/tasks/<key>/drive")
def attach_drive_file(key):
    """Attach a file found with the search above. The server looks it up again in the
    person's Drive, so only files they can open are attached, under their real names."""
    d = docket()
    d.need_to_upload(key)
    google = bridge.calendar()
    if not google:
        raise Invalid("Google isn't set up for this app yet. IT can turn it on.")
    try:
        f = google.drive_file(d.me, body().get("file_id"))
    except Invalid:
        raise
    except Exception:
        log.exception("drive: lookup failed")
        raise Invalid("Google Drive didn't answer. Try again in a minute.")
    d.attach_drive_file(key, f)
    return task(key, None if f["shared"] else f"Attached. Only you can open {f['name']} so far: share it in Google Drive so others can.")


@api.post("/tasks/<key>/files")
def make_file(key):
    """A Google Doc, Sheet or Slides for this task, in the person's Drive, shared and attached."""
    d = docket()
    t = d.task(key)
    d.need(t["project"], "edit")
    google = bridge.calendar()
    if not google:
        raise Invalid("Google isn't set up for this app yet. IT can turn it on; see docs/DOCKET.md.")
    kind = body().get("kind", "")
    if kind not in FILE_KINDS:
        raise Invalid("Choose a Doc, Sheet or Slides.")
    name = f"{t['key']} {t['title']}"
    try:
        made = google.create_file(d.me, kind, name, f"Made from {t['key']} in Docket: "
                                  + f"{bridge.base_url()}/t/{t['key']}")
    except Invalid:
        raise
    except Exception:  # Google's error details stay in the log
        log.exception("drive: making a file failed")
        raise Invalid("Google didn't make the file. Try again in a minute, or reconnect Google in Settings.")
    shared, failed = google.share(d.me, made["id"], d.file_sharing(t))
    d.attach_made_file(key, FILE_KINDS[kind][1], name, made["url"], made["id"], shared)
    return task(key, _note(True, shared, len(failed)))


@api.post("/tasks/<key>/upload")
def upload_file(key):
    """A file from the person's computer, put in their Drive (Docket folder), shared with
    the project the way Docs made here are, and attached to the task."""
    d = docket()
    t = d.need_to_upload(key)
    google = bridge.calendar()
    if not google:
        raise Invalid("Google isn't set up for this app yet, so files can't be attached. IT can turn it on.")
    if (request.content_length or 0) > MAX_UPLOAD + 64 * 1024:
        raise Invalid(f"Files can be up to {MAX_UPLOAD // (1024 * 1024)} MB.")
    f = request.files.get("file")
    if f is None or not f.filename:
        raise Invalid("Choose a file.")
    data = f.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        raise Invalid(f"Files can be up to {MAX_UPLOAD // (1024 * 1024)} MB.")
    name = f.filename.replace("/", "_").replace("\\", "_").strip()[:200] or "File"
    try:
        made = google.upload_file(d.me, name, f.mimetype or "application/octet-stream", data,
                                  f"Attached to {t['key']} in Docket: " + f"{bridge.base_url()}/t/{t['key']}")
    except Invalid:
        raise
    except Exception:
        log.exception("drive: upload failed")
        raise Invalid("Google didn't take the file. Try again in a minute, or reconnect Google in Settings.")
    shared, failed = google.share(d.me, made["id"], d.file_sharing(t))
    d.attach_uploaded_file(key, name, made["url"], made["id"], f.mimetype or "", len(data), shared)
    return task(key, f"Attached and shared with {shared} {'person' if shared == 1 else 'people'}."
                + (f" {len(failed)} couldn't be shared from here." if failed else "") if shared or failed else None)


@api.post("/tasks/<key>/links/<int:index>/share")
def share_file(key, index):
    d = docket()
    f = d.made_file(key, index)
    google = bridge.calendar()
    if not google or not google.can_make_files(d.me):
        raise Invalid("Connect your Google account in Settings first.")
    shared, failed = google.share(d.me, f["file_id"], d.file_sharing(f["task"]))
    return task(key, _note(False, shared, len(failed)))


@api.post("/tasks/<key>/watch")
def watch(key):
    docket().watch(key, bool(body().get("on")))
    return task(key)


# --- Goals --------------------------------------------------------------------------------

def out_goal(g: dict, names: Names) -> dict:
    return {"id": g["id"], "title": g["title"], "description": g.get("description", ""), "owner": names(g.get("owner")),
            "due": g.get("due"), "projects": g["projects"], "tasks": g.get("tasks", []), "done": g["done"], "total": g["total"],
            "percent": g["percent"], "can_edit": g["can_edit"],
            "latest": ({"status": g["latest"]["status"], "body": g["latest"]["body"], "at": g["latest"]["at"],
                        "author": names(g["latest"].get("author"))} if g.get("latest") else None),
            "updates": [{"status": u["status"], "body": u["body"], "at": u["at"], "author": names(u.get("author"))}
                        for u in g.get("updates", [])]}


@api.get("/goals")
def goals():
    d = docket()
    names = Names(d)
    return reply({"goals": [out_goal(g, names) for g in d.goals()],
                  "people": names.many(sorted(a for a, p in d.people().items() if not p.get("guest")))}, names)


@api.post("/goals")
def create_goal():
    data = body()
    goal_id = docket().create_goal(data.get("title"), data.get("owner"), data.get("due"), data.get("description", ""))
    return reply({"id": goal_id}, status=201)


@api.get("/goals/<goal_id>")
def goal(goal_id):
    d = docket()
    names = Names(d)
    return reply({"goal": out_goal(d.goal(goal_id), names),
                  "projects": [out_project(p) for p in d.projects() if not p.get("archived")]}, names)


@api.put("/goals/<goal_id>/projects")
def goal_projects(goal_id):
    keys = body().get("projects")
    if not isinstance(keys, list):
        raise Invalid("Expected a list of projects.")
    docket().update_goal(goal_id, keys)
    return goal(goal_id)


@api.post("/goals/<goal_id>/updates")
def goal_update(goal_id):
    data = body()
    docket().add_goal_update(goal_id, data.get("status"), data.get("body"))
    return goal(goal_id)


# --- Workload, people, settings -----------------------------------------------------------

@api.get("/workload")
def workload():
    d = docket()
    names = Names(d)
    data = d.workload()
    people = [{"email": names(r["email"]), "open": r["open"], "overdue": r["overdue"], "done": r["done"],
               "weeks": r["weeks"], "busiest": r.get("busiest", max(r["weeks"]) if r["weeks"] else 0),
               "tasks": [out_task(t, names) for t in r["tasks"]]} for r in data["people"]]
    return reply({"people": people, "weeks": data["weeks"],
                  "projects": [{"key": p["key"], "name": p["name"]} for p in data["projects"]]}, names)


@api.get("/admin/people")
def manage_people():
    d = docket()
    names = Names(d)
    data = d.directory()

    def row(r):
        return {"email": names(r["email"]), "ways": r["ways"], "first_seen": r.get("first_seen"),
                "added": r["added"], "you": r["you"]}
    return reply({"members": [row(r) for r in data["members"]], "waiting": [row(r) for r in data["waiting"]]}, names)


@api.post("/admin/people")
def add_person():
    docket().add_person(body().get("email"))
    return manage_people()


@api.delete("/admin/people/<path:address>")
def remove_person(address):
    docket().remove_person(address)
    return manage_people()


@api.get("/dates")
def date_words():
    """How the server words dates (today, this week...), for the few places the app shows them."""
    d = docket()
    values = request.args.getlist("d")[:200]
    return reply({v: {"short": dates.short(v, d.today), "group": dates.due_group(v, d.today)} for v in values})
