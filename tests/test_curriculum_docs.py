"""Scope & sequence: Google documents linked from Canvas, Drive titles, and
the data behind the timeline and connections views."""

from insights import curriculum, curriculum_docs
from insights.curriculum_docs import links_in, parse_google

from .test_curriculum import cmap_app, student, teacher, unit  # noqa: F401

DOC = "https://docs.google.com/document/d/1AbCdEfGhIjKlMnOp/edit?usp=sharing"
SLIDES = "https://docs.google.com/presentation/d/1SlidesSlidesSlides/edit"
FOLDER = "https://drive.google.com/drive/folders/1FolderFolderFolder"


def test_google_links_are_recognized():
    d = parse_google(DOC)
    assert d["key"] == "g:1AbCdEfGhIjKlMnOp" and d["kind"] == "doc" and d["file_id"] == "1AbCdEfGhIjKlMnOp"
    assert parse_google("https://docs.google.com/document/d/1AbCdEfGhIjKlMnOp/preview")["key"] == d["key"]
    assert parse_google("https://docs.google.com/a/school.org/spreadsheets/d/1SheetSheetSheet/edit")["kind"] == "sheet"
    assert parse_google(FOLDER)["kind"] == "folder"
    assert parse_google("https://drive.google.com/open?id=1OpenOpenOpen")["key"] == "g:1OpenOpenOpen"
    assert parse_google("https://drive.google.com/file/d/1PdfPdfPdfPdf/view")["kind"] == "file"
    form = parse_google("https://docs.google.com/forms/d/e/1FAIpQLSePublished/viewform")
    assert form["kind"] == "form" and form["file_id"] == ""  # a published form has no Drive id
    assert parse_google("https://sites.google.com/school.org/chem")["kind"] == "site"
    assert parse_google("https://example.com/document/d/1AbCdEfGhIjKlMnOp") is None
    assert parse_google("javascript:alert(1)") is None


def test_links_come_out_of_canvas_html():
    html = (f'<p>Read <a href="{DOC}">Unit 1 reading</a> and <a href="https://example.com">this</a>.</p>'
            f'<iframe src="{SLIDES.replace("/edit", "/embed")}" title="Lecture slides"></iframe>'
            f'<p>Folder: {FOLDER}</p>')
    found = links_in(html)
    assert [t for _, t in found] == ["Unit 1 reading", "Lecture slides", ""]
    assert links_in("") == [] and links_in("<a href='x'>broken") == []


def _course_with_links(teacher, fake):
    data = teacher.get("/api/curriculum").get_json()
    alg = next(c for c in data["courses"] if c["key"] == "MATH-ALG1")
    cid = alg["canvas_ids"][0]
    course = fake.courses[cid]
    first = course["assignments"][0]
    first["description"] = f'<p>Instructions: <a href="{DOC}">Lab handout</a></p>'
    course["modules"] = [{"id": 12, "name": "Unit 1: Linear equations", "position": 1, "items": [
        {"type": "ExternalUrl", "title": "Unit 1 slides", "external_url": SLIDES},
        {"type": "Assignment", "content_id": first["id"], "title": first["name"]},
        {"type": "Page", "title": "Notes", "page_url": "notes"}]}]
    course["pages"] = [{"url": "notes", "title": "Notes", "body": f'<a href="{FOLDER}">Unit 1 folder</a>'}]
    course["course"] = {**course["course"], "syllabus_body": f'<a href="{DOC}">Lab handout</a> again'}
    assert teacher.post("/api/curriculum/refresh", {}).status_code == 200
    return alg, cid


