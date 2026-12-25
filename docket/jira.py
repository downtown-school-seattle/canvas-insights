"""Reading a Jira export (Issues → Export → "Export Excel CSV (all fields)") into plain
issues Docket can import. Nothing here touches the database: docket.py does the
importing, with the usual checks.

Jira's CSV repeats a column for each value (several "Labels", "Comment" and
"Attachment" columns), writes dates in the exporting person's format, and keeps
descriptions in Jira's own markup. This turns all of that into simple values, and
the markup into the same safe document tree Docket's editor uses.
"""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone

from .model import MAX_COMMENT, MAX_IMPORT, MAX_IMPORT_BYTES, MAX_LINKS, MAX_TEXT, MAX_TITLE, Invalid, rich_doc, text_doc

DATE_FORMATS = ["%d/%b/%y %I:%M %p", "%d/%b/%Y %I:%M %p", "%d/%b/%y %H:%M", "%d/%b/%y", "%d/%b/%Y",
                "%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d",
                "%m/%d/%Y %I:%M %p", "%m/%d/%Y %H:%M", "%m/%d/%Y", "%d.%m.%Y %H:%M", "%d.%m.%Y",
                "%b %d, %Y %I:%M %p", "%b %d, %Y"]


@dataclass
class Issue:
    key: str
    id: str
    title: str
    kind: str = ""
    status: str = ""
    category: str = ""
    priority: str = ""
    assignee: str = ""
    created: datetime | None = None
    resolved: datetime | None = None
    due: str | None = None
    start: str | None = None
    labels: list[str] = field(default_factory=list)
    description: str = ""
    parent: str = ""
    epic: str = ""
    sprint: str = ""
    comments: list[tuple[datetime | None, str]] = field(default_factory=list)
    attachments: list[tuple[str, str]] = field(default_factory=list)

    @property
    def is_epic(self) -> bool:
        return self.kind.lower() == "epic"


@dataclass
class Export:
    issues: list[Issue]
    project_key: str = ""
    project_name: str = ""
    bad_dates: int = 0


def read(raw: str) -> Export:
    """Every issue in a Jira CSV export. Raises Invalid if it isn't one."""
    raw = (raw or "").lstrip("\ufeff")
    if not raw.strip():
        raise Invalid("That file is empty.")
    csv.field_size_limit(MAX_IMPORT_BYTES)  # a long description is one big field
    try:
        rows = list(csv.reader(io.StringIO(raw)))
    except csv.Error:
        raise Invalid("That file isn't a CSV file Docket can read.") from None
    if not rows:
        raise Invalid("That file is empty.")
    header = [h.strip() for h in rows[0]]
    if "Summary" not in header or not ({"Issue key", "Issue id"} & set(header)):
        raise Invalid("That doesn't look like a Jira export: it needs Summary and Issue key columns. "
                      "In Jira, use Export → Export Excel CSV (all fields).")
    body = [r for r in rows[1:] if any(c.strip() for c in r)]
    if len(body) > MAX_IMPORT:
        raise Invalid(f"Docket imports up to {MAX_IMPORT} issues at a time, and this export has {len(body)}. "
                      "Filter the issues in Jira (for example by status or date) and export them in parts.")
    export = Export([])
    for row in body:
        cols: dict[str, list[str]] = {}
        for name, value in zip(header, row):
            value = value.strip()
            if value:
                cols.setdefault(name, []).append(value)

        def one(*names: str) -> str:
            for n in names:
                if cols.get(n):
                    return cols[n][0]
            return ""

        title = " ".join(one("Summary").split())[:MAX_TITLE]
        if not title:
            continue
        key = one("Issue key")
        export.project_key = export.project_key or one("Project key") or key.rsplit("-", 1)[0]
        export.project_name = export.project_name or one("Project name")
        when = {}
        for name, columns in (("created", ("Created",)), ("resolved", ("Resolved",)),
                              ("due", ("Due date", "Due Date")),
                              ("start", ("Start date", "Custom field (Start date)", "Custom field (Start Date)"))):
            value = one(*columns)
            when[name] = parse_date(value) if value else None
            if value and when[name] is None:
                export.bad_dates += 1
        issue = Issue(
            key=key, id=one("Issue id"), title=title, kind=one("Issue Type"), status=one("Status"),
            category=one("Status Category"), priority=one("Priority"), assignee=one("Assignee"),
            created=when["created"], resolved=when["resolved"],
            due=_day(when["due"]), start=_day(when["start"]),
            labels=[lb for v in cols.get("Labels", []) for lb in v.split()],
            description=one("Description")[: MAX_TEXT * 3],
            parent=one("Parent id", "Parent", "Parent key"),
            epic=one("Custom field (Epic Link)", "Epic Link"),
            sprint=(cols.get("Sprint") or [""])[-1],
        )
        for c in cols.get("Comment", [])[:50]:
            parts = c.split(";", 2)
            if len(parts) == 3 and parse_date(parts[0]):
                issue.comments.append((parse_date(parts[0]), parts[2]))
            else:
                issue.comments.append((None, c))
        for a in cols.get("Attachment", [])[:MAX_LINKS]:
            parts = a.split(";")
            if len(parts) >= 4 and parts[-1].startswith(("https://", "http://")):
                issue.attachments.append((parts[-2][:MAX_TITLE] or "Attachment", parts[-1]))
        export.issues.append(issue)
    if not export.issues:
        raise Invalid("That export has no issues in it.")
    return export


