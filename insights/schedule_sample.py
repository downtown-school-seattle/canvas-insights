"""A made-up school shaped like a small high school (about 130 students,
16 teachers, 6 blocks on an A/B rotation), for the demo, the tests, and
trying the scheduler before entering real data. Every name is invented."""

from __future__ import annotations

import random

BLOCKS = [{"id": str(i), "name": f"Block {i}", "day": "A" if i <= 3 else "B"} for i in range(1, 7)]

ROOMS = [
    {"id": "108", "name": "108", "capacity": 18},
    {"id": "204", "name": "204", "capacity": 18},
    {"id": "206", "name": "206", "capacity": 18},
    {"id": "210", "name": "210", "capacity": 18},
    {"id": "212", "name": "212 (lab)", "capacity": 18, "features": ["lab"]},
    {"id": "214", "name": "214 (lab)", "capacity": 18, "features": ["lab"]},
    {"id": "court", "name": "Courtyard Classroom", "capacity": 16},
    {"id": "commons", "name": "Commons", "capacity": 40, "features": ["study hall"]},
]

TEACHERS = [
    {"id": "t1", "name": "Avery Lane", "home_room": "210"},            # English 11, 12
    {"id": "t2", "name": "Jordan Price", "home_room": "204"},          # English 9, 10
    {"id": "t3", "name": "Sam Ortiz", "home_room": "214"},             # Physics, Chemistry
    {"id": "t4", "name": "Riley Chen", "home_room": "212", "max_per_day": 2},  # Biology
    {"id": "t5", "name": "Morgan Diaz", "home_room": "108"},           # Algebra 1, Geometry, Precalculus
    {"id": "t6", "name": "Casey Nguyen", "home_room": "court"},        # Spanish 1, 2
    {"id": "t7", "name": "Quinn Patel", "home_room": "court"},         # Spanish 3, Advanced Spanish
    {"id": "t8", "name": "Taylor Brooks", "home_room": "206"},         # World History, Seattle
    {"id": "t9", "name": "Drew Kim", "home_room": "212", "prefer_free": ["1"]},  # Calculus, Algebra 2, Statistics
    {"id": "t10", "name": "Robin Ellis", "home_room": "204"},          # US History, Global History of Disease
    {"id": "t11", "name": "Jamie Ford", "max_sections": 1},            # Multivariable (a leader who teaches one)
    {"id": "t12", "name": "Alex Moreno", "max_sections": 0},           # supervision only
    {"id": "t13", "name": "Pat Rivera", "max_sections": 0},
    {"id": "t14", "name": "Sky Howard", "max_sections": 0, "unavailable": ["3", "6"]},
]

COURSES = [
    {"id": "eng9", "code": "ENG9", "name": "English 9", "sections": 2, "capacity": 18, "teachers": ["t2"]},
    {"id": "eng10", "code": "ENG10", "name": "English 10", "sections": 2, "capacity": 18, "teachers": ["t2"]},
    {"id": "eng11", "code": "ENG11", "name": "English 11", "sections": 2, "capacity": 18, "teachers": ["t1"]},
    {"id": "eng12", "code": "ENG12", "name": "English 12", "sections": 2, "capacity": 18, "teachers": ["t1"]},
    {"id": "bio", "code": "BIO", "name": "Biology", "sections": 2, "capacity": 18, "teachers": ["t4"], "needs": ["lab"]},
    {"id": "advbio", "code": "ABIO", "name": "Advanced Biology", "sections": 1, "capacity": 16, "teachers": ["t4"],
     "needs": ["lab"]},
    {"id": "chem", "code": "CHEM", "name": "Chemistry", "sections": 1, "sections_max": 2, "capacity": 18,
     "teachers": ["t3"], "needs": ["lab"], "prefer_blocks": ["1", "4"]},
    {"id": "phys", "code": "PHYS", "name": "Physics", "sections": 1, "sections_max": 2, "capacity": 18, "teachers": ["t3"], "needs": ["lab"]},
    {"id": "advphys", "code": "APHYS", "name": "Advanced Physics", "sections": 1, "sections_max": 2, "capacity": 14, "teachers": ["t3"],
     "needs": ["lab"], "min_size": 6},
    {"id": "alg1", "code": "ALG1", "name": "Algebra 1", "sections": 1, "capacity": 16, "teachers": ["t5"]},
    {"id": "geo", "code": "GEO", "name": "Geometry", "sections": 2, "capacity": 18, "teachers": ["t5"]},
    {"id": "alg2", "code": "ALG2", "name": "Algebra 2", "sections": 2, "capacity": 18, "teachers": ["t9"]},
    {"id": "precalc", "code": "PREC", "name": "Precalculus", "sections": 2, "capacity": 18, "teachers": ["t5"]},
    {"id": "stats", "code": "STAT", "name": "Statistics", "sections": 1, "capacity": 18, "teachers": ["t9"]},
    {"id": "calc", "code": "CALC", "name": "Calculus", "sections": 1, "sections_max": 2, "capacity": 16, "teachers": ["t9"]},
    {"id": "mvc", "code": "MVC", "name": "Multivariable Calculus", "sections": 1, "capacity": 10, "teachers": ["t11"],
     "blocks": ["4", "5", "6"]},
    {"id": "span1", "code": "SPAN1", "name": "Spanish 1", "sections": 2, "capacity": 16, "teachers": ["t6"]},
    {"id": "span2", "code": "SPAN2", "name": "Spanish 2", "sections": 2, "capacity": 16, "teachers": ["t6"]},
    {"id": "span3", "code": "SPAN3", "name": "Spanish 3", "sections": 2, "capacity": 16, "teachers": ["t7"]},
    {"id": "advspan", "code": "ASPAN", "name": "Advanced Spanish", "sections": 1, "sections_max": 2, "capacity": 16, "teachers": ["t7"]},
    {"id": "world", "code": "WHIST", "name": "World History", "sections": 2, "capacity": 18, "teachers": ["t8"]},
    {"id": "seattle", "code": "SEA", "name": "Discovering Seattle", "term": "S1", "sections": 2, "capacity": 18,
     "teachers": ["t8"]},
    {"id": "halfc", "code": "HALF", "name": "Half-Century History", "term": "S2", "sections": 2, "capacity": 18,
     "teachers": ["t8"]},
    {"id": "ushist", "code": "USH", "name": "US History", "sections": 2, "capacity": 18, "teachers": ["t10"]},
    {"id": "disease", "code": "GHD", "name": "Global History of Disease", "sections": 2, "capacity": 18,
     "teachers": ["t10"]},
]

