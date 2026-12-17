"""Scheduler versions and drafts: history, trying things in a copy,
comparing, and merging back.

* **Versions.** Every save in the Scheduler keeps a version of the year's
  (or a draft's) setup and students. Saves by the same person within ten
  minutes are one version, so the history reads as steps, not keystrokes.
  Any version can be compared or restored (restoring is itself a new
  version, so nothing is lost). Each build remembers the version it was
  built from, and that version is kept as long as the build is.
* **Drafts.** "Make a draft" copies the year's setup and students (or an
  earlier version's) into a draft with a name ("Chem in Block 3"). Everything
  in the Scheduler then works on the draft, builds included, and the main
  schedule isn't touched. A few people can each keep a draft at once.
* **Compare.** Any two of: the main schedule, a draft, a version, a build.
  The setup and students side by side (what was added, removed or changed,
  field by field), and for two builds the sections that moved, the master
  grid with them highlighted, the totals, and the students whose schedule
  changed.
* **Merge.** A draft's changes since it was made, each a line to tick, like
  Courses & rosters. A change the main schedule also made since then is a
  conflict: both are shown, and the main schedule's stays unless the draft's
  is chosen. Merging saves a new version of the main schedule, so it can be
  undone by restoring the version before.

Storage (Firestore): scheduler_versions (one document per version: the setup
and students in full; the newest 60 of each year or draft are kept, plus any
a build or a draft starts from), scheduler_heads (each year's and draft's
newest version), scheduler_drafts.
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone

from flask import Blueprint, current_app, jsonify, request

from . import scheduler as sch
from .store import StoreError, new_id

bp = Blueprint("schedule_versions", __name__)

VERSIONS = "scheduler_versions"
HEADS = "scheduler_heads"
KEEP = 60
COALESCE = 600
PARTS = ["blocks", "rooms", "teachers", "courses", "rules", "duties", "pins", "templates", "options", "export"]
PART_LABELS = {"blocks": "Blocks", "rooms": "Rooms", "teachers": "Teachers", "courses": "Courses", "rules": "Rules",
               "duties": "Study hall", "pins": "Fixed sections", "templates": "Usual courses by grade",
               "options": "Build options", "export": "Export", "students": "Students"}
FIELD_LABELS = {
    "name": "Name", "code": "Code", "bb_code": "Code in the information system", "term": "Runs", "sections": "Sections",
    "sections_max": "Most sections", "capacity": "Seats", "min_size": "Smallest", "teachers": "Teachers",
    "blocks": "Blocks", "prefer_blocks": "Preferred blocks", "needs": "Needs", "rooms": "Rooms", "spread": "Spread out",
    "max_sections": "Most sections", "max_per_day": "Most a day", "unavailable": "Away", "prefer_free": "Would like free",
    "home_room": "Home room", "email": "Email", "host_id": "ID", "note": "Note", "day": "Day", "features": "Features",
    "per_block": "People a block", "staff": "Staff", "max_per_person": "Most per person", "room": "Room",
    "section": "Section", "block": "Block", "teacher": "Teacher", "grade": "Grade", "requests": "Requests",
    "first_name": "First name", "last_name": "Last name", "incoming": "Incoming", "canvas_id": "Canvas ID",
    "source": "From", "kind": "Rule", "time_limit": "Time limit", "seniors_first": "Seniors first",
    "plan_statuses": "Plans counted", "section_format": "Section identifier", "columns": "Columns",
    "school_year": "School year", "level": "School level", "year_terms": "Year terms",
}


def _store():
    return current_app.extensions["request_store"]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# --- Snapshots and the history -------------------------------------------------------------------


def normalize(setup: dict, students: list[dict]) -> dict:
    """A setup and its students as a save would leave them, so two copies
    of the same thing always compare equal."""
    try:
        clean = {"year": setup.get("year", ""), **{p: setup.get(p) for p in PARTS}}
        for part in PARTS:
            if clean[part] is not None:
                clean[part] = sch.clean_setup(part, clean[part], clean)
        studs = [sch.clean_student(x, clean) for x in students]
        return {"setup": {p: clean[p] for p in PARTS}, "students": studs}
    except sch.Refusal:
        return {"setup": {p: setup.get(p) for p in PARTS}, "students": students}


def snapshot(key: str) -> dict:
    setup = sch._setup(key)
    return normalize(setup, sch._students(key))


def _counts(snap: dict) -> dict:
    st = snap.get("setup") or {}
    return {"courses": len(st.get("courses") or []), "sections": sum(c.get("sections", 0) for c in st.get("courses") or []),
            "teachers": len(st.get("teachers") or []), "students": len(snap.get("students") or [])}


def record(key: str, what: str) -> str:
    """Keep a version after a save. The same person within ten minutes
    adds to the newest version instead, unless a build or draft uses it."""
    me = sch._me()
    now = time.time()
    snap = snapshot(key)
    head = _store().get(HEADS, key) or {}
    vid = head.get("version")   # (the store adds "id": the key itself)
    if vid and not head.get("locked") and head.get("by_id") == me["id"] and now - float(head.get("ts") or 0) < COALESCE:
        def change(d):
            d.update(snap)
            whats = [w for w in d.get("what") or [] if w != what] + [what]
            d.update(what=whats[-6:], at=_now(), ts=now, counts=_counts(snap))
            return d

        try:
            v = _store().update(VERSIONS, vid, change)
            _store().put(HEADS, key, {**{k: x for k, x in head.items() if k != "id"}, "ts": now, "at": v["at"],
                                      "what": v["what"]})
            return vid
        except StoreError:
            pass  # gone: start a new one
    doc = {"key": key, "year": sch.year_of(key), "draft": sch.draft_of(key), "parent": vid or "", "at": _now(),
           "ts": now, "by": me["name"], "by_id": me["id"], "what": [what], "kept": False, "counts": _counts(snap), **snap}
    new = _store().create(VERSIONS, doc)
    _store().put(HEADS, key, {"version": new, "ts": now, "at": doc["at"], "by": me["name"], "by_id": me["id"],
                              "what": [what], "locked": False})
    _trim(key)
    return new


def keep_head(key: str) -> str:
    """The newest version, kept for good (a build or a draft starts from
    it); the next save makes a new one."""
    head = _store().get(HEADS, key) or {}
    vid = head.get("version")
    if not vid or _store().get(VERSIONS, vid) is None:
        vid = record(key, "Saved as it was")
        head = _store().get(HEADS, key) or {}
    _store().update(VERSIONS, vid, lambda d: {**d, "kept": True})
    _store().put(HEADS, key, {**{k: x for k, x in head.items() if k != "id"}, "locked": True})
    return vid


def _trim(key: str) -> None:
    versions = sorted(_store().query(VERSIONS, "key", "==", key), key=lambda v: v.get("ts", 0), reverse=True)
    for v in versions[KEEP:]:
        if not v.get("kept"):
            _store().delete(VERSIONS, v["id"])


def head_meta(key: str) -> dict | None:
    head = _store().get(HEADS, key)
    if not head:
        return None
    return {"id": head.get("version"), "at": head.get("at", ""), "by": head.get("by", ""), "what": head.get("what") or []}


def _meta(v: dict) -> dict:
    return {"id": v["id"], "key": v.get("key"), "draft": v.get("draft", ""), "parent": v.get("parent", ""),
            "at": v.get("at", ""), "by": v.get("by", ""), "what": v.get("what") or [], "kept": bool(v.get("kept")),
            "counts": v.get("counts") or {}}


# --- Drafts ------------------------------------------------------------------------------------------


def draft_meta(draft_id: str) -> dict | None:
    d = _store().get(sch.DRAFTS, draft_id) if draft_id else None
    if not d:
        return None
    return {k: d.get(k) for k in ("id", "name", "year", "status", "by", "at", "base", "merged_at", "merged_by",
                                  "note", "changed_at")}


def drafts_meta(year: str) -> list[dict]:
    try:
        rows = _store().query(sch.DRAFTS, "year", "==", year)
    except StoreError:
        return []
    order = {"open": 0, "merged": 1, "set_aside": 2}
    return [draft_meta(d["id"]) for d in sorted(rows, key=lambda d: (order.get(d.get("status"), 3), d.get("at", "")))]


def _put_snapshot(key: str, snap: dict) -> None:
    me = sch._me()
    _store().put(sch.SETUP, key, {**{p: snap["setup"][p] for p in PARTS}, "year": sch.year_of(key),
                                  "updated_by": me["name"], "updated_at": _now()})
    _store().put(sch.STUDENTS, key, {"year": sch.year_of(key), "students": snap["students"], "updated_at": _now(),
                                     "updated_by": me["name"]})


# --- Comparing ---------------------------------------------------------------------------------------------


def _rule_key(r: dict) -> str:
    return f"{r.get('kind')}|{','.join(sorted(r.get('courses') or []))}"


def entities(snap: dict) -> dict[tuple, object]:
    """Everything in a setup and its students, by (part, key)."""
    out: dict[tuple, object] = {}
    st = snap.get("setup") or {}
    for part in PARTS:
        v = st.get(part)
        if part in ("options", "export"):
            out[(part, "")] = v or {}
            continue
        for item in v or []:
            if part == "rules":
                k = _rule_key(item)
            elif part == "pins":
                k = f"{item.get('course')}#{item.get('section')}"
            elif part == "templates":
                k = str(item.get("grade"))
            else:
                k = str(item.get("id"))
            out[(part, k)] = item
    for s in snap.get("students") or []:
        out[("students", str(s.get("id")))] = s
    return out


def _names(*snaps) -> dict:
    """Ids to names, from every snapshot compared, for readable values."""
    n = {"courses": {}, "teachers": {}, "blocks": {}, "rooms": {}}
    for snap in snaps:
        st = (snap or {}).get("setup") or {}
        for part in n:
            for item in st.get(part) or []:
                n[part][str(item.get("id"))] = item.get("name") or item.get("code") or str(item.get("id"))
    return n


def _label(part: str, key: str, item, names: dict) -> str:
    item = item or {}
    if part == "rules":
        kind = "Same block" if item.get("kind") == "same_block" else "Never in the same block"
        return f"{kind}: " + ", ".join(names["courses"].get(c, c) for c in item.get("courses") or [])
    if part == "pins":
        return f"{names['courses'].get(item.get('course'), item.get('course'))} section {item.get('section')}"
    if part == "templates":
        return f"Grade {item.get('grade')}"
    if part in ("options", "export"):
        return PART_LABELS[part]
    return str(item.get("name") or item.get("code") or key)


def _show(field: str, v, names: dict) -> str:
    """A value as a person would read it."""
    if v is None or v == "" or v == []:
        return "–"
    if isinstance(v, bool):
        return "yes" if v else "no"
    ref = {"teachers": "teachers", "staff": "teachers", "blocks": "blocks", "prefer_blocks": "blocks",
           "unavailable": "blocks", "prefer_free": "blocks", "rooms": "rooms", "courses": "courses",
           "block": "blocks", "teacher": "teachers", "room": "rooms", "home_room": "rooms", "course": "courses"}.get(field)
    if field == "requests" and isinstance(v, list):
        parts = []
        for q in v:
            name = names["courses"].get(q.get("course"), q.get("course"))
            alts = [names["courses"].get(a, a) for a in q.get("alternates") or []]
            parts.append(name + (" (elective)" if not q.get("required", True) else "")
                         + (f" or {', '.join(alts)}" if alts else ""))
        return "; ".join(parts) or "–"
    if ref and isinstance(v, list):
        return ", ".join(names[ref].get(str(x.get("id") if isinstance(x, dict) else x),
                                        str(x.get("id") if isinstance(x, dict) else x)) for x in v)
    if ref and isinstance(v, str):
        return names[ref].get(v, v)
    if isinstance(v, (list, dict)):
        return json.dumps(v, ensure_ascii=False)[:300]
    return str(v)


def _fields(a, b, names: dict) -> list[dict]:
    a, b = a or {}, b or {}
    if not isinstance(a, dict) or not isinstance(b, dict):
        return [{"field": "", "label": "", "a": _show("", a, names), "b": _show("", b, names)}]
    out = []
    for f in list(dict.fromkeys([*a.keys(), *b.keys()])):
        if f == "id" or a.get(f) == b.get(f) or _show(f, a.get(f), names) == _show(f, b.get(f), names):
            continue
        out.append({"field": f, "label": FIELD_LABELS.get(f, f.replace("_", " ").capitalize()),
                    "a": _show(f, a.get(f), names), "b": _show(f, b.get(f), names)})
    return out


def diff(a: dict, b: dict) -> list[dict]:
    """What's different from a to b: added, removed, changed (field by field)."""
    names = _names(a, b)
    ea, eb = entities(a), entities(b)
    out = []
    for k in list(dict.fromkeys([*ea.keys(), *eb.keys()])):
        va, vb = ea.get(k), eb.get(k)
        if va == vb:
            continue
        part, key = k
        kind = "added" if va is None else "removed" if vb is None else "changed"
        fields = _fields(va, vb, names) if kind == "changed" else []
        if kind == "changed" and not fields:
            continue   # nothing a person would see as different
        out.append({"part": part, "part_label": PART_LABELS[part], "key": key,
                    "label": _label(part, key, vb if vb is not None else va, names), "kind": kind,
                    "fields": fields})
    order = list(PART_LABELS)
    out.sort(key=lambda r: (order.index(r["part"]), r["label"].lower()))
    return out