def test_documents_linked_in_canvas_are_collected(teacher, student, fake):
    _, cid = _course_with_links(teacher, fake)
    out = teacher.get("/api/curriculum/courses/MATH-ALG1/documents").get_json()
    docs = {d["key"]: d for d in out["documents"]}
    assert set(docs) == {"g:1AbCdEfGhIjKlMnOp", "g:1SlidesSlidesSlides", "g:1FolderFolderFolder"}
    handout = docs["g:1AbCdEfGhIjKlMnOp"]
    assert handout["title"] == "Lab handout" and handout["kind"] == "doc"
    assert [p["where"] for p in handout["places"]] == ["assignment", "syllabus"]
    assert handout["places"][0]["module"] == "Unit 1: Linear equations"
    assert handout["module_ids"] == [f"{cid}:12"]  # so units started from that module bring it along
    assert docs["g:1FolderFolderFolder"]["module_ids"] == [f"{cid}:12"]  # a page in the module
    assert docs["g:1SlidesSlidesSlides"]["title"] == "Unit 1 slides"
    assert out["drive"] is False and out["skipped"] == []
    # Only links are kept, never anything about students.
    stored = teacher.flow.client.application.extensions["request_store"].get(curriculum.EVIDENCE, str(cid))
    assert set(stored["documents"][0]) == {"key", "file_id", "kind", "url", "text", "places", "module_ids"}
    # The overview carries only a count.
    alg = next(c for c in teacher.get("/api/curriculum").get_json()["courses"] if c["key"] == "MATH-ALG1")
    assert alg["doc_count"] == 3 and "documents" not in alg
    assert student.get("/api/curriculum/courses/MATH-ALG1/documents").status_code in (401, 403)


def test_a_key_without_the_pages_scope_doesnt_sign_anyone_out(teacher, fake):
    _course_with_links(teacher, fake)
    fake.unscoped_path = "/pages"
    assert teacher.post("/api/curriculum/refresh", {}).status_code == 200
    out = teacher.get("/api/curriculum/courses/MATH-ALG1/documents").get_json()
    assert out["skipped"] == ["pages"]
    assert "g:1FolderFolderFolder" not in {d["key"] for d in out["documents"]}
    assert teacher.get("/api/curriculum").status_code == 200  # still signed in


def test_units_keep_their_documents_and_shared_ones_connect_courses(teacher):
    teacher.get("/api/curriculum")
    docs = [{"url": DOC, "title": "Lab handout", "kind": "doc"},
            {"url": DOC.replace("/edit?usp=sharing", "/view"), "title": "Same doc again"},
            {"url": "https://www.desmos.com/calculator", "title": "Desmos"}]
    resp = teacher.post("/api/curriculum/courses/MATH-ALG1", {"units": [unit(documents=docs)], "status": "ready"})
    assert resp.status_code == 200, resp.data
    saved = resp.get_json()["page"]["units"][0]["documents"]
    assert [d["title"] for d in saved] == ["Lab handout", "Desmos"]  # one per document
    assert saved[1] == {"key": "u:https://www.desmos.com/calculator", "url": "https://www.desmos.com/calculator",
                        "title": "Desmos", "kind": "link"}
    bad = teacher.post("/api/curriculum/courses/MATH-ALG1", {"units": [unit(documents=[{"url": "javascript:x"}])]})
    assert bad.status_code == 400
    teacher.post("/api/curriculum/courses/SCI-CHEM", {"units": [unit(documents=docs[:1])], "status": "ready"})
    shared = teacher.get("/api/curriculum").get_json()["shared_docs"]
    assert shared == [{"key": "g:1AbCdEfGhIjKlMnOp", "url": DOC, "kind": "doc", "title": "Lab handout",
                       "keys": ["MATH-ALG1", "SCI-CHEM"]}]


def test_draft_attachments_dont_connect_courses_yet(teacher):
    teacher.get("/api/curriculum")
    docs = [{"url": DOC, "title": "Lab handout"}]
    teacher.post("/api/curriculum/courses/MATH-ALG1", {"units": [unit(documents=docs)], "status": "ready"})
    teacher.post("/api/curriculum/courses/SCI-CHEM", {"units": [unit(documents=docs)], "status": "draft"})
    assert teacher.get("/api/curriculum").get_json()["shared_docs"] == []


