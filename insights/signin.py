"""Sign-in: who signs in through Sign In App each school day, who doesn't, and who isn't regularly.

Students: everyone active in Blackbaud, less those Blackbaud has absent that day, against the students who signed
in at the school's Sign In App site (their group). Staff: the staff group's members, against who signed in. A
day's result is kept for each person (in, absent, missing, or not matched to Sign In App) for the school year, so
the page shows today, each person's history and the trend; a student counts as not regularly signing in by the
rules an admin sets (school days missed in a row, or below a share of school days lately). The insights-signin
job works out the day at the time the school chooses, posts the grade-by-grade summary to a Slack channel and
tells the people named for sign-in about anyone newly not signing in regularly; it works the day out again in the
evening for late sign-ins.

Matching a Blackbaud student to Sign In App: a match an admin set, else the one Sign In App member with the same
email, else the one with the same name (preferred, legal or display): never a guess between two. Absences: the
Blackbaud excuse types an admin picks, or else words (exclusions first, so a tardy never counts as absent).

Reads Blackbaud and Sign In App only. Sign In App's key and secret are sealed before they're stored.
"""

from __future__ import annotations

import re
import time
import unicodedata
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urljoin
from zoneinfo import ZoneInfo

from flask import Blueprint, current_app, jsonify, request, session

from . import settings_store as ss
from .security import TokenBox
from .store import StoreError

bp = Blueprint("signin", __name__)

CONFIG = ("app_meta", "signin")
KEY_DOC = ("app_meta", "signin_key")
STATUS = ("app_meta", "signin_run")
PEOPLE = ("app_meta", "signin_people")     # names, grades and matches, as of the last read
DAYS = "signin_days"                        # one per school day: each person's result
ALERTED = ("app_meta", "signin_alerted")    # who's been flagged, so people hear once per stretch
LIST = "signin"
JOB = "insights-signin"
SUMMARY_HOURS = range(0, 14)                # a run before 2pm is the day's summary; after, the evening's second look

DEFAULTS = {"on": False, "base_url": "", "site_id": "", "student_group": "", "staff_group": "", "student_role": 14,
            "absent_ids": [], "absent_words": ["absent", "absence"],
            "not_absent_words": ["tardy", "late", "early dismissal", "left early", "dismissed early", "present", "on time"],
            "offering_type": 1, "streak": 3, "share": 80, "window": 10, "use_streak": True, "use_share": True,
            "slack_channel": "", "matches": {}, "notify": [], "tell_advisors": True,
            "student_subject": "Signing in when you arrive",
            "student_message": "Hi {first}, we've noticed you haven't been signing in when you arrive ({why}). "
                               "Please sign in on Sign In App every morning. Thank you!",
            "advisor_subject": "{name} isn't signing in regularly",
            "advisor_message": "{name} (grade {grade}) hasn't been signing in regularly: {why}. You can see their "
                               "sign-in history on Records → Sign-in."}
FIELDS = ("first", "name", "grade", "why")     # what the messages may say about the student


class SignInError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.message = message
        self.status = status


def _store():
    return current_app.extensions["request_store"]


def _box() -> TokenBox:
    return TokenBox(current_app.config["SETTINGS"].session_secret, b"signinapp-key")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _tz() -> ZoneInfo:
    return ZoneInfo(ss.school().timezone)


def today() -> date:
    return datetime.now(_tz()).date()


def config() -> dict:
    try:
        return {**DEFAULTS, **(_store().get(*CONFIG) or {})}
    except StoreError:
        return dict(DEFAULTS)


def keys() -> tuple[str, str]:
    doc = _store().get(*KEY_DOC) or {}
    try:
        opened = _box().open(doc.get("sealed")) or {}
    except Exception:  # noqa: BLE001 - sealed with another secret
        return "", ""
    return str(opened.get("key") or ""), str(opened.get("secret") or "")


def _words(v) -> list[str]:
    raw = v if isinstance(v, list) else str(v or "").split(",")
    return list(dict.fromkeys(w.strip().casefold()[:40] for w in raw if str(w).strip()))[:30]


