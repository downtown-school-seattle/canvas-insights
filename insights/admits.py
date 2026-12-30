"""New students from Ravenna: the students a school has admitted in Ravenna
ADMIT (its admissions system) who are coming, made ready for Blackbaud.

Each check reads Ravenna's applicants who are matriculating (Ravenna's word
for "will enroll"), and their households, and compares them with Blackbaud's
students and candidates. It shows who's new (not in Blackbaud yet), who's
already there, who might be there under another ID (same name), and who was
coming and isn't any more. For the new ones it makes the six files the
school imports into Blackbaud's admissions (Core → Import): candidates,
parents, relationships, candidate roles (year, grade, status, checklist),
decisions and sending schools, in the columns Blackbaud's import expects,
filled in with the school's own choices (ID pattern, the enrolling year's
label, the checklist's name...).

The accounts job (``python -m insights.jobs accounts``) checks each night
and tells the people named for this page when someone new is ready to
import, or when someone who was coming has withdrawn.

**What it reads from Ravenna, and what it never does.** Only names, the
grade applied to, the decision and its date, the current school, gender and
birthdate (for Blackbaud's candidate record), and households' names and
contact details. Never race, ethnicity, test scores, financial aid,
answers to forms or anything else in the application: those fields aren't
asked for (Ravenna's ``fieldList``). Nothing is ever changed in Ravenna or in
Blackbaud: the files are imported by a person, in Blackbaud, as now.

Stored: the Ravenna API key, sealed (``app_meta/ravenna``); the settings
(``app_meta/admits``); and the last check (``app_meta/admits_last``): each
admitted student's Ravenna ID, name, grade, the ID they'd have in
Blackbaud, and what was found. The files are made from Ravenna when they're
downloaded and never kept. For Insights admins and the people named for
"New students from Ravenna" on the Settings page.
"""

from __future__ import annotations

import csv
import io
import re
import time
import zipfile
from datetime import date, datetime, timezone

from flask import Blueprint, Response, current_app, jsonify, request, session

from . import settings_store as ss
from .security import TokenBox
from .store import StoreError

bp = Blueprint("admits", __name__)

KEY_DOC = ("app_meta", "ravenna")
CONFIG = ("app_meta", "admits")
LAST = ("app_meta", "admits_last")
LIST = "admits"
API = "https://www.ravenna-admit.com/api/v1"
APPLICANT_FIELDS = ("id,student_id,name_first,name_familiar,name_middle,name_last,suffix,gender,birthdate,apply_grade,"
                    "apply_grade_override,admission_year,current_school_name,decision,decision_released_date,"
                    "is_matriculating,email")
HOUSEHOLD_FIELDS = ("p1_relationship", "p1_name_first", "p1_name_familiar", "p1_name_last", "p1_email", "p1_phone_cell",
                    "p1_employer", "p1_job_title", "p2_relationship", "p2_name_first", "p2_name_familiar", "p2_name_last",
                    "p2_email", "p2_phone_cell", "p2_employer", "p2_job_title", "address1", "city", "state", "zip",
                    "phone_home", "is_primary")

# The six Blackbaud import files, in the columns the school's imports use.
FILES = {
    "candidates": ["host_id", "student_id", "lastname", "firstname", "middlename", "preferred_name", "gender", "dob"],
    "parents": ["host_id", "address_1", "city", "state", "zip", "phone", "firstname", "preferred_name", "lastname", "email",
                "wireless_phone", "business_name", "job_title"],
    "relationships": ["child_host_id", "adult_host_id", "child_lastname", "child_firstname", "adult_firstname",
                      "adult_lastname", "adult_rel_type", "child_rel_type", "resides_with"],
    "roles": ["host_id", "lastname", "firstname", "enter_year", "level_description", "grade_level_desc", "candidate_status",
              "current_role", "checklist"],
    "decisions": ["host_id", "lastname", "firstname", "enter_year", "school_decision_date", "school_decision"],
    "schools": ["host_id", "lastname", "firstname", "school_name", "school_year_label"],
}
FILE_TITLES = {"candidates": "Candidates", "parents": "Parents", "relationships": "Relationships",
               "roles": "Candidate roles", "decisions": "Decisions", "schools": "Sending schools"}