RULES = [{"kind": "same_block", "courses": ["seattle", "halfc"]}]

DUTIES = [{"id": "sh", "name": "Study hall", "per_block": 1,
           "staff": ["t11", "t12", "t13", "t14", "t8", "t9", "t2", "t7"], "max_per_person": 2,
           "room": "commons"}]

TRACKS = {
    9: [("eng9", []), ("bio", []), ("world", []), ("geo", ["alg1"]), ("span1", ["span2"])],
    10: [("eng10", []), ("chem", []), ("seattle", []), ("halfc", []), ("alg2", ["geo"]), ("span2", ["span3"])],
    11: [("eng11", []), ("phys", ["advbio"]), ("ushist", []), ("precalc", ["alg2", "stats"]), ("span3", ["advspan"])],
    12: [("eng12", []), ("disease", ["ushist"]), ("calc", ["stats", "precalc"]), ("advphys", ["advbio"]),
         ("advspan", [])],
}
FIRST = ["Ari", "Bea", "Cy", "Dev", "Eli", "Fay", "Gus", "Hal", "Ivy", "Jo", "Kai", "Lu", "Mo", "Nia", "Oz", "Pia",
         "Rae", "Sol", "Teo", "Uma", "Vi", "Wes", "Xan", "Yuki", "Zed"]
LAST = ["Abbot", "Bell", "Cole", "Dunn", "Eads", "Frey", "Gale", "Hart", "Ives", "Joss", "Kerr", "Lowe", "Marsh",
        "Noor", "Oake", "Pike"]


def students(per_grade: int = 32, seed: int = 7) -> list[dict]:
    rnd = random.Random(seed)
    out = []
    i = 0
    for grade, track in TRACKS.items():
        for _ in range(per_grade):
            i += 1
            reqs = []
            for course, alts in track:
                if rnd.random() < 0.12 and alts:  # some students are a year ahead or behind
                    course, alts = alts[0], [course] + alts[1:]
                reqs.append({"course": course, "required": course.startswith(("eng", "bio", "world", "ushist")),
                             "alternates": alts})
            if grade >= 11 and rnd.random() < 0.3:
                reqs.append({"course": "mvc" if grade == 12 and rnd.random() < 0.3 else "stats", "required": False})
            name = f"{FIRST[i % len(FIRST)]} {LAST[(i * 7) % len(LAST)]}"
            out.append({"id": f"s{i}", "name": name, "grade": grade, "requests": reqs})
    return out


def problem(per_grade: int = 32, seed: int = 7, time_limit: float = 60) -> dict:
    return {"blocks": BLOCKS, "rooms": ROOMS, "teachers": TEACHERS, "courses": COURSES, "rules": RULES,
            "duties": DUTIES, "students": students(per_grade, seed), "pins": [], "locks": [],
            "options": {"time_limit": time_limit}}