def save(body: dict, by: str) -> dict:
    cfg = config()
    for k in ("student_subject", "student_message", "advisor_subject", "advisor_message"):
        if k in body:
            v = str(body.get(k) or "").strip()[:1000 if k.endswith("message") else 150]
            bad = [f for f in re.findall(r"\{(\w+)\}", v) if f not in FIELDS]
            if bad or not v:
                raise SignInError(f"Messages can use {', '.join('{' + f + '}' for f in FIELDS)}." if bad else "A message can't be empty.")
            cfg[k] = v
    for k in ("on", "use_streak", "use_share", "tell_advisors"):
        if k in body:
            cfg[k] = bool(body[k])
    if "base_url" in body:
        url = str(body.get("base_url") or "").strip().rstrip("/")
        if url and not re.fullmatch(r"https://[a-z0-9.-]+\.[a-z]{2,}(/client-api/v1)?", url.lower()):
            raise SignInError("Sign In App's address looks like https://backend.signinapp.com (from its API client).")
        cfg["base_url"] = url
    for k in ("site_id", "student_group", "staff_group"):
        if k in body:
            v = str(body.get(k) or "").strip()
            if v and not v.isdigit():
                raise SignInError("Choose the site and groups from Sign In App's lists.")
            cfg[k] = v
    if "student_role" in body:
        cfg["student_role"] = max(1, int(body.get("student_role") or 14))
    if "absent_ids" in body:
        cfg["absent_ids"] = sorted({int(x) for x in body.get("absent_ids") or [] if str(x).lstrip("-").isdigit()})
    for k in ("absent_words", "not_absent_words"):
        if k in body:
            cfg[k] = _words(body[k])
    if not cfg["absent_ids"] and not cfg["absent_words"]:
        raise SignInError("Say which Blackbaud attendance counts as absent: excuse types, or words like absent.")
    if "streak" in body:
        cfg["streak"] = max(1, min(30, int(body.get("streak") or 3)))
    if "share" in body:
        cfg["share"] = max(1, min(100, int(body.get("share") or 80)))
    if "window" in body:
        cfg["window"] = max(3, min(60, int(body.get("window") or 10)))
    if "slack_channel" in body:
        ch = str(body.get("slack_channel") or "").strip().lstrip("#")
        if ch and not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", ch):
            raise SignInError("Give the Slack channel's name (like attendance) or ID (like C0123ABCD).")
        cfg["slack_channel"] = ch
    if "notify" in body:
        cfg["notify"] = [int(x) for x in body.get("notify") or [] if str(x).isdigit()][:30]
    if "match" in body:                                  # {"bb": id, "sia": id or ""}: an admin's own match
        m = body["match"] or {}
        bb, sia = str(m.get("bb") or ""), str(m.get("sia") or "")
        if not bb.isdigit() or (sia and not sia.isdigit()):
            raise SignInError("Choose the student and their Sign In App entry.")
        matches = dict(cfg.get("matches") or {})
        if sia:
            matches[bb] = sia
        else:
            matches.pop(bb, None)
        cfg["matches"] = matches
    if body.get("key") or body.get("secret"):
        k, s = str(body.get("key") or "").strip(), str(body.get("secret") or "").strip()
        if not k or not s:
            raise SignInError("Paste both the API client's key and its secret.")
        _store().put(*KEY_DOC, {"sealed": _box().seal({"key": k, "secret": s}), "by": by, "at": _now()})
    _store().put(*CONFIG, cfg)
    ss.record("signin", "Sign-in: settings changed")
    return cfg


# --- Sign In App ---------------------------------------------------------------------------------------------


class SignInApp:
    """Sign In App's Client API: GET only, with the school's API client key and secret."""

    def __init__(self, base_url: str = "", key: str = "", secret: str = "", http=None, sleep=time.sleep):
        cfg = config()
        base = (base_url or cfg["base_url"]).rstrip("/")
        if not base:
            raise SignInError("Give Sign In App's address first (Setup).")
        self.base = base + "/" if base.endswith("/client-api/v1") else base + "/client-api/v1/"
        k, s = (key, secret) if key else keys()
        if not k or not s:
            raise SignInError("Paste Sign In App's API key and secret first (Setup). Sign In App makes them under "
                              "Manage → Integrations → API clients.")
        self.auth = (k, s)
        self.http = http or current_app.extensions["http"]
        self.sleep = sleep

    def get(self, path: str, params: dict | None = None):
        url = path if path.startswith("https://") else urljoin(self.base, path.lstrip("/"))
        if not url.startswith(self.base.split("/client-api/")[0]):
            raise SignInError("Sign In App sent a link to somewhere else; stopped.", 502)
        for delay in (1, 2, 4, None):
            try:
                resp = self.http.get(url, params=params, auth=self.auth, headers={"Accept": "application/json"}, timeout=60)
            except Exception as e:  # noqa: BLE001
                if delay is None:
                    raise SignInError(f"Couldn't reach Sign In App ({type(e).__name__}).", 504) from e
                self.sleep(delay)
                continue
            if resp.status_code in (429, 500, 502, 503) and delay is not None:
                self.sleep(delay)
                continue
            break
        if resp.status_code in (401, 403):
            raise SignInError("Sign In App didn't accept the API key and secret. Make a new API client and paste them again.", 401)
        if resp.status_code >= 400:
            raise SignInError(f"Sign In App said {resp.status_code} for {path.split('?')[0]}.", 502)
        try:
            return resp.json()
        except ValueError as e:
            raise SignInError("Sign In App sent something other than JSON.", 502) from e

    def pages(self, path: str, params: dict | None = None) -> list[dict]:
        out, url, seen = [], path, set()
        for _ in range(500):
            if url in seen:
                break
            seen.add(url)
            body = self.get(url, params)
            out += _rows(body)
            nxt = ((body or {}).get("links") or {}).get("next") if isinstance(body, dict) else None
            if not nxt:
                break
            url, params = str(nxt), None
        return out

    def sites(self) -> list[dict]:
        return [{"id": str(s.get("id")), "name": str(s.get("name") or s.get("id"))} for s in _rows(self.get("sites")) if s.get("id") is not None]

    def groups(self) -> list[dict]:
        return [{"id": str(g.get("id")), "name": str(g.get("name") or g.get("id"))} for g in _rows(self.get("groups")) if g.get("id") is not None]

    def members(self, group: str) -> list[dict]:
        out = []
        for m in self.pages(f"groups/{group}/members"):
            if m.get("id") is None:
                continue
            pf = m.get("personal_fields") if isinstance(m.get("personal_fields"), dict) else {}
            out.append({"id": str(m["id"]), "name": str(pf.get("name") or m.get("name") or f"Member {m['id']}"),
                        "email": str(pf.get("email") or m.get("email") or "").strip().lower()})
        return out

    def visits(self, site: str, group: str, first: date, last: date, tz: ZoneInfo) -> dict[str, dict[str, str]]:
        """{day: {member id: first sign-in time "HH:MM"}} for the days, in the school's time."""
        start = datetime(first.year, first.month, first.day, tzinfo=tz)
        end = datetime(last.year, last.month, last.day, tzinfo=tz) + timedelta(days=1) - timedelta(microseconds=1)
        out: dict[str, dict[str, str]] = defaultdict(dict)
        for v in self.pages(f"sites/{site}/history", {"date_from": start.isoformat(), "date_to": end.isoformat(), "group_id": group}):
            who, when = v.get("returning_visitor_id"), _when(v.get("in_datetime"))
            if who is None or when is None:
                continue
            local = (when.replace(tzinfo=tz) if when.tzinfo is None else when.astimezone(tz))
            day, hm = local.date().isoformat(), local.strftime("%H:%M")
            if str(who) not in out[day] or hm < out[day][str(who)]:
                out[day][str(who)] = hm
        return out


