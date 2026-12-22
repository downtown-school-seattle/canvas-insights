"""Little surprises: the friendly 404 and the per-person switch."""

from .test_recovery_counseling import admin, rapp  # noqa: F401


def test_a_missing_page_is_out_sick_unless_surprises_are_off(admin):  # noqa: F811
    r = admin.flow.client.get("/no-such-page", headers={"Accept": "text/html"})
    assert r.status_code == 404 and "out sick today" in r.get_data(as_text=True) and "Back to Home" in r.get_data(as_text=True)
    assert admin.post("/api/prefs", {"surprises": "off"}).get_json()["surprises"] == "off"
    r = admin.flow.client.get("/no-such-page", headers={"Accept": "text/html"})
    assert r.status_code == 404 and "Page not found" in r.get_data(as_text=True)
    assert admin.post("/api/prefs", {"surprises": "maybe"}).status_code == 400


def test_api_and_files_still_get_a_plain_404(admin):  # noqa: F811
    assert admin.flow.client.get("/api/nothing-here").status_code == 404
    assert "out sick" not in admin.flow.client.get("/static/nothing.js").get_data(as_text=True)
