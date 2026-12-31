"""A fake of Google Calendar's events API for people's primary calendars: just the calls class calendars make,
with deleted events kept (as Google keeps them) so making one again answers 409."""

from __future__ import annotations

import json
import re
from urllib.parse import parse_qs, unquote, urlparse

import requests

from .fake_directory import _resp

CALENDAR_HOST = "https://www.googleapis.com"


class FakeCalendar(requests.adapters.BaseAdapter):
    def __init__(self):
        super().__init__()
        self.events: dict[str, dict[str, dict]] = {}   # by person, by event id (status "cancelled" when deleted)
        self.calls: list[tuple[str, str, str]] = []    # (person, method, event id)
        self.slow_once: set[str] = set()                # people whose next call answers 429
        self.refuse: set[str] = set()                   # people Google won't let Insights act as
        self.labels: dict[str, list] = {}               # each person's custom event labels
        self.no_labels: set[str] = set()                # people whose calendar refuses custom labels
        self.label_writes: list[str] = []               # ids written with eventLabelVersion=1

    def send(self, request, **kwargs):
        url = urlparse(request.url)
        path, q = unquote(url.path), parse_qs(url.query)
        who = re.match(r"Bearer tok-(.+?)-", request.headers.get("Authorization", ""))
        person = who.group(1) if who else ""
        body = json.loads(request.body) if request.body else {}
        if path == "/calendar/v3/calendars/primary":
            self.calls.append((person, request.method, "calendar"))
            if person in self.no_labels:
                return _resp(request, 403, {"error": {"message": "Custom labels aren't available"}})
            if request.method == "PATCH":
                self.labels[person] = body["labelProperties"]["eventLabels"]
            return _resp(request, 200, {"labelProperties": {"eventLabels": self.labels.get(person, [])}})
        m = re.fullmatch(r"/calendar/v3/calendars/primary/events(?:/([^/]+))?", path)
        if not m:
            return _resp(request, 404, {"error": {"message": "not faked"}})
        eid = m.group(1) or body.get("id", "")
        self.calls.append((person, request.method, eid))
        if person in self.refuse:
            return _resp(request, 403, {"error": {"message": "Not Authorized to access this resource/api"}})
        if person in self.slow_once:
            self.slow_once.discard(person)
            return _resp(request, 429, {"error": {"message": "Rate Limit Exceeded"}})
        mine = self.events.setdefault(person, {})
        if request.method == "GET":
            want = (q.get("privateExtendedProperty") or [""])[0]
            k, _, v = want.partition("=")
            items = [e for e in mine.values() if e.get("status") != "cancelled"
                     and (e.get("extendedProperties") or {}).get("private", {}).get(k) == v
                     and (not q.get("timeMin") or (e.get("start") or {}).get("dateTime", "9") >= q["timeMin"][0])]
            return _resp(request, 200, {"items": items})
        if body.get("eventLabelId"):
            if (q.get("eventLabelVersion") or [""])[0] != "1":
                return _resp(request, 400, {"error": {"message": "eventLabelId needs eventLabelVersion=1"}})
            if not any(x["id"] == body["eventLabelId"] for x in self.labels.get(person, [])):
                return _resp(request, 400, {"error": {"message": "No such label"}})
            self.label_writes.append(eid)
        if request.method == "POST":
            if eid in mine:
                return _resp(request, 409, {"error": {"message": "The requested identifier already exists."}})
            mine[eid] = body
            return _resp(request, 200, body)
        if request.method == "PUT":
            if eid not in mine:
                return _resp(request, 404, {"error": {"message": "Not Found"}})
            mine[eid] = body
            return _resp(request, 200, body)
        if request.method == "DELETE":
            if eid not in mine or mine[eid].get("status") == "cancelled":
                return _resp(request, 410, {"error": {"message": "Resource has been deleted"}})
            mine[eid] = {**mine[eid], "status": "cancelled"}
            return _resp(request, 204)
        return _resp(request, 405)

    def live(self, person: str) -> list[dict]:
        return [e for e in self.events.get(person, {}).values() if e.get("status") != "cancelled"]

    def close(self):
        pass
