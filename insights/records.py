"""Academic records: the graduation audit, next year's course requests, and
academic standing, for the registrar and the academic dean.

Grades come from Blackbaud. Its School API only lets students and parents
read grades through the grade endpoints, so the school builds **advanced
lists** in Blackbaud (Reporting → Manage lists) and Insights reads them with
the school's Blackbaud connection (`GET /v1/lists/advanced/{id}`):

* a **transcript list**: each student's courses with the grade and credit
  they earned, for the graduation audit;
* a **grades list**: each student's grades for a grading period, for
  academic standing (honor roll, probation, students to watch).

Columns are found by their names (email, course code, grade, credits,
term...), and can be chosen by hand. **Insights never stores grades**: a
list is read when someone runs the audit or the standing lists, the result
is shown to them, and only when and by whom it was run is kept.

* **Graduation audit**: each current student's 4-year plan counted again
  with Blackbaud's grades instead of Canvas enrollments: a course Blackbaud
  shows as failed, withdrawn or without credit stops counting, Blackbaud's
  credit amounts are used, and credit Blackbaud has that Canvas doesn't
  (transfer, summer) is added. Students short of a requirement are listed,
  with what differs from the planner's own count.
* **Course requests**: a window for next year's plans (opens, closes), the
  deadline shown to students on their plan and Home, where every student's
  plan stands, a reminder to those who haven't sent theirs, and a CSV.
* **Academic standing**: for one grading period, the school's rules (GPA
  and lowest grade for honors and high honors, failing grades and grades
  below a line for probation and the watch list), applied to the grades
  list.

Who: Insights admins, the people named for the 4-year planner, Arrivals and
exits, and Academic support.
"""

from __future__ import annotations

import csv
import io
import re
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

from flask import Blueprint, Response, current_app, jsonify, render_template, request, session

from . import settings_store as ss
from .store import StoreError

bp = Blueprint("records", __name__)

CONFIG = ("app_meta", "records")
SCALE = {"A+": 4.0, "A": 4.0, "A-": 3.7, "B+": 3.3, "B": 3.0, "B-": 2.7, "C+": 2.3, "C": 2.0, "C-": 1.7,
         "D+": 1.3, "D": 1.0, "D-": 0.7, "F": 0.0}
DEFAULTS = {
    "transcript": {"list_id": 0, "name": "", "columns": {}},
    "grades": {"list_id": 0, "name": "", "columns": {}},
    "failing": ["F", "NC", "W", "WF", "I", "E"],
    "standing": {
        "high_honors": {"on": True, "min_gpa": 3.85, "lowest": "B+"},
        "honors": {"on": True, "min_gpa": 3.5, "lowest": "B"},
        "probation": {"on": True, "failing": 1, "below": "C-", "below_count": 2, "max_gpa": 2.0},
        "watch": {"on": True, "below": "C", "below_count": 1},
    },
    "requests": {"year": "", "opens": "", "closes": "", "note": ""},
}
COLUMNS = {
    # what -> words that name it (lowercase letters only), most specific first
    "email": ("email", "emailaddress"),
    "student_id": ("hostid", "userid", "studentid", "studentuserid", "id"),
    "name": ("studentname", "name", "fullname", "lastnamefirstname"),
    "first": ("firstname", "preferredname", "nickname"),
    "last": ("lastname", "surname"),
    "code": ("coursecode", "courseid", "code", "coursenumber"),
    "course": ("coursetitle", "coursename", "course", "offering", "section"),
    "grade": ("finalgrade", "lettergrade", "transcriptgrade", "grade", "mark", "cumulativegrade"),
    "credits": ("creditsearned", "earnedcredits", "credits", "credit", "credithours"),
    "term": ("markingperiod", "gradingperiod", "term", "termname", "duration", "gradeplan"),
    "year": ("schoolyear", "year", "academicyear"),
}


