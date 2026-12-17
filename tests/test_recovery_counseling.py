"""Home, feature switches, clean-up, work recovery and college counseling."""

from datetime import date, datetime, timedelta, timezone

import pytest

from insights import settings_store

from .fake_canvas import COURSE_ID, TEACHER_ID
from .test_curriculum import INSTRUCTOR_ROLE
from .test_desk import ADMIN_ROLE, DEVON, STUDENT_ROLE, TZ, FakeCalendar, Person

NOOR = 2001
CHRIS = 2002


@pytest.fixture
def rapp(make_app):
    from insights import desk, school

    desk.forget_courses()
    school.forget_all()
    app = make_app()
    app.extensions["calendar"] = FakeCalendar()
    yield app
    desk.forget_courses()


def name_people(app, admin, area, people):
    r = admin.post(f"/api/settings/{area}/editors", {"people": people})
    assert r.status_code == 200, r.get_json()
    with app.app_context():
        settings_store.forget()


@pytest.fixture
def admin(rapp, fake):
    return Person(rapp, fake, TEACHER_ID, ADMIN_ROLE, "head@school.test", "Avery Admin")


@pytest.fixture
def noor(rapp, fake, admin):
    name_people(rapp, admin, "recovery", [{"id": NOOR, "name": "Noor Coordinator"}])
    return Person(rapp, fake, NOOR, INSTRUCTOR_ROLE, "noor@school.test", "Noor Coordinator")


@pytest.fixture
def teacher(rapp, fake):
    return Person(rapp, fake, TEACHER_ID, INSTRUCTOR_ROLE, "taylor@school.test", "Taylor Teacher")


def today():
    return datetime.now(TZ).date()


# --- Home, switches, clean-up ------------------------------------------------------


def test_home_opens_without_reading_canvas(rapp, fake, admin):
    student = Person(rapp, fake, DEVON, STUDENT_ROLE, "devon@school.test", "Devon Dogwood")
    calls = len(fake.calls)
    page = student.get("/home")
    assert page.status_code == 200 and b"Hi, Devon" in page.data
    d = student.get("/api/home").get_json()
    assert d["items"] == []
    assert [t["key"] for t in d["tools"]][0] == "requests"
    assert len(fake.calls) == calls  # no Canvas calls at all


def test_a_switched_off_feature_leaves_the_menu_and_refuses(rapp, fake, admin):
    r = admin.post("/api/settings/admins", {"values": {"features_off": ["evals", "nonsense"]}})
    assert r.status_code == 200, r.get_json()
    with rapp.app_context():
        settings_store.forget()
    assert admin.get("/api/evals").status_code == 404
    page = admin.get("/evals")
    assert page.status_code == 404 and b"switched off" in page.data
    home = admin.get("/home").get_data(as_text=True)
    assert "/evals" not in home and "/requests" in home
    assert "evals" not in [t["key"] for t in admin.get("/api/home").get_json()["tools"]]
    off = admin.get("/api/settings").get_json()["areas"][0]["fields"]["features_off"]["value"]
    assert off == ["evals"]


