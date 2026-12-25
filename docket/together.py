"""What Insights asks of Docket directly: handing over someone's tasks
(insights/handover.py) and their due dates for a calendar link
(insights/feed.py). The pages' own calls are in links.py.

Handing over is done as the signed-in person, by Docket's own rules: they can
move only tasks they could change in Docket themselves. Someone's private
tasks, and tasks in projects the person doing this can't change, are only
counted, so handing over never becomes a way to read them.
"""

from __future__ import annotations

import logging
from contextlib import nullcontext

from flask import current_app

from insights.store import StoreError

from . import bridge
from .docket import Docket
from .model import Forbidden, Invalid, NotFound, assignees_of
from .school import User

log = logging.getLogger(__name__)
GROUP = "docket"


def _docket() -> Docket | None:
    """Docket for the signed-in person, or None if they don't have it."""
    if bridge.refusal():
        return None
    try:
        d = bridge.docket()
    except Forbidden:
        return None
    return d if d.can_use() else None


def address_of(d: Docket, canvas_id: int) -> str:
    """A colleague's address in Docket: the one tied to their Canvas account, or
    else the email Insights knows for them ("" when there's none)."""
    known = [a for a, p in d.people().items() if p.get("canvas_id") == str(canvas_id)]
    person = current_app.extensions["request_store"].get("people", str(canvas_id)) or {}
    address = "" if person.get("student") else str(person.get("email") or "").strip().lower()
    if address in known or not known:
        return address
    return known[0]


# --- Handing over ------------------------------------------------------------------------------


def their_tasks(pid: int) -> tuple[list[dict], str]:
    """A person's open tasks that this person can move, and a sentence about any they can't."""
    try:
        d = _docket()
        address = address_of(d, pid) if d else ""
        if not address:
            return [], ""
        mine, others = d.movable(address)
    except StoreError as e:
        log.warning("docket: handover: %s", e)
        return [], "Docket couldn't be read just now, so its tasks aren't listed. Try again in a minute."
    note = ""
    if others:
        note = (f"They also have {others} open Docket task{'s' if others != 1 else ''} you can't move: private ones, or in "
                "projects you can't change. They, or someone on those projects, can pass them on in Docket.")
    return [{"key": t["key"], "title": t["title"], "due": t.get("due") or "",
             "project": "" if t["project"].get("own") else t["project"]["name"]} for t in mine], note


def bulk():
    """Moving several tasks tells whoever gets them once, not once a task."""
    try:
        d = _docket()
    except StoreError:   # Docket being down never stops the rest of a handover
        d = None
    return d.in_bulk() if d else nullcontext()


def move(task_key: str, old_id: int, new_id: int) -> dict:
    """Give one person's task to another. Returns what undo needs."""
    d = _docket()
    if not d:
        raise LookupError("Open Insights from Canvas again to move Docket tasks.")
    old, new = address_of(d, old_id), address_of(d, new_id)
    if not new:
        raise LookupError("Insights has no email address for the new person, so their Docket tasks can't be moved.")
    before = assignees_of(d.task(task_key))
    if old not in before:
        raise LookupError(f"{task_key} isn't theirs any more.")
    after = list(dict.fromkeys(new if a == old else a for a in before))
    try:
        d.update_task(task_key, {"assignees": after})
    except Invalid:
        raise LookupError(f"{task_key}: the new person isn't on its project in Docket yet. Add them there first.") from None
    return {"docket": task_key, "before": before, "after": after}


def put_back(entry: dict) -> str:
    """Undo one move. Returns why it couldn't be ("" when it was)."""
    d, key = _docket(), entry["docket"]
    if not d:
        return f"Docket {key} wasn't put back: open Insights from Canvas again"
    try:
        if assignees_of(d.task(key)) != entry["after"]:
            return f"Changed since, so left as it is now: Docket {key}"
        d.update_task(key, {"assignees": entry["before"]})
    except (NotFound, Forbidden, Invalid):
        return f"Docket {key} couldn't be put back"
    return ""


def send_email() -> None:
    bridge.send_queued_email()


# --- Calendar links -------------------------------------------------------------------------------


def due_dates(canvas_id: str, email: str) -> list[dict]:
    """One person's open tasks with due dates, for their calendar link. Nobody is
    signed in when a calendar app asks, so this answers as that person, never as an admin."""
    if not (bridge.on() and bridge.ready()):
        return []
    known = [p["id"] for p in bridge.store().find("people", ("canvas_id", "==", str(canvas_id)))]
    who = email if email in known else known[0] if len(known) == 1 else ""
    if not who:
        return []
    d = Docket(bridge.store(), User(who, frozenset({"staff"})), bridge.groups(), domains=bridge.domains(who))
    if not d.can_use():
        return []
    return [{"key": t["key"], "title": t["title"], "due": t["due"], "url": bridge.canvas_link(f"/docket/t/{t['key']}"),
             "project": "" if t["project"].get("own") else t["project"]["name"]}
            for t in d.my_tasks("assigned") if t.get("due") and t["status"] != "done"]
