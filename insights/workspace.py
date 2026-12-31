"""The rest of an account manager, inside Account changes: what a school might otherwise pay Patronum (or similar)
for, planned with the accounts and made the same way (by a person from Changes, or by the accounts job when the
school leaves that kind of change to it).

* **Signatures:** each person's Gmail signature from the school's template (staff and students can differ), filled
  in from their name, email and their Google directory title, department and phone. Set as them, only when the
  signature Insights last set differs from the template's.
* **Class shared drives:** one shared drive per class in Blackbaud this year (a class's terms share one), named from
  a pattern, with its teachers as managers and its students in the role the school chooses. Members are added,
  never taken off here.
* **School calendars:** the calendars the school names for staff (or students) added to each person's calendar list.
* **Door access in UniFi Access**, through its API: a user for each person (of the kinds chosen) with the access
  policies chosen, turned off after the grace days when they leave, on again if they return. When it's on, the
  door-access list (CSV) isn't needed.

(Handing a leaver's Drive to someone is planned with the leaving itself, in lifecycle.build.)

What's read: Google's directory (already), each class drive's members, Blackbaud's class rosters for the year, and
UniFi Access's users. What's kept: the signature fingerprint and calendars set for each person (Account changes'
people), and each class's drive ID.
"""

from __future__ import annotations

import hashlib
import html
from datetime import date

from flask import current_app

DRIVES = "class_drives"         # {lead section id: {"drive_id", "name", "year", "at"}}
ROLES = {"reader": "Can view", "commenter": "Can comment", "writer": "Contributor", "fileOrganizer": "Content manager"}
PLACEHOLDERS = ("name", "first", "last", "email", "title", "department", "phone", "school")


def _store():
    return current_app.extensions["request_store"]


