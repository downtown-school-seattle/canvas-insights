"""The school's look: logo (uploaded or from a web address), color, and where they show."""

import base64

from pathlib import Path

import pytest

from insights import branding, settings_store

from .test_curriculum import INSTRUCTOR_ROLE, admin, cmap_app, teacher  # noqa: F401
from .test_desk import Person
from .fake_canvas import TEACHER_ID

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
SVG = b'<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"><rect width="10" height="10"/></svg>'


def b64(data):
    return "data:image/png;base64," + base64.b64encode(data).decode()


def test_colors_must_carry_white_text():
    assert branding.check_color("#1F4E8C") == "#1f4e8c"
    assert branding.check_color("036") == "#003366"  # short colors are expanded
    with pytest.raises(settings_store.Invalid) as e:
        branding.check_color("#ffd700")
    assert "too light" in str(e.value) and "#" in str(e.value).split("shade that works is ")[1]
    suggestion = branding.darker_until_readable("#ffd700")
    assert branding.contrast_with_white(suggestion) >= 4.5
    with pytest.raises(settings_store.Invalid):
        branding.check_color("blue")
    assert branding.check_color("") == ""


def test_image_types_come_from_the_bytes():
    assert branding.sniff(PNG) == "image/png"
    assert branding.sniff(b"\xff\xd8\xff\xe0rest") == "image/jpeg"
    assert branding.sniff(SVG) == "image/svg+xml"
    assert branding.sniff(b"<html>not an image</html>") == ""


def test_admins_upload_a_logo_and_every_page_shows_it(admin, cmap_app):
    resp = admin.post("/api/settings/logo", {"data": b64(PNG)})
    assert resp.status_code == 200, resp.data
    path = resp.get_json()["logo"]
    assert path.startswith("/school/logo?v=") and resp.get_json()["source"] == "upload"
    served = admin.get(path)
    assert served.status_code == 200 and served.data == PNG and served.mimetype == "image/png"
    assert "public" in served.headers["Cache-Control"] and "sandbox" in served.headers["Content-Security-Policy"]
    assert served.headers["ETag"]
    page = admin.get("/home").get_data(as_text=True)
    assert f'<img class="school-logo" src="{path}"' in page
    # Removing it takes it off the pages.
    assert admin.post("/api/settings/logo", {"remove": True}).get_json()["logo"] == ""
    assert admin.get("/school/logo").status_code == 404
    assert "school-logo" not in admin.get("/home").get_data(as_text=True)


def test_bad_logos_are_refused(admin):
    for data, words in ((b"<html>hi</html>", "isn't a PNG"),
                        (b'<svg><script>alert(1)</script></svg>', "scripts"),
                        (b'<svg onload="x()"></svg>', "scripts"),
                        (PNG + b"\x00" * (branding.MAX_BYTES + 1), "keep it under")):
        resp = admin.post("/api/settings/logo", {"data": b64(data)})
        assert resp.status_code == 400 and words in resp.get_json()["message"], resp.data
    assert admin.post("/api/settings/logo", {"data": "not base64!!"}).status_code == 400


def test_only_admins_change_the_logo(teacher):
    assert teacher.post("/api/settings/logo", {"data": b64(PNG)}).status_code == 403


class Web:
    """A stand-in for the internet, for logos read from a web address."""

    def __init__(self, pages):
        self.pages = pages
        self.asked = []

    def get(self, url, **kw):
        self.asked.append(url)
        status, body, headers = self.pages.get(url, (404, b"", {}))
        return _Resp(status, body, headers)


class _Resp:
    def __init__(self, status, body, headers):
        self.status_code, self.body, self.headers = status, body, headers

    def iter_content(self, n):
        for i in range(0, len(self.body), n):
            yield self.body[i:i + n]


