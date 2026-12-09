"""Course evaluations: who sees what, opening a course, answering,
review before teachers see anything, and the copy to BigQuery."""

import json

import pytest

from insights import evals, jobs
from insights.evals import DEFAULT_FORM, clean_form

from .fake_canvas import COURSE_ID, SECOND_COURSE_ID, TEACHER_ID
from .test_curriculum import INSTRUCTOR_ROLE
from .test_desk import ADMIN_ROLE, DEVON, STUDENT_ROLE, FakeCalendar, Person
from .test_jobs import FakeGoogle, Resp

REVIEWER = 11


@pytest.fixture
def eapp(make_app):
    from insights import desk, school

    desk.forget_courses()
    school.forget_all()
    app = make_app(bigquery_dataset="insights", evals_bigquery_table="CourseEvals.Student_Responses")
    app.extensions["calendar"] = FakeCalendar()
    yield app
    desk.forget_courses()


@pytest.fixture
def admin(eapp, fake):
    return Person(eapp, fake, TEACHER_ID, ADMIN_ROLE, "head@school.test", "Avery Admin")


@pytest.fixture
def reviewer(eapp, fake, admin):
    r = admin.post("/api/settings/evals/editors", {"people": [{"id": REVIEWER, "name": "Sue Head"}]})
    assert r.status_code == 200, r.get_json()
    from insights import settings_store

    with eapp.app_context():
        settings_store.forget()
    return Person(eapp, fake, REVIEWER, INSTRUCTOR_ROLE, "sue@school.test", "Sue Head")


@pytest.fixture
def teacher(eapp, fake):
    return Person(eapp, fake, TEACHER_ID, INSTRUCTOR_ROLE, "taylor@school.test", "Taylor Teacher")


@pytest.fixture
def student(eapp, fake):
    return Person(eapp, fake, DEVON, STUDENT_ROLE, "devon@school.test", "Devon Dogwood")


def full_answers(form=DEFAULT_FORM, value="Agree"):
    answers = {q["key"]: value for s in form["sections"] for q in s["questions"]}
    comments = {"stength_comment": "Explains things clearly.", "growth_comment": "Post the slides after class."}
    return {"answers": answers, "comments": comments}


@pytest.fixture
def running(reviewer, teacher):
    r = reviewer.post("/api/evals/terms", {"school_year": "2026-2027", "semester": "Fall"})
    assert r.status_code == 200, r.get_json()
    r = teacher.post(f"/api/evals/courses/{SECOND_COURSE_ID}/open", {"minutes": 20})
    assert r.status_code == 200, r.get_json()
    return r.get_json()["id"]


# --- Who sees what -----------------------------------------------------------------


def test_admins_dont_see_responses_unless_named(admin, reviewer, student):
    assert admin.get("/api/evals/review").status_code == 403
    assert student.get("/api/evals/review").status_code == 403
    assert reviewer.get("/api/evals/review").status_code == 200
    assert "Course evaluations" in reviewer.get("/requests").get_data(as_text=True)


def test_questions_are_fixed_when_a_term_starts(reviewer):
    reviewer.post("/api/evals/terms", {"school_year": "2026-2027", "semester": "Fall"})
    form = reviewer.get("/api/evals/form").get_json()["form"]
    form["sections"][0]["questions"][0]["text"] = "Homework is the right amount."
    form["sections"][0]["questions"].append({"key": "", "text": "A brand new statement."})
    r = reviewer.post("/api/evals/form", {"form": form})
    assert r.status_code == 200, r.get_json()
    saved = r.get_json()["form"]["sections"][0]["questions"]
    assert saved[0]["key"] == "balance_1" and saved[-1]["key"] == "balance_5"
    assert reviewer.post("/api/evals/terms", {"school_year": "2026-2027", "semester": "Fall"}).status_code == 400