def _rows(body) -> list[dict]:
    if isinstance(body, list):
        return [x for x in body if isinstance(x, dict)]
    if isinstance(body, dict):
        for k in ("data", "value", "results"):
            if isinstance(body.get(k), list):
                return [x for x in body[k] if isinstance(x, dict)]
    return []


def _when(v) -> datetime | None:
    s = str(v or "").strip()
    if not s:
        return None
    try:
        return datetime.fromisoformat(s[:-1] + "+00:00" if s.endswith("Z") else s)
    except ValueError:
        return None


# --- Blackbaud ------------------------------------------------------------------------------------------------


def norm_name(v: str) -> str:
    """Enough to match "O’Neil, Ana" to "Ana O'Neil", never so loose two people merge."""
    t = unicodedata.normalize("NFKD", v or "")
    t = "".join(c for c in t if not unicodedata.combining(c)).casefold().strip()
    if t.count(",") == 1:
        a, b = (x.strip() for x in t.split(",", 1))
        if a and b:
            t = f"{b} {a}"
    return " ".join(re.sub(r"[^a-z0-9]+", " ", t).split())


def students(r, role: int) -> list[dict]:
    """Active students with grades: [{"id", "name", "names" (for matching), "email", "grade", "level"}]."""
    out = []
    for u in r.users_extended(str(role)):
        if u.get("id") is None or u.get("inactive") is True or u.get("is_active") is False:
            continue
        first, pref, last = (str(u.get(k) or "").strip() for k in ("first_name", "preferred_name", "last_name"))
        name = " ".join(x for x in (pref or first, last) if x) or str(u.get("display_name") or f"Student {u['id']}")
        legal = " ".join(x for x in (first, last) if x)
        info = u.get("student_info") if isinstance(u.get("student_info"), dict) else {}
        g = info.get("grade_level") if isinstance(info.get("grade_level"), dict) else {}
        grade = str(g.get("abbreviation") or g.get("description") or info.get("grade_level_abbreviation") or "?")
        lvl = info.get("school_level") if isinstance(info.get("school_level"), dict) else {}
        email = u.get("email")
        if isinstance(u.get("email_address"), dict):
            email = email or u["email_address"].get("email")
        out.append({"id": str(u["id"]), "name": name, "first": pref or first, "host": str(u.get("host_id") or u.get("student_id") or ""),
                    "names": list(dict.fromkeys(n for n in (name, legal, str(u.get("display_name") or "")) if n)),
                    "email": str(email or "").strip().lower(), "grade": grade,
                    "level": str(lvl.get("id") or info.get("school_level_id") or "")})
    return out


def absent_ids(r, day: date, levels: list[str], cfg: dict) -> tuple[set[str], int]:
    """Students Blackbaud has absent that day, and how many absence records named no student."""
    ids_wanted = {int(x) for x in cfg.get("absent_ids") or []}
    yes, no = cfg.get("absent_words") or [], cfg.get("not_absent_words") or []
    out, unknown = set(), 0
    for lv in levels:
        for rec in r.values("/v1/attendance", {"level_id": lv, "day": day.isoformat(), "offering_type": cfg.get("offering_type", 1)}):
            if not counts_as_absent(rec, ids_wanted, yes, no):
                continue
            sid = _student_of(rec)
            if sid:
                out.add(sid)
            else:
                unknown += 1
    return out, unknown


def counts_as_absent(rec: dict, ids_wanted: set[int], yes: list[str], no: list[str]) -> bool:
    eid = None
    for v in (rec.get("excuse_type_id"), (rec.get("excuse_type") or {}).get("id") if isinstance(rec.get("excuse_type"), dict) else None):
        if str(v or "").lstrip("-").isdigit():
            eid = int(v)
            break
    if ids_wanted:
        return eid in ids_wanted
    bits = []
    for k in ("excuse_type", "excused_type", "attendance_type", "absence_type", "attendance_category", "category",
              "status", "description", "excuse_description"):
        v = rec.get(k)
        if isinstance(v, dict):
            bits += [str(v.get(x)) for x in ("description", "name", "value", "category") if v.get(x)]
        elif v:
            bits.append(str(v))
    text = " ".join(bits).casefold()
    if any(w in text for w in no):
        return False
    return any(w in text for w in yes)


