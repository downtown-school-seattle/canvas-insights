"""Tasks from meeting notes: find the action items in notes someone pastes.

No AI and nothing sent anywhere: plain rules over the text, and the person
checks every line before anything is made. A line is an action item when it

- is a checkbox (`[ ]`, `- [ ]`, `☐`); ticked ones (`[x]`) are left out,
- starts with Action, Action item, To do, TODO, Next step, Follow up or AI, then `:` or a dash,
- sits under a heading such as "Action items", "Next steps", "To do" or "Follow-ups",
- starts with a person and "will" ("Maya will send the agenda"), or with `@name`.

Who it's for comes from `@name`, "Name:" at the start, "Name will", or "(Name)" /
"[Name]", matched against the project's people by full or first name (a first
name two people share matches nobody). When comes from "by", "due" or "before"
and a date: today, tomorrow, a weekday, end of week, next week, 1/15, Jan 15 or
2027-01-15.
"""

from __future__ import annotations

import re
from datetime import date, timedelta

MAX_NOTES = 30000  # characters
MAX_ITEMS = 60

BULLET = re.compile(r"^\s*(?:[-*•▪◦·]|\d{1,2}[.)])\s+")
BOX = re.compile(r"^\s*(?:[-*•]\s*)?(?:\[( |x|X)\]|(☐)|(☑|☒|✅))\s*")
PREFIX = re.compile(r"^(?:action items?|actions?|to ?do|todo|next steps?|follow[ -]?ups?|ai)\s*[:\-–—]\s*", re.I)
HEADING = re.compile(r"^\s*(?:#{1,6}\s*)?\**(action items?|actions|to ?dos?|next steps|follow[ -]?ups|tasks|takeaways and next steps"
                     r"|suggested next steps)\**\s*:?\s*\**\s*$", re.I)
OTHER_HEADING = re.compile(r"^\s*(?:#{1,6}\s+\S.*|\**[A-Z][^.!?]{0,60}:\**)\s*$")
MENTION = re.compile(r"@([A-Za-z][\w.'-]*(?:\s[A-Z][\w'-]*)?)")
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
WHEN = re.compile(
    r"\s*[,;(–—-]?\s*\b(?:by|due|before|no later than)\s+(?:on\s+|the\s+|next\s+)?"
    r"(?P<when>today|tomorrow|tonight|end of (?:the )?(?:week|day)|eod|eow|next week|"
    r"(?:mon|tue|tues|wed|thu|thur|thurs|fri|sat|sun)[a-z]*|"
    r"\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}(?:/\d{2,4})?|"
    r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s+\d{1,2}(?:st|nd|rd|th)?(?:,?\s+\d{4})?|"
    r"\d{1,2}(?:st|nd|rd|th)?\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*(?:\s+\d{4})?)"
    r"\)?(?=[\s.,;!)]|$)", re.I)


def _when(word: str, today: date) -> str | None:
    w = word.lower().strip(". ")
    if w in ("today", "tonight", "end of day", "end of the day", "eod"):
        return today.isoformat()
    if w == "tomorrow":
        return (today + timedelta(days=1)).isoformat()
    if w in ("end of week", "end of the week", "eow"):
        return (today + timedelta(days=(4 - today.weekday()) % 7)).isoformat()
    if w == "next week":
        return (today + timedelta(days=7 - today.weekday())).isoformat()  # Monday
    for i, name in enumerate(WEEKDAYS):
        if name.startswith(w[:3]) and w.isalpha():
            return (today + timedelta(days=(i - today.weekday()) % 7 or 7)).isoformat()
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", w):
            return date.fromisoformat(w).isoformat()
        m = re.fullmatch(r"(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?", w)
        if m:
            month, day, year = int(m[1]), int(m[2]), m[3]
            return _year(today, month, day, year)
        m = re.fullmatch(r"([a-z]+)\.?\s+(\d{1,2})(?:st|nd|rd|th)?(?:,?\s+(\d{4}))?", w)
        if m and m[1][:3] in MONTHS:
            return _year(today, MONTHS.index(m[1][:3]) + 1, int(m[2]), m[3])
        m = re.fullmatch(r"(\d{1,2})(?:st|nd|rd|th)?\s+([a-z]+)(?:\s+(\d{4}))?", w)
        if m and m[2][:3] in MONTHS:
            return _year(today, MONTHS.index(m[2][:3]) + 1, int(m[1]), m[3])
    except ValueError:
        return None
    return None


