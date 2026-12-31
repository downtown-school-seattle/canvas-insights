"""New students from Ravenna: the students a school has admitted in Ravenna
ADMIT (its admissions system) who are coming, made ready for Blackbaud.

Each check reads Ravenna's applicants who are matriculating (Ravenna's word
for "will enroll"), and their households, and compares them with Blackbaud's
students and candidates. It shows who's new (not in Blackbaud yet), who's
already there, who might be there under another ID (same name), and who was
coming and isn't any more. For the new ones it makes the import files the
school imports into Blackbaud's admissions (Core → Import): candidates,
parents, relationships, spouses (two parents in one household), candidate
roles (year, grade, status, checklist),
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
IDS = "admits_ids"          # generated Blackbaud IDs, one per Ravenna applicant, never changed once given
GENERATED = "{generated}"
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

# The Blackbaud import files, in the order they're imported and the columns the school's imports use.
FILES = {
    "candidates": ["host_id", "student_id", "lastname", "firstname", "middlename", "preferred_name", "gender", "dob"],
    "parents": ["host_id", "address_1", "city", "state", "zip", "phone", "firstname", "preferred_name", "lastname", "email",
                "wireless_phone", "business_name", "job_title"],
    "relationships": ["child_host_id", "adult_host_id", "child_lastname", "child_firstname", "adult_firstname",
                      "adult_lastname", "adult_rel_type", "child_rel_type", "resides_with"],
    # Two parents in one household, with the same columns as Relationships so the same import template works:
    # the first parent on the left ("child") side, the second on the right.
    "spouses": ["child_host_id", "adult_host_id", "child_lastname", "child_firstname", "adult_firstname",
                "adult_lastname", "adult_rel_type", "child_rel_type", "resides_with"],
    "roles": ["host_id", "lastname", "firstname", "enter_year", "level_description", "grade_level_desc", "candidate_status",
              "current_role", "checklist"],
    "decisions": ["host_id", "lastname", "firstname", "enter_year", "school_decision_date", "school_decision"],
    "schools": ["host_id", "lastname", "firstname", "school_name", "school_year_label"],
}
FILE_TITLES = {"candidates": "Candidates", "parents": "Parents", "relationships": "Relationships",
               "spouses": "Spouses", "roles": "Candidate roles", "decisions": "Decisions", "schools": "Sending schools"}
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
                "adult_rel_type": "Parent", "child_rel_type": "Child", "resides_with": "Y", "spouse_rel_type": "Spouse",
                "parent_roles": "Parent, Parent of Candidate",
                "date_format": "MM/DD/YYYY", "grade_labels": "ordinal"}
    return {**defaults, **(_store().get(*CONFIG) or {})}


def save_config(body: dict) -> dict:
    cfg = config()
    for k in ("host_id", "parent_host_id", "enter_year", "current_year", "level", "candidate_status", "current_role",
              "checklist", "decision", "adult_rel_type", "child_rel_type", "resides_with", "spouse_rel_type", "parent_roles"):
        if k in body:
            cfg[k] = str(body[k] or "").strip()[:80]
    if cfg["host_id"] != GENERATED and "{student_id}" not in cfg["host_id"] and "{applicant_id}" not in cfg["host_id"]:
        raise AdmitsError("The Blackbaud ID pattern needs {student_id} or {applicant_id}, or is {generated}.", 400)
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


def host_id(cfg: dict, a: dict, ids: dict[str, str] | None = None) -> str:
    """The student's Blackbaud ID (host ID and student ID alike): from the pattern, or the one generated for them."""
    if cfg["host_id"] == GENERATED:
        return (ids or {}).get(str(a.get("id") or ""), "")
    return (cfg["host_id"].replace("{student_id}", str(a.get("student_id") or ""))
            .replace("{applicant_id}", str(a.get("id") or "")))


def generated_ids() -> dict[str, str]:
    return {d["id"]: str(d.get("bb") or "") for d in _store().all(IDS) if d.get("bb")}


def id_prefix(cfg: dict, grade) -> str:
    """The first three digits of a generated ID: the class year's last two digits, then the year of school they
    start in (9th grade is 1, 10th is 2...). "" if the grade or the enrolling year can't say."""
    g, year = str(grade or "").strip(), re.match(r"\s*(\d{4})", cfg.get("enter_year") or "")
    first = int(cfg.get("first_grade") or 9)
    if not g.isdigit() or not year or not 1 <= int(g) - first + 1 <= 9 or int(g) > 12:
        return ""
    grad = int(year.group(1)) + (12 - int(g)) + 1
    return f"{grad % 100:02d}{int(g) - first + 1}"


