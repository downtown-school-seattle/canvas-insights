"""Run Insights locally against a fake Canvas with invented students.

    python scripts/demo.py        # then open http://localhost:8000 for the list of
                                  # demo people and pages, or go straight to /demo
                                  # or /demo/support for Student support
                                  # or /demo/student, /demo/requests for Requests
                                  # or /demo/curriculum (a curriculum lead),
                                  #    /demo/curriculum/teacher (a teacher)
                                  # or /demo/settings (a Canvas admin)
                                  # or /demo/planner (a student), /demo/planner/advisor,
                                  #    /demo/planner/admin
                                  # or /demo/evals/student, /demo/evals/teacher,
                                  #    /demo/evals/reviewer
                                  # or /demo/home, /demo/home/student
                                  # or /demo/recovery (a coordinator), /demo/recovery/teacher,
                                  #    /demo/recovery/student
                                  # or /demo/counseling (a counselor), /demo/counseling/student,
                                  #    /demo/counseling/teacher
                                  # or /demo/eap (the academic support team), /demo/eap/advisor,
                                  #    /demo/eap/teacher, /demo/eap/student
                                  # or /demo/scheduler (a dean building next year's schedule)
                                  # or /demo/attendance (an admin), /demo/attendance/advisor
                                  # or /demo/students (an admin), /demo/students/advisor,
                                  #    /demo/students/teacher

Skips the Canvas launch (covered by the tests) and signs you straight in as a
teacher of the sample course. For trying the pages, never for production.
"""

import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from flask import Response, redirect, render_template_string, request, session  # noqa: E402

from insights import create_app  # noqa: E402
from insights.config import SchoolSettings, Settings  # noqa: E402
from scripts import (blackbaud_demo, curriculum_demo, demo_tour, evals_demo, flows_demo, planner_demo, term_demo,  # noqa: E402
                     scheduler_demo)
from insights import curriculum  # noqa: E402
from tests.fake_canvas import SECOND_COURSE_ID  # noqa: E402
from tests.fake_canvas import ACCOUNT_ID, API_CLIENT_ID, CANVAS, CLIENT_ID, COURSE_ID, TEACHER_ID, FakeCanvas, fake_session, make_key, pem  # noqa: E402

fake = FakeCanvas()

# Differentiation tags the length and shape of a real school's: long names that
# share a start ("DTS Managed 1: Ac: ...") and wrap, so pages are seen with
# real-world content, not just the short ones the tests use.
DEMO_TAGS = {
    "DTS Managed 1": ["Ac: 1 Day Test Delay", "Ac: Audiobooks/ Natural Readers", "Ac: Double time",
                      "Ac: Headphones / Ear Filters Permitted", "Ac: Laptop Always Permitted for Notes / Writing",
                      "Ac: Oral Instructions / Lock Screen allowed on Tests",
                      "Ac: phone, food, or extra breaks permitted due to medical", "Ac: Time and a half"],
    "DTS Managed 2": ["Ctx: Additional Context - Consult the learning specialist",
                      "EF: Emotional Control (rejection-sensitive, reactivity out of scale for situation, blame shifting)",
                      "EF: Organization (locating materials - physical or digital, sequencing ideas, double-booking)"],
}


def _demo_tags():
    gid = 9100
    for d in fake.courses.values():
        ids = sorted(e["user_id"] for e in d["enrollments"] if e.get("type", "StudentEnrollment") == "StudentEnrollment")
        for ci, (cat, names) in enumerate(DEMO_TAGS.items()):
            cid = 8800 + ci
            d["categories"].append({"id": cid, "name": cat, "non_collaborative": True})
            groups = []
            for gi, n in enumerate(names):
                gid += 1
                groups.append({"id": gid, "name": n})
                d["group_users"][gid] = [{"id": u} for k, u in enumerate(ids) if (k * 7 + gi * 3 + ci) % 5 == 0]
            d["cat_groups"][cid] = groups


_demo_tags()
app = create_app(
    Settings(
        tool_base_url=os.environ.get("DEMO_BASE_URL", "http://localhost:8000"),   # the public demo's own address
        canvas_base_url=CANVAS,
        lti_client_id=CLIENT_ID,
        api_client_id=API_CLIENT_ID,
        api_client_secret="api-secret",
        session_secret="demo-only-" + "x" * 40,
        reminder_sender="insights@example.org",  # so Home shows the summary email choice (nothing is sent)
        tool_private_key_pem=pem(make_key()),
        school=SchoolSettings(name="Demo School", section_label_pattern=r"(Block ?\d+)",
                              departments=curriculum_demo.DEPARTMENTS),
        **blackbaud_demo.SETTINGS,  # a fake Blackbaud (tests/fake_sky.py), for /demo/blackbaud
    ),
    http=fake_session(fake),
)