def test_clean_form_keeps_and_retires_keys():
    form = json.loads(json.dumps(DEFAULT_FORM))
    form["sections"][0]["questions"].pop(1)  # balance_2 removed
    out = clean_form(form, DEFAULT_FORM)
    assert "balance_2" in out["retired"]
    form = json.loads(json.dumps(out))
    form["sections"][0]["questions"].append({"key": "", "text": "New"})
    again = clean_form(form, out)
    assert again["sections"][0]["questions"][-1]["key"] == "balance_5"  # not balance_2 again
    with pytest.raises(evals.Refusal):
        clean_form({**DEFAULT_FORM, "sections": [{"title": "X", "questions": [{"key": "email", "text": "?"}]}]}, DEFAULT_FORM)


# --- Opening and answering ---------------------------------------------------------------


def test_teachers_open_only_their_courses(reviewer, teacher, student):
    assert teacher.post(f"/api/evals/courses/{SECOND_COURSE_ID}/open", {"minutes": 20}).status_code == 400  # no term yet
    reviewer.post("/api/evals/terms", {"school_year": "2026-2027", "semester": "Fall"})
    assert student.post(f"/api/evals/courses/{SECOND_COURSE_ID}/open", {"minutes": 20}).status_code == 403
    assert teacher.post(f"/api/evals/courses/{SECOND_COURSE_ID}/open", {"minutes": 2}).status_code == 400
    r = teacher.post(f"/api/evals/courses/{SECOND_COURSE_ID}/open", {"minutes": 20})
    assert r.get_json()["state"] == "open"
    assert r.get_json()["teacher_label"] == "Taylor" and r.get_json()["course_label"] == "Chemistry"


def test_students_answer_once(running, student, teacher):
    home = student.get("/api/evals").get_json()
    assert [w["window"] for w in home["to_answer"]] == [running]
    form = student.get(f"/api/evals/windows/{running}/form").get_json()["form"]
    body = full_answers(form)
    body["answers"].pop("balance_1")
    assert student.post(f"/api/evals/windows/{running}/responses", body).status_code == 400
    body = full_answers(form)
    body["answers"]["balance_2"] = "Disagree"
    r = student.post(f"/api/evals/windows/{running}/responses", body)
    assert r.status_code == 400 and "Balance" in r.get_json()["message"]  # a comment is needed
    body["comments"]["balance_comment"] = "Too much homework some weeks."
    assert student.post(f"/api/evals/windows/{running}/responses", body).status_code == 200
    assert student.post(f"/api/evals/windows/{running}/responses", body).status_code == 409
    home = student.get("/api/evals").get_json()
    assert home["to_answer"] == [] and len(home["answered"]) == 1
    row = next(c for c in teacher.get("/api/evals").get_json()["teaching"] if c["course_id"] == SECOND_COURSE_ID)
    assert row["window"]["responses"] == 1


def test_closed_evaluations_take_no_answers(running, student, teacher):
    assert teacher.post(f"/api/evals/windows/{running}/close").status_code == 200
    assert student.post(f"/api/evals/windows/{running}/responses", full_answers()).status_code == 400


# --- Review, then the teacher -----------------------------------------------------------------


def test_teachers_see_results_only_after_review_and_never_names(running, student, teacher, reviewer):
    body = full_answers()
    body["comments"]["anything_else_comment"] = "Something only my friends know about."
    student.post(f"/api/evals/windows/{running}/responses", body)
    assert teacher.get(f"/api/evals/results/{running}").status_code == 404
    assert reviewer.post(f"/api/evals/review/windows/{running}/decision", {"approve": True}).status_code == 400  # still open
    teacher.post(f"/api/evals/windows/{running}/close")
    r = reviewer.get(f"/api/evals/review/windows/{running}").get_json()
    assert "Devon" not in json.dumps(r)
    alias = r["responses"][0]["response"]
    assert reviewer.post(f"/api/evals/review/windows/{running}/reveal", {"response": alias}).status_code == 400  # needs a reason
    out = reviewer.post(f"/api/evals/review/windows/{running}/reveal", {"response": alias, "reason": "Follow up on a concern"}).get_json()
    assert out["name"] == "Devon Dogwood"
    assert reviewer.get(f"/api/evals/review/windows/{running}").get_json()["reveals"][0]["reason"] == "Follow up on a concern"
    reviewer.post(f"/api/evals/review/windows/{running}/hide", {"response": alias, "key": "anything_else_comment"})
    assert reviewer.post(f"/api/evals/review/windows/{running}/decision", {"approve": True, "note": "Nice work."}).status_code == 200
    res = teacher.get(f"/api/evals/results/{running}")
    assert res.status_code == 200
    text = json.dumps(res.get_json())
    assert "Devon" not in text and "devon@" not in text and "only my friends" not in text
    assert "Explains things clearly." in text and res.get_json()["note"] == "Nice work."
    assert res.get_json()["sections"][0]["mean"] == 4.0
    assert teacher.get("/api/evals").get_json()["results"][0]["window"] == running