def _student_of(rec: dict) -> str:
    for v in (rec.get("student_user_id"), rec.get("student_id"), rec.get("user_id"),
              (rec.get("student") or {}).get("id") if isinstance(rec.get("student"), dict) else None,
              (rec.get("user") or {}).get("id") if isinstance(rec.get("user"), dict) else None):
        if str(v or "").isdigit():
            return str(v)
    return ""


def match(studs: list[dict], members: list[dict], own: dict[str, str]) -> tuple[dict[str, str], list[str], list[str]]:
    """Blackbaud student id → Sign In App member id: an admin's match, else one same email, else one same name.
    Returns (matches, unmatched student ids, notes)."""
    ids = {m["id"] for m in members}
    by_email, by_name = defaultdict(list), defaultdict(list)
    for m in members:
        if m["email"]:
            by_email[m["email"]].append(m["id"])
        if norm_name(m["name"]):
            by_name[norm_name(m["name"])].append(m["id"])
    out, unmatched, notes = {}, [], []
    for s in studs:
        if own.get(s["id"]):
            if own[s["id"]] in ids:
                out[s["id"]] = own[s["id"]]
                continue
            notes.append(f"{s['name']}'s match is no longer in Sign In App's student group.")
        if s["email"] and len(by_email.get(s["email"], [])) == 1:
            out[s["id"]] = by_email[s["email"]][0]
            continue
        if s["email"] and len(by_email.get(s["email"], [])) > 1:
            notes.append(f"More than one Sign In App entry has {s['name']}'s email.")
        found = None
        for n in s["names"]:
            hit = by_name.get(norm_name(n), [])
            if len(hit) == 1:
                found = hit[0]
                break
            if len(hit) > 1:
                notes.append(f"More than one Sign In App entry is called {s['name']}.")
        if found:
            out[s["id"]] = found
        else:
            unmatched.append(s["id"])
    twice = defaultdict(list)
    for b, m in out.items():
        twice[m].append(b)
    for m, bs in twice.items():
        if len(bs) > 1:
            names = ", ".join(next(s["name"] for s in studs if s["id"] == b) for b in bs)
            notes.append(f"One Sign In App entry matched several students ({names}): none of them is matched.")
            for b in bs:
                out.pop(b, None)
                unmatched.append(b)
    return out, unmatched, notes


# --- A day -----------------------------------------------------------------------------------------------------


def school_day(d: date) -> bool:
    """A weekday the year ribbon doesn't mark as a break."""
    if d.weekday() >= 5:
        return False
    iso = d.isoformat()
    return not any(k == "break" and a <= iso <= b for _, k, a, b in ss.school().year_marks)


def work_out(days: list[date], cfg: dict | None = None, sia: SignInApp | None = None) -> dict:
    """Read Blackbaud and Sign In App for the days and keep each day's result. {"days": [...], "notes": [...]}"""
    from . import sis

    cfg = cfg or config()
    days = [d for d in days if school_day(d)]
    if not days:
        return {"days": [], "notes": []}
    for k in ("site_id", "student_group"):
        if not cfg.get(k):
            raise SignInError("Choose Sign In App's site and student group first (Setup).")
    p = sis.provider()
    if not hasattr(p, "r"):
        raise SignInError("Sign-in reads absences from Blackbaud; connect Blackbaud first.")
    sia = sia or SignInApp()
    tz = _tz()
    studs = students(p.r, cfg.get("student_role", 14))
    if not studs:
        raise SignInError("Blackbaud returned no active students: nothing was changed.", 502)
    members = sia.members(cfg["student_group"])
    if not members:
        raise SignInError("Sign In App's student group has no members: nothing was changed.", 502)
    matched, unmatched, notes = match(studs, members, {str(k): str(v) for k, v in (cfg.get("matches") or {}).items()})
    staff = sia.members(cfg["staff_group"]) if cfg.get("staff_group") else []
    first, last = min(days), max(days)
    seen = sia.visits(cfg["site_id"], cfg["student_group"], first, last, tz)
    staff_seen = sia.visits(cfg["site_id"], cfg["staff_group"], first, last, tz) if staff else {}
    levels = sorted({s["level"] for s in studs if s["level"]}) or [str(x["id"]) for x in p.levels()]
    unmatched_set = set(unmatched)
    out = []
    for d in days:
        iso = d.isoformat()
        away, unknown = absent_ids(p.r, d, levels, cfg)
        if unknown:
            notes.append(f"{iso}: {unknown} Blackbaud absence record{'s' if unknown != 1 else ''} named no student.")
        day_in = seen.get(iso, {})
        rec = {}
        for s in studs:
            if s["id"] in away:
                rec[s["id"]] = {"s": "absent"}
            elif s["id"] in unmatched_set:
                rec[s["id"]] = {"s": "unmatched"}
            elif matched.get(s["id"]) in day_in:
                rec[s["id"]] = {"s": "in", "at": day_in[matched[s["id"]]]}
            else:
                rec[s["id"]] = {"s": "missing"}
        st = {m["id"]: ({"s": "in", "at": staff_seen.get(iso, {})[m["id"]]} if m["id"] in staff_seen.get(iso, {}) else {"s": "missing"})
              for m in staff}
        _store().put(DAYS, iso, {"students": rec, "staff": st, "at": _now()})
        out.append(iso)
    by_sia = {m["id"]: m for m in members}
    kept = (_store().get(*PEOPLE) or {}).get("students") or {}
    _store().put(*PEOPLE, {"students": {s["id"]: {"name": s["name"], "first": s["first"], "grade": s["grade"], "email": s["email"],
                                                  "host": s["host"], "canvas": (kept.get(s["id"]) or {}).get("canvas", 0),
                                                  "sia": matched.get(s["id"], ""), "sia_name": by_sia.get(matched.get(s["id"], ""), {}).get("name", "")}
                                        for s in studs},
                           "staff": {m["id"]: {"name": m["name"], "email": m["email"]} for m in staff},
                           "members": [{"id": m["id"], "name": m["name"]} for m in members if m["id"] not in set(matched.values())][:2000],
                           "notes": notes[:50], "at": _now()})
    _forget_last_year()
    return {"days": out, "notes": notes}


