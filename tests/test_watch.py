"""Canvas changes after a teacher approves or fills in their part (watch.py)."""

from datetime import datetime, timedelta, timezone

from insights import watch

from .test_desk import desk_app, future, plan, student, teacher  # noqa: F401 - fixtures


def test_what_changed():
    seen = {"1": {"name": "Lab", "due_at": "2026-12-01T17:00:00Z"}, "2": {"name": "Quiz", "due_at": "2026-12-02T17:00:00Z"}}
    now = {"1": {"name": "Lab", "due_at": "2026-12-03T17:00:00Z"}, "3": {"name": "Essay", "due_at": "2026-12-04T17:00:00Z"},
           "4": {"name": "Already planned", "due_at": ""}}
    d = watch.diff(seen, now, planned={"4"})
    assert [x["name"] for x in d["new"]] == ["Essay"]
    assert d["moved"] == [{"id": 1, "name": "Lab", "was": "2026-12-01T17:00:00Z", "now": "2026-12-03T17:00:00Z"}]
    assert d["gone"] == [{"id": 2, "name": "Quiz"}]
    assert watch.describe(d) == "1 new assignment, 1 due date moved, 1 assignment gone"
    assert watch.diff(seen, seen) == {}


def test_an_approved_absence_is_flagged_when_canvas_changes(student, teacher, fake, desk_app):  # noqa: F811
    doc_id = plan(student)[0].get_json()["id"]
    assert teacher.post(f"/api/requests/absences/{doc_id}/courses/101/decision", {"decision": "approve"}).status_code == 200
    store = desk_app.extensions["request_store"]
    seen = store.get("absences", doc_id)["courses"]["101"]["canvas_seen"]
    assert seen
    # Nothing changed: nothing flagged (and not checked again for a few hours).
    store.update("absences", doc_id, lambda d: d["courses"]["101"].update(canvas_checked_at=0) or d)
    assert teacher.post("/api/watch/check", {}).get_json() == {"flagged": 0}
    assert teacher.post("/api/watch/check", {}).get_json() == {"flagged": 0}

    # The teacher adds a quiz in that window afterwards.
    fake.courses[101]["assignments"].append({
        "id": 99, "name": "(S) Chapter 4 quiz", "assignment_group_id": 22, "due_at": f"{future(9)}T17:00:00Z",
        "points_possible": 20, "created_at": datetime.now(timezone.utc).isoformat(),
        "html_url": "https://canvas.test/courses/101/assignments/99"})
    store.update("absences", doc_id, lambda d: d["courses"]["101"].update(canvas_checked_at=0) or d)
    assert teacher.post("/api/watch/check", {}).get_json() == {"flagged": 1}
    items = teacher.get("/api/home").get_json()["items"]
    changed = next(i for i in items if i["title"].startswith("Canvas changed"))
    assert "1 new assignment" in changed["detail"] and changed["href"] == f"/requests#absence/{doc_id}"
    detail = teacher.get(f"/api/requests/absences/{doc_id}").get_json()
    assert detail["courses"][0]["canvas_changes"]["new"][0]["name"] == "Chapter 4 quiz"

    # It's in the teacher's summary email too, until they mark it reviewed.
    from insights.jobs import waiting_by_teacher
    from insights.home import _today

    with desk_app.app_context():
        lines = [i["line"] for items in waiting_by_teacher(store, _today()).values() for i in items]
    assert any("Canvas changed since you approved it" in line for line in lines)
    assert student.post("/api/watch/reviewed", {"kind": "absence", "id": doc_id, "course_id": 101}).status_code == 403
    assert teacher.post("/api/watch/reviewed", {"kind": "absence", "id": doc_id, "course_id": 101}).get_json() == {"ok": True}
    assert not any(i["title"].startswith("Canvas changed") for i in teacher.get("/api/home").get_json()["items"])
    assert "99" in store.get("absences", doc_id)["courses"]["101"]["canvas_seen"]


def test_students_never_trigger_checks(student):  # noqa: F811
    assert student.post("/api/watch/check", {}).get_json() == {"flagged": 0}
