"""Invented students for trying the 4-year planner locally (scripts/demo.py).

Course codes and names are made up in the style of a small high school.
"""

from __future__ import annotations

from datetime import date, datetime, timezone

STUDENTS = [
    {"id": 2001, "name": "Maya Okafor", "email": "mayao28@example.org"},
    {"id": 2002, "name": "Theo Lindqvist", "email": "theol27@example.org"},
    {"id": 2003, "name": "Jordan Ellis", "email": "jordane28@example.org"},
    {"id": 2004, "name": "Priya Raman", "email": "priyar29@example.org"},
    {"id": 2005, "name": "Sam Whitaker", "email": "samw30@example.org"},
    {"id": 2006, "name": "Ava Graduate", "email": "avag26@example.org"},  # graduated: not listed
]
ADVISOR = {"id": 9, "name": "Riley Advisor"}
REGISTRAR = {"id": 10, "name": "Morgan Registrar"}

CATALOG = [
    # code, name, subject, credits, lab, level, note
    ("E100", "English 9: Stories and Selves", "english", 1, False, None, ""),
    ("E200", "English 10: Voices of the City", "english", 1, False, None, ""),
    ("E300", "American Literature", "english", 1, False, None, ""),
    ("E410", "Senior Seminar: The Essay", "english", 1, False, None, "Seniors only"),
    ("L101", "Spanish 1", "language", 1, False, 1, ""),
    ("L201", "Spanish 2", "language", 1, False, 2, ""),
    ("L301", "Spanish 3", "language", 1, False, 3, ""),
    ("L401", "Spanish 4: Cine y Sociedad", "language", 1, False, 4, ""),
    ("L102", "Mandarin 1", "language", 1, False, 1, ""),
    ("L202", "Mandarin 2", "language", 1, False, 2, ""),
    ("M100", "Algebra 1", "math", 1, False, None, ""),
    ("M200", "Geometry", "math", 1, False, None, ""),
    ("M300", "Algebra 2", "math", 1, False, None, ""),
    ("M400", "Precalculus", "math", 1, False, None, ""),
    ("M450", "Statistics and Data", "math", 1, False, None, ""),
    ("S100", "Physics First", "science", 1, True, None, ""),
    ("S200", "Chemistry", "science", 1, True, None, ""),
    ("S300", "Biology", "science", 1, True, None, ""),
    ("S410", "Urban Ecology", "science", 0.5, False, None, "Fall semester"),
    ("S420", "Engineering Design", "science", 0.5, True, None, "Spring semester"),
    ("H100", "World History: Empires and Exchange", "history", 1, False, None, ""),
    ("H200", "US History", "history", 1, False, None, ""),
    ("H300", "Civics and Seattle", "history", 1, False, None, ""),
    ("A110", "Ceramics", "art", 0.5, False, None, "Semester"),
    ("A120", "Drawing and Painting", "art", 0.5, False, None, "Semester"),
    ("A210", "Photography", "art", 0.5, False, None, "Semester"),
    ("A310", "Theater Production", "art", 1, False, None, ""),
    ("W120", "Health and Wellness", "health", 0.5, False, None, "Ninth-grade intensive"),
    ("ID110", "Intensive: The Puget Sound", "interdisciplinary", 0.25, False, None, "Ninth-grade intensive"),
    ("ID310", "Intensive: Design for Good", "interdisciplinary", 0.25, False, None, "Eleventh-grade intensive"),
    ("ID410", "Intensive: Senior Project", "interdisciplinary", 0.5, False, None, "Senior intensive"),
    ("X210", "Computer Science Principles", "electives", 1, False, None, ""),
    ("X220", "Journalism", "electives", 0.5, False, None, "Semester"),
]
BY_CODE = {c[0]: c for c in CATALOG}


def _terms(first: int) -> dict:
    def d(y, m, day):
        return datetime(y, m, day, 8, tzinfo=timezone.utc).isoformat().replace("+00:00", "Z")

    label = f"{first}-{str(first + 1)[-2:]}"
    return {
        "year": {"id": first * 10, "name": f"{label} School Year", "start_at": d(first, 9, 3), "end_at": d(first + 1, 6, 12)},
        "fall": {"id": first * 10 + 1, "name": f"Fall {first}", "start_at": d(first, 9, 3), "end_at": d(first + 1, 1, 23)},
        "spring": {"id": first * 10 + 2, "name": f"Spring {first + 1}", "start_at": d(first + 1, 1, 27), "end_at": d(first + 1, 6, 12)},
    }


