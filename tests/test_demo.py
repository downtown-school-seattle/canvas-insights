"""The demo start page, the tour list and the Codespaces setup agree."""

import json
import re
from pathlib import Path

from scripts import demo_tour, make_tour
from scripts.demo import app

ROOT = Path(__file__).resolve().parents[1]


def demo_routes():
    return {r.rule for r in app.url_map.iter_rules() if r.rule.startswith("/demo")}


def test_every_stop_is_a_demo_sign_in():
    routes = demo_routes()
    stops = list(demo_tour.stops())
    assert stops and all(s["route"] in routes for s in stops)
    assert len({s["route"] for s in stops}) == len(stops)


def test_every_sign_in_is_listed():
    listed = {s["route"] for s in demo_tour.stops()}
    missing = demo_routes() - listed - {"/demo/start", "/demo/start.css"}
    assert not missing


def test_start_page_lists_everyone_and_root_goes_there():
    c = app.test_client()
    r = c.get("/")
    assert r.status_code == 302 and r.headers["Location"].endswith("/demo/start")
    page = c.get("/demo/start").get_data(as_text=True)
    for s in demo_tour.stops():
        assert f'href="{s["route"]}"' in page
    css = c.get("/demo/start.css")
    assert css.mimetype == "text/css"
    assert "<style" not in page and "<script>" not in page  # the CSP allows neither


def test_tour_page_escapes_and_links_images():
    taken = [{**s, "image": s["slug"] + ".png"} for s in demo_tour.stops() if s["tour"]]
    taken[0] = {**taken[0], "text": "<b>x</b>"}
    page = make_tour.page(taken)
    assert "&lt;b&gt;x&lt;/b&gt;" in page
    assert page.count("<img ") == len(taken)
    assert make_tour.CODESPACE in page


def test_codespace_forwards_the_demo_port():
    text = (ROOT / ".devcontainer" / "devcontainer.json").read_text()
    conf = json.loads(re.sub(r"^\s*//.*$", "", text, flags=re.M))
    assert 8000 in conf["forwardPorts"]
    assert "scripts/demo.py" in json.dumps(conf["postAttachCommand"])
    assert (ROOT / conf["customizations"]["codespaces"]["openFiles"][0]).exists()
