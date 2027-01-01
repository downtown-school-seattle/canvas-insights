"""The master-schedule solver behind the Scheduler page (scheduler.py).

It builds next year's schedule in one go: how many sections each course
runs, which block each meets in, who teaches it, which students sit in it,
which staff supervise study hall, and then which room each section uses.
Everything students asked for is weighed together, so a singleton is never
put where it collides with what the students who need it also need.

The model is a mixed-integer program solved by HiGHS (through scipy). It
never needs more than the problem it's given: no Canvas, no Firestore, no
Flask, so it can be tested on its own and run from a script.

    solve(problem) -> result

`problem` is plain data (see `normalize` for every field and its default):

    blocks    [{"id", "name", "day"}]              the rotation, e.g. 6 blocks on A/B days
    rooms     [{"id", "name", "capacity", "features": ["lab"], "unavailable": [block ids]}]
    teachers  [{"id", "name", "max_sections", "max_per_day", "unavailable": [...],
                "prefer_free": [...], "home_room"}]
    courses   [{"id", "code", "name", "term": "Y"|"S1"|"S2", "sections", "sections_max",
                "capacity", "min_size", "teachers": [{"id", "max"}], "blocks": [...],
                "prefer_blocks": [...], "needs": ["lab"], "rooms": [...], "spread": true}]
    rules     [{"kind": "same_block"|"different_block", "courses": [course ids]}]
    duties    [{"id", "name", "per_block", "blocks": [...], "staff": [teacher ids], "max_per_person",
                "room"}]                            study hall, say; its room is kept for it
    students  [{"id", "name", "grade", "unavailable": [...],
                "requests": [{"course", "required": bool, "alternates": [course ids]}]}]
    pins      [{"course", "section": n, "block", "teacher", "room"}]   fix a section
    locks     [{"student", "course", "section": n}]                     fix a student in one
    options   {"time_limit": seconds, "seniors_first": bool}

The result says how it went ("optimal", "feasible", "infeasible", "error")
and gives every section with its block, teacher, room and students; every
student's sections and any request that couldn't be met, with the reason
in words; who supervises what; and totals. Nothing is stored here.
"""

from __future__ import annotations

import math
import time
from collections import defaultdict

INF = float("inf")

TERMS = {"Y": (0, 1), "S1": (0,), "S2": (1,)}
TERM_NAMES = {"Y": "Full year", "S1": "Semester 1", "S2": "Semester 2"}

# What the solver weighs against what (it minimises the total).
W_UNMET_REQUIRED = 1000
W_UNMET_ELECTIVE = 300
W_ALTERNATE = 60          # for each step down a student's list of alternates
W_DUTY_SHORT = 800        # a study hall block without enough supervisors
W_EXTRA_SECTION = 40      # opening a section beyond the course's minimum
W_UNDER_MIN = 25          # each student a section is short of its minimum
W_SPREAD = 45             # two sections of one course in the same block
W_PREFER_FREE = 30        # a teacher teaching in a block they'd like free
W_PREFER_BLOCK = 15       # a course outside its preferred blocks
W_BALANCE = 3             # the largest section of a course, to even sizes out

# Models up to this many variables are solved outright (and proved best);
# bigger ones are improved a few blocks at a time (see _search).
DIRECT_LIMIT = 3000
SEARCH_STEP = 8.0  # seconds for each step of that


class ProblemError(ValueError):
    """The problem itself is malformed (an unknown block, say): fix the input."""


# --- Cleaning up the input ------------------------------------------------------------------


def _ids(v) -> list[str]:
    return [str(x) for x in (v or []) if str(x).strip()]


def _int(v, default, lo=0, hi=10_000) -> int:
    try:
        n = int(v)
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, n))


