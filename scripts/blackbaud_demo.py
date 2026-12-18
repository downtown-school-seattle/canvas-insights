"""Blackbaud for the demo: a fake SKY API (tests/fake_sky.py) with this
year's classes, already connected, so the Blackbaud page's setup guide,
Courses & rosters and attendance can be tried without a real Blackbaud."""

from __future__ import annotations

import time

from tests.fake_canvas import TEACHER_ID
from tests.fake_sky import CLIENT, KEY, SECRET, SKY_API, SKY_TOKEN, FakeSky, person, section

SETTINGS = {"blackbaud_client_id": CLIENT, "blackbaud_client_secret": SECRET, "blackbaud_subscription_key": KEY}


def seed(app, fake) -> None:
    from insights import blackbaud as bb
    from insights.planner import _today, year_of

    store = app.extensions["request_store"]
    with app.test_request_context():
        first = year_of(_today())
        if "sky" not in app.extensions:
            sky = FakeSky(first)
            app.extensions["http"].mount(SKY_TOKEN, sky)
            app.extensions["http"].mount(SKY_API, sky)
            app.extensions["sky"] = sky
        sky = app.extensions["sky"]
        if store.get(bb.COLLECTION, bb.CONNECTION) is None:
            store.put(bb.COLLECTION, bb.CONNECTION, {
                "sealed": bb._box().seal({"access": "bb-access-service", "refresh": "bb-refresh-service",
                                          "expires_at": time.time() + 3000}),
                "user": {"id": 900, "name": "Insights Integration"}, "roles": ["SKY API Data Sync", "Schedule Manager"],
                "environment": "Demo School", "connected_by": "Avery Admin", "connected_at": "2026-08-20T16:00:00+00:00",
                "refreshed_at": "2026-08-20T16:00:00+00:00", "refresh_expires_at": "2027-08-20T16:00:00+00:00"})
    year = f"{first}-{str(first + 1)[-2:]}"
    store.put(bb.COLLECTION, "config", {"terms": {year: {"Full year": 77}}, "excuse_type_id": 3, "copy_last_year": True,
                                        "blueprints": [{"pattern": "^CHEM$", "course_id": 950, "name": "Chemistry Blueprint"}]})
    # A blueprint for new Chemistry courses.
    if 950 not in fake.courses:
        fake.courses[950] = fake.blank_course({"id": 950, "name": "Chemistry Blueprint", "course_code": "CHEM-BP",
                                               "blueprint": True, "enrollment_term_id": 1})
    # The school year, and a spring term starting soon, for End of term.
    from datetime import date, timedelta

    today = date.today()
    soon = (today + timedelta(days=25)).isoformat()
    fake.terms = [{"id": 77, "name": f"{first}-{first + 1}", "sis_term_id": f"T{first}",
                   "start_at": f"{first}-08-25T07:00:00Z", "end_at": f"{first + 1}-06-15T07:00:00Z"},
                  {"id": 78, "name": f"Spring {first + 1}", "sis_term_id": f"S{first + 1}",
                   "start_at": soon + "T07:00:00Z", "end_at": f"{first + 1}-06-15T07:00:00Z"}]
    if 960 not in fake.courses:
        # A fall course that ended last week but that students can still use.
        fall = fake.blank_course({"id": 960, "name": "Fall Robotics", "course_code": "ROBO-F", "enrollment_term_id": 77,
                                  "workflow_state": "available", "end_at": (today - timedelta(days=8)).isoformat() + "T23:00:00Z",
                                  "restrict_enrollments_to_course_dates": False})
        fall["enrollments"] = [dict(e) for e in fake.courses[101]["enrollments"][:9]]
        fall["term"] = {"name": fake.terms[0]["name"], "start_at": fake.terms[0]["start_at"]}
        spring_stats = fake.blank_course({"id": 961, "name": "Spring Statistics", "course_code": "STAT-S",
                                          "enrollment_term_id": 78, "workflow_state": "claimed"})
        spring_stats["enrollments"] = [dict(e) for e in fake.courses[101]["enrollments"][:12]]
        spring_stats["modules"] = [{"id": 1, "name": "Unit 1: Data"}]
        spring_art = fake.blank_course({"id": 962, "name": "Spring Ceramics", "course_code": "ART-S",
                                        "enrollment_term_id": 78, "workflow_state": "claimed"})
        for c in (spring_stats, spring_art):
            c["term"] = {"name": fake.terms[1]["name"], "start_at": fake.terms[1]["start_at"]}
        fake.courses.update({960: fall, 961: spring_stats, 962: spring_art})
    # Everyone in the demo course, with Blackbaud user IDs as Canvas SIS IDs.
    algebra = fake.courses[101]
    users = {e["user_id"]: e["user"]["name"] for e in algebra["enrollments"]}
    fake.account_users = [{"id": uid, "name": n, "sis_user_id": str(uid + 4000),
                           "login_id": n.split()[0].lower() + "@example.org"} for uid, n in users.items()]
    fake.account_users.append({"id": TEACHER_ID, "name": "Taylor Teacher", "login_id": "taylor@example.org"})
    for e in algebra["enrollments"]:
        e.setdefault("id", 9000 + e["user_id"])
        e.setdefault("type", "StudentEnrollment")
        e.setdefault("enrollment_state", "active")
    roster = {uid: person(uid + 4000, n.split()[0], n.split()[-1], n.split()[0].lower() + "@example.org")
              for uid, n in users.items()}
    taylor = person(7001, "Taylor", "Teacher", "taylor@example.org", leader=True)
    ids = sorted(roster)
    block2 = [roster[u] for u in ids[:8]] + [roster[ids[9]]]       # one student moved from Block 5
    block5 = [roster[u] for u in ids[10:]]
    # A new student not in Canvas yet, and a co-teacher whose email Canvas
    # doesn't know, so "Can't be matched" has something to show.
    newcomer = person(9901, "Quinn", "Newcomer", "quinn@example.org")
    coteach = person(7002, "Robin", "Visiting", "robin.visiting@example.org", leader=True)
    chem = [roster[u] for u in ids[:6]] + [newcomer, coteach]
    sky.sections = [section(601, 601, "ALG1", "Algebra 1", "ALG1-2", 11, "1st Semester", block2 + [taylor]),
                    section(611, 601, "ALG1", "Algebra 1", "ALG1-2", 12, "2nd Semester", block2 + [taylor]),
                    section(602, 602, "ALG1", "Algebra 1", "ALG1-5", 11, "1st Semester", block5 + [taylor]),
                    section(612, 602, "ALG1", "Algebra 1", "ALG1-5", 12, "2nd Semester", block5 + [taylor]),
                    section(701, 701, "CHEM", "Chemistry", "CHEM-3", 11, "1st Semester", chem + [taylor]),
                    section(711, 701, "CHEM", "Chemistry", "CHEM-3", 12, "2nd Semester", chem + [taylor])]
    sky.blocks = {601: "Block 2", 602: "Block 5", 701: "Block 3"}