def compare_builds(ra: dict, rb: dict, sa: dict | None, sb: dict | None) -> dict:
    """Two builds: totals, the sections that moved, the master grid with
    them marked, and the students whose schedule changed."""
    names = _names(sa, sb)
    res_a, res_b = ra.get("result") or {}, rb.get("result") or {}
    secs_a = {s["id"]: s for s in res_a.get("sections") or []}
    secs_b = {s["id"]: s for s in res_b.get("sections") or []}
    bname = lambda b: names["blocks"].get(str(b), str(b))  # noqa: E731
    # A build numbers each course's sections by block, so "Chemistry 2" in one
    # build may be "Chemistry 1" in the other. Pair each course's sections
    # first by block, then by teacher, then in order, and compare the pairs.
    pairs, b_to_a = [], {}
    for course in dict.fromkeys(x["course"] for x in [*secs_a.values(), *secs_b.values()]):
        left = [x for x in secs_a.values() if x["course"] == course]
        right = [x for x in secs_b.values() if x["course"] == course]
        for same in (lambda x, y: x["block"] == y["block"] and x["teacher"] == y["teacher"],
                     lambda x, y: x["block"] == y["block"], lambda x, y: x["teacher"] == y["teacher"], lambda x, y: True):
            for x in list(left):
                y = next((y for y in right if same(x, y)), None)
                if y:
                    pairs.append((x, y))
                    left.remove(x)
                    right.remove(y)
        pairs += [(x, None) for x in left] + [(None, y) for y in right]
    for x, y in pairs:
        if x and y:
            b_to_a[y["id"]] = x["id"]
    sections = []
    moved = set()
    show = lambda s: {"block": bname(s.get("block")), "teacher": s.get("teacher_name", ""),  # noqa: E731
                      "room": s.get("room_name", ""), "size": s.get("size", 0)} if s else None
    for x, y in pairs:
        if x and y:
            changed = [f for f in ("block", "teacher", "room") if x.get(f) != y.get(f)]
            if not changed:
                continue
        else:
            changed = ["added" if y else "removed"]
        z = x or y
        moved.update(i["id"] for i in (x, y) if i)
        sections.append({"id": z["id"], "label": f"{z.get('name', '')} {z.get('n', '')}".strip(), "changed": changed,
                         "a": show(x), "b": show(y)})
    sections.sort(key=lambda s: s["label"].lower())
    blocks = [b for b in ((sb or sa or {}).get("setup") or {}).get("blocks") or []]
    if not blocks:
        blocks = [{"id": b, "name": bname(b)} for b in dict.fromkeys(s["block"] for s in [*secs_a.values(), *secs_b.values()])]
    grid = []
    for b in blocks:
        cell = lambda secs: [{"id": s["id"], "label": f"{s.get('name', '')} {s.get('n', '')} · {s.get('teacher_name', '')}",  # noqa: E731
                              "moved": s["id"] in moved} for s in secs.values() if str(s.get("block")) == str(b["id"])]
        grid.append({"block": b.get("name") or b["id"], "a": cell(secs_a), "b": cell(secs_b)})
    who = {**(ra.get("students") or {}), **(rb.get("students") or {})}
    st_a, st_b = res_a.get("students") or {}, res_b.get("students") or {}
    changed_students = []
    for sid in list(dict.fromkeys([*st_a, *st_b])):
        x = set((st_a.get(sid) or {}).get("sections") or [])
        y = {b_to_a.get(i, "b:" + i) for i in (st_b.get(sid) or {}).get("sections") or []}
        if x != y:
            def label(ids):
                out = []
                for i in sorted(ids):
                    sec = secs_a.get(i) if not i.startswith("b:") else secs_b.get(i[2:])
                    sec = sec or {}
                    out.append(f"{sec.get('name', i)} {sec.get('n', '')} ({bname(sec.get('block'))})".strip())
                return out
            changed_students.append({"id": sid, "name": (who.get(sid) or {}).get("name", sid),
                                     "lost": label(x - y), "gained": label(y - x),
                                     "unmet_a": len((st_a.get(sid) or {}).get("unmet") or []),
                                     "unmet_b": len((st_b.get(sid) or {}).get("unmet") or [])})
    changed_students.sort(key=lambda s: s["name"].lower())
    labels = [("met", "Requests met"), ("alternates", "Met with an alternate"), ("unmet", "Not met"),
              ("unmet_required", "Required not met"), ("students_complete", "Students with everything"),
              ("sections", "Sections"), ("average_size", "Average class size")]
    stats = [{"label": label, "a": (res_a.get("stats") or {}).get(k), "b": (res_b.get("stats") or {}).get(k)}
             for k, label in labels]
    return {"stats": stats, "sections": sections, "grid": grid, "students": changed_students[:400],
            "students_changed": len(changed_students), "status": [res_a.get("status"), res_b.get("status")]}