def test_whole_school_requests_filter_and_delete(rapp, fake, admin):
    store = rapp.extensions["request_store"]
    t = today()
    old = store.create("absences", {"student_id": 5, "student_name": "Old Absence", "student_email": "old28@school.test",
                                    "start": str(t - timedelta(days=200)), "end": str(t - timedelta(days=199)), "reasons": ["Family"],
                                    "status": "active", "created_at": "", "courses": {}, "teacher_ids": []})
    new = store.create("absences", {"student_id": 6, "student_name": "New Absence", "student_email": "new27@school.test",
                                    "start": str(t + timedelta(days=3)), "end": str(t + timedelta(days=4)), "reasons": ["Family"],
                                    "status": "active", "created_at": "", "courses": {"101": {"name": "Algebra 1", "status": "pending",
                                                                                              "teacher_ids": [TEACHER_ID], "teacher_names": ["T"]}},
                                    "teacher_ids": [TEACHER_ID]})
    bk = store.create("bookings", {"student_id": 6, "student_name": "New Absence", "course_id": 101, "course_name": "Algebra 1",
                                   "date": str(t + timedelta(days=1)), "start": "08:25", "status": "scheduled", "accommodations": ["Double Time"],
                                   "event_ids": ["ev9"], "teacher_ids": [TEACHER_ID]})
    d = admin.get("/api/requests/all").get_json()
    assert [a["student_name"] for a in d["absences"]] == ["New Absence"]  # the last 30 days by default
    assert d["absences"][0]["class_of"] == 2027 and d["can_delete"] is True
    d = admin.get("/api/requests/all?since=2000-01-01").get_json()
    assert len(d["absences"]) == 2 and len(d["bookings"]) == 1
    r = admin.post("/api/requests/delete", {"absences": [old], "bookings": [bk]})
    assert r.get_json()["deleted"] == 2
    assert rapp.extensions["calendar"].cancelled == ["ev9"]
    assert store.get("absences", old) is None and store.get("absences", new)
    home = admin.get("/api/home").get_json()["items"]
    assert any("absence plan" in i["title"] for i in home)
    teacher = Person(rapp, fake, TEACHER_ID, INSTRUCTOR_ROLE, "taylor@school.test", "Taylor Teacher")
    assert teacher.get("/api/requests/all").status_code == 403
    assert teacher.post("/api/requests/delete", {"absences": [new]}).status_code == 403


def test_reviewers_delete_test_evaluations(rapp, fake, admin):
    from insights import evals

    name_people(rapp, admin, "evals", [{"id": TEACHER_ID, "name": "Avery Admin"}])
    store = rapp.extensions["request_store"]
    store.put(evals.TERMS, "t1", {"school_year": "2026-27", "semester": "Fall", "status": "open", "created_at": "x"})
    store.put(evals.WINDOWS, "w1", {"term": "t1", "course_id": 101, "teacher_id": 77, "course_name": "Demo",
                                    "opens_at": "", "closes_at": "", "review": {"status": "pending"}})
    store.put(evals.RESPONSES, "r1", {"window_id": "w1", "term": "t1", "exported_at": "2026-01-01"})
    store.put(evals.RESPONSES, "r2", {"window_id": "w1", "term": "t1"})
    r = admin.post("/api/evals/review/windows/w1/delete")
    assert r.get_json() == {"ok": True, "responses": 2}
    assert store.get(evals.WINDOWS, "w1") is None and store.get(evals.RESPONSES, "r2") is None
    assert store.get(evals.META, "deleted")["response_ids"] == ["r1"]
    r = admin.post("/api/evals/terms/t1/delete")
    assert r.status_code == 200 and store.get(evals.TERMS, "t1") is None


# --- Work recovery ---------------------------------------------------------------------


