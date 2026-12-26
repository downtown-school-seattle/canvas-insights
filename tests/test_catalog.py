"""Course catalog: the program of studies from the planner's list and Scope & sequence."""

from insights import catalog, planner
from insights.curriculum import PAGES

from .conftest import https_client
from .test_curriculum import admin, cmap_app, teacher  # noqa: F401


def setup(app):
    store = app.extensions["request_store"]
    store.put(planner.META, "config", {"catalog": [
        {"code": "CHEM", "name": "Chemistry", "subject": "science", "credits": 1, "lab": True, "after": ["BIO"]},
        {"code": "BIO", "name": "Biology", "subject": "science", "credits": 1, "lab": True},
        {"code": "ART1", "name": "Art 1", "subject": "art", "credits": 0.5},
        {"code": "OLD", "name": "Retired course", "subject": "art", "credits": 1, "offered": False}]})
    with app.test_request_context():
        from insights.curriculum import current_year

        year = current_year()
    store.put(PAGES, f"{year}_CHEM", {"description": "Matter and how it changes.\n\nLab every week.",
                                      "units": [{"title": "Atoms"}, {"title": "Bonding"}]})


def test_the_catalog_and_its_public_link(cmap_app, admin, teacher):
    setup(cmap_app)
    out = admin.get("/api/catalog").get_json()
    science = next(d for d in out["departments"] if d["id"] == "science")
    chem = next(c for c in science["courses"] if c["code"] == "CHEM")
    assert chem["description"].startswith("Matter") and chem["units"] == ["Atoms", "Bonding"] and chem["after"] == ["Biology"]
    assert "OLD" not in [c["code"] for d in out["departments"] for c in d["courses"]]      # not offered
    assert teacher.post("/api/catalog", {"title": "Mine"}).status_code == 403
    assert admin.post("/api/catalog", {"year": "next year"}).status_code == 400

    out = admin.post("/api/catalog", {"title": "Program of studies", "year": "2027-28", "intro": "Welcome.\n\nChoose well.",
                                      "hidden_courses": ["ART1"]}).get_json()
    page = admin.get("/catalog/view").get_data(as_text=True)
    assert "Chemistry" in page and "Art 1" not in page and "Lab every week." in page and "2027-28" in page

    assert not out["public_url"]
    out = admin.post("/api/catalog", {"link": "new"}).get_json()
    token = out["public_url"].rsplit("/", 1)[1]
    assert out["public_url"] == f"{cmap_app.config['SETTINGS'].public_url}/catalog/p/{token}"
    family = https_client(cmap_app)                      # not signed in
    r = family.get(f"/catalog/p/{token}")
    assert r.status_code == 200 and "Chemistry" in r.get_data(as_text=True) and r.headers["X-Robots-Tag"] == "noindex"
    assert family.get("/catalog/p/wrong").status_code == 404
    assert family.get("/catalog/view").status_code == 401
    admin.post("/api/catalog", {"link": "off"})
    assert family.get(f"/catalog/p/{token}").status_code == 404
