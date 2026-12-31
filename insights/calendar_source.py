"""What class calendars read from Blackbaud, and how they check it, as the school's own sync script learned to.

The lessons, each from something that went wrong in a real school year:

* **One day and one offering type a request.** ``/v1/schedules/meetings`` can silently leave rows out of a
  request that spans several days or several offering types, so each request asks for one day of one type
  (Academics, Activities, Advisory), several at a time.
* **Check it against the rosters and the Academic Master Schedule.** Meetings can still be missing (an
  Intensive's second block, say). A section's block, from its roster (or its title, or the one block it's
  seen meeting in), and the Master Schedule's times for that block, give the meetings the section should
  have between its roster's first enrolment and last departure. Missing ones are added back; anything that
  doesn't add up is an issue, and a strict check stops the run before Google is touched.
* **Fail closed.** A request that fails, or a Blackbaud that suddenly says there are no meetings at all, stops
  the run: calendars are left as they are rather than emptied.

Only reads. Rooms Blackbaud fills with nonsense (-2147483648 and the like) are left out.
"""

from __future__ import annotations

import math
import re
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, timedelta
from urllib.parse import parse_qs, urlparse

TYPES = {1: ("/v1/academics/rosters", "Academics"), 2: ("/v1/activities/rosters", "Activities"),
         3: ("/v1/advisories/rosters", "Advisory")}
MASTER = "/v1/academics/schedules/master"
MEETINGS = "/v1/schedules/meetings"


class SourceError(Exception):
    def __init__(self, message: str, issues: list | None = None):
        super().__init__(message)
        self.message = message
        self.issues = issues or []


# --- Small helpers -----------------------------------------------------------------------------------------