def assign_ids(rows: list[dict], names: dict[str, tuple[str, str]], cfg: dict, taken: set[str], by: str) -> int:
    """Generated IDs for the new students who don't have one: each prefix's next number from 101, after the
    highest Blackbaud or Insights already uses, in order of last name then first. Kept for good once given."""
    have = generated_ids()
    used = set(taken) | set(have.values())
    made = 0
    for r in sorted((r for r in rows if r["status"] == "new" and not r["host_id"]),
                    key=lambda r: tuple(_norm(x) for x in names.get(r["ravenna_id"], ("", "")))):
        prefix = id_prefix(cfg, r.get("grade_n"))
        if not prefix:
            continue
        nums = [int(h[3:]) for h in used if len(h) == 6 and h.isdigit() and h.startswith(prefix)]
        n = max([100, *nums]) + 1
        if n > 999:
            raise AdmitsError(f"Every ID starting {prefix} is used (up to {prefix}999).", 409)
        new = f"{prefix}{n}"
        _store().put(IDS, r["ravenna_id"], {"bb": new, "at": _now(), "by": by})
        used.add(new)
        r["host_id"] = new
        made += 1
    return made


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
    """Blackbaud's students and the candidates for the year they enroll for and this one (from July, students
    starting this fall are still candidates for the year that's about to start): by host ID, and by name."""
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
        # Candidates' host IDs are on their user records (the admissions list doesn't have them).
        for uid, s in bb.role_people(r, cfg.get("current_role") or "candidate").items():
            rec = {"bb_id": str(uid), "host_id": s.get("host_id", ""), "name": s.get("name", "")}
            if rec["host_id"]:
                by_id.setdefault(rec["host_id"], rec)
            by_name.setdefault(_norm(s.get("first_name")) + "|" + _norm(s.get("last_name")), rec)
    except Exception as e:  # noqa: BLE001 - the admissions list below still finds them by name
        current_app.logger.info("admits: couldn't read the candidate role's users: %s", e)
    try:
        candidates = []
        for label in dict.fromkeys([cfg["enter_year"], cfg["current_year"]]):
            candidates += r.values("/v1/admissions/candidates", {"school_year": label})
        for c in candidates:
            user = c.get("user") if isinstance(c.get("user"), dict) else c
            rec = {"bb_id": str(c.get("user_id") or (user.get("id") if user is not c else "") or ""), "host_id": str(user.get("host_id") or c.get("host_id") or ""),
                   "name": f"{user.get('first_name', '')} {user.get('last_name', '')}".strip()}
            if rec["host_id"]:
                by_id.setdefault(rec["host_id"], rec)
            by_name.setdefault(_norm(user.get("first_name")) + "|" + _norm(user.get("last_name")), rec)
    except Exception as e:  # noqa: BLE001 - candidates are a bonus: students alone still find most
        current_app.logger.info("admits: couldn't read candidates: %s", e)
    return {"by_id": by_id, "by_name": by_name}


def compare(applicants: list[dict], bb: dict, cfg: dict, before: list[dict], ids: dict[str, str] | None = None) -> list[dict]:
    rows = []
    for a in applicants:
        hid = host_id(cfg, a, ids)
        legacy = str(a.get("student_id") or "")
        if cfg["host_id"] == GENERATED and not hid and legacy in bb["by_id"]:
            hid = legacy        # imported before IDs were generated, under Ravenna's student ID: that's theirs
        first = a.get("name_familiar") or a.get("name_first") or ""
        name = f"{first} {a.get('name_last') or ''}".strip()
        if hid and hid in bb["by_id"]:
            st, where = "in_blackbaud", bb["by_id"][hid]
        else:
            where = bb["by_name"].get(_norm(a.get("name_first")) + "|" + _norm(a.get("name_last"))) or \
                bb["by_name"].get(_norm(first) + "|" + _norm(a.get("name_last")))
            st = "check" if where else "new"
        g = str(a.get("apply_grade_override") or a.get("apply_grade") or "").strip()
        rows.append({"ravenna_id": str(a.get("id") or ""), "name": name, "grade": grade_label(cfg, g),
                     "grade_n": int(g) if g.isdigit() else None,
                     "host_id": hid, "status": st, "blackbaud": (where or {}).get("host_id", "") if st == "check" else "",
                     "bb_id": (where or {}).get("bb_id", "") if st == "in_blackbaud" else "",
                     "decided": str(a.get("decision_released_date") or "")[:10]})
    now = {r["ravenna_id"] for r in rows}
    for b in before:
        if b["ravenna_id"] not in now and b.get("status") != "withdrew":
            rows.append({**b, "status": "withdrew"})
    return sorted(rows, key=lambda r: (list(STATUS).index(r["status"]), r["name"].lower()))


