"""AI use disclosures on assignments: the teacher's switch, the student's
form, the SpeedGrader copy, the teacher's list and reminders."""

import json
import re
from datetime import datetime, timedelta, timezone

import pytest

from insights import disclosures, settings_store

from .conftest import Flow, https_client
from .fake_canvas import COURSE_ID, TEACHER_ID
from .test_desk import CLAIM, desk_app  # noqa: F401

INSTRUCTOR = "http://purl.imsglobal.org/vocab/lis/v2/membership#Instructor"
LEARNER = "http://purl.imsglobal.org/vocab/lis/v2/membership#Learner"
GRAY, DEVON = 1006, 1003          # Gray submitted the project draft; Devon hasn't
DRAFT, PRACTICE = 4, 1            # the project draft (not graded) and a graded practice


class AtAssignment:
    """One browser, opened from an assignment's page in Canvas (or its edit page)."""

    def __init__(self, app, fake, user_id, roles, name, aid, edit=False, email=""):
        self.fake, self.user_id = fake, user_id
        self.flow = Flow(https_client(app), fake)
        fake.token_user = user_id
        view = "disclosure-edit" if edit else "disclosure"
        resp = self.flow.launch(**{
            CLAIM + "target_link_uri": f"https://tool.test/lti/launch?view={view}",
            CLAIM + "custom": {"canvas_course_id": str(COURSE_ID), "canvas_user_id": str(user_id), "canvas_root_account_id": "1",
                               "canvas_assignment_id": str(aid) if aid else "$Canvas.assignment.id"},
            CLAIM + "roles": roles, CLAIM + "context": {"title": "Algebra 1"}, "name": name, "email": email or f"{user_id}@school.test"})
        assert resp.status_code == 200, resp.data
        self.first = resp.get_data(as_text=True)
        if not aid:
            return
        target = re.search(r'url=([^"]+)"', self.first).group(1)
        resp = self.flow.client.get(target)
        state = re.search(r"state=([^&]+)", resp.headers["Location"]).group(1)
        resp = self.flow.client.get(f"/oauth/callback?code=good-code&state={state}")
        page = self.flow.client.get(resp.headers["Location"])
        assert page.status_code == 200, page.data
        self.csrf = re.search(r'name="csrf-token" content="([^"]+)"', page.get_data(as_text=True)).group(1)

    def get(self, url):
        self.fake.token_user = self.user_id
        return self.flow.client.get(url)

    def post(self, url, body=None):
        self.fake.token_user = self.user_id
        return self.flow.client.post(url, json=body or {}, headers={"X-CSRF-Token": self.csrf})


def teacher_at(app, fake, aid, edit=True):
    return AtAssignment(app, fake, TEACHER_ID, [INSTRUCTOR], "Taylor Teacher", aid, edit=edit)


def student_at(app, fake, sid, aid, name="Gray Ginkgo"):
    return AtAssignment(app, fake, sid, [LEARNER], name, aid)


API = f"/api/ai-disclosure/{COURSE_ID}"


def test_the_tool_config_adds_both_assignment_placements(desk_app, fake):  # noqa: F811
    from insights.lti import build_canvas_config

    cfg = build_canvas_config("https://tool.test")
    places = {p["placement"]: p for p in cfg["extensions"][0]["settings"]["placements"]}
    assert places["assignment_view"]["visibility"] == "members"
    assert places["assignment_view"]["target_link_uri"].endswith("?view=disclosure")
    assert places["assignment_edit"]["target_link_uri"].endswith("?view=disclosure-edit")
    assert cfg["custom_fields"]["canvas_assignment_id"] == "$Canvas.assignment.id"


def test_a_new_assignment_asks_to_be_saved_first(desk_app, fake):  # noqa: F811
    t = AtAssignment(desk_app, fake, TEACHER_ID, [INSTRUCTOR], "Taylor Teacher", None, edit=True)
    assert "save it first" in t.first
    # An ungraded discussion's page (no assignment) shows nothing at all.
    v = AtAssignment(desk_app, fake, TEACHER_ID, [INSTRUCTOR], "Taylor Teacher", None, edit=False)
    assert "save it first" not in v.first


def test_nothing_shows_until_a_teacher_asks(desk_app, fake):  # noqa: F811
    s = student_at(desk_app, fake, GRAY, DRAFT)
    assert s.get(f"{API}/{DRAFT}").get_json() == {"role": "student", "required": False}
    assert s.post(f"{API}/{DRAFT}", {"no_ai": True, "signature": "Gray"}).status_code == 400


