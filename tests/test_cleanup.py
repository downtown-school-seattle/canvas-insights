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

    assert advisor.get("/api/cleanup/former").status_code == 403
    d = admin.get("/api/cleanup/former").get_json()
    assert [s["id"] for s in d["students"]] == [ALUM]  # never a current student
    assert d["students"][0]["why"].startswith("Graduated") or d["students"][0]["why"] == "Not in any active course"
    assert d["students"][0]["holds"] == {"planner": 1, "requests": 1, "recovery": 0, "eap": 1, "counseling": 1}

    # A current student can't be chosen.
    assert admin.post("/api/cleanup/former/delete", {"ids": [DEVON], "confirm": True}).status_code == 400
    out = admin.post("/api/cleanup/former/export", {"ids": [ALUM]}).get_json()
    assert out["students"][0]["eap"][0]["status"] == "closed"
    assert admin.post("/api/cleanup/former/delete", {"ids": [ALUM]}).status_code == 400  # needs confirming

    # Everything but counseling (kept for results by college).
    r = admin.post("/api/cleanup/former/delete", {"ids": [ALUM], "confirm": True,
                                                  "parts": ["planner", "requests", "recovery", "eap"]})
    assert r.status_code == 200 and r.get_json()["deleted"] == 3
    assert store.get("planner_students", str(ALUM)) is None and store.get("eap_cases", "old") is None
    assert store.get("counsel_students", str(ALUM)) is not None and store.get("absences", "now") is not None
    assert any("former student" in h["what"] for h in admin.get("/api/settings").get_json().get("history", []))

    # The kept counseling records stay listed, to delete another year.
    d = admin.get("/api/cleanup/former").get_json()
    assert [(s["id"], s["holds"]["counseling"]) for s in d["students"]] == [(ALUM, 1)]
    assert admin.post("/api/cleanup/former/delete", {"ids": [ALUM], "confirm": True, "parts": ["counseling"]}).get_json()["deleted"] == 1
    assert admin.get("/api/cleanup/former").get_json()["students"] == []
