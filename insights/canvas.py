"""A small Canvas REST client: pagination and throttling, nothing else.

Canvas throttles each token with a cost budget and answers 403 or 429
"Rate Limit Exceeded" when it runs out; the client waits and retries.
https://canvas.instructure.com/doc/api/file.throttling.html
"""

from __future__ import annotations

import time
from typing import Callable, Iterator

import requests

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


def _throttled(resp: requests.Response) -> bool:
    if resp.status_code == 429:
        return True
    return resp.status_code == 403 and "rate limit" in resp.text.lower()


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

    def _request(self, url: str, params: dict | None) -> requests.Response:
        for attempt, delay in enumerate((*RETRY_DELAYS, None)):
            resp = self.http.get(url, params=params, headers=self.headers, timeout=30)
            self.requests_made += 1
            if _throttled(resp) and delay is not None:
                self.sleep(delay)
                continue
            break
        if resp.status_code == 401:
            raise CanvasAuthError("Canvas rejected the access token", 401)
        if resp.status_code in (403, 404) and not _throttled(resp):
            raise CanvasPermissionError("You don't have access to this in Canvas", resp.status_code)
        if resp.status_code >= 400:
            raise CanvasError(f"Canvas returned HTTP {resp.status_code}", resp.status_code)
        remaining = resp.headers.get("X-Rate-Limit-Remaining")
        try:
            if remaining is not None and float(remaining) < LOW_BUDGET:
                self.sleep(0.5)
        except ValueError:
            pass
        return resp

    def get(self, path: str, params: dict | None = None):
        return self._request(f"{self.base_url}/api/v1{path}", params).json()

    def get_all(self, path: str, params: dict | None = None) -> list:
        return list(self.iter_all(path, params))

    def iter_all(self, path: str, params: dict | None = None) -> Iterator:
        params = {"per_page": 100, **(params or {})}
        url: str | None = f"{self.base_url}/api/v1{path}"
        pages = 0
        while url:
            resp = self._request(url, params)
            pages += 1
            body = resp.json()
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