def test_other_teachers_and_students_cant_read_results(running, student, reviewer, teacher, eapp, fake):
    teacher.post(f"/api/evals/windows/{running}/close")
    reviewer.post(f"/api/evals/review/windows/{running}/decision", {"approve": True})
    other = Person(eapp, fake, 8, INSTRUCTOR_ROLE, "sam@school.test", "Sam Teacher")
    assert other.get(f"/api/evals/results/{running}").status_code == 404
    assert student.get(f"/api/evals/results/{running}").status_code == 404
    assert student.get(f"/api/evals/review/windows/{running}").status_code == 403


# --- BigQuery ---------------------------------------------------------------------------------


class FakeBigQuery(FakeGoogle):
    def __init__(self):
        super().__init__()
        self.fields = [{"name": n, "type": "STRING"} for n in
                       ["name", "email", "teacher", "course", "date_submitted", "school_year", "semester"]
                       + [q["key"] for s in DEFAULT_FORM["sections"] for q in s["questions"]]
                       + [s["comment_key"] for s in DEFAULT_FORM["sections"]] + [o["key"] for o in DEFAULT_FORM["open"]]]
        self.patched = []

    def get(self, url, params=None, headers=None, timeout=None):
        if "/tables/" in url:
            return Resp(200, {"schema": {"fields": self.fields}})
        return super().get(url, params, headers, timeout)

    def patch(self, url, json=None, headers=None, timeout=None):
        self.patched.append([f["name"] for f in json["schema"]["fields"]][len(self.fields):])
        self.fields = json["schema"]["fields"]
        return Resp(200, {})

    def post(self, url, json=None, data=None, headers=None, timeout=None):
        if url.endswith("/queries"):
            nq = sum(len(s["questions"]) for s in DEFAULT_FORM["sections"])
            nc = len(DEFAULT_FORM["sections"]) + len(DEFAULT_FORM["open"])
            return Resp(200, {"jobComplete": True, "rows": [
                {"f": [{"v": "2025-2026"}, {"v": "Fall"}, {"v": "Taylor"}, {"v": "Chemistry"}]
                 + [{"v": "Agree"}] * nq + [{"v": None}] * (nc - 3) + [{"v": "Kind and clear."}, {"v": "Slow down."}, {"v": ""}]}]})
        return super().post(url, json, data, headers, timeout)


def test_responses_go_to_the_schools_table(running, student, teacher, eapp):
    student.post(f"/api/evals/windows/{running}/responses", full_answers())
    bq = FakeBigQuery()
    with eapp.app_context():
        assert jobs.export_evals(eapp, bq, bq) == 1
        row = bq.loads["Student_Responses"][0]
        assert row["teacher"] == "Taylor" and row["course"] == "Chemistry" and row["school_year"] == "2026-2027"
        assert row["semester"] == "Fall" and row["email"] == "devon@school.test" and row["balance_1"] == "Agree"
        assert bq.patched == [["response_id"]]  # new columns are added, never renamed
        long = bq.loads["course_eval_answers"]
        assert {r["question_key"] for r in long} >= {"balance_1", "stength_comment"}
        assert next(r for r in long if r["question_key"] == "balance_1")["answer_value"] == 4
        assert jobs.export_evals(eapp, bq, bq) == 0  # not sent twice
        assert jobs.import_eval_history(eapp, bq, bq) == 1
        hist = eapp.extensions["request_store"].all(evals.HISTORY)
        assert hist[0]["teacher"] == "Taylor" and hist[0]["counts"]["balance_1"][3] == 1


