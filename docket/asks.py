"""Requests to a team, and approvals.

**Requests.** A team's leads add request forms (say "Tech help", "Facilities"
or "Purchase request"), each sending to one of the team's projects. Anyone on
Docket's staff can fill one in from Requests, whether or not they can open
that project: the request becomes a task there, for the team to pick up, and
the person who asked follows it from their Requests page (its status, who has
it and its date). They see no more of the project than that.

**Approvals.** Someone who can change a task can ask one person to approve it
(a field trip, a purchase, a policy). The approver sees the task's title,
description, project and dates on their Requests page, even without access to
the project, because the person asking chose to show them, and approves it or
sends it back with a note. While it waits, the task can't be marked done. A
request form can name an approver, so every request from it starts by asking
them. Approvers see nothing else of the project.

Notices about requests and approvals reach people in their inbox even when
they can't open the task's project; each says only what changed and links to
Requests.
"""

from __future__ import annotations

import secrets

from .model import STATUS_LABEL as STATUS_WORDS, MAX_NAME, MAX_TEXT, MAX_TITLE, Forbidden, Invalid, NotFound, iso_date, now, optional_email, text

MAX_FORMS = 12
MAX_NOTE = 1000
STATES = ("waiting", "approved", "sent_back")
KINDS = ("request", "approval")   # notices shown whether or not the project can be opened


def _staff(d) -> None:
    if d.guest or not d.can_use():
        raise Forbidden("Requests and approvals are for the school's staff.")


def _raw_task(d, key: str) -> dict:
    found = d.store.find("tasks", ("key", "==", (key or "").upper()))
    if not found:
        raise NotFound("No such task.")
    return found[0]


def _project_named(d, key: str) -> dict:
    for p in d._all_projects().values():
        if p["key"] == (key or "").upper():
            return p
    raise Invalid("Choose one of the team's projects.")


def _tell(d, to: str, message: str, task: dict, kind: str) -> None:
    if to and to != d.me:
        d.store.add("notifications", {"to": to, "text": message, "task_key": task["key"], "title": task["title"],
                                      "at": now(), "read": False, "kind": kind})


# --- Forms ---------------------------------------------------------------------------------------


def team_forms(d, team: dict) -> list[dict]:
    return list(team.get("forms") or [])


def set_forms(d, team_id: str, forms) -> list[dict]:
    """A team's request forms, set by its leads or an admin."""
    from .school import audit

    team = d.team(team_id)
    if not d.can_manage_team(team):
        raise Forbidden("Only the team's leads can change its request forms.")
    if not isinstance(forms, list) or len(forms) > MAX_FORMS:
        raise Invalid(f"Up to {MAX_FORMS} request forms.")
    before = {f["id"]: f for f in team_forms(d, team)}
    out = []
    for f in forms:
        if not isinstance(f, dict):
            raise Invalid("Each form needs a name and a project.")
        p = _project_named(d, str(f.get("project") or ""))
        if p.get("team_id") != team_id or p.get("archived"):
            raise Invalid("A form sends to one of this team's projects.")
        approver = optional_email(f.get("approver") or None, "Approver")
        if approver and not d.is_school_account(approver):
            raise Invalid("The approver needs a school account.")
        fid = str(f.get("id") or "")
        out.append({"id": fid if fid in before else secrets.token_hex(6), "name": text(f.get("name"), "Form name", MAX_NAME, required=True),
                    "intro": text(f.get("intro") or "", "What to say", 600), "project": p["key"], "approver": approver or None})
    d.store.update("teams", team_id, {"forms": out})
    audit(d.me, "changed request forms", team_id, forms=len(out))
    d._teams = None
    return out


def forms(d) -> list[dict]:
    """Every team's forms, for anyone on Docket's staff."""
    _staff(d)
    out = []
    for team in sorted(d._all_teams().values(), key=lambda t: t["name"].lower()):
        for f in team_forms(d, team):
            out.append({"team": team["id"], "team_name": team["name"], "id": f["id"], "name": f["name"],
                        "intro": f.get("intro", ""), "approval": bool(f.get("approver"))})
    return out