def _resolve(year: str, ref: str) -> dict:
    """"main", "draft:<id>", "version:<id>" or "build:<id>" -> what it holds."""
    kind, _, ident = (ref or "main").partition(":")
    if kind == "main":
        return {"label": f"Main schedule ({year})", "snap": snapshot(year), "run": None, "ref": ref}
    if kind == "draft":
        d = _store().get(sch.DRAFTS, ident)
        if not d or d.get("year") != year:
            raise sch.Refusal(404, "That draft is gone.")
        return {"label": f"Draft “{d.get('name', '')}”", "snap": snapshot(f"{year}~{ident}"), "run": None, "ref": ref}
    if kind == "version":
        v = _store().get(VERSIONS, ident)
        if not v or v.get("year") != year:
            raise sch.Refusal(404, "That version is gone.")
        return {"label": f"Version of {v.get('at', '')[:16].replace('T', ' ')} UTC by {v.get('by', '')}",
                "snap": normalize(v.get("setup") or {}, v.get("students") or []), "run": None, "ref": ref}
    if kind == "build":
        r = _store().get(sch.RUNS, ident)
        if not r or r.get("year") != year:
            raise sch.Refusal(404, "That build is gone.")
        v = _store().get(VERSIONS, r.get("version") or "") if r.get("version") else None
        snap = normalize(v.get("setup") or {}, v.get("students") or []) if v else None
        return {"label": f"Build “{r.get('name', '')}”", "snap": snap, "run": r, "ref": ref}
    raise sch.Refusal(400, "Compare what?")