def test_teacher_requires_it_then_a_student_discloses_and_speedgrader_gets_a_copy(desk_app, fake):  # noqa: F811
    t = teacher_at(desk_app, fake, DRAFT)
    out = t.post(f"{API}/{DRAFT}/require", {"required": True}).get_json()
    assert out == {"required": True, "auto_remind": True}
    assert disclosures.requirement.__name__  # (keeps flake quiet)
    with desk_app.app_context():
        assert disclosures.requirement(COURSE_ID, DRAFT)["name"] == "Graphing project draft"

    s = student_at(desk_app, fake, GRAY, DRAFT)
    d = s.get(f"{API}/{DRAFT}").get_json()
    assert d["required"] and d["submitted"] and not d["locked"] and d["mine"] is None
    assert d["form"]["none_label"] == "No AI tools were used on this assignment."

    # Both "no AI" and tools, or neither, or no name: refused with a reason.
    assert "either" in s.post(f"{API}/{DRAFT}", {"no_ai": True, "tools": [{"tool": "ChatGPT", "use": "ideas"}], "signature": "Gray"}).get_json()["message"]
    assert "at least one" in s.post(f"{API}/{DRAFT}", {"signature": "Gray"}).get_json()["message"]
    assert "Type your name" in s.post(f"{API}/{DRAFT}", {"no_ai": True}).get_json()["message"]
    assert "https://" in s.post(f"{API}/{DRAFT}", {"tools": [{"tool": "ChatGPT", "use": "ideas", "link": "javascript:x"}], "signature": "Gray"}).get_json()["message"]

    r = s.post(f"{API}/{DRAFT}", {"tools": [{"tool": "ChatGPT", "use": "Brainstormed topics", "link": "https://chat.example/s/1"},
                                            {"tool": "", "use": "", "link": ""}], "signature": "Gray Ginkgo"})
    mine = r.get_json()["mine"]
    assert r.status_code == 200 and mine["tools"] == [{"tool": "ChatGPT", "use": "Brainstormed topics", "link": "https://chat.example/s/1"}]
    assert mine["comment_at"] and mine["versions"] == 1
    c = fake.comments[-1]
    assert c["user"] == GRAY and c["assignment"] == DRAFT
    assert "[x] I used AI tools as described below:" in c["text"] and "Tool: ChatGPT" in c["text"] and "Signed: Gray Ginkgo" in c["text"]

    # Changing it posts an updated copy.
    s.post(f"{API}/{DRAFT}", {"no_ai": True, "signature": "Gray Ginkgo"})
    assert "(UPDATED)" in fake.comments[-1]["text"] or "(updated)" in fake.comments[-1]["text"]

    # The teacher's switch shows the count.
    assert t.get(f"{API}/{DRAFT}").get_json()["summary"] == {"disclosed": 1, "used_ai": 0}


def test_graded_work_locks_the_disclosure(desk_app, fake):  # noqa: F811
    t = teacher_at(desk_app, fake, PRACTICE)
    t.post(f"{API}/{PRACTICE}/require", {"required": True})
    s = student_at(desk_app, fake, GRAY, PRACTICE)
    assert s.get(f"{API}/{PRACTICE}").get_json()["locked"] is True
    assert s.post(f"{API}/{PRACTICE}", {"no_ai": True, "signature": "Gray"}).status_code == 409


def test_a_student_cant_reach_another_assignment_or_change_the_switch(desk_app, fake):  # noqa: F811
    teacher_at(desk_app, fake, DRAFT).post(f"{API}/{DRAFT}/require", {"required": True})
    s = student_at(desk_app, fake, GRAY, DRAFT)
    assert s.get(f"{API}/{PRACTICE}").status_code == 401
    assert s.post(f"{API}/{DRAFT}/require", {"required": False}).status_code == 403
    assert s.get(f"/api/courses/{COURSE_ID}/ai-disclosures").status_code == 401


def test_the_course_list_and_reminders(desk_app, fake):  # noqa: F811
    t = teacher_at(desk_app, fake, DRAFT)
    t.post(f"{API}/{DRAFT}/require", {"required": True})
    student_at(desk_app, fake, GRAY, DRAFT).post(f"{API}/{DRAFT}", {"no_ai": True, "signature": "Gray Ginkgo"})

    d = t.get(f"/api/courses/{COURSE_ID}/ai-disclosures").get_json()
    a = next(x for x in d["required"] if x["id"] == DRAFT)
    by = {r["id"]: r for r in a["rows"]}
    assert by[GRAY]["state"] == "disclosed" and by[GRAY]["disclosure"]["no_ai"]
    assert by[1008]["state"] == "missing" and by[DEVON]["state"] == "not_submitted"
    assert a["counts"]["disclosed"] == 1 and a["counts"]["missing"] == 13 and a["counts"]["used_ai"] == 0
    assert any(x["id"] == DRAFT and x["required"] for x in d["assignments"])
    with desk_app.app_context():   # Insights noted who submitted without one, for the morning
        pending = desk_app.extensions["request_store"].all(disclosures.PENDING)
    assert {p["student_id"] for p in pending} >= {1008, 1009} and GRAY not in {p["student_id"] for p in pending}

    preview = t.post(f"/api/courses/{COURSE_ID}/ai-disclosures/remind", {"assignment_id": DRAFT, "student_ids": [1008, GRAY]}).get_json()
    assert preview["count"] == 1 and "Graphing project draft" in preview["subject"]   # Gray already filled it in
    before = len(fake.messages)
    out = t.post(f"/api/courses/{COURSE_ID}/ai-disclosures/remind", {"assignment_id": DRAFT, "student_ids": [1008, GRAY], "confirm": True}).get_json()
    assert out == {"sent": 1, "of": 1} and len(fake.messages) == before + 1
    assert fake.messages[-1]["from"] == TEACHER_ID and fake.messages[-1]["recipients"] == ["1008"]


