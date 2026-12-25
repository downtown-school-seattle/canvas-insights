"""What's expected: the card on an assignment, the school's instruction words,
the teacher's second look, and students' private questions. Off by default."""

from insights import expected, settings_store

from .fake_canvas import COURSE_ID, TEACHER_ID
from .test_desk import desk_app  # noqa: F401
from .test_disclosures import DRAFT, GRAY, student_at, teacher_at

API = f"/api/expected/{COURSE_ID}/{DRAFT}"


def switch(app, **overrides):
    store = app.extensions["request_store"]
    doc = store.get(settings_store.COLLECTION, settings_store.DOC) or {}
    store.put(settings_store.COLLECTION, settings_store.DOC, {**doc, "overrides": {**(doc.get("overrides") or {}), **overrides}})
    with app.app_context():
        settings_store._cache().update(at=0.0, doc=None)


def describe(fake, text):
    a = next(x for x in fake.courses[COURSE_ID]["assignments"] if x["id"] == DRAFT)
    a["description"] = text


def test_off_by_default_for_teachers_and_students(desk_app, fake):  # noqa: F811
    t = teacher_at(desk_app, fake, DRAFT)
    assert t.get(API + "?edit=1").get_json() == {"show": False}
    assert t.post(API, {"minutes": 30}).status_code == 404
    s = student_at(desk_app, fake, GRAY, DRAFT)
    assert s.get(API).get_json() == {"show": False}
    assert s.post(API + "/ask", {"kind": "enough"}).status_code == 404
    # The assignment's page shows nothing extra either.
    page = t.get(f"/ai-disclosure/{COURSE_ID}/{DRAFT}?edit=1").get_data(as_text=True)
    assert 'id="wx"' in page and 'data-on=""' in page


def test_a_teacher_fills_in_the_card_before_students_see_it(desk_app, fake):  # noqa: F811
    switch(desk_app, expected_teachers=True)
    describe(fake, "<p>Read chapters 1&ndash;3. <strong>Annotate</strong> everything you notice about the setting.</p>")
    t = teacher_at(desk_app, fake, DRAFT)
    d = t.get(API + "?edit=1").get_json()
    assert d["show"] and d["role"] == "teacher" and not d["students_on"]
    assert [w["word"] for w in d["words"]] == ["Annotate"]
    assert d["second_looks"][0]["word"] == "everything" and "Annotate everything you notice" in d["second_looks"][0]["sentence"]
    out = t.post(API, {"minutes": 30, "stop_after": 45, "enough": "1–2 notes a page", "done": "Short notes", "skip": "Title pages",
                       "example": "https://example.org/sample"}).get_json()
    assert out["card"]["minutes"] == 30 and out["card"]["by"] == "Taylor Teacher"
    assert t.post(API, {"minutes": 30, "stop_after": 20}).status_code == 400   # stop after must be longer
    # Answering the second look puts what they meant on the card, and the look goes away.
    t.post(API + "/word", {"word": "everything", "meaning": "whatever stands out to you"})
    d = t.get(API + "?edit=1").get_json()
    assert d["card"]["notes"] == {"everything": "whatever stands out to you"} and d["second_looks"] == []
    # Students still see nothing: their half is off.
    assert student_at(desk_app, fake, GRAY, DRAFT).get(API).get_json() == {"show": False}


def test_students_see_the_card_and_the_words(desk_app, fake):  # noqa: F811
    switch(desk_app, expected_teachers=True, expected_students=True)
    describe(fake, "<p>Write a brief response and proofread it.</p>")
    t = teacher_at(desk_app, fake, DRAFT)
    t.post(API, {"minutes": 20, "enough": "3–5 sentences"})
    s = student_at(desk_app, fake, GRAY, DRAFT)
    d = s.get(API).get_json()
    assert d["role"] == "student" and d["card"]["minutes"] == 20
    assert [w["word"] for w in d["words"]] == ["Brief response", "Proofread"]
    assert "second_looks" not in d and "support_count" not in d     # the teacher's own notes stay theirs


def test_a_course_can_change_a_words_meaning(desk_app, fake):  # noqa: F811
    switch(desk_app, expected_teachers=True, expected_students=True)
    describe(fake, "<p>Annotating the article is due Friday.</p>")
    t = teacher_at(desk_app, fake, DRAFT)
    out = t.post(API + "/meaning", {"word": "Annotate", "meaning": "Highlight the main claim and write one question."}).get_json()
    assert out["words"][0]["course"] is True
    d = student_at(desk_app, fake, GRAY, DRAFT).get(API).get_json()
    assert d["words"][0]["meaning"] == "Highlight the main claim and write one question."
    t.post(API + "/meaning", {"word": "Annotate", "meaning": ""})   # back to the school's
    assert student_at(desk_app, fake, GRAY, DRAFT).get(API).get_json()["words"][0]["meaning"].startswith("Write short notes")


