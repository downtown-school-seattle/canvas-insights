"""Invented sample data for trying Scope & sequence locally (scripts/demo.py).

Course codes and names follow a typical upper-school catalogue; the units,
skills, themes and teacher names are made up to show what the views look
like part-way through a year.
"""

from datetime import datetime, timedelta, timezone

from insights import curriculum

NOW = datetime.now(timezone.utc)


def _due(days):
    return (NOW - timedelta(days=days)).isoformat().replace("+00:00", "Z")


COURSES = [
    # code, name, teachers, [(title, days ago, rubric)]
    ("E100", "Critical Thinking, Rhetoric, and Composition", ["Jordan Lee"], [
        ("Final Draft of Short Story", 60, True), ("Q1 Vocabulary Test", 40, False), ("Final Draft: Fahrenheit 451 Essay", 12, True)]),
    ("E200", "American Literature", ["Jordan Lee"], [
        ("Poetry Explication 3: Ross Gay", 55, True), ("Q1 Vocabulary Test", 40, False), ("Poetry Collection & Explications", 30, True),
        ("Final Draft: Crucible Essay", 8, True), ("Gatsby Socratic Seminar", -35, True), ("Research Paper", -70, True)]),
    ("E300", "Literary Nonfiction", ["Sam Rivera"], [
        ("\"Moment of Transformation\": Close Reading", 62, True), ("Contextual Research: Abolitionist World of 1845", 50, True),
        ("Unit 1 Vocabulary Quiz", 44, False), ("From Close Reading to Thesis Statement", 33, True),
        ("Analytic Essay 1: Narrative of the Life of Frederick Douglass", 20, True), ("Paratextual Analysis: Preface as Authentication?", 10, True)]),
    ("E400", "Revising and Reclaiming the Classics", ["Sam Rivera"], [
        ("Hamlet Quotes and Notes (Acts 1-3)", 58, False), ("From Close Reading to Thesis Statement", 41, True),
        ("Vocabulary Quizzes: Hamlet", 36, False), ("Unit 1 Comparative Essay", 22, True), ("Hamlet Final Project: Make the Scene Your Own", 6, True)]),
    ("H100", "World History", ["Casey Brooks"], [
        ("Silk Roads Socratic Seminar", 48, True), ("Primary Source Analysis", 30, True), ("Empires Research Presentation", 9, True)]),
    ("H200", "American History", ["Casey Brooks"], [
        ("Reconstruction Unit Test", 45, False), ("Oral History Project", 25, True), ("Constitution Project", 11, True),
        ("Civil Rights DBQ Essay", -30, True), ("Cold War Test", -62, False)]),
    ("H310", "Discovering Seattle", ["Morgan Diaz"], [("Neighborhood Walk Reflection", 35, True), ("Seattle Story Map", 14, True)]),
    ("H441", "Global History of Disease", ["Morgan Diaz"], [("Pandemic Case Study Paper", 28, True), ("Unit 1 Test", 15, False)]),
    ("L100", "Spanish I: Your Life", ["Ana Ruiz"], [("Mi Familia Presentation", 52, True), ("Unit 1 Exam", 38, False), ("Daily Routine Project", 12, True)]),
    ("L200", "Spanish II: Your World and the Future", ["Ana Ruiz"], [("Interview Oral Assessment", 40, True), ("Unit 2 Exam", 20, False), ("Travel Brochure Project", 7, True),
        ("Unit 3 Exam", -33, False)]),
    ("L300", "Spanish III: Global Citizens", ["Ana Ruiz"], [("Global Issue Project", 33, True), ("Unit 1 Exam", 18, False)]),
    ("L400", "Advanced Spanish", ["Ana Ruiz"], [("Unit 1 Exam", 21, False)]),
    ("M100", "Geometry", ["Riley Park"], [("Unit 1 Test", 50, False), ("Unit 2 Test", 30, False), ("Proofs Quiz", 22, False), ("Tessellation Project", 10, True)]),
    ("M101", "Algebra 1", ["Riley Park"], [("Unit 1 Test", 48, False), ("Unit 2 Test", 27, False), ("Linear Functions Quiz", 13, False)]),
    ("M200", "Algebra 2", ["Drew Kim"], [("Unit 1 Test", 47, False), ("Modeling Project", 30, True), ("Data Project", 12, True),
        ("Unit 3 Test", -28, False)]),
    ("M300", "Precalculus", ["Drew Kim"], [("Unit 1 Test", 46, False), ("Unit 2 Test", 25, False), ("Trig Quiz", 9, False)]),
    ("M400", "Calculus", ["Drew Kim"], [("Limits Test", 44, False), ("Derivatives Test", 20, False), ("Related Rates Quiz", 6, False)]),
    ("M401", "Statistics", ["Riley Park"], [("Survey Design Project", 35, True), ("Unit 1 Test", 14, False)]),
    ("M500", "Multivariable Calculus", ["Drew Kim"], [("Vectors Exam", 40, False), ("Surfaces Presentation", 18, True)]),
    ("S100", "Biology", ["Pat Nguyen"], [("Cell Unit Test", 49, False), ("Enzyme Lab", 37, True), ("Ecology Project", 16, True),
        ("Genetics Test", -32, False), ("Evolution Lab", -58, True)]),
    ("S200", "Chemistry", ["Taylor Teacher"], [
        ("Measurement Olympics Lab", 57, True), ("Dye Identification Lab", 57, True), ("Quiz 1", 51, False), ("Flame Test Lab", 49, True),
        ("Quiz 2", 41, False), ("Conductivity Lab", 33, True), ("Gatorade Project Installment 1: Flame Test", 29, True), ("Exam 1", 27, False),
        ("Gatorade Project Installment 2: Conductivity Lab", 19, True), ("Quiz 3", 15, False), ("Model Building Lab", 8, True),
        ("Lab Notebooks Due", 6, False), ("Quiz 4", 6, False), ("Kinetics Lab", -24, True), ("Exam 2", -40, False),
        ("Equilibrium Project", -75, True), ("Final Exam", -150, False)]),
    ("S300", "Physics", ["Pat Nguyen"], [("Motion Lab", 45, True), ("Kinematics Test", 30, False), ("Bridge Project", 10, True)]),
    ("S400", "Advanced Biology: Molecular & Cell Biology", ["Pat Nguyen"], [("Molecular Test", 40, False), ("Gel Electrophoresis Lab", 22, True)]),
    ("S402", "ASTR 101/Adv Physics", ["Quinn Shah"], [("Telescope Project", 28, True), ("Unit 1 Exam", 12, False)]),
]

