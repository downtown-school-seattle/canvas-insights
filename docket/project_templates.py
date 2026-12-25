"""Project templates: a school's recurring work, ready to start as a project.

A template is the sections, tasks, checklists, subtasks, dependencies and
milestones of a piece of work a school does again and again (the year's
safety drills, the summer rollover in the student information system, a new
staff member's first weeks). Starting one makes a real project, or adds the
tasks to a project already going, with dates worked out for the year and
people given the tasks their role holds.

Two kinds of template:

- **Built in** (``template_library/*.json``): written for any school, with
  roles instead of names ("Technology lead") and no passwords, account numbers
  or anything else that belongs only to one school. Checked when Docket starts
  (``check``), so a mistake in one shows in the tests, not in front of people.
- **The school's own** (Firestore ``templates``): saved from a project by
  someone who leads it ("Save as template"), seen by all staff. That's how a
  school keeps its version of a built-in template from year to year.

Dates come in two forms. In a template for the school year, a task's date is
a month and day ("09-14"), placed in the year chosen when it's started; the
template's ``cycle_start`` month is where its year begins (July for the
school year itself, February for work that leads up to one). In a template
that runs from a start date (someone's first day), a date is a number of days
from it, before (negative) or after. Either way, a date that falls on a
weekend moves to the Friday before.
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

from .model import (LABEL, MAX_CHECKLIST, MAX_NAME, MAX_SECTIONS, MAX_TEXT, MAX_TITLE, MAX_WAITS_ON, PRIORITIES, REPEATS,
                    Invalid)

LIBRARY = Path(__file__).parent / "template_library"
DATE_KINDS = ("school_year", "from_start")
MAX_TEMPLATE_TASKS = 300
MAX_ROLES = 12
MAX_OWN = 200  # the school's own templates


# --- Reading and checking ----------------------------------------------------------------


def _mmdd(value, where: str) -> tuple[int, int]:
    try:
        month, day = (int(x) for x in str(value).split("-"))
        date(2024, month, day)  # a leap year, so 02-29 is allowed
    except (ValueError, TypeError):
        raise Invalid(f"{where}: dates are a month and day, like 09-14.") from None
    return month, day


def check(t: dict) -> dict:
    """A template, checked through: every reference resolves, every value fits
    what Docket keeps. Returns it with defaults filled in."""
    name = str(t.get("name") or "").strip()
    if not name or len(name) > MAX_NAME:
        raise Invalid("A template needs a name, under 80 characters.")
    kind = t.get("dates", "school_year")
    if kind not in DATE_KINDS:
        raise Invalid(f"{name}: dates must be school_year or from_start.")
    cycle = int(t.get("cycle_start", 7))
    if not 1 <= cycle <= 12:
        raise Invalid(f"{name}: cycle_start is a month, 1 to 12.")
    roles = [{"id": str(r["id"]), "name": str(r["name"]), "hint": str(r.get("hint", ""))} for r in t.get("roles", [])]
    if len(roles) > MAX_ROLES or len({r["id"] for r in roles}) != len(roles):
        raise Invalid(f"{name}: up to {MAX_ROLES} roles, each with its own id.")
    role_ids = {r["id"] for r in roles}
    sections = [str(s) for s in t.get("sections", [])]
    if len(sections) > MAX_SECTIONS or len(set(sections)) != len(sections) or any(len(s) > MAX_NAME for s in sections):
        raise Invalid(f"{name}: sections must be different and under {MAX_NAME} characters.")

    def when(value, where):
        if value is None:
            return None
        if kind == "from_start":
            if not isinstance(value, int) or not -365 <= value <= 730:
                raise Invalid(f"{where}: a date is a number of days from the start.")
            return value
        _mmdd(value, where)
        return str(value)

    ids: set[str] = set()
    tasks = []
    for i, raw in enumerate(t.get("tasks", [])):
        where = f"{name}, task {i + 1}"
        title = str(raw.get("title") or "").strip()
        if not title or len(title) > MAX_TITLE:
            raise Invalid(f"{where}: a title, under {MAX_TITLE} characters.")
        tid = str(raw.get("id") or f"t{i + 1}")
        if tid in ids:
            raise Invalid(f"{where}: the id {tid} is used twice.")
        ids.add(tid)
        if raw.get("role") and raw["role"] not in role_ids:
            raise Invalid(f"{where}: no role {raw['role']}.")
        if raw.get("section") and raw["section"] not in sections:
            raise Invalid(f"{where}: no section {raw['section']}.")
        if raw.get("priority", "normal") not in dict(PRIORITIES):
            raise Invalid(f"{where}: priority is high, normal or low.")
        if raw.get("repeat", "") not in dict(REPEATS):
            raise Invalid(f"{where}: repeat is one of {', '.join(k for k, _ in REPEATS if k)}.")
        due, start = when(raw.get("due"), where), when(raw.get("start"), where)
        if raw.get("repeat") and due is None:
            raise Invalid(f"{where}: a repeating task needs a date.")
        checklist = [str(c) for c in raw.get("checklist", [])]
        if len(checklist) > MAX_CHECKLIST or any(not c or len(c) > MAX_TITLE for c in checklist):
            raise Invalid(f"{where}: up to {MAX_CHECKLIST} checklist steps, each under {MAX_TITLE} characters.")
        task_labels = [str(lb) for lb in raw.get("labels", [])]
        if len(task_labels) > 8 or any(not LABEL.match(lb) for lb in task_labels):
            raise Invalid(f"{where}: up to 8 short lowercase labels.")
        description = str(raw.get("description", ""))
        if len(description) > MAX_TEXT:
            raise Invalid(f"{where}: the description is too long.")
        subtasks = []
        for j, s in enumerate(raw.get("subtasks", [])):
            st = str(s.get("title") or "").strip()
            if not st or len(st) > MAX_TITLE:
                raise Invalid(f"{where}, subtask {j + 1}: a title, under {MAX_TITLE} characters.")
            if s.get("role") and s["role"] not in role_ids:
                raise Invalid(f"{where}, subtask {j + 1}: no role {s['role']}.")
            subtasks.append({"title": st, "role": s.get("role") or raw.get("role"),
                             "due": when(s.get("due"), f"{where}, subtask {j + 1}")})
        tasks.append({"id": tid, "title": title, "section": raw.get("section"), "role": raw.get("role"),
                      "due": due, "start": start, "priority": raw.get("priority", "normal"), "labels": task_labels,
                      "repeat": raw.get("repeat", ""), "description": description, "checklist": checklist,
                      "subtasks": subtasks, "waits_on": [str(w) for w in raw.get("waits_on", [])]})
    if not tasks or len(tasks) + sum(len(x["subtasks"]) for x in tasks) > MAX_TEMPLATE_TASKS:
        raise Invalid(f"{name}: between 1 and {MAX_TEMPLATE_TASKS} tasks.")
    for x in tasks:
        missing = [w for w in x["waits_on"] if w not in ids or w == x["id"]]
        if missing or len(x["waits_on"]) > MAX_WAITS_ON:
            raise Invalid(f"{name}, {x['title']}: waits on {', '.join(missing) or 'too many'}, which isn't another task here.")
    _no_loops(name, tasks)
    milestones = []
    for m in t.get("milestones", []):
        milestones.append({"name": str(m["name"])[:MAX_NAME], "when": when(m.get("when"), f"{name}, milestone")})
    key = str(t.get("key") or "").upper()
    return {"id": str(t.get("id") or ""), "name": name, "summary": str(t.get("summary", "")), "category": str(t.get("category", "")),
            "description": str(t.get("description", ""))[:MAX_TEXT], "key": key, "dates": kind, "cycle_start": cycle,
            "start_label": str(t.get("start_label", "Start date")), "roles": roles, "sections": sections,
            "milestones": milestones, "tasks": tasks}


def _no_loops(name: str, tasks: list[dict]) -> None:
    after = {x["id"]: x["waits_on"] for x in tasks}
    done: set[str] = set()

    def visit(tid: str, path: tuple[str, ...]) -> None:
        if tid in path:
            raise Invalid(f"{name}: tasks wait on each other in a loop.")
        if tid in done:
            return
        for w in after[tid]:
            visit(w, path + (tid,))
        done.add(tid)

    for tid in after:
        visit(tid, ())


@lru_cache(maxsize=1)
def built_in() -> dict[str, dict]:
    """The templates that come with Docket, by id, checked."""
    found = {}
    for path in sorted(LIBRARY.glob("*.json")):
        t = check({**json.loads(path.read_text(encoding="utf-8")), "id": path.stem})
        found[t["id"]] = {**t, "built_in": True}
    return found


# --- Dates ---------------------------------------------------------------------------------


def weekday(d: date) -> date:
    """A date on a Saturday or Sunday moves to the Friday before."""
    return d - timedelta(days=max(0, d.weekday() - 4))


def place(t: dict, value, year: int | None, start: date | None) -> str | None:
    """A template date as a real one (ISO), for the year or start date chosen."""
    if value is None:
        return None
    if t["dates"] == "from_start":
        return weekday(start + timedelta(days=value)).isoformat()
    month, day = _mmdd(value, t["name"])
    y = year if month >= t["cycle_start"] else year + 1
    if month == 2 and day == 29 and not (y % 4 == 0 and (y % 100 or y % 400 == 0)):
        day = 28
    return weekday(date(y, month, day)).isoformat()


def years_for(t: dict, today: date) -> list[dict]:
    """The years a school-year template can be started for: this one and the
    next two, labelled the way schools say them (2027-28)."""
    first = today.year if today.month >= t["cycle_start"] else today.year - 1
    return [{"year": y, "label": f"{y}-{str(y + 1)[-2:]}"} for y in (first, first + 1, first + 2)]


def suggested_year(t: dict, today: date) -> int | None:
    """The first year in which most of the template's dates are still ahead: in
    December, next year's summer rollover rather than the one already half done."""
    dated = [x["due"] for x in t["tasks"] if x["due"] is not None]
    if t["dates"] != "school_year" or not dated:
        return None
    years = [y["year"] for y in years_for(t, today)]
    for y in years:
        ahead = sum(1 for d in dated if place(t, d, y, None) >= today.isoformat())
        if ahead * 2 >= len(dated):
            return y
    return years[-1]