# --- Merging a draft back ------------------------------------------------------------------------------------


def merge_plan(draft: dict) -> dict:
    """Each of the draft's changes since it was made, with whether the main
    schedule changed the same thing meanwhile (a conflict)."""
    year = draft["year"]
    base_v = _store().get(VERSIONS, draft.get("base") or "")
    if not base_v:
        raise sch.Refusal(409, "The version this draft started from is gone, so it can't be merged line by line.")
    base = normalize(base_v.get("setup") or {}, base_v.get("students") or [])
    main, mine = snapshot(year), snapshot(f"{year}~{draft['id']}")
    names = _names(base, main, mine)
    eb, em, ed = entities(base), entities(main), entities(mine)
    rows = []
    for k in list(dict.fromkeys([*ed.keys(), *eb.keys()])):
        b, d, m = eb.get(k), ed.get(k), em.get(k)
        if d == b or m == d:
            continue  # the draft didn't change it, or the main schedule already has it
        part, key = k
        conflict = m != b and m != d
        kind = "added" if b is None else "removed" if d is None else "changed"
        rows.append({"id": f"{part}:{key}", "part": part, "part_label": PART_LABELS[part], "key": key,
                     "label": _label(part, key, d if d is not None else b, names), "kind": kind,
                     "conflict": conflict, "default": not conflict,
                     "draft": _fields(b, d, names) if kind == "changed" else [],
                     "main": (_fields(b, m, names) if b is not None and m is not None else
                              [{"field": "", "label": "", "a": "–", "b": "removed in the main schedule" if m is None
                                else "added in the main schedule"}]) if conflict else []})
    order = list(PART_LABELS)
    rows.sort(key=lambda r: (order.index(r["part"]), r["label"].lower()))
    return {"draft": draft_meta(draft["id"]), "rows": rows,
            "conflicts": sum(1 for r in rows if r["conflict"])}


