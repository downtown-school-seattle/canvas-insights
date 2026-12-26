"""Everything Docket reads or changes, with who-may-do-what checked in one place.

Pages never touch the store directly: they make a Docket for the signed-in
person and call its methods. Each method checks access before reading or
writing, so a page that forgets a check can't leak a project.

Who can do what in a project (project_level):
- admins (the named Insights admins) can do everything everywhere
- project leads can do everything in their project
- staff: on an open ("staff") project, the team's members (people added to the
  team in Docket, or in its Google Group) can edit and other staff can comment;
  on a private project, only people added to it
- guests (outside accounts, the "guest" role) see only projects they were
  added to, while the project and team allow guests and their access hasn't
  ended, and never more than "edit". Projects they can't see look like
  projects that don't exist.

Who can use Docket at all: faculty and staff who open it from Canvas
(bridge.py), once they're on Docket's people list, which the first visit puts
them on. An admin can take someone off it.

Tasks outside any project (TASK-1, ...) belong to whoever made them: only they
and the person it's assigned to can see it. Admins can't, by design.
Archived projects stay readable, but only their leads can change anything,
starting with bringing them back.
"""

from __future__ import annotations

import logging
import re
import secrets
from collections import Counter, defaultdict
from contextlib import contextmanager
from datetime import date, timedelta

from .school import audit
from .school import GroupLookupError

from . import asks, dates
from .model import (MAX_SECTIONS, doc_mentions, doc_text, rich_doc, text_doc)
from .model import (GOAL_STATUSES, GUEST_LEVELS, LEVELS, MAX_CHECKLIST, MAX_COMMENT, MAX_LINKS, MAX_NAME, MAX_TEAM,
                    MAX_TASK_GOALS, MAX_TEXT, MAX_TITLE, MAX_WAITS_ON, OWN_KEY, MAX_ASSIGNEES, MAX_SUBTASKS, assignees_of, PRIORITIES, REPEAT_LABEL, REPEATS, STATUS_LABEL,
                    STATUSES, TASK_KEY, Forbidden, Invalid, NotFound, at_least, email, iso_date, labels, link_kind,
                    link_url, name_from_email, now, one_of, optional_email, project_key, slack_channel, stronger, text)

log = logging.getLogger(__name__)
PROJECT_KEY_OK = re.compile(r"^[A-Z][A-Z0-9]{1,5}$")
# What a task outside any project carries in place of a project.
OWN = {"id": None, "key": OWN_KEY, "name": "Own tasks", "own": True, "visibility": "private", "team": None,
       "team_id": None, "leads": [], "members": [], "archived": False}
MENTION = re.compile(r"(?<![\w@])@([A-Za-z0-9._+-]+(?:@[A-Za-z0-9.-]+\.[A-Za-z]{2,})?)")


class NoHooks:
    def on(self, event: str, **data) -> None:
        pass