def _forget_last_year() -> None:
    """Each student's sign-in history is kept for the school year, then removed."""
    s = ss.school()
    t = today()
    y = t.year if t.month >= s.year_start_month else t.year - 1
    start = date(y, s.year_start_month, 1).isoformat()
    for doc in _store().all(DAYS):
        if doc["id"] < start:
            _store().delete(DAYS, doc["id"])


# --- Summaries and who isn't regularly signing in ----------------------------------------------------------------


def _grade_key(g: str) -> tuple:
    m = re.search(r"\d+", g or "")
    return (int(m.group()) if m else 999, g or "")


def day_summary(doc: dict, people: dict) -> dict:
    grades: dict[str, dict] = defaultdict(lambda: {"enrolled": 0, "absent": 0, "expected": 0, "in": 0, "missing": 0, "unmatched": 0})
    missing = defaultdict(list)
    for sid, r in (doc.get("students") or {}).items():
        p = (people.get("students") or {}).get(sid) or {}
        g = grades[p.get("grade") or "?"]
        g["enrolled"] += 1
        if r["s"] == "absent":
            g["absent"] += 1
            continue
        g["expected"] += 1
        if r["s"] == "in":
            g["in"] += 1
        else:
            g["missing"] += 1
            g["unmatched"] += r["s"] == "unmatched"
            missing[p.get("grade") or "?"].append({"id": sid, "name": p.get("name") or sid, "unmatched": r["s"] == "unmatched"})
    total = {k: sum(g[k] for g in grades.values()) for k in ("enrolled", "absent", "expected", "in", "missing", "unmatched")}
    staff = doc.get("staff") or {}
    return {"day": doc["id"], "total": total, "share": _pct(total["in"], total["expected"]),
            "grades": [{"grade": k, **v, "share": _pct(v["in"], v["expected"])} for k, v in sorted(grades.items(), key=lambda x: _grade_key(x[0]))],
            "missing": [{"grade": k, "people": sorted(v, key=lambda x: x["name"].casefold())} for k, v in sorted(missing.items(), key=lambda x: _grade_key(x[0]))],
            "staff": {"in": sum(1 for x in staff.values() if x["s"] == "in"), "of": len(staff),
                      "missing": sorted(((people.get("staff") or {}).get(k, {}).get("name") or k) for k, x in staff.items() if x["s"] != "in")}}


def _pct(a: int, b: int):
    return round(100 * a / b, 1) if b else None


def flagged(docs: list[dict], people: dict, cfg: dict) -> list[dict]:
    """Students not regularly signing in, by the school's rules, on the latest day: [{"id", "name", "grade",
    "streak", "share", "days", "why"}]. Absent days don't count either way."""
    docs = sorted(docs, key=lambda d: d["id"])
    out = []
    for sid, p in (people.get("students") or {}).items():
        marks = [(d["id"], (d.get("students") or {}).get(sid, {}).get("s")) for d in docs]
        marks = [(d, s) for d, s in marks if s in ("in", "missing", "unmatched")]
        if not marks:
            continue
        streak = 0
        for _, s in reversed(marks):
            if s == "in":
                break
            streak += 1
        recent = marks[-cfg["window"]:]
        share = round(100 * sum(1 for _, s in recent if s == "in") / len(recent), 1)
        why = []
        if cfg.get("use_streak") and streak >= cfg["streak"]:
            why.append(f"missed {streak} school days in a row")
        if cfg.get("use_share") and len(recent) >= min(cfg["window"], 3) and share < cfg["share"]:
            why.append(f"signed in on {share:g}% of the last {len(recent)} school days")
        if why:
            out.append({"id": sid, "name": p.get("name") or sid, "grade": p.get("grade") or "?", "streak": streak,
                        "share": share, "days": len(recent), "why": " and ".join(why),
                        "unmatched": marks[-1][1] == "unmatched"})
    return sorted(out, key=lambda x: (_grade_key(x["grade"]), x["name"].casefold()))


def history(sid: str, kind: str = "students") -> list[dict]:
    return [{"day": d["id"], **((d.get(kind) or {}).get(sid) or {"s": "none"})}
            for d in sorted(_store().all(DAYS), key=lambda d: d["id"])]


