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
        {"id": "qact", **{k: tpl["activities"][k] for k in ("title", "intro", "questions")}, "status": "open", "share_with_letters": True,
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
    """A few invented absences and bookings, so the whole-school list has rows,
    and a schedule change waiting for the registrar (Taylor, in the demo)."""
    _editors(store, "change_processors", [{"id": teacher_id, "name": "Taylor Teacher"}])
    store.put("schedule_changes", "demo-c1", {
        "student_id": 990301, "student_name": "Priya Raman", "student_email": "priyar29@example.org",
        "drops": [{"course_id": 0, "name": "Spanish 3", "teacher_names": ["Lucia Flores"]}],
        "adds": [{"name": "Ceramics", "code": "ART210"}], "reason": "Wants a second arts course before graduating",
        "note": "", "status": "ready", "approver_ids": [990401, 990402],
        "approvals": {"advisor": {"label": "Advisor", "ids": [990401], "names": "Sam Rivera", "status": "approved",
                                  "by": "Sam Rivera", "at": _iso(now - timedelta(days=1)), "note": ""},
                      "course:0": {"label": "Spanish 3", "ids": [990402], "names": "Lucia Flores", "status": "approved",
                                   "by": "Lucia Flores", "at": _iso(now - timedelta(hours=5)), "note": "Fine by me"}},
        "created_at": _iso(now - timedelta(days=2)), "updated_at": _iso(now - timedelta(hours=5))})
    # The same ids the planner and counseling demos use, so one student is one row everywhere.
    people = [("Maya Okafor", "mayao28", 2001), ("Theo Lindqvist", "theol27", 2002), ("Rosa Delgado", "rosad27", 2101),
              ("Ben Okoro", "beno27", 2102), ("Priya Raman", "priyar29", 2004), ("Sam Whitaker", "samw30", 2005)]
    reasons = ["College visit", "Family obligation", "Extracurricular (e.g. sports competition)", "Religious / spiritual observance"]
    for i, (name, login, sid) in enumerate(people):
        start = today + timedelta(days=[-20, -3, 2, 6, 9, 15][i])
        status = ["approved", "pending", "pending", "changes", "approved", "pending"][i]
        store.put("absences", f"demo-a{i}", {
            "student_id": sid, "student_name": name, "student_email": f"{login}@example.org",
            "start": str(start), "end": str(start + timedelta(days=1 + i % 3)), "reasons": [reasons[i % 4]], "note": "",
            "status": "active", "created_at": _iso(now - timedelta(days=10 - i)), "course_ids": [101],
            "teacher_ids": [teacher_id],
            "courses": {"101": {"name": "Algebra 1", "teacher_ids": [teacher_id], "teacher_names": ["Taylor Teacher"], "status": status,
                                "plans": {}, "extra": [], "new_due": {}}, "102": {"name": "Chemistry", "teacher_ids": [teacher_id],
                                "teacher_names": ["Taylor Teacher"], "status": "approved", "plans": {}, "extra": [], "new_due": {}}},
        })
        if i < 4:
            store.put("bookings", f"demo-b{i}", {
                "student_id": sid, "student_name": name, "student_email": f"{login}@example.org", "course_id": 102,
                "course_name": "Chemistry", "teacher_names": ["Taylor Teacher"], "teacher_ids": [teacher_id],
                "assessment": {"name": ["Unit 3 test", "Lab practical", "Quiz 4", "Unit 4 test"][i]},
                "date": str(today + timedelta(days=i * 2 + 1)), "start": "08:25" if i != 2 else "", "second_start": "",
                "status": "needs_time" if i == 2 else "scheduled", "accommodations": [["Double Time"], ["Time and a Half"], ["Cue Tool"], ["Time and a Half", "Low distraction setting"]][i],
                "custom_request": "After my 10 AM appointment" if i == 2 else "", "note": "", "event_ids": [], "created_at": _iso(now)})


DEAN = {"id": 14, "name": "Morgan Dean"}
ADVISOR = {"id": 9, "name": "Riley Advisor"}


def _snap(at: datetime, rows: list[tuple]) -> dict:
    courses = [{"course_id": cid, "name": name, "score": score, "missing": m, "late": la, "low": lo}
               for cid, name, score, m, la, lo in rows]
    return {"at": _iso(at), "courses": courses, "missing": sum(r["missing"] for r in courses),
            "late": sum(r["late"] for r in courses), "low": sum(r["low"] for r in courses),
            "below": sum(1 for r in courses if r["score"] is not None and r["score"] < 73)}


def seed_eap(store, teacher_id: int, teacher_name: str, courses: dict[int, str], today: date, now: datetime) -> None:
    """Three academic support plans: one in full swing, one being watched,
    one just started. The Dean is on the academic support team."""
    _editors(store, "eap", [DEAN])
    store.put("people", str(DEAN["id"]), {"name": DEAN["name"], "email": "morgan@example.org", "student": False})
    m = (store.get("planner_meta", "advisees") or {}).get("map") or {}
    for sid in ("2001", "2003", "2004"):
        m.setdefault(sid, [dict(ADVISOR)])
    m["2003"] = [dict(ADVISOR), dict(SAM)]  # Jordan has two advisors
    advisors = ((store.get("app_settings", "school") or {}).get("editors") or {}).get("advisors") or []
    if all(a.get("id") != SAM["id"] for a in advisors):
        _editors(store, "advisors", [*advisors, dict(SAM)])
    store.put("planner_meta", "advisees", {"map": m})
    (c1, n1), (c2, n2) = list(courses.items())[:2]
    ago = lambda n: now - timedelta(days=n)  # noqa: E731
    day = lambda n: str(today + timedelta(days=n))  # noqa: E731
    by = DEAN["name"]
    checkins = [
        {"id": "k1", "at": _iso(ago(21)), "by": by, "note": "Where things stood when the plan started.",
         "snapshot": _snap(ago(21), [(c1, n1, 64.0, 4, 2, 3), (c2, n2, 71.5, 2, 1, 2), (103, "World History", 78.0, 1, 0, 1),
                                     (104, "English 10", 82.0, 0, 1, 0)])},
        {"id": "k2", "at": _iso(ago(14)), "by": ADVISOR["name"], "note": "Came to office hours twice. Two labs still out.",
         "snapshot": _snap(ago(14), [(c1, n1, 67.0, 2, 2, 3), (c2, n2, 72.0, 1, 1, 2), (103, "World History", 79.0, 1, 0, 1),
                                     (104, "English 10", 83.0, 0, 0, 0)])},
        {"id": "k3", "at": _iso(ago(7)), "by": by, "note": "Steady. Peer tutoring Tuesdays is working; keep it going.",
         "student_note": "Good week: missing work is down to one. Keep going to office hours.",
         "snapshot": _snap(ago(7), [(c1, n1, 70.5, 1, 1, 3), (c2, n2, 74.0, 0, 1, 2), (103, "World History", 80.0, 0, 0, 1),
                                    (104, "English 10", 84.0, 0, 0, 0)])},
    ]
    store.put("eap_cases", "demo-jordan-eap", {
        "student_id": 2003, "student_name": "Jordan Ellis", "student_email": "jordane28@example.org", "class_of": 2028,
        "kind": "warning", "status": "open", "reasons": ["missing", "low", "warning"],
        "reason_note": "Two grades at C- or lower at the end of the quarter, and work piling up in Algebra 1.",
        "period": "Fall quarter", "course": "", "conditions": "",
        "opened_at": _iso(ago(21)), "opened_by": by, "advisor_id": ADVISOR["id"], "advisor_name": ADVISOR["name"],
        "meeting": {"date": str(today - timedelta(days=20)), "attendees": "Jordan, Riley Advisor, Morgan Dean, Director of Student Support",
                    "notes": "Jordan says evenings are taken up by a new job and the work slid. Wants to catch up in Algebra first."},
        "causes": ["personal", "skills"], "causes_note": "Working three evenings a week. Talk with family about hours.",
        "actions": [
            {"id": "a1", "text": "Turn in the two missing Algebra labs", "owner": "student", "due": day(-10), "done": True, "done_at": _iso(ago(12))},
            {"id": "a2", "text": "Go to office hours in Algebra every Tuesday", "owner": "student", "due": "", "done": False, "done_at": ""},
            {"id": "a3", "text": "Use a planner for nightly homework; show it at advisory on Fridays", "owner": "student", "due": "", "done": False, "done_at": ""},
            {"id": "a4", "text": "Weekly 10-minute check with Jordan", "owner": "advisor", "due": "", "done": False, "done_at": ""},
            {"id": "a5", "text": "Set up peer tutoring for Chemistry", "owner": "team", "due": day(-14), "done": True, "done_at": _iso(ago(15))},
        ],
        "procedures": ["Mandatory peer tutoring", "Mandatory office hours"], "other_procedure": "",
        "procedure_details": {"Mandatory peer tutoring": "Chemistry with Ana (grade 12): Wednesdays at lunch, library study room 2",
                              "Mandatory office hours": f"{teacher_name}: Tuesdays 3:15 to 3:45, Room 204"},
        "times": [
            {"id": "t1", "kind": "office_hours", "title": "", "with_name": teacher_name, "with_email": "", "date": day(1 + (1 - (today.weekday() + 1)) % 7),
             "start": "15:15", "minutes": 30, "where": "Room 204", "weekly_until": day(35), "by": by, "by_email": "", "at": _iso(ago(19)),
             "event_id": "", "invited": [], "canvas_ids": [9001]},
            {"id": "t2", "kind": "checkin", "title": "", "with_name": by, "with_email": "", "date": day(7), "start": "08:10", "minutes": 15,
             "where": "Dean's office", "weekly_until": "", "by": by, "by_email": "", "at": _iso(ago(1)), "event_id": "", "invited": [],
             "canvas_ids": [9002]},
        ],
        "long_term": "Work out a sustainable evening schedule with family. Revisit at the end of the semester; if both grades are above C-, close the plan.",
        "reflection": {"text": "I fell behind when I started working and stopped asking for help. I'm going to office hours on Tuesdays and doing math first each night.",
                       "at": _iso(ago(18)), "by": "Jordan Ellis"},
        "input": {
            str(c1): {"name": n1, "teacher_ids": [teacher_id], "teacher_names": [teacher_name],
                      "text": "Jordan understands the material when here. The gap is homework and the labs; once those are in, the grade comes up fast.",
                      "by": teacher_name, "at": _iso(ago(17)), "asked_at": _iso(ago(20))},
            str(c2): {"name": n2, "teacher_ids": [teacher_id], "teacher_names": [teacher_name], "text": "", "by": "", "at": "",
                      "asked_at": _iso(ago(2))},
            "103": {"name": "World History", "teacher_ids": [SAM["id"]], "teacher_names": [SAM["name"]],
                    "text": "Doing fine in class discussion; one late essay.", "by": SAM["name"], "at": _iso(ago(16)), "asked_at": _iso(ago(20))},
        },
        "teacher_ids": [teacher_id, SAM["id"]], "checkins": checkins,
        "family": [{"at": _iso(ago(20)), "by": by, "note": "Called home to explain Academic Warning and the plan. Parent will help with the job schedule."}],
        "next_checkin": day(7), "shared_with_student": True, "confirmed_by": "Director of Student Support", "confirmed_at": _iso(ago(19)),
        "log": [{"at": _iso(ago(21)), "by": by, "what": "Started the plan"}, {"at": _iso(ago(19)), "by": by, "what": "Changed confirmed the plan"}],
    })
    store.put("eap_cases", "demo-maya-eap", {
        "student_id": 2001, "student_name": "Maya Okafor", "student_email": "mayao28@example.org", "class_of": 2028,
        "kind": "eap", "status": "monitoring", "reasons": ["attendance"], "reason_note": "Nine tardies to first block since October.",
        "period": "", "course": "", "conditions": "", "opened_at": _iso(ago(35)), "opened_by": by,
        "advisor_id": ADVISOR["id"], "advisor_name": ADVISOR["name"],
        "meeting": {"date": str(today - timedelta(days=33)), "attendees": "Maya, Riley Advisor, Morgan Dean", "notes": "Bus changes; family is working on it."},
        "causes": ["personal"], "causes_note": "",
        "actions": [{"id": "b1", "text": "Be on time to first block for three weeks", "owner": "student", "due": day(-5), "done": True, "done_at": _iso(ago(5))}],
        "procedures": [], "other_procedure": "Check in with the front desk on late days", "long_term": "",
        "reflection": {}, "input": {}, "teacher_ids": [],
        "checkins": [{"id": "m1", "at": _iso(ago(35)), "by": by, "note": "", "snapshot": _snap(ago(35), [(c1, n1, 88.0, 0, 3, 0), (c2, n2, 85.0, 0, 2, 0)])},
                     {"id": "m2", "at": _iso(ago(10)), "by": by, "note": "One tardy in three weeks.", "snapshot": _snap(ago(10), [(c1, n1, 89.0, 0, 0, 0), (c2, n2, 86.0, 0, 1, 0)])}],
        "family": [], "next_checkin": day(12), "shared_with_student": True, "confirmed_by": by, "confirmed_at": _iso(ago(33)), "log": [],
    })
    store.put("eap_cases", "demo-priya-dca", {
        "student_id": 2004, "student_name": "Priya Raman", "student_email": "priyar29@example.org", "class_of": 2029,
        "kind": "dca", "status": "open", "reasons": ["dca"], "reason_note": "", "period": "", "course": "Geometry, D+",
        "conditions": "", "opened_at": _iso(ago(1)), "opened_by": by, "advisor_id": ADVISOR["id"], "advisor_name": ADVISOR["name"],
        "meeting": {"date": day(3), "attendees": "", "notes": ""}, "causes": [], "causes_note": "", "actions": [],
        "procedures": [], "other_procedure": "", "long_term": "", "reflection": {}, "input": {}, "teacher_ids": [],
        "checkins": [{"id": "p1", "at": _iso(ago(1)), "by": by, "note": "Where things stood when the plan started.",
                      "snapshot": _snap(ago(1), [(c1, n1, 79.0, 1, 0, 1), (c2, n2, 75.0, 0, 0, 1)])}],
        "family": [], "next_checkin": day(14), "shared_with_student": True, "log": [],
    })


def _planned(code: str) -> dict:
    from scripts.planner_demo import _p

    return _p(code)


def seed_profile(store, teacher_id: int, teacher_name: str, courses: dict[int, str], today: date, now: datetime) -> None:
    """A few more things about Jordan Ellis, so the Students page has a full profile to show."""
    (c1, n1), (c2, n2) = list(courses.items())[:2]
    start = today + timedelta(days=9)
    store.put("absences", "demo-jordan-trip", {
        "student_id": 2003, "student_name": "Jordan Ellis", "student_email": "jordane28@example.org",
        "start": str(start), "end": str(start + timedelta(days=1)), "reasons": ["School trip or team travel"],
        "note": "", "created_at": _iso(now - timedelta(days=1)), "updated_at": _iso(now - timedelta(days=1)), "status": "active",
        "course_ids": [c1, c2, 103], "teacher_ids": [teacher_id, SAM["id"]],
        "courses": {str(c1): {"name": n1, "teacher_ids": [teacher_id], "teacher_names": [teacher_name], "status": "pending",
                              "plans": {}, "extra": [], "new_due": {}},
                    str(c2): {"name": n2, "teacher_ids": [teacher_id], "teacher_names": [teacher_name], "status": "approved",
                              "plans": {}, "extra": [], "new_due": {}, "decided_by": teacher_name, "decided_at": _iso(now)},
                    "103": {"name": "World History", "teacher_ids": [SAM["id"]], "teacher_names": [SAM["name"]], "status": "pending",
                            "plans": {}, "extra": [], "new_due": {}}},
    })
    store.put("bookings", "demo-jordan-test", {
        "student_id": 2003, "student_name": "Jordan Ellis", "student_email": "jordane28@example.org",
        "course_id": c1, "course_name": n1, "teacher_ids": [teacher_id], "teacher_names": [teacher_name], "teacher_emails": [],
        "assessment": {"id": 3, "name": "Systems of equations quiz"}, "date": str(today + timedelta(days=3)), "start": "10:30",
        "accommodations": ["Time and a Half"], "blocks": [75], "status": "scheduled", "event_ids": [],
        "created_at": _iso(now), "updated_at": _iso(now)})
    doc = store.get("planner_students", "2003")
    if doc is not None:
        plans = dict(doc.get("plans") or {})
        y = today.year + (1 if today.month >= 7 else 0)
        plans.setdefault(f"{y}-{str(y + 1)[2:]}", {"courses": [_planned(c) for c in ("E410", "L401", "M400", "H300")],
                                                   "status": "submitted", "submitted_at": _iso(now - timedelta(days=2)), "note": ""})
        doc["plans"] = plans
        store.put("planner_students", "2003", doc)


def seed_usage(store, today: date) -> None:
    """Eight weeks of invented page-open counts, so the Usage page has something to show."""
    import random

    from insights.usage import week_of

    rnd = random.Random(7)
    staff = {"home": 34, "requests": 26, "recovery": 6, "eap": 4, "students": 12, "support": 5, "curriculum": 9,
             "planner": 8, "counseling": 3, "evals": 14, "settings": 2}
    students = {"home": 120, "requests": 45, "planner": 60, "counseling": 30, "evals": 20, "recovery": 3}
    for i in range(8):
        week = week_of(today - timedelta(weeks=7 - i))
        grow = 0.45 + i * 0.08
        for area in set(staff) | set(students):
            opens, people = {}, {}
            for role, base in (("staff", staff.get(area, 0)), ("student", students.get(area, 0))):
                n = int(base * grow * rnd.uniform(0.8, 1.15))
                if n:
                    people[role] = [f"x{role[0]}{k:08d}" for k in range(n)]
                    opens[role] = n * rnd.randint(2, 4)
            if opens:
                store.put("usage_weekly", f"{week}-{area}", {"week": week, "area": area, "opens": opens, "people": people})


def seed_goa(store) -> None:
    """Global Online Academy: on, with a few GOA courses on the list."""
    cfg = store.get("planner_meta", "config") or {}
    cat = [c for c in cfg.get("catalog") or [] if c.get("provider") != "goa"]
    for code, name, subject, cr in (("GOA-ASTRO", "Astronomy", "science", 0.5), ("GOA-GAMETH", "Game Theory", "math", 0.5),
                                    ("GOA-GLOBHEALTH", "Global Health", "electives", 0.5),
                                    ("GOA-MULTICALC", "Multivariable Calculus", "math", 1)):
        cat.append({"code": code, "name": name, "subject": subject, "credits": cr, "lab": False, "level": None,
                    "note": "Global Online Academy", "offered": True, "provider": "goa"})
    store.put("planner_meta", "config", {**cfg, "catalog": cat})
    doc = store.get("app_settings", "school") or {}
    doc.setdefault("overrides", {})["planner_goa"] = True
    store.put("app_settings", "school", doc)