class Docket:
    def __init__(self, store, user, groups, domains=frozenset(), hooks=None, on: date | None = None):
        self.store = store
        self.user = user
        self.me = user.email
        self.groups = groups
        self.domains = frozenset(domains)
        self.hooks = hooks or NoHooks()
        self.today = on or dates.today()
        self.admin = user.has_role("admin")
        self.guest = user.is_guest
        self._teams: dict[str, dict] | None = None
        self._projects: dict[str, dict] | None = None
        self._people: dict[str, dict] | None = None
        self._membership: dict[tuple[str, str], bool] = {}
        self._can_use: bool | None = None
        self._bulk: dict[str, list[dict]] | None = None

    @contextmanager
    def in_bulk(self):
        """Several tasks made or moved in one go: each person given some hears once,
        and the team's Slack channel doesn't get a line for each."""
        self._bulk, self.hooks.quiet = {}, True
        try:
            yield
        finally:
            given, self._bulk, self.hooks.quiet = self._bulk, None, False
            for person, tasks in given.items():
                first, n = tasks[0], len(tasks)
                self._notify(person, f"{self.full_name(self.me)} assigned you " + (first["key"] if n == 1 else
                             f"{n} tasks, starting with {first['key']}"), first, "assigned")

    # --- People -----------------------------------------------------------------

    def people(self) -> dict[str, dict]:
        if self._people is None:
            self._people = {p["id"]: p for p in self.store.find("people")}
        return self._people

    def name(self, address: str | None) -> str:
        if not address:
            return "Nobody"
        if address == self.me:
            return "You"
        person = self.people().get(address)
        return (person or {}).get("name") or name_from_email(address)

    def full_name(self, address: str) -> str:
        person = self.people().get(address)
        return (person or {}).get("name") or name_from_email(address)

    def seen(self) -> None:
        """Remember this person, so others can find and name them."""
        person = self.people().get(self.me)
        if person is None or person.get("guest") != self.guest:
            doc = {**(person or {}), "email": self.me, "guest": self.guest, "first_seen": (person or {}).get("first_seen") or now()}
            self.store.set("people", self.me, doc)
            self.people()[self.me] = {**doc, "id": self.me}

    def set_email_prefs(self, chosen: dict) -> None:
        """Which notifications also come by email (see integrations.EMAIL_KINDS)."""
        from .integrations import EMAIL_DEFAULTS
        prefs = {k: bool(chosen.get(k)) for k in EMAIL_DEFAULTS} | {"off": bool(chosen.get("off"))}
        self.store.update("people", self.me, {"email_prefs": prefs})
        self._people = None

    def set_slack_prefs(self, chosen: dict) -> None:
        """Which notifications also come as a Slack direct message."""
        from .integrations import SLACK_DEFAULTS
        prefs = {k: bool(chosen.get(k)) for k in SLACK_DEFAULTS} | {"off": bool(chosen.get("off"))}
        self.store.update("people", self.me, {"slack_prefs": prefs})
        self._people = None

    def set_my_name(self, value: str) -> None:
        value = text(value, "Your name", MAX_NAME)
        self.store.update("people", self.me, {"name": value or None})
        self._people = None

    def is_school_account(self, address: str) -> bool:
        return not self.domains or address.rsplit("@", 1)[1] in self.domains

    def in_group(self, address: str, group: str | None) -> bool:
        if not group:
            return False
        key = (address, group)
        if key not in self._membership:
            try:
                self._membership[key] = self.groups.is_member(address, group)
            except GroupLookupError as e:
                log.error("docket: %s", e)  # a failed check denies
                self._membership[key] = False
        return self._membership[key]

    def group_members(self, group: str | None) -> list[str]:
        if not group:
            return []
        try:
            return self.groups.members(group)
        except GroupLookupError as e:
            log.error("docket: %s", e)
            return []

    # --- Docket's people list -------------------------------------------------------

    def _ways_in(self, address: str) -> list[str]:
        """How a staff member comes to be on Docket: added, a team, or a project."""
        ways = []
        if (self.people().get(address) or {}).get("member"):
            ways.append("Added")
        for t in self._all_teams().values():
            if self.in_team(t, address):
                ways.append(f"Team: {t['name']}")
        for p in self._all_projects().values():
            if address in p.get("leads", []) or any(m["email"] == address and not m.get("guest")
                                                     for m in p.get("members", [])):
                ways.append(f"Project: {p['key']}")
        return ways

    def can_use(self) -> bool:
        if self._can_use is None:
            self._can_use = self.admin or self.guest or bool(self._ways_in(self.me))
        return self._can_use

    def _admin_only(self) -> None:
        if not self.admin:
            raise Forbidden("Only admins can manage who uses Docket.")

    def directory(self) -> dict:
        """Everyone on Docket and how, plus people who signed in but haven't been added."""
        self._admin_only()
        everyone = set(self.people())
        for t in self._all_teams().values():
            everyone |= set(t.get("members", [])) | set(t.get("leads", [])) | set(self.group_members(t.get("group")))
        for p in self._all_projects().values():
            everyone |= set(p.get("leads", [])) | {m["email"] for m in p.get("members", []) if not m.get("guest")}
        members, waiting = [], []
        for a in everyone:
            person = self.people().get(a) or {}
            if person.get("guest") or not self.is_school_account(a):
                continue
            row = {"email": a, "name": self.full_name(a), "ways": self._ways_in(a),
                   "first_seen": person.get("first_seen"), "added": bool(person.get("member")), "you": a == self.me}
            (members if row["ways"] or a == self.me else waiting).append(row)
        members.sort(key=lambda r: r["name"].lower())
        waiting.sort(key=lambda r: str(r["first_seen"] or ""), reverse=True)
        return {"members": members, "waiting": waiting}

    def add_person(self, address) -> None:
        self._admin_only()
        address = email(address)
        if not self.is_school_account(address):
            raise Invalid("Only people at school go on Docket's list. Add someone from outside to a project as a guest.")
        person = self.people().get(address)
        doc = {**(person or {}), "email": address, "member": True, "added_by": self.me, "added": now()}
        doc.pop("id", None)
        doc.setdefault("guest", False)
        self.store.set("people", address, doc)
        audit(self.me, "added person", address)
        self._people = None

    def remove_person(self, address) -> None:
        self._admin_only()
        address = email(address)
        if address in self.people():
            self.store.update("people", address, {"member": False})
        audit(self.me, "removed person", address)
        self._people = None

    # --- Guests: people from outside school. Off here, because everyone signs in
    # through Canvas and Docket is for faculty and staff. The rules below still know
    # about guests (and are tested), so a team can't be opened to them by mistake.

    guests_on = False

    def _guests(self, wanted) -> bool:
        return bool(wanted) and self.guests_on

    # --- Teams ------------------------------------------------------------------

    def _all_teams(self) -> dict[str, dict]:
        if self._teams is None:
            self._teams = {t["id"]: t for t in self.store.find("teams")}
        return self._teams

    def in_team(self, team: dict | None, address: str | None = None) -> bool:
        address = address or self.me
        if team is None or not self.is_school_account(address):
            return False
        if address in team.get("members", []) or address in team.get("leads", []):
            return True
        return self.in_group(address, team.get("group"))

    def team_members(self, team: dict) -> list[dict]:
        """Everyone in a team: added in Docket (maybe as a lead), or in its Google Group."""
        leads, added = set(team.get("leads", [])), set(team.get("members", []))
        from_group = set(self.group_members(team.get("group")))
        rows = [{"email": a, "name": self.full_name(a), "lead": a in leads, "added": a in leads | added,
                 "via_group": a in from_group} for a in leads | added | from_group]
        return sorted(rows, key=lambda r: (not r["lead"], r["name"].lower()))

    def can_manage_team(self, team: dict) -> bool:
        return self.admin or (not self.guest and self.me in team.get("leads", []))

    def add_team_member(self, team_id, address, lead=False) -> None:
        team = self.team(team_id)
        if not self.can_manage_team(team):
            raise Forbidden("Only the team's leads and admins can add people.")
        address = email(address, "Email")
        if not self.is_school_account(address):
            raise Invalid("Teams are for people at school. Add someone from outside to a project instead.")
        members = [a for a in team.get("members", []) if a != address]
        leads = [a for a in team.get("leads", []) if a != address]
        (leads if lead else members).append(address)
        if len(members) + len(leads) > MAX_TEAM:
            raise Invalid(f"A team can have up to {MAX_TEAM} people added in Docket. Use a Google Group for more.")
        self.store.update("teams", team_id, {"members": sorted(members), "leads": sorted(leads)})
        audit(self.me, "added to team", team_id, who=address, lead=bool(lead))
        self._teams = None

    def remove_team_member(self, team_id, address) -> None:
        team = self.team(team_id)
        if not self.can_manage_team(team):
            raise Forbidden("Only the team's leads and admins can remove people.")
        leads = [a for a in team.get("leads", []) if a != address]
        if team.get("leads") and not leads and not self.admin:
            raise Invalid("A team needs at least one lead. Make someone else a lead first.")
        self.store.update("teams", team_id, {"members": [a for a in team.get("members", []) if a != address],
                                             "leads": leads})
        audit(self.me, "removed from team", team_id, who=address)
        self._teams = None

    def teams(self) -> list[dict]:
        if self.guest or not self.can_use():
            return []
        return sorted(self._all_teams().values(), key=lambda t: t["name"].lower())

    def team(self, team_id: str) -> dict:
        team = self._all_teams().get(team_id)
        if team is None or self.guest or not self.can_use():
            raise NotFound("No such team.")
        return team

    def create_team(self, name, group, slack, guests_allowed) -> dict:
        if not self.admin:
            raise Forbidden("Only admins can make teams.")
        doc = {"name": text(name, "Team name", MAX_NAME, required=True),
               "group": optional_email(group, "Google Group"),
               "slack": slack_channel(slack), "guests_allowed": self._guests(guests_allowed),
               "members": [], "leads": [], "created": now(), "created_by": self.me}
        team_id = self.store.add("teams", doc)
        audit(self.me, "created team", team_id, name=doc["name"])
        self._teams = None
        return self.team(team_id)

    def update_team(self, team_id, name, group, slack, guests_allowed) -> None:
        if not self.admin:
            raise Forbidden("Only admins can change teams.")
        self.team(team_id)
        self.store.update("teams", team_id, {"name": text(name, "Team name", MAX_NAME, required=True),
                                             "group": optional_email(group, "Google Group"),
                                             "slack": slack_channel(slack), "guests_allowed": self._guests(guests_allowed)})
        audit(self.me, "changed team", team_id)
        self._teams = None

    # --- Projects and access ----------------------------------------------------

    def _all_projects(self) -> dict[str, dict]:
        if self._projects is None:
            self._projects = {p["id"]: p for p in self.store.find("projects")}
        return self._projects

    @staticmethod
    def member(project: dict, address: str) -> dict | None:
        return next((m for m in project.get("members", []) if m["email"] == address), None)

    def level_for(self, project: dict, address: str, guest: bool, admin: bool = False) -> str | None:
        """What a person can do in a project: view, comment, edit, lead or None."""
        team = self._all_teams().get(project.get("team_id"))
        if admin:
            return "lead"
        entry = self.member(project, address)
        if guest:
            if not entry or not entry.get("guest"):
                return None
            if not project.get("guests_allowed") or not (team or {}).get("guests_allowed"):
                return None
            if entry.get("until") and entry["until"] < self.today.isoformat():
                return None
            return entry["can"] if entry["can"] in GUEST_LEVELS else "view"
        if address in project.get("leads", []):
            return "lead"
        level = entry["can"] if entry and not entry.get("guest") else None
        if project.get("visibility", "staff") == "staff":
            level = stronger(level, "edit" if self.in_team(team, address) else "comment")
        return level

    def level(self, project: dict) -> str | None:
        if not self.can_use():
            return None
        return self.level_for(project, self.me, self.guest, self.admin)

    def projects(self, team_id: str | None = None) -> list[dict]:
        """Projects this person can see, each with its 'level' and 'team'."""
        found = []
        for p in self._all_projects().values():
            if team_id and p.get("team_id") != team_id:
                continue
            lvl = self.level(p)
            if lvl:
                found.append({**p, "level": lvl, "team": self._all_teams().get(p.get("team_id"))})
        return sorted(found, key=lambda p: (p["team"]["name"].lower() if p["team"] else "", p["name"].lower()))

    def project(self, key: str) -> dict:
        key = (key or "").upper()
        p = next((p for p in self._all_projects().values() if p["key"] == key), None)
        lvl = self.level(p) if p else None
        if not lvl:
            raise NotFound("No such project.")
        return {**p, "level": lvl, "team": self._all_teams().get(p.get("team_id"))}

    def _project_by_id(self, project_id: str) -> dict:
        p = self._all_projects().get(project_id)
        lvl = self.level(p) if p else None
        if not lvl:
            raise NotFound("No such project.")
        return {**p, "level": lvl, "team": self._all_teams().get(p.get("team_id"))}

    def need(self, project: dict, level: str) -> None:
        if project.get("archived") and level in ("comment", "edit"):
            raise Forbidden("This project is archived. A lead can bring it back from its Access page.")
        if not at_least(project["level"], level):
            raise Forbidden({"comment": "You can only view this project.",
                             "edit": "You can't change tasks in this project.",
                             "lead": "Only the project's leads can do this."}.get(level, "Not allowed."))

    def can_create_project(self, team: dict) -> bool:
        if self.admin:
            return True
        if self.guest:
            return False
        open_team = not team.get("group") and not team.get("members") and not team.get("leads")
        return open_team or self.in_team(team)

    def create_project(self, team_id, key, name, description="", visibility="staff") -> dict:
        team = self.team(team_id)
        if not self.can_create_project(team):
            raise Forbidden("Only the team's members can start projects here.")
        key = project_key(key)
        if any(p["key"] == key for p in self._all_projects().values()):
            raise Invalid(f"{key} is already used by another project.")
        doc = {"team_id": team_id, "key": key, "name": text(name, "Project name", MAX_NAME, required=True),
               "description": text(description, "Description", MAX_TEXT),
               "visibility": one_of(visibility, ["staff", "private"], "Visibility"),
               "guests_allowed": False, "leads": [self.me], "members": [], "counter": 0,
               "created": now(), "created_by": self.me}
        self.store.add("projects", doc)
        audit(self.me, "created project", key, team=team_id)
        self._projects = None
        return self.project(key)

    def update_project(self, key, name, description, visibility, guests_allowed) -> None:
        p = self.project(key)
        self.need(p, "lead")
        allowed = bool(guests_allowed)
        if allowed and not (p["team"] or {}).get("guests_allowed"):
            raise Invalid("This team doesn't allow guests. An admin can change that on the team's settings.")
        self.store.update("projects", p["id"], {
            "name": text(name, "Project name", MAX_NAME, required=True),
            "description": text(description, "Description", MAX_TEXT),
            "visibility": one_of(visibility, ["staff", "private"], "Visibility"), "guests_allowed": allowed})
        audit(self.me, "changed project settings", key, visibility=visibility, guests_allowed=allowed)
        self._projects = None

    # --- Sections: named groups of tasks within a project, in an order people choose.
    # Tasks without one sit in an unnamed group at the top, as in Asana.

    def sections(self, p: dict) -> list[dict]:
        return list(self._all_projects().get(p["id"], {}).get("sections") or []) if p.get("id") else []

    def _section_change(self, key: str, change) -> list[dict]:
        p = self.project(key)
        self.need(p, "edit")
        found = change(self.sections(p))
        self.store.update("projects", p["id"], {"sections": found})
        self._projects = None
        return found

    def add_section(self, key, name, before: str | None = None) -> dict:
        name = text(name, "Section name", MAX_NAME, required=True)
        made = {"id": secrets.token_hex(5), "name": name}

        def add(found):
            if len(found) >= MAX_SECTIONS:
                raise Invalid(f"A project can have up to {MAX_SECTIONS} sections.")
            at = next((i for i, x in enumerate(found) if x["id"] == before), len(found))
            return found[:at] + [made] + found[at:]
        self._section_change(key, add)
        audit(self.me, "added section", key, name=name)
        return made

    def rename_section(self, key, section_id, name) -> None:
        name = text(name, "Section name", MAX_NAME, required=True)

        def rename(found):
            if not any(x["id"] == section_id for x in found):
                raise NotFound("No such section.")
            return [{**x, "name": name} if x["id"] == section_id else x for x in found]
        self._section_change(key, rename)

    def move_section(self, key, section_id, before: str | None) -> None:
        """Put a section just before another (or last, with before=None)."""
        def move(found):
            this = next((x for x in found if x["id"] == section_id), None)
            if this is None:
                raise NotFound("No such section.")
            rest = [x for x in found if x["id"] != section_id]
            at = next((i for i, x in enumerate(rest) if x["id"] == before), len(rest))
            return rest[:at] + [this] + rest[at:]
        self._section_change(key, move)

    def delete_section(self, key, section_id) -> None:
        """The section goes; its tasks stay, without a section."""
        p = self.project(key)

        def drop(found):
            if not any(x["id"] == section_id for x in found):
                raise NotFound("No such section.")
            return [x for x in found if x["id"] != section_id]
        self._section_change(key, drop)
        for t in self.store.find("tasks", ("project_id", "==", p["id"]), ("section_id", "==", section_id)):
            self.store.update("tasks", t["id"], {"section_id": None})
        audit(self.me, "deleted section", key)

    def _section_id(self, p: dict, value) -> str | None:
        value = (value or "").strip() or None
        if value and not any(x["id"] == value for x in self.sections(p)):
            raise Invalid("That section isn't in this project.")
        return value

    def archive_project(self, key, archived: bool) -> None:
        p = self.project(key)
        self.need(p, "lead")
        self.store.update("projects", p["id"], {"archived": bool(archived)})
        audit(self.me, "archived project" if archived else "brought back project", p["key"])
        self._projects = None

    def add_member(self, key, address, can, until=None) -> None:
        p = self.project(key)
        self.need(p, "lead")
        address = email(address)
        guest = not self.is_school_account(address)
        until = iso_date(until, "Access end date")
        if guest:
            if not p.get("guests_allowed"):
                raise Invalid("Turn on guests for this project first.")
            can = one_of(can, GUEST_LEVELS, "Guest access")
            if not until:
                raise Invalid("Guests need an end date for their access.")
            if until <= self.today.isoformat():
                raise Invalid("The end date has to be in the future.")
        else:
            can = one_of(can, LEVELS, "Access")
        leads = [x for x in p.get("leads", []) if x != address]
        members = [m for m in p.get("members", []) if m["email"] != address]
        if can == "lead":
            leads.append(address)
        else:
            members.append({"email": address, "can": can, "guest": guest, "until": until if guest else None,
                            "added_by": self.me, "added": now()})
        if not leads:
            raise Invalid("A project needs at least one lead.")
        self.store.update("projects", p["id"], {"leads": leads, "members": members})
        audit(self.me, "gave access", key, to=address, can=can, guest=guest, until=until)
        self._projects = None

    def remove_member(self, key, address) -> None:
        p = self.project(key)
        self.need(p, "lead")
        leads = [x for x in p.get("leads", []) if x != address]
        if not leads:
            raise Invalid("A project needs at least one lead.")
        self.store.update("projects", p["id"], {
            "leads": leads, "members": [m for m in p.get("members", []) if m["email"] != address]})
        audit(self.me, "removed access", key, to=address)
        self._projects = None

    def access_list(self, key) -> list[dict]:
        p = self.project(key)
        rows = [{"email": a, "can": "lead", "guest": False, "until": None} for a in p.get("leads", [])]
        rows += [m for m in p.get("members", [])]
        for r in rows:
            r["expired"] = bool(r.get("until") and r["until"] < self.today.isoformat())
        return rows

    def project_people(self, p: dict) -> list[str]:
        """Who can be assigned or mentioned in a project. Guests only ever learn about
        people already on the project, never the rest of the team's Google Group."""
        found = set(p.get("leads", []))
        found |= {m["email"] for m in p.get("members", []) if self.level_for(p, m["email"], m.get("guest"))}
        found |= {a for t in self.store.find("tasks", ("project_id", "==", p["id"])) for a in assignees_of(t)}
        if not self.guest:
            team = p.get("team") or self._all_teams().get(p.get("team_id"))
            if team:
                found |= {r["email"] for r in self.team_members(team)}
            if p.get("visibility", "staff") == "staff":
                # Open projects: anyone on Docket's list can be given a task, team or not.
                found |= {a for a, person in self.people().items() if person.get("member") and not person.get("guest")}
        return sorted(found, key=lambda a: self.full_name(a).lower())

    def assignable(self, p: dict) -> list[str]:
        """Who a task can be given to: the project's people, or for an own task, anyone at school."""
        if not p.get("own"):
            return self.project_people(p)
        found = {a for a, person in self.people().items() if not person.get("guest") and self.is_school_account(a)
                 and (person.get("member") or self._ways_in(a))}
        return sorted(found | {self.me}, key=lambda a: (a != self.me, self.full_name(a).lower()))

    def project_labels(self, key: str) -> list[str]:
        p = self.project(key)
        return sorted({label for t in self.store.find("tasks", ("project_id", "==", p["id"])) for label in t.get("labels", [])})

    # --- Tasks ------------------------------------------------------------------

    def _own_level(self, task: dict) -> str | None:
        if self.guest or not self.can_use():
            return None
        if task.get("created_by") == self.me:
            return "lead"
        if self.me in assignees_of(task):
            return "edit"
        return None

    def _with_project(self, t: dict) -> dict | None:
        """The task with its project and this person's level, or None if they can't see it."""
        if t.get("project_id") is None:
            lvl = self._own_level(t)
            return {**t, "project": {**OWN, "level": lvl}} if lvl else None
        p = self._all_projects().get(t["project_id"])
        lvl = self.level(p) if p else None
        if not lvl:
            return None
        return {**t, "project": {**p, "level": lvl, "team": self._all_teams().get(p.get("team_id"))}}

    def _visible(self, tasks: list[dict]) -> list[dict]:
        return [x for x in (self._with_project(t) for t in tasks) if x]

    def task(self, task_key: str) -> dict:
        m = TASK_KEY.match((task_key or "").upper())
        if not m:
            raise NotFound("No such task.")
        if m.group(1) == OWN_KEY:
            found = self.store.find("tasks", ("project_id", "==", None), ("number", "==", int(m.group(2))))
            task = self._with_project(found[0]) if found else None
            if not task:
                raise NotFound("No such task.")
            return task
        p = self.project(m.group(1))
        found = self.store.find("tasks", ("project_id", "==", p["id"]), ("number", "==", int(m.group(2))))
        if not found:
            raise NotFound("No such task.")
        return {**found[0], "project": p}

    def project_tasks(self, key: str, include_old_done: bool = False) -> list[dict]:
        p = self.project(key)
        tasks = self.store.find("tasks", ("project_id", "==", p["id"]))
        cutoff = now() - timedelta(days=14)
        if not include_old_done:
            tasks = [t for t in tasks if t["status"] != "done" or (t.get("done_at") and t["done_at"] >= cutoff)]
        return [{**t, "project": p} for t in sorted(tasks, key=_task_order)]

    def my_tasks(self, tab: str = "assigned") -> list[dict]:
        if tab == "watching":
            tasks = [t for t in self.store.find("tasks", ("watchers", "array_contains", self.me))
                     if self.me not in assignees_of(t)]
        elif tab == "created":
            tasks = self.store.find("tasks", ("created_by", "==", self.me))
        else:
            tasks = self._assigned_to(self.me)
        return sorted([t for t in self._visible(tasks) if not t["project"].get("archived")], key=_task_order)

    def _assigned_to(self, address: str) -> list[dict]:
        # Newer tasks list everyone in "assignees"; older ones only have "assignee".
        found = {t["id"]: t for t in self.store.find("tasks", ("assignees", "array_contains", address))}
        for t in self.store.find("tasks", ("assignee", "==", address)):
            if t.get("assignees") is None:
                found.setdefault(t["id"], t)
        return list(found.values())

    def movable(self, address: str) -> tuple[list[dict], int]:
        """Someone's open tasks that this person could give to someone else, and how many
        more they have that this person can't change (or can't even see)."""
        yes, no = [], 0
        for t in self._assigned_to(address):
            if t["status"] == "done" or (self._all_projects().get(t.get("project_id")) or {}).get("archived"):
                continue
            seen = self._with_project(t)
            if seen and at_least(seen["project"]["level"], "edit"):
                yes.append(seen)
            else:
                no += 1
        return sorted(yes, key=_task_order), no

    def create_task(self, key, title, assignee=None, due=None, status="todo", start=None, priority="normal",
                    description="", label_list=None, repeat="", assignees=None, parent=None, section_id=None,
                    description_doc=None, source=None) -> dict:
        """A task in a project, or with key OWN_KEY ("TASK"), a task of your own outside any project.
        With parent (a task's key), a subtask of that task, in the same project.
        source says what in Insights it was made from (links.py, which checks it)."""
        if parent:
            return self._create_subtask(parent, title, assignees if assignees is not None else assignee, due)
        if (key or "").upper() == OWN_KEY:
            if self.guest or not self.can_use():
                raise Forbidden("Guests can only add tasks to projects they're on.")
            p = {**OWN, "level": "lead"}
        else:
            p = self.project(key)
            self.need(p, "edit")
        people = self._assignees(p, assignees if assignees is not None else assignee)
        start, due = iso_date(start, "Start"), iso_date(due, "Due date")
        _check_dates(start, due)
        repeat = one_of(repeat or "", REPEATS, "Repeat")
        if repeat and not due:
            raise Invalid("A repeating task needs a due date, so Docket knows when the next one is due.")
        doc = rich_doc(description_doc) if description_doc else None
        fields = {"title": text(title, "Title", MAX_TITLE, required=True),
                  "description": text(doc_text(doc), "Description", MAX_TEXT) if doc else text(description, "Description", MAX_TEXT),
                  "description_doc": doc, "section_id": None if p.get("own") else self._section_id(p, section_id),
                  "status": one_of(status, STATUSES, "Status"), "priority": one_of(priority, PRIORITIES, "Priority"),
                  "assignees": people, "start": start, "due": due, "labels": labels(label_list or []),
                  "repeat": repeat, "checklist": [], "links": []}
        if source:
            fields |= {"source": source, "source_kind": source["kind"]}
        return self._insert_task(p, fields)

    def tasks_from(self, kind: str) -> list[dict]:
        """Tasks made from one kind of thing in Insights, oldest first; only those this person can see."""
        return sorted(self._visible(self.store.find("tasks", ("source_kind", "==", kind))), key=lambda t: t["created"])

    def _number(self, p: dict) -> int:
        if p.get("own"):
            if self.store.get("counters", "tasks") is None:
                self.store.set("counters", "tasks", {"counter": 0})
            return self.store.increment("counters", "tasks", "counter")
        return self.store.increment("projects", p["id"], "counter")

    def _insert_task(self, p: dict, fields: dict, parent_id: str | None = None, imported: dict | None = None) -> dict:
        """Store a new task. `imported` (from an import) sets its rank, dates and history
        line, and keeps it quiet: no notifications, Slack posts or calendar events."""
        number = self._number(p)
        people = fields.get("assignees", [])
        fields = {**fields, "assignee": people[0] if people else None}
        doc = {"project_id": p["id"], "team_id": p.get("team_id"), "number": number, "key": f"{p['key']}-{number}",
               "rank": self._last_rank(p) + 1024.0, **fields, "milestone_id": None, "waits_on": [], "parent_id": parent_id,
               "watchers": sorted({self.me} | set(people)),
               "created": now(), "created_by": self.me, "updated": now(),
               "done_at": now() if fields["status"] == "done" else None}
        if imported:
            doc.update({k: v for k, v in imported.items() if k != "history"})
            task_id = self.store.add("tasks", doc)
            task = {**doc, "id": task_id, "project": p}
            self._history(task, imported["history"])
            return task
        task_id = self.store.add("tasks", doc)
        task = {**doc, "id": task_id, "project": p}
        self._history(task, "created this")
        audit(self.me, "created task", doc["key"])
        self.hooks.on("task_created", task=task, project=p, actor=self.me)
        for person in people:
            if person != self.me:
                self._notify(person, f"{self.full_name(self.me)} assigned you {doc['key']}", task, "assigned")
                self.hooks.on("assigned", task=task, project=p, to=person, actor=self.me)
        return task

    def _last_rank(self, p: dict) -> float:
        if p.get("own"):
            return 0.0
        tasks = self.store.find("tasks", ("project_id", "==", p["id"]))
        return max((rank_of(t) for t in tasks), default=0.0)

    def move_task(self, task_key, before: str | None = None, after: str | None = None, changes: dict | None = None) -> dict:
        """Put a task in a new place in its project's custom order: just after the task
        `after`, or just before the task `before` (keys in the same project). Any
        `changes` (section_id, status, assignees, priority, due) apply first, so dragging
        a card to another column and position is one step."""
        task = self.task(task_key)
        p = task["project"]
        self.need(p, "edit")
        if changes:
            task = self.update_task(task_key, changes)
        if p.get("own") or not (before or after):
            return task
        siblings = sorted(self.store.find("tasks", ("project_id", "==", p["id"])), key=rank_of)
        by_key = {t["key"]: t for t in siblings}
        anchor = by_key.get((after or before or "").upper())
        if anchor is None:
            raise Invalid("That task isn't in this project.")
        others = [t for t in siblings if t["id"] != task["id"]]
        i = next(n for n, t in enumerate(others) if t["id"] == anchor["id"])
        lo, hi = (others[i], others[i + 1] if i + 1 < len(others) else None) if after else \
                 (others[i - 1] if i > 0 else None, others[i])
        lo_r = rank_of(lo) if lo else (rank_of(hi) - 2048.0)
        hi_r = rank_of(hi) if hi else (lo_r + 2048.0)
        if hi_r - lo_r < 1e-6:  # worn too thin by many moves: space everything out again
            for n, t in enumerate(others):
                self.store.update("tasks", t["id"], {"rank": (n + 1) * 1024.0})
            return self.move_task(task_key, before, after)
        self.store.update("tasks", task["id"], {"rank": (lo_r + hi_r) / 2})
        return {**task, "rank": (lo_r + hi_r) / 2}

    def _assignees(self, p: dict, values) -> list[str]:
        """A cleaned list of assignees from one address, a list, or a comma-separated string."""
        if values is None or values == "":
            return []
        if isinstance(values, str):
            values = [v for v in re.split(r"[\s,]+", values) if v]
        found: list[str] = []
        for v in values:
            a = self._assignee(p, v)
            if a and a not in found:
                found.append(a)
        if len(found) > MAX_ASSIGNEES:
            raise Invalid(f"A task can have up to {MAX_ASSIGNEES} assignees.")
        return found

    # --- Importing from Jira (see jira.py for reading the export)

    def _import_target(self, project_key=None, new: dict | None = None) -> tuple[dict | None, list[str]]:
        """The project an import goes into (None for one not made yet) and who in it can
        be given tasks. Guests can't import."""
        if self.guest or not self.can_use():
            raise Forbidden("Guests can't import.")
        if project_key:
            p = self.project(project_key)
            self.need(p, "edit")
            return p, self.project_people(p)
        new = new or {}
        team = self.team(new.get("team_id") or "")
        if not self.can_create_project(team):
            raise Forbidden("Only the team's members can start projects here.")
        found = {self.me} | {r["email"] for r in self.team_members(team)}
        if new.get("visibility", "staff") == "staff":
            found |= {a for a, person in self.people().items() if person.get("member") and not person.get("guest")}
        return None, sorted(found, key=lambda a: self.full_name(a).lower())

    def _match_person(self, name: str, candidates: list[str]) -> str | None:
        value = " ".join(name.lower().split())
        if not value:
            return None
        for a in candidates:
            local = a.split("@")[0].replace(".", " ").replace("_", " ")
            if value in (a, self.full_name(a).lower(), local) or value.replace(".", " ") == local:
                return a
        return None

    def jira_preview(self, export, project_key=None, new: dict | None = None) -> dict:
        """What an import would do, before anything is written."""
        from . import jira
        p, candidates = self._import_target(project_key, new)
        existing = {t.get("jira_key") for t in self.store.find("tasks", ("project_id", "==", p["id"]))} if p else set()
        issues = export.issues
        counts: dict[str, int] = {}
        for i in issues:
            if i.assignee:
                counts[i.assignee] = counts.get(i.assignee, 0) + 1
        statuses: dict[str, dict] = {}
        for i in issues:
            if not i.is_epic:
                s = statuses.setdefault(i.status or "(none)", {"jira": i.status or "(none)", "docket": jira.status_of(i), "count": 0})
                s["count"] += 1
        epics = [i.title for i in issues if i.is_epic]
        sprints = list(dict.fromkeys(i.sprint for i in issues if i.sprint))
        by_id = {x: i for i in issues for x in (i.id, i.key) if x}
        subtasks = sum(1 for i in issues if i.parent and i.parent in by_id and not by_id[i.parent].is_epic and not i.is_epic)
        return {
            "issues": len(issues), "epics": epics, "sprints": sprints, "subtasks": subtasks,
            "comments": sum(len(i.comments) for i in issues), "attachments": sum(len(i.attachments) for i in issues),
            "already_here": sum(1 for i in issues if i.key and i.key in existing),
            "statuses": sorted(statuses.values(), key=lambda s: -s["count"]),
            "people": [{"name": n, "count": c, "match": self._match_person(n, candidates)}
                       for n, c in sorted(counts.items(), key=lambda kv: -kv[1])],
            "candidates": candidates, "bad_dates": export.bad_dates,
            "suggested": {"key": export.project_key if PROJECT_KEY_OK.match(export.project_key or "") else "",
                          "name": export.project_name or (f"{export.project_key} from Jira" if export.project_key else "From Jira")},
            "sample": [{"key": i.key, "title": i.title, "status": jira.status_of(i), "assignee": i.assignee, "due": i.due}
                       for i in issues if not i.is_epic][:6],
        }

    def import_jira(self, export, project_key=None, new: dict | None = None, people: dict | None = None,
                    sections: str = "epic", comments: bool = True) -> dict:
        """Make tasks from a Jira export, in an existing project or a new one. Issues
        already imported into that project (by their Jira key) are skipped, so importing
        the same export twice is safe. Nobody is notified: it would be hundreds of messages."""
        from . import jira
        p, candidates = self._import_target(project_key, new)
        sections = one_of(sections, ["epic", "sprint", "none"], "Sections")
        chosen: dict[str, str | None] = {}
        for name, address in (people or {}).items():
            if address and address not in candidates:
                raise Invalid(f"{address} can't be given tasks in this project.")
            chosen[str(name)] = address or None
        if p is None:
            p = self.create_project(new["team_id"], new.get("key"), new.get("name"), new.get("description", ""),
                                    new.get("visibility", "staff"))
        issues = export.issues
        here = {t["jira_key"]: t for t in self.store.find("tasks", ("project_id", "==", p["id"])) if t.get("jira_key")}
        existing = set(here)
        by_id = {x: i for i in issues for x in (i.id, i.key) if x}

        # Sections: one per epic or sprint, reusing any with the same name already here.
        section_for: dict[str, str] = {}  # issue key -> section id
        if sections != "none":
            have = {s["name"].lower(): s["id"] for s in self.sections(p)}

            def section(name: str) -> str | None:
                name = " ".join(name.split())[:MAX_NAME]
                if name.lower() not in have:
                    if len(have) >= MAX_SECTIONS:
                        return None
                    have[name.lower()] = self.add_section(p["key"], name)["id"]
                return have[name.lower()]
            for i in issues:
                if i.is_epic:
                    continue
                group = ""
                if sections == "epic":
                    epic = by_id.get(i.parent) if i.parent in by_id and by_id[i.parent].is_epic else by_id.get(i.epic)
                    if epic is None and i.parent in by_id:  # a subtask: its parent's epic
                        up = by_id[i.parent]
                        epic = by_id.get(up.parent) if up.parent in by_id and by_id[up.parent].is_epic else by_id.get(up.epic)
                    group = epic.title if epic is not None and epic.is_epic else ""
                elif sections == "sprint":
                    group = i.sprint
                if group and (sid := section(group)):
                    section_for[i.key or i.id] = sid

        rank = self._last_rank(p)
        made: dict[str, dict] = {}
        skipped = created = subs = 0

        def parent_of(i) -> dict | None:
            up = by_id.get(i.parent)
            if up is None or up.is_epic:
                return None
            found = made.get(up.key or up.id) or here.get(up.key)
            return found if found is not None and not found.get("parent_id") else None

        ordered = sorted((i for i in issues if not (i.is_epic and sections == "epic")),
                         key=lambda i: bool(i.parent and i.parent in by_id and not by_id[i.parent].is_epic))
        for i in ordered:
            if i.key and i.key in existing:
                skipped += 1
                continue
            parent = parent_of(i)
            doc = jira.markup_doc(i.description)
            plain = doc_text(doc)[:MAX_TEXT] if doc else ""
            start, due = i.start, i.due
            if start and due and start > due:
                start = None
            found_labels: list[str] = []
            for raw in i.labels:
                lb = jira.label_of(raw)
                if lb and lb not in found_labels and len(found_labels) < 8:
                    found_labels.append(lb)
            links = []
            for title, url in i.attachments:
                try:
                    url = link_url(url)
                except Invalid:
                    continue
                label, kind = link_kind(url)
                links.append({"url": url, "title": title[:MAX_TITLE], "label": label, "kind": kind, "added_by": self.me})
            assignee = chosen.get(i.assignee) if i.assignee else None
            status = jira.status_of(i)
            fields = {"title": i.title[:MAX_TITLE], "description": plain, "description_doc": doc,
                      "section_id": parent.get("section_id") if parent else section_for.get(i.key or i.id),
                      "status": status, "priority": jira.priority_of(i), "assignees": [assignee] if assignee else [],
                      "start": start, "due": due, "labels": found_labels, "repeat": "", "checklist": [],
                      "links": links[:MAX_LINKS]}
            rank += 1024.0
            when = i.created or now()
            task = self._insert_task(p, fields, parent_id=parent["id"] if parent else None, imported={
                "rank": rank, "created": when, "updated": now(), "jira_key": i.key or None,
                "watchers": [assignee] if assignee else [],
                "done_at": (i.resolved or now()) if status == "done" else None,
                "history": f"imported this from Jira{' (' + i.key + ')' if i.key else ''}"})
            made[i.key or i.id] = task
            created += 1
            subs += 1 if parent else 0
            if comments:
                for at, body in i.comments:
                    text_ = jira.plain(body, MAX_COMMENT - 40)
                    if text_:
                        stamp = at.strftime("%-d %b %Y") if at else ""
                        self.store.add("comments", {"task_id": task["id"], "author": self.me, "doc": None, "created": at or now(),
                                                    "body": f"From Jira{', ' + stamp if stamp else ''}: {text_}"})
        self._projects = None
        audit(self.me, "imported from jira", p["key"], created=created, skipped=skipped)
        return {"project": p["key"], "created": created, "subtasks": subs, "skipped": skipped,
                "sections": len(set(section_for.values()))}

    # --- Templates: a school's recurring work, started as a project (project_templates.py).

    def templates(self) -> list[dict]:
        """Every template this person can start from: Docket's own, then the school's."""
        from . import project_templates as pt
        if self.guest or not self.can_use():
            return []
        own = sorted(self.store.find("templates"), key=lambda t: t.get("name", "").lower())
        return list(pt.built_in().values()) + [{**t["template"], "id": t["id"], "built_in": False,
                                                "saved_by": t.get("saved_by"), "saved": t.get("saved")} for t in own]

    def template(self, template_id: str) -> dict:
        found = next((t for t in self.templates() if t["id"] == template_id), None)
        if found is None:
            raise NotFound("There's no template by that name.")
        return found

    def _template_dates(self, t: dict, year, start) -> tuple[int | None, date | None]:
        if t["dates"] == "from_start":
            when = iso_date(start, t.get("start_label") or "Start date")
            if not when:
                raise Invalid(f"Choose the {(t.get('start_label') or 'start date').lower()}.")
            return None, date.fromisoformat(when)
        try:
            y = int(year)
        except (TypeError, ValueError):
            raise Invalid("Choose the school year.") from None
        if not 2000 <= y <= 2100:
            raise Invalid("Choose the school year.")
        return y, None

    def template_preview(self, template_id, year=None, start=None, project_key=None, new: dict | None = None) -> dict:
        """What starting a template would make, with its dates worked out and a
        suggested person for each role. Nothing is written."""
        from . import project_templates as pt
        t = self.template(template_id)
        p, candidates = self._import_target(project_key, new)
        y, s = self._template_dates(t, year, start) if (year or start) else (None, None)
        here = {x.get("template_task") for x in self.store.find("tasks", ("project_id", "==", p["id"]))} if p else set()

        def when(v):
            return pt.place(t, v, y, s) if (y is not None or s is not None) else None
        rows = [{"id": x["id"], "title": x["title"], "section": x["section"], "role": x["role"],
                 "due": when(x["due"]), "subtasks": len(x["subtasks"]), "checklist": len(x["checklist"]),
                 "repeat": x["repeat"], "already_here": f"{t['id']}/{x['id']}" in here} for x in t["tasks"]]
        # A role is matched to someone whose address or name it names (the school's own templates keep the address).
        roles = [{**r, "match": r["hint"] if r["hint"] in candidates else self._match_person(r["name"], candidates)}
                 for r in t["roles"]]
        return {"template": {k: t[k] for k in ("id", "name", "summary", "description", "category", "key", "dates",
                                               "cycle_start", "start_label", "sections", "built_in")},
                "years": pt.years_for(t, self.today) if t["dates"] == "school_year" else [],
                "suggested_year": pt.suggested_year(t, self.today),
                "roles": roles, "candidates": candidates, "tasks": rows,
                "milestones": [{"name": m["name"], "date": when(m["when"])} for m in t["milestones"]],
                "counts": {"tasks": len(rows), "subtasks": sum(r["subtasks"] for r in rows),
                           "checklist": sum(r["checklist"] for r in rows), "already_here": sum(r["already_here"] for r in rows)}}

    def start_template(self, template_id, year=None, start=None, project_key=None, new: dict | None = None,
                       people: dict | None = None, skip: list | None = None) -> dict:
        """Make a template's tasks, in a new project or one already going. Tasks made
        from this template before, in the same project, are skipped, so starting it
        twice is safe. Each person given tasks hears once, not once a task."""
        from . import project_templates as pt
        t = self.template(template_id)
        p, candidates = self._import_target(project_key, new)
        y, s = self._template_dates(t, year, start)
        role_ids = {r["id"] for r in t["roles"]}
        chosen: dict[str, str | None] = {}
        for role, address in (people or {}).items():
            if role not in role_ids:
                continue
            if address and address not in candidates:
                raise Invalid(f"{address} can't be given tasks in this project.")
            chosen[role] = address or None
        skipped = set(skip or [])
        if p is None:
            p = self.create_project(new["team_id"], new.get("key"), new.get("name"),
                                    new.get("description") or t["description"], new.get("visibility", "staff"))
        existing = {x.get("template_task"): x for x in self.store.find("tasks", ("project_id", "==", p["id"]))
                    if x.get("template_task")}
        have = {sec["name"].lower(): sec["id"] for sec in self.sections(p)}
        for name in t["sections"]:
            if name.lower() not in have and len(have) < MAX_SECTIONS:
                have[name.lower()] = self.add_section(p["key"], name)["id"]
        rank = self._last_rank(p)
        made: dict[str, dict] = {}
        created = subs = 0
        notify: dict[str, list[dict]] = {}
        for x in t["tasks"]:
            tag = f"{t['id']}/{x['id']}"
            if tag in existing:
                made[x["id"]] = existing[tag]
                continue
            if x["id"] in skipped:
                continue
            who = chosen.get(x["role"]) if x["role"] else None
            due, begin = pt.place(t, x["due"], y, s), pt.place(t, x["start"], y, s)
            if begin and due and begin > due:
                begin = None
            fields = {"title": x["title"], "description": x["description"], "description_doc": text_doc(x["description"]),
                      "section_id": have.get((x["section"] or "").lower()), "status": "todo", "priority": x["priority"],
                      "assignees": [who] if who else [], "start": begin, "due": due, "labels": x["labels"],
                      "repeat": x["repeat"] if due else "", "checklist": [{"text": c, "done": False} for c in x["checklist"]],
                      "links": []}
            rank += 1024.0
            task = self._insert_task(p, fields, imported={
                "rank": rank, "created": now(), "updated": now(), "template_task": tag,
                "watchers": sorted({self.me} | ({who} if who else set())),
                "history": f"started this from the template \u201c{t['name']}\u201d"})
            made[x["id"]] = task
            created += 1
            if who and who != self.me:
                notify.setdefault(who, []).append(task)
            for sub in x["subtasks"]:
                sub_who = chosen.get(sub["role"]) if sub["role"] else None
                rank += 1024.0
                self._insert_task(p, {"title": sub["title"], "description": "", "description_doc": None,
                                      "section_id": fields["section_id"], "status": "todo", "priority": "normal",
                                      "assignees": [sub_who] if sub_who else [], "start": None,
                                      "due": pt.place(t, sub["due"], y, s), "labels": [], "repeat": "", "checklist": [],
                                      "links": []},
                                  parent_id=task["id"], imported={
                                      "rank": rank, "created": now(), "updated": now(), "template_task": f"{tag}/sub",
                                      "watchers": sorted({self.me} | ({sub_who} if sub_who else set())),
                                      "history": f"started this from the template \u201c{t['name']}\u201d"})
                subs += 1
        # Dependencies, once every task exists.
        for x in t["tasks"]:
            task = made.get(x["id"])
            if task is None or task.get("waits_on") or not x["waits_on"]:
                continue
            ids = [made[w]["id"] for w in x["waits_on"] if w in made]
            if ids:
                self.store.update("tasks", task["id"], {"waits_on": sorted(set(ids))})
        have_milestones = {(m["name"], m["date"]) for m in self.milestones(p["key"])}
        for m in t["milestones"]:
            when = pt.place(t, m["when"], y, s)
            if when and (m["name"], when) not in have_milestones:
                self.store.add("milestones", {"project_id": p["id"], "name": m["name"], "date": when})
        for person, tasks in notify.items():
            first = sorted(tasks, key=lambda x: x.get("due") or "9999")[0]
            self._notify(person, f"{self.full_name(self.me)} started \u201c{t['name']}\u201d in {p['key']} and gave you "
                                 f"{len(tasks)} {'task' if len(tasks) == 1 else 'tasks'}, first {first['key']}", first, "assigned")
        self._projects = None
        audit(self.me, "started template", p["key"], template=t["id"], created=created)
        return {"project": p["key"], "created": created, "subtasks": subs,
                "skipped": sum(1 for x in t["tasks"] if f"{t['id']}/{x['id']}" in existing), "notified": len(notify)}

    def save_template(self, key, name, summary="", dates_kind="school_year") -> dict:
        """Save a project as one of the school's own templates. Leads only: it copies
        the whole project's plan, and every member of staff will see it."""
        from . import project_templates as pt
        p = self.project(key)
        self.need(p, "lead")
        if self.guest:
            raise Forbidden("Guests can't save templates.")
        if len(self.store.find("templates")) >= pt.MAX_OWN:
            raise Invalid(f"The school has {pt.MAX_OWN} templates already. Delete one it doesn't use first.")
        tasks = [x for x in self.store.find("tasks", ("project_id", "==", p["id"]))]
        t = pt.from_project(p, self.sections(p), tasks, text(name, "Template name", MAX_NAME, required=True),
                            text(summary, "Summary", MAX_TITLE), dates_kind, self.full_name)
        template_id = self.store.add("templates", {"template": t, "name": t["name"], "saved_by": self.me, "saved": now(),
                                                   "from_project": p["key"]})
        audit(self.me, "saved template", p["key"], template=template_id)
        return {"id": template_id, "name": t["name"], "tasks": len(t["tasks"])}

    def delete_template(self, template_id) -> None:
        doc = self.store.get("templates", template_id) if not template_id.startswith("/") else None
        if doc is None:
            raise NotFound("There's no template by that name.")
        if not (self.admin or doc.get("saved_by") == self.me):
            raise Forbidden("Only whoever saved a template, or an admin, can delete it.")
        self.store.delete("templates", template_id)
        audit(self.me, "deleted template", template_id)

    # Subtasks: real tasks, one level deep, in the same project as their parent.

    def _create_subtask(self, parent_key, title, assignees=None, due=None) -> dict:
        parent = self.task(parent_key)
        p = parent["project"]
        self.need(p, "edit")
        if parent.get("parent_id"):
            raise Invalid("Subtasks can't have subtasks of their own. Add it to the main task instead.")
        if len(self.store.find("tasks", ("parent_id", "==", parent["id"]))) >= MAX_SUBTASKS:
            raise Invalid(f"A task can have up to {MAX_SUBTASKS} subtasks.")
        due = iso_date(due, "Due date")
        fields = {"title": text(title, "Title", MAX_TITLE, required=True), "description": "", "description_doc": None,
                  "section_id": parent.get("section_id"), "status": "todo",
                  "priority": "normal", "assignees": self._assignees(p, assignees), "start": None, "due": due,
                  "labels": [], "repeat": "", "checklist": [], "links": []}
        task = self._insert_task(p, fields, parent_id=parent["id"])
        self._history(parent, f"added the subtask {task['key']}")
        return task

    def subtasks(self, task: dict) -> list[dict]:
        """A task's subtasks that this person can see, in the order they were added."""
        kids = self._visible(self.store.find("tasks", ("parent_id", "==", task["id"])))
        return sorted(kids, key=lambda t: t["number"])

    def parent(self, task: dict) -> dict | None:
        """A subtask's main task, if this person can see it (an own task's subtask may be
        given to someone who can't see the main task)."""
        if not task.get("parent_id"):
            return None
        found = self.store.get("tasks", task["parent_id"])
        return self._with_project(found) if found else None

    def add_assignee(self, task_key, address) -> dict:
        task = self.task(task_key)
        return self.update_task(task_key, {"assignees": assignees_of(task) + [address]})

    def remove_assignee(self, task_key, address) -> dict:
        task = self.task(task_key)
        return self.update_task(task_key, {"assignees": [a for a in assignees_of(task) if a != address]})

    def _assignee(self, p: dict, value) -> str | None:
        value = optional_email(value, "Assignee")
        if not value:
            return None
        if p.get("own"):
            if not self.is_school_account(value):
                raise Invalid("Tasks outside projects can only be given to people at school.")
        elif value not in self.project_people(p):
            raise Invalid(f"{value} isn't on this project, so they can't be assigned.")
        return value

    def update_task(self, task_key, form: dict) -> dict:
        """Change any of: title, description, status, priority, assignee, start, due, labels,
        repeat, milestone_id, waits_on (a list of task keys in the same project)."""
        task = self.task(task_key)
        p = task["project"]
        self.need(p, "edit")
        changes = {}
        if "title" in form:
            changes["title"] = text(form["title"], "Title", MAX_TITLE, required=True)
        if "description_doc" in form:
            doc = rich_doc(form["description_doc"])
            changes["description_doc"] = doc
            changes["description"] = text(doc_text(doc), "Description", MAX_TEXT)
        elif "description" in form:
            changes["description"] = text(form["description"], "Description", MAX_TEXT)
            changes["description_doc"] = text_doc(changes["description"])
        if "section_id" in form and not p.get("own"):
            changes["section_id"] = self._section_id(p, form["section_id"])
        if "status" in form:
            changes["status"] = one_of(form["status"], STATUSES, "Status")
        if "priority" in form:
            changes["priority"] = one_of(form["priority"], PRIORITIES, "Priority")
        if "assignees" in form:
            changes["assignees"] = self._assignees(p, form["assignees"])
        elif "assignee" in form:  # one person, as older forms and the API send it
            changes["assignees"] = self._assignees(p, form["assignee"])
        for field, label in (("start", "Start"), ("due", "Due date")):
            if field in form:
                changes[field] = iso_date(form[field], label)
        _check_dates(changes.get("start", task.get("start")), changes.get("due", task.get("due")))
        if "labels" in form:
            changes["labels"] = labels(form["labels"])
        if "repeat" in form:
            changes["repeat"] = one_of(form["repeat"] or "", REPEATS, "Repeat")
        if changes.get("repeat", task.get("repeat")) and not changes.get("due", task.get("due")):
            raise Invalid("A repeating task needs a due date, so Docket knows when the next one is due.")
        if p.get("own") and (form.get("milestone_id") or form.get("waits_on")):
            raise Invalid("Milestones and waiting on other tasks are for tasks in projects.")
        if p.get("own"):
            form = {k: v for k, v in form.items() if k not in ("milestone_id", "waits_on")}
        if "milestone_id" in form:
            mid = form["milestone_id"] or None
            if mid and not any(m["id"] == mid for m in self.milestones(p["key"])):
                raise Invalid("That milestone isn't in this project.")
            changes["milestone_id"] = mid
        if "waits_on" in form:
            changes["waits_on"] = self._waits_on(task, form["waits_on"])
        if "goal_ids" in form:
            changes["goal_ids"] = self._goal_ids(form["goal_ids"])
        return self._apply(task, changes)

    def _goal_ids(self, ids) -> list[str]:
        """The goals a task counts toward. Goals are the school's, so outside accounts can't see or set them."""
        if self.guest:
            raise Invalid("Goals are for school staff.")
        if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids):
            raise Invalid("Expected a list of goals.")
        ids = sorted(set(ids))
        if len(ids) > MAX_TASK_GOALS:
            raise Invalid(f"A task can count toward at most {MAX_TASK_GOALS} goals.")
        for i in ids:
            if not self.store.get("goals", i):
                raise Invalid("That goal doesn't exist any more.")
        return ids

    def task_goals(self, task: dict) -> list[dict]:
        """The goals a task counts toward, for its page. None for outside accounts."""
        if self.guest:
            return []
        out = []
        for i in task.get("goal_ids", []):
            g = self.store.get("goals", i)
            if g:
                out.append({"id": g["id"], "title": g["title"]})
        return out

    def goal_choices(self) -> list[dict]:
        """Every goal, to pick from on a task. None for outside accounts."""
        if self.guest or not self.can_use():
            return []
        return [{"id": g["id"], "title": g["title"]}
                for g in sorted(self.store.find("goals"), key=lambda g: (g.get("due") or "", g["title"]))]

    def _waits_on(self, task: dict, keys) -> list[str]:
        if isinstance(keys, str):
            keys = [k for k in re.split(r"[\s,]+", keys) if k]
        if len(keys) > MAX_WAITS_ON:
            raise Invalid(f"A task can wait on at most {MAX_WAITS_ON} others.")
        siblings = {t["key"]: t for t in self.store.find("tasks", ("project_id", "==", task["project_id"]))}
        ids = []
        for k in keys:
            other = siblings.get(k.strip().upper())
            if other is None:
                raise Invalid(f"{k} isn't a task in this project.")
            if other["id"] == task["id"]:
                raise Invalid("A task can't wait on itself.")
            ids.append(other["id"])
        by_id = {t["id"]: t for t in siblings.values()}
        # No loops: nothing this task would wait on may (eventually) wait on this task.
        stack, seen = list(ids), set()
        while stack:
            current = stack.pop()
            if current == task["id"]:
                raise Invalid("That would make tasks wait on each other in a loop.")
            if current in seen:
                continue
            seen.add(current)
            stack.extend(by_id.get(current, {}).get("waits_on", []))
        return sorted(set(ids))

    def _apply(self, task: dict, changes: dict) -> dict:
        before_people = assignees_of(task)
        if "assignees" in changes and changes["assignees"] == before_people:
            del changes["assignees"]
        changes = {k: v for k, v in changes.items() if k == "assignees" or task.get(k) != v}
        if not changes:
            return task
        p = task["project"]
        if changes.get("status") == "done" and asks.can_finish(task):
            raise Invalid(asks.can_finish(task))
        if "status" in changes:
            changes["done_at"] = now() if changes["status"] == "done" else None
        added, removed = [], []
        if "assignees" in changes:
            added = [a for a in changes["assignees"] if a not in before_people]
            removed = [a for a in before_people if a not in changes["assignees"]]
            changes["assignee"] = changes["assignees"][0] if changes["assignees"] else None
            watchers = set(task.get("watchers", [])) | set(added)
            if p.get("own"):
                # On an own task, people taken off can't see it any more, so they hear nothing more.
                watchers -= {a for a in removed if a != task.get("created_by")}
            changes["watchers"] = sorted(watchers)
        changes["updated"] = now()
        self.store.update("tasks", task["id"], changes)
        after = {**task, **changes}
        if added:
            self._history(after, "assigned this to " + _and([self.full_name(a) for a in added]))
        if removed:
            self._history(after, "took " + _and([self.full_name(a) for a in removed]) + " off this")
        for field, what in (("status", lambda v: f"moved this to {STATUS_LABEL[v]}"),
                            ("due", lambda v: f"set the due date to {dates.long(v)}" if v else "removed the due date"),
                            ("title", lambda v: "renamed this"), ("priority", lambda v: f"made this {v.capitalize()}"),
                            ("repeat", lambda v: f"set this to repeat {REPEAT_LABEL[v].lower()}" if v else "stopped this repeating"),
                            ("labels", lambda v: "labelled this " + ", ".join(v) if v else "removed the labels"),
                            ("section_id", lambda v: "moved this to " + next((x["name"] for x in self.sections(p) if x["id"] == v), "no section")),
                            ("description", lambda v: "changed the description"),
                            # No goal names: outside accounts on the project can read the history.
                            ("goal_ids", lambda v: "changed the goals this counts toward" if v else "took this off its goals")):
            if field in changes:
                self._history(after, what(changes[field]))
        audit(self.me, "changed task", task["key"], fields=sorted(k for k in changes if k != "updated"))
        asks.tell_requester(self, task, after)
        self.hooks.on("task_changed", before=task, task=after, project=p, actor=self.me)
        for person in added:
            if person != self.me:
                self._notify(person, f"{self.full_name(self.me)} assigned you {task['key']}", after, "assigned")
                self.hooks.on("assigned", task=after, project=p, to=person, actor=self.me)
        if changes.get("status") == "done":
            self.hooks.on("task_done", task=after, project=p, actor=self.me)
            for address in after.get("watchers", []):
                if address != self.me:
                    self._notify(address, f"{self.full_name(self.me)} finished {task['key']}", after, "done")
            if after.get("repeat") and after.get("due") and not after.get("repeated_to"):
                self._repeat(after)
        return after

    def _repeat(self, task: dict) -> dict:
        """Finishing a repeating task makes the next one, due on the next date."""
        due = dates.next_due(task["due"], task["repeat"])
        start = None
        if task.get("start"):
            gap = dates.parse(task["due"]) - dates.parse(task["start"])
            start = (dates.parse(due) - gap).isoformat()
        p = task["project"]
        fields = {"title": task["title"], "description": task.get("description", ""),
                  "description_doc": task.get("description_doc"), "section_id": task.get("section_id"), "status": "todo",
                  "priority": task.get("priority", "normal"), "assignees": assignees_of(task), "start": start,
                  "due": due, "labels": task.get("labels", []), "repeat": task["repeat"],
                  "checklist": [{**c, "done": False} for c in task.get("checklist", [])],
                  "links": task.get("links", [])}
        nxt = self._insert_task(p, fields, parent_id=task.get("parent_id"))
        if p.get("own") and task.get("created_by") and task["created_by"] != self.me:
            # Keep the next one owned by whoever made the first, so it stays visible to them.
            self.store.update("tasks", nxt["id"], {"created_by": task["created_by"],
                                                   "watchers": sorted(set(nxt["watchers"]) | {task["created_by"]})})
        self.store.update("tasks", task["id"], {"repeated_to": nxt["key"]})
        self._history(task, f"finished this, so the next one is {nxt['key']}, due {dates.long(due)}")
        return nxt

    def move_dates(self, task_key, start, due) -> list[str]:
        """Reschedule a task, pushing later any tasks in the project that wait on it.
        Returns the keys of every task that moved."""
        task = self.task(task_key)
        self.need(task["project"], "edit")
        start, due = iso_date(start, "Start"), iso_date(due, "Due date")
        _check_dates(start, due)
        moved = [task["key"]]
        self._apply(task, {"start": start, "due": due})
        if task["project"].get("own"):
            return moved
        siblings = {t["id"]: t for t in self.store.find("tasks", ("project_id", "==", task["project_id"]))}
        queue = [task["id"]]
        for _ in range(500):  # tasks can't wait in loops, but stay bounded anyway
            if not queue:
                break
            current = siblings[queue.pop(0)]
            end = dates.parse(current.get("due") or current.get("start"))
            if end is None:
                continue
            for t in siblings.values():
                if current["id"] not in t.get("waits_on", []):
                    continue
                t_start = dates.parse(t.get("start") or t.get("due"))
                if t_start is None or t_start > end:
                    continue
                shift = (end - t_start).days + 1
                new = {f: (dates.parse(t[f]) + timedelta(days=shift)).isoformat() for f in ("start", "due") if t.get(f)}
                self._apply({**t, "project": task["project"]}, new)
                t.update(new)
                moved.append(t["key"])
                queue.append(t["id"])
        return moved

    def can_delete(self, task: dict) -> bool:
        p = task["project"]
        if p.get("archived"):
            return False
        return p["level"] == "lead" or (p["level"] == "edit" and task.get("created_by") == self.me)

    def delete_task(self, task_key) -> None:
        task = self.task(task_key)
        if not self.can_delete(task):
            raise Forbidden("Only whoever made this task, or the project's leads, can delete it.")
        for kid in self.store.find("tasks", ("parent_id", "==", task["id"])):
            self._delete(self._with_project(kid) or {**kid, "project": task["project"]})  # its subtasks go with it
        self._delete(task)

    def _delete(self, task: dict) -> None:
        for collection in ("comments", "history"):
            for doc in self.store.find(collection, ("task_id", "==", task["id"])):
                self.store.delete(collection, doc["id"])
        for n in self.store.find("notifications", ("task_key", "==", task["key"])):
            self.store.delete("notifications", n["id"])
        if task.get("project_id"):
            for other in self.store.find("tasks", ("waits_on", "array_contains", task["id"])):
                self.store.update("tasks", other["id"], {"waits_on": [i for i in other["waits_on"] if i != task["id"]]})
        self.store.delete("tasks", task["id"])
        audit(self.me, "deleted task", task["key"], title=task["title"])
        self.hooks.on("task_deleted", task=task, project=task["project"], actor=self.me)

    def watch(self, task_key, on: bool) -> None:
        task = self.task(task_key)
        watchers = set(task.get("watchers", []))
        watchers = watchers | {self.me} if on else watchers - {self.me}
        self.store.update("tasks", task["id"], {"watchers": sorted(watchers)})

    # Checklist and links

    def add_check(self, task_key, value) -> None:
        task = self.task(task_key)
        self.need(task["project"], "edit")
        items = task.get("checklist", [])
        if len(items) >= MAX_CHECKLIST:
            raise Invalid(f"A checklist can have up to {MAX_CHECKLIST} steps.")
        items.append({"text": text(value, "Step", MAX_TITLE, required=True), "done": False})
        self.store.update("tasks", task["id"], {"checklist": items, "updated": now()})

    def toggle_check(self, task_key, index: int) -> None:
        task = self.task(task_key)
        self.need(task["project"], "edit")
        items = task.get("checklist", [])
        if not 0 <= index < len(items):
            raise NotFound("No such step.")
        items[index]["done"] = not items[index]["done"]
        self.store.update("tasks", task["id"], {"checklist": items, "updated": now()})
        if items[index]["done"]:
            self._history(task, f'ticked "{items[index]["text"]}"')

    def remove_check(self, task_key, index: int) -> None:
        task = self.task(task_key)
        self.need(task["project"], "edit")
        items = task.get("checklist", [])
        if 0 <= index < len(items):
            items.pop(index)
            self.store.update("tasks", task["id"], {"checklist": items, "updated": now()})

    def add_link(self, task_key, url, title="") -> None:
        task = self.task(task_key)
        self.need(task["project"], "comment")
        links = task.get("links", [])
        if len(links) >= MAX_LINKS:
            raise Invalid(f"A task can have up to {MAX_LINKS} links.")
        url = link_url(url)
        label, kind = link_kind(url)
        links.append({"url": url, "title": text(title, "Link name", MAX_TITLE) or kind, "label": label, "kind": kind,
                      "added_by": self.me})
        self.store.update("tasks", task["id"], {"links": links, "updated": now()})
        self._history(task, f"added a link: {links[-1]['title']}")

    def file_sharing(self, task: dict) -> list[tuple[str, str]]:
        """Who a Google file made from this task should be shared with, and how, matching
        what each can do in Docket: edit -> writer, comment -> commenter, view -> reader.
        Never wider than the project: open projects share with their team and the people
        added to them, not all staff (others can ask for access in Drive)."""
        p = task["project"]
        roles = {"lead": "writer", "edit": "writer", "comment": "commenter", "view": "reader"}
        found: dict[str, str] = {}
        if p.get("own"):
            for a in [task.get("created_by")] + assignees_of(task):
                if a:
                    found[a] = "writer"
        else:
            raw = self._all_projects()[p["id"]]
            for a in raw.get("leads", []):
                found[a] = "writer"
            for m in raw.get("members", []):
                lvl = self.level_for(raw, m["email"], m.get("guest"))
                if lvl:
                    found[m["email"]] = roles[lvl]
            team = self._all_teams().get(raw.get("team_id"))
            if team and raw.get("visibility", "staff") == "staff":
                for r in self.team_members(team):
                    found.setdefault(r["email"], "writer")
            for a in assignees_of(task):
                lvl = self.level_for(raw, a, not self.is_school_account(a))
                if lvl and a not in found:
                    found[a] = roles[lvl]
        found.pop(self.me, None)
        return sorted(found.items())

    def attach_made_file(self, task_key, kind_label: str, title: str, url: str, file_id: str, shared: int) -> None:
        """Record a Google file Docket just made for this task (see the Google connection)."""
        task = self.task(task_key)
        self.need(task["project"], "edit")
        links = task.get("links", [])
        if len(links) >= MAX_LINKS:
            raise Invalid(f"A task can have up to {MAX_LINKS} links.")
        url = link_url(url)
        label, kind = link_kind(url)
        links.append({"url": url, "title": text(title, "Link name", MAX_TITLE) or kind, "label": label, "kind": kind,
                      "added_by": self.me, "file_id": file_id, "made_by_docket": True})
        self.store.update("tasks", task["id"], {"links": links, "updated": now()})
        self._history(task, f"made a {kind_label} and shared it with {shared} {'person' if shared == 1 else 'people'}")
        audit(self.me, "made google file", task["key"], kind=kind_label, shared=shared)

    def need_to_upload(self, task_key) -> dict:
        task = self.task(task_key)
        self.need(task["project"], "comment")
        if len(task.get("links", [])) >= MAX_LINKS:
            raise Invalid(f"A task can have up to {MAX_LINKS} files and links.")
        return task

    def attach_uploaded_file(self, task_key, name: str, url: str, file_id: str, mime: str, size: int, shared: int) -> None:
        """Record a file someone uploaded from their computer into their Drive for this task."""
        task = self.need_to_upload(task_key)
        links = task.get("links", [])
        url = link_url(url)
        label, kind = link_kind(url)
        links.append({"url": url, "title": text(name, "File name", MAX_TITLE) or "File", "label": label, "kind": kind,
                      "added_by": self.me, "file_id": file_id, "made_by_docket": True, "uploaded": True,
                      "mime": str(mime)[:100], "size": int(size)})
        self.store.update("tasks", task["id"], {"links": links, "updated": now()})
        self._history(task, f"attached {links[-1]['title']}")
        audit(self.me, "uploaded file", task["key"], size=int(size), shared=shared)

    def attach_drive_file(self, task_key, f: dict) -> None:
        """Attach a file someone found in their Google Drive. Docket doesn't change who can
        open it: that stays with whoever owns it, in Drive."""
        task = self.need_to_upload(task_key)
        links = task.get("links", [])
        if any(x.get("file_id") == f["id"] for x in links):
            raise Invalid(f"{f['name']} is already attached.")
        url = link_url(f["url"])
        label, kind = link_kind(url)
        links.append({"url": url, "title": text(f["name"], "File name", MAX_TITLE) or kind, "label": label, "kind": kind,
                      "added_by": self.me, "file_id": f["id"], "from_drive": True, "mime": str(f.get("mime") or "")[:100]})
        self.store.update("tasks", task["id"], {"links": links, "updated": now()})
        self._history(task, f"attached {links[-1]['title']} from Google Drive")
        audit(self.me, "attached drive file", task["key"])

    def made_file(self, task_key, index: int) -> dict:
        """A file Docket made for this task, for sharing again; only its maker can (it's in their Drive)."""
        task = self.task(task_key)
        self.need(task["project"], "edit")
        links = task.get("links", [])
        if not 0 <= index < len(links) or not links[index].get("file_id"):
            raise NotFound("No such file.")
        if links[index].get("added_by") != self.me:
            raise Forbidden("Only whoever made this file can share it from Docket. Others can share it in Drive.")
        return {**links[index], "task": task}

    def remove_link(self, task_key, index: int) -> None:
        task = self.task(task_key)
        links = task.get("links", [])
        if not 0 <= index < len(links):
            raise NotFound("No such link.")
        if links[index].get("added_by") != self.me:
            self.need(task["project"], "edit")
        links.pop(index)
        self.store.update("tasks", task["id"], {"links": links, "updated": now()})

    # Comments, history, notifications

    def comments(self, task: dict) -> list[dict]:
        return sorted(self.store.find("comments", ("task_id", "==", task["id"])), key=lambda c: c["created"])

    def add_comment(self, task_key, body, doc=None) -> None:
        task = self.task(task_key)
        p = task["project"]
        self.need(p, "comment")
        doc = rich_doc(doc) if doc else None
        body = text(doc_text(doc) if doc else body, "Comment", MAX_COMMENT, required=True)
        self.store.add("comments", {"task_id": task["id"], "author": self.me, "body": body, "doc": doc, "created": now()})
        mentioned = self.mentions(p, body, doc)
        watchers = set(task.get("watchers", [])) | {self.me} | set(mentioned)
        self.store.update("tasks", task["id"], {"watchers": sorted(watchers), "updated": now()})
        for address in mentioned:
            if address != self.me:
                self._notify(address, f"{self.full_name(self.me)} mentioned you on {task['key']}", task, "mentioned", body)
                self.hooks.on("mentioned", task=task, project=p, to=address, actor=self.me, body=body)
        for address in watchers - set(mentioned) - {self.me}:
            self._notify(address, f"{self.full_name(self.me)} commented on {task['key']}", task, "comment", body)

    def _comment(self, task: dict, comment_id: str) -> dict:
        c = self.store.get("comments", comment_id)
        if not c or c.get("task_id") != task["id"]:
            raise NotFound("No such comment.")
        return c

    def edit_comment(self, task_key, comment_id, body, doc=None) -> None:
        task = self.task(task_key)
        self.need(task["project"], "comment")
        c = self._comment(task, comment_id)
        if c["author"] != self.me:
            raise Forbidden("You can only change your own comments.")
        doc = rich_doc(doc) if doc else None
        self.store.update("comments", comment_id, {"body": text(doc_text(doc) if doc else body, "Comment", MAX_COMMENT,
                                                                required=True), "doc": doc, "edited": now()})

    def delete_comment(self, task_key, comment_id) -> None:
        task = self.task(task_key)
        c = self._comment(task, comment_id)
        if c["author"] != self.me and task["project"]["level"] != "lead":
            raise Forbidden("You can only delete your own comments.")
        self.store.delete("comments", comment_id)
        audit(self.me, "deleted comment", task["key"], author=c["author"])

    def mentions(self, p: dict, body: str, doc: dict | None = None) -> list[str]:
        if p.get("own"):
            return []  # nobody else can see an own task, so there's no one to tell
        people = self.project_people(p)
        found = [a for a in doc_mentions(doc) if a in people]
        for token in MENTION.findall(body):
            token = token.lower().rstrip(".")
            match = next((a for a in people if a == token or a.split("@")[0] == token), None)
            if match and match not in found:
                found.append(match)
        return found

    def history(self, task: dict) -> list[dict]:
        return sorted(self.store.find("history", ("task_id", "==", task["id"])), key=lambda h: h["at"], reverse=True)

    def _history(self, task: dict, what: str) -> None:
        self.store.add("history", {"task_id": task["id"], "actor": self.me, "text": what, "at": now()})

    def _notify(self, to: str, message: str, task: dict, kind: str, detail: str = "") -> None:
        if self._bulk is not None and kind == "assigned":
            self._bulk.setdefault(to, []).append(task)
            return
        self.store.add("notifications", {"to": to, "text": message, "task_key": task["key"], "title": task["title"], "at": now(),
                                         "read": False, "kind": kind})
        if may_see(self.store, to, task, self.domains, self.groups):
            self.hooks.on("notified", to=to, text=message, task=task, kind=kind, detail=detail)

    def inbox(self) -> list[dict]:
        items = sorted(self.store.find("notifications", ("to", "==", self.me)), key=lambda n: n["at"], reverse=True)
        allowed = {p["key"] for p in self.projects()}
        # Hide notes about projects (or own tasks) this person has since lost access to.
        out = []
        for n in items[:100]:
            prefix = n["task_key"].rsplit("-", 1)[0]
            if prefix == OWN_KEY:
                try:
                    self.task(n["task_key"])
                except NotFound:
                    continue
            elif prefix not in allowed and n.get("kind") not in asks.KINDS:
                continue  # a request or approval notice links to Requests, which shows only what they may see
            out.append(n)
        return out

    def unread(self) -> int:
        return len(self.store.find("notifications", ("to", "==", self.me), ("read", "==", False)))

    def mark_one_read(self, notification_id: str) -> None:
        n = self.store.get("notifications", notification_id)
        if not n or n.get("to") != self.me:
            raise NotFound("No such notification.")
        self.store.update("notifications", notification_id, {"read": True})

    def mark_read(self) -> None:
        for n in self.store.find("notifications", ("to", "==", self.me), ("read", "==", False)):
            self.store.update("notifications", n["id"], {"read": True})

    # --- Milestones -------------------------------------------------------------

    def milestones(self, key: str) -> list[dict]:
        p = self.project(key)
        return sorted(self.store.find("milestones", ("project_id", "==", p["id"])), key=lambda m: m["date"])

    def add_milestone(self, key, name, when) -> None:
        p = self.project(key)
        self.need(p, "edit")
        when = iso_date(when, "Milestone date")
        if not when:
            raise Invalid("A milestone needs a date.")
        self.store.add("milestones", {"project_id": p["id"], "name": text(name, "Milestone name", MAX_NAME, required=True),
                                      "date": when})
        audit(self.me, "added milestone", p["key"], name=name)

    def remove_milestone(self, key, milestone_id) -> None:
        p = self.project(key)
        self.need(p, "lead")
        if any(m["id"] == milestone_id for m in self.milestones(key)):
            self.store.delete("milestones", milestone_id)
            for t in self.store.find("tasks", ("milestone_id", "==", milestone_id)):
                self.store.update("tasks", t["id"], {"milestone_id": None})

    # --- Goals ------------------------------------------------------------------

    def _staff_only(self) -> None:
        if self.guest or not self.can_use():
            raise NotFound("Not found.")

    def goals(self) -> list[dict]:
        self._staff_only()
        return [self._goal_summary(g) for g in sorted(self.store.find("goals"), key=lambda g: (g.get("due") or "", g["title"]))]

    def goal(self, goal_id: str) -> dict:
        self._staff_only()
        g = self.store.get("goals", goal_id)
        if not g:
            raise NotFound("No such goal.")
        return self._goal_summary(g)

    def _goal_summary(self, g: dict) -> dict:
        total = done = 0
        projects = []
        for pid in g.get("project_ids", []):
            p = self._all_projects().get(pid)
            if not p:
                continue
            tasks = self.store.find("tasks", ("project_id", "==", pid))
            p_done = sum(1 for t in tasks if t["status"] == "done")
            total, done = total + len(tasks), done + p_done
            visible = bool(self.level(p))
            projects.append({"key": p["key"] if visible else None, "name": p["name"] if visible else "A private project",
                             "team": (self._all_teams().get(p.get("team_id")) or {}).get("name", ""),
                             "done": p_done, "total": len(tasks)})
        # Tasks linked one by one. They count once: a task in one of the goal's projects is already counted.
        in_projects = set(g.get("project_ids", []))
        linked = []
        for t in sorted(self.store.find("tasks", ("goal_ids", "array_contains", g["id"])), key=_task_order):
            if t.get("project_id") not in in_projects:
                total, done = total + 1, done + (t["status"] == "done")
            seen = self._with_project(t)
            linked.append({"key": t["key"] if seen else None, "title": t["title"] if seen else "A private task",
                           "status": t["status"],
                           "project": seen["project"]["name"] if seen and not seen["project"].get("own") else ""})
        updates = sorted(self.store.find("goal_updates", ("goal_id", "==", g["id"])), key=lambda u: u["at"], reverse=True)
        return {**g, "projects": projects, "tasks": linked, "done": done, "total": total,
                "percent": round(100 * done / total) if total else 0, "updates": updates,
                "latest": updates[0] if updates else None,
                "can_edit": self.admin or g.get("owner") == self.me}

    def create_goal(self, title, owner, due, description="") -> str:
        self._staff_only()
        owner = optional_email(owner, "Owner") or self.me
        if not self.is_school_account(owner):
            raise Invalid("A goal's owner must have a school account.")
        doc = {"title": text(title, "Goal", MAX_TITLE, required=True), "owner": owner,
               "due": iso_date(due, "Due date"), "description": text(description, "Description", MAX_TEXT),
               "status": "on_track", "project_ids": [], "created": now(), "created_by": self.me}
        goal_id = self.store.add("goals", doc)
        audit(self.me, "created goal", goal_id)
        return goal_id

    def update_goal(self, goal_id, project_keys) -> None:
        g = self.goal(goal_id)
        if not g["can_edit"]:
            raise Forbidden("Only the goal's owner or an admin can change it.")
        everything = self._all_projects()
        # Links to projects this person can't see stay as they are; deleted projects drop off.
        keep = [pid for pid in g.get("project_ids", []) if pid in everything and not self.level(everything[pid])]
        chosen = [self.project(k)["id"] for k in project_keys]
        self.store.update("goals", goal_id, {"project_ids": sorted(set(keep + chosen))})
        audit(self.me, "changed goal projects", goal_id)

    def add_goal_update(self, goal_id, status, body) -> None:
        g = self.goal(goal_id)
        if not g["can_edit"]:
            raise Forbidden("Only the goal's owner or an admin can post updates.")
        status = one_of(status, GOAL_STATUSES, "Status")
        self.store.add("goal_updates", {"goal_id": goal_id, "author": self.me, "status": status,
                                        "body": text(body, "Update", MAX_COMMENT, required=True), "at": now()})
        self.store.update("goals", goal_id, {"status": status})
        audit(self.me, "posted goal update", goal_id, status=status)

    # --- People and workload ----------------------------------------------------

    def project_stats(self, key: str) -> dict:
        """The figures for a project's dashboard. Anyone who can see the project can see them."""
        p = self.project(key)
        tasks = self.project_tasks(key, include_old_done=True)
        today = self.today if isinstance(self.today, date) else dates.parse(self.today)
        week_end = today + timedelta(days=6 - today.weekday())
        open_ = [t for t in tasks if t["status"] != "done"]
        overdue = [t for t in open_ if t.get("due") and dates.parse(t["due"]) < today]
        names = {s["id"]: s["name"] for s in self.sections(p)}
        by_person: dict[str, list[int]] = defaultdict(lambda: [0, 0])
        for t in open_:
            for a in assignees_of(t) or [""]:
                by_person[a][0] += 1
                by_person[a][1] += t in overdue
        # Ten weeks of history, Monday to Sunday, ending this week.
        monday = today - timedelta(days=today.weekday())
        weeks = [monday - timedelta(weeks=n) for n in range(9, -1, -1)]

        def day(v):
            return v.date() if hasattr(v, "date") else dates.parse(v)
        history = []
        for start in weeks:
            end = start + timedelta(days=6)
            history.append({
                "week": start.isoformat(),
                "created": sum(1 for t in tasks if t.get("created") and start <= day(t["created"]) <= end),
                "completed": sum(1 for t in tasks if t.get("done_at") and start <= day(t["done_at"]) <= end),
                "total": sum(1 for t in tasks if t.get("created") and day(t["created"]) <= end),
                "done": sum(1 for t in tasks if t.get("done_at") and day(t["done_at"]) <= end),
            })
        return {
            "total": len(tasks), "open": len(open_), "done": len(tasks) - len(open_), "overdue": len(overdue),
            "due_this_week": sum(1 for t in open_ if t.get("due") and today <= dates.parse(t["due"]) <= week_end),
            "no_date": sum(1 for t in open_ if not t.get("due")),
            "unassigned": sum(1 for t in open_ if not assignees_of(t)),
            "done_this_week": sum(1 for t in tasks if t.get("done_at") and day(t["done_at"]) >= monday),
            "by_status": dict(Counter(t["status"] for t in tasks)),
            "by_priority": dict(Counter(t.get("priority", "normal") for t in open_)),
            "by_section": [{"name": names.get(sid, "No section") if sid else "No section", "open": c[0], "done": c[1]}
                           for sid, c in _count_sections(tasks).items()],
            "by_person": [{"email": a or None, "open": c[0], "overdue": c[1]}
                          for a, c in sorted(by_person.items(), key=lambda kv: -kv[1][0])],
            "weeks": history,
        }

    def can_see_people(self) -> bool:
        return self.admin or (not self.guest and any(p["level"] == "lead" for p in self.projects()))

    def workload(self) -> dict:
        """Open, overdue and recently finished tasks per person, in the projects this
        person leads (admins: all), with how much is due in each of the next 4 weeks."""
        if not self.can_see_people():
            raise Forbidden("Only project leads and admins can see this.")
        led = [p for p in self.projects() if p["level"] == "lead" and not p.get("archived")]
        tasks = [{**t, "project": p} for p in led for t in self.store.find("tasks", ("project_id", "==", p["id"]))]
        # Plus tasks outside projects that this person gave to someone else.
        tasks += [t for t in self._visible(self.store.find("tasks", ("created_by", "==", self.me)))
                  if t["project"].get("own") and any(a != self.me for a in assignees_of(t))]
        weeks = [dates.week_start(self.today) + timedelta(weeks=i) for i in range(4)]
        recent = now() - timedelta(days=14)
        rows: dict[str, dict] = defaultdict(lambda: {"open": 0, "overdue": 0, "done": 0, "weeks": [0, 0, 0, 0],
                                                       "tasks": []})
        for t in tasks:
            for who in assignees_of(t):  # a task shared by several people counts for each
                if t["project"].get("own") and who == self.me:
                    continue
                row = rows[who]
                if t["status"] == "done":
                    if t.get("done_at") and t["done_at"] >= recent:
                        row["done"] += 1
                    continue
                row["open"] += 1
                row["tasks"].append(t)
                due = dates.parse(t.get("due"))
                if due and due < self.today:
                    row["overdue"] += 1
                for i, start in enumerate(weeks):
                    if due and start <= due < start + timedelta(days=7):
                        row["weeks"][i] += 1
        people = []
        for address, row in rows.items():
            busiest = max(row["weeks"])
            people.append({"email": address, "name": self.full_name(address),
                           "guest": not self.is_school_account(address), **row,
                           "tasks": sorted(row["tasks"], key=_task_order), "busiest": busiest})
        people.sort(key=lambda r: (-r["overdue"], -r["open"], r["name"].lower()))
        return {"people": people, "weeks": weeks, "projects": led}

    # --- Search -----------------------------------------------------------------

    def search(self, q: str) -> dict:
        q = (q or "").strip()
        if not q:
            return {"tasks": [], "projects": [], "exact": None}
        if TASK_KEY.match(q.upper()):
            try:
                return {"tasks": [], "projects": [], "exact": self.task(q)}
            except NotFound:
                pass
        needle = q.lower()
        projects = self.projects()
        found = []
        for p in projects:
            for t in self.store.find("tasks", ("project_id", "==", p["id"])):
                if needle in t["title"].lower() or needle in (t.get("description") or "").lower():
                    found.append({**t, "project": p})
        mine = self.store.find("tasks", ("created_by", "==", self.me)) + self._assigned_to(self.me)
        own = {t["id"]: t for t in mine if t.get("project_id") is None}
        for t in self._visible(list(own.values())):
            if needle in t["title"].lower() or needle in (t.get("description") or "").lower():
                found.append(t)
        found.sort(key=lambda t: (t["status"] == "done", _task_order(t)))
        return {"tasks": found[:50], "projects": [p for p in projects if needle in p["name"].lower()], "exact": None}