def _text(sm: dict, flags: list[dict], notes: list[str]) -> str:
    d = date.fromisoformat(sm["day"])
    t = sm["total"]
    lines = [f"*Sign-in — {d.strftime('%A, %B')} {d.day}*",
             f"*Schoolwide:* {t['in']}/{t['expected']} expected students signed in ({_fmt(sm['share'])})",
             f"_Enrolled {t['enrolled']} • Absent {t['absent']} • Not signed in {t['missing']}_", "", "*By grade*"]
    for g in sm["grades"]:
        lines.append(f"• Grade {g['grade']}: *{g['in']}/{g['expected']}* ({_fmt(g['share'])}) — absent {g['absent']}, not signed in {g['missing']}")
    if sm["missing"]:
        lines += ["", "*Expected but not signed in*"] + [f"• Grade {g['grade']}: " + ", ".join(p["name"] for p in g["people"]) for g in sm["missing"]]
    if sm["staff"]["of"]:
        lines += ["", f"*Staff:* {sm['staff']['in']}/{sm['staff']['of']} signed in"]
    if flags:
        lines += ["", "*Not regularly signing in*"] + [f"• {f['name']} (grade {f['grade']}): {f['why']}" for f in flags[:40]]
    if notes:
        lines += ["", "*To look at*"] + [f"• {n}" for n in notes[:8]]
    return "\n".join(lines)


def _fmt(v) -> str:
    return "—" if v is None else f"{v:.1f}%"


def tell(day_iso: str, summary: bool, cfg: dict) -> dict:
    """After a day is worked out: the Slack summary (in the day's summary run), and a message to the people named
    for sign-in about students newly not signing in regularly."""
    from . import notify
    from . import slack as slack_

    people = _store().get(*PEOPLE) or {}
    docs = _store().all(DAYS)
    doc = next((d for d in docs if d["id"] == day_iso), None)
    if not doc:
        return {}
    sm = day_summary(doc, people)
    flags = flagged([d for d in docs if d["id"] <= day_iso], people, cfg)
    posted = False
    if summary and cfg.get("slack_channel") and slack_.on():
        try:
            slack_.call("chat.postMessage", {"channel": cfg["slack_channel"], "text": _text(sm, flags, people.get("notes") or []),
                                             "unfurl_links": False})
            posted = True
        except slack_.SlackError as e:
            raise SignInError(f"Slack didn't take the summary for #{cfg['slack_channel']} ({e.code}): invite the app to the channel.", 502) from e
    alerted = _store().get(*ALERTED) or {}
    alerted.pop("id", None)
    new = [f for f in flags if f["id"] not in alerted]
    for f in flags:
        alerted[f["id"]] = alerted.get(f["id"]) or day_iso
    for sid in [k for k in alerted if k not in {f["id"] for f in flags}]:
        alerted.pop(sid)                                    # back to signing in: they'd be told again next time
    _store().put(*ALERTED, alerted)
    who = set(ss.editor_ids(LIST)) | {int(x) for x in cfg.get("notify") or [] if str(x).isdigit()}
    if new and who:
        names = "; ".join(f"{f['name']} (grade {f['grade']}): {f['why']}" for f in new[:20])
        more = f" and {len(new) - 20} more" if len(new) > 20 else ""
        notify.log(who, f"Sign-in: {len(new)} student{'s' if len(new) != 1 else ''} not signing in regularly",
                   f"{names}{more}. See Records → Sign-in.")
    advisors = 0
    for f in new:
        p = (people.get("students") or {}).get(f["id"]) or {}
        canvas = int(p.get("canvas") or 0)
        if not canvas:
            continue
        if cfg.get("tell_advisors"):
            ids = [a["id"] for a in _advisors(canvas)]
            if ids:
                notify.log(ids, fill(cfg["advisor_subject"], p, f), fill(cfg["advisor_message"], p, f))
                advisors += len(ids)
    return {"posted": posted, "flagged": len(flags), "new": len(new), "told": len(who) if new else 0,
            "advisors": advisors}


def fill(text: str, p: dict, f: dict) -> str:
    vals = {"first": p.get("first") or (p.get("name") or "").split(" ")[0], "name": p.get("name") or "",
            "grade": p.get("grade") or "", "why": f.get("why") or "not signing in regularly"}
    return re.sub(r"\{(\w+)\}", lambda m: str(vals.get(m.group(1), m.group(0))), text)


def _advisors(canvas_id: int) -> list[dict]:
    from .planner import advisors_of

    try:
        return advisors_of(canvas_id)
    except Exception:  # noqa: BLE001 - no advisories set
        return []


def link_canvas(client, account: str) -> int:
    """Each student's Canvas account, by Canvas's SIS ID (the Blackbaud student ID) or login, kept so the job can
    reach them and their advisors without Canvas. Returns how many were linked."""
    people = _store().get(*PEOPLE) or {}
    studs = people.get("students") or {}
    if not studs:
        return 0
    by_sis, by_login = {}, {}
    for u in client.get_all(f"/accounts/{account}/users", {"per_page": 100}):
        if u.get("sis_user_id"):
            by_sis[str(u["sis_user_id"])] = int(u["id"])
        if u.get("login_id"):
            by_login[str(u["login_id"]).lower()] = int(u["id"])
    linked = 0
    for sid, p in studs.items():
        cid = by_sis.get(p.get("host") or "") or by_sis.get(sid) or by_login.get(p.get("email") or "")
        p["canvas"] = cid or 0
        linked += bool(cid)
    people.pop("id", None)
    _store().put(*PEOPLE, {**people, "students": studs, "linked_at": _now()})
    return linked