def test_reviewers_share_earlier_terms_with_one_teacher(running, student, teacher, reviewer, eapp, fake):
    bq = FakeBigQuery()
    with eapp.app_context():
        jobs.import_eval_history(eapp, bq, bq)
    h = reviewer.get("/api/evals/review/history").get_json()["history"][0]
    assert h["teacher"] == "Taylor" and h["comments"] == 2 and not h["shared_with_name"]
    assert teacher.get(f"/api/evals/results/history/{h['id']}").status_code == 404
    assert teacher.get(f"/api/evals/review/history/{h['id']}").status_code == 403
    one = reviewer.get(f"/api/evals/review/history/{h['id']}").get_json()
    assert one["choices"][0]["id"] == TEACHER_ID  # their BigQuery name matches
    slow = next(c for o in one["open"] for c in o["comments"] if c["text"] == "Slow down.")
    reviewer.post(f"/api/evals/review/history/{h['id']}/hide", {"id": slow["id"]})
    assert reviewer.post(f"/api/evals/review/history/{h['id']}/share", {"teacher_id": 999}).status_code == 400
    assert reviewer.post(f"/api/evals/review/history/{h['id']}/share", {"teacher_id": TEACHER_ID, "note": "From last year."}).status_code == 200
    r = teacher.get(f"/api/evals/results/history/{h['id']}").get_json()
    text = json.dumps(r)
    assert "Kind and clear." in text and "Slow down." not in text and r["note"] == "From last year."
    assert r["sections"][0]["questions"][0]["counts"] == [0, 0, 0, 1, 0]
    assert any(x.get("history") == h["id"] for x in teacher.get("/api/evals").get_json()["results"])
    other = Person(eapp, fake, 8, INSTRUCTOR_ROLE, "sam@school.test", "Sam Teacher")
    assert other.get(f"/api/evals/results/history/{h['id']}").status_code == 404
    # The nightly copy keeps what reviewers decided.
    with eapp.app_context():
        jobs.import_eval_history(eapp, bq, bq)
    assert teacher.get(f"/api/evals/results/history/{h['id']}").status_code == 200
    reviewer.post(f"/api/evals/review/history/{h['id']}/share", {"teacher_id": None})
    assert teacher.get(f"/api/evals/results/history/{h['id']}").status_code == 404


def test_reviewers_see_each_teacher_across_terms(running, student, teacher, reviewer, eapp):
    student.post(f"/api/evals/windows/{running}/responses", full_answers())
    bq = FakeBigQuery()
    with eapp.app_context():
        jobs.import_eval_history(eapp, bq, bq)
    assert teacher.get("/api/evals/review/teachers").status_code == 403
    cards = reviewer.get("/api/evals/review/teachers").get_json()["teachers"]
    t = next(c for c in cards if c["label"] == "Taylor")
    assert t["latest"] == "2026-2027 Fall" and t["previous"] == "2025-2026 Fall" and t["latest_avg"] == 4.0
    d = reviewer.get("/api/evals/review/teachers/Taylor").get_json()
    assert [r["source"] for r in d["rows"]] == ["earlier", "insights"]
    assert d["latest"]["n"] == 1 and "Devon" not in json.dumps(d)
    assert reviewer.get("/api/evals/review/teachers/Nobody").status_code == 404


def test_teacher_names_are_matched_ahead_of_time(reviewer, teacher, eapp, fake):
    bq = FakeBigQuery()
    with eapp.app_context():
        jobs.import_eval_history(eapp, bq, bq)
        eapp.extensions["request_store"].put("evals_history", "old-tim", {"school_year": "2024-2025", "semester": "Fall",
                                                                          "teacher": "Tim", "course": "Calculus", "n": 3, "counts": {}})
    teacher.get("/requests")  # Taylor has opened Insights
    d = reviewer.get("/api/evals/review/teacher-names").get_json()
    names = {n["label"]: n for n in d["names"]}
    assert names["Taylor"]["suggested"] == [TEACHER_ID] and names["Taylor"]["teacher"] is None
    # Taylor's BigQuery name is "Tim" (say); matched before any evaluation opens.
    assert reviewer.post("/api/evals/review/teacher-names", {"label": "Tim", "teacher_id": 999}).status_code == 400
    assert reviewer.post("/api/evals/review/teacher-names", {"label": "Tim", "teacher_id": TEACHER_ID}).status_code == 200
    names = {n["label"]: n for n in reviewer.get("/api/evals/review/teacher-names").get_json()["names"]}
    assert names["Tim"]["teacher"]["id"] == TEACHER_ID
    reviewer.post("/api/evals/terms", {"school_year": "2026-2027", "semester": "Fall"})
    w = teacher.post(f"/api/evals/courses/{SECOND_COURSE_ID}/open", {"minutes": 20}).get_json()
    assert w["teacher_label"] == "Tim"
    # A new teacher whose first name is taken gets a last initial.
    with eapp.test_request_context():
        assert evals.teacher_label_for(4242, "Tim Other") == "Tim O."
    assert reviewer.post("/api/evals/review/teacher-names", {"label": "Tim", "teacher_id": None}).status_code == 200