STATUS = {"new": "Not in Blackbaud yet", "in_blackbaud": "In Blackbaud", "check": "Same name in Blackbaud, other ID",
          "withdrew": "Was coming, isn't now"}


class AdmitsError(Exception):
    def __init__(self, message: str, status: int = 409):
        super().__init__(message)
        self.message = message
        self.status = status


def _store():
    return current_app.extensions["request_store"]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _box() -> TokenBox:
    return TokenBox(current_app.config["SETTINGS"].session_secret, b"ravenna-key")


# --- Settings ----------------------------------------------------------------------------------


def _year_labels(today: date | None = None) -> tuple[str, str]:
    """("2027 - 2028", "2026 - 2027"): the year students enroll for, and the one they're in now."""
    t = today or date.today()
    start = t.year + 1 if t.month >= 7 else t.year
    return f"{start} - {start + 1}", f"{start - 1} - {start}"


def config() -> dict:
    enter, current = _year_labels()
    defaults = {"host_id": "{student_id}", "parent_host_id": "{host_id}{n}", "enter_year": enter, "current_year": current,
                "level": "High School", "candidate_status": "active", "current_role": "candidate",
                "checklist": f"Enrollment Checklist {enter[2:4]}-{enter[-2:]}", "decision": "Accepted",
                "adult_rel_type": "Parent", "child_rel_type": "Child", "resides_with": "Y",
                "date_format": "MM/DD/YYYY", "grade_labels": "ordinal"}
    return {**defaults, **(_store().get(*CONFIG) or {})}


def save_config(body: dict) -> dict:
    cfg = config()
    for k in ("host_id", "parent_host_id", "enter_year", "current_year", "level", "candidate_status", "current_role",
              "checklist", "decision", "adult_rel_type", "child_rel_type", "resides_with"):
        if k in body:
            cfg[k] = str(body[k] or "").strip()[:80]
    if "{student_id}" not in cfg["host_id"] and "{applicant_id}" not in cfg["host_id"]:
        raise AdmitsError("The Blackbaud ID pattern needs {student_id} or {applicant_id}.", 400)
    if "{host_id}" not in cfg["parent_host_id"] or "{n}" not in cfg["parent_host_id"]:
        raise AdmitsError("The parents' ID pattern needs {host_id} and {n} (1 or 2), like {host_id}{n}.", 400)
    if "date_format" in body and body["date_format"] in ("MM/DD/YYYY", "YYYY-MM-DD"):
        cfg["date_format"] = body["date_format"]
    if "grade_labels" in body and body["grade_labels"] in ("ordinal", "number", "grade"):
        cfg["grade_labels"] = body["grade_labels"]
    _remember_me(cfg)
    _store().put(*CONFIG, cfg)
    return cfg


def _remember_me(cfg: dict) -> None:
    """Whoever sets this up hears what the accounts job finds (with the named admins and people)."""
    me = ss.my_id()
    if me:
        cfg["notify"] = [me] + [x for x in cfg.get("notify") or [] if x != me][:9]


def key() -> str:
    doc = _store().get(*KEY_DOC) or {}
    try:
        return str((_box().open(doc.get("sealed")) or {}).get("key") or "")
    except Exception:  # noqa: BLE001 - sealed with another secret
        return ""


def save_key(value: str, by: str) -> None:
    if not value:
        _store().delete(*KEY_DOC)
        return
    _store().put(*KEY_DOC, {"sealed": _box().seal({"key": value}), "by": by, "at": _now()})
    cfg = config()
    _remember_me(cfg)
    _store().put(*CONFIG, cfg)


