"""Running now: long tasks kept on the server, with their progress and a notice when they're done."""

import pytest

from insights import rollover, tasks

from .test_curriculum import INSTRUCTOR_ROLE
from .test_desk import DEVON, STUDENT_ROLE, TEACHER_ID, Person
from .test_recovery_counseling import admin, rapp  # noqa: F401
from .test_scheduler import setup_school, year

DEAN = 2003


@pytest.fixture
def told(monkeypatch):
    out = []
    monkeypatch.setattr("insights.notify.log", lambda people, subject, body, slack=True: out.append((set(people), subject, body)))
    return out


def students(admin, y, n=6):
    for i in range(n):
        admin.post("/api/scheduler/students", {"year": y, "student": {
            "id": f"s{i}", "name": f"Stu {i} Dent", "first_name": f"Stu{i}", "last_name": "Dent", "host_id": str(900 + i),
            "grade": 10, "requests": [{"course": "eng"}, {"course": "chem"}, {"course": "art", "required": False}]}})


def test_a_build_runs_in_the_job_reports_its_stages_and_tells_whoever_started_it(rapp, fake, admin, told, monkeypatch):  # noqa: F811
    y = year(rapp)
    setup_school(admin, y)
    students(admin, y)
    assert admin.get(f"/api/scheduler?year={y}").get_json()["max_time"] == 90      # no job seen yet
    monkeypatch.setattr(tasks, "start_job", lambda: True)
    out = admin.post("/api/scheduler/build", {"year": y, "name": "Long one", "time_limit": 300}).get_json()
    t = out["task"]
    assert "run" not in out and t["state"] == "queued" and t["title"] == "Schedule build: Long one" and t["mine"]
    listed = admin.get("/api/tasks").get_json()["tasks"]
    assert [x["id"] for x in listed] == [t["id"]] and listed[0]["stage"] == "Waiting for the server"

    stages = []
    real = tasks.update

    def watch(tid, **fields):
        if "stage" in fields:
            stages.append(fields["stage"])
        return real(tid, **fields)
    monkeypatch.setattr(tasks, "update", watch)
    assert tasks.run_queued(rapp) == 1
    assert stages[:2] == ["Checking the setup", "Placing sections in blocks with teachers"]
    assert "Placing students in sections" in stages and "Giving sections rooms" in stages and stages[-1] == "Saving the build"

    done = admin.get(f"/api/tasks/{t['id']}").get_json()["task"]
    assert done["state"] == "done" and done["result"]["run"] and done["link"].startswith(f"/scheduler/run/{done['result']['run']}/grid")
    assert admin.get(f"/api/scheduler/runs/{done['result']['run']}?year={y}").status_code == 200
    assert told == [({TEACHER_ID}, "Schedule build: Long one: done", told[0][2])]
    assert "Long one is ready" in told[0][2] and "requests met" in told[0][2]
    assert admin.get(f"/api/scheduler?year={y}").get_json()["max_time"] == 600     # the job has shown it's there
    assert tasks.run_queued(rapp) == 0                                               # nothing twice

    shown = admin.get("/api/tasks").get_json()["tasks"]
    assert shown[0]["state"] == "done"                                               # just finished: still listed
    admin.post(f"/api/tasks/{t['id']}", {})
    assert admin.get("/api/tasks").get_json()["tasks"] == []                         # dismissed


def test_without_the_job_a_build_runs_while_the_page_waits(rapp, fake, admin, told, monkeypatch):  # noqa: F811
    y = year(rapp)
    setup_school(admin, y)
    students(admin, y)
    monkeypatch.setattr(tasks, "start_job", lambda: False)
    out = admin.post("/api/scheduler/build", {"year": y, "time_limit": 300}).get_json()
    assert out["run"]["result"]["status"] == "optimal" and out["task"]["state"] == "done"
    with rapp.app_context():
        assert rapp.extensions["request_store"].get(tasks.COLL, out["task"]["id"])["limit"] == 90


def test_a_build_that_fails_in_the_job_says_so(rapp, fake, admin, told, monkeypatch):  # noqa: F811
    y = year(rapp)
    setup_school(admin, y)
    students(admin, y)
    monkeypatch.setattr(tasks, "start_job", lambda: True)
    t = admin.post("/api/scheduler/build", {"year": y}).get_json()["task"]
    monkeypatch.setattr("insights.schedule_solver.solve", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("out of memory")))
    tasks.run_queued(rapp)
    got = admin.get(f"/api/tasks/{t['id']}").get_json()["task"]
    assert got["state"] == "failed" and "out of memory" in got["message"]
    assert told and "it stopped" in told[0][1]