def parse_date(value: str) -> datetime | None:
    value = " ".join(value.split())
    for fmt in DATE_FORMATS:
        try:
            d = datetime.strptime(value, fmt)
        except ValueError:
            continue
        return d.replace(tzinfo=timezone.utc) if 2000 <= d.year <= 2100 else None
    try:  # ISO with a zone, as some exports and the API write them
        d = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)) if 2000 <= d.year <= 2100 else None


def _day(d: datetime | None) -> str | None:
    return d.date().isoformat() if d else None


# --- Matching Jira's words to Docket's ------------------------------------------------------

def status_of(issue: Issue) -> str:
    """Docket's status for a Jira one, by Jira's status category when the export has it."""
    category, name = issue.category.lower(), issue.status.lower()
    if category == "done" or name in ("done", "closed", "resolved", "complete", "completed", "cancelled", "canceled",
                                      "won't do", "wont do", "released"):
        return "done"
    if any(w in name for w in ("block", "wait", "hold", "pending", "paused")):
        return "waiting"
    if category == "in progress" or any(w in name for w in ("progress", "review", "doing", "testing", "qa", "develop")):
        return "doing"
    return "todo"


def priority_of(issue: Issue) -> str:
    name = issue.priority.lower()
    if name in ("highest", "high", "blocker", "critical", "urgent", "major", "p1", "p0"):
        return "high"
    if name in ("low", "lowest", "minor", "trivial", "p4", "p5"):
        return "low"
    return "normal"


def label_of(value: str) -> str | None:
    """A Jira label as a Docket label, or None if it can't be one."""
    value = re.sub(r"[^a-z0-9 &/+._-]", "-", value.strip().lower()).strip("-")[:24]
    return value if value and value[0].isalnum() else None


# --- Jira's markup, as a document tree -------------------------------------------------------

INLINE = re.compile(
    r"\[(?P<ltext>[^\]|]+)\|(?P<lurl>https?://[^\]\s]+)\]"   # [text|https://...]
    r"|\[(?P<burl>https?://[^\]\s]+)\]"                      # [https://...]
    r"|\[~(?P<user>[^\]]+)\]"                                # [~accountid:...] a mention
    r"|\{\{(?P<code>[^}]+)\}\}"                              # {{monospace}}
    r"|(?<![\w*])\*(?P<bold>[^*\n]+)\*(?![\w*])"             # *bold*
    r"|(?<![\w_])_(?P<ital>[^_\n]+)_(?![\w_])"               # _italic_
    r"|(?P<url>https?://[^\s\]|]+)"                          # a bare address
)