def test_work_recovery_from_start_to_finish(rapp, fake, noor, teacher):
    from .test_desk import let_students_hear

    let_students_hear(rapp)
    student = Person(rapp, fake, DEVON, STUDENT_ROLE, "devon@school.test", "Devon Dogwood")
    assert teacher.post("/api/recovery/plans", {}).status_code == 403
    found = noor.get("/api/recovery/students?q=dev").get_json()["students"]
    assert [s["id"] for s in found] == [DEVON]  # from people who've opened Insights
    t = today()
    body = {"kind": "absence", "student_id": DEVON, "student_name": "Devon Dogwood", "student_email": "devon@school.test",
            "start": str(t - timedelta(days=10)), "end": str(t - timedelta(days=3)), "respond_by": str(t + timedelta(days=3)),
            "course_ids": [], "extra_courses": [{"id": COURSE_ID, "name": "Algebra 1"}], "note": "Back on Monday."}
    r = noor.post("/api/recovery/plans", {**body, "request_id": "form-1"})
    assert r.status_code == 201, r.get_json()
    pid = r.get_json()["id"]
    # Trying again after an error, or a double click, gives back the same plan.
    again = noor.post("/api/recovery/plans", {**body, "request_id": "form-1"})
    assert again.status_code == 200 and again.get_json() == {"id": pid, "existing": True}
    assert noor.post("/api/recovery/plans", {**body, "request_id": "form-2"}).get_json()["id"] == pid  # same plan minutes ago
    # A typed-in course gets its teachers from Canvas, and they're messaged once, by a second request.
    before = len(fake.messages)
    out = noor.post(f"/api/recovery/plans/{pid}/notify").get_json()
    assert out["sent"] == 1 and len(fake.messages) == before + 1
    assert out["courses"][0]["teachers"][0]["messaged_at"]
    assert noor.post(f"/api/recovery/plans/{pid}/notify").get_json()["sent"] == 0  # not twice
    # Canvas refuses a coordinator a class context they aren't in (a bare list of errors): it goes without one.
    fake.no_context_senders.add(noor.user_id)
    r = noor.post(f"/api/recovery/plans/{pid}/remind")
    assert r.status_code == 200, r.get_data(as_text=True)
    assert r.get_json()["sent"] == 1 and "context_code" not in fake.messages[-1]
    fake.no_context_senders.clear()

    # The teacher finds it through their course, and sees the work from Canvas.
    mine = teacher.get("/api/recovery").get_json()
    assert mine["teaching"][0]["my_waiting"] == 1 and mine["all"] is None
    fake.courses[COURSE_ID]["default_due_time"] = "09:00:00"  # the school's default in Canvas
    got = teacher.get(f"/api/recovery/plans/{pid}/courses/{COURSE_ID}/work").get_json()
    work = got["items"]
    assert got["due_time"] == "09:00"
    names = [w["name"] for w in work]
    assert "Slope investigation" in names and "Quadratics project" not in names
    assert "Polynomials reflection" not in names  # unpublished
    items = []
    for i, w in enumerate(work):
        items.append({**w, "decision": "excused" if i == 0 else "required", "due": str(t + timedelta(days=5)) if i else ""})
    items.append({"name": "Lab makeup", "decision": "modified", "due": str(t + timedelta(days=6)), "note": "Just part B"})
    r = teacher.post(f"/api/recovery/plans/{pid}/courses/{COURSE_ID}", {"items": items, "share": True, "canvas": True,
                                                                        "notes": "Come to office hours.", "sessions_missed": 3})
    assert r.status_code == 200, r.get_json()
    out = r.get_json()
    assert out["courses"][0]["status"] == "done"
    assert len(out["applied"]["excused"]) == 1 and len(out["applied"]["dates"]) == len(work) - 1
    assert fake.excused[0][2] == DEVON
    # New dates land at the course's default due time, not 11:59 PM.
    from datetime import datetime as dt

    dues = [dt.fromisoformat(v.replace("Z", "+00:00")).astimezone(TZ) for (cid, _a, _s), v in fake.overrides.items() if cid == COURSE_ID]
    assert dues and all((d.hour, d.minute) == (9, 0) for d in dues)
    # What the teacher sorted against is kept, so later Canvas changes are caught (watch.py).
    seen = rapp.extensions["request_store"].get("recovery_plans", pid)["courses"][str(COURSE_ID)]["canvas_seen"]
    assert {str(w["assignment_id"]) for w in work} <= set(seen)
    assert any(m["recipients"] == [str(DEVON)] for m in fake.messages)

    # The student sees one plan and ticks things off.
    sp = student.get("/api/recovery").get_json()
    assert sp["mine"][0]["items_to_do"] == len(work)  # required + modified
    plan = student.get(f"/api/recovery/plans/{pid}").get_json()
    assert plan["relation"] == "student" and plan["student_email"] == "" and plan["log"] == []
    lab = next(i for i in plan["courses"][0]["items"] if i["name"] == "Lab makeup")
    r = student.post(f"/api/recovery/plans/{pid}/items/{lab['id']}/done", {"done": True})
    assert r.get_json()["items_done"] == 1
    assert student.post(f"/api/recovery/plans/{pid}/courses/{COURSE_ID}", {"items": []}).status_code == 403
    home = student.get("/api/home").get_json()["items"]
    assert any(i["area"] == "recovery" and "left to do" in i["detail"] for i in home)

    # The coordinator sees it all and closes it.
    assert noor.get("/api/recovery").get_json()["all"][0]["filled"] == 1
    assert noor.post(f"/api/recovery/plans/{pid}/remind").get_json()["sent"] == 0
    assert noor.post(f"/api/recovery/plans/{pid}/status", {"status": "closed"}).get_json()["status"] == "closed"
    other = Person(rapp, fake, 1004, STUDENT_ROLE, "other@school.test", "Other Student")
    assert other.get(f"/api/recovery/plans/{pid}").status_code == 403
    assert noor.post(f"/api/recovery/plans/{pid}/delete").status_code == 200


