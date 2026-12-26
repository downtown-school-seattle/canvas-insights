"""Docket's fixed vocabulary and the checks every piece of input goes through."""

from __future__ import annotations

import re
from datetime import date, datetime, timezone
from urllib.parse import urlsplit

STATUSES = [("todo", "To do"), ("doing", "In progress"), ("waiting", "Waiting"), ("done", "Done")]
STATUS_LABEL = dict(STATUSES)
PRIORITIES = [("high", "High"), ("normal", "Normal"), ("low", "Low")]
PRIORITY_LABEL = dict(PRIORITIES)
GOAL_STATUSES = [("on_track", "On track"), ("at_risk", "At risk"), ("off_track", "Off track")]
GOAL_STATUS_LABEL = dict(GOAL_STATUSES)
REPEATS = [("", "Doesn't repeat"), ("weekdays", "Every weekday"), ("weekly", "Every week"),
           ("biweekly", "Every 2 weeks"), ("monthly", "Every month"), ("yearly", "Every year")]
REPEAT_LABEL = dict(REPEATS)
SORTS = [("manual", "Custom order"), ("due", "Due date"), ("priority", "Priority"), ("status", "Status"),
         ("title", "Title"), ("updated", "Recently changed"), ("created", "Newest")]
THEMES = [("system", "Match my device"), ("light", "Light"), ("dark", "Dark")]

# Tasks outside any project are numbered TASK-1, TASK-2, ...; no project may use this code.
OWN_KEY = "TASK"

# What someone can do in a project, weakest first.
LEVELS = ["view", "comment", "edit", "lead"]
LEVEL_LABEL = {"view": "View", "comment": "Comment", "edit": "Edit tasks", "lead": "Lead"}
GUEST_LEVELS = ["view", "comment", "edit"]  # guests are never leads

PROJECT_KEY = re.compile(r"^[A-Z][A-Z0-9]{1,5}$")
TASK_KEY = re.compile(r"^([A-Z][A-Z0-9]{1,5})-([1-9][0-9]{0,6})$")
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")
SLACK_CHANNEL = re.compile(r"^(#[a-z0-9][a-z0-9._-]{0,79}|[CG][A-Z0-9]{6,20})$")

MAX_TITLE = 200
MAX_NAME = 80
MAX_TEXT = 10000
MAX_COMMENT = 5000
MAX_CHECKLIST = 50
MAX_LINKS = 30
MAX_WAITS_ON = 10
MAX_TASK_GOALS = 5
MAX_LABELS = 8
MAX_ASSIGNEES = 10
MAX_SUBTASKS = 100
MAX_TEAM = 300
MAX_SECTIONS = 40
MAX_BULK = 200
MAX_UPLOAD = 25 * 1024 * 1024  # bytes
MAX_DOC = 60000  # characters of a rich-text document, as JSON
MAX_IMPORT_BYTES = 10 * 1024 * 1024  # a Jira export
MAX_IMPORT = 1000  # issues in one import
LABEL = re.compile(r"^[a-z0-9][a-z0-9 &/+._-]{0,23}$")


class Invalid(ValueError):
    """Input that can't be saved. The message is shown to the person."""


class NotFound(LookupError):
    """Doesn't exist, or the person isn't allowed to know it exists."""


class Forbidden(PermissionError):
    """Exists and the person can see it, but can't do this."""


def now() -> datetime:
    return datetime.now(timezone.utc)


def at_least(have: str | None, need: str) -> bool:
    return have is not None and LEVELS.index(have) >= LEVELS.index(need)


def stronger(a: str | None, b: str | None) -> str | None:
    if a is None:
        return b
    if b is None:
        return a
    return a if LEVELS.index(a) >= LEVELS.index(b) else b


def text(value, what: str, limit: int, required: bool = False) -> str:
    value = (value or "").strip()
    if required and not value:
        raise Invalid(f"{what} can't be empty.")
    if len(value) > limit:
        raise Invalid(f"{what} must be under {limit} characters.")
    return value


def one_of(value, choices, what: str) -> str:
    keys = [k for k, _ in choices] if choices and isinstance(choices[0], tuple) else list(choices)
    if value not in keys:
        raise Invalid(f"{what} must be one of: {', '.join(keys)}.")
    return value


def email(value, what: str = "Email") -> str:
    value = (value or "").strip().lower()
    if not EMAIL.match(value) or len(value) > 254:
        raise Invalid(f"{what} must be an email address.")
    return value


def optional_email(value, what: str = "Email") -> str | None:
    return email(value, what) if (value or "").strip() else None