def _check_dates(start: str | None, due: str | None) -> None:
    if start and due and start > due:
        raise Invalid("The start date has to be on or before the due date.")


def _and(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def rank_of(t: dict) -> float:
    """A task's place in its project's custom order. Tasks from before custom order
    keep the order they were made in."""
    r = t.get("rank")
    return float(r) if r is not None else t.get("number", 0) * 1024.0


def _count_sections(tasks: list[dict]) -> dict:
    found: dict = {}
    for t in tasks:
        c = found.setdefault(t.get("section_id"), [0, 0])
        c[t["status"] == "done"] += 1
    return found


def _task_order(t: dict):
    return (t.get("due") or "9999-12-31", {"high": 0, "normal": 1, "low": 2}.get(t.get("priority"), 1), t.get("number", 0))


def send_reminders(store, hooks, today: date, domains=None, groups=None) -> int:
    """Once a day: tell each assignee about their open tasks due tomorrow, in their
    inbox (and Slack, if it's on). Runs on the first visit of the day, as Docket
    itself rather than as whoever happened to visit, and only ever tells people
    about their own tasks. Returns how many reminders went out."""
    marker = store.get("meta", "reminders")
    if marker and marker.get("last") == today.isoformat():
        return 0
    store.set("meta", "reminders", {"last": today.isoformat()})
    tomorrow = (today + timedelta(days=1)).isoformat()
    projects = {p["id"]: p for p in store.find("projects")}
    teams = {t["id"]: t for t in store.find("teams")}
    sent = 0
    for t in store.find("tasks", ("due", "==", tomorrow)):
        people = assignees_of(t)
        if not people or t["status"] == "done" or t.get("reminded_for") == tomorrow:
            continue
        p = projects.get(t["project_id"]) if t.get("project_id") else OWN
        if p is None or p.get("archived"):
            continue
        p = {**p, "team": teams.get(p.get("team_id"))}
        store.update("tasks", t["id"], {"reminded_for": tomorrow})
        for who in people:
            store.add("notifications", {"to": who, "text": f"{t['key']} is due tomorrow", "task_key": t["key"],
                                        "title": t["title"], "at": now(), "read": False, "kind": "due"})
            hooks.on("reminder", task=t, project=p, to=who)
            if groups is not None and may_see(store, who, t, domains, groups):
                hooks.on("notified", to=who, text=f"{t['key']} is due tomorrow", task=t, kind="due")
            sent += 1
    return sent


def may_see(store, address: str, task: dict, domains, groups) -> bool:
    """Whether someone can still see a task, checked before anything about it leaves
    Docket by email. Answers as that person, never more widely: staff must still be on
    Docket (the list, a team or a project) and have access to the project; guests must
    still be on it. Admin rights aren't counted, so an admin who isn't on the project
    simply isn't emailed (their inbox still has it)."""
    from .school import User
    guest = not any(address.endswith("@" + d) for d in domains or [])
    roles = frozenset({"guest"} if guest else {"staff"})
    viewer = Docket(store, User(address, roles), groups, domains)
    try:
        viewer.task(task["key"])
        return True
    except (NotFound, Forbidden):
        return False
