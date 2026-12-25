"""Made-up teams, projects and tasks for trying Docket locally .

Only scripts/demo.py uses it, with the in-memory store.
"""

from __future__ import annotations

from datetime import timedelta

from . import dates
from .docket import Docket
from .school import StaticGroups, User


def people(domain: str) -> dict[str, str]:
    return {name: f"{name}@{domain}" for name in ("maya.chen", "luis.ortega", "priya.raman", "dana.whitfield", "sam.okafor")}


def groups(domain: str, admin: str) -> StaticGroups:
    p = people(domain)
    return StaticGroups({f"it-team@{domain}": {admin, p["maya.chen"], p["luis.ortega"], p["priya.raman"]},
                         f"admissions@{domain}": {p["dana.whitfield"], p["sam.okafor"]}})


def seed(store, domain: str, admin: str, grp: StaticGroups) -> None:
    today = dates.today()
    day = lambda n: (today + timedelta(days=n)).isoformat()  # noqa: E731
    p = people(domain)
    boss = Docket(store, User(admin, frozenset({"admin"})), grp, {domain})
    it = boss.create_team("IT", f"it-team@{domain}", "#it-team", False)
    adm = boss.create_team("Admissions", f"admissions@{domain}", "#admissions", False)
    boss.create_project(it["id"], "SYS", "Systems", "Servers, sign-in, networks and the things that keep school running.")
    boss.create_project(it["id"], "HELP", "Help desk")
    boss.create_project(adm["id"], "ADM", "Admissions season")
    boss.create_project(it["id"], "LIB", "New library system", visibility="private")
    boss.update_project("LIB", "New library system", "Vendor rollout with Northbuild.", "private", False)
    boss.add_member("LIB", p["maya.chen"], "edit")

    def task(key, title, who, start, due, status="todo", priority="normal"):
        return boss.create_task(key, title, assignee=who, start=day(start) if start is not None else None,
                                due=day(due) if due is not None else None, status=status, priority=priority)

    task("SYS", "Firewall license renewal (vendor quote)", p["luis.ortega"], -6, -3, "waiting")
    task("SYS", "Firewall upgrade over winter break", p["luis.ortega"], 14, 23)
    t = task("SYS", "Renew the Canvas single sign-on certificate", admin, -5, 0, "doing", "high")
    task("SYS", "Turn on sign-on for the new library system", admin, 2, 9)
    task("SYS", "Move printer queues to the new print server", p["maya.chen"], -4, 4, "doing")
    task("SYS", "Update staff wifi password and tell staff", p["luis.ortega"], 3, 7)
    task("SYS", "Plan summer wifi upgrade", admin, 29, 39)
    task("SYS", "Reset Lower School iPad profiles", p["priya.raman"], -9, -5, "done")
    task("HELP", "Replace projector bulb in Room 204", admin, None, -3, "waiting")
    task("HELP", "Set up rooms for parent conferences", admin, 0, 3, "doing")
    task("HELP", "Classroom tech check before break", p["priya.raman"], 7, 10)
    task("HELP", "Laptops for spring hires", p["maya.chen"], 28, 46)
    task("ADM", "Send interview day schedule to tour guides", p["dana.whitfield"], None, 0)
    task("ADM", "Check application portal emails reach families", admin, None, 4)
    task("LIB", "Import the catalog", p["maya.chen"], 1, 12, "doing")
    boss.add_person(f"riley.park@{domain}")  # on Docket, but on no team
    Docket(store, User(f"jordan.wu@{domain}", frozenset({"staff"})), grp, {domain}).seen()  # signed in, waiting
    boss.add_team_member(it["id"], admin, lead=True)
    boss.add_team_member(adm["id"], p["dana.whitfield"], lead=True)
    boss.add_team_member(adm["id"], p["sam.okafor"])
    boss.update_task("SYS-1", {"labels": "vendor, network"})
    boss.update_task("SYS-2", {"labels": "network"})
    boss.update_task("SYS-6", {"labels": "network, staff comms"})
    boss.update_task("HELP-1", {"labels": "classroom"})
    boss.create_task("HELP", "Check overnight backups finished", assignee=admin, due=day(1), repeat="weekly",
                     label_list="backups")
    boss.create_task("TASK", "Write up notes from the tech committee", assignee=admin, due=day(2))
    boss.create_task("TASK", "Renew my CPR certification", assignee=admin, due=day(40))
    boss.create_task("TASK", "Send Luis the new vendor contacts", assignee=p["luis.ortega"], due=day(3))
    boss.update_task("SYS-2", {"waits_on": "SYS-1"})
    boss.add_assignee("SYS-3", p["luis.ortega"])
    boss.create_task(None, "Export the current settings", assignee=admin, due=day(1), parent="SYS-3")
    boss.create_task(None, "Test sign-in with a staff account", assignee=p["luis.ortega"], due=day(3), parent="SYS-3")
    boss.create_task(None, "Tell staff about the change", parent="SYS-3")
    boss.update_task("SYS-4", {"waits_on": "SYS-3"})
    for step, done in (("Make the new certificate in Google Admin", True), ("Upload it to Canvas", True),
                       ("Test with a staff account", True), ("Test with a student account, then make it primary", False)):
        boss.add_check(t["key"], step)
        if done:
            boss.toggle_check(t["key"], len(boss.task(t["key"])["checklist"]) - 1)
    boss.add_link(t["key"], "https://docs.google.com/document/d/example/edit", "SSO runbook")
    boss.add_link(t["key"], "https://docs.google.com/spreadsheets/d/example/edit", "Test accounts")
    Docket(store, User(p["maya.chen"], frozenset({"staff"})), grp, {domain}).add_comment(
        t["key"], f"Staff login works with the new one. @{admin.split('@')[0]} want me to grab a student test account?")
    # Sections, as a team would set them up, and a formatted description.
    now_ = boss.add_section("SYS", "This term")["id"]
    brk = boss.add_section("SYS", "Over winter break")["id"]
    summer = boss.add_section("SYS", "Summer projects")["id"]
    for key, sid in (("SYS-1", now_), ("SYS-3", now_), ("SYS-5", now_), ("SYS-6", now_), ("SYS-8", now_),
                     ("SYS-2", brk), ("SYS-4", brk), ("SYS-7", summer)):
        boss.update_task(key, {"section_id": sid})
    boss.add_section("HELP", "Requests")
    boss.update_task(t["key"], {"description_doc": {"type": "doc", "content": [
        {"type": "paragraph", "content": [
            {"type": "text", "text": "The Canvas sign-on certificate expires "},
            {"type": "text", "text": "this Friday", "marks": [{"type": "bold"}]},
            {"type": "text", "text": ". If it lapses, nobody can sign in to Canvas. Follow the "},
            {"type": "text", "text": "SSO runbook", "marks": [{"type": "link", "attrs": {"href": "https://docs.google.com/document/d/example/edit"}}]},
            {"type": "text", "text": "."}]},
        {"type": "heading", "attrs": {"level": 3}, "content": [{"type": "text", "text": "Before switching over"}]},
        {"type": "bulletList", "content": [
            {"type": "listItem", "content": [{"type": "paragraph", "content": [{"type": "text", "text": "Tell the front office the morning of"}]}]},
            {"type": "listItem", "content": [{"type": "paragraph", "content": [
                {"type": "text", "text": "Check with "},
                {"type": "mention", "attrs": {"id": p["luis.ortega"], "label": "Luis Ortega"}},
                {"type": "text", "text": " that the old one is revoked"}]}]}]}]}})
    boss.add_milestone("SYS", "Winter break begins", day(11))
    g1 = boss.create_goal("No surprise outages during the school day", admin, day(180))
    boss.update_goal(g1, ["SYS"])
    boss.add_goal_update(g1, "on_track", "Certificate renewal is nearly done; the firewall upgrade is planned for break.")
    g2 = boss.create_goal("Every family can apply and enroll online", p["dana.whitfield"], day(85))
    boss.update_goal(g2, ["ADM", "SYS"])
    boss.add_goal_update(g2, "at_risk", "Portal emails aren't reaching some families; IT is on it in ADM-2.")
    # Requests to a team, and approvals.
    from . import asks
    asks.set_forms(boss, it["id"], [
        {"name": "Tech help", "intro": "Something broken or not working in a room or on a laptop. Say which room.", "project": "HELP"},
        {"name": "Buy software or equipment", "intro": "Say what it's for and roughly what it costs.", "project": "SYS",
         "approver": p["dana.whitfield"]}])
    dana = Docket(store, User(p["dana.whitfield"], frozenset({"staff"})), grp, {domain})
    asks.set_forms(dana, adm["id"], [
        {"name": "Tour for a visiting family", "intro": "Give the family's name and the day they'd like.", "project": "ADM"}])
    help_form, buy_form = boss._all_teams()[it["id"]]["forms"]
    adm_form = dana._all_teams()[adm["id"]]["forms"][0]
    sam = Docket(store, User(p["sam.okafor"], frozenset({"staff"})), grp, {domain})
    asks.submit(sam, it["id"], help_form["id"], "Room 112 speakers crackle", "Mostly during videos.", day(2))
    asks.submit(sam, it["id"], buy_form["id"], "Document camera for the admissions office", "About $250.", None)
    asks.submit(boss, adm["id"], adm_form["id"], "Tour for the Alvarez family", "They'd like a Thursday morning.", day(6))
    adm_task = boss.create_task("ADM", "Book catering for interview day", assignee=p["dana.whitfield"], due=day(9))
    asks.ask_approval(dana, adm_task["key"], admin, "Quote is $640 from the usual caterer. Within budget?")
