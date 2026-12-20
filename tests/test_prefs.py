"""Your settings: appearance kept per person and drawn by the server."""

from .test_curriculum import admin, cmap_app, teacher  # noqa: F401


def test_appearance_is_per_person_and_on_every_page(admin, teacher):
    assert admin.get("/api/prefs").get_json()["theme"] == "light"
    assert admin.post("/api/prefs", {"theme": "purple"}).status_code == 400
    out = admin.post("/api/prefs", {"theme": "dark", "text": "large", "density": "compact"}).get_json()
    assert (out["theme"], out["text"], out["density"]) == ("dark", "large", "compact")
    page = admin.get("/home").get_data(as_text=True)
    assert 'data-theme="dark"' in page and 'data-text="large"' in page and 'data-density="compact"' in page
    assert 'href="/me"' in page and 'rel="icon"' in page
    assert 'data-theme="light"' in teacher.get("/home").get_data(as_text=True)     # someone else's stays light
    assert admin.get("/me").status_code == 200


def test_the_school_colour_has_a_dark_version(cmap_app):
    from insights import branding

    assert branding.lighten("#1f4e8c", 0.55).lower() != "#1f4e8c" and branding.darken("#1f4e8c", 0.72).startswith("#")


def test_a_start_page_and_pins(admin):
    assert admin.post("/api/prefs", {"start": "/calendar"}).get_json()["start"] == "/calendar"
    assert admin.post("/api/prefs", {"start": "https://elsewhere.test"}).status_code == 400
    assert admin.post("/api/prefs", {"start": "/api/prefs"}).status_code == 400
    assert 'name="insights-start" content="/calendar"' in admin.get("/home").get_data(as_text=True)
    out = admin.post("/api/prefs", {"pins": [{"href": "/planner", "text": "4-year plans"}, {"href": "javascript:x", "text": "bad"}]}).get_json()
    assert out["pins"] == [{"href": "/planner", "text": "4-year plans"}]
