"""Where Docket keeps its data: a Firestore database of its own (DOCKET_DATABASE),
apart from the one Insights keeps student records in.

Only docket.py and integrations.py talk to the store. Queries use equality
filters only (no indexes to manage); sorting happens in Python, which is
plenty at school scale. The demo and tests use MemoryStore, which forgets
everything on restart.

FirestoreStore uses the same REST connection as Insights' own store
(insights/store.py), so Docket adds no Python packages.
"""

from __future__ import annotations

import copy
import secrets
import threading
import time
from datetime import datetime, timezone
from typing import Iterable
from urllib.parse import quote

from insights.store import Conflict, FirestoreStore as Rest, StoreError

Filter = tuple[str, str, object]  # (field, "==" | "in" | "array_contains", value)


def new_id() -> str:
    return secrets.token_urlsafe(12).replace("-", "x").replace("_", "y")


def _matches(doc: dict, filters: Iterable[Filter]) -> bool:
    for field, op, value in filters:
        have = doc.get(field)
        if op == "==" and value is None and (field not in doc or have is not None):
            return False  # as in Firestore: a null field, not a missing one
        if op == "==" and have != value:
            return False
        if op == "in" and have not in value:
            return False
        if op == "array_contains" and value not in (have or []):
            return False
    return True


class MemoryStore:
    def __init__(self):
        self._data: dict[str, dict[str, dict]] = {}
        self._lock = threading.RLock()

    def get(self, collection: str, doc_id: str) -> dict | None:
        with self._lock:
            doc = self._data.get(collection, {}).get(doc_id)
            return {**copy.deepcopy(doc), "id": doc_id} if doc is not None else None

    def find(self, collection: str, *filters: Filter) -> list[dict]:
        with self._lock:
            return [{**copy.deepcopy(d), "id": i} for i, d in self._data.get(collection, {}).items()
                    if _matches(d, filters)]

    def add(self, collection: str, doc: dict) -> str:
        doc_id = new_id()
        self.set(collection, doc_id, doc)
        return doc_id

    def set(self, collection: str, doc_id: str, doc: dict) -> None:
        with self._lock:
            clean = {k: v for k, v in doc.items() if k != "id"}
            self._data.setdefault(collection, {})[doc_id] = copy.deepcopy(clean)

    def update(self, collection: str, doc_id: str, fields: dict) -> None:
        with self._lock:
            doc = self._data.get(collection, {}).get(doc_id)
            if doc is None:
                raise KeyError(f"{collection}/{doc_id} not found")
            doc.update(copy.deepcopy({k: v for k, v in fields.items() if k != "id"}))

    def delete(self, collection: str, doc_id: str) -> None:
        with self._lock:
            self._data.get(collection, {}).pop(doc_id, None)

    def increment(self, collection: str, doc_id: str, field: str) -> int:
        """Add one to a counter field and return the new value, safely under concurrency."""
        with self._lock:
            doc = self._data[collection][doc_id]
            doc[field] = int(doc.get(field) or 0) + 1
            return doc[field]


# --- Firestore ---------------------------------------------------------------------------

