"""Account changes: making, updating and closing people's accounts as they
join and leave, worked out from the school's records, so start-of-year,
end-of-year and mid-year account work is a list Insights mostly does itself.

Blackbaud (or Veracross) says who should have accounts: its current
students, and staff in the accounts check's roles. Each check compares that
with Google Workspace (and JumpCloud, for schools whose staff accounts start
there) and makes a plan:

* **Joining:** a Google account (or JumpCloud account for staff), made with
  the school's email pattern in the right organizational unit, and the
  groups the school's rules give them; the new email written back to the
  person's Blackbaud record; a line in the door-access and sign-in lists.
* **Returning** (in the records again, account suspended): turned back on.
* **Leaving** (in the records before, not now): after the school's grace
  days (or a temporary staff member's end date), the account suspended
  (never deleted here), moved to the former unit if one is set, taken out
  of the school's groups; a line in the door-access and sign-in lists.

Canvas accounts and classes are made by Courses & rosters, and a leaver's
classes are made inactive from Arrivals & exits; the plan links to both.

**What runs by itself.** Each kind of change can be left to a person (the
default) or done automatically by the accounts job each night (see
docs/SETUP.md). Automatic changes stop if Blackbaud suddenly lists far
fewer people than last time, never suspend more than the school's limit in
one night, only ever suspend someone Insights saw in the school's records
before, never touch the addresses the school lists as never-touch, and only
suspend or move accounts in the organizational units the school manages.
Every change is in Changes in Canvas & Blackbaud (outside.py).

Stored: the settings (``app_meta/lifecycle``), the last plan
(``app_meta/lifecycle_plan``: names, emails and what's planned), and, for
each person seen in the records, ``lifecycle_people``: name, email, kind,
class year, when they were first and last seen, when they went missing, an
end date or hold someone set, when Insights suspended them, and which of the
door-access and sign-in lists they've been put on or taken off. New
accounts' passwords are never stored: shown once to the person who made
them, then forgotten. For Insights admins.
"""

from __future__ import annotations

import csv
import hashlib
import io
import re
import unicodedata
from datetime import date, datetime, timedelta, timezone

from flask import Blueprint, Response, current_app, jsonify, request, session
from flask import g as request_g

from . import settings_store as ss
from .directory import DirectoryError, Google, JumpCloud
from .store import StoreError

bp = Blueprint("lifecycle", __name__)

CONFIG = ("app_meta", "lifecycle")
PLAN = ("app_meta", "lifecycle_plan")
PEOPLE = "lifecycle_people"
STALE_HOURS = 12                # applying from a plan older than this asks for a fresh check

AUTO = {
    "google_create": "Make Google accounts for people who join",
    "google_groups": "Add people to (and take leavers out of) the school's Google groups",
    "google_move": "Move accounts to their organizational unit",
    "google_suspend": "Suspend the Google accounts of people who've left, after the grace days",
    "jumpcloud_create": "Make JumpCloud accounts for staff who join",
    "jumpcloud_suspend": "Suspend the JumpCloud accounts of staff who've left, after the grace days",
    "google_signatures": "Set signatures from the school's template",
    "google_calendars": "Add the school's calendars to people's lists",
    "google_drives": "Make class shared drives and add their teachers and students",
    "google_transfer": "Hand leavers' Drive files to the person named, after the grace days",
    "google_graduates": "Move graduates' accounts to the alumni unit",
    "unifi_create": "Give door access to people who join (or return)",
    "unifi_deactivate": "Turn off door access for people who've left, after the grace days",
}
VERBS = {"create": "Make account", "suspend": "Suspend", "unsuspend": "Turn back on", "move": "Move to unit",
         "group_add": "Add to group", "group_remove": "Take out of group", "email": "Write email to Blackbaud",
         "arrive": "Add to list", "leave": "Take off list", "needs_email": "Needs an email",
         "signature": "Set signature", "calendar_add": "Add calendar", "drive_create": "Make shared drive",
         "drive_add": "Add to shared drive", "transfer": "Hand over Drive files", "activate": "Turn on", "deactivate": "Turn off"}
SYSTEMS = {"google": "Google Workspace", "jumpcloud": "JumpCloud", "blackbaud": "Blackbaud", "door": "Door access & IDs",
           "signin": "Sign-in app", "gmail": "Signatures", "calendar": "Calendars", "drive": "Class shared drives",
           "unifi": "UniFi Access (doors)"}
WORKSPACE = ("gmail", "calendar", "drive", "unifi")      # planned and made by workspace.py
EXPORTS = ("door", "signin")


class PlanError(Exception):
    def __init__(self, message: str, status: int = 409):
        super().__init__(message)
        self.message = message
        self.status = status


def _store():
    return current_app.extensions["request_store"]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _today() -> date:
    from zoneinfo import ZoneInfo

    try:
        return datetime.now(ZoneInfo(ss.school().timezone)).date()
    except Exception:  # noqa: BLE001
        return datetime.now(timezone.utc).date()


def _upsert(collection: str, doc_id: str, change) -> dict:
    """Change a document, making it if it isn't there yet."""
    store = _store()
    try:
        return store.update(collection, doc_id, change)
    except StoreError as e:
        if "not found" not in str(e):
            raise
        new = change({}) or {}
        store.put(collection, doc_id, new)
        return {**new, "id": doc_id}


def _id(*parts) -> str:
    return hashlib.sha1("|".join(str(p) for p in parts).encode()).hexdigest()[:16]


# --- Settings ----------------------------------------------------------------------------------

DEFAULTS = {
    "google_on": False, "google_admin": "", "domain": "",
    "student_email": "{first}.{last}{yy}@{domain}", "staff_email": "{first}.{last}@{domain}",
    "create_students": True, "create_staff": True,
    "student_unit": "/Students/{year}", "staff_unit": "/Staff", "former_unit": "",
    "managed_units": ["/Students", "/Staff"],
    "student_groups": [], "class_groups": "", "staff_groups": [],
    "jumpcloud_on": False, "jumpcloud_groups": [],
    # New students enrolled for next year count as joining from this date (MM-DD; "" = only once they're students).
    # Who counts: those Ravenna says are coming and are in Blackbaud ("ravenna"), or Blackbaud's admissions status.
    "incoming_from": "08-01", "incoming_by": "ravenna", "incoming_status": "Enrolled",
    "grace_student": 30, "grace_staff": 14,
    "never": [], "max_auto_suspend": 5,
    # The rest of an account manager (workspace.py).
    "signatures_on": False, "signature_staff": "{name}\n{title}, {school}\n{phone}", "signature_students": "",
    "staff_calendars": [], "student_calendars": [],
    "drives_on": False, "drive_name": "{course} {identifier} {year}", "drive_student_role": "writer",
    "handover_to": "", "handover_kinds": ["staff"],
    "graduates_unit": "", "graduates_keep_days": 180,
    "unifi_on": False, "unifi_url": "", "unifi_kinds": ["staff"], "unifi_staff_policies": [], "unifi_student_policies": [],
    "automatic": {k: False for k in AUTO},
}


