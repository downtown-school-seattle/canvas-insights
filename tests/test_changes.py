"""Schedule change requests: asked by a student, approved by their teachers
and advisor, made in Blackbaud by the registrar."""

import pytest

from .fake_canvas import TEACHER_ID
from .test_desk import ADMIN_ROLE, DEVON, STUDENT_ROLE, Person, desk_app, menu_launch, student, teacher  # noqa: F401

ADVISOR = 2101
REGISTRAR = 2102


def setup(app):
    from insights import settings_store

    store = app.extensions["request_store"]
    store.put("planner_meta", "advisees", {"map": {str(DEVON): {"id": ADVISOR, "name": "Ari Advisor"}}})
    with app.app_context():
        settings_store.save_editors("change_processors", [{"id": REGISTRAR, "name": "Reese Registrar"}], "test")


def ask(student, **over):
    return student.post("/api/requests/changes", {"drops": [101], "adds": [{"name": "Ceramics", "code": "ART210"}],
                                                   "reason": "Algebra 1 clashes with orchestra", **over})


def test_off_until_someone_processes_them(student):
    assert student.get("/api/requests/changes/options").status_code == 404
    assert ask(student).status_code == 404
    assert student.get("/api/requests").get_json()["changes"]["on"] is False


def test_drop_add_through_approvals_to_the_registrar(student, teacher, desk_app, fake):
    setup(desk_app)
    opts = student.get("/api/requests/changes/options").get_json()
    assert {c["name"] for c in opts["courses"]} == {"Algebra 1", "Chemistry"} and opts["advisor"] == "Ari Advisor"

    assert ask(student, drops=[424242]).status_code == 400               # not their class
    assert ask(student, drops=[], adds=[]).status_code == 400
    assert ask(student, reason="").status_code == 400
    resp = ask(student)
    assert resp.status_code == 201 and resp.get_json()["status"] == "waiting"
    doc_id = resp.get_json()["id"]
    asked = {m["recipients"][0] for m in fake.messages if "Schedule change" in m.get("subject", "")}
    assert asked >= {str(TEACHER_ID), str(ADVISOR)}

    # The Algebra teacher approves their part; they can't approve the advisor's.
    mine = teacher.get("/api/requests").get_json()["changes"]["approving"]
    assert [d["id"] for d in mine] == [doc_id] and "part:course:101" in mine[0]["relation"]
    assert teacher.post(f"/api/requests/changes/{doc_id}/decision", {"part": "advisor", "decision": "approve"}).status_code == 403
    assert teacher.post(f"/api/requests/changes/{doc_id}/decision", {"part": "course:101", "decision": "decline"}).status_code == 400
    out = teacher.post(f"/api/requests/changes/{doc_id}/decision", {"part": "course:101", "decision": "approve"}).get_json()
    assert out["status"] == "waiting" and out["approvals"]["course:101"]["status"] == "approved"

    # The registrar can't mark it done before the advisor approves (without "anyway").
    registrar = Person(desk_app, fake, REGISTRAR, ADMIN_ROLE.replace("Administrator", "Staff"), "reese@school.test", "Reese Registrar")
    assert registrar.get("/api/requests").get_json()["changes"]["registrar"][0]["id"] == doc_id
    assert registrar.post(f"/api/requests/changes/{doc_id}/finish", {"outcome": "done"}).status_code == 409

    advisor = Person(desk_app, fake, ADVISOR, ADMIN_ROLE.replace("Administrator", "Staff"), "ari@school.test", "Ari Advisor")
    out = advisor.post(f"/api/requests/changes/{doc_id}/decision", {"part": "advisor", "decision": "approve"}).get_json()
    assert out["status"] == "ready"
    assert any(m["recipients"] == [str(REGISTRAR)] and "ready" in m["subject"] for m in fake.messages)

    out = registrar.post(f"/api/requests/changes/{doc_id}/finish", {"outcome": "done", "note": "Moved to Ceramics, block 4"}).get_json()
    assert out["status"] == "done" and out["done_by"] == "Reese Registrar"
    assert student.post(f"/api/requests/changes/{doc_id}/cancel").status_code == 409   # already done
    assert student.get("/api/requests").get_json()["changes"]["mine"][0]["status"] == "done"


def test_a_declined_part_declines_it_and_others_see_nothing(student, teacher, desk_app, fake):
    setup(desk_app)
    doc_id = ask(student).get_json()["id"]
    out = teacher.post(f"/api/requests/changes/{doc_id}/decision",
                       {"part": "course:101", "decision": "decline", "note": "Let's talk first"}).get_json()
    assert out["status"] == "declined"
    other = Person(desk_app, fake, 1006, STUDENT_ROLE, "gray@school.test", "Gray Ginkgo")
    assert other.get(f"/api/requests/changes/{doc_id}").status_code == 403


def test_the_student_can_cancel_while_it_is_open(student, desk_app):
    setup(desk_app)
    doc_id = ask(student, drops=[], adds=[{"name": "Robotics"}]).get_json()["id"]
    assert student.post(f"/api/requests/changes/{doc_id}/cancel").get_json()["status"] == "cancelled"


def test_the_daily_summary_lists_what_is_waiting(student, desk_app):
    from datetime import date

    from insights import jobs

    setup(desk_app)
    ask(student)
    with desk_app.app_context():
        waiting = jobs.waiting_by_teacher(desk_app.extensions["request_store"], date.today())
    assert any(i["area"] == "changes" and "drop Algebra 1" in i["line"] for i in waiting[TEACHER_ID])
    assert any(i["area"] == "changes" for i in waiting[ADVISOR])
