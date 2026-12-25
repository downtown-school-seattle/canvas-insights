"""Filtering and sorting a list of tasks the person can already see, from a page's
query string. Nothing here checks access: tasks come from Docket, already checked."""

from __future__ import annotations

from datetime import date, timedelta

from .model import SORTS, STATUSES, assignees_of

DUE_CHOICES = [("", "Any due date"), ("overdue", "Overdue"), ("week", "Due in 7 days"), ("none", "No due date")]
PRIORITY_ORDER = {"high": 0, "normal": 1, "low": 2}
STATUS_ORDER = {s: i for i, (s, _) in enumerate(STATUSES)}


def read(args) -> dict:
    """The filters in a query string, cleaned to known values."""
    return {
        "who": (args.get("who") or "").strip().lower()[:254],
        "status": args.get("status") if args.get("status") in STATUS_ORDER else "",
        "label": (args.get("label") or "").strip().lower()[:24],
        "due": args.get("due") if args.get("due") in dict(DUE_CHOICES) else "",
        "sort": args.get("sort") if args.get("sort") in dict(SORTS) else "due",
    }


def active(f: dict) -> bool:
    return any(f[k] for k in ("who", "status", "label", "due"))


def apply(tasks: list[dict], f: dict, me: str, today: date) -> list[dict]:
    out = []
    week = (today + timedelta(days=7)).isoformat()
    for t in tasks:
        people = assignees_of(t)
        if f["who"] == "me" and me not in people:
            continue
        if f["who"] == "nobody" and people:
            continue
        if f["who"] not in ("", "me", "nobody") and f["who"] not in people:
            continue
        if f["status"] and t["status"] != f["status"]:
            continue
        if f["label"] and f["label"] not in t.get("labels", []):
            continue
        due = t.get("due")
        if f["due"] == "overdue" and not (due and due < today.isoformat() and t["status"] != "done"):
            continue
        if f["due"] == "week" and not (due and today.isoformat() <= due <= week):
            continue
        if f["due"] == "none" and due:
            continue
        out.append(t)
    return sort(out, f["sort"])


def sort(tasks: list[dict], how: str) -> list[dict]:
    if how == "priority":
        key = lambda t: (PRIORITY_ORDER.get(t.get("priority"), 1), t.get("due") or "9999", t.get("number", 0))  # noqa: E731
    elif how == "status":
        key = lambda t: (STATUS_ORDER.get(t["status"], 0), t.get("due") or "9999", t.get("number", 0))  # noqa: E731
    elif how == "title":
        key = lambda t: t["title"].lower()  # noqa: E731
    elif how in ("updated", "created"):
        return sorted(tasks, key=lambda t: str(t.get(how) or ""), reverse=True)
    else:
        key = lambda t: (t.get("due") or "9999-12-31", PRIORITY_ORDER.get(t.get("priority"), 1), t.get("number", 0))  # noqa: E731
    return sorted(tasks, key=key)