def test_a_logo_from_a_web_address_is_copied(admin, cmap_app, monkeypatch):
    monkeypatch.setattr(branding, "_public_host", lambda host: None)
    real = cmap_app.extensions["http"]
    cmap_app.extensions["http"] = Web({
        "https://school.test/logo": (302, b"", {"Location": "/img/logo.svg"}),
        "https://school.test/img/logo.svg": (200, SVG, {}),
        "http://school.test/insecure": (200, PNG, {}),
    })
    try:
        resp = admin.post("/api/settings/logo", {"link": "https://school.test/logo"})
        assert resp.status_code == 200, resp.data
        assert resp.get_json()["source"] == "link" and resp.get_json()["link"] == "https://school.test/logo"
        assert admin.get(resp.get_json()["logo"]).data == SVG
        bad = admin.post("/api/settings/logo", {"link": "http://school.test/insecure"})
        assert bad.status_code == 400 and "https" in bad.get_json()["message"]
        missing = admin.post("/api/settings/logo", {"link": "https://school.test/nope"})
        assert missing.status_code == 400 and "404" in missing.get_json()["message"]
    finally:
        cmap_app.extensions["http"] = real


def test_private_addresses_are_never_read():
    for host in ("localhost", "127.0.0.1", "169.254.169.254", "10.0.0.5"):
        with pytest.raises(branding.BrandError):
            branding._public_host(host)


def test_the_color_restyles_pages_documents_and_emails(admin, cmap_app):
    assert admin.post("/api/settings/admins", {"values": {"brand_color": "#ffd700"}}).status_code == 400
    assert admin.post("/api/settings/admins", {"values": {"brand_color": "#4b2e83"}}).status_code == 200
    page = admin.get("/home").get_data(as_text=True)
    theme = next(x for x in page.split('"') if x.startswith("/school/theme.css"))
    css = admin.get(theme).get_data(as_text=True)
    assert "--ink: #4b2e83" in css and "--ink-wash:" in css
    # Every shade follows the school colour, in light and dark, so nothing stays Insights blue.
    light, dark = css.split("\n")[0], css.split("\n")[2]
    for part in (light, dark):
        assert "--ink-strong:" in part and "--ink-line:" in part
    assert "#163a69" not in css and "#c4d3ea" not in css
    admin.post("/api/settings/logo", {"data": b64(PNG)})
    with cmap_app.test_request_context():
        branding.forget()
        html = branding.email_html("Hi Taylor,\n\nOne thing waits: https://canvas.test/x?a=1&b=<2>\n\nThanks")
    assert "border-top:4px solid #4b2e83" in html and "/school/logo?v=" in html
    assert "&lt;2&gt;" in html and "<2>" not in html  # the text is escaped
    assert '<a href="https://canvas.test/x?a=1&amp;b=&lt;2&gt;"' in html


def test_emails_go_with_an_html_version(cmap_app):
    from email import message_from_bytes

    from insights import mail

    sent = []

    class Auth:
        def delegated_token(self, sender, scope):
            return "t"

    class Http:
        def post(self, url, json=None, headers=None, timeout=None):
            sent.append(json["raw"])

            class R:
                status_code = 200
                text = ""
            return R()

    with cmap_app.app_context():
        mail.gmail_send(Http(), Auth(), "forms@school.test", "t@school.test", "Hello", "Line one\n\nLine two")
    msg = message_from_bytes(base64.urlsafe_b64decode(sent[0]))
    kinds = [p.get_content_type() for p in msg.walk()]
    assert "text/plain" in kinds and "text/html" in kinds


def test_printed_documents_carry_the_logo(admin, cmap_app):
    admin.post("/api/settings/logo", {"data": b64(PNG)})
    admin.post("/api/settings/admins", {"values": {"brand_color": "#7a1f2b"}})
    admin.get("/api/curriculum")
    doc = admin.get("/api/curriculum/export/guide").get_data(as_text=True)
    assert 'src="data:image/png;base64,' in doc and "6px solid #7a1f2b" in doc


# --- Getting started ------------------------------------------------------------------


def test_getting_started_tracks_setup_and_nudges_admins_on_home(admin, teacher, cmap_app):
    out = admin.get("/api/setup/steps").get_json()
    keys = [s["key"] for s in out["steps"]]
    assert keys[:3] == ["about", "look", "admins"] and out["done"] < out["of"]
    about = next(s for s in out["steps"] if s["key"] == "about")
    assert about["href"] == "/settings#admins/sec-about-your-school"
    assert not next(s for s in out["steps"] if s["key"] == "messages")["done"]
    home = admin.get("/api/home").get_json()["items"]
    assert any(i["title"] == "Finish setting up Insights" for i in home)
    assert not any(i.get("area") == "setup" for i in teacher.get("/api/home").get_json()["items"])
    # Steps done by setting things, or by marking a choice looked over.
    admin.post("/api/settings/admins", {"values": {"name": "Downtown School"}})
    out = admin.post("/api/setup/steps", {"key": "messages"}).get_json()
    by = {s["key"]: s for s in out["steps"]}
    assert by["about"]["done"] and by["messages"]["done"]
    assert admin.post("/api/setup/steps", {"key": "about"}).status_code == 404  # done by setting it, not by ticking
    # Hidden from Home on request.
    admin.post("/api/setup/steps", {"key": "hidden", "hide": True})
    assert not any(i.get("area") == "setup" for i in admin.get("/api/home").get_json()["items"])
    assert teacher.get("/api/setup/steps").status_code == 403