_next = [70000]


def _course(code: str, first: int, today: date) -> dict:
    c = BY_CODE[code]
    term_key = "year"
    if c[3] < 1 and code.startswith(("A", "S4", "X")):
        term_key = "spring" if code in ("A120", "A210", "S420") else "fall"
    elif c[3] < 1:
        term_key = "fall"
    term = _terms(first)[term_key]
    _next[0] += 1
    over = date.fromisoformat(term["end_at"][:10]) < today
    return {"id": _next[0], "course_code": code, "name": c[1], "term": term, "state": "completed" if over else "active"}


# Grade 9 to 12 courses, by student.
PATHS = {
    2001: [["E100", "L101", "M100", "S100", "H100", "W120", "ID110", "A110"],
           ["E200", "L201", "M200", "S200", "H200", "A120"],
           ["E300", "L301", "M300", "S300", "ID310", "X220"]],
    2002: [["E100", "L102", "M100", "S100", "H100", "W120", "ID110"],
           ["E200", "L202", "M200", "S200", "H200", "X210"],
           ["E300", "M300", "S300", "H300", "ID310"],
           ["E410", "M450", "S410", "X220", "ID410"]],
    2003: [[],
           ["E200", "L201", "M200", "S200", "H200", "W120"],
           ["E300", "L301", "M300", "S300", "ID310", "A210"]],
    2004: [["E100", "L101", "M100", "S100", "H100", "W120", "ID110", "A110"],
           ["E200", "L201", "M200", "S200", "H200", "A120"]],
    2005: [["E100", "L101", "M200", "S100", "H100", "W120", "ID110"]],
    2006: [["E100", "L101", "M100", "S100", "H100", "W120", "ID110"], ["E200", "L201", "M200", "S200", "H200", "A110"],
           ["E300", "L301", "M300", "S300", "ID310", "A120"], ["E410", "M400", "H300", "ID410"]],
}


def histories(today: date, this_year: int) -> dict[int, list[dict]]:
    out = {}
    for s in STUDENTS:
        class_of = 2000 + int(s["email"].split("@")[0][-2:])
        first = class_of - 4
        rows = []
        for i, codes in enumerate(PATHS[s["id"]]):
            y = first + i
            if y > this_year:
                break
            rows += [_course(code, y, today) for code in codes]
        out[s["id"]] = rows
    return out


def _stored(rows: list[dict]) -> list[dict]:
    """The shape the planner keeps (planner._student_courses)."""
    return [{"course_id": c["id"], "code": c["course_code"], "name": c["name"], "term": c["term"]["name"],
             "start": c["term"]["start_at"][:10], "end": c["term"]["end_at"][:10], "completed": c["state"] == "completed"}
            for c in rows]


def _p(code: str) -> dict:
    c = BY_CODE[code]
    return {"id": "p-" + code, "code": code, "name": c[1], "subject": c[2], "credits": c[3], "lab": c[4], "level": c[5]}


