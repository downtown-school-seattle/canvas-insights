"""Advisory planner: who advises whom next year, worked out on a board.

At schools like DTS an advisory is one grade, and a student keeps the same
advisor all the way through. So most of next year's plan is this year's,
moved up a grade; the work is placing the new students, and the occasional
change when an advisor leaves or a pairing isn't working. The planner starts
from Insights' advisees (Settings → 4-year planner), adds the new students
New students from Ravenna expects for that year, and lets the people doing
the pairings drag students between advisories, grade by grade, while it
shows each group's size against a target, how many are new, how many have a
support plan, who would change advisor, and any pair the school wants kept
apart or together.

Nothing is changed anywhere else. When the pairings are done it makes the
file Blackbaud's Advisory Enrollment import takes (Core → System tools →
Data import → Advisory Groups, by host ID), a list of each advisory's
advisors for setting them on the sections, and a list of who changes
advisor, for telling families.

Who: Insights admins and the people named for it (Settings → Who handles
what), such as the director of student support and the head of school.
Stored: for each school year, the advisories (advisors, grade, section
identifier), which advisory each student is placed in (by their Canvas or
Ravenna ID), the pairs to keep apart or together (no reasons), the target
size and the import settings. Names, grades and support come from the rest
of Insights each time; a student's support plan or accommodations show only
as a count and a marker, never what they are.
"""

from __future__ import annotations

import csv
import io
import re
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

from flask import Blueprint, Response, current_app, jsonify, render_template, request, session

from . import settings_store as ss
from .store import StoreError, new_id

bp = Blueprint("advisory", __name__)

LIST = "advisory"                   # the people list on the Settings page
PLANS = "advisory_plans"            # one document per school year ("2027-28")
CONFIG = ("app_meta", "advisory")
MAX_GROUPS = 80
MAX_PAIRS = 300
KINDS = {"apart": "Keep apart", "together": "Keep together"}