def test_faculty_view_is_counts_only_for_reviewers(running, student, teacher, reviewer, eapp):
    student.post(f"/api/evals/windows/{running}/responses", full_answers())
    bq = FakeBigQuery()
    with eapp.app_context():
        jobs.import_eval_history(eapp, bq, bq)
    assert teacher.get("/api/evals/review/faculty").status_code == 403
    d = reviewer.get("/api/evals/review/faculty").get_json()
    sources = sorted(r["source"] for r in d["rows"])
    assert sources == ["earlier", "insights"]
    mine = next(r for r in d["rows"] if r["source"] == "insights")
    assert mine["teacher"] == "Taylor" and mine["n"] == 1 and mine["counts"]["balance_1"][3] == 1
    text = json.dumps(d)
    assert "Devon" not in text and "Explains things clearly" not in text


def test_reviewers_put_course_names_in_departments(running, student, teacher, reviewer, eapp):
    """Earlier terms only have a course name (from the form used before Insights)."""
    student.post(f"/api/evals/windows/{running}/responses", full_answers())
    bq = FakeBigQuery()
    with eapp.app_context():
        jobs.import_eval_history(eapp, bq, bq)
    earlier = next(r for r in reviewer.get("/api/evals/review/faculty").get_json()["rows"] if r["source"] == "earlier")
    before = earlier["department"]
    assert before in ("Not set", "Other")  # no departments set up yet
    d = reviewer.get("/api/evals/review/course-departments").get_json()
    names = {c["course"]: c for c in d["courses"]}
    assert earlier["course"] in names and names[earlier["course"]]["earlier"] and not names[earlier["course"]]["department"]
    assert teacher.post("/api/evals/review/course-departments", {"courses": [earlier["course"]], "department": "Math"}).status_code == 403
    assert reviewer.post("/api/evals/review/course-departments", {"courses": [earlier["course"].upper()], "department": "Math"}).status_code == 200
    earlier = next(r for r in reviewer.get("/api/evals/review/faculty").get_json()["rows"] if r["source"] == "earlier")
    assert earlier["department"] == "Math"
    assert "Math" in reviewer.get("/api/evals/review/course-departments").get_json()["departments"]
    reviewer.post("/api/evals/review/course-departments", {"courses": [earlier["course"]], "department": ""})
    earlier = next(r for r in reviewer.get("/api/evals/review/faculty").get_json()["rows"] if r["source"] == "earlier")
    assert earlier["department"] == before


def test_reviewers_see_who_hasnt_answered(running, student, teacher, reviewer, fake):
    d = reviewer.get("/api/evals/review/missing?term=2026-2027-fall").get_json()
    c = d["courses"][0]
    names = {p["name"] for p in c["missing"]}
    assert c["enrolled"] == len(c["missing"]) and "Devon Dogwood" in names
    student.post(f"/api/evals/windows/{running}/responses", full_answers())
    c = reviewer.get("/api/evals/review/missing?term=2026-2027-fall").get_json()["courses"][0]
    assert "Devon Dogwood" not in {p["name"] for p in c["missing"]} and c["answered"] == 1
    assert teacher.get("/api/evals/review/missing?term=2026-2027-fall").status_code == 403
    # Teachers never get the class list back.
    assert "roster" not in json.dumps(teacher.get("/api/evals").get_json())