def _inline(line: str) -> list[dict]:
    out: list[dict] = []

    def add(text: str, marks: list[dict] | None = None):
        if text:
            node = {"type": "text", "text": text}
            if marks:
                node["marks"] = marks
            out.append(node)

    at = 0
    for m in INLINE.finditer(line):
        add(line[at:m.start()])
        at = m.end()
        if m.group("ltext"):
            add(m.group("ltext"), [{"type": "link", "attrs": {"href": m.group("lurl")}}])
        elif m.group("burl") or m.group("url"):
            u = m.group("burl") or m.group("url")
            add(u, [{"type": "link", "attrs": {"href": u}}])
        elif m.group("user"):
            add("@someone in Jira")
        elif m.group("code"):
            add(m.group("code"), [{"type": "code"}])
        elif m.group("bold"):
            add(m.group("bold"), [{"type": "bold"}])
        elif m.group("ital"):
            add(m.group("ital"), [{"type": "italic"}])
    add(line[at:])
    return out


def _para(line: str) -> dict:
    content = _inline(line)
    return {"type": "paragraph", **({"content": content} if content else {})}


def markup_doc(value: str) -> dict | None:
    """Jira markup as a checked document tree (headings, lists, quotes, code, links,
    bold and italic); plain text if anything about it doesn't fit."""
    value = (value or "").replace("\r\n", "\n").strip()
    if not value:
        return None
    try:
        return rich_doc(_blocks(value))
    except Invalid:
        return text_doc(value[:MAX_TEXT])


def _blocks(value: str) -> dict:
    blocks: list[dict] = []
    lines = value.split("\n")
    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        fence = re.match(r"^\{(code|noformat)(:[^}]*)?\}(.*)$", stripped)
        if fence:
            body, rest = [], fence.group(3)
            if rest.endswith("{" + fence.group(1) + "}"):
                body, i = [rest[: -len(fence.group(1)) - 2]], i + 1
            else:
                if rest:
                    body.append(rest)
                i += 1
                while i < len(lines) and not lines[i].strip().startswith("{" + fence.group(1) + "}"):
                    body.append(lines[i])
                    i += 1
                i += 1
            code = "\n".join(body).strip("\n")
            blocks.append({"type": "codeBlock", **({"content": [{"type": "text", "text": code}]} if code else {})})
            continue
        if not stripped:
            i += 1
            continue
        heading = re.match(r"^h([1-6])\.\s+(.*)$", stripped)
        if heading:
            blocks.append({"type": "heading", "attrs": {"level": min(int(heading.group(1)), 3)},
                           "content": _inline(heading.group(2)) or [{"type": "text", "text": " "}]})
            i += 1
            continue
        if stripped == "----":
            blocks.append({"type": "horizontalRule"})
            i += 1
            continue
        if stripped.startswith("bq. "):
            blocks.append({"type": "blockquote", "content": [_para(stripped[4:])]})
            i += 1
            continue
        bullet = re.match(r"^([*#-]+)\s+(.*)$", stripped)
        if bullet:
            ordered = bullet.group(1)[-1] == "#"
            items = []
            while i < len(lines):
                m = re.match(r"^([*#-]+)\s+(.*)$", lines[i].strip())
                if not m or (m.group(1)[-1] == "#") != ordered:
                    break
                items.append({"type": "listItem", "content": [_para(m.group(2))]})
                i += 1
            blocks.append({"type": "orderedList" if ordered else "bulletList", "content": items})
            continue
        para = [stripped]
        i += 1
        while i < len(lines) and lines[i].strip() and not re.match(r"^(h[1-6]\.\s|bq\.\s|[*#-]+\s|\{code|\{noformat|----$)", lines[i].strip()):
            para.append(lines[i].strip())
            i += 1
        content: list[dict] = []
        for n, text in enumerate(para):
            if n:
                content.append({"type": "hardBreak"})
            content += _inline(text)
        blocks.append({"type": "paragraph", **({"content": content} if content else {})})
    return {"type": "doc", "content": blocks or [{"type": "paragraph"}]}


def plain(value: str, limit: int = MAX_COMMENT) -> str:
    """Jira markup as readable plain text, for comments."""
    value = re.sub(r"\[([^\]|]+)\|(https?://[^\]\s]+)\]", r"\1 (\2)", value or "")
    value = re.sub(r"\[~[^\]]+\]", "@someone in Jira", value)
    value = re.sub(r"\{(code|noformat|quote)(:[^}]*)?\}", "", value)
    value = re.sub(r"^h[1-6]\.\s+", "", value, flags=re.M)
    value = re.sub(r"\{\{([^}]+)\}\}", r"\1", value)
    return value.strip()[:limit]
