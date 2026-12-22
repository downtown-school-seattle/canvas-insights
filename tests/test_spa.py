"""The new look (spa.py): who sees it, what the page carries, and that the
classic page is always there to fall back to."""

import json
import re

import pytest

from insights import settings_store

from .test_recovery_counseling import admin, rapp  # noqa: F401


@pytest.fixture
def built(rapp, tmp_path):  # noqa: F811
    """A front end that has been built (only its manifest matters here)."""
    m = tmp_path / "manifest.json"
    m.write_text(json.dumps({"src/main.tsx": {"file": "assets/main-abc.js", "css": ["assets/main-abc.css"], "isEntry": True}}))
    rapp.config["SPA_MANIFEST"] = str(m)
    return m


def boot(html: str) -> dict:
    return json.loads(re.search(r'<script type="application/json" id="boot">(.*?)</script>', html, re.S).group(1))


def test_without_a_built_front_end_the_classic_page_shows(rapp, fake, admin, tmp_path):  # noqa: F811
    rapp.config["SPA_MANIFEST"] = str(tmp_path / "missing.json")
    html = admin.get("/scheduler").get_data(as_text=True)
    assert "scheduler.js" in html and 'data-look="new"' not in html
    # A view's own address goes to the same view on the classic page.
    r = admin.get("/scheduler/courses?year=2027-28&panel=course:x")
    assert r.status_code == 302 and r.headers["Location"].endswith("/scheduler?year=2027-28#courses")


def test_the_new_look_page_carries_what_every_page_needs(rapp, fake, admin, built):  # noqa: F811
    r = admin.get("/scheduler")
    html = r.get_data(as_text=True)
    assert 'data-look="new"' in html and "/static/app/assets/main-abc.js" in html and "/static/app/assets/main-abc.css" in html
    b = boot(html)
    assert b["page"] == "scheduler" and b["user"]["name"] == "Avery Admin" and b["user"]["initials"] == "AA" and b["csrf"]
    keys = [link["key"] for link in b["nav"]["links"]]
    assert "home" in keys and "scheduler" in keys
    assert next(link for link in b["nav"]["links"] if link["key"] == "scheduler")["spa"] is True
    assert b["pages"]["scheduler"] == "/scheduler"
    # The one style sheet dialogs add is allowed by this page's nonce, and nothing inline runs.
    nonce = re.search(r'<meta name="csp-nonce" content="([^"]+)">', html).group(1)
    csp = r.headers["Content-Security-Policy"]
    assert f"style-src 'self' 'nonce-{nonce}'" in csp and "script-src 'self';" in csp
    assert "<script>" not in html
    # Deep addresses are drawn by the same page.
    assert boot(admin.get("/scheduler/run/abc/grid").get_data(as_text=True))["page"] == "scheduler"
    # Classic pages keep the strict style policy.
    assert "nonce" not in admin.get("/settings?look=classic").headers["Content-Security-Policy"]


def test_each_person_and_the_school_choose(rapp, fake, admin, built):  # noqa: F811
    assert 'data-look="new"' in admin.get("/scheduler").get_data(as_text=True)
    assert 'data-look="new"' not in admin.get("/scheduler?look=classic").get_data(as_text=True)
    # A person's own choice.
    assert admin.post("/api/prefs", {"look": "classic"}).get_json()["look"] == "classic"
    assert 'data-look="new"' not in admin.get("/scheduler").get_data(as_text=True)
    assert 'data-look="new"' in admin.get("/scheduler?look=new").get_data(as_text=True)
    assert admin.post("/api/prefs", {"look": "sparkly"}).status_code == 400
    # Back to the school's choice, which an admin turns off.
    admin.post("/api/prefs", {"look": "school"})
    assert admin.post("/api/settings/admins", {"values": {"new_look": False}}).status_code == 200
    with rapp.app_context():
        settings_store.forget()
    assert 'data-look="new"' not in admin.get("/scheduler").get_data(as_text=True)
    admin.post("/api/prefs", {"look": "new"})
    assert 'data-look="new"' in admin.get("/scheduler").get_data(as_text=True)


def test_classic_pages_are_unchanged(rapp, fake, admin, built):  # noqa: F811
    html = admin.get("/settings?look=classic").get_data(as_text=True)
    assert 'data-look="new"' not in html and "common.js" in html


def test_settings_have_a_new_look(rapp, fake, admin, built):  # noqa: F811
    for path in ("/settings", "/settings/requests", "/settings/planner/advisees", "/settings/admins"):
        r = admin.get(path)
        assert r.status_code == 200, path
        assert boot(r.get_data(as_text=True))["page"] == "settings", path
    admin.post("/api/prefs", {"look": "classic"})
    assert admin.get("/settings/planner/advisees").headers["Location"].endswith("/settings#planner/advisees")


def test_the_daily_pages_have_a_new_look(rapp, fake, admin, built):  # noqa: F811
    for path, page in (("/home", "home"), ("/requests", "requests"), ("/requests/teaching", "requests"), ("/students", "students")):
        r = admin.get(path)
        assert r.status_code == 200, path
        assert boot(r.get_data(as_text=True))["page"] == page, path
    # Views and panels go to the classic page's own addresses for the classic look.
    admin.post("/api/prefs", {"look": "classic"})
    r = admin.get("/requests/teaching?panel=absence:abc")
    assert r.status_code == 302 and r.headers["Location"].endswith("/requests#absence/abc")
    assert admin.get("/students/2003").headers["Location"].endswith("/students#2003")