def _requests_section(d, p: dict) -> str | None:
    """The project's "Requests" section, so the team sees what's come in together; made at the top if the
    project uses sections.
    (Made for the form, which the team's lead set up, so the person asking needn't be able to change the project.)"""
    from .model import MAX_SECTIONS

    found = d.sections(p)
    have = next((s for s in found if s["name"].strip().lower() in ("requests", "request", "incoming requests")), None)
    if have:
        return have["id"]
    if not found or len(found) >= MAX_SECTIONS:
        return None  # a project without sections stays that way
    made = {"id": secrets.token_hex(5), "name": "Requests"}
    d.store.update("projects", p["id"], {"sections": [made, *found]})
    d._projects = None
    return made["id"]


def submit(d, team_id: str, form_id: str, title, details, needed_by) -> dict:
    """Fill in a form: a new task in the form's project, without needing access to it."""
    _staff(d)
    team = d._all_teams().get(team_id)
    form = next((f for f in team_forms(d, team or {}) if f["id"] == form_id), None)
    if not team or not form:
        raise NotFound("That request form isn't there any more.")
    p = _project_named(d, form["project"])
    if p.get("archived"):
        raise Invalid("That form's project is archived. Ask the team.")
    who = d.full_name(d.me)
    body = text(details or "", "Details", MAX_TEXT - 200)
    fields = {"title": text(title, "What you need", MAX_TITLE, required=True),
              "description": (body + "\n\n" if body else "") + f"Asked for by {who} ({d.me}) with {form['name']}.",
              "description_doc": None, "section_id": _requests_section(d, p), "status": "todo", "priority": "normal",
              "assignees": [], "start": None, "due": iso_date(needed_by, "Needed by"), "labels": ["request"],
              "repeat": "", "checklist": [], "links": [], "requested_by": d.me, "request_form": form["name"],
              "request_team": team_id}
    task = d._insert_task(p, fields)
    leads = set(team.get("leads") or [])
    d.store.update("tasks", task["id"], {"watchers": sorted(leads | {a for a in task.get("watchers", []) if a != d.me})})
    for lead in leads:
        _tell(d, lead, f"{who} asked {team['name']}: {task['title']}", task, "request")
    if form.get("approver"):
        _ask(d, task, form["approver"], f"From the {form['name']} form.", asked_by=d.me)
    return summary(d, _raw_task(d, task["key"]))


# --- Approvals -------------------------------------------------------------------------------------


def _ask(d, task: dict, to: str, note: str, asked_by: str) -> None:
    from .school import audit

    d.store.update("tasks", task["id"], {"approver": to, "approval": {
        "to": to, "asked_by": asked_by, "asked_at": now(), "note": note, "state": "waiting", "decided_at": None, "reply": ""}})
    d._history(task, f"asked {d.full_name(to)} to approve this")
    audit(d.me, "asked for approval", task["key"], to=to)
    _tell(d, to, f"{d.full_name(asked_by)} asked you to approve {task['key']}: {task['title']}", task, "approval")


def ask_approval(d, task_key: str, to, note="") -> dict:
    """Ask one person to approve a task; with no one, take the ask back."""
    task = d.task(task_key)
    d.need(task["project"], "edit")
    if task["project"].get("own"):
        raise Invalid("Move it into a project first: approvals are for project tasks.")
    if task.get("status") == "done":
        raise Invalid("It's already done.")
    to = optional_email(to or None, "Approver")
    if not to:
        if (task.get("approval") or {}).get("state") == "waiting":
            d.store.update("tasks", task["id"], {"approver": None, "approval": None})
            d._history(task, "took back the ask for approval")
        return d.task(task_key)
    if to == d.me:
        raise Invalid("Ask someone else to approve it.")
    if not d.is_school_account(to):
        raise Invalid("The approver needs a school account.")
    _ask(d, task, to, text(note or "", "Note", MAX_NOTE), asked_by=d.me)
    return d.task(task_key)