def test_a_student_asks_and_the_teacher_answers_for_everyone(desk_app, fake):  # noqa: F811
    switch(desk_app, expected_teachers=True, expected_students=True)
    s = student_at(desk_app, fake, GRAY, DRAFT)
    assert s.get(API).get_json()["empty"] is True       # no card yet, but they can ask
    assert s.post(API + "/ask", {"kind": "nonsense"}).status_code == 400
    out = s.post(API + "/ask", {"kind": "enough", "note": "Does every page need a note?"}).get_json()
    assert out["to"] == "Taylor Teacher"
    # Only the course's teachers see it: on Home, then the Questions page.
    t = teacher_at(desk_app, fake, DRAFT)
    items = t.get("/api/home").get_json()["items"]
    assert any(i["area"] == "expected" and i["href"] == "/expected" for i in items)
    qs = t.get("/api/expected/questions").get_json()
    q = qs["open"][0]
    assert q["student"] == "Gray Ginkgo" and q["note"] == "Does every page need a note?"
    other = student_at(desk_app, fake, 1008, DRAFT, name="Indigo Ivy")
    assert other.post(f"/api/expected/questions/{q['id']}/answer", {"answer": "x"}).status_code == 401
    out = t.post(f"/api/expected/questions/{q['id']}/answer", {"answer": "No, 1–2 where something stands out.", "share": True}).get_json()
    assert out["question"]["messaged"] and out["question"]["shared"]
    assert fake.messages[-1]["from"] == TEACHER_ID and str(GRAY) in fake.messages[-1]["recipients"]
    # The asker sees the answer; the class sees it on the card without a name.
    mine = s.get(API).get_json()
    assert mine["mine"][0]["answer"].startswith("No, 1–2")
    seen = other.get(API).get_json()
    assert seen["card"]["answers"][0]["q"] == "Does every page need a note?" and "Gray" not in str(seen["card"]["answers"])
    assert seen["mine"] == []
    assert t.get("/api/expected/questions").get_json()["open"] == []


def test_only_the_areas_people_see_word_use(desk_app, fake):  # noqa: F811
    t = teacher_at(desk_app, fake, DRAFT)
    assert t.get("/api/expected/words").status_code in (200, 403)


def test_the_words_setting_checks_its_rows(desk_app):  # noqa: F811
    f = settings_store.FIELDS["expected_words"]
    rows = f.check([{"word": " Annotate ", "also": "annotating, Annotate, annotations", "meaning": "Short notes"},
                    {"word": "annotate", "also": [], "meaning": "dupe"}, {"word": "", "meaning": "x"}])
    assert rows == [{"word": "Annotate", "also": ["annotating", "annotations"], "meaning": "Short notes"}]
    try:
        f.check([{"word": "Discuss", "meaning": ""}])
        raise AssertionError("a word needs a meaning")
    except settings_store.Invalid:
        pass
    assert settings_store.FIELDS["expected_checks"].check(["Everything", " everything ", "in  depth"]) == ["everything", "in depth"]


def test_matching_is_word_for_word(desk_app):  # noqa: F811
    with desk_app.test_request_context():
        text = expected.plain_text("<p>Discussion questions</p><p>Re-annotate nothing.</p><script>annotate</script>")
        assert "annotate" not in text.split("Re-")[0].lower()
        assert expected._found("discussion", text) and not expected._found("discuss", text)
        assert expected._found("all of it", "Read all\nof it.")


def test_cards_come_with_next_years_copy_of_a_course(desk_app, fake):  # noqa: F811
    """Last year's cards and word meanings go to the copied assignments, by name,
    once, and never over a card a teacher has started."""
    from insights import rollover

    switch(desk_app, expected_teachers=True)
    store = desk_app.extensions["request_store"]
    last_year = 9001
    store.put(expected.CARDS, f"{last_year}-41", {"course_id": last_year, "assignment_id": 41, "name": "Graphing project  draft",
                                                   "minutes": 40, "enough": "2–3 notes a graph", "answers": [{"q": "x", "a": "y"}], "by": "Taylor Teacher"})
    store.put(expected.CARDS, f"{last_year}-42", {"course_id": last_year, "assignment_id": 42, "name": "Exit tickets", "minutes": 5})
    store.put(expected.CARDS, f"{last_year}-43", {"course_id": last_year, "assignment_id": 43, "name": "Gone this year", "minutes": 9})
    store.put(expected.OVERRIDES, f"{last_year}-annotate", {"course_id": last_year, "word": "Annotate", "meaning": "One note per page."})
    store.put(expected.CARDS, f"{COURSE_ID}-8", {"course_id": COURSE_ID, "assignment_id": 8, "minutes": 3})    # already started
    with desk_app.app_context():
        rollover.record_copy(COURSE_ID, last_year, "Algebra 1 (last year)", 77, "kept", "Avery", "rollover")
    t = teacher_at(desk_app, fake, DRAFT)
    assert t.get(API + "?edit=1").get_json()["card"]["minutes"] == 0       # the copy hasn't finished
    store.update(rollover.COPIES, str(COURSE_ID), lambda x: {**x, "state": "completed"})
    card = t.get(API + "?edit=1").get_json()["card"]
    assert card["minutes"] == 40 and card["enough"] == "2–3 notes a graph" and card["answers"] == []
    assert store.get(expected.CARDS, f"{COURSE_ID}-8")["minutes"] == 3      # the teacher's own stays
    assert store.get(expected.OVERRIDES, f"{COURSE_ID}-annotate")["meaning"] == "One note per page."
    assert store.get(rollover.COPIES, str(COURSE_ID))["wx_cards"] == 1
    # Once: emptying the card doesn't bring last year's back.
    t.post(API, {"minutes": 0})
    assert t.get(API + "?edit=1").get_json()["card"]["minutes"] == 0
