"""Adjusting a build by hand: moving a student to another section of a
course, into a section of a course they asked for and didn't get, or out of
one; and moving a section to another block (its students go with it).

Each move is checked against the rules the build was made with (the
version of the setup it was built from): nobody in two places at once (a
student, a teacher, a room, a supervisor), the blocks a course may meet in,
and the blocks a student, teacher or room is away. Those are refused, with
the reason. One exception: a section moved to a block where a few of its
students have another class goes, and those students come out of it (said,
and returned as `dropped` so the page can undo the whole move). A full section, a section below its minimum and a teacher over
their most-a-day are allowed, and said. Then the build's results are worked
out again the way the solver reads them: each student's courses, what they
asked for and didn't get (and why), alternates, and the build's figures.

`check` only looks; `adjust` saves. The page checks as someone drags, and
saves on the drop. Each saved move is logged on the build with who made it,
and the build's figures before the first hand change are kept, so its page
can say what the changes did.
"""

from __future__ import annotations

from collections import defaultdict

from flask import Blueprint, jsonify, request

from . import schedule_solver
from . import scheduler as sch

bp = Blueprint("schedule_adjust", __name__)

MAX_MOVES = 200
TERMS = schedule_solver.TERMS


def _overlap(a: str, b: str) -> bool:
    return bool(set(TERMS.get(a, (0, 1))) & set(TERMS.get(b, (0, 1))))


def _problem_for(run: dict) -> dict:
    """The build's rules: the setup and students it was built from (its
    version), or the year's as they are now for a build from before
    versions were kept."""
    from . import schedule_versions as sv

    key = sch._space_of(run)
    v = sch._store().get(sv.VERSIONS, run.get("version") or "") if run.get("version") else None
    snap = sv.normalize(v.get("setup") or {}, v.get("students") or []) if v else sv.snapshot(key)
    setup = {**sch._setup(key), **{k: val for k, val in snap["setup"].items() if val is not None}}
    try:
        return schedule_solver.normalize(sch.problem(setup, snap["students"]))
    except schedule_solver.ProblemError as e:
        raise sch.Refusal(400, f"This build's setup can't be read to check changes: {e}")


def _clean_moves(raw) -> list[dict]:
    if not isinstance(raw, list) or not raw:
        raise sch.Refusal(400, "Nothing to change.")
    out = []
    for m in raw[:MAX_MOVES]:
        if not isinstance(m, dict):
            continue
        if m.get("section") and "block" in m:
            out.append({"kind": "section", "section": str(m["section"]), "block": str(m["block"]),
                        "room": str(m["room"]) if m.get("room") is not None else None})
        elif m.get("student"):
            out.append({"kind": "student", "student": str(m["student"]), "from": str(m.get("from") or ""),
                        "to": str(m.get("to") or "")})
    if not out:
        raise sch.Refusal(400, "Nothing to change.")
    return out