def _n(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def render_signature(template: str, person: dict, g: dict, school: str) -> str:
    """The template's lines, each filled in and escaped, joined with line breaks. A line whose placeholders are all
    empty (no title, say) is left out, so there's never a stray "| ". Only text: no HTML from anyone gets through."""
    values = {"name": person.get("name", ""), "first": person.get("first", ""), "last": person.get("last", ""),
              "email": person.get("email", ""), "title": g.get("title", ""), "department": g.get("department", ""),
              "phone": g.get("phone", ""), "school": school}
    out = []
    for line in (template or "").splitlines():
        used = [k for k in PLACEHOLDERS if "{" + k + "}" in line]
        if used and not any(values[k] for k in used):
            continue
        filled = line
        for k in PLACEHOLDERS:
            filled = filled.replace("{" + k + "}", str(values[k]))
        out.append(html.escape(filled.strip()))
    return "<br>".join(x for x in out if x) if any(out) else ""


def fingerprint(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def class_drive_name(pattern: str, c: dict, year: str) -> str:
    name = (pattern or "{course} {identifier} {year}")
    for k, v in (("course", c.get("course", "")), ("identifier", c.get("identifier", "")), ("code", c.get("code", "")),
                 ("year", year), ("teacher", ((c.get("teachers") or [{}])[0]).get("name", ""))):
        name = name.replace("{" + k + "}", str(v))
    return " ".join(name.split())[:100]


def classes(rows: list[dict], today: date) -> list[dict]:
    """Blackbaud's sections as classes: a class's terms (sharing a lead section) are one, with everyone in any of them
    who hasn't left."""
    t = today.isoformat()
    out: dict[int, dict] = {}
    for s in rows:
        c = out.setdefault(s["lead"], {"lead": s["lead"], "course": s["course"], "identifier": s["identifier"],
                                       "code": s.get("code", ""), "teachers": {}, "students": {}})
        for who, box in (("teachers", c["teachers"]), ("students", c["students"])):
            for p in s.get(who) or []:
                if p.get("email") and not (p.get("left") and p["left"] < t):
                    box[p["email"]] = p
    return [{**c, "teachers": list(c["teachers"].values()), "students": list(c["students"].values())} for c in out.values()]


def plan(who: dict[str, dict], present: set[str], state: dict[str, dict], g_by: dict[str, dict], cfg: dict, today: date,
         school: str = "", classes_now: list[dict] | None = None, drives: dict | None = None,
         drive_members: dict | None = None, unifi_users: list[dict] | None = None, year: str = "",
         designed: dict | None = None) -> list[dict]:
    """The extra changes, as Account changes actions. Pure: everything it needs is passed in."""
    from .lifecycle import _act

    actions: list[dict] = []
    t = today.isoformat()
    active = {e for e in present if g_by.get(e) and not g_by[e]["suspended"]}
    # Signatures.
    if cfg.get("signatures_on"):
        for e in sorted(active):
            p = who[e]
            if designed and designed["cfg"].get("templates"):
                # Templates designed on Email signatures (signatures.py) take the place of the plain ones here.
                from . import signatures

                sig = signatures.for_person({**p, "email": e}, g_by[e], designed["cfg"], today, school,
                                            mine=designed["mine"].get(e, {}), urls=designed["urls"])
            else:
                tmpl = cfg.get("signature_staff") if p["kind"] == "staff" else cfg.get("signature_students")
                if not tmpl:
                    continue
                sig = render_signature(tmpl, {**p, "email": e}, g_by[e], school)
            if sig and (state.get(e) or {}).get("signature") != fingerprint(sig):
                actions.append(_act("gmail", "signature", {**p, "email": e}, target="from the school's template",
                                    auto="google_signatures", why="Their signature isn't the school's template.",
                                    html=sig, fp=fingerprint(sig)))
    # School calendars.
    for e in sorted(active):
        p = who[e]
        wanted = cfg.get("staff_calendars" if p["kind"] == "staff" else "student_calendars") or []
        have = set((state.get(e) or {}).get("calendars") or [])
        for cal in wanted:
            if cal not in have:
                actions.append(_act("calendar", "calendar_add", {**p, "email": e}, target=cal, auto="google_calendars",
                                    why="The school adds this calendar to everyone's list."))
    # Class shared drives.
    if cfg.get("drives_on") and classes_now is not None:
        drives, drive_members = drives or {}, drive_members or {}
        student_role = cfg.get("drive_student_role") or "writer"
        for c in classes_now:
            members = [(p["email"], "organizer") for p in c["teachers"]] + [(p["email"], student_role) for p in c["students"]]
            name = class_drive_name(cfg.get("drive_name", ""), c, year)
            box = {"name": name, "kind": "class", "key": str(c["lead"])}
            d = drives.get(str(c["lead"]))
            if not d:
                if members:
                    actions.append(_act("drive", "drive_create", box, target=name, auto="google_drives",
                                        why=f"{_n(len(c['teachers']), 'teacher')} and {_n(len(c['students']), 'student')} in "
                                            "Blackbaud; no shared drive yet.",
                                        lead=str(c["lead"]), year=year, members=members))
                continue
            have = drive_members.get(str(c["lead"])) or {}
            for email, role in members:
                if email not in have:
                    actions.append(_act("drive", "drive_add", {"name": email, "email": email, "kind": "class", "key": email},
                                        target=d["name"], auto="google_drives", why=f"In {c['course']} in Blackbaud.",
                                        drive_id=d["drive_id"], role=role, lead=str(c["lead"])))
    # Door access in UniFi Access.
    if cfg.get("unifi_on") and unifi_users is not None:
        kinds = set(cfg.get("unifi_kinds") or ["staff"])
        u_by = {u["email"]: u for u in unifi_users if u["email"]}
        policies = {"staff": cfg.get("unifi_staff_policies") or [], "student": cfg.get("unifi_student_policies") or []}
        for e in sorted(present):
            p = who[e]
            if p["kind"] not in kinds:
                continue
            u = u_by.get(e)
            if not u:
                actions.append(_act("unifi", "create", {**p, "email": e}, auto="unifi_create",
                                    why="In the school's records, with no door access user.", policies=policies.get(p["kind"], [])))
            elif not u["active"]:
                actions.append(_act("unifi", "activate", {**p, "email": e}, target=u["id"], auto="unifi_create",
                                    why="In the school's records again, with door access turned off."))
        for e, s in sorted(state.items()):
            if e in present or not s.get("first_seen") or s.get("kind") not in kinds:
                continue
            u = u_by.get(e)
            if u and u["active"]:
                gone = s.get("missing_since") or t
                grace = int(cfg.get("grace_student" if s.get("kind") == "student" else "grace_staff") or 0)
                from datetime import timedelta

                due = (date.fromisoformat(gone[:10]) + timedelta(days=grace)).isoformat()
                if s.get("end_date") and s["end_date"] < t:
                    due = min(due, s["end_date"])
                held = (s.get("hold_until") or "") >= t
                actions.append(_act("unifi", "deactivate", {"email": e, "name": s.get("name", ""), "kind": s.get("kind", ""), "key": e},
                                    target=u["id"], due=due, auto="unifi_deactivate", why=f"Not in the school's records since {gone[:10]}.",
                                    **({"held_until": s["hold_until"]} if held else {})))
    return actions


def read(cfg: dict, google, today: date) -> tuple[dict, list[str]]:
    """What the extras need from outside, read at the check: Blackbaud's classes, the drives' members, UniFi's users.
    A part that can't be read becomes a note and is left out of this check."""
    from . import sis
    from .directory import DirectoryError, UniFi

    out: dict = {}
    notes: list[str] = []
    if cfg.get("drives_on") and google is not None:
        try:
            from . import rosters
            from .planner import year_of

            first = year_of(today)
            year = f"{first}-{str(first + 1)[-2:]}"
            p = sis.provider()
            out["classes_now"] = classes(p.academic_rosters(p.year_label(year), rosters.config().get("levels") or []), today)
            out["year"] = year
            drives = {k: v for k, v in ((d["id"], d) for d in _store().all(DRIVES)) if v.get("year") == year}
            out["drives"] = drives
            out["drive_members"] = {k: google.drive_members(v["drive_id"]) for k, v in drives.items()}
        except Exception as e:  # noqa: BLE001 - the rest of the check still runs
            notes.append(f"Class shared drives weren't checked: {str(getattr(e, 'message', '') or e)[:200]}")
    if cfg.get("signatures_on"):
        try:
            from . import signatures

            scfg = signatures.config()
            if scfg.get("templates"):
                out["designed"] = {"cfg": scfg, "urls": signatures.urls(),
                                   "mine": {d["id"]: {**(d.get("values") or {}), "_photo": d.get("photo") or {}}
                                            for d in _store().all(signatures.MINE)}}
        except Exception as e:  # noqa: BLE001
            notes.append(f"Designed signatures weren't read: {str(e)[:200]}")
    if cfg.get("unifi_on"):
        try:
            out["unifi_users"] = UniFi(cfg.get("unifi_url", "")).users()
        except DirectoryError as e:
            notes.append(f"Door access wasn't checked: {e.message}")
    return out, notes


def apply_one(a: dict, cfg: dict, google) -> dict:
    """Make one extra change. Raises on failure (Account changes records why)."""
    from . import lifecycle
    from .directory import DirectoryError, UniFi

    sysname, verb = a["system"], a["verb"]
    if sysname in ("gmail", "drive", "calendar") or verb == "transfer":
        if google is None:
            raise DirectoryError("Google Workspace isn't set up here.", 409)
    if verb == "signature":
        google.set_signature(a["email"], a["html"])
        lifecycle._upsert(lifecycle.PEOPLE, a["email"], lambda d: {**(d or {}), "signature": a["fp"]})
    elif verb == "calendar_add":
        google.add_calendar(a["email"], a["target"])
        lifecycle._upsert(lifecycle.PEOPLE, a["email"], lambda d: {
            **(d or {}), "calendars": sorted(set((d or {}).get("calendars") or []) | {a["target"]})})
    elif verb == "drive_create":
        if _store().get(DRIVES, a["lead"]):
            return {"ok": True, "note": "Made already."}
        drive_id = google.create_shared_drive(a["target"], f"insights-{a['year']}-{a['lead']}")
        _store().put(DRIVES, a["lead"], {"drive_id": drive_id, "name": a["target"], "year": a["year"], "at": lifecycle._now()})
        failed = []
        for email, role in a.get("members") or []:
            try:
                google.add_drive_member(drive_id, email, role)
            except DirectoryError as e:
                failed.append(f"{email}: {e.message[:80]}")
        if failed:
            return {"ok": True, "note": "Made; some members weren't added (the next check lists them): " + "; ".join(failed[:3])}
    elif verb == "drive_add":
        google.add_drive_member(a["drive_id"], a["email"], a["role"])
    elif verb == "transfer":
        users = {u["email"]: u for u in google.users()}
        frm, to = users.get(a["email"]), users.get(a["target"])
        if not frm or not to or to["suspended"]:
            raise DirectoryError(f"{a['target']} isn't an active Google account here." if frm else "Their account is gone.", 409)
        google.transfer_drive(frm["id"], to["id"])
        lifecycle._upsert(lifecycle.PEOPLE, a["email"], lambda d: {**(d or {}), "transferred_at": lifecycle._now(), "transferred_to": a["target"]})
    elif sysname == "unifi":
        u = UniFi(cfg.get("unifi_url", ""))
        if verb == "create":
            u.create(a["email"], a.get("first", ""), a.get("last", ""), a.get("student_id", ""), a.get("policies") or [])
        elif verb in ("activate", "deactivate"):
            u.set_active(a["target"], verb == "activate", a["email"])
        else:
            raise DirectoryError(f"Insights doesn't {verb} in UniFi Access.", 500)
    else:
        raise DirectoryError(f"Insights doesn't do {sysname} {verb}.", 500)
    return {"ok": True}
