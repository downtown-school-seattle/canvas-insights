"""Invented course evaluations for trying the page locally (scripts/demo.py)."""

from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone

from insights import evals

REVIEWER = {"id": 11, "name": "Sue Reviewer"}
COMMENTS = {
    "balance_comment": ["Homework some weeks is a lot more than others.", "The pace before tests feels rushed."],
    "classroom_comment": ["Some people talk over others during discussions.", "Group work gets loud."],
    "methods_content_comment": ["More worked examples before the homework would help.", "Canvas pages are hard to find sometimes."],
    "grading_feedback_comment": ["I don't always know what the rubric means.", "Feedback comes back late sometimes."],
    "support_comment": ["Office hours really helped me."],
    "stength_comment": ["Explains things in more than one way until it makes sense.", "Really cares whether we get it.",
                        "Makes class fun without wasting time.", "Always answers emails quickly.", "Good at real-world examples."],
    "growth_comment": ["Post the slides after class so we can review.", "Give us more time to start homework in class.",
                       "Be clearer about what will be on tests.", "Call on more people, not just the ones who raise hands."],
    "anything_else_comment": ["Best class I've had this year.", ""],
}


def _response(rng, form, lean):
    scale = form["scale"]
    answers, comments = {}, {}
    for s in form["sections"]:
        low = False
        for q in s["questions"]:
            i = max(0, min(len(scale) - 1, round(rng.gauss(lean, 0.9))))
            answers[q["key"]] = scale[i]
            low = low or i + 1 <= 2
        if s.get("comment_key") and (low or rng.random() < 0.15):
            comments[s["comment_key"]] = rng.choice(COMMENTS.get(s["comment_key"]) or ["It's fine."])
    for o in form["open"]:
        text = rng.choice(COMMENTS.get(o["key"]) or [""])
        if text:
            comments[o["key"]] = text
    return answers, comments


def seed(store, teacher_id: int, teacher_name: str, course_ids: dict, now: datetime | None = None) -> None:
    now = now or datetime.now(timezone.utc)
    iso = lambda d: d.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")  # noqa: E731
    rng = random.Random(7)
    form = evals.DEFAULT_FORM
    first = now.year if now.month >= 7 else now.year - 1
    cur = {"school_year": f"{first}-{first + 1}", "semester": "Fall" if now.month >= 7 else "Spring"}
    past = {"school_year": f"{first - 1}-{first}", "semester": "Spring"}
    for t, status, ago in ((cur, "open", 3), (past, "closed", 200)):
        store.put(evals.TERMS, evals.term_id(t["school_year"], t["semester"]),
                  {**t, "form": form, "status": status, "created_by": REVIEWER["name"], "created_at": iso(now - timedelta(days=ago))})
    cur_id, past_id = evals.term_id(cur["school_year"], cur["semester"]), evals.term_id(past["school_year"], past["semester"])
    (alg, alg_name), (chem, chem_name) = list(course_ids.items())
    plans = [
        (past_id, alg, alg_name, now - timedelta(days=200), now - timedelta(days=200, minutes=-30), 14, 3.6, True),
        (cur_id, alg, alg_name, now - timedelta(days=1, hours=2), now - timedelta(days=1, hours=1, minutes=40), 15, 3.9, False),
        (cur_id, chem, chem_name, now - timedelta(minutes=8), now + timedelta(minutes=12), 4, 4.1, False),
    ]
    for term, cid, cname, opens, closes, n, lean, approved in plans:
        wid = evals.window_id(term, cid, teacher_id)
        store.put(evals.WINDOWS, wid, {
            "term": term, "course_id": cid, "course_name": cname, "course_code": "", "teacher_id": teacher_id,
            "teacher_name": teacher_name, "teacher_label": evals.default_teacher_label(teacher_name),
            "course_label": evals.default_course_label(cname), "opens_at": iso(opens), "closes_at": iso(closes),
            "opened_by": teacher_name, "enrolled": n + 3,
            "roster": [{"id": 3000 + i, "name": f"Student {i + 1}", "sortable": f"Student {i + 1:02d}",
                        "email": f"student{i + 1}@example.org"} for i in range(n + 3)],
            "review": {"status": "approved", "by": REVIEWER["name"], "at": iso(closes + timedelta(days=5)),
                       "note": "Great to see the growth in feedback since fall. Let's talk about pacing at our check-in."}
            if approved else {"status": "pending"}})
        for i in range(n):
            sid = 3000 + i
            answers, comments = _response(rng, form, lean)
            store.put(evals.RESPONSES, f"{wid}_{sid}", {
                "window_id": wid, "term": term, "course_id": cid, "teacher_id": teacher_id, "student_id": sid,
                "student_name": f"Student {i + 1}", "student_email": f"student{i + 1}@example.org", "answers": answers,
                "comments": comments, "submitted_at": iso(opens + timedelta(minutes=2 + i)), "exported_at": ""})
    # Older results from BigQuery, as the nightly job copies them in.
    scale_n = len(form["scale"])
    for teacher, course, terms in (("Sam", "Physics", ((f"{first - 2}-{first - 1}", "Fall", 4.3), (f"{first - 2}-{first - 1}", "Spring", 4.1),
                                                       (f"{first - 1}-{first}", "Fall", 3.6), (f"{first - 1}-{first}", "Spring", 3.3))),
                                   ("Morgan", "US History", ((f"{first - 1}-{first}", "Fall", 3.9), (f"{first - 1}-{first}", "Spring", 4.2)))):
        for yr, sem, lean in terms:
            counts = {}
            for s in form["sections"]:
                for q in s["questions"]:
                    c = [0] * len(form["scale"])
                    for _ in range(18):
                        c[max(0, min(len(form["scale"]) - 1, round(rng.gauss(lean + rng.uniform(-0.3, 0.3), 0.9))))] += 1
                    counts[q["key"]] = c
            store.put(evals.HISTORY, f"demo-{teacher}-{yr}-{sem}", {"school_year": yr, "semester": sem, "teacher": teacher,
                                                                     "course": course, "n": 18, "counts": counts, "comments": {}})
    for yr, sem, lean in ((f"{first - 2}-{first - 1}", "Fall", 3.2), (f"{first - 1}-{first}", "Fall", 3.4)):
        counts = {}
        for s in form["sections"]:
            for q in s["questions"]:
                c = [0] * scale_n
                for _ in range(16):
                    c[max(0, min(scale_n - 1, round(rng.gauss(lean, 0.9))))] += 1
                counts[q["key"]] = c
        store.put(evals.HISTORY, f"demo-{yr}-{sem}", {"school_year": yr, "semester": sem,
                                                     "teacher": evals.default_teacher_label(teacher_name),
                                                     "course": evals.default_course_label(alg_name), "n": 16, "counts": counts,
                                                     "comments": {"stength_comment": sorted(COMMENTS["stength_comment"]),
                                                                  "growth_comment": sorted(COMMENTS["growth_comment"]),
                                                                  "balance_comment": sorted(COMMENTS["balance_comment"])}})

    def people(doc):
        eds = dict(doc.get("editors") or {})
        eds["evals"] = [REVIEWER]
        doc["editors"] = eds
        return doc

    if store.get("app_settings", "school") is None:
        store.put("app_settings", "school", {})
    store.update("app_settings", "school", people)
