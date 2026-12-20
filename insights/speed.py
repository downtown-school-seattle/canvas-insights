"""Speed: the app's own files cached by browsers, and responses compressed.

* Static files get a version in their address (`/static/app.css?v=3f2a…`,
  from the file's contents), so browsers keep them for a year and fetch a new
  copy only when the file changes. Before this, every page inside Canvas
  asked again for each stylesheet and script.
* Text responses (pages, JSON, CSS, JavaScript, SVG) over 1 KB are gzipped
  for browsers that accept it: the stylesheets and scripts shrink to about a
  fifth, and long JSON lists more. Compressed static files are kept in memory.
"""

from __future__ import annotations

import gzip
import hashlib
import os

from flask import Flask, request

COMPRESSIBLE = ("text/", "application/json", "application/javascript", "image/svg+xml")
MIN_SIZE = 1024


def init(app: Flask) -> None:
    versions: dict[str, str] = {}
    packed: dict[tuple[str, str], bytes] = {}

    def version(filename: str) -> str:
        path = os.path.join(app.static_folder or "", filename)
        try:
            stamp = os.stat(path).st_mtime_ns
        except OSError:
            return ""
        key = f"{filename}:{stamp}"
        if key not in versions:
            with open(path, "rb") as f:
                versions[key] = hashlib.sha1(f.read()).hexdigest()[:10]
        return versions[key]

    @app.url_defaults
    def static_version(endpoint, values):
        if endpoint == "static" and "filename" in values and "v" not in values:
            v = version(values["filename"])
            if v:
                values["v"] = v

    @app.after_request
    def speed(resp):
        if request.path.startswith("/static/"):
            if request.args.get("v"):
                resp.headers["Cache-Control"] = "public, max-age=31536000, immutable"
            else:
                resp.headers.setdefault("Cache-Control", "public, max-age=3600")
        if (resp.status_code != 200 or "gzip" not in (request.headers.get("Accept-Encoding") or "")
                or resp.headers.get("Content-Encoding") or not (resp.mimetype or "").startswith(COMPRESSIBLE)
                or resp.is_streamed and not resp.direct_passthrough):
            return resp
        static = request.path.startswith("/static/")
        key = (request.path, request.args.get("v", ""))
        if static and key in packed:
            body = packed[key]
        else:
            resp.direct_passthrough = False
            data = resp.get_data()
            if len(data) < MIN_SIZE:
                return resp
            body = gzip.compress(data, compresslevel=6)
            if static and len(packed) < 200:
                packed[key] = body
        resp.set_data(body)
        resp.headers["Content-Encoding"] = "gzip"
        resp.headers["Content-Length"] = str(len(body))
        resp.vary.add("Accept-Encoding")
        if resp.headers.get("ETag") and not resp.headers["ETag"].endswith('-gz"'):
            resp.headers["ETag"] = resp.headers["ETag"].rstrip('"') + '-gz"'
        return resp