# --- Ravenna -----------------------------------------------------------------------------------


class Ravenna:
    """Ravenna ADMIT's API: GET only, with the school's key."""

    def __init__(self, api_key: str = "", http=None, sleep=time.sleep):
        self.key = api_key or key()
        if not self.key:
            raise AdmitsError("Paste a Ravenna API key first (Setup, below). Ravenna makes them under Setup → API tokens.")
        self.http = http or current_app.extensions["http"]
        self.sleep = sleep

    def read(self, path: str, params: dict | None = None):
        if not re.fullmatch(r"/[a-z]+(/\d+(/[a-z]+)?)?", path):
            raise AdmitsError("Not a Ravenna address Insights reads.", 500)
        resp = None
        for _ in range(4):
            resp = self.http.get(API + path, params=params, headers={"Authorization": f"apikey {self.key}",
                                                                     "Accept": "application/json"}, timeout=30)
            if resp.status_code == 429:
                try:
                    wait = min(60.0, float(resp.headers.get("X-Rate-Limit-Reset", "5")))
                except ValueError:
                    wait = 5.0
                self.sleep(wait)
                continue
            break
        if resp.status_code in (401, 403):
            raise AdmitsError("Ravenna refused the API key. Make a new one in Ravenna (Setup → API tokens) and paste it here.", 409)
        if resp.status_code >= 400:
            raise AdmitsError(f"Ravenna said no (HTTP {resp.status_code}).", 502)
        return resp.json() if resp.content else []

    def matriculating(self) -> list[dict]:
        out, page = [], 1
        for _ in range(50):
            rows = self.read("/applicants", {"is_matriculating": 1, "fieldList": APPLICANT_FIELDS, "page": page, "per_page": 100})
            rows = rows if isinstance(rows, list) else (rows or {}).get("data") or []
            out += rows
            if len(rows) < 100:
                break
            page += 1
        return out

    def households(self, applicant_id) -> list[dict]:
        rows = self.read(f"/applicants/{int(applicant_id)}/households")
        rows = rows if isinstance(rows, list) else (rows or {}).get("data") or []
        return [{k: r.get(k) for k in ("household_id", *HOUSEHOLD_FIELDS)} for r in rows]


# --- Matching and the files --------------------------------------------------------------------


def _norm(s) -> str:
    import unicodedata

    return re.sub(r"[^a-z]", "", unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower())


def host_id(cfg: dict, a: dict) -> str:
    return (cfg["host_id"].replace("{student_id}", str(a.get("student_id") or ""))
            .replace("{applicant_id}", str(a.get("id") or "")))


def grade_label(cfg: dict, grade) -> str:
    g = str(grade or "").strip()
    if not g.isdigit():
        return g
    n = int(g)
    if cfg.get("grade_labels") == "number":
        return str(n)
    if cfg.get("grade_labels") == "grade":
        return f"Grade {n}"
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def _date(cfg: dict, value) -> str:
    v = str(value or "")[:10]
    try:
        d = date.fromisoformat(v)
    except ValueError:
        return ""
    return d.strftime("%m/%d/%Y") if cfg.get("date_format") == "MM/DD/YYYY" else d.isoformat()