def normalize(problem: dict) -> dict:
    """Fill in defaults and check every reference points somewhere real."""
    blocks = [{"id": str(b["id"]), "name": b.get("name") or f"Block {b['id']}", "day": str(b.get("day") or "")}
              for b in problem.get("blocks") or [] if str(b.get("id", "")).strip()]
    if not blocks:
        raise ProblemError("Add the blocks in the rotation first.")
    block_ids = {b["id"] for b in blocks}

    def blocks_in(v, what):
        out = _ids(v)
        bad = [b for b in out if b not in block_ids]
        if bad:
            raise ProblemError(f"{what} names a block that isn't in the rotation: {', '.join(bad)}.")
        return out

    rooms = []
    for r in problem.get("rooms") or []:
        if not str(r.get("id", "")).strip():
            continue
        rooms.append({"id": str(r["id"]), "name": r.get("name") or str(r["id"]),
                      "capacity": _int(r.get("capacity"), 30, 1, 1000),
                      "features": sorted({str(f).strip().lower() for f in r.get("features") or [] if str(f).strip()}),
                      "unavailable": blocks_in(r.get("unavailable"), f"Room {r.get('name') or r['id']}")})
    room_ids = {r["id"] for r in rooms}

    teachers = []
    for t in problem.get("teachers") or []:
        if not str(t.get("id", "")).strip():
            continue
        name = t.get("name") or str(t["id"])
        home = str(t.get("home_room") or "")
        teachers.append({"id": str(t["id"]), "name": name,
                         "max_sections": _int(t.get("max_sections"), len(blocks), 0, len(blocks)),
                         "max_per_day": _int(t.get("max_per_day"), 0, 0, len(blocks)),
                         "unavailable": blocks_in(t.get("unavailable"), name),
                         "prefer_free": blocks_in(t.get("prefer_free"), name),
                         "home_room": home if home in room_ids else ""})
    teacher_ids = {t["id"] for t in teachers}

    courses = []
    for c in problem.get("courses") or []:
        if not str(c.get("id", "")).strip():
            continue
        name = c.get("name") or c.get("code") or str(c["id"])
        term = c.get("term") if c.get("term") in TERMS else "Y"
        n_min = _int(c.get("sections"), 1, 0, 20)
        n_max = max(n_min, _int(c.get("sections_max"), n_min, 0, 20))
        cts = []
        for ct in c.get("teachers") or []:
            if isinstance(ct, (str, int)):
                ct = {"id": ct}
            tid = str(ct.get("id", ""))
            if tid not in teacher_ids:
                raise ProblemError(f"{name} names a teacher who isn't on the teacher list.")
            cts.append({"id": tid, "max": _int(ct.get("max"), 20, 0, 20)})
        if n_max and not cts:
            raise ProblemError(f"Choose who can teach {name}.")
        needs = sorted({str(f).strip().lower() for f in c.get("needs") or [] if str(f).strip()})
        allowed_rooms = [r for r in _ids(c.get("rooms")) if r in room_ids]
        courses.append({"id": str(c["id"]), "code": c.get("code") or str(c["id"]), "name": name, "term": term,
                        "sections": n_min, "sections_max": n_max,
                        "capacity": _int(c.get("capacity"), 18, 1, 500), "min_size": _int(c.get("min_size"), 0, 0, 500),
                        "teachers": cts, "blocks": blocks_in(c.get("blocks"), name),
                        "prefer_blocks": blocks_in(c.get("prefer_blocks"), name),
                        "needs": needs, "rooms": allowed_rooms, "spread": c.get("spread", True) is not False})
    course_ids = {c["id"] for c in courses}

    rules = []
    for r in problem.get("rules") or []:
        if r.get("kind") not in ("same_block", "different_block"):
            continue
        cs = [x for x in _ids(r.get("courses")) if x in course_ids]
        if len(cs) >= 2:
            rules.append({"kind": r["kind"], "courses": cs})

    duties = []
    for i, d in enumerate(problem.get("duties") or []):
        staff = [s for s in _ids(d.get("staff")) if s in teacher_ids]
        per = _int(d.get("per_block"), 1, 0, 20)
        if not per:
            continue
        room = str(d.get("room") or "")
        duty = {"id": str(d.get("id") or f"duty{i + 1}"), "name": d.get("name") or "Supervision",
                "per_block": per, "blocks": blocks_in(d.get("blocks"), d.get("name") or "Supervision") or
                [b["id"] for b in blocks], "staff": staff, "room": room if room in room_ids else "",
                "max_per_person": _int(d.get("max_per_person"), len(blocks), 0, len(blocks))}
        duties.append(duty)
        # Its room is taken while it runs.
        for r in rooms:
            if r["id"] == duty["room"]:
                r["unavailable"] = sorted(set(r["unavailable"]) | set(duty["blocks"]))

    students = []
    seen = set()
    for s in problem.get("students") or []:
        sid = str(s.get("id", ""))
        if not sid or sid in seen:
            continue
        seen.add(sid)
        reqs, taken = [], set()
        for q in s.get("requests") or []:
            cid = str(q.get("course", ""))
            if cid not in course_ids or cid in taken:
                continue
            alts = [a for a in _ids(q.get("alternates")) if a in course_ids and a != cid and a not in taken]
            taken.add(cid)
            reqs.append({"course": cid, "required": q.get("required", True) is not False, "alternates": alts})
        students.append({"id": sid, "name": s.get("name") or sid, "grade": _int(s.get("grade"), 0, 0, 13),
                         "unavailable": blocks_in(s.get("unavailable"), s.get("name") or sid), "requests": reqs})

    cmap = {c["id"]: c for c in courses}
    pins = []
    for p in problem.get("pins") or []:
        cid = str(p.get("course", ""))
        if cid not in cmap:
            continue
        n = _int(p.get("section"), 1, 1, 20)
        if n > cmap[cid]["sections_max"]:
            continue
        block = str(p.get("block") or "")
        teacher = str(p.get("teacher") or "")
        room = str(p.get("room") or "")
        if block and block not in block_ids:
            raise ProblemError(f"A pinned section of {cmap[cid]['name']} names a block that isn't in the rotation.")
        if teacher and teacher not in {t["id"] for t in cmap[cid]["teachers"]}:
            raise ProblemError(f"A pinned section of {cmap[cid]['name']} names someone who doesn't teach it.")
        pins.append({"course": cid, "section": n, "block": block, "teacher": teacher,
                     "room": room if room in room_ids else ""})

    locks = []
    sids = {s["id"] for s in students}
    for lk in problem.get("locks") or []:
        cid, sid = str(lk.get("course", "")), str(lk.get("student", ""))
        if cid in cmap and sid in sids:
            locks.append({"student": sid, "course": cid, "section": _int(lk.get("section"), 0, 0, 20)})

    opts = problem.get("options") or {}
    return {"blocks": blocks, "rooms": rooms, "teachers": teachers, "courses": courses, "rules": rules,
            "duties": duties, "students": students, "pins": pins, "locks": locks,
            "options": {"time_limit": float(min(max(float(opts.get("time_limit") or 60), 5), 600)),
                        "seniors_first": bool(opts.get("seniors_first", True)),
                        "gap": float(opts.get("gap") or 0.01)}}


# --- A small model builder over scipy's milp -----------------------------------------------