def _known_parent(known: dict[str, list[dict]], h: dict, p: str) -> str:
    """The Blackbaud ID of a parent already in Blackbaud (a brother's or sister's parent): same email, and the same
    first or last name, so two parents who share an email aren't taken for each other. "" if none."""
    email = (h.get(f"{p}_email") or "").strip().lower()
    if not email:
        return ""
    first, last = _norm(h.get(f"{p}_name_first")), _norm(h.get(f"{p}_name_last"))
    there = known.get(email) or []
    for test in (lambda k: _norm(k["first"]) == first, lambda k: _norm(k["last"]) == last):
        hit = next((k for k in there if test(k)), None)
        if hit:
            return hit["host_id"]
    return ""


def file_rows(applicants: list[dict], households: dict[str, list[dict]], cfg: dict,
              known: dict[str, list[dict]] | None = None) -> dict[str, list[list[str]]]:
    """The import files' rows (headers first) for these applicants. Parents already in Blackbaud (`known`, by email)
    or new for a brother or sister in the same files aren't added again: their relationships use the ID they have."""
    known = known or {}
    out = {k: [cols] for k, cols in FILES.items()}
    batch: dict[tuple, str] = {}        # parents added for an earlier student in these files
    ids = generated_ids() if cfg["host_id"] == GENERATED else None
    for a in applicants:
        hid = host_id(cfg, a, ids)
        if not hid:
            continue        # no ID yet (a generated one needs their grade): never a blank ID in Blackbaud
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
        adults: dict[tuple, str] = {}       # each parent once, with their Blackbaud ID
        for h in households.get(str(a.get("id")), []):
            here = []
            for p in ("p1", "p2"):
                if not (h.get(f"{p}_name_first") or h.get(f"{p}_name_last")):
                    continue
                who = (_norm(h.get(f"{p}_name_first")), _norm(h.get(f"{p}_name_last")), (h.get(f"{p}_email") or "").lower())
                if who in adults:
                    here.append((adults[who], p, False))
                    continue
                adult = _known_parent(known, h, p) or (batch.get(who, "") if who[2] else "")
                new = not adult
                if new:
                    n += 1
                    adult = cfg["parent_host_id"].replace("{host_id}", hid).replace("{n}", str(n))
                    batch[who] = adult
                adults[who] = adult
                here.append((adult, p, new))
                if new:
                    out["parents"].append([adult, h.get("address1") or "", h.get("city") or "", h.get("state") or "",
                                           h.get("zip") or "", h.get("phone_home") or "", h.get(f"{p}_name_first") or "",
                                           h.get(f"{p}_name_familiar") or "", h.get(f"{p}_name_last") or "",
                                           h.get(f"{p}_email") or "", h.get(f"{p}_phone_cell") or "",
                                           h.get(f"{p}_employer") or "", h.get(f"{p}_job_title") or ""])
                out["relationships"].append([hid, adult, last, first, h.get(f"{p}_name_first") or "", h.get(f"{p}_name_last") or "",
                                             cfg["adult_rel_type"], cfg["child_rel_type"],
                                             cfg["resides_with"] if h.get("is_primary") in (True, 1, "1", None) else ""])
            # Spouses, unless both parents were already in Blackbaud (their relationship is there too).
            if len(here) == 2 and cfg.get("spouse_rel_type") and here[0][0] != here[1][0] and (here[0][2] or here[1][2]):
                (one, p1, _), (two, p2, _) = here
                pair = [one, two, h.get(f"{p1}_name_last") or "", h.get(f"{p1}_name_first") or "", h.get(f"{p2}_name_first") or "",
                        h.get(f"{p2}_name_last") or "", cfg["spouse_rel_type"], cfg["spouse_rel_type"], "Y"]
                if pair not in out["spouses"]:
                    out["spouses"].append(pair)
    return out