def blackbaud_people() -> dict:
    """Blackbaud's students and this year's candidates: by host ID, and by name."""
    from . import blackbaud as bb
    from . import sis

    if not sis.connected() or sis.choice() != "blackbaud":
        raise AdmitsError("Connect Blackbaud first (Blackbaud → Setup): the check looks for each student there.")
    r = bb.reader()
    by_id, by_name = {}, {}
    for uid, s in bb.students(r).items():
        rec = {"bb_id": str(uid), "host_id": s.get("host_id", ""), "name": s.get("name", "")}
        if rec["host_id"]:
            by_id[rec["host_id"]] = rec
        by_name.setdefault(_norm(s.get("first_name")) + "|" + _norm(s.get("last_name")), rec)
    cfg = config()
    try:
        for c in r.values("/v1/admissions/candidates", {"school_year": cfg["enter_year"]}):
            user = c.get("user") if isinstance(c.get("user"), dict) else c
            rec = {"bb_id": str(user.get("id") or c.get("user_id") or ""), "host_id": str(user.get("host_id") or c.get("host_id") or ""),
                   "name": f"{user.get('first_name', '')} {user.get('last_name', '')}".strip()}
            if rec["host_id"]:
                by_id.setdefault(rec["host_id"], rec)
            by_name.setdefault(_norm(user.get("first_name")) + "|" + _norm(user.get("last_name")), rec)
    except Exception as e:  # noqa: BLE001 - candidates are a bonus: students alone still find most
        current_app.logger.info("admits: couldn't read candidates: %s", e)
    return {"by_id": by_id, "by_name": by_name}


def compare(applicants: list[dict], bb: dict, cfg: dict, before: list[dict]) -> list[dict]:
    rows = []
    for a in applicants:
        hid = host_id(cfg, a)
        first = a.get("name_familiar") or a.get("name_first") or ""
        name = f"{first} {a.get('name_last') or ''}".strip()
        if hid and hid in bb["by_id"]:
            st, where = "in_blackbaud", bb["by_id"][hid]
        else:
            where = bb["by_name"].get(_norm(a.get("name_first")) + "|" + _norm(a.get("name_last"))) or \
                bb["by_name"].get(_norm(first) + "|" + _norm(a.get("name_last")))
            st = "check" if where else "new"
        rows.append({"ravenna_id": str(a.get("id") or ""), "name": name, "grade": grade_label(cfg, a.get("apply_grade_override") or a.get("apply_grade")),
                     "host_id": hid, "status": st, "blackbaud": (where or {}).get("host_id", "") if st == "check" else "",
                     "decided": str(a.get("decision_released_date") or "")[:10]})
    now = {r["ravenna_id"] for r in rows}
    for b in before:
        if b["ravenna_id"] not in now and b.get("status") != "withdrew":
            rows.append({**b, "status": "withdrew"})
    return sorted(rows, key=lambda r: (list(STATUS).index(r["status"]), r["name"].lower()))


def file_rows(applicants: list[dict], households: dict[str, list[dict]], cfg: dict) -> dict[str, list[list[str]]]:
    """The six import files' rows (headers first) for these applicants."""
    out = {k: [cols] for k, cols in FILES.items()}
    for a in applicants:
        hid = host_id(cfg, a)
        last, first = a.get("name_last") or "", a.get("name_first") or ""
        out["candidates"].append([hid, hid, last, first, a.get("name_middle") or "", a.get("name_familiar") or "",
                                  str(a.get("gender") or ""), _date(cfg, a.get("birthdate"))])
        out["roles"].append([hid, last, first, cfg["enter_year"], cfg["level"],
                             grade_label(cfg, a.get("apply_grade_override") or a.get("apply_grade")),
                             cfg["candidate_status"], cfg["current_role"], cfg["checklist"]])
        out["decisions"].append([hid, last, first, cfg["enter_year"], _date(cfg, a.get("decision_released_date")), cfg["decision"]])
        if a.get("current_school_name"):
            out["schools"].append([hid, last, first, a["current_school_name"], cfg["current_year"]])
        n = 0
        seen_adults = set()
        for h in households.get(str(a.get("id")), []):
            for p in ("p1", "p2"):
                if not (h.get(f"{p}_name_first") or h.get(f"{p}_name_last")):
                    continue
                who = (_norm(h.get(f"{p}_name_first")), _norm(h.get(f"{p}_name_last")), (h.get(f"{p}_email") or "").lower())
                if who in seen_adults:
                    continue
                seen_adults.add(who)
                n += 1
                adult = cfg["parent_host_id"].replace("{host_id}", hid).replace("{n}", str(n))
                out["parents"].append([adult, h.get("address1") or "", h.get("city") or "", h.get("state") or "", h.get("zip") or "",
                                       h.get("phone_home") or "", h.get(f"{p}_name_first") or "", h.get(f"{p}_name_familiar") or "",
                                       h.get(f"{p}_name_last") or "", h.get(f"{p}_email") or "", h.get(f"{p}_phone_cell") or "",
                                       h.get(f"{p}_employer") or "", h.get(f"{p}_job_title") or ""])
                out["relationships"].append([hid, adult, last, first, h.get(f"{p}_name_first") or "", h.get(f"{p}_name_last") or "",
                                             cfg["adult_rel_type"], cfg["child_rel_type"],
                                             cfg["resides_with"] if h.get("is_primary") in (True, 1, "1", None) else ""])
    return out