def apply_merge(draft: dict, chosen: set[str]) -> int:
    """Put the chosen draft changes into the main schedule. Returns how many."""
    year = draft["year"]
    main, mine = snapshot(year), snapshot(f"{year}~{draft['id']}")
    ed, em = entities(mine), entities(main)
    plan = {r["id"]: r for r in merge_plan(draft)["rows"]}
    result = dict(em)
    n = 0
    for rid in chosen:
        if rid not in plan:
            continue
        part, _, key = rid.partition(":")
        k = (part, key)
        if k in ed:
            result[k] = ed[k]
        else:
            result.pop(k, None)
        n += 1
    # Back into parts, the main schedule's order first, then what's new in the draft's order.
    setup = {"year": year}
    for part in PARTS:
        if part in ("options", "export"):
            setup[part] = result.get((part, ""), main["setup"][part])
            continue
        keys = [k for k in em if k[0] == part] + [k for k in ed if k[0] == part and k not in em]
        setup[part] = [result[k] for k in dict.fromkeys(keys) if k in result]
    students = [result[k] for k in dict.fromkeys([*(k for k in em if k[0] == "students"),
                                                  *(k for k in ed if k[0] == "students")]) if k in result]
    # Clean as a save would: whatever points at something gone goes with it.
    clean = {"year": year, **{p: setup[p] for p in PARTS}}
    for part in PARTS:
        clean[part] = sch.clean_setup(part, setup[part], clean)
    students = [sch.clean_student(s, clean) for s in students]
    _put_snapshot(year, {"setup": {p: clean[p] for p in PARTS}, "students": students})
    record(year, f"Merged draft “{draft.get('name', '')}” ({n} change{'s' if n != 1 else ''})")
    return n