def _year(today: date, month: int, day: int, year: str | None) -> str:
    if year:
        y = int(year)
        return date(y + 2000 if y < 100 else y, month, day).isoformat()
    d = date(today.year, month, day)
    if d < today - timedelta(days=30):  # "1/15" written in December means next January
        d = date(today.year + 1, month, day)
    return d.isoformat()


class People:
    """The project's people, found by full name, first name or email name."""

    def __init__(self, people: list[tuple[str, str]]):
        self.by: dict[str, set[str]] = {}
        for address, name in people:
            local = address.split("@")[0].lower()
            for key in {name.lower(), name.split()[0].lower() if name.split() else "", local, local.split(".")[0]}:
                if key:
                    self.by.setdefault(key, set()).add(address)

    def find(self, words: str) -> str | None:
        found = self.by.get(words.lower().strip(" .,:'"))
        return next(iter(found)) if found and len(found) == 1 else None


def _owner(line: str, people: People) -> tuple[str | None, str]:
    m = MENTION.search(line)
    if m:
        for guess in (m[1], m[1].split()[0]):
            who = people.find(guess)
            if who:
                rest = line[:m.start()] + line[m.start() + 1 + len(guess):]
                return who, re.sub(r"^\s*[:\-–—,]\s*", "", rest.strip())
    m = re.match(r"^([A-Z][\w'-]*(?:\s[A-Z][\w'-]*)?)\s*(?::|–|—| - )\s*(.+)$", line)
    if m and people.find(m[1]):
        return people.find(m[1]), m[2]
    m = re.match(r"^([A-Z][\w'-]*(?:\s[A-Z][\w'-]*)?)\s+(?:will|to|is going to|needs to|should)\s+(.+)$", line)
    if m:
        for guess in (m[1], m[1].split()[0]):
            if people.find(guess):
                return people.find(guess), m[2]
    m = re.search(r"\s*[(\[]([A-Z][\w'-]*(?:\s[A-Z][\w'-]*)?)[)\]]\s*$", line)
    if m and people.find(m[1]):
        return people.find(m[1]), line[:m.start()]
    m = re.match(r"^[(\[]([A-Z][\w'-]*(?:\s[A-Z][\w'-]*)?)[)\]]\s*(.+)$", line)
    if m and people.find(m[1]):
        return people.find(m[1]), m[2]
    return None, line


def _assigned(text: str, people: People) -> bool:
    """Outside an action-items section, only "@name ..." or "Name will ..." counts."""
    m = MENTION.match(text)
    if m and (people.find(m[1]) or people.find(m[1].split()[0])):
        return True
    m = re.match(r"^([A-Z][\w'-]*(?:\s[A-Z][\w'-]*)?)\s+(?:will|is going to|needs to)\s", text)
    return bool(m and (people.find(m[1]) or people.find(m[1].split()[0])))


def _title(text: str) -> str:
    text = re.sub(r"\s+", " ", text).strip(" -–—:;,.")
    text = re.sub(r"^\*\*(.+)\*\*$", r"\1", text)
    return (text[:1].upper() + text[1:])[:200]


def read(notes: str, people: list[tuple[str, str]], today: date) -> list[dict]:
    """The action items in some notes: [{title, assignee, due, line}], in order."""
    who = People(people)
    out: list[dict] = []
    under = False
    for raw in (notes or "")[:MAX_NOTES].splitlines():
        line = raw.strip()
        if not line:
            continue
        if HEADING.match(line):
            under = True
            continue
        box = BOX.match(line)
        if box:
            if box[3] or (box[1] or "").lower() == "x":
                continue  # already done
            text = line[box.end():]
        else:
            bulleted = bool(BULLET.match(line))
            text = BULLET.sub("", line)
            if PREFIX.match(text):
                text = PREFIX.sub("", text)
            elif under and not bulleted and OTHER_HEADING.match(line):
                under = False  # the next section ("Decisions:") has started
                continue
            elif not under and not _assigned(text, who):
                continue  # discussion, not an action item
        if not text.strip():
            continue
        due = None
        m = WHEN.search(text)
        if m:
            due = _when(m["when"], today)
            if due:
                text = text[:m.start()] + text[m.end():]
        assignee, text = _owner(text.strip(), who)
        title = _title(text)
        if len(title) < 2:
            continue
        out.append({"title": title, "assignee": assignee, "due": due, "line": raw.strip()[:300]})
        if len(out) >= MAX_ITEMS:
            break
    return out
