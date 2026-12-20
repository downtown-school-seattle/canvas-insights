"""Speed: versioned static files cached for a year, and gzip."""

import gzip
import re


def test_static_files_are_versioned_and_cached(flow, client):
    flow.full()
    page = client.get("/courses/101").get_data(as_text=True)
    css = re.search(r'href="(/static/app\.css\?v=[0-9a-f]{10})"', page).group(1)
    r = client.get(css, headers={"Accept-Encoding": "gzip"})
    assert r.status_code == 200 and "immutable" in r.headers["Cache-Control"]
    assert r.headers["Content-Encoding"] == "gzip" and b":root" in gzip.decompress(r.data)
    assert int(r.headers["Content-Length"]) < 40000          # the stylesheet is ~100 KB before


def test_json_is_compressed_only_when_asked(flow, client):
    flow.full()
    plain = client.get("/api/courses/101/insights")
    packed = client.get("/api/courses/101/insights", headers={"Accept-Encoding": "gzip, br"})
    assert "Content-Encoding" not in plain.headers
    import json

    assert packed.headers.get("Content-Encoding") == "gzip"
    assert json.loads(gzip.decompress(packed.data)).keys() == plain.get_json().keys()