def test_morning_reminders_only_when_allowed_and_once(desk_app, fake):  # noqa: F811
    from insights import jobs

    t = teacher_at(desk_app, fake, DRAFT)
    t.post(f"{API}/{DRAFT}/require", {"required": True})
    student_at(desk_app, fake, 1008, DRAFT, name="Indigo Ivy").get(f"{API}/{DRAFT}")   # seen submitting without one
    store = desk_app.extensions["request_store"]
    store.update(disclosures.PENDING, f"{COURSE_ID}-{DRAFT}-1008", lambda d: {**d, "submitted_at": "2026-12-01T20:00:00Z"})
    with desk_app.app_context():
        assert jobs.queue_ai_reminders(desk_app) == 0            # messages to students are off by default
        store.put(settings_store.COLLECTION, settings_store.DOC, {**(store.get(settings_store.COLLECTION, settings_store.DOC) or {}),
                                                                  "overrides": {"student_messages": True}})
        settings_store._cache().update(at=0.0, doc=None)
    with desk_app.test_request_context():
        assert jobs.queue_ai_reminders(desk_app) == 1
        assert jobs.queue_ai_reminders(desk_app) == 0            # once
    mail = [m for m in store.all("outbox") if m["to_id"] == 1008]
    assert mail and mail[0]["to"] == "1008@school.test" and "Graphing project draft" in mail[0]["subject"]


def test_a_teacher_who_turns_off_automatic_reminders_gets_none_sent(desk_app, fake):  # noqa: F811
    t = teacher_at(desk_app, fake, DRAFT)
    t.post(f"{API}/{DRAFT}/require", {"required": True, "auto_remind": False})
    student_at(desk_app, fake, 1008, DRAFT, name="Indigo Ivy").get(f"{API}/{DRAFT}")
    store = desk_app.extensions["request_store"]
    store.update(disclosures.PENDING, f"{COURSE_ID}-{DRAFT}-1008", lambda d: {**d, "submitted_at": "2026-12-01T20:00:00Z"})
    with desk_app.test_request_context():
        store.put(settings_store.COLLECTION, settings_store.DOC, {"overrides": {"student_messages": True}})
        settings_store._cache().update(at=0.0, doc=None)
        assert disclosures.morning_reminders(store, desk_app.config["SETTINGS"],
                                             datetime.now(timezone.utc) + timedelta(days=1)) == []


def test_the_student_sees_it_on_home(desk_app, fake):  # noqa: F811
    teacher_at(desk_app, fake, DRAFT).post(f"{API}/{DRAFT}/require", {"required": True})
    s = student_at(desk_app, fake, 1008, DRAFT, name="Indigo Ivy")
    s.get(f"{API}/{DRAFT}")
    items = s.get("/api/home").get_json()["items"]
    assert any(i["area"] == "ai_disclosure" and "Graphing project draft" in i["title"] for i in items)
    s.post(f"{API}/{DRAFT}", {"no_ai": True, "signature": "Indigo Ivy"})
    assert not any(i["area"] == "ai_disclosure" for i in s.get("/api/home").get_json()["items"])


def test_admins_edit_the_wording(desk_app, fake):  # noqa: F811
    with desk_app.test_request_context():
        assert settings_store.FIELDS["ai_form"].check({"title": "  AI use statement ", "nonsense": "x", "coverage": ""}) == {"title": "AI use statement"}
        store = desk_app.extensions["request_store"]
        store.put(settings_store.COLLECTION, settings_store.DOC, {"overrides": {"ai_form": {"title": "AI use statement"}}})
        settings_store._cache().update(at=0.0, doc=None)
        f = disclosures.form()
        assert f["title"] == "AI use statement" and f["tool_label"] == "Tool"
        text = disclosures.comment_text({"no_ai": True, "tools": [], "signature": "Gray", "signed_on": "Dec 20, 2026"}, f)
        assert text.startswith("--- AI USE STATEMENT ---") and "[x] No AI tools were used" in text


@pytest.mark.parametrize("off", [True])
def test_switched_off_for_the_school(desk_app, fake, off):  # noqa: F811
    store = desk_app.extensions["request_store"]
    store.put(settings_store.COLLECTION, settings_store.DOC, {"overrides": {"features_off": ["disclosures"]}})
    with desk_app.app_context():
        settings_store._cache().update(at=0.0, doc=None)
    s = student_at(desk_app, fake, GRAY, DRAFT)
    assert s.get(f"{API}/{DRAFT}").status_code == 404
    assert json.loads(s.get(f"{API}/{DRAFT}").data)["error"] == "off"