def check(by: str, ravenna: Ravenna | None = None, bb: dict | None = None) -> dict:
    cfg = config()
    ravenna = ravenna or Ravenna()
    applicants = ravenna.matriculating()
    bb = bb if bb is not None else blackbaud_people()
    before = (_store().get(*LAST) or {}).get("rows") or []
    rows = compare(applicants, bb, cfg, before)
    seen_new = {r["ravenna_id"] for r in before if r["status"] == "new"}
    out = {"at": _now(), "by": by, "rows": rows, "counts": {k: sum(1 for r in rows if r["status"] == k) for k in STATUS},
           "fresh": [r["ravenna_id"] for r in rows if r["status"] == "new" and r["ravenna_id"] not in seen_new],
           "newly_withdrawn": [r["ravenna_id"] for r in rows if r["status"] == "withdrew"
                               and not any(b["ravenna_id"] == r["ravenna_id"] and b["status"] == "withdrew" for b in before)]}
    _store().put(*LAST, out)
    return out


def files(which: str = "new", ravenna: Ravenna | None = None) -> dict[str, list[list[str]]]:
    """The six files, read afresh from Ravenna (only the new students unless which == "all")."""
    cfg = config()
    last = _store().get(*LAST) or {}
    wanted = {r["ravenna_id"] for r in last.get("rows") or [] if which == "all" or r["status"] == "new"}
    ravenna = ravenna or Ravenna()
    applicants = [a for a in ravenna.matriculating() if str(a.get("id")) in wanted]
    households = {str(a["id"]): ravenna.households(a["id"]) for a in applicants}
    return file_rows(applicants, households, cfg)


def _csv(rows: list[list[str]]) -> str:
    """Names and addresses families typed into Ravenna can't run as spreadsheet formulas (cells.py)."""
    from .cells import safe_row

    buf = io.StringIO()
    csv.writer(buf).writerows(safe_row(r) for r in rows)
    return buf.getvalue()


# --- The accounts job ---------------------------------------------------------------------------


def run_automatic(app) -> dict:
    with app.app_context():
        if not key():
            return {"skipped": "no Ravenna key"}
        out = check("Accounts job")
        fresh, gone = len(out["fresh"]), len(out["newly_withdrawn"])
        if fresh or gone:
            bits = []
            if fresh:
                bits.append(f"{fresh} newly enrolled student{'s' if fresh != 1 else ''} in Ravenna, not in Blackbaud yet: "
                            "the import files are ready")
            if gone:
                bits.append(f"{gone} student{'s' if gone != 1 else ''} who were coming no longer are")
            _tell(". ".join(bits) + ".")
        return {"new": out["counts"]["new"], "fresh": fresh, "withdrew": gone}


def _tell(body: str) -> None:
    from .mail import now_iso
    from .notify import INBOX

    from .lifecycle import recipients

    people = recipients() | set(ss.editor_ids(LIST)) | {int(x) for x in config().get("notify") or [] if str(x).isdigit()}
    link = f"{current_app.config['SETTINGS'].tool_base_url}/admits"
    for pid in people:
        try:
            _store().create(INBOX, {"to_id": pid, "subject": "New students from Ravenna", "body": body[:400], "link": link,
                                    "from": "Accounts job", "at": now_iso(), "read": False})
        except StoreError:
            pass
    try:
        from . import slack

        slack.also(people, "New students from Ravenna", f"{body}\n{link}")
    except Exception as e:  # noqa: BLE001
        current_app.logger.info("admits: slack: %s", e)


