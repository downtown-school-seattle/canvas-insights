"""The Firestore store, against a small stand-in for Firestore's REST API."""

import json
import re
from urllib.parse import parse_qs, unquote, urlparse

import requests
from requests.adapters import BaseAdapter

from insights.store import FirestoreStore, MemoryStore, decode, encode

BASE = "/v1/projects/p1/databases/(default)/documents"


class FakeAuth:
    def token(self):
        return "t"

    def project_id(self):
        return "p1"


class FakeFirestore(BaseAdapter):
    def __init__(self):
        super().__init__()
        self.docs: dict[str, dict] = {}
        self.clock = 0
        self.race_once = False  # someone else writes between our read and write

    def _resp(self, req, status, body):
        r = requests.Response()
        r.status_code, r.request, r.url = status, req, req.url
        r._content = json.dumps(body).encode()
        return r

    def _raw(self, name):
        d = self.docs[name]
        return {"name": f"projects/p1/databases/(default)/documents/{name}", "fields": d["fields"], "updateTime": d["t"]}

    def send(self, req, **kw):
        url = urlparse(req.url)
        path = unquote(url.path)
        q = parse_qs(url.query)
        body = json.loads(req.body) if req.body else {}
        assert req.headers["Authorization"] == "Bearer t"
        if path.endswith(":runQuery"):
            sq = body["structuredQuery"]
            coll = sq["from"][0]["collectionId"]
            f = sq["where"]["fieldFilter"]
            out = []
            for name in self.docs:
                if not name.startswith(coll + "/"):
                    continue
                val = decode(self.docs[name]["fields"].get(f["field"]["fieldPath"], {"nullValue": None}))
                want = decode(f["value"])
                op = f["op"]
                if op == "EQUAL":
                    ok = val == want
                elif op == "IN":
                    ok = val in want
                else:
                    ok = isinstance(val, list) and any(w in val for w in want)
                if ok:
                    out.append({"document": self._raw(name)})
            return self._resp(req, 200, out)
        rel = path[len(BASE) + 1:]
        if req.method == "POST":
            name = f"{rel}/{q['documentId'][0]}"
            self.clock += 1
            self.docs[name] = {"fields": body["fields"], "t": f"t{self.clock}"}
            return self._resp(req, 200, self._raw(name))
        if req.method == "GET":
            if rel in self.docs:
                return self._resp(req, 200, self._raw(rel))
            if "/" not in rel:
                return self._resp(req, 200, {"documents": [self._raw(n) for n in self.docs if n.startswith(rel + "/")]})
            return self._resp(req, 404, {})
        if req.method == "PATCH":
            if self.race_once:
                self.race_once = False
                self.clock += 1
                self.docs[rel]["t"] = f"t{self.clock}"
            want = q.get("currentDocument.updateTime", [None])[0]
            if want and self.docs[rel]["t"] != want:
                return self._resp(req, 400, {"error": {"status": "FAILED_PRECONDITION"}})
            self.clock += 1
            self.docs[rel] = {"fields": body["fields"], "t": f"t{self.clock}"}
            return self._resp(req, 200, self._raw(rel))
        return self._resp(req, 400, {})

    def close(self):
        pass


def firestore():
    fake = FakeFirestore()
    http = requests.Session()
    http.mount("https://firestore.googleapis.com", fake)
    return FirestoreStore(http, FakeAuth()), fake


def test_values_survive_the_round_trip():
    doc = {"n": 3, "f": 1.5, "s": "hi", "b": True, "none": None, "list": [1, "a"],
           "map": {"101": {"plans": {"11": {"plan": "x", "by": ""}}}}}
    assert decode(encode(doc)) == doc


def test_create_get_query_and_list():
    store, _ = firestore()
    a = store.create("absences", {"student_id": 1003, "course_ids": [101, 102]})
    store.create("absences", {"student_id": 1006, "course_ids": [102]})
    assert store.get("absences", a) == {"student_id": 1003, "course_ids": [101, 102], "id": a}
    assert store.get("absences", "nope") is None
    assert [d["id"] for d in store.query("absences", "student_id", "==", 1003)] == [a]
    assert len(store.query("absences", "course_ids", "array-contains-any", [102])) == 2
    assert len(store.all("absences")) == 2


def test_update_retries_when_someone_else_wrote_first():
    store, fake = firestore()
    a = store.create("absences", {"count": 1})
    fake.race_once = True
    calls = []

    def bump(d):
        calls.append(1)
        d["count"] += 1

    assert store.update("absences", a, bump)["count"] == 2
    assert len(calls) == 2  # read again after the conflict, then saved


def test_memory_store_matches():
    store = MemoryStore()
    a = store.create("bookings", {"course_id": 101})
    store.update("bookings", a, lambda d: d.update(status="cancelled"))
    assert store.query("bookings", "course_id", "in", [101, 102])[0]["status"] == "cancelled"


def test_a_named_database_is_used_when_set():
    from insights.store import FirestoreStore

    class Auth:
        def token(self):
            return "t"

    s = FirestoreStore(object(), Auth(), "proj", "insights")
    assert s._base().endswith("/projects/proj/databases/insights/documents")
    assert FirestoreStore(object(), Auth(), "proj")._base().endswith("/databases/(default)/documents")