DEPARTMENTS = (("English", r"^E\d"), ("Mathematics", r"^M\d"), ("Science", r"^S\d"), ("History", r"^H\d"), ("World Languages", r"^L\d"))


def _gdoc(kind, fid, text, where, name, module="", module_id=None):
    path = {"doc": "document/d/{}/edit", "slides": "presentation/d/{}/edit", "sheet": "spreadsheets/d/{}/edit",
            "form": "forms/d/{}/edit"}
    url = (f"https://drive.google.com/drive/folders/{fid}" if kind == "folder"
           else "https://docs.google.com/" + path[kind].format(fid))
    return {"key": "g:" + fid, "file_id": fid, "kind": kind, "url": url, "text": text,
            "places": [{"where": where, "name": name, "module": module}], "module_ids": [module_id] if module_id else []}


# Google documents linked in each demo course's Canvas (code -> documents).
DOCS = {
    "S200": lambda cid: [
        _gdoc("folder", "1ChemUnit1FolderDemo", "Unit 1 folder", "module", "Unit 1: Measuring matter", "Unit 1: Measuring matter", 2),
        _gdoc("doc", "1ChemDyeLabHandoutDemo", "Dye Identification Lab handout", "assignment", "Dye Identification Lab",
              "Unit 1: Measuring matter", 2),
        _gdoc("slides", "1ChemSigFigsSlidesDemo", "Sig figs slides", "module", "Unit 1: Measuring matter", "Unit 1: Measuring matter", 2),
        _gdoc("doc", "1GatoradeProjectDemo", "Gatorade project overview", "module", "Unit 2: Atoms and light", "Unit 2: Atoms and light", 3),
        _gdoc("sheet", "1ConductivityDataDemo", "Class conductivity data", "assignment", "Conductivity Lab", "Unit 2: Atoms and light", 3),
        _gdoc("doc", "1LabSafetyContractDemo", "Lab safety contract", "page", "Start here", "Start here: lab safety", 1),
        _gdoc("form", "1ChemExitTicketDemo", "Exit ticket", "syllabus", "Syllabus"),
    ],
    "S100": lambda cid: [_gdoc("doc", "1LabSafetyContractDemo", "Lab safety contract", "page", "Start here"),
                         _gdoc("doc", "1EnzymeLabDemo", "Enzyme lab handout", "assignment", "Enzyme Lab")],
    "S300": lambda cid: [_gdoc("doc", "1LabSafetyContractDemo", "Safety contract", "syllabus", "Syllabus"),
                         _gdoc("slides", "1BridgeProjectDemo", "Bridge project slides", "assignment", "Bridge Project")],
    "E100": lambda cid: [_gdoc("doc", "1F451ReadingGuideDemo", "Fahrenheit 451 reading guide", "module", "Censorship"),
                         _gdoc("doc", "1WritingRubricDemo", "9th grade writing rubric", "syllabus", "Syllabus")],
    "E200": lambda cid: [_gdoc("doc", "1WritingRubricDemo", "Writing rubric", "syllabus", "Syllabus")],
    "H100": lambda cid: [_gdoc("doc", "1SourceAnalysisDemo", "Source analysis template", "assignment", "Primary Source Analysis")],
    "H200": lambda cid: [_gdoc("doc", "1SourceAnalysisDemo", "Source analysis template", "assignment", "Oral History Project")],
}