def config() -> dict:
    stored = _store().get(*CONFIG) or {}
    out = {**DEFAULTS, **stored}
    out["automatic"] = {**DEFAULTS["automatic"], **(stored.get("automatic") or {})}
    if not out["google_admin"]:
        from . import accounts

        out["google_admin"] = accounts.config().get("google_admin", "")
    return out


def _clean_unit(v) -> str:
    v = str(v or "").strip()[:200]
    if v and not v.startswith("/"):
        v = "/" + v
    return v.rstrip("/") if len(v) > 1 else v


def _clean_email_list(v, limit=40) -> list[str]:
    items = v if isinstance(v, list) else re.split(r"[\s,]+", str(v or ""))
    out = []
    for x in items:
        x = str(x).strip().lower()[:200]
        if x and "@" in x and x not in out:
            out.append(x)
    return out[:limit]


def save_config(body: dict) -> dict:
    cfg = config()
    for k in ("google_on", "create_students", "create_staff", "jumpcloud_on", "signatures_on", "drives_on", "unifi_on"):
        if k in body:
            cfg[k] = bool(body[k])
    for k in ("google_admin",):
        if k in body:
            v = str(body[k] or "").strip().lower()[:200]
            if v and "@" not in v:
                raise PlanError("The Google admin should be an email address.", 400)
            cfg[k] = v
    if "domain" in body:
        cfg["domain"] = str(body["domain"] or "").strip().lower().lstrip("@")[:120]
    for k in ("student_email", "staff_email"):
        if k in body:
            v = str(body[k] or "").strip()[:120]
            if v and "@" not in v:
                raise PlanError("An email pattern needs an @, like {first}.{last}@{domain}.", 400)
            cfg[k] = v
    for k in ("student_unit", "staff_unit", "former_unit", "graduates_unit"):
        if k in body:
            cfg[k] = _clean_unit(body[k])
    if "managed_units" in body:
        items = body["managed_units"] if isinstance(body["managed_units"], list) else str(body["managed_units"]).split(",")
        cfg["managed_units"] = [u for u in (_clean_unit(x) for x in items) if u][:12]
    for k in ("student_groups", "staff_groups"):
        if k in body:
            cfg[k] = _clean_email_list(body[k], 12)
    if "class_groups" in body:
        v = str(body["class_groups"] or "").strip().lower()[:120]
        if v and ("@" not in v or "{year}" not in v):
            raise PlanError("The class-year group pattern needs {year} and an @, like class-of-{year}@yourschool.org.", 400)
        cfg["class_groups"] = v
    if "jumpcloud_groups" in body:
        items = body["jumpcloud_groups"] if isinstance(body["jumpcloud_groups"], list) else re.split(r"[\s,]+", str(body["jumpcloud_groups"]))
        cfg["jumpcloud_groups"] = [str(x).strip()[:40] for x in items if re.fullmatch(r"[A-Za-z0-9]{6,40}", str(x).strip())][:8]
    if "never" in body:
        cfg["never"] = _clean_email_list(body["never"], 100)
    for k in ("signature_staff", "signature_students"):
        if k in body:
            cfg[k] = str(body[k] or "").replace("\r", "")[:1000]
    for k in ("staff_calendars", "student_calendars"):
        if k in body:
            items = body[k] if isinstance(body[k], list) else re.split(r"[\s,]+", str(body[k] or ""))
            cfg[k] = [x.strip()[:200] for x in items if re.fullmatch(r"[A-Za-z0-9._%+\-#]+@[A-Za-z0-9.\-]+", x.strip())][:12]
    if "drive_name" in body:
        v = str(body["drive_name"] or "").strip()[:100]
        if v and "{course}" not in v and "{identifier}" not in v and "{code}" not in v:
            raise PlanError("The shared drive name needs {course}, {code} or {identifier}, so each class's is its own.", 400)
        cfg["drive_name"] = v
    if body.get("drive_student_role") in ("reader", "commenter", "writer", "fileOrganizer"):
        cfg["drive_student_role"] = body["drive_student_role"]
    if "handover_to" in body:
        v = str(body["handover_to"] or "").strip().lower()[:200]
        if v and "@" not in v:
            raise PlanError("Name who receives leavers' Drive files by email address.", 400)
        cfg["handover_to"] = v
    for k in ("handover_kinds", "unifi_kinds"):
        if k in body and isinstance(body[k], list):
            cfg[k] = [x for x in body[k] if x in ("staff", "student")]
    if "unifi_url" in body:
        v = str(body["unifi_url"] or "").strip().rstrip("/")[:200]
        if v and not v.startswith("https://"):
            raise PlanError("UniFi Access's address starts https:// (a Cloudflare Tunnel to the console, say).", 400)
        cfg["unifi_url"] = v
    for k in ("unifi_staff_policies", "unifi_student_policies"):
        if k in body:
            items = body[k] if isinstance(body[k], list) else re.split(r"[\s,]+", str(body[k] or ""))
            cfg[k] = [x.strip()[:64] for x in items if re.fullmatch(r"[A-Za-z0-9\-]{6,64}", x.strip())][:8]
    if "incoming_from" in body:
        v = str(body["incoming_from"] or "").strip()
        if v:
            try:
                date.fromisoformat(f"2000-{v}")
            except ValueError:
                raise PlanError("Give the date new students count from as month and day, like 08-01.", 400) from None
        cfg["incoming_from"] = v
    if body.get("incoming_by") in ("ravenna", "status"):
        cfg["incoming_by"] = body["incoming_by"]
    if "incoming_status" in body:
        v = str(body["incoming_status"] or "").strip()[:60]
        if not v:
            raise PlanError("Give the admissions status Blackbaud uses for enrolled students, like Enrolled.", 400)
        cfg["incoming_status"] = v
    for k, lo, hi in (("grace_student", 0, 365), ("grace_staff", 0, 365), ("max_auto_suspend", 0, 200),
                      ("graduates_keep_days", 0, 1095)):
        if k in body:
            try:
                cfg[k] = max(lo, min(hi, int(body[k])))
            except (TypeError, ValueError):
                raise PlanError(f"{k.replace('_', ' ').capitalize()} should be a number.", 400) from None
    if isinstance(body.get("automatic"), dict):
        cfg["automatic"] = {k: bool(body["automatic"].get(k, cfg["automatic"].get(k))) for k in AUTO}
    me = ss.my_id()
    if me:   # who hears what the accounts job did, besides the named Insights admins
        cfg["notify"] = [me] + [x for x in cfg.get("notify") or [] if x != me][:9]
    _store().put(*CONFIG, {k: cfg[k] for k in (*DEFAULTS, "notify") if k in cfg})
    return cfg