def _demo_earlier_course():
    """A course that last ran two years ago, for Add a course from an earlier
    year in Scope & sequence."""
    import copy
    from datetime import datetime, timedelta, timezone

    d = copy.deepcopy(fake.courses[COURSE_ID])
    d["course"] = {**d["course"], "id": 777, "name": "Geology", "course_code": "SCI-GEO"}
    then = datetime.now(timezone.utc) - timedelta(days=760)
    d["term"] = {"name": "Fall semester", "start_at": then.isoformat(), "end_at": (then + timedelta(days=120)).isoformat()}
    fake.courses[777] = d
    # And the same course code as a current course, taught two years ago.
    d = copy.deepcopy(fake.courses[COURSE_ID])
    d["course"] = {**d["course"], "id": 778, "name": "Chemistry", "course_code": "S200"}
    d["term"] = {"name": "Full year", "start_at": then.isoformat(), "end_at": (then + timedelta(days=280)).isoformat()}
    fake.courses[778] = d
    # Modules, for Start units from Canvas modules.
    for cid, names in ((SECOND_COURSE_ID, ["Start here: lab safety", "Unit 1: Measuring matter", "Unit 2: Atoms and light",
                                           "Unit 3: Bonding", "Week 12 practice"]),
                       (778, ["Start here: course info", "Unit 1: Linear equations", "Unit 2: Systems", "Week 14 review"])):
        a = [x for x in fake.courses[cid]["assignments"]]
        chunk = max(1, len(a) // max(1, len([n for n in names if n.startswith("Unit")])))
        mods, i = [], 0
        for pos, name in enumerate(names, 1):
            items = []
            if name.startswith("Unit"):
                items = [{"type": "Assignment", "content_id": x["id"], "title": x["name"]} for x in a[i:i + chunk]]
                i += chunk
            mods.append({"id": cid * 100 + pos, "name": name, "position": pos, "items": items + [{"type": "Page", "title": "Notes"}]})
        fake.courses[cid]["modules"] = mods


_demo_earlier_course()
# So Copy link shows (Insights normally learns this from a Canvas launch).
app.extensions["request_store"].put("app_meta", "canvas_link", {"account_id": str(ACCOUNT_ID), "tool_id": "42"})


class DemoCalendar:
    """Prints invites instead of sending them."""

    enabled = True

    def create(self, event):
        print("CALENDAR invite:", event["summary"], event["start"]["dateTime"], [a["email"] for a in event["attendees"]])
        return f"demo-{time.time()}"

    def update(self, event_id, changes):
        pass

    def cancel(self, event_id):
        print("CALENDAR cancel:", event_id)


app.extensions["calendar"] = DemoCalendar()


class DemoDrive:
    """What Google Drive would say about the demo's documents (Drive titles on)."""

    enabled = True

    def file(self, subject, fid):
        if fid not in curriculum_demo.DRIVE:
            return None
        name, mime, who = curriculum_demo.DRIVE[fid]
        perms = {"domain": [{"type": "domain", "domain": "example.org"}], "anyone": [{"type": "anyone"}],
                 "people": [{"type": "user"}]}[who]
        return {"id": fid, "name": name, "mimeType": mime, "modifiedTime": "2026-11-20T18:00:00Z",
                "owners": [{"displayName": "Taylor Teacher"}], "permissions": perms,
                "webViewLink": f"https://drive.google.com/open?id={fid}"}

    def folder(self, subject, fid, limit=50):
        return [{"id": i, "name": n, "mimeType": m, "webViewLink": f"https://drive.google.com/open?id={i}"}
                for i, n, m in curriculum_demo.DRIVE_FOLDERS.get(fid, [])]


app.extensions["drive"] = DemoDrive()
# Teachers' emails, as Insights learns them when they open it from Canvas.
app.extensions["request_store"].put("people", str(TEACHER_ID), {"name": "Taylor Teacher", "email": "taylor@example.org"})


@app.before_request
def act_as_signed_in_person():
    # The fake Canvas answers as whoever this browser is signed in as.
    user = session.get("user")
    if user and not request.path.startswith("/demo"):
        fake.token_user = int(user["canvas_user_id"])


def sign_in(user_id, name, email=""):
    session.clear()
    session["user"] = {"canvas_user_id": str(user_id), "name": name, "email": email}
    session["tok"] = app.extensions["token_box"].seal(
        {"canvas_user_id": str(user_id), "access_token": fake.access_token, "refresh_token": None,
         "expires_at": time.time() + 3600}
    )


@app.route("/demo")
def demo():
    sign_in(TEACHER_ID, "Taylor Teacher", "taylor@example.org")
    session["courses"] = {str(COURSE_ID): {"title": "Algebra 1"}}
    return redirect(f"/courses/{COURSE_ID}")


@app.route("/demo/student")
def demo_student():
    sign_in(1003, "Devon Dogwood", "devon@example.org")
    session["desk"] = {"account_id": str(ACCOUNT_ID), "admin": False}
    session["student"] = True   # as a student's own launch from Canvas marks it
    return redirect("/requests")


@app.route("/demo/requests")
def demo_requests():
    _seed_curriculum()
    sign_in(TEACHER_ID, "Taylor Teacher", "taylor@example.org")
    session["desk"] = {"account_id": str(ACCOUNT_ID), "admin": True}
    session["support"] = {"account_id": str(ACCOUNT_ID)}
    return redirect("/requests")


@app.route("/demo/support")
def demo_support():
    demo()
    session["support"] = {"account_id": str(ACCOUNT_ID)}
    session["desk"] = {"account_id": str(ACCOUNT_ID), "admin": True}
    return redirect("/support")


_seeded = []


def planner_demo_tz():
    from zoneinfo import ZoneInfo

    return ZoneInfo("America/Los_Angeles")


def _seed_curriculum():
    if not _seeded:
        with app.app_context():
            curriculum_demo.seed(app.extensions["request_store"], curriculum.current_year())
            from datetime import datetime, timezone

            from insights import planner

            now = datetime.now(timezone.utc)
            planner_demo.seed(app.extensions["request_store"], now.date(), planner.year_of(now.date()),
                              now.isoformat().replace("+00:00", "Z"), fake)
            evals_demo.seed(app.extensions["request_store"], TEACHER_ID, "Taylor Teacher",
                            {COURSE_ID: "Algebra 1", SECOND_COURSE_ID: "Chemistry"}, now)
            today = now.astimezone(planner_demo_tz()).date()
            flows_demo.seed_recovery(app.extensions["request_store"], TEACHER_ID, "Taylor Teacher",
                                     {COURSE_ID: "Algebra 1", SECOND_COURSE_ID: "Chemistry"}, today, now)
            flows_demo.seed_requests(app.extensions["request_store"], TEACHER_ID, today, now)
            flows_demo.seed_eap(app.extensions["request_store"], TEACHER_ID, "Taylor Teacher",
                                {COURSE_ID: "Algebra 1", SECOND_COURSE_ID: "Chemistry"}, today, now)
            flows_demo.seed_usage(app.extensions["request_store"], today)
            flows_demo.seed_goa(app.extensions["request_store"])
            flows_demo.seed_profile(app.extensions["request_store"], TEACHER_ID, "Taylor Teacher",
                                    {COURSE_ID: "Algebra 1", SECOND_COURSE_ID: "Chemistry"}, today, now)
            flows_demo.seed_counseling(app.extensions["request_store"], TEACHER_ID, "Taylor Teacher",
                                       planner.year_of(today) + 1, today, now, fake)
            _year_seed(today)  # after the rest, which rewrites settings
            from insights import settings_store

            settings_store.forget()  # the seed wrote settings behind its back
        _seeded.append(True)


@app.route("/demo/curriculum")
def demo_curriculum():
    _seed_curriculum()
    sign_in(TEACHER_ID, "Taylor Teacher", "lead@example.org")
    session["desk"] = {"account_id": str(ACCOUNT_ID), "admin": False}
    session["cmap_teaching"] = curriculum_demo.teaching_cache("S200")
    return redirect("/curriculum")


@app.route("/demo/settings")
def demo_settings():
    _seed_curriculum()
    sign_in(TEACHER_ID, "Avery Admin", "head@example.org")
    session["desk"] = {"account_id": str(ACCOUNT_ID), "admin": True}
    session["support"] = {"account_id": str(ACCOUNT_ID)}
    session["cmap_teaching"] = curriculum_demo.teaching_cache("S200")
    return redirect("/settings")


@app.route("/demo/curriculum/teacher")
def demo_curriculum_teacher():
    _seed_curriculum()
    sign_in(8, "Sam Rivera", "sam@example.org")
    session["desk"] = {"account_id": str(ACCOUNT_ID), "admin": False}
    session["cmap_teaching"] = curriculum_demo.teaching_cache("S200")
    return redirect("/curriculum")


@app.route("/demo/planner")
def demo_planner():
    _seed_curriculum()
    sign_in(2001, "Maya Okafor", "mayao28@example.org")
    session["desk"] = {"account_id": str(ACCOUNT_ID), "admin": False}
    session["student"] = True
    return redirect("/planner")


@app.route("/demo/planner/advisor")
def demo_planner_advisor():
    _seed_curriculum()
    sign_in(planner_demo.ADVISOR["id"], planner_demo.ADVISOR["name"], "riley@example.org")
    session["desk"] = {"account_id": str(ACCOUNT_ID), "admin": False}
    return redirect("/planner#students")


@app.route("/demo/planner/admin")
def demo_planner_admin():
    _seed_curriculum()
    sign_in(TEACHER_ID, "Avery Admin", "head@example.org")
    session["desk"] = {"account_id": str(ACCOUNT_ID), "admin": True}
    session["support"] = {"account_id": str(ACCOUNT_ID)}
    return redirect("/planner#students")


@app.route("/demo/evals/student")
def demo_evals_student():
    _seed_curriculum()
    sign_in(1003, "Devon Dogwood", "devon@example.org")
    session["desk"] = {"account_id": str(ACCOUNT_ID), "admin": False}
    session["student"] = True
    return redirect("/evals")


@app.route("/demo/evals/teacher")
def demo_evals_teacher():
    _seed_curriculum()
    sign_in(TEACHER_ID, "Taylor Teacher", "taylor@example.org")
    session["desk"] = {"account_id": str(ACCOUNT_ID), "admin": False}
    return redirect("/evals")


@app.route("/demo/evals/reviewer")
def demo_evals_reviewer():
    _seed_curriculum()
    sign_in(evals_demo.REVIEWER["id"], evals_demo.REVIEWER["name"], "sue@example.org")
    session["desk"] = {"account_id": str(ACCOUNT_ID), "admin": True}
    return redirect("/evals#review")


def _seed_inbox(user_id):
    """A few notices in the bell, as if Insights had told this person things."""
    from datetime import datetime, timedelta, timezone

    st = app.extensions["request_store"]
    if st.query("inbox", "to_id", "==", int(user_id)):
        return
    now = datetime.now(timezone.utc)
    for hours, subject, body, read in ((2, "Jordan Ellis: absence plan to approve", "Jordan will miss Chemistry on Friday for a college visit. Approve or ask for changes.", False),
                                       (26, "Work recovery: fill in Chemistry for Devon Dogwood", "Devon was out for two weeks. Say what they need to catch up on by Sunday.", False),
                                       (80, "Course evaluations are open", "Students can evaluate Algebra 1 until Friday. Open it in class when you're ready.", True)):
        st.create("inbox", {"to_id": int(user_id), "subject": subject, "body": body, "link": "", "from": "Insights",
                            "at": (now - timedelta(hours=hours)).isoformat().replace("+00:00", "Z"), "read": read})


def _as(user_id, name, email, admin=False, student=False, to="/home"):
    _seed_curriculum()
    if not student:
        _seed_inbox(user_id)
    sign_in(user_id, name, email)
    session["desk"] = {"account_id": str(ACCOUNT_ID), "admin": admin}
    if admin:
        session["support"] = {"account_id": str(ACCOUNT_ID)}
    session["student"] = student
    if not student:
        session["staff"] = True
        session["docket_staff"] = True
        _docket_seed()
    return redirect(to)


@app.route("/demo/home")
def demo_home():
    return _as(TEACHER_ID, "Taylor Teacher", "taylor@example.org", admin=True)


@app.route("/demo/home/student")
def demo_home_student():
    return _as(1003, "Devon Dogwood", "devon@example.org", student=True)


@app.route("/demo/recovery")
def demo_recovery():
    p = flows_demo.COORDINATOR
    return _as(p["id"], p["name"], "jamie@example.org", to="/recovery#all")


@app.route("/demo/recovery/teacher")
def demo_recovery_teacher():
    return _as(TEACHER_ID, "Taylor Teacher", "taylor@example.org", to="/recovery#plan/demo-devon")


@app.route("/demo/recovery/student")
def demo_recovery_student():
    return _as(1003, "Devon Dogwood", "devon@example.org", student=True, to="/recovery")


@app.route("/demo/counseling")
def demo_counseling():
    p = flows_demo.COUNSELOR
    return _as(p["id"], p["name"], "casey@example.org", to="/counseling#students")


@app.route("/demo/eap")
def demo_eap():
    p = flows_demo.DEAN
    return _as(p["id"], p["name"], "morgan@example.org", to="/eap#all")


@app.route("/demo/scheduler")
def demo_scheduler():
    scheduler_demo.seed(app.extensions["request_store"])
    p = flows_demo.DEAN
    return _as(p["id"], p["name"], "morgan@example.org", admin=True, to="/scheduler")


@app.route("/demo/running")
def demo_running():
    """Running now with a schedule build on the server, course copies and a Drive handover that just finished."""
    from datetime import datetime, timedelta, timezone

    from insights import tasks

    scheduler_demo.seed(app.extensions["request_store"])
    st = app.extensions["request_store"]
    p = flows_demo.DEAN
    ago = lambda s: (datetime.now(timezone.utc) - timedelta(seconds=s)).isoformat(timespec="seconds")
    base = {"by": p["name"], "by_id": p["id"], "told": False, "seen": False, "message": "", "ended": "", "refs": []}
    st.put(tasks.COLL, "demo-build", {**base, "kind": "build", "title": "Schedule build: Seniors first", "link": "/scheduler/build",
                                      "state": "running", "stage": "Placing students in sections", "stage_at": ago(20),
                                      "done": 0, "total": 0, "unit": "", "limit": 300, "started": ago(140), "at": ago(5)})
    st.put(tasks.COLL, "demo-copy", {**base, "kind": "rollover", "title": "Copying 8 courses from earlier years", "link": "/rollover",
                                     "state": "running", "stage": "Canvas is copying", "stage_at": ago(300), "done": 3, "total": 8,
                                     "unit": "courses", "started": ago(300), "at": ago(4), "asked": ago(1)})
    st.put(tasks.COLL, "demo-drive", {**base, "kind": "drive", "title": "Handing on Drive files to hr@example.org", "link": "/retention",
                                      "state": "done", "stage": "", "stage_at": ago(60), "done": 2, "total": 2, "unit": "accounts",
                                      "started": ago(1800), "ended": ago(60), "at": ago(60), "told": True, "asked": ago(60),
                                      "message": "Drive files handed on for 2 of 2 accounts."})
    st.put(*tasks.JOB_SEEN, {"at": ago(3600)})
    return _as(p["id"], p["name"], "morgan@example.org", admin=True, to="/scheduler/build")


@app.route("/demo/scheduler-adjust")
def demo_scheduler_adjust():
    run_id = scheduler_demo.seed_build(app.extensions["request_store"])
    p = flows_demo.DEAN
    return _as(p["id"], p["name"], "morgan@example.org", admin=True,
               to=f"/scheduler/run/{run_id}/grid?panel=section:eng9-1")


@app.route("/demo/blackbaud")
def demo_blackbaud():
    blackbaud_demo.seed(app, fake)
    return _as(TEACHER_ID, "Avery Admin", "avery@example.org", admin=True, to="/blackbaud#setup")


def _rollover_seed():
    """Next year's courses in term 77, as Courses & rosters would make them, and last year's."""
    blackbaud_demo.seed(app, fake)
    if 9101 in fake.courses:
        return
    last = {"start_at": "2025-08-25T00:00:00Z", "end_at": "2026-06-10T00:00:00Z"}
    for cid, name, code, term in ((9001, "Chemistry", "CHEM", 66), (9002, "Algebra 1", "ALG1", 66),
                                  (9101, "Chemistry", "CHEM", 77), (9102, "Algebra 1", "ALG1", 77),
                                  (9103, "Spanish 2", "SPA2", 77), (9104, "Biology", "BIO", 77)):
        fake.courses[cid] = FakeCanvas.blank_course({"id": cid, "name": name, "course_code": code, "enrollment_term_id": term,
                                                     "workflow_state": "unpublished" if term == 77 else "available",
                                                     **(last if term == 66 else {"start_at": "2026-08-31T00:00:00Z",
                                                                                 "end_at": "2027-06-11T00:00:00Z"})})
        fake.courses[cid]["term"] = {"name": "2025-26" if term == 66 else "Full year", **({"start_at": last["start_at"]} if term == 66 else {})}
    fake.courses[9104]["assignments"] = [{"id": 1, "name": "Lab safety"}]
    from insights import rollover

    with app.app_context():
        st = app.extensions["request_store"]
        rollover.record_copy(9103, 8803, "Spanish 2 (2025-26)", 1, "dates moved from 2025-08-25 to 2026-08-31",
                             "Avery Admin", "rosters")


_year_seeded = []


@app.before_request
def _year_once():
    """Every demo page shows the year ribbon, so its dates are there from the first visit."""
    if _year_seeded:
        return
    _year_seeded.append(True)
    from datetime import datetime, timezone

    from insights import settings_store

    with app.app_context():
        _year_seed(datetime.now(timezone.utc).astimezone(planner_demo_tz()).date())
        settings_store.forget()


def _year_seed(today):
    """The year ribbon: terms as an admin's read keeps them, a few marked dates, and summatives across the year."""
    from datetime import date, timedelta

    from insights import settings_store, workload, year
    from scripts.planner_demo import STUDENTS

    y = today.year if today.month >= 8 else today.year - 1
    year.keep_terms([{"name": f"{y}-{str(y + 1)[2:]} Fall Semester", "start": f"{y}-08-26", "end": f"{y + 1}-01-23"},
                     {"name": f"{y}-{str(y + 1)[2:]} Spring Semester", "start": f"{y + 1}-01-26", "end": f"{y + 1}-06-12"}])
    marks = [{"name": "Thanksgiving break", "kind": "break", "start": f"{y}-11-23", "end": f"{y}-11-27"},
             {"name": "Winter break", "kind": "break", "start": f"{y}-12-21", "end": f"{y + 1}-01-01"},
             {"name": "Midterm exams", "kind": "exams", "start": f"{y + 1}-01-19", "end": f"{y + 1}-01-23"},
             {"name": "Spring break", "kind": "break", "start": f"{y + 1}-03-23", "end": f"{y + 1}-03-27"},
             {"name": "Final exams", "kind": "exams", "start": f"{y + 1}-06-08", "end": f"{y + 1}-06-12"},
             {"name": "Family conferences", "kind": "event", "start": f"{y}-10-16", "end": f"{y}-10-16"}]
    for m in marks:  # the demo's today is always a school day, so Home shows a full day sheet
        if m["kind"] == "break" and m["start"] <= today.isoformat() <= m["end"]:
            length = date.fromisoformat(m["end"]) - date.fromisoformat(m["start"])
            m["start"] = (today + timedelta(days=3)).isoformat()
            m["end"] = (today + timedelta(days=3) + length).isoformat()
    try:
        settings_store.save("admins", {"year_marks": marks}, "Demo")
    except Exception:  # noqa: BLE001
        pass
    st = app.extensions["request_store"]
    ids = [s["id"] for s in STUDENTS]
    first = date(y, 8, 31)
    items = []
    for w in range(40):
        monday = first + timedelta(weeks=w)
        n = (w * 7 + 3) % 5 + (3 if w in (7, 8, 19, 20, 33, 39) else 0)
        items += [{"id": 900 + w * 10 + i, "name": f"Week {w + 1} summative {i + 1}", "due": str(monday + timedelta(days=i % 5)), "group": ""} for i in range(n)]
    for q in range(4):  # a document a quarter, as courses would be
        part = [it for it in items if q * 100 <= it["id"] - 900 < (q + 1) * 100]
        st.put(workload.COURSES, str(7900 + q), {"course_id": 7900 + q, "name": f"Across the school, part {q + 1}", "code": "", "teacher_ids": [],
                                                 "teachers": [], "students": ids, "items": part})
    with app.test_request_context():  # as if read from Canvas just now, so Home doesn't read the fake Canvas over it
        st.put(*workload.META, {**workload.meta(), "limit": 3, "read_at": workload._now(), "by": "Avery Admin", "courses": 9})
    _periods_seed(today)


def _periods_seed(today):
    """Class times from the fake Blackbaud: Taylor's three classes and a full day for the demo's students,
    read once as Home would read them, so the day sheet and profiles show where everyone is."""
    from datetime import timedelta

    from insights import periods
    from tests.fake_sky import person, section

    blackbaud_demo.seed(app, fake)
    sky = app.extensions["sky"]
    kids = {"Maya": "mayao28", "Theo": "theol27", "Jordan": "jordane28", "Priya": "priyar29", "Sam": "samw30"}
    others = [  # (id, course, block, teacher, students)
        (801, "Algebra 2", "Block 1", ("Riley", "Advisor"), ["Jordan", "Maya"]),
        (802, "American Literature", "Block 4", ("Sam", "Rivera"), ["Jordan", "Priya"]),
        (803, "Biology", "Block 6", ("Morgan", "Lee"), ["Jordan", "Sam"]),
        (804, "Intensive: Design for Good", "Block 7", ("Avery", "Admin"), ["Jordan", "Theo", "Maya"]),
        (805, "Spanish 3", "Block 2", ("Ines", "Park"), ["Jordan", "Priya"]),
    ]
    have = {sec["section"]["id"] for sec in sky.sections}
    for sid, course, block, (tf, tl), studs in others:
        if sid not in have:
            roster = [person(7100 + sid, tf, tl, f"{tf.lower()}@example.org", leader=True)]
            roster += [person(5000 + i, k, "Student", kids[k] + "@example.org") for i, k in enumerate(studs)]
            sky.sections.append(section(sid, sid, course[:4].upper(), course, f"{course[:4].upper()}-1", 11, "1st Semester", roster))
        sky.blocks[sid] = block
    # A rotating schedule from the first of the month for three months: on A days the morning blocks come first,
    # on B days the afternoon ones do (today is always an A day, so Home's day sheet reads the same each visit).
    a_day = {"Block 1": ("08:15", "09:05"), "Block 2": ("09:15", "10:05"), "Block 3": ("10:20", "11:10"), "Block 4": ("11:20", "12:10"),
             "Block 5": ("13:00", "13:50"), "Block 6": ("14:00", "14:50"), "Block 7": ("15:00", "15:45")}
    b_day = {"Block 5": ("08:15", "09:05"), "Block 6": ("09:15", "10:05"), "Block 7": ("10:20", "11:10"), "Block 1": ("11:20", "12:10"),
             "Block 2": ("13:00", "13:50"), "Block 3": ("14:00", "14:50"), "Block 4": ("15:00", "15:45")}
    rooms = {"Block 1": "112", "Block 2": "204", "Block 3": "Lab 2", "Block 4": "118", "Block 5": "204", "Block 6": "Lab 1", "Block 7": "Studio"}
    meetings = []
    day = today.replace(day=1)
    while day < today + timedelta(days=90):
        if day.weekday() < 5 or day == today:
            times = a_day if (day - today).days % 2 == 0 else b_day
            for sid, block in sky.blocks.items():
                a, b = times[block]
                meetings.append({"section_id": sid, "block_name": block, "room_name": rooms[block],
                                 "meeting_date": day.isoformat() + "T00:00:00+00:00",
                                 "start_time": f"1900-01-01T{a}:00-08:00", "end_time": f"1900-01-01T{b}:00-08:00"})
        day += timedelta(days=1)
    sky.meetings = meetings
    with app.test_request_context():
        periods.read("Demo")


def _calendars_seed():
    """Class calendars switched on: the fake Blackbaud's rotating schedule (see _periods_seed), colour rules, and
    a run into a fake Google Calendar (the demo has no Google), so the page shows a real result and "Try it on one
    person" works."""
    from datetime import date, timedelta

    import requests

    from insights import class_calendars as cc
    from tests.fake_calendar import CALENDAR_HOST, FakeCalendar

    st = app.extensions["request_store"]
    if not getattr(cc, "_demo", False):
        session_ = requests.Session()
        session_.mount(CALENDAR_HOST, FakeCalendar())

        class Auth:
            def delegated_token(self, subject, scope):
                return f"tok-{subject}-demo"

        class DemoCalendar(cc.Calendar):
            def __init__(self, http, auth, email, sleep=None, pace=None):
                super().__init__(session_, Auth(), email, sleep, pace)
        cc.Calendar, cc._demo = DemoCalendar, True
    today = date.today()
    _periods_seed(today)
    sky = app.extensions["sky"]
    # The Academic Master Schedule: each block's times on each day, as the meetings above have them.
    days: dict = {}
    for m in sky.meetings:
        b = {"block": m["block_name"], "start_time": m["start_time"][11:16], "end_time": m["end_time"][11:16]}
        days.setdefault(m["meeting_date"][:10], {"calendar_day": m["meeting_date"][:10] + "T00:00:00", "offering_type": 1, "blocks": []})
        if b not in days[m["meeting_date"][:10]]["blocks"]:
            days[m["meeting_date"][:10]]["blocks"].append(b)
    sky.master = list(days.values())
    if not (st.get(*cc.CONFIG) or {}).get("on"):
        st.put(*cc.CONFIG, {**cc.DEFAULTS, "on": True, "types": [1], "until": (today + timedelta(days=89)).isoformat(),
                            "rules": [{"match": "ASB", "color": "5", "hex": ""}, {"match": "Class Meeting", "color": "5", "hex": ""},
                                      {"match": "Block 1", "color": "7", "hex": "#006272"}, {"match": "Block 2", "color": "7", "hex": "#006272"},
                                      {"match": "Block 3", "color": "7", "hex": "#006272"}, {"match": "Block 4", "color": "6", "hex": "#ff6a13"},
                                      {"match": "Block 5", "color": "6", "hex": "#ff6a13"}, {"match": "Block 6", "color": "6", "hex": "#ff6a13"},
                                      {"match": "Lunch", "color": "8", "hex": ""}]})
        cc.run(app, mode="full", task=0, tasks=1, execution="demo")


@app.route("/demo/calendars-running")
def demo_calendars_running():
    """Class calendars with a big run part way through, as the page shows it."""
    from insights import class_calendars as cc

    _calendars_seed()
    st = app.extensions["request_store"]
    st.put(*cc.LIVE, {"execution": "demo-big", "mode": "full", "tasks": 2, "started": cc._now(), "by": "Avery Admin",
                      "by_id": TEACHER_ID, "finished": [], "told": False})
    for t, done in ((0, 61), (1, 57)):
        st.put(cc.PROGRESS, f"t{t}", {"execution": "demo-big", "task": t, "phase": "writing", "total": 104, "done": done,
                                      "people": 208, "made": done * 31, "changed": 4, "removed": 1, "errors": 0, "at": cc._now()})
    return _as(TEACHER_ID, "Avery Admin", "avery@example.org", admin=True, to="/class-calendars")


@app.route("/demo/calendars")
def demo_calendars():
    """Class calendars: on, with a run's result, colour rules, and trying it on one person."""
    _calendars_seed()
    return _as(TEACHER_ID, "Avery Admin", "avery@example.org", admin=True, to="/class-calendars")


def _calendar_seed():
    """A read of every course's major work, as an admin's visit would make."""
    from datetime import date, timedelta

    from insights import workload
    from scripts.planner_demo import STUDENTS

    st = app.extensions["request_store"]
    for s in STUDENTS:
        d = st.get("planner_students", str(s["id"])) or {}
        if not d:
            st.put("planner_students", str(s["id"]), {"student_id": s["id"], "name": s["name"], "email": s["email"]})
    ids = [s["id"] for s in STUDENTS]
    t = date.today() + timedelta(days=(7 - date.today().weekday()) if date.today().weekday() >= 5 else 0)
    monday = t - timedelta(days=t.weekday())
    plan = [("Algebra 1", [TEACHER_ID], ids[:5], [(2, "Unit 3 test"), (9, "Systems project"), (16, "Quiz: inequalities")]),
            ("Chemistry", [TEACHER_ID], ids[:4], [(2, "Lab report: reaction rates"), (11, "Unit 4 test")]),
            ("English 10", [77], ids, [(2, "Essay: The Things They Carried"), (8, "Socratic seminar")]),
            ("World History", [78], ids[1:], [(4, "DBQ essay"), (9, "Unit test: revolutions"), (18, "Research paper")]),
            ("Spanish 2", [79], ids[2:], [(9, "Oral exam"), (15, "Chapter 5 test")])]
    for n, (name, teachers, students, items) in enumerate(plan):
        tnames = {TEACHER_ID: "Taylor Teacher", 77: "Jordan Price", 78: "Sam Ortiz", 79: "Ines Park"}
        st.put(workload.COURSES, str(7000 + n), {"course_id": 7000 + n, "name": name, "code": "", "teacher_ids": teachers,
                                                 "teachers": [{"id": t, "name": tnames.get(t, "")} for t in teachers], "students": students,
                                                 "items": [{"id": i, "name": t, "due": str(monday + timedelta(days=d)), "group": ""}
                                                           for i, (d, t) in enumerate(items)]})
    with app.test_request_context():
        st.put(*workload.META, {"limit": 3, "read_at": workload._now(), "by": "Avery Admin", "courses": len(plan)})


def _support_seed():
    """Student support's weekly meeting (open, with a decision and an ask to an advisor) and a round of
    accommodations for teachers to read, from attendance lines, a support plan and differentiation tags."""
    from datetime import date, datetime, timedelta, timezone

    from insights import accommodation_tags as at, meetings, settings_store
    from scripts.planner_demo import STUDENTS

    _seed_curriculum()   # the demo's students first, so notes and tags find them
    _calendar_seed()
    st = app.extensions["request_store"]
    ids = {s["name"].split()[0]: s["id"] for s in STUDENTS}
    now = datetime.now(timezone.utc).isoformat()
    st.put("class_attendance", str(ids["Maya"]), {
        "student_id": ids["Maya"], "name": "Maya Okafor", "flags": {"chem": {"at": now}},
        "classes": [{"key": "chem", "course": "Chemistry", "term": "1st Semester", "level": "alert", "alert": 6, "watch": 4,
                     "absent": 4, "excused": 2, "tardy": 1}]})
    st.put("class_attendance", str(ids["Priya"]), {
        "student_id": ids["Priya"], "name": "Priya Raman", "flags": {"hist": {"at": now}},
        "classes": [{"key": "hist", "course": "World History", "term": "Full Year", "level": "watch", "alert": 12, "watch": 8,
                     "absent": 6, "excused": 3, "tardy": 2}]})
    st.put(at.COLLECTION, at.CATALOG, {"tags": [{"key": "ext", "label": "DTS Managed 1: Ac: Time and a half"}, {"key": "sep", "label": "DTS Managed 1: Ac: Oral Instructions / Lock Screen allowed on Tests"},
                                                {"key": "notes", "label": "DTS Managed 1: Ac: Laptop Always Permitted for Notes / Writing"}, {"key": "seat", "label": "DTS Managed 1: Ac: Headphones / Ear Filters Permitted"},
                                                {"key": "club", "label": "Robotics club"},
                                                {"key": "ef-emo", "label": "DTS Managed 2: EF: Emotional Control (rejection-sensitive, reactivity out of scale for situation, blame shifting, extreme expressions of anxiety, anger, sadness, happiness)"},
                                                {"key": "ctx", "label": "DTS Managed 2: Ctx: Additional Context - Consult the learning specialist"}], "read_at": time.time(), "read_by": "Avery Admin"})
    st.put(at.COLLECTION, at.HOLDERS, {"students": {str(ids["Maya"]): ["ext", "seat"], str(ids["Jordan"]): ["ext", "sep", "notes"],
                                                    str(ids["Sam"]): ["notes", "club"]}, "read_at": time.time(), "read_by": "Avery Admin"})
    blackbaud_demo.seed(app, fake)   # official notes come from a Blackbaud list
    sky = app.extensions["sky"]
    when = lambda n: (date.today() - timedelta(days=n)).strftime("%m/%d/%Y 10:15 AM")  # noqa: E731
    note = lambda who, kind, by, n, subj, text: {"Student Email": f"{who}@example.org", "Note Type": kind, "Author": by,  # noqa: E731
                                                 "Note Date": when(n), "Subject": subj, "Note": text}
    sky.lists = {**getattr(sky, "lists", {}), 702: {"name": "Official notes (this year)", "rows": [
        note("jordane28", "Academic Concern", "Taylor Teacher", 3, "Algebra 1: quiz retakes", "Jordan has missed two quiz retakes and hasn't come to office hours. Asked him to sign up for Thursday."),
        note("jordane28", "Behavioral Concern", "Sam Rivera", 6, "American Literature: phone in class", "Third reminder this week about the phone during discussion. Spoke with him after class."),
        note("jordane28", "Learning Support Update", "Morgan Dean", 9, "Extended time confirmed", "Updated plan from the evaluation: 1.5x time on tests and a copy of class notes."),
        note("jordane28", "Kudos", "Ines Park", 4, "Spanish 3 presentation", "Jordan's presentation on Oaxaca was the best in the class."),
        note("jordane28", "Medical Update", "Nurse Nora", 2, "Medical", "Left out of Insights."),
        note("mayao28", "Academic Concern", "Taylor Teacher", 5, "Chemistry: missing labs", "Two lab reports missing since the absence."),
        note("priyar29", "Kudos", "Sam Ortiz", 8, "History debate", "Led her team brilliantly."),
    ]}}
    st.put("app_meta", "official_notes", {"list_id": 702, "name": "Official notes (this year)", "columns": {},
                                          "groups": {"Academic Concern": "academic", "Behavioral Concern": "behavioral",
                                                     "Learning Support Update": "learning", "Kudos": "kudos", "Medical Update": "medical"}})
    with app.test_request_context():
        from insights import notes

        try:
            notes.read()
        except Exception:  # noqa: BLE001
            pass
        if not st.query(meetings.MEETINGS, "status", "==", "open"):
            st.put(*meetings.META, {"queue": [{"sid": ids["Theo"], "name": "Theo Lindqvist", "note": "Seemed withdrawn in advisory this week",
                                               "by": "Riley Advisor", "at": now}], "carry": [], "last_closed_at": "", "tags": {}})
            items = [{**g, "decision": "", "discussed": False} for g in meetings.gather(date.today())]
            for it in items:
                if it["name"] == "Maya Okafor":
                    it["decision"] = "Riley to call home about Chemistry; check in again next week."
                    it["discussed"] = True
            mid = st.create(meetings.MEETINGS, {"date": date.today().isoformat(), "status": "open", "items": items,
                                                "started_by": "Morgan Dean", "started_at": now})
            st.put(*meetings.META, {"queue": [], "carry": [], "last_closed_at": "", "tags": {}})
            maya = next((it for it in items if it["name"] == "Maya Okafor"), None)
            if maya:
                st.create(meetings.ASKS, {"meeting_id": mid, "meeting_date": date.today().isoformat(), "sid": maya["sid"],
                                          "student_name": "Maya Okafor", "to_id": flows_demo.ADVISOR["id"], "to_name": flows_demo.ADVISOR["name"],
                                          "text": "Call home about Chemistry attendance and let us know how it went.",
                                          "due": (date.today() + timedelta(days=2)).isoformat(), "status": "open",
                                          "created_by": "Morgan Dean", "created_by_id": flows_demo.DEAN["id"], "created_at": now})
        from insights import accommodations

        cfg = accommodations.config()
        if not cfg.get("round"):
            st.put(*accommodations.CONFIG, {"tags": ["ext", "notes", "sep", "seat"],
                                            "round": {"id": "demo-fall", "name": "Second semester", "due": (date.today() + timedelta(days=5)).isoformat(),
                                                      "started_at": now, "by": "Morgan Dean"}})
        try:  # extended time from its tag, so Patterns can see who has it but doesn't book
            acc = settings_store.school().accommodations
            if acc and not settings_store.school().accommodation_tags:
                settings_store.save("requests", {"accommodation_tags": [{"key": "ext", "label": "Extended time (1.5x)", "as": acc[0]}]}, "Demo")
        except Exception:  # noqa: BLE001
            pass
        settings_store.forget()


@app.route("/demo/meetings")
def demo_meetings():
    _support_seed()
    p = flows_demo.DEAN
    return _as(p["id"], p["name"], "morgan@example.org", admin=True, to="/meetings")


@app.route("/demo/meetings/advisor")
def demo_meetings_advisor():
    _support_seed()
    p = flows_demo.ADVISOR
    return _as(p["id"], p["name"], "riley@example.org", to="/meetings")


@app.route("/demo/accommodations")
def demo_accommodations():
    _support_seed()
    p = flows_demo.DEAN
    return _as(p["id"], p["name"], "morgan@example.org", admin=True, to="/accommodations")


@app.route("/demo/accommodations/teacher")
def demo_accommodations_teacher():
    _support_seed()
    return _as(TEACHER_ID, "Taylor Teacher", "taylor@example.org", to="/accommodations")


def _runbook_seed():
    """The usual duties, with owners, one done and one coming due."""
    from datetime import date, datetime, timedelta, timezone

    from insights import runbook

    st = app.extensions["request_store"]
    if st.all(runbook.DUTIES):
        return
    avery, morgan = {"id": TEACHER_ID, "name": "Avery Admin"}, flows_demo.DEAN
    owners = {"/settings/admins/sec-dates-on-the-year-ribbon": [avery], "/blackbaud": [avery], "/rollover": [avery],
              "/course-setup": [avery], "/accommodations": [morgan], "/records": [morgan], "/scheduler": [morgan],
              "/settings/planner/advisees": [morgan], "/support/reports": [morgan], "/evals": [morgan], "/blackbaud/term": [avery],
              "/settings/admins/former": [avery]}
    now = datetime.now(timezone.utc).isoformat()
    for m, d, t, link in runbook.STARTER:
        st.create(runbook.DUTIES, {"title": t, "notes": "", "month": m, "day": d, "owners": owners.get(link, []), "lead_days": 7,
                                   "link": link, "created_by": "Avery Admin", "created_at": now})
    soon = date.today() + timedelta(days=4)
    st.create(runbook.DUTIES, {"title": "Send families the second-semester calendar", "notes": "From the year ribbon's dates; Maggie formats it.",
                               "month": soon.month, "day": soon.day, "owners": [avery], "lead_days": 7, "link": "",
                               "created_by": "Avery Admin", "created_at": now})
    with app.test_request_context():
        label = runbook.year_label(date.today())
        for d in st.all(runbook.DUTIES):
            if d["title"].startswith(("Mark the year's", "Check Canvas's courses", "Copy last year's")):
                st.put(runbook.DONE, f"{d['id']}_{label}", {"duty_id": d["id"], "year": label, "by": "Avery Admin", "at": now, "note": ""})


@app.route("/demo/runbook")
def demo_runbook():
    _runbook_seed()
    return _as(TEACHER_ID, "Avery Admin", "avery@example.org", admin=True, to="/runbook")


@app.route("/demo/handover")
def demo_handover():
    _support_seed()
    _runbook_seed()
    p = flows_demo.ADVISOR
    return _as(TEACHER_ID, "Avery Admin", "avery@example.org", admin=True, to=f"/handover?from={p['id']}&name=Riley%20Advisor")


def _accounts_seed():
    """A finished accounts check (with Google set up) and a few changes Insights made in Canvas and Blackbaud."""
    from datetime import datetime, timedelta, timezone

    from insights import accounts, outside

    st = app.extensions["request_store"]
    now = datetime.now(timezone.utc)
    rows = [
        {"name": "Quinn Newcomer", "email": "quinn@example.org", "kind": "student", "findings": ["no_canvas", "no_google"], "canvas": False, "google": "none", "unit": ""},
        {"name": "Ava Graduate", "email": "avag26@example.org", "kind": "", "findings": ["left_canvas", "left_google"], "canvas": True, "google": "active", "unit": "/Students/Class of 2026"},
        {"name": "Robin Visiting", "email": "robin.visiting@example.org", "kind": "staff", "findings": ["no_canvas"], "canvas": False, "google": "active", "unit": "/Staff"},
        {"name": "Sam Whitaker", "email": "samw30@example.org", "kind": "student", "findings": ["google_suspended"], "canvas": True, "google": "suspended", "unit": "/Students/Class of 2030"},
        {"name": "Lee Former", "email": "lee.former@example.org", "kind": "", "findings": ["left_google"], "canvas": False, "google": "active", "unit": "/Staff"},
    ]
    st.put(*accounts.CONFIG, {"google_admin": "it@example.org", "staff_roles": ["Faculty", "Staff"]})
    st.put(*accounts.LAST, {"at": (now - timedelta(hours=2)).isoformat(timespec="seconds"), "by": "Avery Admin", "rows": rows,
                            "counts": {k: sum(1 for r in rows if k in r["findings"]) for k in accounts.FINDINGS},
                            "people": 132, "canvas": 141, "google": 168})
    if not st.all(outside.LOG):
        log = [(26, "canvas", "Enrolled Taylor Teacher as a teacher (section 501)", "Avery Admin", "Hand over work", "/handover"),
               (50, "canvas", "Made a course: 2026-27 Spring Statistics", "Avery Admin", "Courses & rosters", "/blackbaud/rosters"),
               (51, "canvas", "Enrolled Maya Okafor as a student (section 961)", "Avery Admin", "Courses & rosters", "/blackbaud/rosters"),
               (75, "canvas", "Copied content into Chemistry", "Taylor Teacher", "Course rollover", "/rollover"),
               (120, "blackbaud", "Recorded a planned absence in Blackbaud's attendance", "Taylor Teacher", "Requests", "/requests"),
               (300, "canvas", "Made an enrollment inactive in Fall Robotics", "Avery Admin", "End of term", "/blackbaud/term"),
               (1400, "canvas", "Added a Canvas calendar event", "Nightly job", "Insights", "")]
        for mins, system, what, by, area, href in log:
            st.create(outside.LOG, {"at": (now - timedelta(minutes=mins)).isoformat(timespec="seconds"), "system": system, "method": "",
                                    "path": "", "what": what, "by": by, "by_id": 0, "area": area, "href": href})


@app.route("/demo/patterns")
def demo_patterns():
    _support_seed()
    p = flows_demo.DEAN
    return _as(p["id"], p["name"], "morgan@example.org", admin=True, to="/patterns")


@app.route("/demo/accounts")
def demo_accounts():
    _accounts_seed()
    return _as(TEACHER_ID, "Avery Admin", "avery@example.org", admin=True, to="/accounts")


def _lifecycle_seed():
    """A plan after a check with Google set up: people joining, leaving and held, and the lists."""
    from datetime import date, datetime, timedelta, timezone

    from insights import lifecycle

    st = app.extensions["request_store"]
    now = datetime.now(timezone.utc)
    today = date.today()
    st.put(*lifecycle.CONFIG, {**lifecycle.DEFAULTS, "google_on": True, "google_admin": "it@example.org", "domain": "example.org",
                               "student_groups": ["students@example.org"], "class_groups": "class-of-{year}@example.org",
                               "staff_groups": ["staff@example.org"], "never": ["office@example.org", "forms@example.org"],
                               "automatic": {**lifecycle.DEFAULTS["automatic"], "google_groups": True, "google_signatures": True},
                               "signatures_on": True, "signature_staff": "{name}\n{title}, {school}\n{phone}",
                               "staff_calendars": ["events@example.org"], "drives_on": True, "handover_to": "archive@example.org"})
    q = {"name": "Quinn Newcomer", "first": "Quinn", "last": "Newcomer", "kind": "student", "bb_id": "5101", "year": "2030",
         "email": "quinn.newcomer30@example.org"}
    r = {"name": "Robin Visiting", "first": "Robin", "last": "Visiting", "kind": "staff", "bb_id": "6101", "year": "", "email": "robin.visiting@example.org"}
    a = {"name": "Ava Graduate", "first": "Ava", "last": "Graduate", "kind": "student", "bb_id": "4101", "year": "2026", "email": "avag26@example.org"}
    s = {"name": "Sam Sub", "first": "Sam", "last": "Sub", "kind": "staff", "bb_id": "6102", "year": "", "email": "sam.sub@example.org"}
    # A new 9th grader enrolled for next year, counted from August 1 (Jonah's joining checklist ticks from this).
    nxt = today.year if (today.month, today.day) >= (8, 1) else today.year - 1
    j = {"name": "Jonah Ellis", "first": "Jonah", "last": "Ellis", "kind": "student", "bb_id": "5201", "year": str(nxt + 4),
         "email": f"jonah.ellis{str(nxt + 4)[-2:]}@example.org", "incoming": f"{nxt}-{str(nxt + 1)[-2:]}"}
    soon = (today + timedelta(days=9)).isoformat()

    def act(p, system, verb, target="", due="", auto="", why="", **x):
        return lifecycle._act(system, verb, {**p, "key": p["email"]}, target=target, due=due, auto=auto, why=why, **x)

    actions = [act(q, "google", "create", "/Students/2030", auto="google_create", why="In the school's records, with no Google account."),
               act(q, "google", "group_add", "students@example.org", auto="google_groups", why="The school's rules put them in this group."),
               act(q, "google", "group_add", "class-of-2030@example.org", auto="google_groups", why="The school's rules put them in this group."),
               act(q, "blackbaud", "email", q["email"], why="Blackbaud has no email for them; this is the one their account has (or will have)."),
               act(j, "google", "create", f"/Students/{j['year']}", auto="google_create",
                   why=f"Enrolled in Blackbaud for {j['incoming']}, with no Google account."),
               act(j, "google", "group_add", f"class-of-{j['year']}@example.org", auto="google_groups", why="The school's rules put them in this group."),
               act(r, "google", "create", "/Staff", auto="google_create", why="In the school's records, with no Google account."),
               act(a, "google", "suspend", "", due=(today - timedelta(days=2)).isoformat(), auto="google_suspend", why="Not in the school's records since June 20."),
               act(a, "google", "group_remove", "students@example.org", auto="google_groups", why="Left: no longer in the school's groups."),
               act(s, "google", "suspend", "", due=soon, auto="google_suspend", why="Their end date."),
               act(q, "door", "arrive", why="New in the school's records."), act(q, "signin", "arrive", why="New in the school's records."),
               act(a, "door", "leave", why="Not in the school's records since June 20."), act(a, "signin", "leave", why="Not in the school's records since June 20."),
               act(r, "gmail", "signature", "from the school's template", auto="google_signatures", why="Their signature isn't the school's template.",
                   html="Robin Visiting<br>Visiting teacher, Demo School", fp="sig1"),
               act(r, "calendar", "calendar_add", "events@example.org", auto="google_calendars", why="The school adds this calendar to everyone's list."),
               lifecycle._act("drive", "drive_create", {"name": "Algebra 1 ALG1-2 2026-27", "kind": "class", "key": "601"},
                              target="Algebra 1 ALG1-2 2026-27", auto="google_drives", lead="601", year="2026-27",
                              why="1 teacher and 18 students in Blackbaud; no shared drive yet.",
                              members=[["tara@example.org", "organizer"]]),
               act(s, "google", "transfer", "archive@example.org", due=soon, auto="google_transfer", why="Left: their Drive files go to archive@example.org.")]
    actions[8]["done"] = {"at": (now - timedelta(hours=9)).isoformat(timespec="seconds"), "by": "Accounts job", "auto": True}
    st.put(*lifecycle.PLAN, {"at": (now - timedelta(minutes=20)).isoformat(timespec="seconds"), "by": "Avery Admin", "people": 132,
                             "incoming": 1, "google": 168, "jumpcloud": None, "actions": actions, "notes": [], "halted": "",
                             "counts": lifecycle._counts(actions, today)})
    st.put(lifecycle.PEOPLE, s["email"], {"name": s["name"], "kind": "staff", "first_seen": "2026-01-05", "end_date": soon})


def _admits_seed():
    from datetime import datetime, timedelta, timezone

    from insights import admits

    st = app.extensions["request_store"]
    now = datetime.now(timezone.utc)
    st.put(*admits.CONFIG, {**admits.config(), "checklist": "Enrollment Checklist 27-28", "host_id": admits.GENERATED})
    st.put(*admits.KEY_DOC, {"sealed": admits._box().seal({"key": "demo"}), "by": "Avery Admin", "at": now.isoformat(timespec="seconds")})
    rows = [{"ravenna_id": "101", "name": "Maya Okafor", "grade_n": 9, "grade": "9th", "host_id": "311103", "status": "new", "blackbaud": "", "decided": "2027-02-19"},
            {"ravenna_id": "102", "name": "Theo Lindqvist", "grade_n": 9, "grade": "9th", "host_id": "311102", "status": "new", "blackbaud": "", "decided": "2027-02-19"},
            {"ravenna_id": "103", "name": "Priya Raman", "grade_n": 10, "grade": "10th", "host_id": "", "status": "check", "blackbaud": "P-883", "decided": "2027-02-19"},
            {"ravenna_id": "104", "name": "Jonah Ellis", "grade_n": 9, "grade": "9th", "host_id": "311101", "status": "in_blackbaud", "blackbaud": "", "bb_id": "5201", "decided": "2027-02-19"},
            {"ravenna_id": "105", "name": "Wren Castillo", "grade_n": 11, "grade": "11th", "host_id": "293101", "status": "withdrew", "blackbaud": "", "decided": "2027-02-19"}]
    for r in rows:
        if r["host_id"]:
            st.put(admits.IDS, r["ravenna_id"], {"bb": r["host_id"], "at": now.isoformat(timespec="seconds"), "by": "Accounts job"})
    st.put(*admits.LAST, {"at": (now - timedelta(hours=1)).isoformat(timespec="seconds"), "by": "Accounts job", "rows": rows,
                          "counts": {k: sum(1 for r in rows if r["status"] == k) for k in admits.STATUS}, "fresh": [], "newly_withdrawn": []})
    # Joining checklists already started for two of them; Wren has since withdrawn in Ravenna.
    from insights import transitions

    if not any(d.get("ravenna_id") for d in st.all(transitions.CASES)):
        for rid, name, grade, school, gone in (("104", "Jonah Ellis", 9, "Lakewood Middle School", False),
                                                ("105", "Wren Castillo", 11, "Northgate High School", True)):
            st.create(transitions.CASES, {
                "kind": "arrival", "student_id": 0, "student_name": name, "date": f"{now.year if now.month < 9 else now.year + 1}-09-02",
                "note": "", "reason": "", "grade": grade, "status": "open", "ticks": {}, "ravenna_id": rid, "from_school": school,
                "start_of_year": True, "created_at": now.isoformat(timespec="seconds"), "created_by": "Avery Admin", "created_by_id": TEACHER_ID,
                **({"withdrew_at": now.isoformat(timespec="seconds")} if gone else {}),
                "history": [{"at": now.isoformat(timespec="seconds"), "by": "Avery Admin",
                             "what": "Started the joining checklist from New students from Ravenna"}]})


def _retention_seed():
    from datetime import datetime, timedelta, timezone

    from insights import retention

    st = app.extensions["request_store"]
    now = datetime.now(timezone.utc)
    cfg = retention.config()
    cfg["reviews"] = {"slack": {"at": (now - timedelta(days=40)).isoformat(timespec="seconds"), "by": "Avery Admin"}}
    st.put(*retention.CONFIG, cfg)
    findings = [
        {"rule": "former_accounts", "level": "act", "count": 2, "text": "2 suspended accounts past 365 days.",
         "items": [{"email": "lee.former@example.org", "name": "Lee Former", "id": "1", "days": 512, "how": "suspended", "transfer": ""},
                   {"email": "avag24@example.org", "name": "Ava Graduate", "id": "2", "days": 433, "how": "last signed in",
                    "transfer": (now - timedelta(days=3)).isoformat(timespec="seconds")}]},
        {"rule": "dormant", "level": "review", "count": 1, "text": "1 active account unused for 180 days or more.",
         "items": [{"email": "robotics.kiosk@example.org", "name": "Robotics Kiosk", "days": 240, "how": "last signed in"}]},
        {"rule": "insights_students", "level": "ok", "count": 0, "items": [], "href": "/settings/former",
         "text": "No former student's records in Insights are past 730 days."},
        {"rule": "requests", "level": "act", "count": 1, "href": "/settings/requests",
         "text": "Insights keeps every planned absence and booking (\"how long requests are kept\" is 0). Set it to 730 days in Settings → Requests to match the policy."},
        {"rule": "history", "level": "ok", "count": 0, "text": "No history entries are older than 730 days."},
    ] + retention._reviews_part(cfg, datetime.now(timezone.utc).date())
    st.put(*retention.LAST, {"at": (now - timedelta(minutes=30)).isoformat(timespec="seconds"), "by": "Avery Admin", "findings": findings,
                             "problems": [], "counts": {lvl: sum(1 for f in findings if f["level"] == lvl) for lvl in ("act", "review", "ok", "setup")}})


@app.route("/demo/lifecycle")
def demo_lifecycle():
    blackbaud_demo.seed(app, fake)      # so Setup offers new students before their first day
    _accounts_seed()
    _lifecycle_seed()
    return _as(TEACHER_ID, "Avery Admin", "avery@example.org", admin=True, to="/lifecycle")


def _advisory_seed():
    """Next year's advisories: about seventy returning students in grades 10 to 12 with their advisors, ten new
    9th graders from Ravenna, and a few students with support plans."""
    from datetime import date, datetime, timezone

    from insights import admits, eap, planner
    from insights import settings_store as ss

    st = app.extensions["request_store"]
    if st.get("app_meta", "advisory_demo"):
        return
    _admits_seed()
    firsts = ["Ava", "Liam", "Noor", "Mateo", "Zoe", "Kai", "Lena", "Omar", "Iris", "Jude", "Maya", "Ezra", "Sana", "Theo", "Ruby",
              "Leo", "Nia", "Felix", "Ada", "Milo", "Hana", "Owen", "Isla", "Ravi", "Cleo", "Arlo", "June", "Silas", "Tess", "Emil"]
    lasts = ["Nguyen", "Okafor", "Lindqvist", "Garcia", "Haddad", "Kim", "Moreau", "Patel", "Reyes", "Sato", "Torres", "Walsh",
             "Abebe", "Bauer", "Chen", "Dubois", "Ellis", "Fischer", "Gupta", "Hughes", "Ito", "Jensen", "Khan", "Lopez"]
    advisors = ADVISORY_ADVISORS
    today = date.today()
    with app.test_request_context():
        this = planner.year_of(today)
        spring_next = this + 2                       # next school year's 12th graders graduate this spring
        amap, sid, n = {}, 8000, 0
        # Next year's grades 10, 11 and 12, two advisories each (this year's 9th, 10th and 11th).
        for grade, pair in ((10, advisors[0:2]), (11, advisors[2:4]), (12, advisors[4:6])):
            class_of = spring_next + 12 - grade
            for i in range(23 if grade == 10 else 22):
                name = f"{firsts[n % len(firsts)]} {lasts[(n * 7) % len(lasts)]}"
                n += 1
                sid += 1
                # One current course with this school year's dates, in the shape the 4-year planner keeps.
                st.put(planner.STUDENTS, str(sid), {"student_id": sid, "name": name, "email": f"s{sid}@example.org", "class_of": class_of,
                                                    "history": [{"course_id": 9000 + grade, "code": "ADV", "name": "Advisory", "term": "Full year",
                                                                 "start": f"{this}-08-25", "end": f"{this + 1}-06-15", "completed": False}]})
                if not (grade == 11 and i == 21):      # one 11th grader has no advisor yet
                    a = pair[0] if i % 2 == 0 else pair[1]
                    amap[str(sid)] = [{"id": a[0], "name": a[1]}]
        st.put(planner.META, "advisees", {"map": amap})
        for k in (8003, 8030, 8031, 8050):
            st.create(eap.CASES, {"student_id": k, "student_name": "", "status": "open", "created_at": datetime.now(timezone.utc).isoformat()})
        last = st.get(*admits.LAST)
        extra = [(201 + i, f"{firsts[(i * 5 + 3) % len(firsts)]} {lasts[(i * 3 + 11) % len(lasts)]}") for i in range(7)]
        last["rows"] = last["rows"] + [{"ravenna_id": str(r), "name": nm, "grade_n": 9, "grade": "9th", "host_id": f"92{r}", "status": "new",
                                        "blackbaud": "", "decided": "2027-02-19"} for r, nm in extra]
        st.put(*admits.LAST, last)
        st.put("app_meta", "advisory_demo", {"at": datetime.now(timezone.utc).isoformat()})


ADVISORY_ADVISORS = [(9101, "Jordan Price"), (9102, "Sam Ortiz"), (9103, "Ines Park"), (9104, "Rowan Hale"), (9105, "Morgan Lee"),
                     (9106, "Dana Whitfield"), (9107, "Chris Bell"), (9108, "Alex Romero")]


@app.route("/demo/advisory")
def demo_advisory():
    from insights import settings_store as ss

    _advisory_seed()
    resp = _as(TEACHER_ID, "Avery Admin", "avery@example.org", admin=True, to="/advisory")
    # Signing in seeds the curriculum demo's advisors; the advisory demo's join them.
    have = {p["id"]: p for p in ss.editors("advisors")}
    ss.save_editors("advisors", list(have.values()) + [{"id": i, "name": n} for i, n in ADVISORY_ADVISORS if i not in have], "Demo")
    # Started, so the tour and the quality check see the board (Start is one button before it).
    from insights import advisory

    label = advisory.years()[0]
    if not advisory.plan(label)["groups"]:
        advisory.start(label, "Avery Admin")
    return resp


@app.route("/demo/admits")
def demo_admits():
    _admits_seed()
    _lifecycle_seed()       # so Joining, step by step shows Jonah's Google account ready to make
    return _as(TEACHER_ID, "Avery Admin", "avery@example.org", admin=True, to="/admits")


@app.route("/demo/joining")
def demo_joining():
    """Jonah's joining checklist from Ravenna: in Blackbaud, and his Google account ready to make."""
    from insights import transitions

    _admits_seed()
    _lifecycle_seed()
    jonah = next(d for d in app.extensions["request_store"].all(transitions.CASES) if d.get("ravenna_id") == "104")
    return _as(TEACHER_ID, "Avery Admin", "avery@example.org", admin=True, to=f"/transitions/case/{jonah['id']}")


@app.route("/demo/summer")
def demo_summer():
    """The new school year's guided run: terms ready to make, accounts waiting, advisories started."""
    blackbaud_demo.seed(app, fake)
    _admits_seed()
    _lifecycle_seed()
    _advisory_seed()
    return _as(TEACHER_ID, "Avery Admin", "avery@example.org", admin=True, to="/summer")


def _png(w, h, paint):
    """A small PNG drawn pixel by pixel (paint(x, y) gives (r, g, b), or (r, g, b, a) for see-through corners), so
    the demo needs no image library."""
    import struct
    import zlib

    alpha = len(paint(0, 0)) == 4
    raw = b"".join(b"\x00" + b"".join(bytes(paint(x, y)) for x in range(w)) for y in range(h))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6 if alpha else 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


# What Google's directory would say about a few demo staff, for signature previews (the demo has no Google).
DEMO_DIRECTORY = {"avery@example.org": {"title": "Assistant Head of School for Operations", "department": "Administration",
                                        "phone": "(206) 555-0142", "unit": "/Staff/Faculty"},
                  "sam.sub@example.org": {"title": "Substitute Teacher", "phone": "(206) 555-0177", "unit": "/Staff"}}


def _avatar(skin, shirt, bg, round_):
    """A made-up headshot: a head and shoulders on a soft background, square or round."""
    def paint(x, y):
        r = 120
        if round_ and (x - r) ** 2 + (y - r) ** 2 > r * r:
            return (0, 0, 0, 0)
        if (x - 120) ** 2 + (y - 96) ** 2 <= 46 ** 2:
            c = skin
        elif y > 150 and (x - 120) ** 2 / 95 ** 2 + (y - 250) ** 2 / 100 ** 2 <= 1:
            c = shirt
        else:
            c = bg
        return (*c, 255) if round_ else c
    return _png(240, 240, paint)


def _signatures_seed():
    """Email signatures designed: The Downtown School's layout (photo and logo beside a line, name in orange,
    labelled links, the school's address and icons) for faculty, a simple one for staff, a pasted one for students,
    a campaign on now, and photos for two people."""
    from datetime import date, timedelta

    from insights import signatures as sg

    st = app.extensions["request_store"]
    if not getattr(sg, "_demo_directory", False):
        real = sg._directory_person

        def with_demo(email):
            person, g = real(email)
            return person, {**DEMO_DIRECTORY.get(email, {}), **{k: v for k, v in g.items() if v}}
        sg._directory_person, sg._demo_directory = with_demo, True
    if sg.designed():
        return
    teal, sky, white, pale, orange = (31, 92, 94), (120, 180, 176), (255, 255, 255), (206, 228, 225), (245, 158, 11)

    def logo(x, y):          # an emblem (a hill under a sun, in a circle) and two bars standing for the school's name
        if (x - 24) ** 2 + (y - 24) ** 2 <= 22 ** 2:
            if y > 30 - 8 * (1 - ((x - 24) / 22) ** 2):
                return sky
            return pale if (x - 30) ** 2 + (y - 16) ** 2 <= 25 else teal
        if 56 <= x < 156 and 14 <= y < 22 or 56 <= x < 126 and 28 <= y < 33:
            return teal
        return white

    def banner(x, y):        # a campaign banner: a circle, a headline and a line under it, a button
        if (x - 36) ** 2 + (y - 32) ** 2 <= 18 ** 2:
            return sky
        if 70 <= x < 290 and 18 <= y < 29 or 70 <= x < 230 and 36 <= y < 42:
            return white if y < 29 else pale
        if 370 <= x < 456 and 20 <= y < 44:
            return white
        return teal

    def icon(mark):          # an orange round icon with a simple white mark (made-up, not any site's logo)
        def paint(x, y):
            d = (x - 24) ** 2 + (y - 24) ** 2
            if d > 24 * 24:
                return (0, 0, 0, 0)
            inner = {"dot": d <= 7 * 7, "square": abs(x - 24) <= 7 and abs(y - 24) <= 7,
                     "ring": 6 * 6 <= d <= 10 * 10, "play": 18 <= x <= 32 and abs(y - 24) <= (32 - x) * 0.6}[mark]
            return (*white, 255) if inner else (*orange, 255)
        return _png(48, 48, paint)
    with app.test_request_context():
        a1 = sg.save_asset("Logo", _png(160, 48, logo), "avery@example.org")["id"]
        a2 = sg.save_asset("Open house banner", _png(480, 64, banner), "avery@example.org")["id"]
        icons = {m: sg.save_asset(f"Icon: {m}", icon(m), "avery@example.org")["id"] for m in ("dot", "square", "ring", "play")}
        today = date.today()
        sg.save({"color": "#3c4043", "font": "sans", "templates": [
            {"id": "faculty", "name": "Faculty and administration", "layout": "columns", "divider": "#c8c8c8", "link_color": "#1a73e8",
             "audience": {"kinds": ["staff"], "units": ["/Staff/Faculty"], "departments": []},
             "blocks": [{"type": "photo", "column": "left", "width": 120, "shape": "round"},
                        {"type": "image", "column": "left", "asset": a1, "width": 140, "link": "https://example.org", "alt": "The school"},
                        {"type": "text", "text": "{name} ({pronouns})", "style": "name", "color": "#f59e0b"},
                        {"type": "text", "text": "{title}", "style": "title"},
                        {"type": "space", "height": 8},
                        {"type": "text", "label": "Email:", "text": "{email}", "link": "mailto:{email}", "style": "normal"},
                        {"type": "text", "label": "Phone:", "text": "{phone}", "link": "tel:{phone}", "style": "normal"},
                        {"type": "space", "height": 18},
                        {"type": "text", "text": "{school}", "style": "bold"},
                        {"type": "text", "text": "100 Example Street", "style": "normal"},
                        {"type": "text", "text": "Seattle, WA 98109", "style": "normal"},
                        {"type": "text", "text": "example.org", "link": "https://example.org", "style": "normal"},
                        {"type": "links", "size": 22, "items": [{"label": "Facebook", "url": "https://example.org/facebook", "asset": icons["dot"]},
                                                                {"label": "LinkedIn", "url": "https://example.org/linkedin", "asset": icons["square"]},
                                                                {"label": "Instagram", "url": "https://example.org/instagram", "asset": icons["ring"]},
                                                                {"label": "YouTube", "url": "https://example.org/youtube", "asset": icons["play"]}]},
                        {"type": "campaign"}]},
            {"id": "staff", "name": "Staff", "audience": {"kinds": ["staff"], "units": [], "departments": []},
             "blocks": [{"type": "text", "text": "{name}", "style": "name"}, {"type": "text", "text": "{title}, {school}", "style": "title"},
                        {"type": "divider"}, {"type": "text", "label": "Phone:", "text": "{phone}", "link": "tel:{phone}", "style": "small"}]},
            {"id": "students", "name": "Students (pasted)", "audience": {"kinds": ["student"], "units": [], "departments": []},
             "blocks": [{"type": "html", "html": "<table><tr><td style='font-size:13px;color:#1f3b3c'><b>{name}</b><br>Student, {school}</td></tr></table>"}]}],
            "campaigns": [{"id": "openhouse", "name": "Open house", "asset": a2, "link": "https://example.org/visit", "alt": "Come to our open house",
                           "start": (today - timedelta(days=3)).isoformat(), "end": (today + timedelta(days=25)).isoformat(), "templates": ["faculty"]}],
            "fields": [{"label": "Pronouns", "hint": "Shown after your name, like she/her"}, {"label": "Office hours", "hint": ""}]},
            "avery@example.org")
        st.put(sg.MINE, "avery@example.org", {"values": {"pronouns": "she/her"}})
        sg.save_photo("avery@example.org", _avatar((224, 180, 150), (52, 84, 120), (226, 232, 236), False),
                      _avatar((224, 180, 150), (52, 84, 120), (226, 232, 236), True), "avery@example.org")
        sg.save_photo("sam.sub@example.org", _avatar((150, 105, 80), (120, 60, 60), (236, 230, 222), False),
                      _avatar((150, 105, 80), (120, 60, 60), (236, 230, 222), True), "avery@example.org")


@app.route("/demo/signatures")
def demo_signatures():
    """Email signatures: templates, a campaign on now, and the images they use."""
    _lifecycle_seed()
    _signatures_seed()
    return _as(TEACHER_ID, "Avery Admin", "avery@example.org", admin=True, to="/signatures")


def _signin_seed():
    """Sign-in from a fake Sign In App: 48 students across four grades and a staff group, three weeks of school
    days with a few students absent in Blackbaud, a handful who often don't sign in, and two never matched."""
    import random
    from datetime import date, timedelta

    from insights import signin as si
    from tests.fake_signinapp import KEY, SECRET, SIA, FakeSignInApp, member

    st = app.extensions["request_store"]
    if (st.get(*si.CONFIG) or {}).get("on"):
        return
    blackbaud_demo.seed(app, fake)
    sky = app.extensions["sky"]
    rnd = random.Random(7)
    firsts = ["Ava", "Ben", "Cleo", "Dev", "Ezra", "Fay", "Gus", "Hana", "Ivo", "Jade", "Kai", "Lena"]
    lasts = ["Aldana", "Brooks", "Castillo", "Dunn", "Eaton", "Faber", "Garza", "Holt"]
    studs, members = [], []
    for i in range(48):
        f, l, g = firsts[i % 12], lasts[i // 6], str(9 + i % 4)
        email = f"{f.lower()}.{l.lower()}{i}@example.org"
        studs.append({"id": 6000 + i, "first_name": f, "last_name": l, "email": email,
                      "student_info": {"grade_level": {"abbreviation": g}, "school_level": {"id": 1}}})
        if i in (13, 31):
            continue                                       # never matched: not in Sign In App's group
        members.append(member(9000 + i, f"{l}, {f}" if i % 7 == 0 else f"{f} {l}", "" if i % 7 == 0 else email))
    sky.students = studs
    fake_sia = FakeSignInApp()
    fake_sia.page = 25
    fake_sia.members = {"10": members, "20": [member(9500 + j, n, f"{n.split()[0].lower()}@example.org") for j, n in enumerate(
        ["Avery Admin", "Riley Advisor", "Sam Rivera", "Morgan Lee", "Ines Park", "Taylor Teacher", "Quinn Office", "Rowan Coach"])]}
    app.extensions["http"].mount(SIA, fake_sia)
    days, d = [], date.today()
    while len(days) < 15:
        if d.weekday() < 5:
            days.append(d)
        d -= timedelta(days=1)
    rarely = {6005, 6022, 6040}
    for day in days:
        away = set(rnd.sample(range(6000, 6048), 2))
        sky.absences[day.isoformat()] = [{"student_user_id": a, "excuse_description": "Absent - Sick"} for a in away]
        for s in studs:
            if s["id"] in away or (s["id"] in rarely and rnd.random() < 0.7) or rnd.random() < 0.03:
                continue
            t = f"{15 + rnd.randint(0, 1):02d}:{rnd.randint(0, 59):02d}:00"
            fake_sia.visits.append({"returning_visitor_id": 9000 + s["id"] - 6000, "in_datetime": f"{day}T{t}Z", "group": "10"})
        for j in range(8):
            if rnd.random() < 0.9:
                fake_sia.visits.append({"returning_visitor_id": 9500 + j, "in_datetime": f"{day}T15:{rnd.randint(0, 59):02d}:00Z", "group": "20"})
    with app.test_request_context():
        st.put(*si.KEY_DOC, {"sealed": si._box().seal({"key": KEY, "secret": SECRET}), "by": "Avery Admin"})
        st.put(*si.CONFIG, {**si.DEFAULTS, "on": True, "base_url": SIA, "site_id": "1", "student_group": "10",
                            "staff_group": "20", "window": 10, "slack_channel": "attendance"})
        si.work_out(days)
        st.put(*si.STATUS, {"at": si._now(), "ok": True, "kind": "summary", "day": days[0].isoformat()})
        people = st.get(*si.PEOPLE) or {}
        people.pop("id", None)
        for sid, p in (people.get("students") or {}).items():
            p["canvas"] = 76000 + int(sid) - 6000                  # as a read links them to Canvas
        st.put(*si.PEOPLE, people)
        from insights import planner

        amap = (st.get(planner.META, "advisees") or {}).get("map") or {}
        pair = [[{"id": 8101, "name": "Riley Advisor"}], [{"id": 8102, "name": "Sam Rivera"}], [{"id": 8103, "name": "Morgan Lee"}]]
        for i in range(48):
            amap.setdefault(str(76000 + i), pair[i % 3])
        st.put(planner.META, "advisees", {"map": amap})


@app.route("/demo/signin")
def demo_signin():
    """Sign-in: today by grade, who isn't regularly signing in, staff, and a student's history."""
    _signin_seed()
    return _as(TEACHER_ID, "Avery Admin", "avery@example.org", admin=True, to="/signin")


@app.route("/demo/withdrawn")
def demo_withdrawn():
    """Wren's checklist: she withdrew in Ravenna after joining began, so it lists what to undo."""
    from insights import transitions

    _admits_seed()
    _lifecycle_seed()
    wren = next(d for d in app.extensions["request_store"].all(transitions.CASES) if d.get("ravenna_id") == "105")
    return _as(TEACHER_ID, "Avery Admin", "avery@example.org", admin=True, to=f"/transitions/case/{wren['id']}")


@app.route("/demo/retention")
def demo_retention():
    _accounts_seed()
    _retention_seed()
    return _as(TEACHER_ID, "Avery Admin", "avery@example.org", admin=True, to="/retention")


@app.route("/demo/admin-tools")
def demo_admin_tools():
    _accounts_seed()
    _lifecycle_seed()
    _admits_seed()
    _retention_seed()
    return _as(TEACHER_ID, "Avery Admin", "avery@example.org", admin=True, to="/admin-tools")


@app.route("/demo/history")
def demo_history():
    _accounts_seed()
    return _as(TEACHER_ID, "Avery Admin", "avery@example.org", admin=True, to="/history")


def _years_seed():
    """Closed arrival and exit checklists from past years, for Over the years."""
    st = app.extensions["request_store"]
    if [d for d in st.all("transitions") if d.get("demo_years")]:
        return
    past = [("exit", "2024-11-08", 10, "Moving away"), ("exit", "2025-01-17", 9, "Academic fit"), ("arrival", "2025-01-06", 9, "Moving here"),
            ("exit", "2025-03-21", 11, "Cost"), ("arrival", "2025-10-13", 10, "From another school"), ("exit", "2025-11-14", 9, "Social or emotional fit"),
            ("exit", "2026-02-06", 12, "Moving away"), ("arrival", "2026-01-05", 11, "Moving here"), ("exit", "2026-10-30", 10, "Another school"),
            ("arrival", "2026-11-02", 9, "From another school"), ("exit", "2026-12-04", 11, "")]
    for n, (kind, day, grade, reason) in enumerate(past):
        st.create("transitions", {"kind": kind, "student_id": 9500 + n, "student_name": f"Former student {n + 1}", "date": day, "note": "",
                                  "reason": reason, "grade": grade, "status": "closed", "ticks": {}, "history": [], "demo_years": True,
                                  "created_at": "", "created_by": "Avery Admin", "closed_at": "", "closed_by": "Avery Admin"})


@app.route("/demo/transitions/years")
def demo_transitions_years():
    _years_seed()
    return _as(TEACHER_ID, "Avery Admin", "avery@example.org", admin=True, to="/transitions/years")


@app.route("/demo/planner/ahead")
def demo_planner_ahead():
    _seed_curriculum()
    _admits_seed()
    sign_in(TEACHER_ID, "Avery Admin", "head@example.org")
    session["desk"] = {"account_id": str(ACCOUNT_ID), "admin": True}
    return redirect("/planner/ahead")


@app.route("/demo/onboarding")
def demo_onboarding():
    """A new teacher's checklist in Arrivals & exits."""
    from datetime import date, timedelta

    _rollover_seed()
    st = app.extensions["request_store"]
    if not [d for d in st.all("transitions") if d.get("kind") == "staff"]:
        fake.histories[TEACHER_ID] = fake.histories.get(TEACHER_ID) or [{"id": 9101, "name": "Chemistry", "type": "teacher"}]
        st.create("transitions", {"kind": "staff", "student_id": TEACHER_ID, "student_name": "Taylor Teacher",
                                  "date": str(date.today() - timedelta(days=26)), "note": "Joining the science department.",
                                  "status": "open", "ticks": {"handbook": {"done": True, "by": "Avery Admin", "at": ""}},
                                  "mentor": {"id": 77, "name": "Morgan Mentor"}, "mentor_id": 77, "history": [],
                                  "created_at": "", "created_by": "Avery Admin"})
    return _as(TEACHER_ID, "Avery Admin", "avery@example.org", admin=True, to="/transitions")


@app.route("/demo/catalog")
def demo_catalog():
    _seed_curriculum()
    return _as(TEACHER_ID, "Avery Admin", "avery@example.org", admin=True, to="/catalog")


@app.route("/demo/calendar")
def demo_calendar():
    _calendar_seed()
    return _as(TEACHER_ID, "Taylor Teacher", "taylor@example.org", to="/calendar")


# --- AI use disclosures -----------------------------------------------------------------------

DRAFT = 4   # Algebra 1's graphing project draft: most of the class has submitted it


def _ai_seed():
    """The project draft asks for a disclosure; a few students have filled it in."""
    from insights import disclosures

    st = app.extensions["request_store"]
    if st.get(disclosures.REQUIRED, f"{COURSE_ID}-{DRAFT}"):
        return
    st.put(disclosures.REQUIRED, f"{COURSE_ID}-{DRAFT}", {"course_id": COURSE_ID, "assignment_id": DRAFT, "name": "Graphing project draft",
                                                          "required": True, "auto_remind": True, "by_id": TEACHER_ID, "by": "Taylor Teacher", "at": disclosures._now()})
    filled = [(1008, "Indigo Ivy", [{"tool": "ChatGPT", "use": "Asked it to explain slope-intercept form two ways before I graphed mine", "link": "https://chatgpt.com/share/example"},
                                    {"tool": "Grammarly", "use": "Suggested sentence rewrites in my write-up; I accepted or rejected each one", "link": ""}]),
              (1010, "Kai Kapok", []), (1012, "Morgan Maple", []),
              (1014, "Oakley Olive", [{"tool": "Desmos AI hints", "use": "Checked whether my table of values matched the line", "link": ""}])]
    for sid, name, tools in filled:
        st.put(disclosures.DISCLOSURES, f"{COURSE_ID}-{DRAFT}-{sid}", {
            "course_id": COURSE_ID, "assignment_id": DRAFT, "assignment": "Graphing project draft", "student_id": sid, "student_name": name,
            "no_ai": not tools, "tools": tools, "signature": name, "signed_on": "Dec 18, 2026", "at": "2026-12-18T19:00:00Z",
            "first_at": "2026-12-18T19:00:00Z", "versions": 1, "comment_at": "2026-12-18T19:00:00Z"})


def _at_assignment(user_id, name, email, teacher):
    from insights import disclosures

    _ai_seed()
    sign_in(user_id, name, email)
    session["desk"] = {"account_id": str(ACCOUNT_ID), "admin": False}
    session["student"] = not teacher
    disclosures.remember_launch(COURSE_ID, DRAFT, teacher)
    return redirect(f"/ai-disclosure/{COURSE_ID}/{DRAFT}" + ("?edit=1" if teacher else ""))


@app.route("/demo/ai-disclosure")
def demo_ai_disclosure():
    return _at_assignment(1006, "Gray Ginkgo", "gray@example.org", teacher=False)


@app.route("/demo/ai-disclosure/teacher")
def demo_ai_disclosure_teacher():
    return _at_assignment(TEACHER_ID, "Taylor Teacher", "taylor@example.org", teacher=True)


@app.route("/demo/ai-disclosures")
def demo_ai_disclosures():
    _ai_seed()
    sign_in(TEACHER_ID, "Taylor Teacher", "taylor@example.org")
    session["courses"] = {str(COURSE_ID): {"title": "Algebra 1"}}
    return redirect(f"/courses/{COURSE_ID}#disclosures")


# --- What's expected ---------------------------------------------------------------------------

WX_DESCRIPTION = ("<p>Graph each of the four equations on the sheet. Annotate everything you notice about slope and "
                  "intercepts right on your graphs.</p><p>Then write a brief response: which line is steepest, and how "
                  "can you tell from the equation alone? Explain your thinking in detail.</p>")


def _wx_seed():
    """Both halves switched on, the project draft's card filled in, a question
    answered for the class and one waiting."""
    from insights import expected
    from insights import settings_store as ss

    _seed_curriculum()   # it writes the settings document whole, so first
    st = app.extensions["request_store"]
    ss.forget()
    if not (ss.school().expected_teachers and ss.school().expected_students):
        ss.save("expected", {"expected_teachers": True, "expected_students": True}, "Demo")
        ss.forget()
    a = next(x for x in fake.courses[COURSE_ID]["assignments"] if x["id"] == DRAFT)
    a["description"] = WX_DESCRIPTION
    if st.get(expected.CARDS, f"{COURSE_ID}-{DRAFT}"):
        return
    st.put(expected.CARDS, f"{COURSE_ID}-{DRAFT}", {
        "course_id": COURSE_ID, "assignment_id": DRAFT, "name": "Graphing project draft", "minutes": 40, "stop_after": 60,
        "enough": "2–3 notes on each graph", "done": "Four graphs, each with a few short notes (where it crosses the y-axis, "
        "how steep it is, anything surprising), and a response of 3–5 sentences.", "skip": "Colouring or neat labels: a pencil sketch is fine.",
        "example": "", "notes": {"everything": "the two or three things that stand out on each graph"}, "words": ["Annotate", "Brief response"],
        "answers": [{"qid": "demo-a1", "q": "Can I use Desmos instead of graph paper?", "a": "Yes. Print it or paste a screenshot, and annotate that.",
                     "at": "2026-12-18T20:00:00Z"}],
        "by_id": TEACHER_ID, "by": "Taylor Teacher", "at": "2026-12-18T18:00:00Z"})
    st.put(expected.QUESTIONS, "demo-a1", {"course_id": COURSE_ID, "assignment_id": DRAFT, "assignment": "Graphing project draft",
                                           "student_id": 1012, "student_name": "Morgan Maple", "kind": "matter", "note": "Can I use Desmos instead of graph paper?",
                                           "at": "2026-12-18T17:10:00Z", "teacher_ids": [TEACHER_ID], "teachers": ["Taylor Teacher"],
                                           "answer": "Yes. Print it or paste a screenshot, and annotate that.", "answered_by": "Taylor Teacher",
                                           "answered_by_id": TEACHER_ID, "answered_at": "2026-12-18T20:00:00Z", "shared": True, "messaged": True})
    st.put(expected.QUESTIONS, "demo-q1", {"course_id": COURSE_ID, "assignment_id": DRAFT, "assignment": "Graphing project draft",
                                           "student_id": 1003, "student_name": "Devon Dogwood", "kind": "enough", "note": "Does every graph need its own response?",
                                           "at": "2026-12-22T15:40:00Z", "teacher_ids": [TEACHER_ID], "teachers": ["Taylor Teacher"]})


@app.route("/demo/expected")
def demo_expected():
    _wx_seed()
    return _at_assignment(1006, "Gray Ginkgo", "gray@example.org", teacher=False)


@app.route("/demo/expected/teacher")
def demo_expected_teacher():
    _wx_seed()
    return _at_assignment(TEACHER_ID, "Taylor Teacher", "taylor@example.org", teacher=True)


@app.route("/demo/expected/questions")
def demo_expected_questions():
    _wx_seed()
    return _as(TEACHER_ID, "Taylor Teacher", "taylor@example.org", to="/expected")


# --- Docket ----------------------------------------------------------------------------------------


def _docket_seed():
    """Docket switched on, with teams, projects and tasks; Taylor and Avery are on it."""
    from datetime import timedelta

    from docket import bridge, demo as docket_demo
    from docket.docket import Docket
    from docket.school import User
    from insights import settings_store as ss

    ss.forget()
    if not ss.school().docket_on:
        ss.save("admins", {"docket_on": True}, "Demo")
        ss.forget()
    if bridge.store().find("teams"):
        return
    groups = docket_demo.groups("example.org", "taylor@example.org")
    app.extensions["docket"]["groups"] = groups
    docket_demo.seed(bridge.store(), "example.org", "taylor@example.org", groups)
    Docket(bridge.store(), User("taylor@example.org", frozenset({"admin"})), groups, {"example.org"}).add_team_member(
        next(t["id"] for t in bridge.store().find("teams") if t["name"] == "IT"), "avery@example.org")
    # Riley, who hands over their work on /demo/handover: two tasks that can go with it, and a private one that can't.
    taylor = Docket(bridge.store(), User("taylor@example.org", frozenset({"admin"})), groups, {"example.org"})
    taylor.store.set("people", "riley@example.org", {"email": "riley@example.org", "name": "Riley Advisor", "guest": False,
                                                     "member": True, "canvas_id": str(flows_demo.ADVISOR["id"])})
    for title, days in (("Label the loaner laptops", 9), ("Update the advisor handbook", 30)):
        taylor.create_task("SYS", title, assignees=["riley@example.org"], due=(taylor.today + timedelta(days=days)).isoformat())
    Docket(bridge.store(), User("riley@example.org", frozenset({"staff"})), groups, {"example.org"}).create_task(
        "TASK", "Something of Riley's own", assignees=["riley@example.org"])


@app.route("/demo/docket")
def demo_docket():
    return _as(TEACHER_ID, "Taylor Teacher", "taylor@example.org", to="/docket")


@app.route("/demo/docket-templates")
def demo_docket_templates():
    return _as(TEACHER_ID, "Taylor Teacher", "taylor@example.org", to="/docket/templates")


@app.route("/demo/docket-template")
def demo_docket_template():
    return _as(TEACHER_ID, "Taylor Teacher", "taylor@example.org", to="/docket/templates/safety-drills")


@app.route("/demo/course-setup")
def demo_course_setup():
    _rollover_seed()
    fake.courses[COURSE_ID]["course"].update({"syllabus_body": "<p>Welcome to Algebra 1.</p>", "default_view": "modules"})
    fake.courses[COURSE_ID]["modules"] = [{"id": 1, "name": "Unit 1: Linear equations", "published": True}]
    return _as(TEACHER_ID, "Avery Admin", "avery@example.org", admin=True, to="/course-setup")


@app.route("/demo/rollover")
def demo_rollover():
    _rollover_seed()
    return _as(TEACHER_ID, "Avery Admin", "avery@example.org", admin=True, to="/rollover")


@app.route("/demo/rollover/teacher")
def demo_rollover_teacher():
    _rollover_seed()
    return _as(TEACHER_ID, "Taylor Teacher", "taylor@example.org", to="/rollover")


@app.route("/demo/attendance")
def demo_attendance():
    blackbaud_demo.seed(app, fake)
    return _as(TEACHER_ID, "Avery Admin", "avery@example.org", admin=True, to="/attendance")


@app.route("/demo/attendance/advisor")
def demo_attendance_advisor():
    blackbaud_demo.seed(app, fake)
    p = flows_demo.ADVISOR
    return _as(p["id"], p["name"], "riley@example.org", to="/attendance")


@app.route("/demo/eap/advisor")
def demo_eap_advisor():
    p = flows_demo.ADVISOR
    return _as(p["id"], p["name"], "riley@example.org", to="/eap#advising")


@app.route("/demo/eap/teacher")
def demo_eap_teacher():
    return _as(TEACHER_ID, "Taylor Teacher", "taylor@example.org", to="/eap#input")


@app.route("/demo/eap/student")
def demo_eap_student():
    return _as(2003, "Jordan Ellis", "jordane28@example.org", student=True, to="/eap")


def _term_seed():
    """Canvas work for Jordan's current courses (scripts/term_demo.py)."""
    from datetime import datetime, timezone

    _seed_curriculum()
    term_demo.seed(fake, 2003, datetime.now(timezone.utc).date())


@app.route("/demo/students")
def demo_students():
    _term_seed()
    _support_seed()
    return _as(TEACHER_ID, "Taylor Teacher", "taylor@example.org", admin=True, to="/students#2003")


@app.route("/demo/students/advisor")
def demo_students_advisor():
    _term_seed()
    p = flows_demo.ADVISOR
    return _as(p["id"], p["name"], "riley@example.org", to="/students#2003")


@app.route("/demo/students/teacher")
def demo_students_teacher():
    _term_seed()
    return _as(TEACHER_ID, "Taylor Teacher", "taylor@example.org", to="/students#2003")


@app.route("/demo/usage")
def demo_usage():
    return _as(TEACHER_ID, "Taylor Teacher", "taylor@example.org", admin=True, to="/usage")


@app.route("/demo/counseling/student")
def demo_counseling_student():
    return _as(2002, "Theo Lindqvist", "theol27@example.org", student=True, to="/counseling")


@app.route("/demo/counseling/teacher")
def demo_counseling_teacher():
    return _as(TEACHER_ID, "Taylor Teacher", "taylor@example.org", to="/counseling#letters")


@app.route("/demo/planner/jordan")
def demo_planner_jordan():
    return _as(2003, "Jordan Ellis", "jordane28@example.org", student=True, to="/planner")


START = """{% extends "base.html" %}
{% block title %}Insights demo{% endblock %}
{% block head %}<link rel="stylesheet" href="/demo/start.css">{% endblock %}
{% block body %}
<main class="demo-start">
  <h1>Try Insights</h1>
  <p class="lede">Everything here is invented: a pretend Canvas with made-up students, courses and grades.
  Nothing is sent anywhere, and your changes last until the demo restarts.
  Pick someone to be. To come back to this list, go to the address without anything after it.</p>
  {% for group, items in groups %}
  <section>
    <h2>{{ group }}</h2>
    <ul>
      {% for route, who, page, text, tour in items %}
      <li><a href="{{ route }}">{{ page }}</a> <span class="who">as {{ who }}</span><p>{{ text }}</p></li>
      {% endfor %}
    </ul>
  </section>
  {% endfor %}
  <p class="foot">Insights runs inside Canvas at a real school. To set it up, see docs/SETUP.md in the repository.</p>
</main>
{% endblock %}"""

START_CSS = """
.demo-start { max-width: 760px; margin: 0 auto; padding: 48px 20px 64px; }
.demo-start h1 { font: 600 34px/1.15 var(--serif); margin: 0 0 12px; }
.demo-start .lede { max-width: 62ch; color: var(--pencil); margin: 0 0 32px; }
.demo-start h2 { font: 600 19px/1.3 var(--serif); margin: 32px 0 8px; padding-bottom: 6px; border-bottom: 1px solid var(--rule); }
.demo-start ul { list-style: none; margin: 0; padding: 0; }
.demo-start li { padding: 10px 0; border-bottom: 1px solid var(--rule); }
.demo-start li a { font-weight: 600; }
.demo-start .who { color: var(--pencil); font-size: 14px; }
.demo-start li p { margin: 2px 0 0; max-width: 64ch; }
.demo-start .foot { margin-top: 32px; color: var(--pencil); font-size: 14px; }
"""


@app.route("/demo/start")
def demo_start():
    return render_template_string(START, groups=demo_tour.GROUPS)


@app.route("/demo/start.css")
def demo_start_css():
    return Response(START_CSS, mimetype="text/css")


def _reset_later() -> None:
    """The public demo (deploy/demo.Dockerfile) starts fresh every DEMO_RESET_MINUTES: the worker exits, and gunicorn
    starts a new one with the demo's invented data again, so nothing a visitor types lasts."""
    import threading

    minutes = int(os.environ.get("DEMO_RESET_MINUTES") or 0)
    if minutes > 0:
        t = threading.Timer(minutes * 60, os._exit, (0,))
        t.daemon = True
        t.start()


_reset_later()


@app.before_request
def start_page():
    # The real "/" says to open Insights from Canvas; the demo lists its people instead.
    if request.path == "/":
        return redirect("/demo/start")


if __name__ == "__main__":
    # DEMO_HOST=0.0.0.0 to reach it from another machine (GitHub Codespaces forwards localhost as is).
    app.run(host=os.environ.get("DEMO_HOST", "127.0.0.1"), port=int(os.environ.get("PORT", "8000")))