def check(p: dict, result: dict, moves: list[dict]) -> dict:
    """Apply moves to a copy of the result and say what's wrong.
    Returns {"result", "problems", "warnings", "touched"}."""
    cmap = {c["id"]: c for c in p["courses"]}
    tmap = {t["id"]: t for t in p["teachers"]}
    rmap = {r["id"]: r for r in p["rooms"]}
    bmap = {b["id"]: b for b in p["blocks"]}
    smap = {s["id"]: s for s in p["students"]}
    secs = {s["id"]: {**s, "students": list(s.get("students") or [])} for s in result.get("sections") or []}
    mine = {sid: list(st.get("sections") or []) for sid, st in (result.get("students") or {}).items()}
    problems: list[str] = []
    warnings: list[str] = []
    dropped: list[dict] = []
    touched_students: set[str] = set()
    touched_sections: set[str] = set()
    bname = lambda b: bmap.get(b, {}).get("name", b)  # noqa: E731
    sname = lambda sid: smap.get(sid, {}).get("name", sid)  # noqa: E731
    label = lambda sec: f"{sec['name']} {sec['n']}"  # noqa: E731

    for m in moves:
        if m["kind"] == "student":
            sid = m["student"]
            if sid not in smap:
                problems.append("That student isn't in this build.")
                continue
            have = mine.setdefault(sid, [])
            if m["from"]:
                if m["from"] not in secs or m["from"] not in have:
                    problems.append(f"{sname(sid)} isn't in that section any more.")
                    continue
                have.remove(m["from"])
                secs[m["from"]]["students"].remove(sid)
                touched_sections.add(m["from"])
            if m["to"]:
                if m["to"] not in secs:
                    problems.append("That section isn't in this build.")
                    continue
                if m["to"] in have:
                    continue
                have.append(m["to"])
                secs[m["to"]]["students"].append(sid)
                touched_sections.add(m["to"])
            touched_students.add(sid)
        else:
            sec = secs.get(m["section"])
            if not sec:
                problems.append("That section isn't in this build.")
                continue
            if m["block"] not in bmap:
                problems.append("That block isn't in the rotation.")
                continue
            if sec["block"] == m["block"] and m["room"] is None:
                continue
            sec["block"] = m["block"]
            if m["room"] is not None:   # undoing a move puts the room back
                sec["room"] = m["room"]
                sec["room_name"] = rmap.get(m["room"], {}).get("name", "")
            touched_sections.add(sec["id"])
            # Students with another class in the new block can't come along:
            # they come out of this section (and say so), rather than the
            # move being refused for a few of them.
            for sid in list(sec["students"]):
                other = next((secs[k] for k in mine.get(sid, []) if k != sec["id"] and k in secs
                              and secs[k]["block"] == sec["block"] and _overlap(secs[k]["term"], sec["term"])), None)
                if other:
                    sec["students"].remove(sid)
                    mine[sid].remove(sec["id"])
                    dropped.append({"student": sid, "section": sec["id"]})
                    warnings.append(f"{sname(sid)} comes out of {label(sec)}: they have {label(other)} in {bname(sec['block'])}.")
            touched_students.update(sec["students"])

    # A moved section's room may now be taken (or away) in its new block:
    # it loses the room rather than refuse the move, and says so.
    for k in touched_sections:
        sec = secs[k]
        room = sec.get("room")
        if not room:
            continue
        clash = any(o["id"] != k and o.get("room") == room and o["block"] == sec["block"] and _overlap(o["term"], sec["term"])
                    for o in secs.values())
        if clash or sec["block"] in rmap.get(room, {}).get("unavailable", []):
            warnings.append(f"{label(sec)} no longer has a room: {sec['room_name'] or room} is taken in {bname(sec['block'])}.")
            sec["room"], sec["room_name"] = "", ""

    duty_staff = defaultdict(set)   # block -> teachers supervising then
    for d in result.get("duties") or []:
        duty_staff[d["block"]].update(d.get("staff") or [])

    # The hard rules, for what the moves touched.
    for k in sorted(touched_sections):
        sec = secs[k]
        c = cmap.get(sec["course"], {})
        if c.get("blocks") and sec["block"] not in c["blocks"]:
            problems.append(f"{c.get('name', sec['name'])} can only meet in {', '.join(bname(b) for b in c['blocks'])}.")
        t = tmap.get(sec["teacher"], {})
        if sec["block"] in t.get("unavailable", []):
            problems.append(f"{t.get('name', sec['teacher'])} can't teach in {bname(sec['block'])}.")
        for o in secs.values():
            if o["id"] != k and o["teacher"] == sec["teacher"] and o["block"] == sec["block"] and _overlap(o["term"], sec["term"]):
                problems.append(f"{t.get('name', sec['teacher'])} would teach {label(o)} and {label(sec)} at once, in {bname(sec['block'])}.")
                break
        if sec["teacher"] in duty_staff.get(sec["block"], set()):
            problems.append(f"{t.get('name', sec['teacher'])} supervises in {bname(sec['block'])}.")
        if len(sec["students"]) > sec["capacity"]:
            warnings.append(f"{label(sec)} would have {len(sec['students'])} students for {sec['capacity']} seats.")
        if c.get("min_size") and len(sec["students"]) < c["min_size"]:
            warnings.append(f"{label(sec)} would have {len(sec['students'])}, below its minimum of {c['min_size']}.")
        if t.get("max_per_day"):
            day = bmap.get(sec["block"], {}).get("day", "")
            if day:
                n = sum(1 for o in secs.values() if o["teacher"] == sec["teacher"] and bmap.get(o["block"], {}).get("day") == day)
                if n > t["max_per_day"]:
                    warnings.append(f"{t['name']} would teach {n} on day {day}, more than their most a day ({t['max_per_day']}).")
    for sid in sorted(touched_students):
        s = smap.get(sid, {})
        have = [secs[k] for k in mine.get(sid, []) if k in secs]
        seen = {}
        for sec in have:
            if sec["block"] in s.get("unavailable", []):
                problems.append(f"{sname(sid)} can't be in class in {bname(sec['block'])}.")
            if sec["course"] in seen:
                problems.append(f"{sname(sid)} would be in two sections of {sec['name']}.")
            seen[sec["course"]] = sec
        for i, a in enumerate(have):
            for b in have[i + 1:]:
                if a["block"] == b["block"] and _overlap(a["term"], b["term"]):
                    problems.append(f"{sname(sid)} would have {label(a)} and {label(b)} at once, in {bname(a['block'])}.")

    # Same problem said once.
    problems = list(dict.fromkeys(problems))
    warnings = list(dict.fromkeys(warnings))
    return {"result": recompute(p, result, secs, mine), "problems": problems, "warnings": warnings,
            "touched": sorted(touched_sections), "dropped": dropped}