def run(app, when: str = "") -> dict:
    """The insights-signin job: the day's summary (before 2pm), or the evening's second look."""
    with app.app_context():
        cfg = config()
        if not cfg["on"]:
            return {"skipped": "Sign-in is off"}
        d = today()
        if not school_day(d):
            return {"skipped": "Not a school day"}
        summary = (when or ("summary" if datetime.now(_tz()).hour in SUMMARY_HOURS else "evening")) == "summary"
        started = time.time()
        try:
            res = work_out([d], cfg)
            told = tell(d.isoformat(), summary, cfg)
            st = {"at": _now(), "ok": True, "kind": "summary" if summary else "evening", "day": d.isoformat(),
                  "seconds": round(time.time() - started, 1), **told, "notes": res["notes"][:20]}
        except SignInError as e:
            st = {"at": _now(), "ok": False, "kind": "summary" if summary else "evening", "day": d.isoformat(), "error": e.message}
        except Exception as e:  # noqa: BLE001 - shown on the page and in the setup check
            st = {"at": _now(), "ok": False, "day": d.isoformat(), "error": str(getattr(e, "message", "") or e)[:300]}
        _store().put(*STATUS, st)
        return st


# --- Pages ------------------------------------------------------------------------------------------------------


def can_see() -> bool:
    return bool(session.get("user") and not session.get("student") and (ss.is_admin() or ss.my_id() in ss.editor_ids(LIST)))


def _guard(write: bool = False, admin: bool = False):
    from .desk import _csrf_ok

    if not (session.get("user") and session.get("desk")) or session.get("student"):
        return jsonify({"error": "forbidden", "message": "Open Insights from Canvas first."}), 403
    if not can_see() or (admin and not ss.is_admin()):
        return jsonify({"error": "forbidden", "message": "For Insights admins and the people named for sign-in."}), 403
    if write and not _csrf_ok():
        return jsonify({"error": "csrf", "message": "Reload the page and try again."}), 400
    return None


def _view() -> dict:
    cfg = config()
    people = _store().get(*PEOPLE) or {}
    docs = sorted(_store().all(DAYS), key=lambda d: d["id"])
    days = [day_summary(d, people) for d in docs]
    k, _ = keys()
    return {"config": {**{x: cfg[x] for x in DEFAULTS if x != "matches"}, "matches": cfg.get("matches") or {}},
            "connected": bool(k and cfg["base_url"]), "status": _store().get(*STATUS) or {},
            "latest": days[-1] if days else None,
            "trend": [{"day": x["day"], "share": x["share"], "in": x["total"]["in"], "expected": x["total"]["expected"],
                       "staff": _pct(x["staff"]["in"], x["staff"]["of"])} for x in days],
            "flagged": [{**f, "advisors": ", ".join(a["name"] for a in _advisors(int(((people.get("students") or {}).get(f["id"]) or {}).get("canvas") or 0))),
                         "told": (_store().get(*ALERTED) or {}).get(f["id"], "")} for f in flagged(docs, people, cfg)],
            "notes": people.get("notes") or [], "linked": sum(1 for p in (people.get("students") or {}).values() if p.get("canvas")),
            "unmatched": sorted(({"id": sid, "name": p["name"], "grade": p["grade"]} for sid, p in (people.get("students") or {}).items()
                                 if not p.get("sia")), key=lambda x: x["name"].casefold()),
            "members": people.get("members") or [], "admin": ss.is_admin(), "read_at": people.get("at", ""),
            "students_on": _students_on(), "students": len(people.get("students") or {})}


def _students_on() -> bool:
    from . import notify

    try:
        return notify.students_on()
    except Exception:  # noqa: BLE001
        return False


@bp.route("/api/signin", methods=["GET", "POST"])
def api():
    refused = _guard(write=request.method == "POST", admin=request.method == "POST")
    if refused:
        return refused
    if request.method == "POST":
        try:
            save(request.get_json(silent=True) or {}, (session.get("user") or {}).get("name", ""))
        except (SignInError, ValueError) as e:
            return jsonify({"error": "signin", "message": getattr(e, "message", "Check the numbers.")}), 400
    return jsonify(_view())


@bp.route("/api/signin/lists")
def lists():
    """Sign In App's sites and groups, and Blackbaud's excuse types, for Setup's choices."""
    from . import sis

    refused = _guard(admin=True)
    if refused:
        return refused
    try:
        sia = SignInApp()
        out = {"sites": sia.sites(), "groups": sia.groups()}
    except SignInError as e:
        return jsonify({"error": "signin", "message": e.message}), e.status
    try:
        out["excuses"] = sis.provider().excuse_types()
    except Exception:  # noqa: BLE001 - excuse types are optional
        out["excuses"] = []
    return jsonify(out)


@bp.route("/api/signin/read", methods=["POST"])
def read_now():
    """Work out today (or the last N school days, to build up history) now."""
    refused = _guard(write=True, admin=True)
    if refused:
        return refused
    n = max(1, min(40, int((request.get_json(silent=True) or {}).get("days") or 1)))
    days, d = [], today()
    while len(days) < n and d > today() - timedelta(days=120):
        if school_day(d):
            days.append(d)
        d -= timedelta(days=1)
    try:
        res = work_out(days)
    except SignInError as e:
        return jsonify({"error": "signin", "message": e.message}), e.status
    try:
        from .desk import _client

        link_canvas(_client(), str((session.get("desk") or {}).get("account_id") or "1"))
    except Exception as e:  # noqa: BLE001 - linking to Canvas is for messages; the read still counts
        current_app.logger.info("sign-in: couldn't link students to Canvas: %s", e)
    ss.record("signin", f"Sign-in: read {len(res['days'])} school day(s)")
    return jsonify({**_view(), "read": res["days"]})