def seed(store, today: date, this_year: int, now_iso: str, fake=None) -> None:
    hist = histories(today, this_year)
    if fake is not None:
        fake.histories.update(hist)
        fake.students[:] = STUDENTS
    store.put("planner_meta", "config", {
        "catalog": [{"code": c[0], "name": c[1], "subject": c[2], "credits": c[3], "lab": c[4], "level": c[5],
                     "note": c[6], "offered": True,
                     # Most students take Algebra 1 before they join (Sam started in Geometry).
                     "before_entry": c[0] == "M100"} for c in CATALOG],
        "updated_by": "Morgan Registrar", "updated_at": now_iso,
    })
    nxt = f"{this_year + 1}-{str(this_year + 2)[-2:]}"
    docs = {
        2001: {"plans": {nxt: {"courses": [_p("E410"), _p("L401"), _p("M400"), _p("S420"), _p("H300"), _p("ID410"), _p("A310")],
                               "status": "submitted", "submitted_at": now_iso, "note": ""}},
               "records": [
                   {"id": "r1", "kind": "pe", "title": "Cross-country, fall season", "hours": 45, "year": this_year - 2, "by": "Morgan Registrar", "at": now_iso, "note": ""},
                   {"id": "r2", "kind": "pe", "title": "Ultimate, spring season", "hours": 30, "year": this_year - 1, "by": "Morgan Registrar", "at": now_iso, "note": ""},
                   {"id": "r3", "kind": "service", "title": "Food bank", "hours": 12, "year": this_year - 2, "by": "Morgan Registrar", "at": now_iso, "note": ""},
                   {"id": "r4", "kind": "service", "title": "Library tutoring", "hours": 10, "year": this_year - 1, "by": "Morgan Registrar", "at": now_iso, "note": ""},
                   {"id": "r5", "kind": "service", "title": "Beach cleanup", "hours": 4, "year": this_year, "by": "Morgan Registrar", "at": now_iso, "note": ""},
               ],
               "notes": [{"id": "n1", "at": now_iso, "by": "Maya Okafor", "by_id": 2001, "from_student": True,
                          "text": "Can I take Theater Production instead of a second semester of art? It's a full year."}]},
        2002: {"records": [
                   {"id": "r6", "kind": "pe", "title": "Basketball, three seasons", "hours": 90, "year": this_year - 2, "by": "Morgan Registrar", "at": now_iso, "note": ""},
                   {"id": "r7", "kind": "service", "title": "Garden crew", "hours": 30, "year": this_year - 1, "by": "Morgan Registrar", "at": now_iso, "note": ""},
               ]},
        2003: {"entered_grade": 10, "records": [
                   {"id": "r8", "kind": "transfer", "title": "English 9", "school": "Eastside Middle and High", "subject": "english", "credits": 1, "year": this_year - 2, "by": "Morgan Registrar", "at": now_iso, "note": ""},
                   {"id": "r9", "kind": "transfer", "title": "Spanish 1", "school": "Eastside Middle and High", "subject": "language", "credits": 1, "level": 1, "year": this_year - 2, "by": "Morgan Registrar", "at": now_iso, "note": ""},
                   {"id": "r10", "kind": "transfer", "title": "Algebra 1", "school": "Eastside Middle and High", "subject": "math", "credits": 1, "year": this_year - 2, "by": "Morgan Registrar", "at": now_iso, "note": ""},
                   {"id": "r11", "kind": "transfer", "title": "Earth Science", "school": "Eastside Middle and High", "subject": "science", "credits": 1, "lab": True, "year": this_year - 2, "by": "Morgan Registrar", "at": now_iso, "note": ""},
                   {"id": "r12", "kind": "waiver", "subject": "interdisciplinary", "credits": 0.25, "by": "Morgan Registrar", "at": now_iso, "note": "Joined in tenth grade, after the ninth-grade intensive."},
               ]},
        2004: {"plans": {nxt: {"courses": [_p("E300"), _p("L301"), _p("M300"), _p("S300")], "status": "changes",
                               "note": "Looks good. Add an art course: you need half a credit more.", "decided_by": "Riley Advisor",
                               "decided_at": now_iso}}},
        2005: {},
    }
    for s in STUDENTS:
        base = {"student_id": s["id"], "name": s["name"], "email": s["email"], "plans": {}, "records": [],
                "overrides": {}, "notes": [], "log": [], "history": _stored(hist[s["id"]]), "fetched_at": now_iso}
        base.update(docs.get(s["id"], {}))
        store.put("planner_students", str(s["id"]), base)
    for p in (ADVISOR, REGISTRAR):
        store.put("people", str(p["id"]), {"name": p["name"], "email": p["name"].split()[0].lower() + "@example.org", "student": False})

    def people(doc):
        eds = dict(doc.get("editors") or {})
        eds["advisors"] = [ADVISOR, REGISTRAR]
        eds["planner"] = [REGISTRAR]
        doc["editors"] = eds
        return doc

    if store.get("app_settings", "school") is None:
        store.put("app_settings", "school", {})
    store.update("app_settings", "school", people)