def decide(d, task_key: str, approve: bool, reply="") -> dict:
    """The approver's answer."""
    from .school import audit

    _staff(d)
    task = _raw_task(d, task_key)
    a = task.get("approval") or {}
    if task.get("approver") != d.me or a.get("state") != "waiting":
        raise NotFound("That isn't waiting for your approval.")
    reply = text(reply or "", "Note", MAX_NOTE)
    if not approve and not reply:
        raise Invalid("Say what needs to change, so they know.")
    state = "approved" if approve else "sent_back"
    d.store.update("tasks", task["id"], {"approval": {**a, "state": state, "decided_at": now(), "reply": reply}})
    d._history(task, "approved this" if approve else "sent this back" + (f": {reply}" if reply else ""))
    audit(d.me, "approved" if approve else "sent back", task["key"])
    word = "approved" if approve else "sent back"
    for person in {a.get("asked_by"), task.get("requested_by"), *(task.get("assignees") or [])}:
        if person:
            _tell(d, person, f"{d.full_name(d.me)} {word} {task['key']}: {task['title']}", task, "approval")
    return approval_row(d, _raw_task(d, task_key))


def waiting_on_me(d) -> int:
    """How many tasks are waiting for this person's approval (for the menu and Home)."""
    if d.guest:
        return 0
    return sum(1 for t in d.store.find("tasks", ("approver", "==", d.me)) if (t.get("approval") or {}).get("state") == "waiting")


def can_finish(task: dict) -> str | None:
    """Why a task can't be marked done yet, if it can't."""
    a = task.get("approval") or {}
    if a.get("state") == "waiting":
        return "It's waiting for approval. When it's approved it can be marked done."
    return None


# --- What people see -------------------------------------------------------------------------------


def _project_name(d, task: dict) -> str:
    return (d._all_projects().get(task.get("project_id")) or {}).get("name", "")


def summary(d, task: dict) -> dict:
    """A request, for the person who asked: no more of the project than this."""
    a = task.get("approval") or {}
    return {"key": task["key"], "title": task["title"], "form": task.get("request_form", ""),
            "team": (d._all_teams().get(task.get("request_team")) or {}).get("name", ""),
            "status": task.get("status"), "status_label": STATUS_WORDS.get(task.get("status"), task.get("status")),
            "people": [d.full_name(x) for x in task.get("assignees") or []], "due": task.get("due"),
            "asked": task.get("created"), "done_at": task.get("done_at"),
            "approval": {"state": a.get("state"), "by": d.full_name(a["to"]), "reply": a.get("reply", "")} if a else None}


def approval_row(d, task: dict) -> dict:
    """A task waiting on (or decided by) this approver: what the asker chose to show."""
    a = task.get("approval") or {}
    return {"key": task["key"], "title": task["title"], "description": (task.get("description") or "")[:3000],
            "project": _project_name(d, task), "due": task.get("due"), "start": task.get("start"),
            "asked_by": d.full_name(a.get("asked_by")), "asked_at": a.get("asked_at"), "note": a.get("note", ""),
            "state": a.get("state"), "decided_at": a.get("decided_at"), "reply": a.get("reply", ""),
            "requested_by": d.full_name(task["requested_by"]) if task.get("requested_by") else ""}


def page(d) -> dict:
    _staff(d)
    mine = sorted(d.store.find("tasks", ("requested_by", "==", d.me)), key=lambda t: t.get("created") or "", reverse=True)
    for_me = d.store.find("tasks", ("approver", "==", d.me))
    waiting = [t for t in for_me if (t.get("approval") or {}).get("state") == "waiting"]
    decided = sorted((t for t in for_me if (t.get("approval") or {}).get("state") in ("approved", "sent_back")),
                     key=lambda t: t["approval"].get("decided_at") or "", reverse=True)[:20]
    return {"forms": forms(d), "mine": [summary(d, t) for t in mine[:50]],
            "to_approve": [approval_row(d, t) for t in sorted(waiting, key=lambda t: t["approval"]["asked_at"])],
            "decided": [approval_row(d, t) for t in decided]}


def tell_requester(d, before: dict, after: dict) -> None:
    """The person who asked hears when their request moves along."""
    who = after.get("requested_by")
    if who and who != d.me and before.get("status") != after.get("status"):
        _tell(d, who, f"Your request “{after['title']}” is now {STATUS_WORDS.get(after['status'], after['status']).lower()}",
              after, "request")