def everyone(docs: list[dict], people: dict) -> list[dict]:
    """Every student, least signed in first: school days signed in of those they were expected (not absent)."""
    docs = sorted(docs, key=lambda d: d["id"])
    out = []
    for sid, p in (people.get("students") or {}).items():
        marks = [(d["id"], (d.get("students") or {}).get(sid, {})) for d in docs]
        marks = [(day, r) for day, r in marks if r.get("s") in ("in", "missing", "unmatched")]
        if not marks:
            continue
        ins = [day for day, r in marks if r["s"] == "in"]
        streak = 0
        for _, r in reversed(marks):
            if r["s"] == "in":
                break
            streak += 1
        out.append({"id": sid, "name": p.get("name") or sid, "grade": p.get("grade") or "?", "in": len(ins), "of": len(marks),
                    "share": _pct(len(ins), len(marks)), "streak": streak, "last": ins[-1] if ins else "",
                    "advisors": ", ".join(a["name"] for a in _advisors(int(p.get("canvas") or 0))) if p.get("canvas") else "",
                    "unmatched": marks[-1][1]["s"] == "unmatched"})
    return sorted(out, key=lambda x: (x["share"] if x["share"] is not None else 101, -x["streak"], x["name"].casefold()))


@bp.route("/api/signin/everyone")
def everyone_list():
    refused = _guard()
    if refused:
        return refused
    return jsonify({"students": everyone(_store().all(DAYS), _store().get(*PEOPLE) or {})})


@bp.route("/api/signin/message", methods=["POST"])
def message():
    """A Canvas message, as the signed-in person, to students and/or their advisors: the ones ticked on the page."""
    from . import notify
    from .desk import _client

    refused = _guard(write=True)
    if refused:
        return refused
    body = request.get_json(silent=True) or {}
    ids = [str(x) for x in body.get("ids") or [] if str(x).isdigit()][:200]
    to = set(body.get("to") or [])
    if not ids or not to & {"student", "advisor"}:
        return jsonify({"error": "signin", "message": "Choose students, and whether to write to them, their advisors or both."}), 400
    cfg = config()
    try:
        cfg = {**cfg, **{k: v for k, v in body.items() if k in ("student_subject", "student_message", "advisor_subject", "advisor_message")}}
        for k in ("student_message", "advisor_message"):
            if [f for f in re.findall(r"\{(\w+)\}", cfg[k]) if f not in FIELDS]:
                raise SignInError(f"Messages can use {', '.join('{' + f + '}' for f in FIELDS)}.")
        client = _client()
        if any(not ((_store().get(*PEOPLE) or {}).get("students") or {}).get(i, {}).get("canvas") for i in ids):
            link_canvas(client, str((session.get("desk") or {}).get("account_id") or "1"))
    except SignInError as e:
        return jsonify({"error": "signin", "message": e.message}), 400
    people = (_store().get(*PEOPLE) or {}).get("students") or {}
    flags = {f["id"]: f for f in flagged(_store().all(DAYS), _store().get(*PEOPLE) or {}, config())}
    sent, missing = {"student": 0, "advisor": 0}, []
    for sid in ids:
        p = people.get(sid) or {}
        f = flags.get(sid) or {"why": "not signing in regularly"}
        canvas = int(p.get("canvas") or 0)
        if not canvas:
            missing.append(p.get("name") or sid)
            continue
        if "student" in to and notify.students_on() and notify.send(client, [canvas], fill(cfg["student_subject"], p, f), fill(cfg["student_message"], p, f)):
            sent["student"] += 1
        adv = [a["id"] for a in _advisors(canvas)]
        if "advisor" in to and adv and notify.to_staff(client, adv, fill(cfg["advisor_subject"], p, f), fill(cfg["advisor_message"], p, f)):
            sent["advisor"] += len(adv)
    ss.record("signin", f"Sign-in: messaged {sent['student']} student(s) and {sent['advisor']} advisor(s)")
    return jsonify({"sent": sent, "not_found": missing, "students_on": notify.students_on()})


@bp.route("/api/signin/person")
def person():
    refused = _guard()
    if refused:
        return refused
    sid, kind = str(request.args.get("id") or ""), "staff" if request.args.get("kind") == "staff" else "students"
    people = _store().get(*PEOPLE) or {}
    p = (people.get(kind) or {}).get(sid)
    if not p:
        return jsonify({"error": "signin", "message": "Not found."}), 404
    return jsonify({"id": sid, "kind": kind, "name": p.get("name"), "grade": p.get("grade", ""),
                    "matched": p.get("sia_name") or "", "days": history(sid, kind)})


@bp.route("/api/signin/staff")
def staff_list():
    refused = _guard()
    if refused:
        return refused
    people = _store().get(*PEOPLE) or {}
    docs = sorted(_store().all(DAYS), key=lambda d: d["id"])
    out = []
    for mid, p in (people.get("staff") or {}).items():
        marks = [(d.get("staff") or {}).get(mid, {}).get("s") for d in docs]
        marks = [m for m in marks if m]
        out.append({"id": mid, "name": p["name"], "in": marks.count("in"), "days": len(marks),
                    "share": _pct(marks.count("in"), len(marks)), "today": marks[-1] if marks else ""})
    return jsonify({"staff": sorted(out, key=lambda x: x["name"].casefold())})


@bp.route("/signin")
def page():
    from . import spa

    if not can_see():
        return jsonify({"error": "forbidden", "message": "For Insights admins and the people named for sign-in."}), 403
    return spa.page("signin", "Sign-in") or ("", 404)