# --- Who's who ----------------------------------------------------------------------------------


def _ascii(s: str) -> str:
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", s.lower())


def make_email(pattern: str, first: str, last: str, year: str, domain: str, taken: set[str]) -> str:
    """The school's pattern filled in ({first}, {last}, {f}, {l}, {year}, {yy},
    {domain}), with 2, 3... added before the @ if it's taken. Empty if the
    pattern needs something this person doesn't have."""
    if not pattern or "@" not in pattern:
        return ""
    f, l = _ascii(first), _ascii(last)
    if ("{year}" in pattern or "{yy}" in pattern) and not year:
        return ""
    if not f or not l:
        return ""
    v = (pattern.replace("{first}", f).replace("{last}", l).replace("{f}", f[:1]).replace("{l}", l[:1])
         .replace("{year}", year).replace("{yy}", year[-2:]).replace("{domain}", domain)).lower()
    local, _, dom = v.partition("@")
    local = re.sub(r"[^a-z0-9._-]", "", local).strip(".")
    if not local or not dom or "{" in dom:
        return ""
    out, n = f"{local}@{dom}", 2
    while out in taken:
        out, n = f"{local}{n}@{dom}", n + 1
    return out


def _same_person(account_name: str, p: dict) -> bool:
    """Is an account's name this person's? (Both names, ignoring accents and punctuation.)"""
    n = _ascii(account_name)
    return bool(n) and _ascii(p.get("first", "")) in n and _ascii(p.get("last", "")) in n


def unit_for(pattern: str, year: str) -> str:
    if not pattern:
        return ""
    if "{year}" in pattern and not year:
        pattern = pattern.replace("/{year}", "").replace("{year}", "")
    return _clean_unit(pattern.replace("{year}", year)) or "/"


def _managed(unit: str, managed: list[str]) -> bool:
    if not managed:
        return True
    return any(unit == m or unit.startswith(m.rstrip("/") + "/") for m in managed)


def incoming_year(cfg: dict, today: date) -> str | None:
    """The school year ("2027-28") whose enrolled new students count as joining today, or None when that's off.
    From the set date (August 1, say) until the next one, it's the year that starts that fall."""
    md = cfg.get("incoming_from") or ""
    if not md:
        return None
    month, day = (int(x) for x in md.split("-"))
    y = today.year if (today.month, today.day) >= (month, day) else today.year - 1
    return f"{y}-{str(y + 1)[-2:]}"


def records() -> list[dict]:
    """Who should have accounts now: the school's current students and staff, and (from the set date) the new
    students enrolled for the year that's about to start."""
    from . import accounts, sis

    if not sis.connected():
        raise PlanError(f"Connect {sis.name()} first ({sis.name()} → Setup): it's the list of who should have accounts.")
    p = sis.provider()
    out: dict[str, dict] = {}
    for uid, s in p.students().items():
        first = s.get("first_name") or (s.get("name") or "").split(" ")[0]
        last = s.get("last_name") or " ".join((s.get("name") or "").split(" ")[1:])
        key = s.get("email") or f"bb:{uid}"
        out[key] = {"key": key, "email": s.get("email") or "", "name": s.get("name") or f"{first} {last}".strip(),
                    "first": first, "last": last, "kind": "student", "bb_id": str(uid), "year": str(s.get("grad_year") or ""),
                    "student_id": str(s.get("student_id") or s.get("host_id") or "")}
    year = incoming_year(config(), _today()) if sis.supports("incoming") else None
    if year:
        cfg = config()
        have = {s["bb_id"] for s in out.values()}
        first_year = int(year[:4])
        from . import admits

        coming = admits.coming_in_blackbaud() if cfg.get("incoming_by") == "ravenna" else None
        ids = admits.blackbaud_ids()      # a candidate's Blackbaud ID (host and student ID), from the Ravenna check     # None: Ravenna isn't set up, so Blackbaud's status decides
        want = (cfg.get("incoming_status") or "").strip().lower()
        try:
            joining = [c for c in p.incoming(year)
                       if (c["id"] in coming if coming is not None else c.get("status", "").lower() == want)]
        except Exception as e:  # noqa: BLE001 - students and staff still count without them
            current_app.logger.info("lifecycle: couldn't read incoming students: %s", e)
            joining = []
            request_g.setdefault("lifecycle_notes", []).append(f"Couldn't read Blackbaud's admissions candidates for {year}, so new students count only once "
                             "Blackbaud lists them as students. The Blackbaud sign-in needs an admissions role to read them.")
        for c in joining:
            if c["id"] in have:
                continue        # already a student in Blackbaud
            # A candidate's email is often a family address: only a school address is theirs.
            domain = (cfg.get("domain") or "").lower()
            email = c["email"] if domain and c["email"].endswith("@" + domain) else ""
            key = email or f"bb:{c['id']}"
            grad = str(first_year + 1 + (12 - c["grade"])) if c.get("grade") else ""
            out.setdefault(key, {"key": key, "email": email, "name": c["name"], "first": c["first_name"],
                                 "last": c["last_name"], "kind": "student", "bb_id": c["id"], "year": grad,
                                 "incoming": year, "student_id": ids.get(c["id"], "")})
    if sis.supports("staff"):
        for u in p.staff(accounts.config()["staff_roles"]):
            name = u.get("name") or ""
            key = u.get("email") or f"bb:{u['id']}"
            out.setdefault(key, {"key": key, "email": u.get("email") or "", "name": name, "first": name.split(" ")[0],
                                 "last": " ".join(name.split(" ")[1:]), "kind": "staff", "bb_id": str(u["id"]), "year": ""})
    return list(out.values())


# --- The plan -----------------------------------------------------------------------------------


def _act(system, verb, person, target="", due="", auto="", why="", **extra) -> dict:
    email = person.get("email") or person.get("new_email") or ""
    return {"id": _id(system, verb, email or person.get("key"), target), "system": system, "verb": verb, "email": email,
            "name": person.get("name", ""), "kind": person.get("kind", ""), "bb_id": person.get("bb_id", ""),
            "year": person.get("year", ""), "first": person.get("first", ""), "last": person.get("last", ""),
            "student_id": person.get("student_id", ""),
            "target": target, "due": due, "auto": auto, "why": why, **extra}