# --- College counseling -------------------------------------------------------------------


@pytest.fixture
def chris(rapp, fake, admin):
    name_people(rapp, admin, "counseling", [{"id": CHRIS, "name": "Chris Counselor"}])
    return Person(rapp, fake, CHRIS, INSTRUCTOR_ROLE, "chris@school.test", "Chris Counselor")


def senior_email():
    t = today()
    senior = (t.year if t.month >= 7 else t.year - 1) + 1
    return f"devon{senior % 100}@school.test", senior


def test_college_counseling(rapp, fake, chris, teacher):
    email, senior = senior_email()
    fake.histories[DEVON] = [{"id": COURSE_ID, "course_code": "M100", "name": "Algebra 1", "term": {"name": "2026-27"},
                              "teachers": [{"id": TEACHER_ID, "display_name": "Taylor Teacher"}]}]
    student = Person(rapp, fake, DEVON, STUDENT_ROLE, email, "Devon Dogwood")

    # A counselor opens a questionnaire from a starting point.
    base = chris.get("/api/counseling").get_json()
    tpl = next(t for t in base["templates"] if t["key"] == "conference")
    r = chris.post("/api/counseling/questionnaires", {"title": tpl["title"], "intro": tpl["intro"], "status": "open",
                                                      "class_of": [senior], "questions": tpl["questions"]})
    qid = r.get_json()["questionnaires"][0]["id"]
    assert student.get("/api/counseling").get_json()["student"]["forms"][0]["id"] == qid
    assert any(i["area"] == "counseling" for i in student.get("/api/home").get_json()["items"])

    # A draft, then sending needs every required answer.
    assert student.post(f"/api/counseling/answers/{qid}", {"answers": {"heard": "Mostly"}}).status_code == 200
    r = student.post(f"/api/counseling/answers/{qid}", {"answers": {"heard": "Mostly"}, "submit": True})
    assert r.status_code == 400 and "required" in r.get_json()["message"]
    answers = {q["id"]: (q["options"][0] if q["type"] == "choice" else "4" if q["type"] == "scale" else "")
               for q in tpl["questions"]}
    r = student.post(f"/api/counseling/answers/{qid}", {"answers": answers, "submit": True})
    assert r.get_json()["forms"][0]["mine"]["status"] == "submitted"
    r_answers = r.get_json()["forms"][0]["mine"]["answers"]
    resp = chris.get(f"/api/counseling/questionnaires/{qid}/responses").get_json()
    assert len(resp["responses"]) == 1 and resp["summary"]["value"]["4"] == 1
    assert student.get(f"/api/counseling/questionnaires/{qid}/responses").status_code == 403

    # A college list, seen by the counselor.
    soon = str(today() + timedelta(days=10))
    r = student.post(f"/api/counseling/students/{DEVON}/colleges", {"colleges": [
        {"name": "Reed College", "plan": "Early Decision", "deadline": soon, "stage": "Applying"},
        {"name": "UW", "plan": "Regular Decision", "deadline": soon, "stage": "Admitted"}]})
    assert r.get_json()["progress"]["colleges"] == 2
    assert student.post("/api/counseling/students/1004/colleges", {"colleges": []}).status_code == 403
    assert [d["name"] for d in chris.get("/api/counseling/deadlines").get_json()["deadlines"]] == ["Reed College"]
    res = chris.get(f"/api/counseling/results?class_of={senior}").get_json()
    assert res["colleges"][0]["name"] == "UW" and res["colleges"][0]["admitted"] == 1

    # A letter request, answered by the teacher.
    teachers = student.get("/api/counseling/teachers").get_json()["teachers"]
    assert teachers[0]["id"] == TEACHER_ID and teachers[0]["courses"] == ["Algebra 1"]
    rq = {q["id"]: "An answer" for q in base["rec"]["questions"]}
    r = student.post("/api/counseling/recs", {"teacher_id": TEACHER_ID, "answers": rq})
    assert r.status_code == 201, r.get_json()
    assert student.post("/api/counseling/recs", {"teacher_id": TEACHER_ID, "answers": rq}).status_code == 400  # twice
    letters = teacher.get("/api/counseling").get_json()["letters"]
    assert letters[0]["student_name"] == "Devon Dogwood" and letters[0]["answers"]["topic"] == "An answer"
    assert letters[0]["shared"] == []  # questionnaires stay with counselors unless shared
    q = next(x for x in chris.get("/api/counseling").get_json()["questionnaires"] if x["id"] == qid)
    chris.post("/api/counseling/questionnaires", {**q, "share_with_letters": True})
    shared = teacher.get("/api/counseling").get_json()["letters"][0]["shared"]
    assert [s["title"] for s in shared] == [tpl["title"]] and shared[0]["answers"] == r_answers
    r = teacher.post(f"/api/counseling/students/{DEVON}/recs/{letters[0]['id']}", {"status": "declined"})
    assert r.status_code == 400  # a note is needed
    r = teacher.post(f"/api/counseling/students/{DEVON}/recs/{letters[0]['id']}", {"status": "accepted"})
    assert r.get_json()["letters"][0]["status"] == "accepted"
    load = chris.get("/api/counseling/letters").get_json()
    assert load["teachers"][0]["accepted"] == 1 and load["short"][0]["writing"] == 1

    # Notes are for counselors only.
    chris.post(f"/api/counseling/students/{DEVON}/notes", {"text": "Called home."})
    assert chris.get(f"/api/counseling/students/{DEVON}").get_json()["notes"][0]["text"] == "Called home."
    assert "notes" not in student.get(f"/api/counseling/students/{DEVON}").get_json()
    assert teacher.get(f"/api/counseling/students/{DEVON}").status_code == 403