def test_teachers_open_one_section_at_a_time(reviewer, teacher, student):
    from .fake_canvas import COURSE_ID

    reviewer.post("/api/evals/terms", {"school_year": "2026-2027", "semester": "Fall"})
    sections = teacher.get(f"/api/evals/courses/{COURSE_ID}/sections").get_json()["sections"]
    assert [s["id"] for s in sections] == [501, 502]
    assert student.get(f"/api/evals/courses/{COURSE_ID}/sections").status_code == 403
    assert teacher.post(f"/api/evals/courses/{COURSE_ID}/open", {"minutes": 20, "section_ids": [999]}).status_code == 400
    # Block 5 first: Devon is in Block 2, so it isn't open for him.
    w = teacher.post(f"/api/evals/courses/{COURSE_ID}/open", {"minutes": 20, "section_ids": [502]}).get_json()
    assert w["state"] == "open" and [(s["id"], s["state"], s["enrolled"]) for s in w["sections"]] == [("502", "open", 9)]
    assert student.get("/api/evals").get_json()["to_answer"] == []
    assert student.post(f"/api/evals/windows/{w['id']}/responses", full_answers()).status_code == 400
    teacher.post(f"/api/evals/windows/{w['id']}/close", {"section_id": "502"})
    # Then Block 2, where Devon answers; one set of results for the course.
    w = teacher.post(f"/api/evals/courses/{COURSE_ID}/open", {"minutes": 20, "section_ids": [501]}).get_json()
    assert {s["id"]: s["state"] for s in w["sections"]} == {"501": "open", "502": "closed"}
    assert [x["window"] for x in student.get("/api/evals").get_json()["to_answer"]] == [w["id"]]
    assert student.post(f"/api/evals/windows/{w['id']}/responses", full_answers()).status_code == 200
    row = next(c for c in teacher.get("/api/evals").get_json()["teaching"] if c["course_id"] == COURSE_ID)
    assert {s["id"]: s["responses"] for s in row["window"]["sections"]} == {"501": 1, "502": 0}
    assert row["window"]["responses"] == 1
    # Reviewers' "still to answer" lists only students in sections it was opened for.
    missing = reviewer.get("/api/evals/review/missing?term=" + w["term"]).get_json()["courses"][0]
    assert missing["enrolled"] == 18 and missing["answered"] == 1


def test_make_up_lets_students_who_missed_it_finish(running, student, teacher, reviewer, eapp, fake):
    from .test_desk import let_students_hear

    teacher.post(f"/api/evals/windows/{running}/close")
    assert student.get("/api/evals").get_json()["to_answer"] == []
    assert student.post(f"/api/evals/windows/{running}/responses", full_answers()).status_code == 400
    tid = "2026-2027-fall"
    assert reviewer.post(f"/api/evals/terms/{tid}/remind").status_code == 400  # no make-up yet
    assert teacher.post(f"/api/evals/terms/{tid}/catchup", {"until": "2099-01-01"}).status_code == 403
    assert reviewer.post(f"/api/evals/terms/{tid}/catchup", {"until": "2099-01-01"}).status_code == 400  # too far
    with eapp.app_context():
        today = evals._now().astimezone(evals._tz()).date()
    assert reviewer.post(f"/api/evals/terms/{tid}/catchup", {"until": str(today)}).status_code == 200
    # Devon was on the class list and hasn't answered: he can now, on his own.
    home = student.get("/api/evals").get_json()
    assert [(w["window"], w["makeup"]) for w in home["to_answer"]] == [(running, True)]
    item = next(i for i in student.get("/api/home").get_json()["items"] if i["area"] == "evals")
    assert item["title"] == "1 course evaluation to finish" and item["urgent"]
    # Messages to students are off by default; then one to each who still owes one.
    assert reviewer.post(f"/api/evals/terms/{tid}/remind").status_code == 400
    let_students_hear(eapp)
    sent = reviewer.post(f"/api/evals/terms/{tid}/remind").get_json()["sent"]
    assert sent == reviewer.get(f"/api/evals/review/missing?term={tid}").get_json()["courses"][0]["enrolled"]
    msg = fake.messages[-1]
    assert msg.get("bulk_message") == "true" and "Course evaluations" in msg["body"]
    assert student.post(f"/api/evals/windows/{running}/responses", full_answers()).status_code == 200
    assert student.get("/api/evals").get_json()["to_answer"] == []
    # Shared results still take make-up answers: they join what the teacher sees.
    reviewer.post(f"/api/evals/review/windows/{running}/decision", {"approve": True})
    other = reviewer.get(f"/api/evals/review/missing?term={tid}").get_json()
    assert other["catchup_until"] and other["courses"][0]["shared"]
    assert all(p["makeup"] for p in other["courses"][0]["missing"])
    reviewer.post(f"/api/evals/terms/{tid}/catchup", {"until": ""})
    assert not reviewer.get(f"/api/evals/review/missing?term={tid}").get_json()["catchup_until"]