def iso_date(value, what: str = "Date") -> str | None:
    """A YYYY-MM-DD string (what date inputs send), or None for blank."""
    value = (value or "").strip()
    if not value:
        return None
    try:
        d = date.fromisoformat(value)
    except ValueError:
        raise Invalid(f"{what} must be a date.") from None
    if not 2000 <= d.year <= 2100:
        raise Invalid(f"{what} must be between 2000 and 2100.")
    return d.isoformat()


def project_key(value) -> str:
    value = (value or "").strip().upper()
    if not PROJECT_KEY.match(value):
        raise Invalid("A project's short code is 2 to 6 letters or digits, starting with a letter, like SYS.")
    if value == OWN_KEY:
        raise Invalid(f"{OWN_KEY} is kept for tasks outside projects. Choose another short code.")
    return value


def labels(value) -> list[str]:
    """Labels from a comma-separated string or a list: short, lowercase, no duplicates."""
    if isinstance(value, str):
        value = value.split(",")
    found: list[str] = []
    for item in value or []:
        item = " ".join(str(item).strip().lower().split())
        if not item:
            continue
        if not LABEL.match(item):
            raise Invalid(f'"{item}" can\'t be a label: use up to 24 letters, digits or spaces.')
        if item not in found:
            found.append(item)
    if len(found) > MAX_LABELS:
        raise Invalid(f"A task can have up to {MAX_LABELS} labels.")
    return found


def link_url(value) -> str:
    """Only plain web links: no javascript:, data: or other schemes."""
    value = (value or "").strip()
    parts = urlsplit(value)
    if parts.scheme not in ("https", "http") or not parts.netloc or len(value) > 2000:
        raise Invalid("Links must be web addresses starting with https://.")
    return value


def link_kind(url: str) -> tuple[str, str]:
    """(short label, description) for a link, recognising Google files by their address."""
    parts = urlsplit(url)
    host, path = parts.netloc.lower(), parts.path
    if host == "docs.google.com":
        for prefix, kind in (("/document/", ("DOC", "Google Doc")), ("/spreadsheets/", ("SHEET", "Google Sheet")),
                             ("/presentation/", ("SLIDES", "Google Slides")), ("/forms/", ("FORM", "Google Form"))):
            if path.startswith(prefix):
                return kind
    if host == "drive.google.com":
        return ("FOLDER", "Google Drive folder") if "/folders/" in path else ("FILE", "Google Drive file")
    return ("WEB", host.removeprefix("www."))


def slack_channel(value) -> str | None:
    value = (value or "").strip()
    if not value:
        return None
    if not value.startswith("#") and not value[:1] in ("C", "G"):
        value = "#" + value
    if not SLACK_CHANNEL.match(value):
        raise Invalid("Slack channel should look like #it-team.")
    return value


def name_from_email(address: str) -> str:
    """maya.chen@school.org -> Maya Chen, for people who haven't set a name."""
    local = address.split("@", 1)[0]
    parts = [p for p in re.split(r"[._+-]+", local) if p]
    return " ".join(p.capitalize() for p in parts) or address


def initials(name: str) -> str:
    parts = [p for p in name.split() if p[:1].isalnum()]
    if not parts:
        return "?"
    return (parts[0][0] + (parts[-1][0] if len(parts) > 1 else "")).upper()


def color_index(address: str, count: int = 8) -> int:
    return sum(address.encode()) % count


def assignees_of(task: dict) -> list[str]:
    """Everyone a task is assigned to. Tasks saved before multiple assignees have only
    the single "assignee" field; newer ones keep both (assignee = the first)."""
    if task.get("assignees") is not None:
        return list(task["assignees"])
    return [task["assignee"]] if task.get("assignee") else []


# --- Rich text -------------------------------------------------------------------------------
#
# Descriptions and comments can have formatting. They arrive as a document tree (the
# shape the editor in web/ uses), never as HTML, and only the pieces below are kept:
# anything else, any unknown attribute, and any link that isn't a plain web or mail
# address is refused or dropped. Each document also keeps a plain-text copy, used for
# search, email, Slack and anything that can't show formatting.

_BLOCKS = {"paragraph", "heading", "bulletList", "orderedList", "listItem", "taskList", "taskItem", "blockquote",
           "codeBlock", "horizontalRule", "hardBreak", "text", "mention"}
_MARKS = {"bold", "italic", "strike", "code", "underline", "link"}