# --- Routes ---------------------------------------------------------------------------------------------------


@bp.route("/api/scheduler/versions")
@sch._guard
def versions():
    """Everything for the timeline: the year's versions, its drafts and
    theirs, and every build with the version it came from."""
    year = sch._year(request.args.get("year"))
    vs = sorted(_store().query(VERSIONS, "year", "==", year), key=lambda v: v.get("ts", 0))
    runs = sorted(_store().query(sch.RUNS, "year", "==", year), key=lambda r: r.get("at", ""))
    heads = {}
    for key in {year, *(f"{year}~{d['id']}" for d in drafts_meta(year))}:
        h = _store().get(HEADS, key)
        if h:
            heads[key] = h.get("version")
    return jsonify({"year": year, "versions": [_meta(v) for v in vs], "drafts": drafts_meta(year),
                    "builds": [{**sch._run_meta(r), "space": sch._space_of(r)} for r in runs], "heads": heads})


@bp.route("/api/scheduler/versions/<vid>/restore", methods=["POST"])
@sch._guard
def restore(vid):
    v = _store().get(VERSIONS, vid)
    if not v:
        raise sch.Refusal(404, "That version is gone.")
    key = v["key"]
    sch._writable(key)
    _put_snapshot(key, {"setup": {p: (v.get("setup") or {}).get(p, sch._setup(key)[p]) for p in PARTS},
                        "students": v.get("students") or []})
    record(key, f"Restored the version of {v.get('at', '')[:16].replace('T', ' ')} UTC ({v.get('by', '')})")
    return jsonify({**sch._payload(key), "message": "Restored. The version before is kept, so this can be undone too."})


