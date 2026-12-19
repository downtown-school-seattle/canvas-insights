"""Documents linked from Canvas, for Scope & sequence.

Teachers build courses in Canvas, but much of a course lives in Google Drive
(Docs, Slides, Sheets, folders, Forms) and is only linked from Canvas: as a
module item, inside assignment instructions or a page, or in the syllabus.
When Insights reads a course's summatives, it also collects those links, so
a teacher writing a unit can find and attach the documents that go with it.

Only links are kept: the address, the words of the link, and where it sits in
Canvas (module, assignment, page or syllabus). Never a document's contents.

Where Drive titles are turned on (GOOGLE_DRIVE_TITLES, see docs/SETUP.md),
Insights also reads each document's details in Drive (its title, type, when
it changed, who can open it, and what's in a linked folder) as the person
who's looking, so it never shows a title they couldn't see in Drive
themselves.
"""

from __future__ import annotations

import re
from html.parser import HTMLParser
from urllib.parse import parse_qs, urlparse

from .canvas import CanvasAuthError, CanvasClient, CanvasError

MAX_DOCS = 250       # per Canvas course
MAX_PLACES = 6       # where in Canvas one document is linked, kept per document
MAX_TEXT = 200

GOOGLE_HOSTS = ("docs.google.com", "drive.google.com", "sites.google.com", "jamboard.google.com")
KINDS = {
    "document": "doc", "spreadsheets": "sheet", "presentation": "slides", "forms": "form",
    "drawings": "drawing",
}
KIND_NAMES = {"doc": "Doc", "sheet": "Sheet", "slides": "Slides", "form": "Form", "drawing": "Drawing",
              "folder": "Folder", "file": "File", "pdf": "PDF", "video": "Video", "image": "Image",
              "site": "Site", "link": "Link"}
MIME_KINDS = {
    "application/vnd.google-apps.document": "doc",
    "application/vnd.google-apps.spreadsheet": "sheet",
    "application/vnd.google-apps.presentation": "slides",
    "application/vnd.google-apps.form": "form",
    "application/vnd.google-apps.drawing": "drawing",
    "application/vnd.google-apps.folder": "folder",
    "application/vnd.google-apps.site": "site",
    "application/pdf": "pdf",
}
FILE_ID = re.compile(r"^[A-Za-z0-9_-]{10,}$")


def kind_of_mime(mime: str) -> str:
    if mime in MIME_KINDS:
        return MIME_KINDS[mime]
    if (mime or "").startswith("video/"):
        return "video"
    if (mime or "").startswith("image/"):
        return "image"
    return "file"


def parse_google(url: str) -> dict | None:
    """What a Google link points at: {"key", "file_id", "kind", "url"}, or
    None for anything that isn't a Google Drive, Docs or Sites link.

    The key is "g:<file id>" when the link names a Drive file, so the same
    document linked as /edit, /view or /preview is one document. A published
    form (/forms/d/e/...) or a Site has no file id; its key is its address."""
    url = (url or "").strip()
    try:
        p = urlparse(url)
    except ValueError:
        return None
    host = (p.hostname or "").lower()
    if p.scheme not in ("http", "https") or host not in GOOGLE_HOSTS:
        return None
    parts = [x for x in p.path.split("/") if x]
    file_id, kind = "", "link"
    if host == "sites.google.com":
        kind = "site"
    elif host == "docs.google.com":
        if parts and parts[0] == "a" and len(parts) > 2:  # /a/school.org/document/d/ID
            parts = parts[2:]
        if parts and parts[0] in KINDS:
            kind = KINDS[parts[0]]
            if len(parts) > 2 and parts[1] == "d" and parts[2] != "e":
                file_id = parts[2]
        elif parts and parts[0] in ("file", "open"):
            kind = "file"
    elif host == "drive.google.com":
        if "folders" in parts:
            i = parts.index("folders")
            file_id, kind = (parts[i + 1] if len(parts) > i + 1 else ""), "folder"
        elif len(parts) > 2 and parts[0] == "file" and parts[1] == "d":
            file_id, kind = parts[2], "file"
        else:
            q = parse_qs(p.query)
            file_id = (q.get("id") or [""])[0]
            kind = "file" if file_id else "link"
    if file_id and not FILE_ID.match(file_id):
        file_id = ""
    clean = f"{p.scheme}://{host}{p.path}"
    if host == "drive.google.com" and not file_id:
        clean = url[:500]
    key = f"g:{file_id}" if file_id else "u:" + clean.lower().rstrip("/")[:300]
    return {"key": key, "file_id": file_id, "kind": kind, "url": url[:500]}


