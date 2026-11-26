"""Where requests are kept: test accommodation bookings and planned absences.

Everything else in Insights is read live from Canvas. Requests have a status
(waiting for a teacher, approved, cancelled) that Canvas has nowhere to keep,
so they live in one small Firestore database in the same Google Cloud project
as Insights: no server to run, backed up by Google, and free at a school's
volume.

Two interchangeable stores:

* ``FirestoreStore`` talks to Firestore's REST API with the Cloud Run
  service account (no client library needed).
* ``MemoryStore`` keeps everything in this process. For tests and local
  demos only: it's lost on restart.

Both offer the same few calls: create, get, update (read-modify-write, safe
against two people changing a document at once), delete and simple queries.
"""

from __future__ import annotations

import copy
import threading
import time
import uuid
from typing import Callable
from urllib.parse import quote

from .google import GoogleAuth


class StoreError(RuntimeError):
    pass


class Conflict(StoreError):
    """Someone else changed the document first; try again."""


def new_id() -> str:
    return uuid.uuid4().hex[:20]


class MemoryStore:
    def __init__(self):
        self._data: dict[str, dict[str, dict]] = {}
        self._lock = threading.Lock()

    def create(self, collection: str, doc: dict) -> str:
        doc_id = new_id()
        with self._lock:
            self._data.setdefault(collection, {})[doc_id] = copy.deepcopy(doc)
        return doc_id

    def get(self, collection: str, doc_id: str) -> dict | None:
        with self._lock:
            doc = self._data.get(collection, {}).get(doc_id)
            return {**copy.deepcopy(doc), "id": doc_id} if doc is not None else None

    def update(self, collection: str, doc_id: str, change: Callable[[dict], dict | None]) -> dict:
        with self._lock:
            doc = self._data.get(collection, {}).get(doc_id)
            if doc is None:
                raise StoreError("not found")
            working = copy.deepcopy(doc)
            result = change(working)
            new = result if result is not None else working
            new.pop("id", None)
            self._data[collection][doc_id] = copy.deepcopy(new)
            return {**copy.deepcopy(new), "id": doc_id}

    def put(self, collection: str, doc_id: str, doc: dict) -> None:
        with self._lock:
            self._data.setdefault(collection, {})[doc_id] = copy.deepcopy(doc)

    def delete(self, collection: str, doc_id: str) -> None:
        with self._lock:
            self._data.get(collection, {}).pop(doc_id, None)

    def all(self, collection: str) -> list[dict]:
        with self._lock:
            return [{**copy.deepcopy(d), "id": i} for i, d in self._data.get(collection, {}).items()]

    def query(self, collection: str, field: str, op: str, value) -> list[dict]:
        with self._lock:
            docs = [{**copy.deepcopy(d), "id": i} for i, d in self._data.get(collection, {}).items()]
        return [d for d in docs if _matches(d.get(field), op, value)]


def _matches(actual, op: str, value) -> bool:
    if op == "==":
        return actual == value
    if op == "in":
        return actual in value
    if op == "array-contains":
        return isinstance(actual, list) and value in actual
    if op == "array-contains-any":
        return isinstance(actual, list) and any(v in actual for v in value)
    raise StoreError(f"unsupported query {op}")


# --- Firestore -------------------------------------------------------------

FIRESTORE = "https://firestore.googleapis.com/v1"
_OPS = {"==": "EQUAL", "in": "IN", "array-contains": "ARRAY_CONTAINS", "array-contains-any": "ARRAY_CONTAINS_ANY"}


def encode(value) -> dict:
    if value is None:
        return {"nullValue": None}
    if isinstance(value, bool):
        return {"booleanValue": value}
    if isinstance(value, int):
        return {"integerValue": str(value)}
    if isinstance(value, float):
        return {"doubleValue": value}
    if isinstance(value, str):
        return {"stringValue": value}
    if isinstance(value, (list, tuple)):
        return {"arrayValue": {"values": [encode(v) for v in value]}}
    if isinstance(value, dict):
        return {"mapValue": {"fields": {str(k): encode(v) for k, v in value.items()}}}
    raise StoreError(f"can't store {type(value).__name__}")


def decode(value: dict):
    if "nullValue" in value:
        return None
    if "booleanValue" in value:
        return value["booleanValue"]
    if "integerValue" in value:
        return int(value["integerValue"])
    if "doubleValue" in value:
        return float(value["doubleValue"])
    if "stringValue" in value:
        return value["stringValue"]
    if "timestampValue" in value:
        return value["timestampValue"]
    if "arrayValue" in value:
        return [decode(v) for v in value["arrayValue"].get("values", [])]
    if "mapValue" in value:
        return {k: decode(v) for k, v in value["mapValue"].get("fields", {}).items()}
    return None