@bp.route("/api/scheduler/drafts", methods=["POST"])
@sch._guard
def new_draft():
    body = request.get_json(silent=True) or {}
    year = sch._year(body.get("year"))
    name = sch._text(body.get("name"), 80)
    if not name:
        raise sch.Refusal(400, "Name the draft: what it's trying (“Chem in Block 3”, say).")
    src = str(body.get("from") or "")
    if src:
        v = _store().get(VERSIONS, src)
        if not v or v.get("key") != year:
            raise sch.Refusal(404, "Start a draft from one of the main schedule's versions.")
        _store().update(VERSIONS, src, lambda d: {**d, "kept": True})
        base, snap = src, {"setup": v.get("setup") or {}, "students": v.get("students") or []}
    else:
        base, snap = keep_head(year), snapshot(year)
    me = sch._me()
    draft_id = new_id()
    doc = {"year": year, "name": name, "status": "open", "by": me["name"], "by_id": me["id"], "at": _now(),
           "base": base, "note": sch._text(body.get("note"), 300)}
    _store().put(sch.DRAFTS, draft_id, doc)
    key = f"{year}~{draft_id}"
    _put_snapshot(key, {"setup": {p: snap["setup"].get(p, sch._setup(year)[p]) for p in PARTS},
                        "students": snap["students"]})
    record(key, "Draft started")
    keep_head(key)   # the copy as it started stays a version of its own
    return jsonify({**sch._payload(key), "message": f"Draft “{name}” made. Changes here don't touch the main schedule."})


@bp.route("/api/scheduler/drafts/<draft_id>", methods=["POST"])
@sch._guard
def update_draft(draft_id):
    """Rename, set aside, or reopen a draft. Nothing is ever deleted."""
    d = _store().get(sch.DRAFTS, draft_id)
    if not d:
        raise sch.Refusal(404, "That draft is gone.")
    body = request.get_json(silent=True) or {}

    def change(doc):
        if "name" in body and sch._text(body.get("name"), 80):
            doc["name"] = sch._text(body.get("name"), 80)
        if body.get("status") in ("open", "set_aside"):
            doc["status"] = body["status"]
        if "note" in body:
            doc["note"] = sch._text(body.get("note"), 300)
        doc["changed_at"] = _now()
        return doc

    _store().update(sch.DRAFTS, draft_id, change)
    return jsonify({"drafts": drafts_meta(d["year"])})


@bp.route("/api/scheduler/compare")
@sch._guard
def compare():
    year = sch._year(request.args.get("year"))
    a, b = _resolve(year, request.args.get("a", "main")), _resolve(year, request.args.get("b", "main"))
    out = {"a": {"label": a["label"], "ref": a["ref"]}, "b": {"label": b["label"], "ref": b["ref"]}}
    if a["snap"] is not None and b["snap"] is not None:
        out["changes"] = diff(a["snap"], b["snap"])
    else:
        out["changes"] = None   # a build from before versions were kept
    if a["run"] and b["run"]:
        out["builds"] = compare_builds(a["run"], b["run"], a["snap"], b["snap"])
    return jsonify(out)


@bp.route("/api/scheduler/drafts/<draft_id>/merge", methods=["GET", "POST"])
@sch._guard
def merge(draft_id):
    d = _store().get(sch.DRAFTS, draft_id)
    if not d:
        raise sch.Refusal(404, "That draft is gone.")
    d["id"] = draft_id
    if request.method == "GET":
        return jsonify(merge_plan(d))
    if d.get("status") != "open":
        raise sch.Refusal(409, "Only an open draft can be merged. Reopen it first.")
    body = request.get_json(silent=True) or {}
    chosen = {str(x) for x in body.get("rows") or []}
    if not chosen:
        raise sch.Refusal(400, "Tick the changes to bring into the main schedule.")
    n = apply_merge(d, chosen)
    me = sch._me()
    keep_open = bool(body.get("keep_open"))

    def change(doc):
        doc.update(merged_at=_now(), merged_by=me["name"], changed_at=_now())
        if not keep_open:
            doc["status"] = "merged"
        return doc

    _store().update(sch.DRAFTS, draft_id, change)
    from . import settings_store

    settings_store.record("scheduler", f"Scheduler {d['year']}: merged draft “{d.get('name', '')}” ({n} changes)")
    return jsonify({**sch._payload(d["year"]),
                    "message": f"Merged {n} change{'s' if n != 1 else ''} into the main schedule. "
                               "The version before is kept under Versions, so this can be undone."})