# What Drive would say about the demo documents (scripts/demo.py's DemoDrive).
DRIVE = {
    "1ChemUnit1FolderDemo": ("Chemistry · Unit 1 · Measuring matter", "application/vnd.google-apps.folder", "domain"),
    "1ChemDyeLabHandoutDemo": ("Dye ID Lab (2026–27)", "application/vnd.google-apps.document", "domain"),
    "1ChemSigFigsSlidesDemo": ("Significant figures and measurement", "application/vnd.google-apps.presentation", "anyone"),
    "1GatoradeProjectDemo": ("Gatorade Project: Is the label telling the truth?", "application/vnd.google-apps.document", "domain"),
    "1ConductivityDataDemo": ("Conductivity Lab — class data", "application/vnd.google-apps.spreadsheet", "people"),
    "1LabSafetyContractDemo": ("Science Lab Safety Contract", "application/vnd.google-apps.document", "domain"),
}
DRIVE_FOLDERS = {
    "1ChemUnit1FolderDemo": [("1ChemUnit1PlanDemo", "Unit 1 plan", "application/vnd.google-apps.document"),
                             ("1ChemDyeLabHandoutDemo", "Dye ID Lab (2026–27)", "application/vnd.google-apps.document"),
                             ("1ChemUnit1QuizDemo", "Unit 1 practice quiz", "application/vnd.google-apps.form")],
}