class _Model:
    def __init__(self):
        self.lb, self.ub, self.cost, self.integer = [], [], [], []
        self.rows, self.cols, self.vals = [], [], []
        self.clb, self.cub = [], []

    def var(self, lb=0.0, ub=1.0, cost=0.0, integer=True) -> int:
        self.lb.append(lb)
        self.ub.append(ub)
        self.cost.append(cost)
        self.integer.append(1 if integer else 0)
        return len(self.lb) - 1

    def con(self, terms, lb=-INF, ub=INF) -> None:
        terms = [(v, c) for v, c in terms if c]
        if not terms:
            if lb > 1e-9 or ub < -1e-9:
                raise _Infeasible()
            return
        r = len(self.clb)
        for v, c in terms:
            self.rows.append(r)
            self.cols.append(v)
            self.vals.append(c)
        self.clb.append(lb)
        self.cub.append(ub)

    def fix(self, v: int, value: float) -> None:
        self.lb[v] = max(self.lb[v], value)
        self.ub[v] = min(self.ub[v], value)

    def solve(self, time_limit: float, gap: float):
        # Loaded only when a schedule is built, so the web app starts lean.
        import numpy as np
        from scipy.optimize import Bounds, LinearConstraint, milp
        from scipy.sparse import coo_matrix

        n = len(self.lb)
        if not n:
            return _Empty()
        constraints = ()
        if self.clb:
            a = coo_matrix((self.vals, (self.rows, self.cols)), shape=(len(self.clb), n)).tocsr()
            constraints = (LinearConstraint(a, np.array(self.clb, float), np.array(self.cub, float)),)
        return milp(np.array(self.cost, float), constraints=constraints, integrality=np.array(self.integer),
                    bounds=Bounds(np.array(self.lb, float), np.array(self.ub, float)),
                    options={"time_limit": time_limit, "mip_rel_gap": gap, "disp": False})


class _Infeasible(Exception):
    pass


class _Empty:
    """What solving a model with nothing in it gives."""
    x = ()
    status = 0
    fun = 0.0
    mip_gap = 0.0


# --- Checks that explain an impossible problem in words ------------------------------------


def precheck(p: dict) -> list[str]:
    """Problems that make any schedule impossible, found without solving."""
    out = []
    nb = len(p["blocks"])
    tmap = {t["id"]: t for t in p["teachers"]}
    load = defaultdict(float)
    for c in p["courses"]:
        allowed = set(c["blocks"] or [b["id"] for b in p["blocks"]])
        if c["sections"] > len(allowed) * max(1, len(c["teachers"])):
            out.append(f"{c['name']} needs {c['sections']} sections but can only meet in {len(allowed)} "
                       f"block{'s' if len(allowed) != 1 else ''}.")
        free = [t for t in c["teachers"] if allowed - set(tmap[t["id"]]["unavailable"])]
        if c["sections"] and not free:
            out.append(f"No one who teaches {c['name']} is free in the blocks it can meet in.")
        cap = sum(min(t["max"], c["sections_max"]) for t in c["teachers"])
        if c["sections"] > cap:
            out.append(f"{c['name']} needs {c['sections']} sections but its teachers are limited to {cap}.")
        if len(c["teachers"]) == 1:
            load[c["teachers"][0]["id"]] += c["sections"] * (1 if c["term"] == "Y" else 0.5)
    for tid, n in load.items():
        t = tmap[tid]
        avail = nb - len(t["unavailable"])
        if n > min(t["max_sections"], avail) + 1e-9:
            out.append(f"{t['name']} is the only teacher for courses that need {n:g} sections, more than the "
                       f"{min(t['max_sections'], avail)} they can teach.")
    for pin in p["pins"]:
        if pin["teacher"] and pin["block"] and pin["block"] in tmap[pin["teacher"]]["unavailable"]:
            out.append(f"A pinned section is in a block {tmap[pin['teacher']]['name']} isn't available.")
    for d in p["duties"]:
        if len(d["staff"]) < d["per_block"]:
            out.append(f"{d['name']} needs {d['per_block']} people a block but only {len(d['staff'])} are on its list.")
    if p["rooms"]:
        for b in p["blocks"]:
            open_rooms = [r for r in p["rooms"] if b["id"] not in r["unavailable"]]
            pinned = sum(1 for pin in p["pins"] if pin["block"] == b["id"])
            if pinned > len(open_rooms):
                out.append(f"More sections are pinned to {b['name']} than there are rooms.")
    return out


# --- The model ------------------------------------------------------------------------------


def solve(problem: dict, progress=None) -> dict:
    """progress(stage, **info), if given, hears each stage: "sections", "students", "rooms" (and each step of a
    big search, as step=n)."""
    started = time.monotonic()
    say = progress or (lambda stage, **info: None)
    try:
        p = normalize(problem)
    except ProblemError as e:
        return {"status": "error", "message": str(e), "sections": [], "students": {}, "duties": [], "stats": {},
                "warnings": []}
    problems = precheck(p)
    if problems:
        return {"status": "infeasible", "message": "This can't be scheduled as set up.", "reasons": problems,
                "sections": [], "students": {}, "duties": [], "stats": {}, "warnings": []}
    try:
        built = _build(p)
    except _Infeasible:
        return {"status": "infeasible", "message": "This can't be scheduled as set up.",
                "reasons": ["A pinned section or locked student contradicts another setting."],
                "sections": [], "students": {}, "duties": [], "stats": {}, "warnings": []}
    m = built["model"]
    limit = p["options"]["time_limit"]
    deadline = started + limit * 0.85
    say("sections")
    if len(m.lb) <= DIRECT_LIMIT:
        res = m.solve(deadline - time.monotonic(), p["options"]["gap"])
        sol, proven, timed_out = res.x, res.status == 0, res.status == 1
        gap = getattr(res, "mip_gap", None)
    else:
        sol, timed_out = _search(p, built, deadline, say)
        proven, gap = False, None
    if sol is None:
        return {"status": "infeasible" if not timed_out else "timeout",
                "message": ("No schedule was found in the time allowed. Give it longer, or loosen a pin or rule."
                            if timed_out else "This can't be scheduled as set up."),
                "reasons": _explain_infeasible(p) if not timed_out else [],
                "sections": [], "students": {}, "duties": [], "warnings": [],
                "stats": {"seconds": round(time.monotonic() - started, 1)}}

    secs = _sections_from(p, built, sol)
    say("students")
    left = max(5.0, limit * 0.95 - (time.monotonic() - started))
    mine = _assign_students(p, secs, left, 0.005)
    if mine is None:
        return {"status": "infeasible", "message": "The sections are placed, but locked students don't fit them.",
                "reasons": ["Check the students locked into a particular section: that section may be full, or "
                            "clash with another lock."],
                "sections": [], "students": {}, "duties": [], "warnings": [],
                "stats": {"seconds": round(time.monotonic() - started, 1)}}
    out = _read(p, built, sol, secs, mine)
    say("rooms")
    rooms_ok = _assign_rooms(p, out)
    status = "optimal" if proven else "feasible"
    out.update({"status": status,
                "message": "Best schedule found." if status == "optimal" else
                           "A good schedule, though there may be a slightly better one: give it longer to be sure.",
                "stats": {**out["stats"], "seconds": round(time.monotonic() - started, 1),
                          "gap": round(float(gap), 4) if gap is not None and math.isfinite(gap) else None,
                          "variables": len(m.lb), "constraints": len(m.clb)}})
    if not rooms_ok:
        out["warnings"].append("Some sections have no room: add a room, or let them meet in other blocks.")
    return out


