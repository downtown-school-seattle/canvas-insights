"""Former students: listed from the planner's read of Canvas, downloaded, deleted for good."""

from .test_planner import ALUM, DEVON, admin, advisor, papp, student  # noqa: F401


def test_former_students_are_listed_downloaded_and_deleted(papp, fake, admin, advisor, student):  # noqa: F811
    assert admin.post("/api/planner/refresh").status_code == 200
    assert admin.post(f"/api/planner/students/{ALUM}/refresh").status_code == 200
    store = papp.extensions["request_store"]
    store.put("absences", "old", {"student_id": ALUM, "student_name": "Alex Alum", "courses": {}})
    store.put("eap_cases", "old", {"student_id": ALUM, "student_name": "Alex Alum", "status": "closed"})
    store.put("counsel_students", str(ALUM), {"student_id": ALUM, "name": "Alex Alum", "class_of": 2020, "colleges": [{"name": "Reed"}]})
    store.put("absences", "now", {"student_id": DEVON, "student_name": "Devon", "courses": {}})
    # The newer parts.
    store.put("class_attendance", str(ALUM), {"student_id": ALUM, "classes": []})
    store.put("transitions", "t1", {"kind": "exit", "student_id": ALUM, "status": "closed"})
    store.put("transitions", "t2", {"kind": "staff", "student_id": DEVON, "status": "open"})
    store.put("schedule_changes", "c1", {"student_id": ALUM, "status": "done"})
    store.put("ai_disclosures", f"101-4-{ALUM}", {"student_id": ALUM, "no_ai": True})
    store.put("ai_pending", f"101-5-{ALUM}", {"student_id": ALUM})
    store.put("inbox", "n1", {"to_id": ALUM, "subject": "x"})
    store.put("inbox", "n2", {"to_id": str(ALUM), "subject": "y"})
    store.put("people_prefs", str(ALUM), {"theme": "dark"})

    assert advisor.get("/api/cleanup/former").status_code == 403
    d = admin.get("/api/cleanup/former").get_json()
    assert [s["id"] for s in d["students"]] == [ALUM]  # never a current student
    assert d["students"][0]["why"].startswith("Graduated") or d["students"][0]["why"] == "Not in any active course"
    assert d["students"][0]["holds"] == {"planner": 1, "requests": 1, "recovery": 0, "eap": 1, "counseling": 1, "attendance": 1,
                                         "transitions": 1, "changes": 1, "disclosures": 2, "personal": 3}

    # A current student can't be chosen.
    assert admin.post("/api/cleanup/former/delete", {"ids": [DEVON], "confirm": True}).status_code == 400
    out = admin.post("/api/cleanup/former/export", {"ids": [ALUM]}).get_json()
    assert out["students"][0]["eap"][0]["status"] == "closed"
    assert admin.post("/api/cleanup/former/delete", {"ids": [ALUM]}).status_code == 400  # needs confirming

    # Everything but counseling (kept for results by college). The newer
    # parts go with the plan, so nothing is left where no one can find it.
    r = admin.post("/api/cleanup/former/delete", {"ids": [ALUM], "confirm": True,
                                                  "parts": ["planner", "requests", "recovery", "eap"]})
    assert r.status_code == 200 and r.get_json()["deleted"] == 11
    for coll, doc in (("class_attendance", str(ALUM)), ("transitions", "t1"), ("schedule_changes", "c1"), ("ai_pending", f"101-5-{ALUM}"),
                      ("inbox", "n1"), ("inbox", "n2"), ("people_prefs", str(ALUM))):
        assert store.get(coll, doc) is None, (coll, doc)
    assert store.get("transitions", "t2") is not None   # someone else's
    assert store.get("planner_students", str(ALUM)) is None and store.get("eap_cases", "old") is None
    assert store.get("counsel_students", str(ALUM)) is not None and store.get("absences", "now") is not None
    assert any("former student" in h["what"] for h in admin.get("/api/settings").get_json().get("history", []))

    # The kept counseling records stay listed, to delete another year.
    d = admin.get("/api/cleanup/former").get_json()
    assert [(s["id"], s["holds"]["counseling"]) for s in d["students"]] == [(ALUM, 1)]
    assert admin.post("/api/cleanup/former/delete", {"ids": [ALUM], "confirm": True, "parts": ["counseling"]}).get_json()["deleted"] == 1
    assert admin.get("/api/cleanup/former").get_json()["students"] == []


def test_a_course_students_stay_in_and_one_student_marked_as_left(papp, fake, admin, student):  # noqa: F811
    from insights import settings_store

    from .test_planner import OTHER_STUDENT

    assert admin.post("/api/planner/refresh").status_code == 200
    # Ola's only active course is course 20, say a Health course nobody is taken out of.
    L = admin.get("/api/cleanup/lingering").get_json()
    row = next(c for c in L["courses"] if c["id"] == 20)
    assert row["only"] == 1 and row["names"] == ["Ola Other"]
    r = admin.post("/api/settings/planner", {"values": {"not_current_courses": [20]}})
    assert r.status_code == 200, r.get_json()
    with papp.app_context():
        settings_store.forget()
    ids = [s["id"] for s in admin.get("/api/cleanup/former").get_json()["students"]]
    assert OTHER_STUDENT in ids and DEVON not in ids
    assert admin.get("/api/cleanup/lingering").get_json()["ignored"][0]["id"] == 20
    admin.post("/api/settings/planner", {"values": {"not_current_courses": []}})
    with papp.app_context():
        settings_store.forget()

    # One student Canvas still has enrolled: marked as left, then put back.
    assert [s["id"] for s in admin.get("/api/cleanup/current?q=devon").get_json()["students"]] == [DEVON]
    d = admin.post("/api/cleanup/left", {"id": DEVON, "on": "2026-01-05"}).get_json()
    devon = next(s for s in d["students"] if s["id"] == DEVON)
    assert devon["marked"] and devon["why"].startswith("Marked as left Jan 5, 2026")
    assert DEVON not in {s["id"] for s in admin.get("/api/planner/students").get_json()["students"]}
    d = admin.post("/api/cleanup/left", {"id": DEVON, "undo": True}).get_json()
    assert DEVON not in {s["id"] for s in d["students"]}
    assert student.post("/api/cleanup/left", {"id": DEVON}).status_code == 403