def test_people_see_their_own_tasks_and_admins_see_everything_running(rapp, fake, admin, monkeypatch):  # noqa: F811
    teacher = Person(rapp, fake, DEAN, INSTRUCTOR_ROLE, "dean@school.test", "Dana Dean")
    student = Person(rapp, fake, DEVON, STUDENT_ROLE, "devon@school.test", "Devon Dogwood")
    with rapp.test_request_context():
        from flask import session

        session["user"] = {"canvas_user_id": DEAN, "name": "Dana Dean"}
        mine = tasks.start("build", "Dana's build")
        session["user"] = {"canvas_user_id": TEACHER_ID, "name": "Avery Admin"}
        theirs = tasks.start("build", "Avery's build")
    assert [t["title"] for t in teacher.get("/api/tasks").get_json()["tasks"]] == ["Dana's build"]
    assert {t["title"] for t in admin.get("/api/tasks").get_json()["tasks"]} == {"Dana's build", "Avery's build"}
    assert student.get("/api/tasks").get_json()["tasks"] == []
    assert teacher.get(f"/api/tasks/{theirs['id']}").status_code == 404
    assert teacher.get(f"/api/tasks/{mine['id']}").status_code == 200
    assert teacher.post(f"/api/tasks/{theirs['id']}", {}).status_code == 404


def test_course_copies_and_drive_handovers_report_how_far_they_have_got(rapp, fake, admin, told, monkeypatch):  # noqa: F811
    with rapp.test_request_context():
        from flask import session

        session["user"] = {"canvas_user_id": TEACHER_ID, "name": "Avery Admin"}
        for cid in (11, 12):
            rollover.record_copy(cid, 1, "Old", 77, "", "Avery Admin", "rollover", "2027-28")
        copy = tasks.start("rollover", "Copying 2 courses", link="/rollover", total=2, unit="courses", refs=[11, 12],
                           stage="Canvas is copying")
        drive = tasks.start("drive", "Handing on Drive files to hr@school.test", link="/retention", total=2, unit="accounts",
                            refs=[{"email": "a@school.test", "id": "t1"}, {"email": "b@school.test", "id": "t2"}])
    monkeypatch.setattr(rollover, "follow", lambda client, docs: None)               # Canvas is asked as the starter
    monkeypatch.setattr(tasks, "ASK_EVERY", 0)
    statuses = {"t1": "completed", "t2": "inProgress"}
    monkeypatch.setattr("insights.directory.Google.transfer_status", lambda self, tid: statuses[tid])
    monkeypatch.setattr("insights.lifecycle.config", lambda: {"google_admin": "admin@school.test"})
    monkeypatch.setattr("insights.directory.Google.__init__", lambda self, admin, *a, **k: None)
    got = {t["id"]: t for t in admin.get("/api/tasks").get_json()["tasks"]}
    assert got[copy["id"]]["done"] == 0 and got[drive["id"]]["done"] == 1 and got[drive["id"]]["state"] == "running"
    with rapp.app_context():
        st = rapp.extensions["request_store"]
        st.update(rollover.COPIES, "11", lambda d: {**d, "state": "completed"})
        st.update(rollover.COPIES, "12", lambda d: {**d, "state": "failed"})
    statuses["t2"] = "completed"
    got = {t["id"]: t for t in admin.get("/api/tasks").get_json()["tasks"]}
    assert got[copy["id"]]["state"] == "done" and got[copy["id"]]["done"] == 2
    assert got[drive["id"]]["state"] == "done"
    subjects = [s for _, s, _ in told]
    assert "Copying 2 courses: done" in subjects and "Handing on Drive files to hr@school.test: done" in subjects
    body = next(b for _, s, b in told if s.startswith("Copying"))
    assert "1 of 2 courses copied" in body and "1 didn't copy" in body
    admin.get("/api/tasks")
    assert len(told) == 2                                                            # told once each


def test_a_big_calendar_run_shows_in_running_now(rapp, fake, admin):  # noqa: F811
    from insights import class_calendars as cc

    with rapp.app_context():
        st = rapp.extensions["request_store"]
        st.put(*cc.LIVE, {"execution": "e1", "mode": "full", "tasks": 1, "started": cc._now(), "by": "Avery Admin",
                          "finished": [], "told": False})
        st.put(cc.PROGRESS, "t0", {"execution": "e1", "task": 0, "phase": "writing", "total": 40, "done": 10, "at": cc._now()})
    cal = next(t for t in admin.get("/api/tasks").get_json()["tasks"] if t["kind"] == "calendars")
    assert cal["title"] == "Class calendars: checking every calendar" and cal["done"] == 10 and cal["total"] == 40
    assert cal["link"] == "/class-calendars" and cal["stage"] == "Updating calendars"