def check(by: str, ravenna: Ravenna | None = None, bb: dict | None = None) -> dict:
    cfg = config()
    ravenna = ravenna or Ravenna()
    applicants = ravenna.matriculating()
    bb = bb if bb is not None else blackbaud_people()
    before = (_store().get(*LAST) or {}).get("rows") or []
    generated = cfg["host_id"] == GENERATED
    rows = compare(applicants, bb, cfg, before, generated_ids() if generated else None)
    if generated:
        for r in rows:          # a student found under Ravenna's ID keeps it
            if r["status"] == "in_blackbaud" and r["host_id"] and r["ravenna_id"] not in generated_ids():
                _store().put(IDS, r["ravenna_id"], {"bb": r["host_id"], "at": _now(), "by": by, "found": True})
        assign_ids(rows, {str(a.get("id")): (a.get("name_last") or "", a.get("name_first") or "") for a in applicants},
                   cfg, set(bb["by_id"]), by)
    seen_new = {r["ravenna_id"] for r in before if r["status"] == "new"}
    out = {"at": _now(), "by": by, "rows": rows, "counts": {k: sum(1 for r in rows if r["status"] == k) for k in STATUS},
           "fresh": [r["ravenna_id"] for r in rows if r["status"] == "new" and r["ravenna_id"] not in seen_new],
           "newly_withdrawn": [r["ravenna_id"] for r in rows if r["status"] == "withdrew"
                               and not any(b["ravenna_id"] == r["ravenna_id"] and b["status"] == "withdrew" for b in before)]}
    _store().put(*LAST, out)
    if out["newly_withdrawn"]:
        _withdrawn(out["newly_withdrawn"], by)
    return out


# --- Joining checklists, withdrawals and next year's numbers -------------------------------------


def coming(last: dict | None = None) -> list[dict]:
    """The students Ravenna says are enrolling (everyone but those who withdrew)."""
    last = last if last is not None else (_store().get(*LAST) or {})
    return [r for r in last.get("rows") or [] if r.get("status") != "withdrew"]


def incoming_by_grade(label: str) -> dict[int, int] | None:
    """How many new students Ravenna expects in each grade, for the school year it's set up for (`label`,
    like "2027-28"). None when Ravenna isn't set up for that year or hasn't been checked."""
    last = _store().get(*LAST) or {}
    if not last.get("rows") or not key():
        return None
    enter = re.sub(r"\s", "", config().get("enter_year") or "")          # "2027-2028" or "2027 - 2028"
    first = re.match(r"(\d{4})", enter)
    if not first or not label.startswith(first.group(1)):
        return None
    out: dict[int, int] = {}
    for r in coming(last):
        if r.get("grade_n"):
            out[int(r["grade_n"])] = out.get(int(r["grade_n"]), 0) + 1
    return out


def blackbaud_ids() -> dict[str, str]:
    """{Blackbaud user ID: their Blackbaud ID (host ID)} for the students the last check found in Blackbaud."""
    try:
        rows = (_store().get(*LAST) or {}).get("rows") or []
    except Exception:  # noqa: BLE001 - only a nicety for Account changes
        return {}
    return {str(r["bb_id"]): r["host_id"] for r in rows if r.get("status") == "in_blackbaud" and r.get("bb_id") and r.get("host_id")}


def coming_in_blackbaud() -> set[str] | None:
    """The Blackbaud user IDs of the students Ravenna says are coming and the last check found in Blackbaud, or
    None if Ravenna isn't set up or hasn't been checked (Account changes then goes by Blackbaud's status)."""
    if not key():
        return None
    last = _store().get(*LAST)
    if not last:
        return None
    return {str(r["bb_id"]) for r in last.get("rows") or [] if r.get("status") == "in_blackbaud" and r.get("bb_id")}


def checklists(rows: list[dict]) -> dict[str, dict]:
    """Each Ravenna student's joining checklist (open or closed), by Ravenna ID."""
    from . import transitions

    out = {}
    for d in _store().all(transitions.CASES):
        if d.get("ravenna_id") and d.get("kind") == "arrival":
            out[str(d["ravenna_id"])] = {"id": d["id"], "status": d.get("status", "open")}
    return {r["ravenna_id"]: out[r["ravenna_id"]] for r in rows if r["ravenna_id"] in out}