# --- Saving a project as a template ----------------------------------------------------------


def from_project(p: dict, sections: list[dict], tasks: list[dict], name: str, summary: str, dates_kind: str,
                 people_name) -> dict:
    """A template made from a project: its sections, tasks (with their
    checklists, subtasks and dependencies) and the people on them turned into
    roles named after them, to be matched to people again when it's started.
    Dates become a month and day (school year) or days from the earliest date."""
    if dates_kind not in DATE_KINDS:
        raise Invalid("Choose how the template's dates work.")
    top = [t for t in tasks if not t.get("parent_id")]
    subs: dict[str, list[dict]] = {}
    for t in tasks:
        if t.get("parent_id"):
            subs.setdefault(t["parent_id"], []).append(t)
    section_name = {s["id"]: s["name"] for s in sections}
    used_sections = [s["name"] for s in sections]
    people = sorted({a for t in tasks for a in (t.get("assignees") or ([t["assignee"]] if t.get("assignee") else []))})
    roles = [{"id": f"r{i + 1}", "name": people_name(a)[:MAX_NAME], "hint": a} for i, a in enumerate(people[:MAX_ROLES])]
    role_of = {r["hint"]: r["id"] for r in roles}
    dated = [d for t in tasks for d in (t.get("start"), t.get("due")) if d]
    earliest = min((date.fromisoformat(d) for d in dated), default=None)

    def when(value):
        if not value:
            return None
        d = date.fromisoformat(value)
        if dates_kind == "school_year":
            return f"{d.month:02d}-{d.day:02d}"
        return (d - earliest).days

    cycle = 7
    if dates_kind == "school_year" and dated:
        cycle = min(date.fromisoformat(d) for d in dated).month
    key_of = {t["id"]: f"t{i + 1}" for i, t in enumerate(top)}
    out_tasks = []
    for t in sorted(top, key=lambda t: t.get("rank", 0)):
        who = (t.get("assignees") or ([t["assignee"]] if t.get("assignee") else []))
        out_tasks.append({
            "id": key_of[t["id"]], "title": t["title"], "section": section_name.get(t.get("section_id")),
            "role": role_of.get(who[0]) if who else None, "due": when(t.get("due")), "start": when(t.get("start")),
            "priority": t.get("priority", "normal"), "labels": t.get("labels", []),
            "repeat": t.get("repeat", "") if t.get("due") else "", "description": t.get("description", ""),
            "checklist": [c["text"] for c in t.get("checklist", [])],
            "subtasks": [{"title": s["title"], "due": when(s.get("due")),
                          "role": role_of.get((s.get("assignees") or [None])[0])}
                         for s in sorted(subs.get(t["id"], []), key=lambda s: s.get("rank", 0))],
            "waits_on": [key_of[w] for w in t.get("waits_on", []) if w in key_of]})
    return check({"name": name, "summary": summary, "category": "Ours", "description": p.get("description", ""),
                  "key": p["key"], "dates": dates_kind, "cycle_start": cycle,
                  "start_label": "Start date", "roles": roles, "sections": used_sections, "tasks": out_tasks})