def _search(p: dict, built: dict, deadline: float, say=None):
    """For problems too big to solve outright in the time (many students
    asking for different things): start from a quick schedule that looks
    only at required courses and singletons, then improve it piece by piece.
    Each step keeps most sections where they are and re-solves the whole
    model for a random share of them, which HiGHS does in seconds; the
    share grows while steps are quick and shrinks when they aren't.
    Returns (best solution, whether time ran out before any was found)."""
    import random

    m, x = built["model"], built["x"]
    cmap = {c["id"]: c for c in p["courses"]}
    coarse = {**p, "students": [
        {**st, "unavailable": [], "requests": [{**q, "alternates": []} for q in st["requests"]
                                               if q["required"] or cmap[q["course"]]["sections_max"] <= 1]}
        for st in p["students"]]}
    current = None
    try:
        cb = _build(coarse)
        r0 = cb["model"].solve(max(3.0, min(15.0, (deadline - time.monotonic()) * 0.25)), 0.02)
        if r0.x is not None:
            current = {key for key, v in cb["x"].items() if r0.x[v] > 0.5}
    except _Infeasible:
        current = None
    if current is None:  # no quick start: solve the whole thing for the time left
        res = m.solve(max(1.0, deadline - time.monotonic()), p["options"]["gap"])
        return res.x, res.status == 1
    lb0, ub0 = list(m.lb), list(m.ub)
    n = len(built["sections"])
    rnd = random.Random(len(p["students"]) * 7919 + len(x))
    best, best_x = None, None
    share = 0.3
    step = 0
    while time.monotonic() < deadline - 0.5:
        step += 1
        if say and step % 3 == 1:
            say("sections", step=step)
        moving = set(rnd.sample(range(n), max(1, int(n * share)))) if best is not None else set()
        m.lb, m.ub = list(lb0), list(ub0)
        for key, v in x.items():
            if key[0] in moving:
                continue
            if key in current:
                m.lb[v] = 1.0
            else:
                m.ub[v] = 0.0
        began = time.monotonic()
        res = m.solve(max(1.0, min(SEARCH_STEP, deadline - time.monotonic())), 0.0)
        took = time.monotonic() - began
        if res.status == 0 and took < SEARCH_STEP / 3:
            share = min(0.7, share + 0.05)
        elif res.status != 0:
            share = max(0.1, share - 0.05)
        if res.x is not None and (best is None or res.fun < best - 1e-6):
            best, best_x = res.fun, res.x
            current = {key for key, v in x.items() if res.x[v] > 0.5}
    m.lb, m.ub = lb0, ub0
    return best_x, best_x is None


def _explain_infeasible(p: dict) -> list[str]:
    """Guesses at why, from the hard settings people most often over-tighten."""
    out = []
    if p["pins"]:
        out.append(f"{len(p['pins'])} pinned section{'s' if len(p['pins']) != 1 else ''}: try unpinning some.")
    if p["rules"]:
        out.append("Rules that keep courses together or apart: check they can all hold at once.")
    tight = [c["name"] for c in p["courses"] if c["blocks"]]
    if tight:
        out.append("Courses limited to some blocks: " + ", ".join(tight[:8]) + ("…" if len(tight) > 8 else "") + ".")
    busy = [t["name"] for t in p["teachers"] if t["unavailable"] or t["max_per_day"]]
    if busy:
        out.append("Teachers with blocks they can't teach or a limit a day: " + ", ".join(busy[:8]) + ".")
    return out or ["Check the teachers' limits against the sections they teach."]