def test_reviewers_open_one_section_for_a_teacher(reviewer, student):
    from .fake_canvas import COURSE_ID, TEACHER_ID

    reviewer.post("/api/evals/terms", {"school_year": "2026-2027", "semester": "Fall"})
    assert [s["id"] for s in reviewer.get(f"/api/evals/courses/{COURSE_ID}/sections").get_json()["sections"]] == [501, 502]
    w = reviewer.post(f"/api/evals/courses/{COURSE_ID}/open", {"teacher_id": TEACHER_ID, "teacher_name": "Taylor Teacher",
                                                              "course_name": "Algebra 1", "minutes": 20,
                                                              "section_ids": [501]}).get_json()
    assert [(s["id"], s["state"]) for s in w["sections"]] == [("501", "open")]
    assert [x["window"] for x in student.get("/api/evals").get_json()["to_answer"]] == [w["id"]]  # Devon is in 501


def test_make_up_picks_up_courses_that_close_later_and_messages_only_new(reviewer, teacher, student, eapp, fake):
    from .fake_canvas import COURSE_ID
    from .test_desk import let_students_hear

    reviewer.post("/api/evals/terms", {"school_year": "2026-2027", "semester": "Fall"})
    tid = "2026-2027-fall"
    with eapp.app_context():
        today = evals._now().astimezone(evals._tz()).date()
    reviewer.post(f"/api/evals/terms/{tid}/catchup", {"until": str(today)})
    let_students_hear(eapp)
    # Opened by section after the make-up started: Devon's section (501) closes, 502 is still open.
    teacher.post(f"/api/evals/courses/{COURSE_ID}/open", {"minutes": 20, "section_ids": [501]})
    w = teacher.post(f"/api/evals/courses/{COURSE_ID}/open", {"minutes": 20, "section_ids": [502]}).get_json()
    teacher.post(f"/api/evals/windows/{w['id']}/close", {"section_id": "501"})
    assert w["state"] == "open"
    rows = student.get("/api/evals").get_json()["to_answer"]
    assert [(r["window"], r["makeup"]) for r in rows] == [(w["id"], True)]
    missing = reviewer.get(f"/api/evals/review/missing?term={tid}").get_json()
    devon = next(p for p in missing["courses"][0]["missing"] if p["id"] == DEVON)
    assert devon["makeup"] and sum(p["makeup"] for p in missing["courses"][0]["missing"]) == 9  # section 501 only
    first = reviewer.post(f"/api/evals/terms/{tid}/remind", {}).get_json()
    assert first["sent"] == 9 and DEVON in first["reminded_ids"]
    # Section 502 closes later: only its students are new.
    teacher.post(f"/api/evals/windows/{w['id']}/close", {"section_id": "502"})
    again = reviewer.post(f"/api/evals/terms/{tid}/remind", {"only_new": True}).get_json()
    assert again["sent"] == 9 and len(again["reminded_ids"]) == 18
    assert reviewer.post(f"/api/evals/terms/{tid}/remind", {"only_new": True}).get_json()["sent"] == 0