# --- Routes ------------------------------------------------------------------------------------


def can_use() -> bool:
    if not (session.get("user") and session.get("desk")) or session.get("student"):
        return False
    return ss.is_admin() or ss.my_id() in ss.editor_ids(LIST)


def _guard(write: bool = False):
    from .desk import _csrf_ok

    if not can_use():
        return jsonify({"error": "forbidden", "message": "For Insights admins and the people named for new students from Ravenna."}), 403
    if write and not _csrf_ok():
        return jsonify({"error": "csrf", "message": "Reload the page and try again."}), 400
    return None


def _who() -> str:
    return (session.get("user") or {}).get("name", "")


@bp.route("/admits")
def page():
    from flask import render_template

    from . import spa

    if not can_use():
        return render_template("message.html", title="New students from Ravenna",
                               message="For Insights admins and the people named for new students from Ravenna."), 403
    return spa.page("admits", "New students from Ravenna") or render_template(
        "message.html", title="New students from Ravenna", message="This page needs Insights' new look, which isn't built on this copy."), 200


def _view() -> dict:
    return {"config": config(), "last": _store().get(*LAST), "connected": bool(key()), "status": STATUS,
            "files": FILE_TITLES, "admin": ss.is_admin()}


@bp.route("/api/admits", methods=["GET", "POST"])
def api():
    refused = _guard(write=request.method == "POST")
    if refused:
        return refused
    if request.method == "GET":
        return jsonify(_view())
    body = request.get_json(silent=True) or {}
    try:
        if "api_key" in body:
            if not ss.is_admin():
                return jsonify({"error": "forbidden", "message": "Only Insights admins change the Ravenna key."}), 403
            save_key(str(body.get("api_key") or "").strip()[:200], _who())
        if any(k in body for k in ("host_id", "parent_host_id", "enter_year", "current_year", "level", "candidate_status",
                                   "current_role", "checklist", "decision", "adult_rel_type", "child_rel_type",
                                   "resides_with", "date_format", "grade_labels")):
            save_config(body)
        if body.get("check"):
            check(_who())
        return jsonify(_view())
    except AdmitsError as e:
        return jsonify({"error": "admits", "message": e.message}), e.status
    except StoreError:
        return jsonify({"error": "store", "message": "Couldn't save just now. Try again in a minute."}), 503
    except Exception as e:  # noqa: BLE001 - Blackbaud said no
        current_app.logger.warning("admits check: %s", e)
        return jsonify({"error": "check", "message": f"The check couldn't finish: {str(getattr(e, 'message', '') or e)[:200]}"}), 502


@bp.route("/api/admits/files/<name>")
def file_route(name):
    refused = _guard()
    if refused:
        return refused
    which = "all" if request.args.get("which") == "all" else "new"
    if name not in (*FILES, "all"):
        return jsonify({"error": "bad", "message": "Which file?"}), 400
    try:
        made = files(which)
    except AdmitsError as e:
        return jsonify({"error": "admits", "message": e.message}), e.status
    headers = {"Cache-Control": "no-store"}
    if name == "all":
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for i, k in enumerate(FILES, 1):
                z.writestr(f"{i}-{k}.csv", _csv(made[k]))
        return Response(buf.getvalue(), mimetype="application/zip",
                        headers={**headers, "Content-Disposition": "attachment; filename=blackbaud-imports.zip"})
    return Response(_csv(made[name]), mimetype="text/csv",
                    headers={**headers, "Content-Disposition": f"attachment; filename=blackbaud-{name}.csv"})