def _build(p: dict) -> dict:
    m = _Model()
    blocks = [b["id"] for b in p["blocks"]]
    tmap = {t["id"]: t for t in p["teachers"]}
    cmap = {c["id"]: c for c in p["courses"]}
    nb = len(blocks)

    # Sections: course c's section n (1-based). open[k] is 1 if it runs.
    sections = []
    for c in p["courses"]:
        for n in range(1, c["sections_max"] + 1):
            sections.append({"key": f"{c['id']}#{n}", "course": c["id"], "n": n})
    pins = {(pin["course"], pin["section"]): pin for pin in p["pins"]}

    opened, x = {}, {}  # x[(k, b, t)]: section k meets in block b, taught by t
    by_course = defaultdict(list)
    for k, s in enumerate(sections):
        c = cmap[s["course"]]
        by_course[c["id"]].append(k)
        pin = pins.get((c["id"], s["n"]))
        must = s["n"] <= c["sections"] or pin is not None
        opened[k] = m.var(cost=0 if s["n"] <= c["sections"] else W_EXTRA_SECTION)
        if must:
            m.fix(opened[k], 1)
        allowed = set(c["blocks"] or blocks)
        terms = []
        for b in blocks:
            if b not in allowed or (pin and pin["block"] and pin["block"] != b):
                continue
            for ct in c["teachers"]:
                t = tmap[ct["id"]]
                if b in t["unavailable"] or (pin and pin["teacher"] and pin["teacher"] != t["id"]):
                    continue
                cost = 0.0
                if b in t["prefer_free"]:
                    cost += W_PREFER_FREE
                if c["prefer_blocks"] and b not in c["prefer_blocks"]:
                    cost += W_PREFER_BLOCK
                x[(k, b, t["id"])] = v = m.var(cost=cost)
                terms.append((v, 1))
        # Exactly one block and teacher if it runs.
        m.con(terms + [(opened[k], -1)], 0, 0)
    # Later sections of a course only open after earlier ones, and meet in a
    # later (or the same) block: sections that differ only in their number
    # are then not tried in every order (it's much faster).
    order = {b: i for i, b in enumerate(blocks)}
    for c in p["courses"]:
        ks = by_course[c["id"]]
        for a, b2 in zip(ks, ks[1:]):
            m.con([(opened[a], 1), (opened[b2], -1)], 0)
            if (c["id"], sections[a]["n"]) in pins or (c["id"], sections[b2]["n"]) in pins:
                continue
            terms = [(v, order[b]) for (k, b, _t), v in x.items() if k == a]
            terms += [(v, -order[b]) for (k, b, _t), v in x.items() if k == b2]
            m.con(terms + [(opened[b2], nb)], ub=nb)

    x_by_kb = defaultdict(list)
    x_by_tb = defaultdict(list)
    x_by_kt = defaultdict(list)
    for (k, b, t), v in x.items():
        x_by_kb[(k, b)].append(v)
        x_by_tb[(t, b)].append((k, v))
        x_by_kt[(k, t)].append(v)

    def meets(k, b):
        return [(v, 1) for v in x_by_kb.get((k, b), [])]

    # Supervision: d[(duty, t, b)].
    d = {}
    duty_short = {}
    for du in p["duties"]:
        for b in du["blocks"]:
            terms = []
            for tid in du["staff"]:
                if b in tmap[tid]["unavailable"]:
                    continue
                d[(du["id"], tid, b)] = v = m.var(cost=0.5 + (W_PREFER_FREE / 2 if b in tmap[tid]["prefer_free"] else 0))
                terms.append((v, 1))
            duty_short[(du["id"], b)] = s = m.var(0, du["per_block"], W_DUTY_SHORT, integer=False)
            m.con(terms + [(s, 1)], du["per_block"])
        for tid in du["staff"]:
            m.con([(d[(du["id"], tid, b)], 1) for b in du["blocks"] if (du["id"], tid, b) in d], ub=du["max_per_person"])
    d_by_tb = defaultdict(list)
    for (_du, tid, b), v in d.items():
        d_by_tb[(tid, b)].append(v)

    # Teachers: one thing at a time (per term), their load, and a day's limit.
    days = defaultdict(list)
    for b in p["blocks"]:
        days[b["day"] or b["id"]].append(b["id"])
    for t in p["teachers"]:
        for b in blocks:
            for term in (0, 1):
                terms = [(v, 1) for k, v in x_by_tb.get((t["id"], b), [])
                         if term in TERMS[cmap[sections[k]["course"]]["term"]]]
                terms += [(v, 1) for v in d_by_tb.get((t["id"], b), [])]
                if len(terms) > 1:
                    m.con(terms, ub=1)
        for term in (0, 1):
            terms = [(v, 1) for b in blocks for k, v in x_by_tb.get((t["id"], b), [])
                     if term in TERMS[cmap[sections[k]["course"]]["term"]]]
            if terms:
                m.con(terms, ub=t["max_sections"])
            if t["max_per_day"]:
                for day_blocks in days.values():
                    terms = [(v, 1) for b in day_blocks for k, v in x_by_tb.get((t["id"], b), [])
                             if term in TERMS[cmap[sections[k]["course"]]["term"]]]
                    if len(terms) > t["max_per_day"]:
                        m.con(terms, ub=t["max_per_day"])
    for c in p["courses"]:
        for ct in c["teachers"]:
            if ct["max"] < c["sections_max"]:
                m.con([(v, 1) for k in by_course[c["id"]] for v in x_by_kt.get((k, ct["id"]), [])], ub=ct["max"])

    # Rooms, in aggregate: enough rooms (and rooms with what a course needs)
    # for whatever meets at once. The rooms themselves are chosen after.
    if p["rooms"]:
        features = sorted({f for c in p["courses"] for f in c["needs"]})
        for b in blocks:
            open_rooms = [r for r in p["rooms"] if b not in r["unavailable"]]
            for term in (0, 1):
                live = [k for k, s in enumerate(sections) if term in TERMS[cmap[s["course"]]["term"]]]
                m.con([(v, 1) for k in live for v in x_by_kb.get((k, b), [])], ub=len(open_rooms))
                for f in features:
                    have = sum(1 for r in open_rooms if f in r["features"])
                    m.con([(v, 1) for k in live if f in cmap[sections[k]["course"]]["needs"]
                           for v in x_by_kb.get((k, b), [])], ub=have)
                by_room = defaultdict(list)
                for k in live:
                    pin = pins.get((sections[k]["course"], sections[k]["n"]))
                    if pin and pin["room"]:
                        by_room[pin["room"]].append(k)
                for ks in by_room.values():
                    if len(ks) > 1:
                        m.con([(v, 1) for k in ks for v in x_by_kb.get((k, b), [])], ub=1)

    # Sections of one course in different blocks, when it can be helped.
    for c in p["courses"]:
        ks = by_course[c["id"]]
        if len(ks) < 2 or not c["spread"]:
            continue
        for b in blocks:
            terms = [(v, 1) for k in ks for v in x_by_kb.get((k, b), [])]
            if len(terms) > 1:
                over = m.var(0, len(ks), W_SPREAD, integer=False)
                m.con(terms + [(over, -1)], ub=1)

    # Rules between courses.
    for r in p["rules"]:
        if r["kind"] == "same_block":
            first = r["courses"][0]
            for other in r["courses"][1:]:
                for b in blocks:
                    m.con([(v, 1) for k in by_course[first] for v in x_by_kb.get((k, b), [])] +
                          [(v, -1) for k in by_course[other] for v in x_by_kb.get((k, b), [])], 0, 0)
        else:
            for b in blocks:
                for i, ca in enumerate(r["courses"]):
                    for cb in r["courses"][i + 1:]:
                        for ka in by_course[ca]:
                            for kb in by_course[cb]:
                                terms = meets(ka, b) + meets(kb, b)
                                if terms:
                                    m.con(terms, ub=1)

    # Students, by course and block. Students who asked for exactly the same
    # things are one group of n (a grade's usual courses, say), and
    # z[(g, c, b)] is how many of group g take course c in block b. Once
    # blocks are chosen, giving each student a block for each course is a
    # matching, so the solver can treat these as fractions and still get
    # whole numbers (and split a group back into its students); that keeps
    # this stage fast. Which section each student sits in is settled in
    # stage 2 (_assign_students).
    seats = defaultdict(list)  # (course, block) -> the x vars of its sections there
    for (k, b, _t), v in x.items():
        seats[(sections[k]["course"], b)].append(v)
    z, unmet = {}, {}
    z_by_cb = defaultdict(list)
    student_rows = defaultdict(list)  # (group, b, term) -> [(var, 1)]
    for g, (s, n, locked) in enumerate(_groups(p)):
        weight = _weight(p, s)
        unavailable = set(s["unavailable"])
        per_course = defaultdict(list)
        for q in s["requests"]:
            terms = []
            for rank, cid in enumerate([q["course"]] + q["alternates"]):
                for b in blocks:
                    if b in unavailable or not seats.get((cid, b)):
                        continue
                    key = (g, cid, b)
                    if key not in z:
                        z[key] = v = m.var(0, n, W_ALTERNATE * rank * weight, integer=False)
                        per_course[cid].append(v)
                        z_by_cb[(cid, b)].append(v)
                        m.con([(v, 1)] + [(xv, -n) for xv in seats[(cid, b)]], ub=0)
                        for term in TERMS[cmap[cid]["term"]]:
                            student_rows[(g, b, term)].append((v, 1))
                    terms.append((z[key], 1))
            unmet[(g, q["course"])] = u = m.var(0, n, _unmet_cost(q, weight), integer=False)
            m.con(terms + [(u, 1)], n, n)
        for cid, vs in per_course.items():
            m.con([(v, 1) for v in vs], n if cid in locked else 0, n)
        for (gg, _b, _term), rows in list(student_rows.items()):
            if gg == g and len(rows) > 1:
                m.con(rows, ub=n)

    # Seats: a course's students in a block fit its sections there; a
    # course short of its minimum costs a little for each missing student.
    for (cid, b), vs in z_by_cb.items():
        m.con([(v, 1) for v in vs] + [(xv, -cmap[cid]["capacity"]) for xv in seats[(cid, b)]], ub=0)
    for c in p["courses"]:
        if c["min_size"] and by_course[c["id"]]:
            short = m.var(0, c["min_size"] * len(by_course[c["id"]]), W_UNDER_MIN, integer=False)
            m.con([(v, 1) for b in blocks for v in z_by_cb.get((c["id"], b), [])] + [(short, 1)] +
                  [(opened[k], -c["min_size"]) for k in by_course[c["id"]]], 0)

    return {"model": m, "sections": sections, "x": x, "opened": opened, "d": d, "z": z, "unmet": unmet,
            "duty_short": duty_short, "by_course": by_course}