class _Links(HTMLParser):
    """Every link (a href) and embed (iframe src) in a piece of Canvas HTML,
    with the link's words."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.found: list[tuple[str, str]] = []
        self._open: list[list] = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "a" and a.get("href"):
            self._open.append([a["href"], ""])
        elif tag == "iframe" and a.get("src"):
            self.found.append((a["src"], a.get("title") or ""))

    def handle_data(self, data):
        for o in self._open:
            o[1] += data

    def handle_endtag(self, tag):
        if tag == "a" and self._open:
            href, text = self._open.pop()
            self.found.append((href, text))

    def close(self):
        super().close()
        self.found.extend((h, t) for h, t in self._open)
        self._open = []


BARE = re.compile(r"https://(?:docs|drive|sites)\.google\.com/[^\s\"'<>)]+", re.I)


def links_in(html: str) -> list[tuple[str, str]]:
    """(address, words) for each Google link in Canvas HTML, in order."""
    if not html:
        return []
    parser = _Links()
    try:
        parser.feed(html)
        parser.close()
    except Exception:  # noqa: BLE001 - odd HTML; fall back to bare addresses
        parser.found = []
    found = [(h, " ".join((t or "").split())) for h, t in parser.found]
    seen = {h for h, _ in found}
    found += [(m.group(0), "") for m in BARE.finditer(html) if m.group(0) not in seen]
    return [(h, t) for h, t in found if parse_google(h)]


class _Collector:
    def __init__(self):
        self.docs: dict[str, dict] = {}

    def add(self, url: str, text: str, where: str, name: str, module_id=None, module: str = ""):
        g = parse_google(url)
        if not g or (g["key"] not in self.docs and len(self.docs) >= MAX_DOCS):
            return
        d = self.docs.setdefault(g["key"], {**g, "text": "", "places": [], "module_ids": []})
        text = (text or "").strip()
        if text and not text.lower().startswith("http") and not d["text"]:
            d["text"] = text[:MAX_TEXT]
        place = {"where": where, "name": (name or "")[:MAX_TEXT], "module": (module or "")[:MAX_TEXT]}
        if place not in d["places"] and len(d["places"]) < MAX_PLACES:
            d["places"].append(place)
        if module_id and module_id not in d["module_ids"]:
            d["module_ids"].append(module_id)

    def result(self) -> list[dict]:
        return list(self.docs.values())


def collect(client: CanvasClient, canvas_id: int, assignments: list[dict]) -> tuple[list[dict], list[str]]:
    """The Google links in one Canvas course, as the signed-in person.

    Reads its modules (link items, and which module each assignment and page
    is in), the assignments' instructions (already read for the summatives),
    its pages and its syllabus. Returns the documents and the parts Canvas
    wouldn't show (say, pages when the developer key doesn't allow them)."""
    out = _Collector()
    skipped: list[str] = []
    module_of_assignment: dict[int, tuple[int, str]] = {}
    module_of_page: dict[str, tuple[int, str]] = {}

    def part(name, fn):
        try:
            fn()
        except CanvasAuthError:
            raise
        except CanvasError:
            skipped.append(name)

    def modules():
        for m in client.get_all(f"/courses/{canvas_id}/modules", {"include[]": ["items"]}):
            items = m.get("items")
            if items is None:
                items = client.get_all(f"/courses/{canvas_id}/modules/{m['id']}/items")
            mname = (m.get("name") or "").strip()
            for it in items or []:
                kind = it.get("type")
                if kind == "ExternalUrl":
                    out.add(it.get("external_url") or "", it.get("title") or "", "module", mname, m["id"], mname)
                elif kind == "Assignment" and it.get("content_id"):
                    module_of_assignment[it["content_id"]] = (m["id"], mname)
                elif kind == "Page" and it.get("page_url"):
                    module_of_page[it["page_url"]] = (m["id"], mname)

    part("modules", modules)
    for a in assignments:
        if not a.get("published", True):
            continue
        mid, mname = module_of_assignment.get(a.get("id"), (None, ""))
        for url, text in links_in(a.get("description") or ""):
            out.add(url, text, "assignment", a.get("name") or "", mid, mname)

    def pages():
        for pg in client.get_all(f"/courses/{canvas_id}/pages", {"include[]": ["body"], "published": "true"}):
            mid, mname = module_of_page.get(pg.get("url") or "", (None, ""))
            for url, text in links_in(pg.get("body") or ""):
                out.add(url, text, "page", pg.get("title") or "", mid, mname)

    def syllabus():
        c = client.get(f"/courses/{canvas_id}", {"include[]": ["syllabus_body"]})
        for url, text in links_in((c or {}).get("syllabus_body") or ""):
            out.add(url, text, "syllabus", "Syllabus")

    part("pages", pages)
    part("syllabus", syllabus)
    return out.result(), skipped


# --- Drive details ---------------------------------------------------------------


def access_of(file: dict) -> str:
    """Who can open a Drive file, from what Drive shows the person looking:
    "anyone" (anyone with the link), "domain:<domain>", "people" (only those
    it's shared with), or "" when Drive doesn't say."""
    perms = file.get("permissions")
    if perms is None:
        return ""
    if any(p.get("type") == "anyone" for p in perms):
        return "anyone"
    domains = [p.get("domain") for p in perms if p.get("type") == "domain" and p.get("domain")]
    if domains:
        return "domain:" + domains[0]
    return "people"


def details(raw: dict) -> dict:
    return {
        "name": (raw.get("name") or "")[:MAX_TEXT],
        "kind": kind_of_mime(raw.get("mimeType") or ""),
        "modified": raw.get("modifiedTime") or "",
        "owner": ((raw.get("owners") or [{}])[0].get("displayName") or "")[:MAX_TEXT],
        "access": access_of(raw),
        "url": raw.get("webViewLink") or "",
    }
