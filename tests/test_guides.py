"""Guides on involved pages: each person's on/off choice and the guides they've finished."""

from pathlib import Path

from .test_curriculum import cmap_app, student, teacher  # noqa: F401

STATIC = Path(__file__).resolve().parents[1] / "insights" / "static"


def test_guides_start_on_and_remember_what_each_person_finished(teacher, student):
    assert teacher.get("/api/guides").get_json() == {"on": True, "done": {}}
    out = teacher.post("/api/guides", {"done": "scheduler-year"}).get_json()
    assert set(out["done"]) == {"scheduler-year"}
    assert teacher.post("/api/guides", {"done": "<script>"}).get_json()["done"].keys() == {"scheduler-year"}
    assert teacher.post("/api/guides", {"on": False}).get_json()["on"] is False
    assert student.get("/api/guides").get_json()["on"] is True  # each person's own
    again = teacher.post("/api/guides", {"on": True, "again": True}).get_json()
    assert again == {"on": True, "done": {}}


def test_guides_need_a_canvas_launch(cmap_app):
    from .conftest import https_client

    assert https_client(cmap_app).get("/api/guides").status_code == 403


def test_every_page_loads_the_guide_engine(teacher):
    page = teacher.get("/curriculum").get_data(as_text=True)
    assert "/static/guides.js" in page
    for name in ("curriculum", "scheduler", "eap", "recovery", "blackbaud"):
        assert "guides(" in (STATIC / f"{name}.js").read_text(), name
