"""Test accommodations from Canvas differentiation tags.

The person who manages Requests chooses which differentiation tags count as
which accommodation (Settings → Requests). A student booking an accommodated
test is then offered only the accommodations their tags give them, instead
of the school's whole list.

Canvas hides differentiation tags from students, so a student's own sign-in
can't read theirs. Instead, whenever staff load Student support (which reads
every current course's tags as that staff member), the tags are written down
here: one document with each student's tag keys (from any of their courses:
tags are per course in Canvas, but an accommodation is the student's), and
one with every tag in the school, for the Settings picker. The booking form
says when they were last read.
"""

from __future__ import annotations

import time

from . import tags as tagmod
from .settings_store import school as school_settings
from .store import StoreError

COLLECTION = "accommodation_tags"
HOLDERS = "students"      # {"students": {student id: [tag keys]}, "read_at", "read_by"}
CATALOG = "catalog"       # {"tags": [{key, label, courses, students}], "read_at", "read_by"}


def remember(store, school, who: str) -> None:
    """Write down every student's tags and the school's tag list, from a
    fresh read of Student support."""
    catalog = tagmod.catalog(school)
    now = time.time()
    store.put(COLLECTION, CATALOG, {
        "tags": [{"key": t["key"], "label": t["label"], "courses": t["course_count"], "students": len(t["students"])}
                 for t in catalog],
        "read_at": now, "read_by": who})
    holders: dict[str, list[str]] = {}
    for t in catalog:
        for s in t["students"]:
            holders.setdefault(str(s["student_id"]), []).append(t["key"])
    store.put(COLLECTION, HOLDERS, {"students": holders, "read_at": now, "read_by": who})


def catalog(store) -> dict:
    return store.get(COLLECTION, CATALOG) or {"tags": [], "read_at": None}


def offered(store, student_id) -> dict:
    """What a student may book. state:
    - "off": the school hasn't chosen any tags: the whole list.
    - "tags": the accommodations their tags give them (maybe none).
    - "unread": tags haven't been read since this was set up: every
      accommodation a chosen tag counts as, to be checked by the teacher."""
    s = school_settings()
    if not s.accommodation_tags:
        return {"state": "off", "accommodations": list(s.accommodations)}
    mapped = {k: a for k, _, a in s.accommodation_tags}
    order = list(s.accommodations)
    every = sorted(set(mapped.values()), key=lambda a: order.index(a) if a in order else len(order))
    try:
        doc = store.get(COLLECTION, HOLDERS)
    except StoreError:
        doc = None
    if not doc:
        return {"state": "unread", "accommodations": every, "read_at": None}
    theirs = {mapped[k] for k in doc.get("students", {}).get(str(student_id), []) if k in mapped}
    return {"state": "tags", "accommodations": [a for a in every if a in theirs], "read_at": doc.get("read_at")}