class FirestoreStore:
    RETRIES = 5

    def __init__(self, http, auth: GoogleAuth, project: str = "", database: str = "(default)"):
        self.http = http
        self.auth = auth
        self._project = project
        # A named database lets Insights live beside a project's existing
        # database (for instance one in the older Datastore mode).
        self.database = database or "(default)"

    @property
    def project(self) -> str:
        if not self._project:
            self._project = self.auth.project_id()
        return self._project

    def _base(self) -> str:
        return f"{FIRESTORE}/projects/{self.project}/databases/{quote(self.database, safe='()')}/documents"

    def _call(self, method: str, url: str, **kw):
        headers = {"Authorization": f"Bearer {self.auth.token()}"}
        resp = self.http.request(method, url, headers=headers, timeout=20, **kw)
        if resp.status_code == 404:
            return None
        if resp.status_code in (409, 412) or (resp.status_code == 400 and "FAILED_PRECONDITION" in resp.text):
            raise Conflict(resp.text[:200])
        if resp.status_code >= 400:
            raise StoreError(f"Firestore returned HTTP {resp.status_code}: {resp.text[:300]}")
        return resp.json()

    def _doc(self, raw: dict) -> dict:
        doc = {k: decode(v) for k, v in raw.get("fields", {}).items()}
        doc["id"] = raw["name"].rsplit("/", 1)[-1]
        doc["_update_time"] = raw.get("updateTime")
        return doc

    def create(self, collection: str, doc: dict) -> str:
        doc_id = new_id()
        self._call("POST", f"{self._base()}/{quote(collection)}?documentId={doc_id}",
                   json={"fields": {k: encode(v) for k, v in doc.items()}})
        return doc_id

    def put(self, collection: str, doc_id: str, doc: dict) -> None:
        self._call("PATCH", f"{self._base()}/{quote(collection)}/{quote(doc_id)}",
                   json={"fields": {k: encode(v) for k, v in doc.items()}})

    def _get_stamped(self, collection: str, doc_id: str) -> dict | None:
        raw = self._call("GET", f"{self._base()}/{quote(collection)}/{quote(doc_id)}")
        return self._doc(raw) if raw else None

    def get(self, collection: str, doc_id: str) -> dict | None:
        doc = self._get_stamped(collection, doc_id)
        if doc:
            doc.pop("_update_time", None)
        return doc

    def update(self, collection: str, doc_id: str, change: Callable[[dict], dict | None]) -> dict:
        for attempt in range(self.RETRIES):
            current = self._get_stamped(collection, doc_id)
            if current is None:
                raise StoreError("not found")
            stamp = current.pop("_update_time")
            current.pop("id")
            result = change(current)
            new = result if result is not None else current
            new.pop("id", None)
            url = (f"{self._base()}/{quote(collection)}/{quote(doc_id)}"
                   f"?currentDocument.updateTime={quote(stamp)}")
            try:
                self._call("PATCH", url, json={"fields": {k: encode(v) for k, v in new.items()}})
                return {**new, "id": doc_id}
            except Conflict:
                time.sleep(0.05 * (attempt + 1))
        raise Conflict("too many people changing this at once")

    def delete(self, collection: str, doc_id: str) -> None:
        self._call("DELETE", f"{self._base()}/{quote(collection)}/{quote(doc_id)}")

    def all(self, collection: str) -> list[dict]:
        docs, token = [], ""
        while True:
            url = f"{self._base()}/{quote(collection)}?pageSize=300" + (f"&pageToken={quote(token)}" if token else "")
            page = self._call("GET", url) or {}
            for raw in page.get("documents", []):
                d = self._doc(raw)
                d.pop("_update_time", None)
                docs.append(d)
            token = page.get("nextPageToken", "")
            if not token:
                return docs

    def query(self, collection: str, field: str, op: str, value) -> list[dict]:
        body = {
            "structuredQuery": {
                "from": [{"collectionId": collection}],
                "where": {"fieldFilter": {"field": {"fieldPath": field}, "op": _OPS[op], "value": encode(value)}},
            }
        }
        rows = self._call("POST", f"{self._base()}:runQuery", json=body) or []
        docs = [self._doc(r["document"]) for r in rows if "document" in r]
        for d in docs:
            d.pop("_update_time", None)
        return docs


def make_store(settings, http):
    if settings.requests_store == "memory":
        return MemoryStore()
    if settings.requests_store == "firestore":
        return FirestoreStore(http, GoogleAuth(http), settings.gcp_project, settings.firestore_database)
    raise StoreError(f"Unknown REQUESTS_STORE {settings.requests_store!r}")