def _groups(p: dict) -> list[tuple[dict, int, set]]:
    """Students who asked for the same courses, with the same alternates and
    blocks they can't make, as (one of them, how many, courses locked)."""
    locked = defaultdict(set)
    for lk in p["locks"]:
        locked[lk["student"]].add(lk["course"])
    groups: dict[tuple, list] = {}
    for s in p["students"]:
        key = (tuple((q["course"], q["required"], tuple(q["alternates"])) for q in s["requests"]),
               tuple(sorted(s["unavailable"])), _weight(p, s), tuple(sorted(locked[s["id"]])))
        if key in groups:
            groups[key][1] += 1
        else:
            groups[key] = [s, 1, locked[s["id"]]]
    return [tuple(g) for g in groups.values()]


def _weight(p: dict, s: dict) -> float:
    """Older students first, when the school wants that: they have fewer
    years left to take what they missed."""
    if p["options"]["seniors_first"] and s["grade"]:
        return 1.0 + 0.15 * max(0, s["grade"] - 9)
    return 1.0


def _unmet_cost(q: dict, weight: float) -> float:
    return (W_UNMET_REQUIRED if q["required"] else W_UNMET_ELECTIVE) * weight


def _assign_students(p: dict, secs: list[dict], time_limit: float, gap: float):
    """Stage 2: with every section's block settled, put each student in
    actual sections: no two at once, within capacity, sizes even, and the
    sections students are locked into kept. Returns (sections each student
    is in, per section) or None if it can't be done."""
    cmap = {c["id"]: c for c in p["courses"]}
    m = _Model()
    by_course = defaultdict(list)
    for i, sec in enumerate(secs):
        by_course[sec["course"]].append(i)
    w = {}
    size = defaultdict(list)
    rows = defaultdict(list)
    locks = {(lk["student"], lk["course"]): lk["section"] for lk in p["locks"]}
    for s in p["students"]:
        sid = s["id"]
        weight = _weight(p, s)
        per_course = defaultdict(list)
        for q in s["requests"]:
            terms = []
            for rank, cid in enumerate([q["course"]] + q["alternates"]):
                for i in by_course[cid]:
                    if secs[i]["block"] in s["unavailable"]:
                        continue
                    if (sid, i) not in w:
                        w[(sid, i)] = v = m.var(cost=W_ALTERNATE * rank * weight)
                        per_course[cid].append(v)
                        size[i].append((v, 1))
                        for term in TERMS[secs[i]["term"]]:
                            rows[(sid, secs[i]["block"], term)].append((v, 1))
                    terms.append((w[(sid, i)], 1))
            u = m.var(0, 1, _unmet_cost(q, weight), integer=False)
            m.con(terms + [(u, 1)], 1, 1)
        for cid, vs in per_course.items():
            m.con([(v, 1) for v in vs], 1 if (sid, cid) in locks else 0, 1)
            n = locks.get((sid, cid))
            if n:
                want = [i for i in by_course[cid] if secs[i]["n"] == n]
                if not want or (sid, want[0]) not in w:
                    return None
                m.fix(w[(sid, want[0])], 1)
    for r in rows.values():
        if len(r) > 1:
            m.con(r, ub=1)
    for cid, idx in by_course.items():
        c = cmap[cid]
        big = m.var(0, c["capacity"], W_BALANCE, integer=False) if len(idx) > 1 else None
        for i in idx:
            m.con(size[i], ub=c["capacity"])
            if c["min_size"] and size[i]:
                short = m.var(0, c["min_size"], W_UNDER_MIN, integer=False)
                m.con(size[i] + [(short, 1)], c["min_size"])
            if big is not None and size[i]:
                m.con(size[i] + [(big, -1)], ub=0)
    res = m.solve(time_limit, gap)
    if res.x is None:
        return None
    mine = defaultdict(list)
    for (sid, i), v in w.items():
        if res.x[v] > 0.5:
            mine[sid].append(i)
            secs[i]["students"].append(sid)
    return mine