def recompute(p: dict, result: dict, secs: dict, mine: dict) -> dict:
    """Students' results and the build's figures, worked out again from its
    sections the way the solver reads a solution."""
    cmap = {c["id"]: c for c in p["courses"]}
    bmap = {b["id"]: b["name"] for b in p["blocks"]}
    order = {b["id"]: i for i, b in enumerate(p["blocks"])}
    for sec in secs.values():
        sec["size"] = len(sec["students"])
    by_key = dict(enumerate(secs.values()))
    key_of = {sec["id"]: k for k, sec in by_key.items()}
    block_of = {k: sec["block"] for k, sec in by_key.items()}
    students = {}
    met = alternates = unmet_n = unmet_required = total = required_total = full = 0
    for s in p["students"]:
        keys = [key_of[x] for x in mine.get(s["id"], []) if x in key_of]
        courses = {by_key[k]["course"] for k in keys}
        unmet, alts = [], []
        for q in s["requests"]:
            total += 1
            required_total += q["required"]
            if q["course"] in courses:
                met += 1
                continue
            got = next((a for a in q["alternates"] if a in courses), None)
            if got:
                alternates += 1
                alts.append({"asked": q["course"], "got": got})
                continue
            unmet_n += 1
            unmet_required += q["required"]
            reason = schedule_solver._why(p, q["course"], s, keys, by_key, block_of, cmap, bmap) if q["course"] in cmap \
                else "That course isn't running."
            unmet.append({"course": q["course"], "required": q["required"], "reason": reason})
        if not unmet:
            full += 1
        students[s["id"]] = {"sections": [by_key[k]["id"] for k in sorted(keys, key=lambda k: order.get(block_of[k], 0))],
                             "unmet": unmet, "alternates": alts}
    out_secs = sorted(secs.values(), key=lambda x: (x.get("code", "").lower(), x["n"]))
    sizes = [x["size"] for x in out_secs]
    warnings = [w for w in result.get("warnings") or [] if "below its minimum" not in w]
    for sec in out_secs:
        c = cmap.get(sec["course"], {})
        if c.get("min_size") and sec["size"] < c["min_size"]:
            warnings.append(f"{sec['name']} section {sec['n']} has {sec['size']}, below its minimum of {c['min_size']}.")
    stats = {**(result.get("stats") or {}), "requests": total, "met": met, "alternates": alternates, "unmet": unmet_n,
             "unmet_required": unmet_required, "required": required_total, "students": len(p["students"]),
             "students_complete": full, "sections": len(out_secs),
             "average_size": round(sum(sizes) / len(sizes), 1) if sizes else 0}
    return {**result, "sections": out_secs, "students": students, "warnings": warnings, "stats": stats}


def describe(p: dict, result: dict, moves: list[dict]) -> str:
    """One line for the build's log, e.g. "Moved Gray Ginkgo from Algebra 1 1 to Algebra 1 2"."""
    secs = {s["id"]: s for s in result.get("sections") or []}
    smap = {s["id"]: s["name"] for s in p["students"]}
    bmap = {b["id"]: b["name"] for b in p["blocks"]}
    lab = lambda k: f"{secs[k]['name']} {secs[k]['n']}" if k in secs else k  # noqa: E731
    parts = []
    for m in moves[:3]:
        if m["kind"] == "section":
            parts.append(f"moved {lab(m['section'])} to {bmap.get(m['block'], m['block'])}")
        elif m["from"] and m["to"]:
            parts.append(f"moved {smap.get(m['student'], m['student'])} from {lab(m['from'])} to {lab(m['to'])}")
        elif m["to"]:
            parts.append(f"put {smap.get(m['student'], m['student'])} in {lab(m['to'])}")
        else:
            parts.append(f"took {smap.get(m['student'], m['student'])} out of {lab(m['from'])}")
    more = f" and {len(moves) - 3} more" if len(moves) > 3 else ""
    text = "; ".join(parts) + more
    return text[:1].upper() + text[1:]


@bp.route("/api/scheduler/runs/<run_id>/adjust", methods=["POST"])
@sch._guard
def adjust(run_id):
    """{"moves": [...], "save": true|false}: check (and with save, keep)
    hand changes to a build."""
    body = request.get_json(silent=True) or {}
    r = sch._run(run_id)
    res = r.get("result") or {}
    if not res.get("sections"):
        raise sch.Refusal(400, "This build has no schedule to change.")
    moves = _clean_moves(body.get("moves"))
    p = _problem_for(r)
    out = check(p, res, moves)
    if not body.get("save"):
        return jsonify({"problems": out["problems"], "warnings": out["warnings"], "dropped": out["dropped"],
                        "stats": out["result"]["stats"]})
    if out["problems"]:
        raise sch.Refusal(400, " ".join(out["problems"][:3]))
    sch._writable(sch._space_of(r))
    me = sch._me()
    what = describe(p, res, moves)

    def fn(doc):
        if "original_stats" not in doc:
            doc["original_stats"] = (doc.get("result") or {}).get("stats") or {}
        doc["result"] = out["result"]
        log = list(doc.get("adjustments") or [])
        log.append({"at": sch._now(), "by": me["name"], "what": what, "moves": moves})
        doc["adjustments"] = log[-200:]

    sch._store().update(sch.RUNS, run_id, fn)
    view = sch._run_view(sch._run(run_id))
    return jsonify({"run": view, "warnings": out["warnings"], "dropped": out["dropped"], "message": what + "."})