def build(people: list[dict], state: dict[str, dict], google: list[dict] | None, groups: dict[str, set[str]],
          jumpcloud: list[dict] | None, cfg: dict, today: date) -> dict:
    """The plan: what each system needs so it matches the school's records.
    Pure: everything it needs is passed in, and it changes nothing."""
    actions: list[dict] = []
    notes: list[str] = []
    g_by = {u["email"]: u for u in google or []}
    jc_by = {u["email"]: u for u in jumpcloud or []}
    taken = set(g_by) | set(jc_by) | {p["email"] for p in people if p["email"]}
    never = set(cfg.get("never") or [])
    managed = (cfg.get("managed_units") or []) + ([cfg["graduates_unit"]] if cfg.get("graduates_unit") else [])
    google_on = cfg.get("google_on") and google is not None
    jc_on = cfg.get("jumpcloud_on") and jumpcloud is not None
    first_run = not state
    t = today.isoformat()
    present: set[str] = set()
    who: dict[str, dict] = {}
    claimed: set[str] = set()

    def wanted_groups(p: dict) -> list[str]:
        if p["kind"] == "student":
            out = list(cfg.get("student_groups") or [])
            if cfg.get("class_groups") and p.get("year"):
                out.append(cfg["class_groups"].replace("{year}", p["year"]))
            return out
        return list(cfg.get("staff_groups") or [])

    managed_groups = set(cfg.get("student_groups") or []) | set(cfg.get("staff_groups") or [])
    managed_groups |= {g for g in groups if cfg.get("class_groups") and re.fullmatch(
        re.escape(cfg["class_groups"]).replace(re.escape("{year}"), r"\d{4}"), g)}

    for p in people:
        p = dict(p)
        email = p["email"]
        staff_in_jc = p["kind"] == "staff" and jc_on
        if not email:
            pattern = cfg.get("student_email") if p["kind"] == "student" else cfg.get("staff_email")
            base = make_email(pattern, p["first"], p["last"], p.get("year", ""), cfg.get("domain", ""), set())
            mine = g_by.get(base) or jc_by.get(base)
            if base and mine and _same_person(mine.get("name", ""), p) and base not in claimed:
                email = base        # their account is already there; Blackbaud just doesn't know the email
            else:
                email = make_email(pattern, p["first"], p["last"], p.get("year", ""), cfg.get("domain", ""), taken)
            if email:
                taken.add(email)
                claimed.add(email)
                p["new_email"] = email
            else:
                actions.append(_act("blackbaud", "needs_email", p, why="No email in the school's records, and the email pattern "
                                    "can't be filled in for them (it needs a first and last name, and a class year if it uses one)."))
                continue
        if email in never:
            continue
        present.add(email)
        who[email] = p
        g = g_by.get(email)
        j = jc_by.get(email)
        will_have = bool(g) or bool(j)
        unit = unit_for(cfg.get("student_unit") if p["kind"] == "student" else cfg.get("staff_unit"), p.get("year", ""))
        if staff_in_jc:
            if not j and g is None:
                actions.append(_act("jumpcloud", "create", {**p, "email": email}, auto="jumpcloud_create",
                                    why="In the school's records, with no JumpCloud account."))
                will_have = True
            elif j and j["suspended"]:
                actions.append(_act("jumpcloud", "unsuspend", {**p, "email": email},
                                    why="In the school's records again, with a suspended JumpCloud account."))
        if google_on:
            make_here = (p["kind"] == "student" and cfg.get("create_students")) or (p["kind"] == "staff" and cfg.get("create_staff") and not staff_in_jc)
            if not g and make_here:
                actions.append(_act("google", "create", {**p, "email": email}, target=unit, auto="google_create",
                                    why=(f"Enrolled in Blackbaud for {p['incoming']}, with no Google account." if p.get("incoming")
                                         else "In the school's records, with no Google account.")))
                will_have = True
            elif g and g["suspended"] and not staff_in_jc:
                # Staff in JumpCloud: turning their JumpCloud account back on turns Google back on too.
                actions.append(_act("google", "unsuspend", {**p, "email": email}, target=unit if _managed(g["unit"], managed) else "",
                                    why="In the school's records again, with a suspended Google account."))
            elif g and unit and g["unit"] != unit and _managed(g["unit"], managed) and not first_run:
                actions.append(_act("google", "move", {**p, "email": email}, target=unit, auto="google_move",
                                    why=f"In {g['unit']}; the school's rules put them in {unit}."))
            if g or make_here:
                for grp in wanted_groups(p):
                    if grp in groups and email not in groups[grp]:
                        actions.append(_act("google", "group_add", {**p, "email": email}, target=grp, auto="google_groups",
                                            why="The school's rules put them in this group."))
        if not p["email"] and will_have and p.get("bb_id"):
            actions.append(_act("blackbaud", "email", {**p, "email": email}, target=email,
                                why="Blackbaud has no email for them; this is the one their account has (or will have)."))
        s = state.get(email) or {}
        noted = s.get("noted") or {}
        for sysname in EXPORTS:
            # New since the last check, or new before and not yet in that system's list.
            if not first_run and (not s.get("first_seen") or noted.get(sysname) is False):
                actions.append(_act(sysname, "arrive", {**p, "email": email}, why="New in the school's records."))
        end = s.get("end_date") or ""
        if end and end < t and not (s.get("hold_until") or "") >= t:
            # A temporary staff member past their end date leaves like anyone else.
            present.discard(email)

    # Leaving: seen in the records before, not now (or past their end date).
    for email, s in sorted(state.items()):
        if email in present or email in never or not s.get("first_seen"):
            continue
        p = {"email": email, "name": s.get("name", ""), "kind": s.get("kind", ""), "bb_id": s.get("bb_id", ""),
             "year": s.get("year", ""), "key": email}
        gone = s.get("missing_since") or t
        grace = int(cfg.get("grace_student" if p["kind"] == "student" else "grace_staff") or 0)
        due = (date.fromisoformat(gone[:10]) + timedelta(days=grace)).isoformat()
        if s.get("end_date") and s["end_date"] < t:
            due = min(due, s["end_date"])
        held = (s.get("hold_until") or "") >= t
        extra = {"held_until": s["hold_until"]} if held else {}
        g = g_by.get(email)
        # Staff in JumpCloud: suspending them there suspends their Google account too (JumpCloud's Google
        # Workspace integration), so Insights doesn't also suspend it. Their groups still follow the rules here.
        jc_staff = jc_on and p["kind"] == "staff" and email in jc_by
        if (google_on and g and cfg.get("handover_to") and p["kind"] in (cfg.get("handover_kinds") or [])
                and not s.get("transferred_at") and email != cfg["handover_to"]):
            actions.append(_act("google", "transfer", p, target=cfg["handover_to"], due=due, auto="google_transfer",
                                why=f"Left: their Drive files go to {cfg['handover_to']}.", **extra))
        if google_on and g and not g["suspended"] and _managed(g["unit"], managed) and not jc_staff:
            if graduated(s, gone, cfg):
                # Graduates keep their account a while in the alumni unit, then it's suspended (or kept, with 0 days).
                unit = cfg["graduates_unit"]
                if g["unit"] != unit:
                    actions.append(_act("google", "move", p, target=unit, due=due, auto="google_graduates",
                                        why=f"Graduated (class of {s.get('year')}): to {unit}.", **extra))
                keep = int(cfg.get("graduates_keep_days") or 0)
                if keep:
                    later = (date.fromisoformat(gone[:10]) + timedelta(days=keep)).isoformat()
                    actions.append(_act("google", "suspend", p, target="", due=later, auto="google_suspend",
                                        why=f"Graduated (class of {s.get('year')}): kept {keep} days.", graduate=True, **extra))
            else:
                actions.append(_act("google", "suspend", p, target=cfg.get("former_unit") or "", due=due, auto="google_suspend",
                                    why=f"Not in the school's records since {gone[:10]}.", **extra))
        if google_on and g:
            for grp in managed_groups:
                if email in groups.get(grp, set()):
                    actions.append(_act("google", "group_remove", p, target=grp, due=due, auto="google_groups",
                                        why="Left: no longer in the school's groups.", **extra))
        j = jc_by.get(email)
        if jc_on and j and not j["suspended"] and p["kind"] == "staff":
            actions.append(_act("jumpcloud", "suspend", p, target=j["id"], due=due, auto="jumpcloud_suspend",
                                why=f"Not in the school's records since {gone[:10]}.", **extra))
        left = s.get("left_noted")
        for sysname in EXPORTS:
            if not (left is True or (isinstance(left, dict) and left.get(sysname))):
                actions.append(_act(sysname, "leave", p, why=f"Not in the school's records since {gone[:10]}.", due=due, **extra))
    if first_run:
        notes.append("First check: Insights has noted everyone in the school's records. From now on, people who join or "
                     "leave show up here. Anyone who left before today can be marked as left below (accounts check).")
    return {"actions": actions, "notes": notes, "present": sorted(present), "who": who}