def start_checklists(ids: list[str], first_day: str, by: str, ravenna: "Ravenna | None" = None) -> int:
    """A joining checklist (Arrivals & exits) for each chosen student who is coming and doesn't have one. Their
    last school is read from Ravenna now, for the checklist's records step; the stored check never keeps it."""
    from datetime import date as _date_cls

    from . import transitions

    try:
        day = str(_date_cls.fromisoformat(first_day))
    except ValueError:
        raise AdmitsError("Give their first day.", 400)
    rows = {r["ravenna_id"]: r for r in coming()}
    have = checklists(list(rows.values()))
    wanted = {str(i) for i in ids} & set(rows) - set(have)
    schools = {}
    if wanted:
        try:
            schools = {str(a.get("id")): str(a.get("current_school_name") or "")[:120]
                       for a in (ravenna or Ravenna()).matriculating() if str(a.get("id")) in wanted}
        except AdmitsError:
            schools = {}     # the checklist still starts; its records step just doesn't name the school
    made = 0
    for rid in ids:
        r = rows.get(str(rid))
        if not r or r["ravenna_id"] in have:
            continue
        doc = {"kind": "arrival", "student_id": 0, "student_name": r["name"], "date": day, "note": "",
               "reason": "", "grade": r.get("grade_n"), "status": "open", "ticks": {}, "created_at": _now(),
               "created_by": by, "created_by_id": ss.my_id(), "ravenna_id": r["ravenna_id"], "from_school": schools.get(r["ravenna_id"], ""),
               "start_of_year": True}
        doc["history"] = [{"at": _now(), "by": by, "what": "Started the joining checklist from New students from Ravenna"}]
        _store().create(transitions.CASES, doc)
        made += 1
    return made


def _withdrawn(ravenna_ids: list[str], by: str) -> None:
    """Someone Ravenna no longer lists as coming: their open joining checklist says so (it isn't closed for them)."""
    from . import transitions

    gone = set(ravenna_ids)
    for d in _store().all(transitions.CASES):
        if str(d.get("ravenna_id") or "") in gone and d.get("status") != "closed" and not d.get("withdrew_at"):
            _store().update(transitions.CASES, d["id"], lambda doc: {
                **doc, "withdrew_at": _now(),
                "history": (doc.get("history") or []) + [{"at": _now(), "by": by,
                                                          "what": "Ravenna no longer lists them as enrolling"}]})


def files(which: str = "new", ravenna: Ravenna | None = None) -> dict[str, list[list[str]]]:
    """The import files, read afresh from Ravenna (only the new students unless which == "all")."""
    cfg = config()
    last = _store().get(*LAST) or {}
    wanted = {r["ravenna_id"] for r in last.get("rows") or [] if which == "all" or r["status"] == "new"}
    ravenna = ravenna or Ravenna()
    applicants = [a for a in ravenna.matriculating() if str(a.get("id")) in wanted]
    households = {str(a["id"]): ravenna.households(a["id"]) for a in applicants}
    return file_rows(applicants, households, cfg, blackbaud_parents(cfg))


def blackbaud_parents(cfg: dict) -> dict[str, list[dict]]:
    """Parents already in Blackbaud (the parent roles in Setup), by email: {email: [{"host_id", "first", "last"}]}."""
    from . import blackbaud as bb
    from . import sis

    if not sis.connected() or sis.choice() != "blackbaud":
        return {}
    out: dict[str, list[dict]] = {}
    try:
        r = bb.reader()
        for role in [x.strip() for x in (cfg.get("parent_roles") or "").split(",") if x.strip()]:
            for s in bb.role_people(r, role).values():
                if s.get("email") and s.get("host_id"):
                    out.setdefault(s["email"].lower(), []).append(
                        {"host_id": s["host_id"], "first": s.get("first_name", ""), "last": s.get("last_name", "")})
    except Exception as e:  # noqa: BLE001 - never make the files without knowing who's there
        raise AdmitsError("Couldn't read Blackbaud's parents to check for families already there: "
                          f"{str(getattr(e, 'message', '') or e)[:160]}", 502) from e
    return out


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
    from . import transitions

    last = _store().get(*LAST)
    can_start = transitions.can_handle()
    return {"config": config(), "last": last, "connected": bool(key()), "status": STATUS,
            "files": FILE_TITLES, "admin": ss.is_admin(), "can_start_checklists": can_start,
            "checklists": checklists(coming(last or {})) if can_start and last else {}}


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
                                   "resides_with", "spouse_rel_type", "parent_roles", "date_format", "grade_labels")):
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


@bp.route("/api/admits/checklists", methods=["POST"])
def checklists_route():
    """Start joining checklists for chosen students: for the people who handle Arrivals & exits."""
    from . import transitions

    refused = _guard(write=True)
    if refused:
        return refused
    if not transitions.can_handle():
        return jsonify({"error": "forbidden", "message": "For the people who handle Arrivals & exits."}), 403
    body = request.get_json(silent=True) or {}
    ids = [str(x) for x in body.get("ids") or []][:300]
    if not ids:
        return jsonify({"error": "bad", "message": "Choose the students."}), 400
    try:
        made = start_checklists(ids, str(body.get("date") or ""), _who())
    except AdmitsError as e:
        return jsonify({"error": "admits", "message": e.message}), e.status
    return jsonify({"made": made, **_view()})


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
