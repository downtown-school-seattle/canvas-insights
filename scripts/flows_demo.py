"""Invented work recovery plans and college counseling records for trying
those pages locally (scripts/demo.py). Names, colleges and answers are made up.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from insights.counseling import DEFAULT_REC_QUESTIONS, TEMPLATES

COORDINATOR = {"id": 12, "name": "Jamie Coordinator"}
COUNSELOR = {"id": 13, "name": "Casey Counselor"}
SAM = {"id": 8, "name": "Sam Rivera"}

SENIORS = [  # besides Theo (2002), who's on the planner's list
    {"id": 2101, "name": "Rosa Delgado", "email": "rosad{yy}@example.org"},
    {"id": 2102, "name": "Ben Okoro", "email": "beno{yy}@example.org"},
    {"id": 2103, "name": "Lena Fischer", "email": "lenaf{yy}@example.org"},
    {"id": 2104, "name": "Marcus Hale", "email": "marcush{yy}@example.org"},
    {"id": 2105, "name": "Ines Park", "email": "inesp{yy}@example.org"},
]


def _iso(d: datetime) -> str:
    return d.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _editors(store, area: str, people: list[dict]) -> None:
    if store.get("app_settings", "school") is None:
        store.put("app_settings", "school", {})

    def change(doc):
        eds = dict(doc.get("editors") or {})
        eds[area] = people
        doc["editors"] = eds
        return doc

    store.update("app_settings", "school", change)


def seed_recovery(store, teacher_id: int, teacher_name: str, courses: dict[int, str], today: date, now: datetime) -> None:
    _editors(store, "recovery", [COORDINATOR])
    for p in (COORDINATOR, COUNSELOR, SAM):
        store.put("people", str(p["id"]), {"name": p["name"], "email": p["name"].split()[0].lower() + "@example.org", "student": False})
    store.put("people", "1003", {"name": "Devon Dogwood", "email": "devon@example.org", "student": True})
    (c1, n1), (c2, n2) = list(courses.items())[:2]
    start, end = today - timedelta(days=12), today - timedelta(days=4)
    due = lambda n: str(today + timedelta(days=n))  # noqa: E731
    stamp = _iso(now - timedelta(days=2))
    items = [
        {"id": "i1", "assignment_id": 2, "name": "Slope investigation", "kind": "F", "due_at": _iso(now - timedelta(days=9)),
         "url": "", "turned_in": False, "missing": True, "decision": "required", "due": due(3), "note": "", "student_done": True},
        {"id": "i2", "assignment_id": 6, "name": "Factoring worksheet (paper)", "kind": "", "due_at": _iso(now - timedelta(days=7)),
         "url": "", "turned_in": False, "missing": False, "decision": "excused", "due": "", "note": "Look it over; no need to turn it in.", "student_done": False},
        {"id": "i3", "assignment_id": 3, "name": "Systems of equations quiz", "kind": "S", "due_at": _iso(now - timedelta(days=4)),
         "url": "", "turned_in": False, "missing": True, "decision": "modified", "due": due(6), "note": "Questions 1 to 8 only, during office hours.", "student_done": False},
        {"id": "i4", "assignment_id": None, "name": "Graphing lab, part B", "kind": "", "due_at": "", "url": "",
         "turned_in": False, "missing": False, "decision": "required", "due": due(8), "note": "Come in at lunch; I'll set up the equipment.", "student_done": False},
    ]
    store.put("recovery_plans", "demo-devon", {
        "student_id": 1003, "student_name": "Devon Dogwood", "student_email": "devon@example.org", "class_of": None,
        "kind": "absence", "start": str(start), "end": str(end), "respond_by": str(today + timedelta(days=1)),
        "note": "Devon was out for over a week and is back now. Please focus on what's essential to keep going.",
        "status": "open", "created_at": stamp, "created_by": COORDINATOR["name"], "created_by_id": COORDINATOR["id"],
        "course_ids": [c1, c2, 103], "teacher_ids": [teacher_id, SAM["id"]],
        "courses": {
            str(c1): {"name": n1, "code": "M100", "teacher_ids": [teacher_id], "teacher_names": [teacher_name], "status": "done",
                      "items": items, "notes": "Let's meet Tuesday at lunch to plan the quiz.", "sessions_missed": 4,
                      "submitted_by": teacher_name, "submitted_at": stamp, "prefilled": True},
            str(c2): {"name": n2, "code": "S200", "teacher_ids": [teacher_id], "teacher_names": [teacher_name], "status": "waiting",
                      "items": [], "notes": "", "sessions_missed": None, "prefilled": False},
            "103": {"name": "World History", "code": "H100", "teacher_ids": [SAM["id"]], "teacher_names": [SAM["name"]], "status": "waiting",
                    "items": [], "notes": "", "sessions_missed": None, "prefilled": False},
        },
        "log": [{"at": stamp, "by": COORDINATOR["name"], "what": "Started the plan"},
                {"at": stamp, "by": teacher_name, "what": "Filled in " + n1}],
    })
    store.put("recovery_plans", "demo-jordan", {
        "student_id": 2003, "student_name": "Jordan Ellis", "student_email": "jordane28@example.org", "class_of": 2028,
        "kind": "transfer", "start": str(today - timedelta(days=40)), "end": "", "respond_by": "", "note": "",
        "status": "closed", "created_at": _iso(now - timedelta(days=40)), "created_by": COORDINATOR["name"],
        "course_ids": [c1], "teacher_ids": [teacher_id],
        "courses": {str(c1): {"name": n1, "code": "M100", "teacher_ids": [teacher_id], "teacher_names": [teacher_name],
                              "status": "not_needed", "items": [], "notes": "", "sessions_missed": None,
                              "submitted_by": teacher_name, "submitted_at": _iso(now - timedelta(days=38))}},
        "log": [],
    })


def seed_counseling(store, teacher_id: int, teacher_name: str, senior: int, today: date, now: datetime, fake=None) -> None:
    _editors(store, "counseling", [COUNSELOR])
    yy = senior % 100
    stamp = _iso(now)
    tpl = {t["key"]: t for t in TEMPLATES}
    questionnaires = [
        {"id": "qact", **{k: tpl["activities"][k] for k in ("title", "intro", "questions")}, "status": "open",
         "class_of": [senior], "due": str(today + timedelta(days=9)), "created_at": stamp, "created_by": COUNSELOR["name"]},
        {"id": "qconf", **{k: tpl["conference"][k] for k in ("title", "intro", "questions")}, "status": "open",
         "class_of": [senior], "due": "", "created_at": stamp, "created_by": COUNSELOR["name"]},
        {"id": "qcheck", **{k: tpl["checklist"][k] for k in ("title", "intro", "questions")}, "status": "draft",
         "class_of": [senior], "due": "", "created_at": stamp, "created_by": COUNSELOR["name"]},
    ]
    store.put("counsel_meta", "config", {"questionnaires": questionnaires, "rec_max": 3,
                                         "rec_due": str(today + timedelta(days=20)), "rec_classes": [senior],
                                         "rec_note": "Ask your teacher in person first, then send the request here."})
    conf = [("Yes, completely", "Mostly", "Yes, very clear", "Somewhat confident", "Yes, definitely", "More at ease and confident", "5"),
            ("Mostly", "Mostly", "Mostly clear", "Neutral", "Somewhat", "About the same as before", "4"),
            ("Yes, completely", "Yes, completely", "Yes, very clear", "Very confident", "Somewhat", "More at ease and confident", "5"),
            ("Somewhat", "Mostly", "Somewhat unclear", "Uncertain", "Not really", "More concerned or unsure", "3")]
    keys = ["heard", "knew", "clear", "confident", "family", "feel", "value"]
    colleges = {
        2101: [("Reed College", "Early Decision", 12, "Submitted"), ("Whitman College", "Regular Decision", 50, "Applying"),
               ("University of Washington", "Regular Decision", 20, "Applying")],
        2102: [("Gonzaga University", "Early Action", -14, "Admitted"), ("Western Washington University", "Rolling", 30, "Considering")],
        2103: [("Oberlin College", "Early Decision II", 35, "Considering"), ("Lewis & Clark College", "Early Action", 6, "Applying"),
               ("University of Oregon", "Early Action", -10, "Deferred")],
        2104: [("Seattle University", "Early Action", -20, "Admitted"), ("University of Washington", "Regular Decision", 20, "Applying")],
        2105: [],
    }
    for i, s in enumerate(SENIORS):
        answers = {}
        if i < 4:
            answers["qconf"] = {"answers": dict(zip(keys, conf[i])), "status": "submitted", "saved_at": stamp, "submitted_at": stamp}
        if i in (0, 2):
            answers["qact"] = {"answers": {"a1": "Robotics team since ninth grade: I wire the drive train and keep the team calm before matches.",
                                           "a2": "I tutor younger students in math at the library on Saturdays."},
                               "status": "submitted" if i == 0 else "draft", "saved_at": stamp, "submitted_at": stamp if i == 0 else ""}
        recs = []
        if i in (0, 1, 3):
            recs.append({"id": f"rec{i}a", "teacher_id": teacher_id, "teacher_name": teacher_name, "course": "Algebra 1, Chemistry",
                         "answers": {q["id"]: "An invented answer for the demo." for q in DEFAULT_REC_QUESTIONS},
                         "questions": DEFAULT_REC_QUESTIONS, "status": ["requested", "accepted", "submitted"][i % 3],
                         "requested_at": _iso(now - timedelta(days=5 + i)), "decided_at": "", "teacher_note": "", "sent_at": ""})
        if i in (0, 2):
            recs.append({"id": f"rec{i}b", "teacher_id": SAM["id"], "teacher_name": SAM["name"], "course": "World History",
                         "answers": {q["id"]: "An invented answer." for q in DEFAULT_REC_QUESTIONS}, "questions": DEFAULT_REC_QUESTIONS,
                         "status": "accepted", "requested_at": _iso(now - timedelta(days=8)), "decided_at": stamp, "teacher_note": "", "sent_at": ""})
        store.put("counsel_students", str(s["id"]), {
            "student_id": s["id"], "name": s["name"], "email": s["email"].format(yy=yy), "class_of": senior, "answers": answers,
            "colleges": [{"id": f"c{s['id']}{n}", "name": c[0], "plan": c[1], "deadline": str(today + timedelta(days=c[2])), "stage": c[3],
                          "note": "", "updated_at": stamp} for n, c in enumerate(colleges[s["id"]])],
            "recs": recs, "rec_teacher_ids": sorted({r["teacher_id"] for r in recs}),
            "notes": [{"id": "n1", "at": stamp, "by": COUNSELOR["name"], "kind": "meeting", "text": "Junior conference: wants a small college near the water."}] if i == 0 else [],
        })
    # Theo (on the planner's list) has teachers in Canvas to ask.
    if fake is not None and 2002 in fake.histories:
        for c in fake.histories[2002]:
            c["teachers"] = [{"id": teacher_id, "display_name": teacher_name}] if c.get("course_code", "").startswith(("M", "S")) \
                else [{"id": SAM["id"], "display_name": SAM["name"]}]


def seed_requests(store, teacher_id: int, today: date, now: datetime) -> None:
    """A few invented absences and bookings, so the whole-school list has rows."""
    people = [("Maya Okafor", "mayao28"), ("Theo Lindqvist", "theol27"), ("Rosa Delgado", "rosad27"),
              ("Ben Okoro", "beno27"), ("Priya Raman", "priyar29"), ("Sam Whitaker", "samw30")]
    reasons = ["College visit", "Family obligation", "Extracurricular (e.g. sports competition)", "Religious / spiritual observance"]
    for i, (name, login) in enumerate(people):
        start = today + timedelta(days=[-20, -3, 2, 6, 9, 15][i])
        status = ["approved", "pending", "pending", "changes", "approved", "pending"][i]
        store.put("absences", f"demo-a{i}", {
            "student_id": 3000 + i, "student_name": name, "student_email": f"{login}@example.org",
            "start": str(start), "end": str(start + timedelta(days=1 + i % 3)), "reasons": [reasons[i % 4]], "note": "",
            "status": "active", "created_at": _iso(now - timedelta(days=10 - i)), "course_ids": [101],
            "teacher_ids": [teacher_id],
            "courses": {"101": {"name": "Algebra 1", "teacher_ids": [teacher_id], "teacher_names": ["Taylor Teacher"], "status": status,
                                "plans": {}, "extra": [], "new_due": {}}, "102": {"name": "Chemistry", "teacher_ids": [teacher_id],
                                "teacher_names": ["Taylor Teacher"], "status": "approved", "plans": {}, "extra": [], "new_due": {}}},
        })
        if i < 4:
            store.put("bookings", f"demo-b{i}", {
                "student_id": 3000 + i, "student_name": name, "student_email": f"{login}@example.org", "course_id": 102,
                "course_name": "Chemistry", "teacher_names": ["Taylor Teacher"], "teacher_ids": [teacher_id],
                "assessment": {"name": ["Unit 3 test", "Lab practical", "Quiz 4", "Unit 4 test"][i]},
                "date": str(today + timedelta(days=i * 2 + 1)), "start": "08:25" if i != 2 else "", "second_start": "",
                "status": "needs_time" if i == 2 else "scheduled", "accommodations": [["Double Time"], ["Time and a Half"], ["Cue Tool"], ["Time and a Half", "Low distraction setting"]][i],
                "custom_request": "After my 10 AM appointment" if i == 2 else "", "note": "", "event_ids": [], "created_at": _iso(now)})