def clean(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and math.isnan(v):
        return ""
    s = str(v).strip()
    return "" if s.lower() in ("nan", "none", "null") else s


def room(v) -> str:
    """A room people can use: no numeric sentinels (-2147483648), zeros or absurd numbers."""
    s = clean(v)
    if not s or s.lower() in ("n/a", "na"):
        return ""
    try:
        n = float(s)
    except ValueError:
        return s
    if not math.isfinite(n) or n <= 0 or abs(n) > 1_000_000:
        return ""
    return str(int(n)) if n.is_integer() else s


def hhmm(v) -> str:
    """The time of day as written (Blackbaud's offsets on its 1900 dates are not to be trusted)."""
    m = re.search(r"(\d{1,2}):(\d{2})", clean(v))
    return f"{int(m.group(1)):02d}:{m.group(2)}" if m else ""


def _day(v) -> str:
    m = re.match(r"(\d{4}-\d{2}-\d{2})", clean(v))
    return m.group(1) if m else ""


def all_values(r, path: str, params: dict | None = None, pages: int = 200) -> list:
    """A collection's items, following next_link (rosters come in pages)."""
    out, seen, params = [], set(), dict(params or {})
    for _ in range(pages):
        sig = (path, tuple(sorted((str(k), str(v)) for k, v in params.items())))
        if sig in seen:
            break
        seen.add(sig)
        body = r.read(path, params)
        if isinstance(body, list):
            return out + body
        out += list((body or {}).get("value") or [])
        nxt = (body or {}).get("next_link") or ((body or {}).get("links") or {}).get("next")
        if not nxt:
            break
        u = urlparse(str(nxt))
        if "/school/" in u.path:
            path = "/" + u.path.split("/school/", 1)[1].lstrip("/")
        params = {k: v[-1] for k, v in parse_qs(u.query).items()} or params
    return out


# --- Rosters ----------------------------------------------------------------------------------------------


def _leader(ru: dict) -> bool:
    lead = ru.get("leader")
    if isinstance(lead, bool):
        return lead
    return bool(isinstance(lead, dict) and (lead.get("is_leader") or lead.get("is_faculty")))


def _name(u: dict) -> str:
    return f"{u.get('preferred_name') or u.get('first_name') or ''} {u.get('last_name') or ''}".strip()


def sections(r, label: str, levels: list, types: list[int]) -> tuple[dict[int, dict], dict[str, str]]:
    """Every section of the year for the offering types: {id: section}, and Blackbaud user ids to emails."""
    out: dict[int, dict] = {}
    emails: dict[str, str] = {}
    for t in types:
        path = TYPES[t][0]
        for lv in levels or [None]:
            params = {"school_year": label, **({"school_level": lv} if lv is not None else {})}
            for item in all_values(r, path, params):
                sec = item.get("section") if isinstance(item.get("section"), dict) else item
                if not isinstance(sec, dict) or sec.get("id") is None:
                    continue
                off = sec.get("offering") or {}
                blk = sec.get("block") if isinstance(sec.get("block"), dict) else {}
                rm = sec.get("room") if isinstance(sec.get("room"), dict) else {}
                teachers, students = [], []
                for ru in item.get("roster") or sec.get("roster") or []:
                    u = ru.get("user") or {}
                    if u.get("id") is None:
                        continue
                    email = clean(u.get("email")).lower()
                    if email:
                        emails[str(u["id"])] = email
                    row = {"id": str(u["id"]), "email": email, "name": _name(u),
                           "enrolled": _day(ru.get("enroll_date")), "left": _day(ru.get("depart_date"))}
                    (teachers if _leader(ru) else students).append(row)
                level = (off.get("school_level") or {}) if isinstance(off.get("school_level"), dict) else {}
                out[int(sec["id"])] = {
                    "id": int(sec["id"]), "type": t, "name": clean(sec.get("name")),
                    "identifier": clean(sec.get("identifier")),
                    "course": clean(off.get("name")) or clean(sec.get("name")), "code": clean(off.get("course_code")),
                    "block": clean(blk.get("name")) or clean(sec.get("block_name")),
                    "block_id": clean(blk.get("id")) or clean(sec.get("block_id")),
                    "room": room(rm.get("name")) or room(sec.get("room_name")) or (f"Room {room(rm.get('number'))}" if room(rm.get("number")) else ""),
                    "level_id": clean(level.get("id")) or (str(lv) if lv is not None else ""),
                    "teachers": teachers, "students": students}
    return out, emails


# --- Meetings, a day and a type at a time --------------------------------------------------------------------


def _meeting(m: dict, t: int) -> dict | None:
    sid, day = m.get("section_id"), _day(m.get("meeting_date"))
    start, end = hhmm(m.get("start_time")), hhmm(m.get("end_time"))
    if not sid or not day or not start or not end:
        return None
    teachers = []
    for x in m.get("teachers") or []:
        if isinstance(x, dict):
            teachers.append({"id": clean(x.get("id") or x.get("user_id") or x.get("faculty_user_id")),
                             "email": clean(x.get("email")).lower(), "name": clean(x.get("name")) or _name(x)})
    if clean(m.get("faculty_user_id")) and not any(x["id"] == clean(m.get("faculty_user_id")) for x in teachers):
        teachers.append({"id": clean(m.get("faculty_user_id")), "email": clean(m.get("faculty_email")).lower(),
                         "name": clean(m.get("faculty_name"))})
    return {"section": int(float(sid)), "day": day, "start": start, "end": end, "type": t,
            "title": clean(m.get("section_name")) or clean(m.get("course_title")) or clean(m.get("group_name")),
            "block": clean(m.get("block_name")), "block_id": clean(m.get("block_id")),
            "room": room(m.get("room_name")) or (f"Room {room(m.get('room_number'))}" if room(m.get("room_number")) else ""),
            "teachers": teachers}


def meetings(r, days: list[date], types: list[int], workers: int = 6) -> list[dict]:
    """Every meeting of those days, one day and one type a request, several requests at once. Any failure stops
    the whole read: a partial read must never look like a schedule."""
    tasks = [(d, t) for d in days for t in types]
    out: list[dict] = []

    def one(task):
        d, t = task
        rows = r.values(MEETINGS, {"start_date": d.isoformat(), "end_date": d.isoformat(), "offering_types": str(t)})
        return [x for x in (_meeting(m, t) for m in rows) if x]

    if not tasks:
        return out
    out += one(tasks[0])                          # first on its own, so a sign-in problem shows once
    if len(tasks) > 1:
        with ThreadPoolExecutor(max_workers=max(1, min(workers, len(tasks) - 1))) as pool:
            futures = [pool.submit(one, t) for t in tasks[1:]]
            for f in as_completed(futures):
                try:
                    out += f.result()
                except Exception:
                    for other in futures:
                        other.cancel()
                    raise
    seen, unique = set(), []
    for m in sorted(out, key=lambda m: (m["day"], m["start"], m["section"])):
        k = (m["section"], m["day"], m["start"])
        if k not in seen:
            seen.add(k)
            unique.append(m)
    return unique


# --- The Academic Master Schedule ------------------------------------------------------------------------


def master(r, levels: list[dict], types: list[int], first: date, last: date, chunk: int = 7) -> tuple[list[dict], list[dict]]:
    """Each block's times on each day, per level and type: ([{day, level, type, block, block_id, start, end}], issues)."""
    occ, issues = [], []
    for lv in levels:
        for t in types:
            start = first
            while start <= last:
                end = min(last, start + timedelta(days=chunk - 1))
                params = {"level_num": lv["num"], "start_date": f"{start}T00:00:00", "end_date": f"{end}T23:59:59",
                          "offering_type": t}
                body = r.read(MASTER, params)
                found = _master_blocks(body, lv, t)
                if not found and _nonempty(body):
                    issues.append({"kind": "master_unread", "detail": f"Blackbaud's Master Schedule for {lv['name']} "
                                   f"{start} to {end} had data Insights couldn't read as blocks and times."})
                occ += found
                start = end + timedelta(days=1)
    seen, out = set(), []
    for o in occ:
        k = (o["day"], o["level"], o["type"], o["block_id"], o["block"].lower(), o["start"], o["end"])
        if k not in seen:
            seen.add(k)
            out.append(o)
    return out, issues


def _nonempty(body) -> bool:
    if isinstance(body, list):
        return bool(body)
    if isinstance(body, dict):
        return any(isinstance(v, list) and v for v in body.values())
    return False


def _master_blocks(body, lv: dict, t: int) -> list[dict]:
    """Day/block/time rows from any of the Master Schedule's shapes (days → sets → blocks, or flat)."""
    out = []
    day_keys = ("date", "schedule_date", "meeting_date", "day_date", "calendar_date", "calendar_day", "calendarDay")

    def first(d: dict, keys) -> str:
        for k in keys:
            if clean(d.get(k)):
                return clean(d.get(k))
        return ""

    def walk(v, day: str, path: str):
        if isinstance(v, dict):
            day = _day(first(v, day_keys)) or day
            start, end = hhmm(first(v, ("start_time", "startTime", "begin_time"))), hhmm(first(v, ("end_time", "endTime", "stop_time")))
            raw = v.get("block")
            bid, bname = clean(v.get("block_id") or v.get("blockId")), clean(v.get("block_name") or v.get("blockName"))
            if isinstance(raw, dict):
                bid, bname = bid or clean(raw.get("id")), bname or clean(raw.get("name") or raw.get("description"))
            elif raw is not None:
                bname = bname or clean(raw)
            if "block" in path.lower():
                bid, bname = bid or clean(v.get("id")), bname or clean(v.get("name") or v.get("description"))
            if day and start and end and (bid or bname) and not (v.get("is_canceled") or v.get("isCanceled")):
                out.append({"day": day, "level": lv["num"], "type": t, "block": bname, "block_id": bid,
                            "start": start, "end": end})
            for k, child in v.items():
                walk(child, day, f"{path}/{k}")
        elif isinstance(v, list):
            for i, child in enumerate(v):
                walk(child, day, f"{path}[{i}]")

    walk(body, "", "")
    return out


# --- The check --------------------------------------------------------------------------------------------


def _norm(s: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", (s or "").lower()))


def check(found: list[dict], secs: dict[int, dict], occ: list[dict], first: date, last: date,
          level_of: dict[str, str], min_coverage: float = 0.8) -> dict:
    """Add back meetings the Master Schedule says a section had but schedules/meetings left out.

    {"meetings", "recovered", "issues", "warnings", "expected", "matched"}. Issues mean the data doesn't add up
    and a strict check should stop before touching anyone's calendar."""
    observed = {(m["section"], m["day"], m["start"]) for m in found}
    by_section: dict[int, list[str]] = defaultdict(list)
    blocks_seen: dict[int, set] = defaultdict(set)
    for m in found:
        by_section[m["section"]].append(m["day"])
        if m["block"] or m["block_id"]:
            blocks_seen[m["section"]].add((m["block_id"], m["block"]))
    by_level_type: dict[tuple, list[dict]] = defaultdict(list)
    for o in occ:
        by_level_type[(str(o["level"]), o["type"])].append(o)
    issues, warnings, recovered = [], [], []
    expected_total = matched_total = 0
    lo, hi = first.isoformat(), last.isoformat()

    def matches(sec, o):
        if sec["block_id"] and o["block_id"] and sec["block_id"] == o["block_id"]:
            return True
        return bool(sec["block"] and o["block"] and sec["block"].lower() == o["block"].lower())

    for sid, sec in secs.items():
        key = (level_of.get(sec["level_id"], ""), sec["type"])
        occs = by_level_type.get(key, [])
        if not occs:
            continue                                   # no Master Schedule for this level and type: nothing to check
        source = "roster" if (sec["block"] or sec["block_id"]) else ""
        sec = dict(sec)
        if not source:
            names = {(o["block_id"], o["block"]) for o in occs if o["block"]}
            title = _norm(sec["name"])
            hits = sorted({p for p in names if _norm(p[1]) and (_norm(p[1]) in title)})
            seen_blocks = sorted(blocks_seen.get(sid, set()))
            if len(hits) == 1:
                sec["block_id"], sec["block"], source = hits[0][0], hits[0][1], "title"
            elif len(hits) > 1:
                issues.append({"kind": "block_ambiguous", "section": sid, "title": sec["name"],
                               "detail": f"{sec['name']}: its title matches more than one block ({', '.join(h[1] for h in hits)})."})
                continue
            elif len(seen_blocks) == 1:
                sec["block_id"], sec["block"], source = seen_blocks[0][0], seen_blocks[0][1], "seen"
            else:
                if by_section.get(sid):
                    warnings.append({"kind": "no_block", "section": sid, "title": sec["name"]})
                continue
        cands = [o for o in occs if matches(sec, o)]
        if not cands:
            if by_section.get(sid) and any(lo <= d <= hi for d in by_section[sid]):
                issues.append({"kind": "not_in_master", "section": sid, "title": sec["name"],
                               "detail": f"{sec['name']} meets ({sec['block'] or 'no block'}) but the Master Schedule has no times for its block."})
            continue
        people = sec["students"] or sec["teachers"]
        starts = [p["enrolled"] for p in people if p.get("enrolled")]
        ends = [(date.fromisoformat(p["left"]) - timedelta(days=1)).isoformat() for p in people if p.get("left")]
        if starts and ends:                           # a departure date is the first day they're gone
            a, b = max(lo, min(starts)), min(hi, max(ends))
        elif starts:
            a, b = max(lo, min(starts)), hi
        elif by_section.get(sid):
            a, b = max(lo, min(by_section[sid])), min(hi, max(by_section[sid]))
        else:
            continue                                   # can't tell when it meets: don't guess
        want = {(sid, o["day"], o["start"]): o for o in cands if a <= o["day"] <= b}
        if not want:
            continue
        have = set(want) & observed
        expected_total += len(want)
        matched_total += len(have)
        missing = sorted(set(want) - observed, key=lambda k: (k[1], k[2]))
        if not missing:
            continue
        coverage = len(have) / len(want)
        if source == "seen" and not (len(have) >= 2 and coverage >= min_coverage):
            issues.append({"kind": "low_confidence", "section": sid, "title": sec["name"],
                           "detail": f"{sec['name']}: {len(missing)} meetings seem missing, but its block was only seen in "
                                     f"meetings and too few of its meetings line up to add them back."})
            continue
        for k in missing:
            o = want[k]
            recovered.append({"section": sid, "day": o["day"], "start": o["start"], "end": o["end"], "type": sec["type"],
                              "title": sec["name"], "block": sec["block"] or o["block"], "block_id": sec["block_id"] or o["block_id"],
                              "room": sec["room"], "teachers": [{"id": t["id"], "email": t["email"], "name": t["name"]} for t in sec["teachers"]],
                              "recovered": True})
    if found and expected_total and not matched_total:
        issues.append({"kind": "no_alignment", "detail": f"None of the {expected_total} meetings the Master Schedule "
                       f"expects lined up with the {len(found)} Blackbaud listed: something has changed in how Blackbaud answers."})
    return {"meetings": sorted(found + recovered, key=lambda m: (m["day"], m["start"], m["section"])),
            "recovered": recovered, "issues": issues, "warnings": warnings,
            "expected": expected_total, "matched": matched_total}