def seed(store, year):
    for i, (code, name, teachers, items) in enumerate(COURSES):
        cid = 2000 + i
        summatives = []
        for j, (title, days, _rubric) in enumerate(items):
            summatives.append({"id": cid * 100 + j, "name": title, "due_at": _due(days), "type": curriculum.summative_type(title),
                               "url": f"https://canvas.example/courses/{cid}/assignments/{cid * 100 + j}"})
        store.put(curriculum.EVIDENCE, str(cid), {
            "canvas_id": cid, "key": code, "code": code, "name": name, "term": "Year long", "teachers": teachers,
            "year": year, "summatives": summatives, "documents": DOCS[code](cid) if code in DOCS else [],
            "fetched_at": NOW.isoformat().replace("+00:00", "Z"), "fetched_by": "Demo"})

    def item(iid, kind, name, department="", description=""):
        return {"id": iid, "kind": kind, "name": name, "description": description, "department": department, "retired": False}

    store.put(curriculum.META, f"lists-{year}", {
        "big_idea_label": "Essential questions",
        "kinds": [{"id": "skills", "name": "Skills", "per_department": True},
                  {"id": "themes", "name": "Themes", "per_department": False}],
        "items": [
            item("argue", "skills", "Writing an argument", description="Claim, evidence and reasoning in extended writing"),
            item("research", "skills", "Research and evaluating sources"),
            item("speak", "skills", "Speaking and presenting"),
            item("data", "skills", "Interpreting data"),
            item("close", "skills", "Close reading", "English"),
            item("narr", "skills", "Narrative and creative writing", "English"),
            item("hclose", "skills", "Close reading of sources", "History"),
            item("invest", "skills", "Designing an investigation", "Science"),
            item("quant", "skills", "Quantitative reasoning", "Science"),
            item("cb", "themes", "Community and Belonging", description="How students see themselves and others in what they study."),
            item("city", "themes", "City as Campus", description="Learning that uses Seattle as a classroom."),
        ],
        "courses": {"E100": {"grades": "9"}, "E200": {"grades": "10"}, "E300": {"grades": "11"}, "E400": {"grades": "12"},
                    "S100": {"grades": "9"}, "S200": {"grades": "10"}, "S300": {"grades": "11"}, "M101": {"grades": "9", "order": 1},
                    "M100": {"grades": "9–10", "order": 2}, "H100": {"grades": "9"}, "H200": {"grades": "10"}},
        "manual": [{"key": "m-int9", "name": "9th Grade Intensive", "department": "Intensives", "grades": "9", "teachers": [], "editors": []},
                   {"key": "m-pe", "name": "PE", "department": "Arts, PE and Service", "grades": "9–12", "teachers": [], "editors": []}],
        "departments": ["Intensives", "Arts, PE and Service"],
    })
    # The demo's curriculum lead is Canvas user 7; the plain teacher is user 8.
    store.put("app_settings", "school", {"editors": {"curriculum": [{"id": 7, "name": "Taylor Teacher"}]},
                                         "overrides": {}, "history": []})
    for uid, name, email in ((7, "Taylor Teacher", "taylor@example.org"), (8, "Sam Rivera", "sam@example.org"),
                             (9, "Casey Brooks", "casey@example.org"), (10, "Noor Support", "noor@example.org")):
        store.put("people", str(uid), {"name": name, "email": email, "student": False})

    def page(key, name, units, status="draft", description=""):
        store.put(curriculum.PAGES, f"{year}_{key}", {
            "kind": "page", "key": key, "year": year, "code": key, "name": name, "description": description,
            "units": units, "status": status, "types": {}, "comments": [], "history": [{"at": _due(2), "by": "Demo", "what": "Edited"}],
            "updated_at": _due(2), "updated_by": "Demo"})

    def u(uid, title, sessions, desc, eq, skills, examples=(), materials="", themes=(), links=(), docs=()):
        return {"id": uid, "title": title, "sessions": sessions, "description": desc, "big_ideas": eq,
                "checks": {"skills": [{"id": s, "note": n} for s, n in skills], "themes": [{"id": t, "note": n} for t, n in themes]},
                "examples": list(examples), "materials": materials, "links": list(links),
                "documents": [{"key": d["key"], "url": d["url"], "title": DRIVE.get(d["file_id"], (d["text"],))[0], "kind": d["kind"]}
                              for d in docs]}
    chem_docs = {d["file_id"]: d for d in DOCS["S200"](0)}

    chem = 2000 + [c[0] for c in COURSES].index("S200")
    page("S200", "Chemistry", [
        u("c1", "Measuring and identifying matter", 18,
          "How chemists measure carefully and identify substances by their properties, with lab technique as the throughline.",
          "How do we know what something is made of?",
          [("invest", "Students plan the Dye Identification and Flame Test labs and choose their own controls."),
           ("quant", "Unit conversions and significant figures in every lab write-up.")],
          [chem * 100 + 1, chem * 100 + 3], "Lab manual; textbook chapters 1–2",
          docs=[chem_docs["1ChemUnit1FolderDemo"], chem_docs["1ChemDyeLabHandoutDemo"]]),
        u("c2", "Atoms, ions and conductivity", 16, "From the structure of the atom to why some solutions conduct.",
          "Why do some substances conduct electricity?",
          [("invest", "The Gatorade project asks students to test a claim on the label."),
           ("argue", "Each Gatorade installment ends with a claim backed by lab evidence.")],
          [chem * 100 + 6, chem * 100 + 8, chem * 100 + 13, chem * 100 + 14], "",
          [("cb", "Students compare sports drinks marketed to different communities.")], ["S300"],
          docs=[chem_docs["1GatoradeProjectDemo"]]),
        u("c3", "", None, "", "", []),
    ], description="Chemistry introduces how matter is structured and how it changes, through regular hands-on labs.")
    page("S100", "Biology", [
        u("b1", "Cells and enzymes", 20, "What cells are made of and how enzymes speed up the reactions of life.",
          "How does structure fit function?", [("invest", "Students design the enzyme lab's variables."), ("data", "Graphing reaction rates.")],
          [(2000 + [c[0] for c in COURSES].index("S100")) * 100 + 1], themes=[("cb", "")]),
    ], status="ready", description="Ninth-grade biology, from cells to ecosystems.")
    page("E100", "Critical Thinking, Rhetoric, and Composition", [
        u("e1", "Stories and choices", 14, "Reading and writing short fiction.", "What makes a story worth telling?",
          [("narr", "Students draft, workshop and revise an original short story.")]),
        u("e2", "Censorship and Fahrenheit 451", 20, "Argument writing about a novel.", "Who decides what we read?",
          [("argue", "A thesis-driven essay with textual evidence."), ("close", "")], themes=[("cb", "Whose stories get told and banned.")]),
    ], status="ready", description="Ninth-grade English: reading closely, arguing clearly, writing in many forms.")
    page("E300", "Literary Nonfiction", [
        u("n1", "Frederick Douglass and the abolitionist world", 24, "Narrative, context and argument.", "How does a narrative make an argument?",
          [("close", "Annotating key passages for rhetorical moves."), ("research", "Contextual research on the abolitionist world of 1845."),
           ("argue", "Analytic essay on the Narrative.")], themes=[("city", "A visit to a local archive.")]),
    ])
    page("E400", "Revising and Reclaiming the Classics", [
        u("h1", "Hamlet", 26, "Reading and staging Hamlet.", "What do we owe the dead?",
          [("close", "Quotes and notes on Acts 1–3."), ("narr", "Students rewrite and stage a scene.")]),
    ])


def teaching_cache(code):
    i = [c[0] for c in COURSES].index(code)
    return {"at": 10 ** 12, "courses": [{"id": 2000 + i, "key": code}]}