def test_the_support_pages_have_a_new_look(rapp, fake, admin, built):  # noqa: F811
    pages = (("/support", "support"), ("/support/tags", "support"), ("/recovery", "recovery"), ("/recovery/plan/abc", "recovery"),
             ("/counseling", "counseling"), ("/counseling/student/2003", "counseling"), ("/eap", "eap"), ("/eap/case/abc", "eap"),
             ("/transitions", "transitions"), ("/transitions/case/abc", "transitions"), ("/records", "records"), ("/records/setup", "records"),
             ("/attendance", "attendance"), ("/attendance/setup", "attendance"))
    for path, page in pages:
        r = admin.get(path)
        assert r.status_code == 200, path
        assert boot(r.get_data(as_text=True))["page"] == page, path
    # The classic look goes to each classic page's own address for the view or panel.
    admin.post("/api/prefs", {"look": "classic"})
    for path, where in (("/recovery/plan/abc", "/recovery#plan/abc"), ("/eap/all?panel=case:abc", "/eap#case/abc"),
                        ("/counseling/student/2003", "/counseling#student/2003"), ("/support?panel=student:2003", None),
                        ("/support/tags?panel=student:2003", "/support#student=2003"), ("/records/setup", "/records#setup"),
                        ("/attendance/setup", "/attendance#setup"), ("/transitions/case/abc", "/transitions#case/abc")):
        r = admin.get(path)
        if where is None:
            assert r.status_code == 200 and 'data-look="new"' not in r.get_data(as_text=True)
            continue
        assert r.status_code == 302 and r.headers["Location"].endswith(where), path


def test_the_course_admin_pages_have_a_new_look(rapp, fake, admin, built):  # noqa: F811
    for path, page in (("/catalog", "catalog"), ("/calendar", "workload"), ("/rollover", "rollover"), ("/rollover/mine", "rollover"),
                       ("/course-setup", "course_setup"), ("/course-setup/list", "course_setup")):
        r = admin.get(path)
        assert r.status_code == 200, path
        assert boot(r.get_data(as_text=True))["page"] == page, path
    admin.post("/api/prefs", {"look": "classic"})
    assert admin.get("/course-setup/list").headers["Location"].endswith("/course-setup#list")
    assert 'data-look="new"' not in admin.get("/catalog").get_data(as_text=True)


def test_course_evaluations_have_a_new_look(rapp, fake, admin, built):  # noqa: F811
    for path in ("/evals", "/evals/review", "/evals/review/abc", "/evals/faculty", "/evals/teacher/Morgan", "/evals/answer/abc"):
        r = admin.get(path)
        assert r.status_code == 200, path
        assert boot(r.get_data(as_text=True))["page"] == "evals", path
    admin.post("/api/prefs", {"look": "classic"})
    assert admin.get("/evals/review/abc").headers["Location"].endswith("/evals#review/abc")
    assert admin.get("/evals/review?panel=review:abc").headers["Location"].endswith("/evals#review/abc")


def test_the_planner_has_a_new_look(rapp, fake, admin, built):  # noqa: F811
    for path in ("/planner", "/planner/students", "/planner/student/2003", "/planner/samples", "/planner/setup"):
        r = admin.get(path)
        assert r.status_code == 200, path
        assert boot(r.get_data(as_text=True))["page"] == "planner", path
    admin.post("/api/prefs", {"look": "classic"})
    assert admin.get("/planner/student/2003").headers["Location"].endswith("/planner#student/2003")


def test_scope_and_sequence_has_a_new_look(rapp, fake, admin, built):  # noqa: F811
    for path in ("/curriculum", "/curriculum/align", "/curriculum/course/E100", "/curriculum/timeline/course",
                 "/curriculum/graph", "/curriculum/lists/courses"):
        r = admin.get(path)
        assert r.status_code == 200, path
        assert boot(r.get_data(as_text=True))["page"] == "curriculum", path
    admin.post("/api/prefs", {"look": "classic"})
    assert admin.get("/curriculum/course/E100").headers["Location"].endswith("/curriculum#course/E100")
    assert "curriculum.js" in admin.get("/curriculum").get_data(as_text=True)


def test_your_settings_usage_and_canvas_tools_have_a_new_look(rapp, fake, admin, built):  # noqa: F811
    for path, key in (("/me", "me"), ("/usage", "usage"), ("/canvas", "canvas"), ("/canvas/access", "canvas")):
        r = admin.get(path)
        assert r.status_code == 200, path
        assert boot(r.get_data(as_text=True))["page"] == key, path
    assert "canvas_url" in boot(admin.get("/canvas").get_data(as_text=True))["canvas_tools"]
    admin.post("/api/prefs", {"look": "classic"})
    assert admin.get("/canvas/access").headers["Location"].endswith("/canvas#access")
    assert "prefs.js" in admin.get("/me").get_data(as_text=True)


def test_blackbaud_has_a_new_look(rapp, fake, admin, built):  # noqa: F811
    for path in ("/blackbaud", "/blackbaud/rosters", "/blackbaud/term", "/blackbaud/setup"):
        r = admin.get(path)
        assert r.status_code == 200, path
        assert boot(r.get_data(as_text=True))["page"] == "blackbaud", path
    admin.post("/api/prefs", {"look": "classic"})
    assert admin.get("/blackbaud/term").headers["Location"].endswith("/blackbaud#term")
    assert "blackbaud.js" in admin.get("/blackbaud").get_data(as_text=True)