# --- Reading the answer ---------------------------------------------------------------------


def _sections_from(p: dict, built: dict, sol) -> list[dict]:
    """The sections stage 1 placed, numbered 1, 2, 3 in block order."""
    cmap = {c["id"]: c for c in p["courses"]}
    tmap = {t["id"]: t for t in p["teachers"]}
    order = {b["id"]: i for i, b in enumerate(p["blocks"])}
    placed = []
    for (k, b, t), v in built["x"].items():
        if sol[v] > 0.5:
            s = built["sections"][k]
            c = cmap[s["course"]]
            placed.append({"course": c["id"], "code": c["code"], "name": c["name"], "n": s["n"], "term": c["term"],
                           "block": b, "teacher": t, "teacher_name": tmap[t]["name"], "room": "", "room_name": "",
                           "students": [], "capacity": c["capacity"], "pinned_n": s["n"]})
    placed.sort(key=lambda sec: (sec["course"], order[sec["block"]], sec["n"]))
    count = defaultdict(int)
    pins = {(pin["course"], pin["section"]) for pin in p["pins"]}
    for sec in placed:
        count[sec["course"]] += 1
        # A pinned section keeps its number, so the pin still finds it.
        if (sec["course"], sec["pinned_n"]) not in pins:
            sec["n"] = count[sec["course"]]
    for sec in placed:
        sec["id"] = f"{sec['course']}-{sec['n']}"
        del sec["pinned_n"]
    return placed


def _read(p: dict, built: dict, sol, secs: list[dict], mine: dict) -> dict:
    cmap = {c["id"]: c for c in p["courses"]}
    tmap = {t["id"]: t for t in p["teachers"]}
    bname = {b["id"]: b["name"] for b in p["blocks"]}
    out_sections = dict(enumerate(secs))
    student_sections = mine
    for sec in secs:
        sec["size"] = len(sec["students"])

    students = {}
    met = alternates = unmet_n = unmet_required = total = required_total = full = 0
    block_of = {k: sec["block"] for k, sec in out_sections.items()}
    for s in p["students"]:
        mine = student_sections.get(s["id"], [])
        mine_courses = {out_sections[k]["course"]: k for k in mine}
        unmet_list, alt_list = [], []
        for q in s["requests"]:
            total += 1
            required_total += q["required"]
            if q["course"] in mine_courses:
                met += 1
                continue
            got = next((a for a in q["alternates"] if a in mine_courses), None)
            if got:
                alternates += 1
                alt_list.append({"asked": q["course"], "got": got})
                continue
            unmet_n += 1
            unmet_required += q["required"]
            unmet_list.append({"course": q["course"], "required": q["required"],
                               "reason": _why(p, q["course"], s, mine, out_sections, block_of, cmap, bname)})
        if not unmet_list:
            full += 1
        students[s["id"]] = {"sections": [out_sections[k]["id"] for k in sorted(mine, key=lambda k: block_of[k])],
                             "unmet": unmet_list, "alternates": alt_list}
    duties = defaultdict(list)
    for (du, tid, b), v in built["d"].items():
        if sol[v] > 0.5:
            duties[(du, b)].append(tid)
    out_duties = []
    for du in p["duties"]:
        for b in du["blocks"]:
            staff = duties.get((du["id"], b), [])
            out_duties.append({"duty": du["id"], "name": du["name"], "block": b, "staff": staff,
                               "staff_names": [tmap[t]["name"] for t in staff], "short": max(0, du["per_block"] - len(staff))})
    secs = sorted(out_sections.values(), key=lambda s: (s["code"].lower(), s["n"]))
    warnings = []
    for d in out_duties:
        if d["short"]:
            warnings.append(f"{d['name']} in {bname[d['block']]} needs {d['short']} more "
                            f"{'person' if d['short'] == 1 else 'people'}.")
    for sec in secs:
        c = cmap[sec["course"]]
        if c["min_size"] and sec["size"] < c["min_size"]:
            warnings.append(f"{sec['name']} section {sec['n']} has {sec['size']}, below its minimum of {c['min_size']}.")
    sizes = [s["size"] for s in secs]
    return {"sections": secs, "students": students, "duties": out_duties, "warnings": warnings,
            "stats": {"requests": total, "met": met, "alternates": alternates, "unmet": unmet_n,
                      "unmet_required": unmet_required, "required": required_total,
                      "students": len(p["students"]), "students_complete": full, "sections": len(secs),
                      "average_size": round(sum(sizes) / len(sizes), 1) if sizes else 0}}


