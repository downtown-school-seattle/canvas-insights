"""A small Canvas REST client: pagination and throttling, nothing else.

Canvas throttles each token with a cost budget and answers 403 or 429
"Rate Limit Exceeded" when it runs out; the client waits and retries.
https://canvas.instructure.com/doc/api/file.throttling.html
"""

from __future__ import annotations

import re
import time
from typing import Callable, Iterator

import threading

import requests
from urllib.parse import urlparse

RETRY_DELAYS = (1, 2, 4, 8)
LOW_BUDGET = 100.0  # slow down when X-Rate-Limit-Remaining drops below this


class CanvasError(Exception):
    def __init__(self, message: str, status: int):
        super().__init__(message)
        self.status = status


class CanvasAuthError(CanvasError):
    """The token is invalid, expired or revoked."""


class CanvasPermissionError(CanvasError):
    """The signed-in person can't read this in Canvas."""


class CanvasScopeError(CanvasPermissionError):
    """The developer key doesn't allow this call (Enforce Scopes)."""


def _throttled(resp: requests.Response) -> bool:
    if resp.status_code == 429:
        return True
    return resp.status_code == 403 and "rate limit" in resp.text.lower()


def _endpoint(url: str) -> str:
    """The API path with IDs replaced, safe to log."""
    return re.sub(r"/\d+", "/:id", urlparse(url).path)


def _json(resp: requests.Response):
    """Canvas sometimes answers with an HTML error page (maintenance, a proxy)."""
    try:
        return resp.json()
    except ValueError as e:
        raise CanvasError("Canvas sent something other than JSON", 502) from e


def _canvas_message(resp: requests.Response) -> str:
    """Canvas's own words for an error. Its error bodies come in several
    shapes: {"errors": [{"message": ...}]}, {"errors": {"field": [...]}},
    {"message": ...}, or a bare list (POST /conversations does that)."""
    try:
        body = resp.json()
    except ValueError:
        return resp.text[:200]

    def words(x) -> str:
        if isinstance(x, dict):
            if x.get("message"):
                return str(x["message"])
            if "errors" in x:
                return words(x["errors"])
            return "; ".join(f"{k}: {words(v)}" for k, v in x.items() if v)
        if isinstance(x, list):
            return "; ".join(w for w in (words(i) for i in x) if w)
        return "" if x is None else str(x)

    return words(body)[:200]


class CanvasClient:
    def __init__(
        self,
        base_url: str,
        token: str,
        http: requests.Session,
        sleep: Callable[[float], None] = time.sleep,
        max_pages: int = 500,
    ):
        self.base_url = base_url.rstrip("/")
        self.http = http
        self.sleep = sleep
        self.max_pages = max_pages
        self.headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
        self.requests_made = 0
        self._count = threading.Lock()      # one course is read on several threads at once

    def _counted(self) -> None:
        with self._count:
            self.requests_made += 1

    def _request(self, url: str, params: dict | None) -> requests.Response:
        for attempt, delay in enumerate((*RETRY_DELAYS, None)):
            try:
                resp = self.http.get(url, params=params, headers=self.headers, timeout=30)
            except requests.RequestException as e:
                # A dropped connection or a slow Canvas: reading is safe to try again.
                if delay is None:
                    raise CanvasError(f"Couldn't reach Canvas ({type(e).__name__})", 504) from e
                self.sleep(delay)
                continue
            self._counted()
            if _throttled(resp) and delay is not None:
                self.sleep(delay)
                continue
            break
        # Canvas answers 401 both for a bad token and for "not allowed"; only
        # a bad token comes with a WWW-Authenticate header.
        # "Insufficient scopes" (Enforce Scopes on the developer key) isn't a
        # bad token either, so it mustn't sign the person out.
        if resp.status_code == 401 and "insufficient scope" in resp.text.lower():
            raise CanvasScopeError(
                f"The developer key doesn't allow {_endpoint(url)}. Add its scope (docs/SETUP.md).", 401)
        if resp.status_code == 401 and "WWW-Authenticate" in resp.headers:
            raise CanvasAuthError("Canvas rejected the access token", 401)
        if resp.status_code in (401, 403, 404) and not _throttled(resp):
            raise CanvasPermissionError(
                f"Canvas refused {_endpoint(url)} (HTTP {resp.status_code}): {_canvas_message(resp)}",
                resp.status_code,
            )
        if resp.status_code >= 400:
            raise CanvasError(f"Canvas returned HTTP {resp.status_code}", resp.status_code)
        remaining = resp.headers.get("X-Rate-Limit-Remaining")
        try:
            if remaining is not None and float(remaining) < LOW_BUDGET:
                self.sleep(0.5)
        except ValueError:
            pass
        return resp

    def _write(self, method: str, path: str, data: dict | None = None):
        """A change in Canvas. Never retried automatically except when
        Canvas throttles before doing anything."""
        url = f"{self.base_url}/api/v1{path}"
        for delay in (*RETRY_DELAYS, None):
            try:
                resp = self.http.request(method, url, data=data, headers=self.headers, timeout=30)
            except requests.RequestException as e:
                # Not retried: Canvas may have made the change before the connection dropped.
                raise CanvasError(f"Couldn't reach Canvas ({type(e).__name__}); check whether it went through", 504) from e
            self._counted()
            if _throttled(resp) and delay is not None:
                self.sleep(delay)
                continue
            break
        if resp.status_code == 401 and "WWW-Authenticate" in resp.headers:
            raise CanvasAuthError("Canvas rejected the access token", 401)
        if resp.status_code in (401, 403, 404):
            raise CanvasPermissionError(
                f"Canvas refused {_endpoint(url)} (HTTP {resp.status_code}): {_canvas_message(resp)}",
                resp.status_code,
            )
        if resp.status_code >= 400:
            raise CanvasError(f"Canvas returned HTTP {resp.status_code}: {_canvas_message(resp)}", resp.status_code)
        from .outside import record  # every change Canvas accepted, in one history (outside.py)

        record("canvas", method, path, data)
        try:
            return resp.json() if resp.content else {}
        except ValueError:
            return {}

    def post(self, path: str, data: dict | None = None):
        return self._write("POST", path, data)

    def put(self, path: str, data: dict | None = None):
        return self._write("PUT", path, data)

    def delete(self, path: str, data: dict | None = None):
        return self._write("DELETE", path, data)

    def get(self, path: str, params: dict | None = None):
        return _json(self._request(f"{self.base_url}/api/v1{path}", params))

    def get_all(self, path: str, params: dict | None = None) -> list:
        return list(self.iter_all(path, params))

    def iter_all(self, path: str, params: dict | None = None) -> Iterator:
        params = {"per_page": 100, **(params or {})}
        url: str | None = f"{self.base_url}/api/v1{path}"
        pages = 0
        while url:
            resp = self._request(url, params)
            pages += 1
            body = _json(resp)
            if isinstance(body, list):
                yield from body
            else:
                yield body
            nxt = resp.links.get("next", {}).get("url")
            # Never send the token anywhere but this Canvas.
            if nxt and not nxt.startswith(self.base_url + "/"):
                raise CanvasError("Canvas pagination pointed at another host", 502)
            # Canvas's next link already carries every query parameter.
            url, params = (nxt, None) if nxt else (None, None)
            if pages >= self.max_pages:
                raise CanvasError("Too many pages from Canvas; stopping", 500)
