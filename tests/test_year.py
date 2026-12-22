"""The year ribbon: the school year, its terms, marked dates and busy weeks."""

from datetime import date

from insights import settings_store, workload, year

from .test_recovery_counseling import admin, rapp  # noqa: F401


def test_the_year_has_its_terms_marks_and_weeks(rapp, fake, admin):  # noqa: F811
    with rapp.app_context():
        year.keep_terms([{"name": "Fall", "start": "2026-08-26", "end": "2027-01-23"}, {"name": "Default Term", "start": "2000-01-01", "end": "2099-01-01"}])
        year.keep_terms([{"name": "Undated", "start": "", "end": ""}])  # a read with no dated terms keeps the last ones
        store = rapp.extensions["request_store"]
        store.put(workload.COURSES, "1", {"course_id": 1, "students": [5], "items": [{"due": "2026-12-08"}, {"due": "2026-12-10"}, {"due": "2027-01-04"}]})
    r = admin.post("/api/settings/admins", {"values": {"year_marks": [{"name": "Winter break", "kind": "break", "start": "2026-12-21", "end": "2027-01-01"}]}})
    assert r.status_code == 200, r.get_json()
    bad = admin.post("/api/settings/admins", {"values": {"year_marks": [{"name": "Backwards", "start": "2027-01-02", "end": "2027-01-01"}]}})
    assert bad.status_code == 400
    with rapp.app_context():
        settings_store.forget()
    with rapp.test_request_context():
        out = year.build(date(2026, 12, 15), 0, False)
    assert out["start"] == "2026-07-01" and out["end"] == "2027-06-30"
    assert [t["name"] for t in out["terms"]] == ["Fall"]
    assert out["marks"][0]["name"] == "Winter break"
    assert out["weeks"] == {"2026-12-07": 2, "2027-01-04": 1}
    with rapp.test_request_context():
        assert year.build(date(2026, 12, 15), 6, True)["weeks"] == {}  # a student sees only their own courses
    assert admin.get("/api/year").status_code == 200