class Refusal(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def _store():
    return current_app.extensions["request_store"]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _today() -> date:
    return datetime.now(ZoneInfo(ss.school().timezone)).date()


def _me() -> dict:
    u = session.get("user") or {}
    uid = str(u.get("canvas_user_id") or "")
    return {"id": int(uid) if uid.isdigit() else 0, "name": u.get("name", "")}


def can_use() -> bool:
    if not (session.get("user") and session.get("desk")) or session.get("student"):
        return False
    me = _me()["id"]
    return ss.is_admin() or (me > 0 and (me in ss.editor_ids("planner") or me in ss.editor_ids("transitions")
                                         or me in ss.editor_ids("eap")))


def config() -> dict:
    try:
        doc = _store().get(*CONFIG) or {}
    except StoreError:
        doc = {}
    out = {}
    for k, v in DEFAULTS.items():
        if isinstance(v, dict):
            out[k] = {**v, **(doc.get(k) or {})}
        else:
            out[k] = doc.get(k, v)
    out["standing"] = {k: {**DEFAULTS["standing"][k], **((doc.get("standing") or {}).get(k) or {})} for k in DEFAULTS["standing"]}
    if not out["requests"]["year"]:
        from .planner import year_label, year_of

        out["requests"]["year"] = year_label(year_of(_today()) + 1)
    out["last_audit"] = doc.get("last_audit") or {}
    out["last_standing"] = doc.get("last_standing") or {}
    return out


def _save(changes: dict) -> dict:
    if _store().get(*CONFIG) is None:
        _store().put(*CONFIG, {})
    _store().update(*CONFIG, lambda d: {**d, **changes})
    return config()


# --- Reading Blackbaud's advanced lists -------------------------------------------------


def _key(name: str) -> str:
    return re.sub(r"[^a-z]", "", (name or "").lower())


def list_rows(list_id: int) -> list[dict]:
    """Every row of a Blackbaud advanced list, as {column name: value}."""
    from . import blackbaud as bb

    r = bb.reader()
    out = []
    for page in range(1, 51):
        body = r.read(f"/v1/lists/advanced/{int(list_id)}", {"page": page})
        rows = ((body or {}).get("results") or {}).get("rows") if isinstance(body, dict) else body
        rows = rows or []
        for row in rows:
            if isinstance(row, dict) and isinstance(row.get("columns"), list):
                out.append({str(c.get("name") or ""): c.get("value") for c in row["columns"] if isinstance(c, dict)})
            elif isinstance(row, dict):
                out.append(row)
        if len(rows) < 1000:
            break
    return out


def lists_available() -> list[dict]:
    from . import blackbaud as bb

    out = []
    for item in bb.reader().values("/v1/lists"):
        if item.get("id") is None:
            continue
        out.append({"id": int(item["id"]), "name": str(item.get("name") or ""), "category": str(item.get("category") or ""),
                    "type": str(item.get("type") or "")})
    return sorted(out, key=lambda x: (x["category"].lower(), x["name"].lower()))


def detect(names: list[str], chosen: dict | None = None) -> dict:
    """Which column holds what, from the column names (and any chosen by hand)."""
    chosen = chosen or {}
    keys = {n: _key(n) for n in names}
    not_a_grade = ("level", "graduat", "gradyear", "gradplan", "gradelevel")
    out: dict[str, str] = {}
    for what, words in COLUMNS.items():
        if chosen.get(what) in names:
            out[what] = chosen[what]
            continue
        taken = set(out.values())

        def ok(n):
            return n not in taken and not (what == "grade" and any(x in keys[n] for x in not_a_grade))

        hit = next((n for w in words for n in names if keys[n] == w and ok(n)), None)
        if hit is None and what not in ("student_id", "name"):
            hit = next((n for w in words for n in names if w in keys[n] and ok(n)), None)
        if hit:
            out[what] = hit
    return out


def _cell(row: dict, cols: dict, what: str) -> str:
    name = cols.get(what)
    return str(row.get(name) if name and row.get(name) is not None else "").strip()


def _students() -> list[dict]:
    from .planner import STUDENTS, is_current

    today = _today()
    out = []
    for d in _store().all(STUDENTS):
        if not d.get("history") and not d.get("records") and not d.get("plans"):
            continue
        if d.get("history") and not is_current(d, today):
            continue
        out.append(d)
    return out


def _norm(name: str) -> str:
    parts = re.sub(r"[^a-z ,]", "", (name or "").lower()).replace(",", " ").split()
    return " ".join(sorted(parts))


def match(rows: list[dict], cols: dict, students: list[dict]) -> tuple[dict[int, list[dict]], int]:
    """Rows by the Canvas ID of the planner's student, matched on email,
    then name. Returns (rows by student, rows that matched nobody)."""
    by_email = {(s.get("email") or "").lower(): int(s["student_id"]) for s in students if s.get("email")}
    by_name = {_norm(s.get("name", "")): int(s["student_id"]) for s in students if s.get("name")}
    out: dict[int, list[dict]] = {}
    lost = 0
    for row in rows:
        sid = by_email.get(_cell(row, cols, "email").lower())
        if not sid:
            name = _cell(row, cols, "name") or (_cell(row, cols, "first") + " " + _cell(row, cols, "last")).strip()
            sid = by_name.get(_norm(name))
        if sid:
            out.setdefault(sid, []).append(row)
        else:
            lost += 1
    return out, lost


def _num(v) -> float | None:
    try:
        return float(str(v).strip())
    except (TypeError, ValueError):
        return None


# --- Graduation audit -------------------------------------------------------------------


def official_doc(doc: dict, rows: list[dict], cols: dict, failing: set[str], cfg: dict) -> tuple[dict, list[str]]:
    """The student's planner record counted with Blackbaud's transcript:
    failed or no-credit courses stop counting, Blackbaud's credits are used,
    and credit Canvas doesn't know about is added. Returns the record (not
    saved) and what differs, in words."""
    from .planner import classify

    doc = {**doc, "overrides": dict(doc.get("overrides") or {}), "records": list(doc.get("records") or [])}
    notes = []
    used = set()
    for c in doc.get("history") or []:
        code = (c.get("code") or "").strip().lower()
        name = (c.get("name") or "").strip().lower()
        hit = next((i for i, r in enumerate(rows) if i not in used and code and _cell(r, cols, "code").lower() == code), None)
        if hit is None:
            hit = next((i for i, r in enumerate(rows) if i not in used and name and _cell(r, cols, "course").lower() == name), None)
        if hit is None:
            continue
        used.add(hit)
        r = rows[hit]
        grade = _cell(r, cols, "grade").upper()
        o = dict(doc["overrides"].get(str(c["course_id"])) or {})
        if grade and grade in failing:
            o["no_credit"] = True
            notes.append(f"{c.get('name') or c.get('code')}: no credit in Blackbaud ({grade})")
        credits = _num(_cell(r, cols, "credits"))
        if credits is not None and not o.get("no_credit") and o.get("credits") is None:
            o["credits"] = credits
        doc["overrides"][str(c["course_id"])] = o
    known = {(x.get("code") or "").lower() for x in doc["records"]}
    for i, r in enumerate(rows):
        if i in used:
            continue
        grade = _cell(r, cols, "grade").upper()
        credits = _num(_cell(r, cols, "credits"))
        code, title = _cell(r, cols, "code"), _cell(r, cols, "course")
        if not (code or title) or (grade and grade in failing) or not credits or code.lower() in known:
            continue
        info = classify(code, title, cfg)
        doc["records"].append({"id": f"bb{i}", "kind": "credit", "title": title or code, "code": code,
                               "credits": credits, "subject": info["subject"], "lab": info["lab"],
                               "year": int(_cell(r, cols, "year")[:4]) if _cell(r, cols, "year")[:4].isdigit() else None})
        notes.append(f"{title or code}: {credits:g} credit in Blackbaud, not in Canvas")
    return doc, notes


def run_audit() -> dict:
    from .planner import advisor_of, config as planner_config, summarize

    cfg = config()
    t = cfg["transcript"]
    if not t["list_id"]:
        raise Refusal(409, "Choose the transcript list first (Setup).")
    rows = list_rows(t["list_id"])
    names = sorted({k for r in rows for k in r})
    cols = detect(names, t.get("columns"))
    if "grade" not in cols or not ({"email", "name"} & set(cols) or {"first", "last"} <= set(cols)):
        raise Refusal(409, "Couldn't tell which columns hold the student and the grade. Choose them on Setup.")
    students = _students()
    by_student, lost = match(rows, cols, students)
    pcfg = planner_config()
    failing = {g.strip().upper() for g in cfg["failing"] if g.strip()}
    this_year = int(_today().year if _today().month >= ss.school().year_start_month else _today().year - 1)
    out = []
    for d in students:
        sid = int(d["student_id"])
        mine = by_student.get(sid, [])
        try:
            before = summarize(d, pcfg)
            doc, notes = official_doc(d, mine, cols, failing, pcfg)
            after = summarize(doc, pcfg)
        except Exception as e:  # noqa: BLE001 - one odd record never stops the audit
            current_app.logger.warning("audit: student %s: %s", sid, e)
            continue
        cls = after["student"].get("class_of")
        out.append({"id": sid, "name": d.get("name", ""), "class_of": cls, "senior": cls == this_year + 1,
                    "advisor": (advisor_of(sid) or {}).get("name", ""), "rows": len(mine),
                    "gaps": [g["name"] for g in after["gaps"]],
                    "planner_gaps": [g["name"] for g in before["gaps"]],
                    "requirements": [{"name": r["name"], "need": r["credits"], "earned": r["earned"],
                                      "current": r["current"], "planned": r["planned"], "missing": r["missing"]}
                                     for r in after["requirements"]],
                    "notes": notes})
    out.sort(key=lambda s: (not s["senior"], -len(s["gaps"]), s["name"].lower()))
    me = _me()
    _save({"last_audit": {"at": _now(), "by": me["name"], "students": len(out), "unmatched": lost}})
    return {"students": out, "unmatched": lost, "columns": cols, "at": _now()}


# --- Academic standing -------------------------------------------------------------------


def _points(grade: str) -> float | None:
    return SCALE.get((grade or "").strip().upper())


def standing(rows: list[dict], cols: dict, rules: dict, failing: set[str]) -> dict:
    """Each student's grades for one period against the school's rules."""
    by_student: dict[str, dict] = {}
    for r in rows:
        who = _cell(r, cols, "email").lower() or _norm(_cell(r, cols, "name") or (_cell(r, cols, "first") + " " + _cell(r, cols, "last")))
        if not who:
            continue
        name = _cell(r, cols, "name") or (_cell(r, cols, "first") + " " + _cell(r, cols, "last")).strip()
        s = by_student.setdefault(who, {"name": name, "grades": []})
        g = _cell(r, cols, "grade").upper()
        if g:
            s["grades"].append({"course": _cell(r, cols, "course") or _cell(r, cols, "code"), "grade": g,
                                "credits": _num(_cell(r, cols, "credits")) or 1.0})
    lists = {k: [] for k in ("high_honors", "honors", "probation", "watch")}
    for s in by_student.values():
        letters = [x for x in s["grades"] if _points(x["grade"]) is not None]
        weight = sum(x["credits"] for x in letters)
        gpa = round(sum(_points(x["grade"]) * x["credits"] for x in letters) / weight, 2) if weight else None
        low = min((_points(x["grade"]) for x in letters), default=None)
        fails = [x for x in s["grades"] if x["grade"] in failing or _points(x["grade"]) == 0]
        row = {"name": s["name"], "gpa": gpa, "grades": s["grades"]}

        def below(letter):
            line = _points(letter)
            return [x for x in letters if line is not None and _points(x["grade"]) < line]

        hh, h, pr, w = (rules[k] for k in ("high_honors", "honors", "probation", "watch"))
        if pr["on"]:
            why = []
            if fails and len(fails) >= int(pr["failing"] or 1):
                why.append("Failing " + ", ".join(x["course"] for x in fails))
            b = below(pr["below"])
            if pr.get("below_count") and len(b) >= int(pr["below_count"]):
                why.append(f"{len(b)} grades below {pr['below']}")
            if pr.get("max_gpa") and gpa is not None and gpa < float(pr["max_gpa"]):
                why.append(f"GPA {gpa:.2f}")
            if why:
                lists["probation"].append({**row, "why": "; ".join(why)})
                continue
        if w["on"]:
            b = below(w["below"])
            if len(b) >= int(w.get("below_count") or 1):
                lists["watch"].append({**row, "why": ", ".join(f"{x['course']} ({x['grade']})" for x in b)})
                continue
        if gpa is None or fails:
            continue
        for key, rule in (("high_honors", hh), ("honors", h)):
            if rule["on"] and gpa >= float(rule["min_gpa"]) and low is not None and low >= (_points(rule["lowest"]) or 0):
                lists[key].append({**row, "why": f"GPA {gpa:.2f}, lowest {min(letters, key=lambda x: _points(x['grade']))['grade']}"})
                break
    for k in lists:
        lists[k].sort(key=lambda r: r["name"].lower())
    return {"lists": lists, "students": len(by_student)}


def run_standing(term: str) -> dict:
    cfg = config()
    g = cfg["grades"]
    if not g["list_id"]:
        raise Refusal(409, "Choose the grades list first (Setup).")
    rows = list_rows(g["list_id"])
    names = sorted({k for r in rows for k in r})
    cols = detect(names, g.get("columns"))
    if "grade" not in cols:
        raise Refusal(409, "Couldn't tell which column holds the grade. Choose it on Setup.")
    terms = sorted({_cell(r, cols, "term") for r in rows if _cell(r, cols, "term")})
    if term and "term" in cols:
        rows = [r for r in rows if _cell(r, cols, "term") == term]
    elif terms and "term" in cols:
        term = terms[-1]
        rows = [r for r in rows if _cell(r, cols, "term") == term]
    failing = {x.strip().upper() for x in cfg["failing"] if x.strip()}
    out = standing(rows, cols, cfg["standing"], failing)
    _save({"last_standing": {"at": _now(), "by": _me()["name"], "term": term}})
    return {**out, "terms": terms, "term": term, "columns": cols, "at": _now()}


# --- Course requests ------------------------------------------------------------------


def window() -> dict | None:
    """Next year's course request window, while it's open (for students)."""
    r = config()["requests"]
    today = str(_today())
    if not r.get("closes") or (r.get("opens") and today < r["opens"]) or today > r["closes"]:
        return None
    return {"year": r["year"], "opens": r.get("opens", ""), "closes": r["closes"], "note": r.get("note", "")}


def request_status() -> dict:
    from .planner import advisor_of

    r = config()["requests"]
    label = r["year"]
    rows = []
    for d in _students():
        plan = (d.get("plans") or {}).get(label) or {}
        state = plan.get("status") or ("draft" if plan.get("courses") else "none")
        rows.append({"id": int(d["student_id"]), "name": d.get("name", ""), "email": d.get("email", ""),
                     "class_of": d.get("class_of"), "status": state, "courses": len(plan.get("courses") or []),
                     "advisor": (advisor_of(int(d["student_id"])) or {}).get("name", "")})
    rows.sort(key=lambda x: (x["status"] in ("approved", "submitted"), x["name"].lower()))
    counts: dict[str, int] = {}
    for x in rows:
        counts[x["status"]] = counts.get(x["status"], 0) + 1
    return {"year": label, "window": {**r}, "open": window() is not None, "students": rows, "counts": counts}


def home_items() -> list[dict]:
    """Students, while the window is open: send next year's plan by the deadline."""
    if not session.get("student"):
        return []
    w = window()
    if not w:
        return []
    from .planner import STUDENTS

    me = _me()["id"]
    d = _store().get(STUDENTS, str(me)) or {}
    plan = (d.get("plans") or {}).get(w["year"]) or {}
    if plan.get("status") in ("submitted", "approved"):
        return []
    return [{"area": "planner", "kind": "student", "href": "/planner",
             "title": f"Send your {w['year']} course plan", "detail": f"Course requests are due {w['closes']}",
             "urgent": True, "due": w["closes"]}]


# --- Pages and API ----------------------------------------------------------------------


def _guard(fn):
    def wrapper(*args, **kwargs):
        from .desk import _csrf_ok
        from .blackbaud import BlackbaudError

        if not (session.get("user") and session.get("desk")):
            return jsonify({"error": "forbidden", "message": "Open Insights from Canvas first."}), 403
        if request.method != "GET" and not _csrf_ok():
            return jsonify({"error": "csrf", "message": "Reload the page and try again."}), 400
        if not can_use():
            return jsonify({"error": "forbidden", "message": "Academic records are for the registrar, the academic dean and Insights admins."}), 403
        try:
            return fn(*args, **kwargs)
        except Refusal as e:
            return jsonify({"error": "refused", "message": e.message}), e.status
        except BlackbaudError as e:
            return jsonify({"error": "blackbaud", "message": "Blackbaud didn't answer as expected: " + str(e)
                            + ". Lists need the connected Blackbaud account to have access to them (Platform Manager, or read access to the list)."}), 502
        except StoreError as e:
            current_app.logger.error("records: %s", e)
            return jsonify({"error": "store", "message": "Couldn't save or read just now. Try again in a minute."}), 503

    wrapper.__name__ = fn.__name__
    return wrapper


@bp.route("/records")
def page():
    if not (session.get("user") and session.get("desk")):
        return render_template("message.html", title="Open Insights from Canvas",
                               message="Open Insights from the left-hand menu in Canvas."), 401
    if not can_use():
        return render_template("message.html", title="Academic records",
                               message="Academic records are for the registrar, the academic dean and Insights admins."), 403
    from .desk import csrf_token

    from . import spa

    return spa.page("records", "Academic records") or render_template("records.html", school_name=ss.school().name, csrf=csrf_token())


def _bb_ready() -> bool:
    try:
        from . import blackbaud

        return blackbaud.on() and blackbaud.connection() is not None
    except Exception:  # noqa: BLE001
        return False


@bp.route("/api/records")
@_guard
def overview():
    cfg = config()
    return jsonify({"config": cfg, "blackbaud": _bb_ready(), "scale": SCALE, "admin": ss.is_admin()})


@bp.route("/api/records/lists")
@_guard
def blackbaud_lists():
    if not _bb_ready():
        raise Refusal(409, "Connect Blackbaud first (Blackbaud → Setup).")
    return jsonify({"lists": lists_available()})


@bp.route("/api/records/lists/<int:list_id>/columns")
@_guard
def list_columns(list_id):
    rows = list_rows(list_id)[:200]
    names = sorted({k for r in rows for k in r})
    return jsonify({"columns": names, "found": detect(names), "rows": len(rows)})


def _letters(v) -> list[str]:
    if isinstance(v, str):
        v = re.split(r"[,\s]+", v)
    return [str(x).strip().upper()[:4] for x in (v or []) if str(x).strip()][:20]


@bp.route("/api/records/config", methods=["POST"])
@_guard
def save_config():
    body = request.get_json(silent=True) or {}
    changes = {}
    for which in ("transcript", "grades"):
        if which in body:
            b = body[which] or {}
            try:
                lid = int(b.get("list_id") or 0)
            except (TypeError, ValueError):
                raise Refusal(400, "Choose a list.")
            cols = {k: str(v)[:120] for k, v in (b.get("columns") or {}).items() if k in COLUMNS and v}
            changes[which] = {"list_id": lid, "name": str(b.get("name") or "")[:160], "columns": cols}
    if "failing" in body:
        changes["failing"] = _letters(body["failing"])
    if "standing" in body:
        st = {}
        for k, rule in (body["standing"] or {}).items():
            if k not in DEFAULTS["standing"]:
                continue
            r = {**DEFAULTS["standing"][k]}
            for f, v in (rule or {}).items():
                if f not in r:
                    continue
                if f == "on":
                    r[f] = bool(v)
                elif f in ("lowest", "below"):
                    if str(v).upper() not in SCALE:
                        raise Refusal(400, f"“{v}” isn't a letter grade on the scale.")
                    r[f] = str(v).upper()
                elif f in ("min_gpa", "max_gpa"):
                    n = _num(v)
                    if n is None or not 0 <= n <= 5:
                        raise Refusal(400, "A GPA should be between 0 and 5.")
                    r[f] = n
                else:
                    n = _num(v)
                    if n is None or not 0 <= n <= 20:
                        raise Refusal(400, "A count should be between 0 and 20.")
                    r[f] = int(n)
            st[k] = r
        changes["standing"] = st
    if "requests" in body:
        b = body["requests"] or {}
        r = {}
        for f in ("opens", "closes"):
            v = str(b.get(f) or "")
            if v:
                try:
                    date.fromisoformat(v)
                except ValueError:
                    raise Refusal(400, "Dates should be like 2027-02-14.")
            r[f] = v
        if r.get("opens") and r.get("closes") and r["opens"] > r["closes"]:
            raise Refusal(400, "The window closes before it opens.")
        y = str(b.get("year") or "")
        if y and not (re.fullmatch(r"\d{4}-\d{2}", y) and int(y[5:]) == (int(y[:4]) + 1) % 100):
            raise Refusal(400, "The year should be like 2027-28.")
        r["year"] = y
        r["note"] = str(b.get("note") or "")[:600]
        changes["requests"] = r
    cfg = _save(changes)
    if changes:
        ss.record("planner", "Academic records settings changed")
    return jsonify({"config": cfg})


@bp.route("/api/records/audit", methods=["POST"])
@_guard
def audit():
    return jsonify(run_audit())


@bp.route("/api/records/standing", methods=["POST"])
@_guard
def standing_lists():
    return jsonify(run_standing(str((request.get_json(silent=True) or {}).get("term") or "")))


@bp.route("/api/records/requests")
@_guard
def requests_status():
    return jsonify(request_status())


@bp.route("/api/records/requests/remind", methods=["POST"])
@_guard
def remind():
    """A Canvas message to each student who hasn't sent next year's plan."""
    from . import notify
    from .oauth import current_token
    from .canvas import CanvasClient

    if not ss.school().student_messages:
        raise Refusal(409, "Messages to students are off (Settings → Messages and links → Messages and emails).")
    st = request_status()
    w = st["window"]
    who = [s for s in st["students"] if s["status"] not in ("submitted", "approved")]
    if not who:
        return jsonify({"sent": 0})
    token = current_token()
    s = current_app.config["SETTINGS"]
    client = CanvasClient(s.canvas_base_url, token, current_app.extensions["http"])
    label = ss.school().menu_label
    due = f" by {w['closes']}" if w.get("closes") else ""
    sent = 0
    for x in who:
        body = (f"Course requests for {st['year']} are open. Plan next year's courses on your 4-year plan and send it to "
                f"your advisor{due}: {label} → 4-year plan." + (f"\n\n{w['note']}" if w.get("note") else ""))
        if notify.to_student(client, x["id"], f"Course requests for {st['year']}{due}", body):
            sent += 1
    ss.record("planner", f"Reminded {sent} students to send their {st['year']} plans")
    return jsonify({"sent": sent, "of": len(who)})


@bp.route("/api/records/requests.csv")
@_guard
def requests_csv():
    from .planner import STUDENTS

    st = request_status()
    label = st["year"]
    buf = io.StringIO()
    w = csv.writer(buf)
    from .cells import safe_row

    w.writerow(["Student", "Email", "Class of", "Plan status", "Advisor", "Course code", "Course"])
    for s in st["students"]:
        d = _store().get(STUDENTS, str(s["id"])) or {}
        courses = ((d.get("plans") or {}).get(label) or {}).get("courses") or [{}]
        for c in courses:
            w.writerow(safe_row([s["name"], s["email"], s["class_of"] or "", s["status"], s["advisor"], c.get("code", ""), c.get("name", "")]))
    resp = Response(buf.getvalue(), mimetype="text/csv")
    resp.headers["Content-Disposition"] = f'attachment; filename="course-requests-{label}.csv"'
    return resp