def _why(p, cid, s, mine, out_sections, block_of, cmap, bname) -> str:
    """Why a request couldn't be met, in words a family could follow."""
    c = cmap[cid]
    offered = [sec for sec in out_sections.values() if sec["course"] == cid]
    if not offered:
        return f"{c['name']} isn't running."
    clashes = []
    for sec in offered:
        b = sec["block"]
        if b in s["unavailable"]:
            clashes.append(f"{bname[b]}: not available then")
            continue
        overlap = [out_sections[k] for k in mine if block_of[k] == b and
                   set(TERMS[out_sections[k]["term"]]) & set(TERMS[sec["term"]])]
        if overlap:
            clashes.append(f"{bname[b]}: {overlap[0]['name']}")
        elif sec["size"] >= sec["capacity"]:
            clashes.append(f"{bname[b]}: full")
        else:
            clashes.append(f"{bname[b]}: open, but taking it would have cost more elsewhere")
    return f"{c['name']} meets in " + "; ".join(clashes) + "."


# --- Rooms, once blocks are known --------------------------------------------------------------


def _assign_rooms(p: dict, out: dict) -> bool:
    """Give every section a room: one with what the course needs, big enough,
    free that block, and where possible the teacher's own room and the same
    room all day. Returns False if some section has no room."""
    if not p["rooms"] or not out["sections"]:
        return True
    cmap = {c["id"]: c for c in p["courses"]}
    tmap = {t["id"]: t for t in p["teachers"]}
    pins = {(pin["course"], pin["section"]): pin for pin in p["pins"]}
    m = _Model()
    q = {}
    none = {}
    for i, sec in enumerate(out["sections"]):
        c = cmap[sec["course"]]
        pin = pins.get((c["id"], sec["n"]))
        terms = []
        for r in p["rooms"]:
            if sec["block"] in r["unavailable"] or any(f not in r["features"] for f in c["needs"]):
                continue
            if c["rooms"] and r["id"] not in c["rooms"]:
                continue
            if pin and pin["room"] and pin["room"] != r["id"]:
                continue
            cost = 0.0
            if r["capacity"] < sec["size"]:
                cost += 20 * (sec["size"] - r["capacity"])
            if tmap[sec["teacher"]]["home_room"] and tmap[sec["teacher"]]["home_room"] != r["id"]:
                cost += 6
            cost += 0.01 * r["capacity"]  # the smallest room that fits
            q[(i, r["id"])] = v = m.var(cost=cost)
            terms.append((v, 1))
        none[i] = n = m.var(cost=1000)
        m.con(terms + [(n, 1)], 1, 1)
    # One section per room per block (per term).
    for r in p["rooms"]:
        for b in p["blocks"]:
            for term in (0, 1):
                terms = [(q[(i, r["id"])], 1) for i, sec in enumerate(out["sections"])
                         if sec["block"] == b["id"] and term in TERMS[sec["term"]] and (i, r["id"]) in q]
                if len(terms) > 1:
                    m.con(terms, ub=1)
    # A teacher moving between rooms costs a little: count rooms each uses.
    uses = {}
    for (i, rid), v in q.items():
        tid = out["sections"][i]["teacher"]
        if (tid, rid) not in uses:
            uses[(tid, rid)] = m.var(cost=2)
        m.con([(v, 1), (uses[(tid, rid)], -1)], ub=0)
    res = m.solve(10, 0.02)
    if res.x is None:
        return False
    ok = True
    names = {r["id"]: r["name"] for r in p["rooms"]}
    for i, sec in enumerate(out["sections"]):
        rid = next((r for (j, r), v in q.items() if j == i and res.x[v] > 0.5), "")
        sec["room"] = rid
        sec["room_name"] = names.get(rid, "")
        if not rid:
            ok = False
    return ok


# --- Views on a finished schedule ---------------------------------------------------------------


def conflict_matrix(problem: dict, limit: int = 40) -> list[dict]:
    """Pairs of courses that many students asked for together, most first.
    Courses that run once (singletons) can't share a block without someone
    losing one, so these are the pairs to keep apart."""
    p = normalize(problem)
    cmap = {c["id"]: c for c in p["courses"]}
    pairs = defaultdict(int)
    for s in p["students"]:
        cs = sorted({q["course"] for q in s["requests"]})
        for i, a in enumerate(cs):
            for b in cs[i + 1:]:
                if TERMS[cmap[a]["term"]] and set(TERMS[cmap[a]["term"]]) & set(TERMS[cmap[b]["term"]]):
                    pairs[(a, b)] += 1
    out = []
    for (a, b), n in sorted(pairs.items(), key=lambda kv: -kv[1]):
        singles = sum(1 for c in (a, b) if cmap[c]["sections_max"] <= 1)
        out.append({"a": a, "b": b, "a_name": cmap[a]["name"], "b_name": cmap[b]["name"], "students": n,
                    "singletons": singles})
    out.sort(key=lambda r: (-r["singletons"], -r["students"]))
    return out[:limit]