def graduated(s: dict, gone: str, cfg: dict) -> bool:
    """A student who left in (or after) their class year, when the school has an alumni unit for graduates."""
    year = str(s.get("year") or "")
    return bool(cfg.get("graduates_unit") and s.get("kind") == "student" and year.isdigit() and gone and int(year) <= int(gone[:4]))


def _read_systems(cfg: dict, google: Google | None = None, jc: JumpCloud | None = None):
    g_users, groups, jc_users = None, {}, None
    if cfg.get("google_on"):
        google = google or Google(cfg["google_admin"])
        g_users = google.users()
        wanted = set(cfg.get("student_groups") or []) | set(cfg.get("staff_groups") or [])
        if cfg.get("class_groups"):
            years = {date.today().year + i for i in range(-1, 6)}
            wanted |= {cfg["class_groups"].replace("{year}", str(y)) for y in years}
        for grp in sorted(wanted):
            try:
                groups[grp] = google.members(grp)
            except DirectoryError as e:
                if "not found" in e.message.lower() or "404" in e.message:
                    continue    # a class year with no group yet
                raise
    if cfg.get("jumpcloud_on"):
        jc_users = (jc or JumpCloud()).users()
    return g_users, groups, jc_users


def _state() -> dict[str, dict]:
    return {d["id"]: d for d in _store().all(PEOPLE)}


def _note_people(who: dict[str, dict], present: list[str], today: date, first_run: bool = False) -> None:
    """Remember who's in the records now, and since when anyone else has been missing."""
    store = _store()
    t = today.isoformat()
    for email in present:
        p = who.get(email)
        if not p:
            continue

        def seen(doc, p=p):
            doc = dict(doc or {})
            if not doc.get("first_seen"):
                # Someone new waits in each list until it's marked done (on the first check, nobody's new).
                doc["noted"] = {sysname: first_run for sysname in EXPORTS}
            doc.update({"name": p.get("name", ""), "kind": p.get("kind", ""), "bb_id": p.get("bb_id", ""),
                        "year": p.get("year", ""), "last_seen": t})
            doc.setdefault("first_seen", t)
            doc.pop("missing_since", None)
            doc.pop("left_noted", None)
            return doc

        _upsert(PEOPLE, email, seen)
    for d in store.all(PEOPLE):
        if d["id"] not in who and not d.get("missing_since") and d.get("first_seen"):
            store.update(PEOPLE, d["id"], lambda doc: {**doc, "missing_since": t})


def check(by: str, google: Google | None = None, jc: JumpCloud | None = None, people: list[dict] | None = None) -> dict:
    cfg = config()
    request_g.pop("lifecycle_notes", None)
    people = records() if people is None else people
    last = _store().get(*PLAN) or {}
    if cfg.get("google_on") and google is None:
        google = Google(cfg["google_admin"])
    g_users, groups, jc_users = _read_systems(cfg, google, jc)
    today = _today()
    state = _state()
    plan = build(people, state, g_users, groups, jc_users, cfg, today)
    plan["notes"] += request_g.pop("lifecycle_notes", [])
    # The rest of an account manager: signatures, calendars, class drives, door access (workspace.py).
    from . import workspace

    outside, notes = workspace.read(cfg, google, today)
    plan["notes"] += notes
    plan["actions"] += workspace.plan(plan["who"], set(plan["present"]), state, {u["email"]: u for u in g_users or []},
                                      cfg, today, school=ss.school().name, **outside)
    if cfg.get("unifi_on"):         # UniFi Access is kept in step itself: no door-access list to import
        plan["actions"] = [a for a in plan["actions"] if a["system"] != "door"]
    _note_people(plan["who"], plan["present"], today, first_run=not state)
    halted = ""
    before = int(last.get("people") or 0)
    if before >= 20 and len(people) < 0.8 * before:
        halted = (f"The school's records list {len(people)} people, against {before} last time. Nothing is done "
                  "automatically until a person checks that's right and checks again.")
    out = {"at": _now(), "by": by, "people": len(people), "incoming": sum(1 for x in people if x.get("incoming")), "google": None if g_users is None else len(g_users),
           "jumpcloud": None if jc_users is None else len(jc_users), "actions": plan["actions"], "notes": plan["notes"],
           "halted": halted, "counts": _counts(plan["actions"], today)}
    _store().put(*PLAN, out)
    return out


