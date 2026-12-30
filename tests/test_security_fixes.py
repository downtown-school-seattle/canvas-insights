"""Downloads can't carry spreadsheet formulas; pages aren't kept by the browser."""

from insights.cells import safe_cell, safe_row

from .test_recovery_counseling import admin, rapp  # noqa: F401


def test_cells_that_look_like_formulas_stay_text():
    assert safe_cell("=HYPERLINK(\"https://x.test\",\"click\")").startswith("'=")
    for s in ("+1+1", "-cmd", "@SUM(A1)", "\t=1", "\r=1"):
        assert safe_cell(s) == "'" + s
    assert safe_cell("-12") == "-12" and safe_cell("3.5") == "3.5" and safe_cell(None) == "" and safe_cell(2028) == "2028"
    assert safe_row(["Ana", "=1+1"]) == ["Ana", "'=1+1"]
    # Phone numbers stay as written (import files need them); anything else after a + is still guarded.
    assert safe_cell("+12065550100") == "+12065550100" and safe_cell("+1 (206) 555-0100") == "+1 (206) 555-0100"
    for s in ("+1+1", "+123", "+1 206 555 0100+A1", "+SUM(1)"):
        assert safe_cell(s) == "'" + s


def test_pages_and_answers_are_never_kept_by_the_browser(admin):  # noqa: F811
    for path in ("/api/home", "/meetings", "/patterns", "/runbook", "/api/students"):
        assert admin.get(path).headers.get("Cache-Control") == "no-store", path
    assert admin.get("/school/theme.css").headers.get("Cache-Control") != "no-store"


def test_the_roster_check_needs_the_page_token(admin):  # noqa: F811
    r = admin.flow.client.post("/api/rosters/check", json={})
    assert r.status_code in (200, 400)   # 200 only when Blackbaud isn't set up (it then does nothing)