def test_messages_settings_and_each_teachers_summary_choice(rapp, fake, admin, teacher):
    r = admin.post("/api/settings/admins", {"values": {"student_messages": True, "first_notice": "digest", "teacher_reminders": True}})
    assert r.status_code == 200, r.get_json()
    assert admin.post("/api/settings/admins", {"values": {"first_notice": "sometimes"}}).status_code == 400
    with rapp.app_context():
        settings_store.forget()
        assert settings_store.school().student_messages and settings_store.school().first_notice == "digest"
    # No sender is set up in tests, so there's no summary to choose, and first messages still go right away.
    assert teacher.get("/api/home").get_json()["summary"] is None
    assert teacher.post("/api/home/summary", {"digest": "weekly"}).get_json()["digest"] == "weekly"
    assert teacher.post("/api/home/summary", {"digest": "hourly"}).status_code == 400


def test_counselors_choose_which_grades_see_college_counseling(rapp, fake, chris, admin):
    email, senior = senior_email()
    sophomore = senior + 2
    soph = Person(rapp, fake, 1005, STUDENT_ROLE, f"sami{sophomore % 100}@school.test", "Sami Soph")
    assert "/counseling" not in soph.get("/home").get_data(as_text=True)  # juniors and seniors by default

    # A counselor adds grade 10 on the Settings page.
    r = chris.post("/api/settings/counseling", {"values": {"counseling_grades": [10, 11, 12]}})
    assert r.status_code == 200, r.get_json()
    assert chris.post("/api/settings/counseling", {"values": {"counseling_grades": [13]}}).status_code == 400
    with rapp.app_context():
        settings_store.forget()
    assert "/counseling" in soph.get("/home").get_data(as_text=True)
    assert soph.get("/api/counseling").get_json()["student"]["keeps_list"] is True

    # Back to 11 and 12: a questionnaire for the class still opens it for them, without a college list.
    chris.post("/api/settings/counseling", {"values": {"counseling_grades": [11, 12]}})
    with rapp.app_context():
        settings_store.forget()
    tpl = next(t for t in chris.get("/api/counseling").get_json()["templates"] if t["key"] == "activities")
    r = chris.post("/api/counseling/questionnaires", {"title": "Interests", "intro": "", "status": "open",
                                                      "class_of": [sophomore], "questions": tpl["questions"]})
    assert r.status_code in (200, 201), r.get_json()
    assert "/counseling" in soph.get("/home").get_data(as_text=True)
    assert soph.get("/api/counseling").get_json()["student"]["keeps_list"] is False