def _counts(actions: list[dict], today: date) -> dict:
    t = today.isoformat()
    out = {"ready": 0, "waiting": 0, "held": 0}
    for a in actions:
        out["held" if a.get("held_until") else "waiting" if (a.get("due") or "") > t else "ready"] += 1
    return out


def status(a: dict, today: date | None = None) -> str:
    t = (today or _today()).isoformat()
    if a.get("held_until"):
        return "held"
    if (a.get("due") or "") > t:
        return "waiting"
    return "ready"


# --- Making the changes ------------------------------------------------------------------------


def _apply_one(a: dict, cfg: dict, google: Google | None, jc: JumpCloud | None, writer=None, reader=None,
               show_password: bool = False) -> dict:
    sysname, verb = a["system"], a["verb"]
    if sysname in WORKSPACE or verb == "transfer":
        from . import workspace

        return workspace.apply_one(a, cfg, google)
    if sysname == "google":
        if google is None:
            raise PlanError("Google Workspace isn't set up here.")
        if verb == "create":
            password = google.create_user(a["email"], a["first"], a["last"], a["target"] or "/",
                                          employee_id=a.get("student_id") or "")
            return {"ok": True, **({"password": password} if show_password else {})}
        if verb == "suspend":
            google.suspend(a["email"], a["target"])
            _upsert(PEOPLE, a["email"], lambda d: {**(d or {}), "suspended_at": _now()})
            return {"ok": True}
        if verb == "unsuspend":
            google.unsuspend(a["email"], a["target"])
            return {"ok": True}
        if verb == "move":
            google.move(a["email"], a["target"])
            return {"ok": True}
        if verb == "group_add":
            google.add_member(a["target"], a["email"])
            return {"ok": True}
        if verb == "group_remove":
            google.remove_member(a["target"], a["email"])
            return {"ok": True}
    if sysname == "jumpcloud":
        if jc is None:
            raise PlanError("JumpCloud isn't set up here.")
        if verb == "create":
            uid = jc.create(a["email"], a["first"], a["last"])
            for g in cfg.get("jumpcloud_groups") or []:
                jc.add_to_group(g, uid, a["email"])
            return {"ok": True}
        if verb == "suspend":
            jc.suspend(a["target"], a["email"])
            _upsert(PEOPLE, a["email"], lambda d: {**(d or {}), "suspended_at": _now()})
            return {"ok": True}
        if verb == "unsuspend":
            j = next((u for u in jc.users() if u["email"] == a["email"]), None)
            if j:
                jc.unsuspend(j["id"], a["email"])
            return {"ok": True}
    if sysname == "blackbaud" and verb == "email":
        if writer is None:
            raise PlanError("Sign in to Blackbaud as yourself first: the email is written with your own Blackbaud role.", 401)
        writer.update("/v1/users", {"id": int(a["bb_id"]), "email": a["target"]})
        # Blackbaud has been known to accept an email change and not keep it: read it back.
        try:
            got = str((writer.read(f"/v1/users/{int(a['bb_id'])}") or {}).get("email") or "").lower()
        except Exception:  # noqa: BLE001
            got = ""
        if got != a["target"].lower():
            return {"ok": False, "message": "Blackbaud accepted the change but didn't keep it. Use the Blackbaud import file instead."}
        return {"ok": True}
    raise PlanError(f"Insights doesn't make that change ({sysname}: {verb}).", 400)


def apply(ids: list[str], by: str, automatic: bool = False, google: Google | None = None, jc: JumpCloud | None = None,
          writer=None) -> dict:
    """Make the chosen changes from the last plan. Each one is tried on its
    own; one failing doesn't stop the rest. Returns what happened to each."""
    cfg = config()
    plan = _store().get(*PLAN)
    if not plan:
        raise PlanError("Check first: there's no plan to work from.")
    age = datetime.now(timezone.utc) - datetime.fromisoformat(plan["at"])
    if age > timedelta(hours=STALE_HOURS):
        raise PlanError("This plan is more than 12 hours old. Check again, then make the changes.")
    today = _today()
    wanted = set(ids)
    chosen = [a for a in plan["actions"] if a["id"] in wanted and a["system"] not in EXPORTS and a["verb"] != "needs_email"
              and not a.get("done")]
    if automatic:
        if plan.get("halted"):
            return {"results": {}, "halted": plan["halted"]}
        chosen = [a for a in chosen if a.get("auto") and cfg["automatic"].get(a["auto"]) and status(a, today) == "ready"]
        suspends = [a for a in chosen if a["verb"] in ("suspend", "deactivate")]
        if len(suspends) > int(cfg.get("max_auto_suspend") or 0):
            keep = {a["id"] for a in suspends[: int(cfg.get("max_auto_suspend") or 0)]}
            chosen = [a for a in chosen if a["verb"] not in ("suspend", "deactivate") or a["id"] in keep]
    else:
        held = [a for a in chosen if status(a, today) == "held"]
        if held:
            raise PlanError(f"{held[0]['name'] or held[0]['email']} is held until {held[0]['held_until']}: take the hold off first.")
        # The page only lets ready changes be ticked; the server holds to that too.
        early = [a for a in chosen if status(a, today) == "waiting"]
        if early:
            raise PlanError(f"{early[0]['name'] or early[0]['email']}'s grace days run until {early[0]['due']}: "
                            "that change can be made from then.")
    need_g = any(a["system"] in ("google", "gmail", "drive", "calendar") for a in chosen)
    need_jc = any(a["system"] == "jumpcloud" for a in chosen)
    try:
        google = google or (Google(cfg["google_admin"]) if need_g and cfg.get("google_on") else None)
        jc = jc or (JumpCloud() if need_jc and cfg.get("jumpcloud_on") else None)
    except DirectoryError as e:
        raise PlanError(e.message, e.status) from e
    results: dict[str, dict] = {}
    done: set[str] = set()
    for a in chosen:
        try:
            r = _apply_one(a, cfg, google, jc, writer=writer, show_password=not automatic)
        except PlanError as e:
            r = {"ok": False, "message": e.message}
        except DirectoryError as e:
            r = {"ok": False, "message": e.message}
        except Exception as e:  # noqa: BLE001 - one change failing never stops the rest
            current_app.logger.warning("lifecycle: %s %s: %s", a["system"], a["verb"], e)
            r = {"ok": False, "message": str(getattr(e, "message", "") or e)[:300]}
        results[a["id"]] = r
        if r.get("ok"):
            done.add(a["id"])

    def keep(doc):
        doc = dict(doc or {})
        doc["actions"] = [{**x, "done": {"at": _now(), "by": by, "auto": automatic}} if x["id"] in done else x
                          for x in doc.get("actions") or []]
        return doc

    if done:
        _store().update(*PLAN, keep)
    return {"results": results, "done": len(done), "failed": sum(1 for r in results.values() if not r.get("ok"))}