_OPS = {"==": "EQUAL", "in": "IN", "array_contains": "ARRAY_CONTAINS"}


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
    if isinstance(value, datetime):
        when = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
        return {"timestampValue": when.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")}
    if isinstance(value, (list, tuple, set, frozenset)):
        return {"arrayValue": {"values": [encode(v) for v in value]}}
    if isinstance(value, dict):
        return {"mapValue": {"fields": {str(k): encode(v) for k, v in value.items()}}}
    raise StoreError(f"can't store {type(value).__name__}")


def decode(value: dict):
    kind, v = next(iter(value.items()), ("nullValue", None))
    if kind == "nullValue":
        return None
    if kind == "integerValue":
        return int(v)
    if kind == "doubleValue":
        return float(v)
    if kind == "timestampValue":
        return datetime.fromisoformat(v)
    if kind == "arrayValue":
        return [decode(x) for x in v.get("values", [])]
    if kind == "mapValue":
        return {k: decode(x) for k, x in v.get("fields", {}).items()}
    return v  # booleanValue, stringValue


def _fields(doc: dict) -> dict:
    return {k: encode(v) for k, v in doc.items() if k != "id"}


class FirestoreStore:
    RETRIES = 6

    def __init__(self, http, auth, project: str, database: str):
        self._rest = Rest(http, auth, project, database)

    def _url(self, collection: str, doc_id: str) -> str:
        return f"{self._rest._base()}/{quote(collection, safe='')}/{quote(doc_id, safe='')}"

    @staticmethod
    def _doc(raw: dict) -> dict:
        return {**{k: decode(v) for k, v in raw.get("fields", {}).items()},
                "id": raw["name"].rsplit("/", 1)[-1]}

    def get(self, collection: str, doc_id: str) -> dict | None:
        raw = self._rest._call("GET", self._url(collection, doc_id))
        return self._doc(raw) if raw else None

    def find(self, collection: str, *filters: Filter) -> list[dict]:
        if any(op == "in" and not value for _, op, value in filters):
            return []
        query: dict = {"from": [{"collectionId": collection}]}
        # Firestore can't compare with null in a field filter: "equals None" is its own unary filter, IS_NULL
        # (as Google's own client libraries send it). Sent as EQUAL null, a query found nothing.
        parts = [{"unaryFilter": {"field": {"fieldPath": f}, "op": "IS_NULL"}} if op == "==" and v is None
                 else {"fieldFilter": {"field": {"fieldPath": f}, "op": _OPS[op], "value": encode(v)}} for f, op, v in filters]
        if len(parts) == 1:
            query["where"] = parts[0]
        elif parts:
            query["where"] = {"compositeFilter": {"op": "AND", "filters": parts}}
        rows = self._rest._call("POST", f"{self._rest._base()}:runQuery", json={"structuredQuery": query})
        if rows is None:
            raise StoreError("Docket's database wasn't found (DOCKET_DATABASE)")
        return [self._doc(r["document"]) for r in rows if "document" in r]

    def add(self, collection: str, doc: dict) -> str:
        doc_id = new_id()
        self.set(collection, doc_id, doc)
        return doc_id

    def set(self, collection: str, doc_id: str, doc: dict) -> None:
        if self._rest._call("PATCH", self._url(collection, doc_id), json={"fields": _fields(doc)}) is None:
            raise StoreError("Docket's database wasn't found (DOCKET_DATABASE)")

    def update(self, collection: str, doc_id: str, fields: dict) -> None:
        """Replace just these fields of a document that exists."""
        names = [k for k in fields if k != "id"]
        if not names:
            return
        # exists=true: a document deleted meanwhile isn't brought back half-empty.
        params = [("updateMask.fieldPaths", n) for n in names] + [("currentDocument.exists", "true")]
        if self._rest._call("PATCH", self._url(collection, doc_id), params=params, json={"fields": _fields(fields)}) is None:
            raise KeyError(f"{collection}/{doc_id} not found")

    def delete(self, collection: str, doc_id: str) -> None:
        self._rest._call("DELETE", self._url(collection, doc_id))

    def increment(self, collection: str, doc_id: str, field: str) -> int:
        """Add one to a counter, trying again if someone else changed the document in between."""
        for attempt in range(self.RETRIES):
            raw = self._rest._call("GET", self._url(collection, doc_id))
            if not raw:
                raise KeyError(f"{collection}/{doc_id} not found")
            value = int(self._doc(raw).get(field) or 0) + 1
            try:
                self._rest._call("PATCH", self._url(collection, doc_id),
                                 params=[("updateMask.fieldPaths", field), ("currentDocument.updateTime", raw["updateTime"])],
                                 json={"fields": {field: encode(value)}})
                return value
            except Conflict:
                time.sleep(0.05 * (attempt + 1))
        raise Conflict("too many people changing this at once")