class FakeDrive:
    enabled = True

    def __init__(self):
        self.asked = []
        self.files = {
            "1AbCdEfGhIjKlMnOp": {"id": "1AbCdEfGhIjKlMnOp", "name": "Alg 1 Lab Handout (2026)",
                                  "mimeType": "application/vnd.google-apps.document", "modifiedTime": "2026-11-02T10:00:00Z",
                                  "webViewLink": DOC, "owners": [{"displayName": "Taylor Teacher"}],
                                  "permissions": [{"type": "domain", "domain": "school.test", "role": "reader"}]},
            "1FolderFolderFolder": {"id": "1FolderFolderFolder", "name": "Unit 1", "mimeType": "application/vnd.google-apps.folder",
                                    "webViewLink": FOLDER, "permissions": [{"type": "user", "role": "owner"}]},
        }

    def file(self, subject, fid):
        self.asked.append((subject, fid))
        return self.files.get(fid)

    def folder(self, subject, fid, limit=50):
        return [{"id": "1InsideInsideInside", "name": "Unit plan", "mimeType": "application/vnd.google-apps.document",
                 "webViewLink": "https://docs.google.com/document/d/1InsideInsideInside/edit"}]


def test_drive_titles_as_the_person_looking(teacher, fake, cmap_app):
    _course_with_links(teacher, fake)
    drive = cmap_app.extensions["drive"] = FakeDrive()
    out = teacher.get("/api/curriculum/courses/MATH-ALG1/documents").get_json()
    docs = {d["key"]: d for d in out["documents"]}
    handout = docs["g:1AbCdEfGhIjKlMnOp"]
    assert handout["title"] == "Alg 1 Lab Handout (2026)" and handout["link_text"] == "Lab handout"
    assert handout["access"] == "domain:school.test" and handout["owner"] == "Taylor Teacher" and handout["open"]
    folder = docs["g:1FolderFolderFolder"]
    assert folder["access"] == "people" and folder["children"][0]["title"] == "Unit plan"
    slides = docs["g:1SlidesSlidesSlides"]
    assert slides["open"] is False and slides["title"] == "Unit 1 slides"  # Drive won't show it to this teacher
    assert {s for s, _ in drive.asked} == {"taylor@school.test"}
    # Kept for a day, per person: the next look doesn't ask Drive again.
    asked = len(drive.asked)
    teacher.get("/api/curriculum/courses/MATH-ALG1/documents")
    assert len(drive.asked) == asked
    assert out["drive"] is True


def test_drive_problems_fall_back_to_canvas_words(teacher, fake, cmap_app):
    from insights.google import GoogleError

    _course_with_links(teacher, fake)

    class Broken(FakeDrive):
        def file(self, subject, fid):
            raise GoogleError("delegation missing")

    cmap_app.extensions["drive"] = Broken()
    out = teacher.get("/api/curriculum/courses/MATH-ALG1/documents").get_json()
    assert "didn't answer" in out["problem"]
    assert {d["title"] for d in out["documents"]} == {"Lab handout", "Unit 1 slides", "Unit 1 folder"}


def test_access_from_drive_permissions():
    assert curriculum_docs.access_of({"permissions": [{"type": "anyone"}]}) == "anyone"
    assert curriculum_docs.access_of({"permissions": [{"type": "user"}]}) == "people"
    assert curriculum_docs.access_of({}) == ""


def test_overview_has_what_the_timeline_and_graph_need(teacher):
    data = teacher.get("/api/curriculum").get_json()
    assert data["year_start"] == data["year"][:4] + "-07-01"
    assert isinstance(data["prereqs"], dict) and data["drive_titles"] is False


def test_prerequisites_follow_the_course_guide_rules():
    courses = [{"key": k, "code": k, "name": k, "department": "Math"} for k in ("M100", "M200", "M300", "M301")]
    courses.append({"key": "S100", "code": "S100", "name": "Bio", "department": "Science"})
    assert curriculum.prerequisites(courses) == {"M200": ["M100"], "M300": ["M200"], "M301": ["M200"]}
    assert curriculum.prerequisites(courses, {"M301": ["M300"]})["M301"] == ["M300"]


def test_setup_check_reports_drive_titles(cmap_app):
    class Auth:
        def delegated_token(self, subject, scope):
            assert scope.endswith("drive.metadata.readonly")
            return "t"

    drive = FakeDrive()
    drive.auth = Auth()
    cmap_app.extensions["drive"] = drive
    from insights import setup_check

    with cmap_app.test_request_context():
        from flask import session

        session["user"] = {"email": "head@school.test"}
        line = setup_check._drive_line()
    assert line["status"] == "ok" and "head@school.test" in line["detail"]