def mark_exported(ids: list[str], by: str) -> int:
    """Lists imported into door access or the sign-in app: done in this plan, and remembered for the next."""
    plan = _store().get(*PLAN) or {}
    wanted = set(ids)
    marked = [a for a in plan.get("actions") or [] if a["id"] in wanted and a["system"] in EXPORTS and not a.get("done")]
    for a in marked:
        key = "left_noted" if a["verb"] == "leave" else "noted"

        def done(d, key=key, sysname=a["system"]):
            d = dict(d or {})
            was = d.get(key)
            d[key] = {**(was if isinstance(was, dict) else {x: was is True for x in EXPORTS}), sysname: True}
            return d

        _upsert(PEOPLE, a["email"], done)
    if marked:
        ids_done = {a["id"] for a in marked}
        _store().update(*PLAN, lambda doc: {**doc, "actions": [{**x, "done": {"at": _now(), "by": by, "auto": False}}
                                                               if x["id"] in ids_done else x for x in doc.get("actions") or []]})
    return len(marked)


def export_rows(system: str, verb: str) -> list[dict]:
    plan = _store().get(*PLAN) or {}
    today = _today()
    return [a for a in plan.get("actions") or [] if a["system"] == system and a["verb"] == verb and not a.get("done")
            and status(a, today) == "ready"]


def set_person(email: str, end_date: str = None, hold_until: str = None, left: bool = False, by: str = "",
               kind: str = "") -> dict:
    """An end date for a temporary staff member, a hold on someone's leaving,
    or (from the accounts check) someone noted as having left already."""
    email = email.strip().lower()
    if "@" not in email:
        raise PlanError("That isn't an email address.", 400)
    for v in (end_date, hold_until):
        if v:
            try:
                date.fromisoformat(v)
            except ValueError:
                raise PlanError("Dates look like 2027-06-30.", 400) from None
    t = _today().isoformat()

    def change(doc):
        doc = dict(doc or {})
        if end_date is not None:
            doc["end_date"] = end_date or ""
        if hold_until is not None:
            doc["hold_until"] = hold_until or ""
        if left:
            doc.setdefault("first_seen", t)
            doc.setdefault("missing_since", t)
            doc.setdefault("kind", kind if kind in ("student", "staff") else "")
        doc["changed_by"] = by
        return doc

    return _upsert(PEOPLE, email, change)


# --- The accounts job: what runs by itself ------------------------------------------------------


def run_automatic(app) -> dict:
    """Check, then make the changes the school left to Insights. For the
    accounts job (`python -m insights.jobs accounts`), which has Blackbaud's
    and JumpCloud's keys; tells the Insights admins what it did and what's
    waiting for a person."""
    with app.app_context():
        cfg = config()
        if not any(cfg["automatic"].values()):
            plan = check("Accounts job")
            out = {"checked": True, "done": 0, "failed": 0, "waiting": plan["counts"]["ready"]}
        else:
            plan = check("Accounts job")
            res = apply([a["id"] for a in plan["actions"]], "Accounts job", automatic=True)
            out = {"checked": True, "done": res.get("done", 0), "failed": res.get("failed", 0),
                   "halted": res.get("halted", ""),
                   "waiting": sum(1 for a in (_store().get(*PLAN) or {}).get("actions") or []
                                  if not a.get("done") and status(a) == "ready")}
        _tell_admins(out)
        return out


def recipients() -> set[int]:
    """The named Insights admins, and whoever last set up Account changes."""
    return set(ss.admin_ids()) | {int(x) for x in config().get("notify") or [] if str(x).isdigit()}


def _tell_admins(out: dict) -> None:
    if not (out.get("done") or out.get("failed") or out.get("halted") or out.get("waiting")):
        return
    from .mail import now_iso
    from .notify import INBOX

    bits = []
    if out.get("done"):
        bits.append(f"{out['done']} account change{'s' if out['done'] != 1 else ''} made automatically")
    if out.get("failed"):
        bits.append(f"{out['failed']} that didn't go through")
    if out.get("waiting"):
        bits.append(f"{out['waiting']} waiting for a person")
    body = (out.get("halted") or "") + (" " if out.get("halted") else "") + "; ".join(bits).capitalize() + "."
    link = f"{current_app.config['SETTINGS'].tool_base_url}/lifecycle"
    store = _store()
    people = recipients()
    for pid in people:
        try:
            store.create(INBOX, {"to_id": pid, "subject": "Account changes", "body": body[:400], "link": link,
                                 "from": "Accounts job", "at": now_iso(), "read": False})
        except StoreError:
            pass
    try:
        from . import slack

        slack.also(people, "Account changes", f"{body}\n{link}")
    except Exception as e:  # noqa: BLE001 - Slack is best effort
        current_app.logger.info("lifecycle: slack: %s", e)


# --- Routes ------------------------------------------------------------------------------------


def _admin_only(write: bool = False):
    from .desk import _csrf_ok

    if not (session.get("user") and session.get("desk")) or not ss.is_admin():
        return jsonify({"error": "forbidden", "message": "For Insights admins."}), 403
    if write and not _csrf_ok():
        return jsonify({"error": "csrf", "message": "Reload the page and try again."}), 400
    return None


def _who() -> str:
    return (session.get("user") or {}).get("name", "")


@bp.route("/lifecycle")
def page():
    from flask import render_template

    from . import spa

    if not (session.get("user") and session.get("desk")) or not ss.is_admin():
        return render_template("message.html", title="Account changes", message="For Insights admins."), 403
    return spa.page("lifecycle", "Account changes") or render_template(
        "message.html", title="Account changes", message="This page needs Insights' new look, which isn't built on this copy."), 200


def _supports(feature: str) -> bool:
    from . import sis

    try:
        return sis.connected() and sis.supports(feature)
    except Exception:  # noqa: BLE001
        return False