def test_make_up_by_section_with_a_class_list_kept_before_sections_were(reviewer, teacher, student, eapp):
    from .fake_canvas import COURSE_ID

    reviewer.post("/api/evals/terms", {"school_year": "2026-2027", "semester": "Fall"})
    tid = "2026-2027-fall"
    teacher.post(f"/api/evals/courses/{COURSE_ID}/open", {"minutes": 20, "section_ids": [501]})
    w = teacher.post(f"/api/evals/courses/{COURSE_ID}/open", {"minutes": 20, "section_ids": [502]}).get_json()
    teacher.post(f"/api/evals/windows/{w['id']}/close")
    with eapp.app_context():  # an older class list: no sections recorded
        evals._store().update(evals.WINDOWS, w["id"], lambda d: {**d, "roster": [{k: v for k, v in p.items() if k != "sections"}
                                                                                  for p in d["roster"]]})
        today = evals._now().astimezone(evals._tz()).date()
    reviewer.post(f"/api/evals/terms/{tid}/catchup", {"until": str(today)})
    # Both sections done: Devon (section 501) can make it up; Canvas says which section he's in.
    assert [(r["window"], r["makeup"]) for r in student.get("/api/evals").get_json()["to_answer"]] == [(w["id"], True)]
    assert student.post(f"/api/evals/windows/{w['id']}/responses", full_answers()).status_code == 200
    missing = reviewer.get(f"/api/evals/review/missing?term={tid}").get_json()["courses"][0]["missing"]
    assert missing and all(p["makeup"] for p in missing)


def test_home_counts_only_the_students_own_course(reviewer, teacher, student, eapp):
    from .fake_canvas import COURSE_ID, SECOND_COURSE_ID

    reviewer.post("/api/evals/terms", {"school_year": "2026-2027", "semester": "Fall"})
    tid = "2026-2027-fall"
    with eapp.app_context():
        today = evals._now().astimezone(evals._tz()).date()
    mine = teacher.post(f"/api/evals/courses/{COURSE_ID}/open", {"minutes": 20}).get_json()
    other = teacher.post(f"/api/evals/courses/{SECOND_COURSE_ID}/open", {"minutes": 20}).get_json()
    for w in (mine, other):
        teacher.post(f"/api/evals/windows/{w['id']}/close")
    with eapp.app_context():  # Devon isn't on the other course's class list (like another section's Canvas course)
        evals._store().update(evals.WINDOWS, other["id"], lambda d: {**d, "roster": [p for p in d["roster"] if p["id"] != DEVON]})
    reviewer.post(f"/api/evals/terms/{tid}/catchup", {"until": str(today)})
    page = [r["window"] for r in student.get("/api/evals").get_json()["to_answer"]]
    item = next(i for i in student.get("/api/home").get_json()["items"] if i["area"] == "evals")
    assert item["title"] == f"{len(page)} course evaluation{'s' if len(page) != 1 else ''} to finish"
    assert mine["id"] in page


def test_two_sections_can_each_be_scheduled(reviewer, teacher):
    from .fake_canvas import COURSE_ID

    reviewer.post("/api/evals/terms", {"school_year": "2026-2027", "semester": "Fall"})
    from datetime import date, timedelta

    day = (date.today() + timedelta(days=2)).isoformat()
    a = teacher.post(f"/api/evals/courses/{COURSE_ID}/open", {"minutes": 20, "start": day + "T09:00", "section_ids": [501]}).get_json()
    b = teacher.post(f"/api/evals/courses/{COURSE_ID}/open", {"minutes": 20, "start": day + "T13:00", "section_ids": [502]}).get_json()
    assert a["id"] == b["id"]
    assert {s["id"]: (s["state"], s["opens_at"][11:16] != "") for s in b["sections"]} == {"501": ("scheduled", True), "502": ("scheduled", True)}
    # Moving one leaves the other alone; cancelling one leaves the other scheduled.
    c = teacher.post(f"/api/evals/courses/{COURSE_ID}/open", {"minutes": 20, "start": day + "T10:00", "section_ids": [501]}).get_json()
    assert len(c["sections"]) == 2
    teacher.post(f"/api/evals/windows/{c['id']}/close", {"section_id": "501"})
    row = next(x for x in teacher.get("/api/evals").get_json()["teaching"] if x["course_id"] == COURSE_ID)
    assert [(s["id"], s["state"]) for s in row["window"]["sections"]] == [("502", "scheduled")]