def test_counselors_keep_only_the_parts_they_use(rapp, fake, chris, teacher):
    email, senior = senior_email()
    fake.histories[DEVON] = [{"id": COURSE_ID, "course_code": "M100", "name": "Algebra 1", "term": {"name": "2026-27"},
                              "teachers": [{"id": TEACHER_ID, "display_name": "Taylor Teacher"}]}]
    student = Person(rapp, fake, DEVON, STUDENT_ROLE, email, "Devon Dogwood")
    # A letter request while letters are on.
    tid = student.get("/api/counseling/teachers").get_json()["teachers"][0]["id"]
    assert student.post("/api/counseling/recs", {"teacher_id": tid, "answers": {}}).status_code in (200, 201, 400)

    r = chris.post("/api/settings/counseling", {"values": {"counseling_parts": ["questionnaires", "nonsense"],
                                                           "counseling_feedback": "Scoir does lists and letters."}})
    assert r.status_code == 200, r.get_json()
    with rapp.app_context():
        settings_store.forget()
        assert settings_store.school().counseling_parts == ("questionnaires",)
        assert "Scoir" in settings_store.school().counseling_feedback

    base = student.get("/api/counseling").get_json()
    assert base["parts"] == ["questionnaires"] and base["student"]["colleges"] == [] and base["student"]["recs"] == []
    assert not base["student"]["can_request"] and base["student"]["keeps_list"] is False
    assert student.post(f"/api/counseling/students/{DEVON}/colleges", {"colleges": []}).status_code == 404
    assert student.post("/api/counseling/recs", {"teacher_id": tid, "answers": {}}).status_code == 404
    assert chris.get("/api/counseling/deadlines").status_code == 404
    assert chris.get("/api/counseling/letters").status_code == 404
    assert teacher.get("/api/counseling").get_json()["letters"] == []
    assert not any(i["area"] == "counseling" for i in teacher.get("/api/home").get_json()["items"])
    assert "/counseling" in student.get("/home").get_data(as_text=True)  # questionnaires still there for seniors

    # Nothing student-facing on: seniors no longer see it.
    chris.post("/api/settings/counseling", {"values": {"counseling_parts": ["notes"]}})
    with rapp.app_context():
        settings_store.forget()
    assert "/counseling" not in student.get("/home").get_data(as_text=True)