class Refusal(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def _store():
    return current_app.extensions["request_store"]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _today() -> date:
    return datetime.now(ZoneInfo(ss.school().timezone)).date()


def _me() -> str:
    return (session.get("user") or {}).get("name", "")


def can_use() -> bool:
    if not (session.get("user") and session.get("desk")) or session.get("student"):
        return False
    return ss.is_admin() or ss.my_id() in ss.editor_ids(LIST)


# --- Settings and years ---------------------------------------------------------------------------


def config() -> dict:
    return {"target": 12, "duration": "Year", "level": "Upper School", "course_code": "ADV-{grade}",
            **(_store().get(*CONFIG) or {})}


def save_config(body: dict) -> dict:
    cfg = config()
    if "target" in body:
        try:
            cfg["target"] = max(1, min(40, int(body["target"])))
        except (TypeError, ValueError):
            raise Refusal(400, "The target size is a whole number.")
    for k, limit in (("duration", 60), ("level", 80), ("course_code", 40)):
        if k in body:
            v = str(body.get(k) or "").strip()[:limit]
            if not v:
                raise Refusal(400, "Fill in each of Blackbaud's words.")
            cfg[k] = v
    _store().put(*CONFIG, cfg)
    return cfg


def years(today: date | None = None) -> list[str]:
    """This school year and next: next is where the planning happens; this one is for a change mid-year."""
    from .planner import year_label, year_of

    this = year_of(today or _today())
    return [year_label(this + 1), year_label(this)]


def _label(value) -> str:
    v = str(value or "")
    if v not in years():
        raise Refusal(400, "Choose this school year or next.")
    return v


# --- Who's in the plan ----------------------------------------------------------------------------


def _support_ids() -> set[int]:
    """Students with a support plan or accommodations: an open academic support plan, or a differentiation tag
    the school counts as an accommodation (Settings → Requests). Only ever shown as a marker and a count."""
    from . import accommodation_tags, eap

    store = _store()
    out: set[int] = set()
    mapped = {k for k, _, _a in (ss.school().accommodation_tags or [])}
    if mapped:
        try:
            doc = store.get(accommodation_tags.COLLECTION, accommodation_tags.HOLDERS) or {}
        except StoreError:
            doc = {}
        for sid, keys in (doc.get("students") or {}).items():
            if str(sid).lstrip("-").isdigit() and any(k in mapped for k in keys or []):
                out.add(int(sid))
    try:
        for d in store.all(eap.CASES):
            if d.get("status") != "closed" and d.get("student_id"):
                out.add(int(d["student_id"]))
    except StoreError:
        pass
    return out


def roster(label: str) -> dict[str, dict]:
    """Everyone in that school year, by key: current students ("c:<Canvas ID>") in the grade they'll be in, and
    the new students Ravenna expects for that year ("r:<Ravenna ID>")."""
    from . import planner

    first = int(label[:4])
    spring = first + 1                      # a class of `spring` is in grade 12 that year
    support = _support_ids()
    advisees = planner.advisees()
    out: dict[str, dict] = {}
    for s in planner._current_students():
        if not s.get("class_of"):
            continue
        grade = 12 - (int(s["class_of"]) - spring)
        if not 1 <= grade <= 12:            # graduated by then
            continue
        out[f"c:{s['id']}"] = {"key": f"c:{s['id']}", "name": s["name"], "grade": grade, "new": False,
                               "advisors_now": [a["id"] for a in advisees.get(str(s["id"])) or []],
                               "support": s["id"] in support, "canvas_id": s["id"]}
    try:
        from . import admits

        if admits.incoming_by_grade(label) is not None:
            for r in admits.coming():
                if r.get("grade_n"):
                    out[f"r:{r['ravenna_id']}"] = {"key": f"r:{r['ravenna_id']}", "name": r["name"], "grade": int(r["grade_n"]),
                                                   "new": True, "advisors_now": [], "support": False,
                                                   "host_id": r.get("host_id", "")}
    except Exception:  # noqa: BLE001 - Ravenna not set up: current students only
        pass
    return out


def advisors() -> dict[int, str]:
    """The people who can advise: the Advisors list on the Settings page (4-year planner)."""
    from . import planner

    return {p["id"]: p["name"] for p in planner._advisor_list()}


# --- The plan -------------------------------------------------------------------------------------


def _empty() -> dict:
    return {"groups": [], "placed": {}, "pairs": [], "history": []}


def plan(label: str) -> dict:
    return {**_empty(), **(_store().get(PLANS, label) or {})}


def _section_for(names: list[str], grade: int) -> str:
    last = (names[0].split(" ")[-1] if names and names[0] else "Advisory")
    return re.sub(r"[^A-Za-z0-9 \-]", "", f"{last} {grade}")[:40].strip() or f"Advisory {grade}"


def start(label: str, by: str) -> dict:
    """The plan's first version: this year's advisories moved up a grade, and everyone new to place."""
    people = roster(label)
    names = advisors()
    groups: dict[tuple, dict] = {}
    placed: dict[str, str] = {}
    for s in sorted(people.values(), key=lambda s: s["name"].lower()):
        ids = sorted(i for i in s["advisors_now"] if i in names) or sorted(s["advisors_now"])
        if not ids:
            continue
        key = (tuple(ids), s["grade"])
        if key not in groups:
            groups[key] = {"id": new_id()[:12], "advisors": list(ids), "grade": s["grade"],
                           "section": _section_for([names.get(i, "") for i in ids], s["grade"])}
        placed[s["key"]] = groups[key]["id"]
    doc = {**_empty(), "groups": sorted(groups.values(), key=lambda g: (g["grade"], g["section"])), "placed": placed,
           "started_at": _now(), "started_by": by,
           "history": [{"at": _now(), "by": by, "what": f"Started from this year's advisories ({len(groups)} groups)"}]}
    _store().put(PLANS, label, doc)
    return doc


def _change(label: str, fn, what: str, by: str) -> dict:
    doc = plan(label)
    fn(doc)
    doc["history"] = (doc.get("history") or [])[-99:] + [{"at": _now(), "by": by, "what": what}]
    doc["updated_at"], doc["updated_by"] = _now(), by
    _store().put(PLANS, label, doc)
    return doc


def _group(doc: dict, gid) -> dict:
    g = next((g for g in doc["groups"] if g["id"] == str(gid)), None)
    if not g:
        raise Refusal(404, "That advisory isn't in this plan any more. Reload the page.")
    return g


def _advisor_ids(value) -> list[int]:
    names = advisors()
    try:
        ids = sorted({int(x) for x in value or []})
    except (TypeError, ValueError):
        raise Refusal(400, "Choose the advisors from the list.")
    if not ids or len(ids) > 3:
        raise Refusal(400, "An advisory has one to three advisors.")
    if any(i not in names for i in ids):
        raise Refusal(400, "Choose advisors from the Advisors list (Settings → 4-year planner).")
    return ids


def apply(label: str, body: dict, by: str) -> dict:
    """One change to the plan, from the board."""
    people = roster(label)
    if body.get("start"):
        if plan(label)["groups"] and not body.get("again"):
            raise Refusal(409, "This year already has a plan. Start again only if you mean to replace it.")
        return start(label, by)
    if "move" in body:
        m = body["move"] or {}
        keys = [str(k) for k in (m.get("keys") or [m.get("key")]) if k][:60]
        if not keys or any(k not in people for k in keys):
            raise Refusal(400, "Choose students in this year's plan.")
        to = m.get("group")

        def move(doc):
            if to:
                g = _group(doc, to)
                if any(people[k]["grade"] != g["grade"] for k in keys):
                    raise Refusal(400, "Advisories are one grade: move a student within their grade.")
                for k in keys:
                    doc["placed"][k] = g["id"]
            else:
                for k in keys:
                    doc["placed"].pop(k, None)
        # No names in the history: the plan keeps students only by ID.
        who = "a student" if len(keys) == 1 else f"{len(keys)} students"
        where = next((g["section"] for g in plan(label)["groups"] if g["id"] == str(to)), "an advisory") if to else ""
        return _change(label, move, f"Moved {who} " + (f"to {where}" if to else "out of their advisory"), by)
    if "group_add" in body:
        a = body["group_add"] or {}
        ids = _advisor_ids(a.get("advisors"))
        try:
            grade = int(a.get("grade"))
        except (TypeError, ValueError):
            raise Refusal(400, "Choose the grade.")
        names = advisors()

        def add(doc):  # noqa: E306
            if len(doc["groups"]) >= MAX_GROUPS:
                raise Refusal(400, "That's as many advisories as a plan holds.")
            doc["groups"].append({"id": new_id()[:12], "advisors": ids, "grade": grade,
                                  "section": str(a.get("section") or "").strip()[:40] or _section_for([names[i] for i in ids], grade)})
        return _change(label, add, f"Added an advisory for {', '.join(names[i] for i in ids)}", by)
    if "group_update" in body:
        u = body["group_update"] or {}

        def upd(doc):
            g = _group(doc, u.get("id"))
            if "advisors" in u:
                g["advisors"] = _advisor_ids(u["advisors"])
            if "section" in u:
                sec = str(u.get("section") or "").strip()[:40]
                if not sec:
                    raise Refusal(400, "Give the advisory a section name.")
                g["section"] = sec
        return _change(label, upd, "Changed an advisory", by)
    if "group_remove" in body:
        def rm(doc):
            g = _group(doc, body["group_remove"])
            if any(v == g["id"] and k in people for k, v in doc["placed"].items()):
                raise Refusal(409, "Move its students first: only an empty advisory can be taken away.")
            doc["groups"] = [x for x in doc["groups"] if x["id"] != g["id"]]
            doc["placed"] = {k: v for k, v in doc["placed"].items() if v != g["id"]}
        return _change(label, rm, "Took away an advisory", by)
    if "pair_add" in body:
        p = body["pair_add"] or {}
        a, b, kind = str(p.get("a") or ""), str(p.get("b") or ""), p.get("kind")
        if kind not in KINDS or a == b or a not in people or b not in people:
            raise Refusal(400, "Choose two students and whether to keep them apart or together.")
        if people[a]["grade"] != people[b]["grade"]:
            raise Refusal(400, "Advisories are one grade, so only students in the same grade can be paired.")

        def pair(doc):
            pairs = [x for x in doc["pairs"] if {x["a"], x["b"]} != {a, b}]
            if len(pairs) >= MAX_PAIRS:
                raise Refusal(400, "That's as many pairs as a plan holds.")
            doc["pairs"] = pairs + [{"a": a, "b": b, "kind": kind}]
        return _change(label, pair, f"{KINDS[kind]}: a pair in grade {people[a]['grade']}", by)
    if "pair_remove" in body:
        a, b = (str(x) for x in (body["pair_remove"] or ["", ""])[:2])
        return _change(label, lambda doc: doc.__setitem__("pairs", [x for x in doc["pairs"] if {x["a"], x["b"]} != {a, b}]),
                       "Took off a pair", by)
    if "place_new" in body:
        try:
            grade = int(body["place_new"])
        except (TypeError, ValueError):
            raise Refusal(400, "Choose the grade.")
        made = suggest(plan(label), people, grade, config()["target"])
        if not made:
            raise Refusal(409, "Every student in this grade has an advisory, or there's no advisory to put them in.")
        return _change(label, lambda doc: doc["placed"].update(made),
                       f"Placed {len(made)} student{'s' if len(made) != 1 else ''} in grade {grade}", by)
    raise Refusal(400, "Nothing to change.")


def suggest(doc: dict, people: dict[str, dict], grade: int, target: int) -> dict[str, str]:
    """Where to put the grade's unplaced students: support plans first, each into the advisory where they keep
    groups level (size, then support plans, then new students), never with someone they're to be kept apart
    from, and with someone they're to be kept together with where that's possible."""
    groups = [g for g in doc["groups"] if g["grade"] == grade]
    if not groups:
        return {}
    placed = {k: v for k, v in doc["placed"].items() if k in people}
    members: dict[str, list[str]] = {g["id"]: [k for k, v in placed.items() if v == g["id"]] for g in groups}
    apart = [(p["a"], p["b"]) for p in doc["pairs"] if p["kind"] == "apart"]
    together = [(p["a"], p["b"]) for p in doc["pairs"] if p["kind"] == "together"]
    todo = sorted((s for s in people.values() if s["grade"] == grade and s["key"] not in placed),
                  key=lambda s: (not s["support"], s["name"].lower()))
    out: dict[str, str] = {}
    for s in todo:
        k = s["key"]
        friend = next((b if a == k else a for a, b in together if k in (a, b) and (b if a == k else a) in placed), None)
        if friend:
            out[k] = placed[k] = placed[friend]
            members[placed[k]].append(k)
            continue

        def cost(g):
            ms = members[g["id"]]
            if any((k == a and b in ms) or (k == b and a in ms) for a, b in apart):
                return None
            return (len(ms) >= target, sum(people[m]["support"] for m in ms) if s["support"] else 0,
                    sum(people[m]["new"] for m in ms), len(ms))
        options = [(cost(g), g["id"]) for g in groups]
        options = [(c, gid) for c, gid in options if c is not None]
        if not options:
            continue
        gid = min(options)[1]
        out[k] = placed[k] = gid
        members[gid].append(k)
    return out


# --- What the board shows -------------------------------------------------------------------------


def view(label: str) -> dict:
    cfg = config()
    people = roster(label)
    names = advisors()
    doc = plan(label)
    gid_of = {k: v for k, v in doc["placed"].items() if k in people}
    groups = []
    for g in sorted(doc["groups"], key=lambda g: (g["grade"], g["section"].lower())):
        ms = sorted((people[k] for k, v in gid_of.items() if v == g["id"]), key=lambda s: s["name"].lower())
        groups.append({**g, "advisor_names": [names.get(i, "Someone no longer on the Advisors list") for i in g["advisors"]],
                       "students": [s["key"] for s in ms], "size": len(ms), "new": sum(s["new"] for s in ms),
                       "support": sum(s["support"] for s in ms)})
    by_id = {g["id"]: g for g in groups}
    # Pairs the plan doesn't keep, and returning students who'd change advisor.
    pairs = []
    for p in doc["pairs"]:
        if p["a"] not in people or p["b"] not in people:
            continue
        ga, gb = gid_of.get(p["a"]), gid_of.get(p["b"])
        broken = (p["kind"] == "apart" and ga and ga == gb) or (p["kind"] == "together" and ga and gb and ga != gb)
        pairs.append({**p, "names": [people[p["a"]]["name"], people[p["b"]]["name"]], "grade": people[p["a"]]["grade"],
                      "broken": bool(broken)})
    students = []
    for s in people.values():
        g = by_id.get(gid_of.get(s["key"], ""))
        moves = bool(g and s["advisors_now"] and set(s["advisors_now"]) != set(g["advisors"]))
        students.append({k: s[k] for k in ("key", "name", "grade", "new", "support")} | {
            "group": g["id"] if g else None, "moves": moves,
            "advisors_now": [names.get(i, "") for i in s["advisors_now"]],
            "pairs": [{"with": q["names"][1] if q["a"] == s["key"] else q["names"][0], "kind": q["kind"], "broken": q["broken"]}
                      for q in pairs if s["key"] in (q["a"], q["b"])]})
    grades = sorted({s["grade"] for s in people.values()} | {g["grade"] for g in groups})
    summary = {}
    for gr in grades:
        gs = [g for g in groups if g["grade"] == gr]
        summary[str(gr)] = {"students": sum(1 for s in people.values() if s["grade"] == gr),
                            "unplaced": sum(1 for s in people.values() if s["grade"] == gr and s["key"] not in gid_of),
                            "groups": len(gs), "over": sum(1 for g in gs if g["size"] > cfg["target"]),
                            "broken": sum(1 for p in pairs if p["grade"] == gr and p["broken"]),
                            "moves": sum(1 for s in students if s["grade"] == gr and s["moves"])}
    return {"year": label, "years": years(), "config": cfg, "started": bool(doc["groups"] or doc.get("started_at")),
            "groups": groups, "students": sorted(students, key=lambda s: s["name"].lower()), "pairs": pairs,
            "grades": grades, "summary": summary, "advisors": [{"id": i, "name": n} for i, n in sorted(names.items(), key=lambda x: x[1].lower())],
            "ravenna": any(s["new"] for s in people.values()), "kinds": KINDS,
            "history": list(reversed(doc.get("history") or []))[:15], "updated_at": doc.get("updated_at") or doc.get("started_at"),
            "updated_by": doc.get("updated_by") or doc.get("started_by")}


# --- Files ----------------------------------------------------------------------------------------


ENROLLMENT_COLUMNS = ["host_id", "school_year_label", "this_duration", "level_description", "course_code", "section_identifier"]


def files(label: str, which: str) -> tuple[str, list[list], dict]:
    """(file name, rows with the header first, notes) for one download."""
    cfg = config()
    v = view(label)
    people = roster(label)
    by_id = {g["id"]: g for g in v["groups"]}
    first = int(label[:4])
    year = f"{first} - {first + 1}"
    notes: dict = {}
    if which == "enrollment":
        ids: dict[int, str] = {}
        if any(k.startswith("c:") for k in people):
            from .scheduler import _canvas_sis_ids

            ids = _canvas_sis_ids()
        rows, missing = [ENROLLMENT_COLUMNS], []
        for s in v["students"]:
            g = by_id.get(s["group"] or "")
            if not g:
                continue
            p = people[s["key"]]
            hid = p.get("host_id") or (ids.get(p["canvas_id"], "") if p.get("canvas_id") else "")
            if not hid:
                missing.append(s["name"])
                continue
            rows.append([hid, year, cfg["duration"], cfg["level"], cfg["course_code"].replace("{grade}", str(g["grade"])), g["section"]])
        notes["missing"] = missing
        return f"advisory-enrollment-{label}.csv", rows, notes
    if which == "advisors":
        rows = [["section_identifier", "grade", "course_code", "advisors", "students"]]
        for g in v["groups"]:
            rows.append([g["section"], g["grade"], cfg["course_code"].replace("{grade}", str(g["grade"])),
                         "; ".join(g["advisor_names"]), g["size"]])
        return f"advisory-advisors-{label}.csv", rows, notes
    if which == "changes":
        rows = [["student", "grade", "advisor this year", "advisor next year", "advisory"]]
        for s in v["students"]:
            g = by_id.get(s["group"] or "")
            if s["moves"] and g:
                rows.append([s["name"], s["grade"], "; ".join(s["advisors_now"]), "; ".join(g["advisor_names"]), g["section"]])
        return f"advisory-changes-{label}.csv", rows, notes
    raise Refusal(400, "Which file?")


# --- Routes ---------------------------------------------------------------------------------------


def _guard(write: bool = False):
    from .desk import _csrf_ok

    if not can_use():
        return jsonify({"error": "forbidden", "message": "For Insights admins and the people named for advisory planning."}), 403
    if write and not _csrf_ok():
        return jsonify({"error": "csrf", "message": "Reload the page and try again."}), 400
    return None


@bp.route("/advisory")
def page():
    from . import spa

    if not can_use():
        return render_template("message.html", title="Advisory planner",
                               message="For Insights admins and the people named for advisory planning."), 403
    return spa.page("advisory", "Advisory planner") or render_template(
        "message.html", title="Advisory planner", message="This page needs Insights' new look, which isn't built on this copy."), 200


@bp.route("/api/advisory", methods=["GET", "POST"])
def api():
    refused = _guard(write=request.method == "POST")
    if refused:
        return refused
    try:
        if request.method == "GET":
            return jsonify(view(_label(request.args.get("year") or years()[0])))
        body = request.get_json(silent=True) or {}
        label = _label(body.get("year") or years()[0])
        if "config" in body:
            save_config(body["config"] or {})
        else:
            apply(label, body, _me())
        return jsonify(view(label))
    except Refusal as e:
        return jsonify({"error": "advisory", "message": e.message}), e.status
    except StoreError:
        return jsonify({"error": "store", "message": "Couldn't save just now. Try again in a minute."}), 503


@bp.route("/api/advisory/export.csv")
def export():
    refused = _guard()
    if refused:
        return refused
    from .cells import safe_row

    try:
        name, rows, notes = files(_label(request.args.get("year") or years()[0]), request.args.get("file", ""))
    except Refusal as e:
        return jsonify({"error": "advisory", "message": e.message}), e.status
    buf = io.StringIO()
    csv.writer(buf).writerows(safe_row(r) for r in rows)
    headers = {"Content-Disposition": f"attachment; filename={name}", "Cache-Control": "no-store"}
    if notes.get("missing"):
        headers["X-Missing-IDs"] = str(len(notes["missing"]))
    ss.record("admins", f"Advisory planner: downloaded {name} ({_me()})")
    return Response(buf.getvalue(), mimetype="text/csv", headers=headers)


@bp.route("/api/advisory/missing")
def missing():
    """Placed students with no Blackbaud ID, so the enrollment file would leave them out."""
    refused = _guard()
    if refused:
        return refused
    try:
        _, _, notes = files(_label(request.args.get("year") or years()[0]), "enrollment")
    except Refusal as e:
        return jsonify({"error": "advisory", "message": e.message}), e.status
    return jsonify({"missing": notes.get("missing") or []})