def test_the_setup_check_result_counts(admin):
    admin.get("/api/setup/check")
    by = {s["key"]: s for s in admin.get("/api/setup/steps").get_json()["steps"]}
    assert "done" in by["check"]


def test_the_schools_name_for_insights_names_pages(admin, cmap_app):
    from insights import spa

    assert admin.post("/api/settings/admins", {"values": {"menu_label": "Compass"}}).status_code == 200
    with cmap_app.test_request_context():
        assert spa._app_name() == "Compass"
    assert "{{ app_name or 'Insights' }}</title>" in (Path(spa.__file__).parent / "templates" / "spa.html").read_text()


def test_second_color_takes_any_color_and_is_shaded_to_stand_out():
    assert branding.check_accent("") == ""
    assert branding.check_accent("FC3") == "#ffcc33"   # light gold is fine: it's never text
    with pytest.raises(settings_store.Invalid):
        branding.check_accent("gold")
    day, night = branding.accent_shades("#ffcc33")
    assert branding._ratio(day, branding.LIGHT_SHEET) >= 3 and branding._ratio(night, branding.DARK_SHEET) >= 3
    dark_navy = "#14213d"
    d2, n2 = branding.accent_shades(dark_navy)
    assert d2 == dark_navy and branding._ratio(n2, branding.DARK_SHEET) >= 3


def test_second_color_reaches_the_theme(admin, cmap_app):
    assert admin.post("/api/settings/admins", {"values": {"accent_color": "#ffcc33"}}).status_code == 200
    css = admin.get("/school/theme.css").get_data(as_text=True)
    day, night = branding.accent_shades("#ffcc33")
    assert f"--accent: {day}" in css and f"--accent: {night}" in css and "--accent-wash" in css
    assert admin.post("/api/settings/admins", {"values": {"accent_color": ""}}).status_code == 200
    assert "--accent" not in admin.get("/school/theme.css").get_data(as_text=True)


def test_a_school_colour_that_looks_like_a_status_stays_on_the_frame(admin, cmap_app):
    """A maroon, orange, gold or green school colour would make ordinary things look like warnings
    (or like "done"), so it keeps the frame and main buttons and the rest uses a quiet ink."""
    assert [branding.clashes(c) for c in ("#a6192e", "#c2571a", "#8a6d00", "#1e6b3a")] == ["red", "red", "amber", "green"]
    assert [branding.clashes(c) for c in ("#1f4e8c", "#4b2e83", "#00594f", "#45494f")] == ["", "", "", ""]
    quiet = branding.quiet_ink("#a6192e")
    assert branding._ratio(quiet, branding.LIGHT_SHEET) >= 4.5 and branding.clashes(quiet) == ""
    assert branding._ratio(branding.quiet_ink("#a6192e", branding.DARK_SHEET), branding.DARK_SHEET) >= 4.5

    assert admin.post("/api/settings/admins", {"values": {"brand_color": "#a6192e"}}).status_code == 200
    css = admin.get("/school/theme.css").get_data(as_text=True)
    assert "--brand: #a6192e" in css and "--brand-btn: #a6192e" in css and f"--ink: {quiet}" in css
    assert "--heat:" in css and "--mark:" in css and "looks like Insights' red" in css
    # A colour that doesn't clash keeps the whole ink, as before.
    assert admin.post("/api/settings/admins", {"values": {"brand_color": "#1f4e8c"}}).status_code == 200
    css = admin.get("/school/theme.css").get_data(as_text=True)
    assert "--ink: #1f4e8c" in css and "--brand-btn" not in css
    assert admin.post("/api/settings/admins", {"values": {"brand_color": ""}}).status_code == 200