def _view() -> dict:
    from . import blackbaud

    cfg = config()
    plan = _store().get(*PLAN)
    today = _today()
    if plan:
        plan = {**plan, "actions": [{**a, "status": "done" if a.get("done") else status(a, today)} for a in plan["actions"]]}
    people = sorted(({"email": d["id"], "name": d.get("name", ""), "kind": d.get("kind", ""), "end_date": d.get("end_date", ""),
                      "hold_until": d.get("hold_until", ""), "missing_since": d.get("missing_since", "")}
                     for d in _store().all(PEOPLE) if d.get("end_date") or d.get("hold_until")), key=lambda x: x["name"].lower())
    from . import workspace
    from .directory import jumpcloud_key, unifi_key

    return {"config": cfg, "plan": plan, "auto": AUTO, "verbs": VERBS, "systems": SYSTEMS, "people": people,
            "jumpcloud_key": bool(jumpcloud_key()), "unifi_key": bool(unifi_key()), "drive_roles": workspace.ROLES,
            "placeholders": list(workspace.PLACEHOLDERS), "incoming_supported": _supports("incoming"),
            "incoming_year": incoming_year(cfg, today), "blackbaud_me": blackbaud.my_signin() if blackbaud.ready() else None,
            "scopes": [s for s, on in (
                ("https://www.googleapis.com/auth/admin.directory.user.readonly", True),
                ("https://www.googleapis.com/auth/admin.directory.user", True),
                ("https://www.googleapis.com/auth/admin.directory.group.member", True),
                ("https://www.googleapis.com/auth/admin.datatransfer", bool(cfg.get("handover_to"))),
                ("https://www.googleapis.com/auth/gmail.settings.basic", bool(cfg.get("signatures_on"))),
                ("https://www.googleapis.com/auth/calendar", bool(cfg.get("staff_calendars") or cfg.get("student_calendars"))),
                ("https://www.googleapis.com/auth/drive", bool(cfg.get("drives_on")))) if on]}


@bp.route("/api/lifecycle", methods=["GET", "POST"])
def api():
    refused = _admin_only(write=request.method == "POST")
    if refused:
        return refused
    if request.method == "GET":
        return jsonify(_view())
    body = request.get_json(silent=True) or {}
    try:
        if "unifi_key" in body:
            from .directory import save_unifi_key

            save_unifi_key(str(body.get("unifi_key") or "").strip()[:300], _who())
        if "jumpcloud_key" in body:
            from .directory import save_jumpcloud_key

            save_jumpcloud_key(str(body.get("jumpcloud_key") or "").strip()[:200], _who())
        if any(k in body for k in DEFAULTS):
            save_config(body)
        if body.get("check"):
            check(_who())
        return jsonify(_view())
    except PlanError as e:
        return jsonify({"error": "plan", "message": e.message}), e.status
    except DirectoryError as e:
        return jsonify({"error": "directory", "message": e.message}), e.status
    except StoreError:
        return jsonify({"error": "store", "message": "Couldn't save just now. Try again in a minute."}), 503
    except Exception as e:  # noqa: BLE001 - Blackbaud or another system said no
        current_app.logger.warning("lifecycle check: %s", e)
        return jsonify({"error": "check", "message": f"The check couldn't finish: {str(getattr(e, 'message', '') or e)[:200]}"}), 502


@bp.route("/api/lifecycle/apply", methods=["POST"])
def apply_route():
    refused = _admin_only(write=True)
    if refused:
        return refused
    body = request.get_json(silent=True) or {}
    ids = [str(x) for x in body.get("ids") or []][:500]
    if not ids:
        return jsonify({"error": "bad", "message": "Choose the changes to make."}), 400
    writer = None
    plan = _store().get(*PLAN) or {}
    if any(a["id"] in ids and a["system"] == "blackbaud" for a in plan.get("actions") or []):
        from . import blackbaud

        writer = blackbaud.my_writer()
    try:
        out = apply(ids, _who(), writer=writer)
    except PlanError as e:
        return jsonify({"error": "plan", "message": e.message}), e.status
    resp = jsonify({**out, **_view()})
    resp.headers["Cache-Control"] = "no-store"     # it may carry a new account's first password
    return resp


@bp.route("/api/lifecycle/person", methods=["POST"])
def person_route():
    refused = _admin_only(write=True)
    if refused:
        return refused
    body = request.get_json(silent=True) or {}
    try:
        set_person(str(body.get("email") or ""), end_date=body.get("end_date"), hold_until=body.get("hold_until"),
                   left=bool(body.get("left")), by=_who(), kind=str(body.get("kind") or ""))
    except PlanError as e:
        return jsonify({"error": "bad", "message": e.message}), e.status
    return jsonify(_view())


@bp.route("/api/lifecycle/exported", methods=["POST"])
def exported_route():
    refused = _admin_only(write=True)
    if refused:
        return refused
    ids = [str(x) for x in (request.get_json(silent=True) or {}).get("ids") or []][:1000]
    n = mark_exported(ids, _who())
    return jsonify({"marked": n, **_view()})


EXPORT_COLUMNS = ["Action", "First name", "Last name", "Name", "Email", "Role", "Class year", "Records ID"]
BLACKBAUD_COLUMNS = ["user_id", "firstname", "lastname", "email"]


@bp.route("/api/lifecycle/export.csv")
def export_route():
    refused = _admin_only()
    if refused:
        return refused
    system = request.args.get("system", "")
    from .cells import safe_row

    buf = io.StringIO()
    w = csv.writer(buf)
    if system == "blackbaud":
        # The same columns as the Blackbaud import the school already uses to set students' emails.
        w.writerow(BLACKBAUD_COLUMNS)
        plan = _store().get(*PLAN) or {}
        for a in plan.get("actions") or []:
            if a["system"] == "blackbaud" and a["verb"] == "email" and not a.get("done"):
                w.writerow(safe_row([a["bb_id"], a["first"], a["last"], a["target"]]))
        name = "blackbaud-emails.csv"
    elif system in EXPORTS:
        w.writerow(EXPORT_COLUMNS)
        for verb in ("arrive", "leave"):
            for a in export_rows(system, verb):
                w.writerow(safe_row(["Add" if verb == "arrive" else "Remove", a["first"], a["last"], a["name"], a["email"],
                                     a["kind"], a["year"], a["bb_id"]]))
        name = f"{system}-changes.csv"
    else:
        return jsonify({"error": "bad", "message": "Which list?"}), 400
    return Response(buf.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": f"attachment; filename={name}", "Cache-Control": "no-store"})