def _safe_href(href) -> str | None:
    href = str(href or "").strip()
    parts = urlsplit(href)
    if parts.scheme in ("https", "http") and parts.netloc and len(href) <= 2000:
        return href
    if parts.scheme == "mailto" and EMAIL.match(parts.path or "") and len(href) <= 300:
        return href
    return None


def _node(n, depth: int) -> dict | None:
    if not isinstance(n, dict) or depth > 12:
        raise Invalid("That text has formatting Docket can't keep.")
    kind = n.get("type")
    if kind not in _BLOCKS:
        raise Invalid("That text has formatting Docket can't keep.")
    out: dict = {"type": kind}
    attrs = n.get("attrs") or {}
    if kind == "text":
        value = n.get("text")
        if not isinstance(value, str) or not value:
            return None
        out["text"] = value
        marks = []
        for m in n.get("marks") or []:
            mk = m.get("type") if isinstance(m, dict) else None
            if mk not in _MARKS:
                continue
            if mk == "link":
                href = _safe_href((m.get("attrs") or {}).get("href"))
                if href:
                    marks.append({"type": "link", "attrs": {"href": href}})
            else:
                marks.append({"type": mk})
        if marks:
            out["marks"] = marks
        return out
    if kind == "heading":
        level = attrs.get("level")
        out["attrs"] = {"level": level if level in (1, 2, 3) else 2}
    elif kind == "orderedList":
        start = attrs.get("start")
        if isinstance(start, int) and 1 < start < 10000:
            out["attrs"] = {"start": start}
    elif kind == "taskItem":
        out["attrs"] = {"checked": bool(attrs.get("checked"))}
    elif kind == "mention":
        who = str(attrs.get("id") or "").strip().lower()
        if not EMAIL.match(who):
            return None
        out["attrs"] = {"id": who, "label": str(attrs.get("label") or name_from_email(who))[:80]}
        return out
    kids = [k for k in (_node(c, depth + 1) for c in n.get("content") or []) if k]
    if kids:
        out["content"] = kids
    return out


def rich_doc(value) -> dict | None:
    """A checked copy of a rich-text document, or None for an empty one."""
    if value in (None, "", {}):
        return None
    if not isinstance(value, dict) or value.get("type") != "doc":
        raise Invalid("That text has formatting Docket can't keep.")
    import json
    if len(json.dumps(value)) > MAX_DOC:
        raise Invalid("That text is too long.")
    kids = [k for k in (_node(c, 1) for c in value.get("content") or []) if k]
    doc = {"type": "doc", "content": kids or [{"type": "paragraph"}]}
    return doc if doc_text(doc) else None


def doc_text(doc: dict | None) -> str:
    """The plain words of a document: paragraphs on their own lines, lists with dashes."""
    if not doc:
        return ""
    lines: list[str] = []

    def inline(n) -> str:
        if n["type"] == "text":
            return n["text"]
        if n["type"] == "mention":
            return "@" + n["attrs"]["label"]
        if n["type"] == "hardBreak":
            return "\n"
        return "".join(inline(c) for c in n.get("content", []))

    def block(n, prefix: str = "") -> None:
        kind = n["type"]
        if kind in ("bulletList", "orderedList", "taskList"):
            for i, item in enumerate(n.get("content", []), (n.get("attrs") or {}).get("start", 1)):
                mark = f"{i}. " if kind == "orderedList" else ("[x] " if (item.get("attrs") or {}).get("checked") else "[ ] ") if kind == "taskList" else "- "
                for j, c in enumerate(item.get("content", [])):
                    block(c, prefix + (mark if j == 0 else "   "))
        elif kind in ("blockquote", "listItem", "taskItem"):
            for c in n.get("content", []):
                block(c, prefix + ("> " if kind == "blockquote" else ""))
        elif kind == "horizontalRule":
            lines.append(prefix + "---")
        else:
            lines.append(prefix + inline(n))

    for n in doc.get("content", []):
        block(n)
    return "\n".join(lines).strip()


def doc_mentions(doc: dict | None) -> list[str]:
    found: list[str] = []

    def walk(n) -> None:
        if n.get("type") == "mention" and n["attrs"]["id"] not in found:
            found.append(n["attrs"]["id"])
        for c in n.get("content", []):
            walk(c)

    if doc:
        walk(doc)
    return found


def text_doc(value: str) -> dict | None:
    """A plain-text description as a document: one paragraph per line."""
    lines = (value or "").split("\n")
    if not (value or "").strip():
        return None
    return {"type": "doc", "content": [{"type": "paragraph", "content": [{"type": "text", "text": ln}]} if ln
                                       else {"type": "paragraph"} for ln in lines]}
