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
    fake.terms = [{"id": 77, "name": f"{first}-{first + 1}", "sis_term_id": f"T{first}"}]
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
