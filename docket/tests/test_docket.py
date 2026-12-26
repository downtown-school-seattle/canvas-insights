"""Docket's rules, tested without the web pages: who can see and change what,
and how tasks, dates and goals behave. Guests get the most tests, since a
mistake there would show school work to outsiders."""

from datetime import date, timedelta

import pytest

from docket.docket import Docket
from docket.model import Forbidden, Invalid, NotFound
from docket.store import MemoryStore
from docket.school import StaticGroups
from docket.school import User

TODAY = date(2026, 12, 7)


@pytest.fixture(autouse=True)
def guests(monkeypatch):
    """Guests are off in Insights, but the rules for them stay tested."""
    monkeypatch.setattr(Docket, "guests_on", True)


DOMAINS = {"school.org"}
GROUPS = StaticGroups({"it@school.org": {"lee@school.org", "kim@school.org"},
                       "ops@school.org": {"ray@school.org"}})


class Recorder:
    def __init__(self):
        self.events = []

    def on(self, event, **data):
        self.events.append((event, data))


@pytest.fixture
def store():
    return MemoryStore()


def as_(store, address, *roles, hooks=None):
    roles = roles or (("guest",) if not address.endswith("@school.org") else ("staff",))
    return Docket(store, User(address, frozenset(roles)), GROUPS, DOMAINS, hooks=hooks, on=TODAY)


@pytest.fixture
def world(store):
    """Two teams; IT has an open project SYS and a private one HR; Ops allows guests and has GYM."""
    admin = as_(store, "admin@school.org", "admin")
    it = admin.create_team("IT", "it@school.org", "#it-team", False)
    ops = admin.create_team("Ops", "ops@school.org", "", True)
    lee = as_(store, "lee@school.org")
    lee.create_project(it["id"], "SYS", "Systems")
    lee.create_project(it["id"], "HR", "Hiring", visibility="private")
    ray = as_(store, "ray@school.org")
    ray.create_project(ops["id"], "GYM", "Gym renovation")
    ray.update_project("GYM", "Gym renovation", "", "private", True)
    return {"it": it, "ops": ops}


# --- Who can see and change projects ----------------------------------------------

def test_open_project_team_edits_other_staff_comment(store, world):
    assert as_(store, "kim@school.org").project("SYS")["level"] == "edit"
    assert as_(store, "ray@school.org").project("SYS")["level"] == "comment"
    assert as_(store, "lee@school.org").project("SYS")["level"] == "lead"
    assert as_(store, "admin@school.org", "admin").project("SYS")["level"] == "lead"


def test_private_project_is_invisible_to_others_even_teammates(store, world):
    with pytest.raises(NotFound):
        as_(store, "kim@school.org").project("HR")
    assert "HR" not in [p["key"] for p in as_(store, "kim@school.org").projects()]
    lee = as_(store, "lee@school.org")
    lee.add_member("HR", "kim@school.org", "comment")
    assert as_(store, "kim@school.org").project("HR")["level"] == "comment"


def test_commenters_cant_change_tasks(store, world):
    as_(store, "lee@school.org").create_task("SYS", "Renew certificate")
    ray = as_(store, "ray@school.org")
    with pytest.raises(Forbidden):
        ray.create_task("SYS", "Sneaky")
    with pytest.raises(Forbidden):
        ray.update_task("SYS-1", {"status": "done"})
    ray.add_comment("SYS-1", "Can I help?")  # commenting is fine


def test_only_leads_change_access(store, world):
    with pytest.raises(Forbidden):
        as_(store, "kim@school.org").add_member("SYS", "ray@school.org", "edit")
    with pytest.raises(Forbidden):
        as_(store, "kim@school.org").update_project("SYS", "Systems", "", "private", False)


def test_a_project_always_keeps_a_lead(store, world):
    with pytest.raises(Invalid):
        as_(store, "lee@school.org").remove_member("SYS", "lee@school.org")


def test_only_team_members_start_projects_and_keys_are_unique(store, world):
    with pytest.raises(Forbidden):
        as_(store, "ray@school.org").create_project(world["it"]["id"], "NEW", "Nope")
    with pytest.raises(Invalid):
        as_(store, "kim@school.org").create_project(world["it"]["id"], "SYS", "Again")
    with pytest.raises(Invalid):
        as_(store, "kim@school.org").create_project(world["it"]["id"], "s", "Bad code")


def test_only_admins_manage_teams(store, world):
    with pytest.raises(Forbidden):
        as_(store, "lee@school.org").create_team("X", "", "", False)


# --- Guests -------------------------------------------------------------------

def invite_rosa(store, until="2027-03-31", can="comment"):
    as_(store, "ray@school.org").add_member("GYM", "rosa@northbuild.com", can, until)


def test_guest_sees_only_projects_shared_with_them(store, world):
    rosa = as_(store, "rosa@northbuild.com")
    assert rosa.projects() == []
    invite_rosa(store)
    rosa = as_(store, "rosa@northbuild.com")
    assert [p["key"] for p in rosa.projects()] == ["GYM"]
    for key in ("SYS", "HR"):
        with pytest.raises(NotFound):
            rosa.project(key)
    assert rosa.teams() == []
    with pytest.raises(NotFound):
        rosa.team(world["it"]["id"])


def test_guest_cant_see_tasks_elsewhere_by_any_route(store, world):
    lee = as_(store, "lee@school.org")
    lee.create_task("SYS", "Secret budget numbers", assignee="lee@school.org")
    invite_rosa(store)
    rosa = as_(store, "rosa@northbuild.com")
    with pytest.raises(NotFound):
        rosa.task("SYS-1")
    assert rosa.search("budget")["tasks"] == []
    assert rosa.search("SYS-1")["exact"] is None
    with pytest.raises(NotFound):
        rosa.goals()
    with pytest.raises(Forbidden):
        rosa.workload()


def test_guest_sees_tasks_assigned_to_them_only_in_shared_projects(store, world):
    invite_rosa(store, can="edit")
    ray = as_(store, "ray@school.org")
    ray.create_task("GYM", "Pick floor finish", assignee="rosa@northbuild.com")
    rosa = as_(store, "rosa@northbuild.com")
    assert [t["key"] for t in rosa.my_tasks()] == ["GYM-1"]
    rosa.update_task("GYM-1", {"status": "doing"})
    # Taking guests off the project hides everything at once.
    ray.update_project("GYM", "Gym renovation", "", "private", False)
    rosa = as_(store, "rosa@northbuild.com")
    assert rosa.my_tasks() == [] and rosa.projects() == []
    with pytest.raises(NotFound):
        rosa.task("GYM-1")


def test_guest_access_ends_on_its_date(store, world):
    invite_rosa(store, until="2026-12-20")
    assert as_(store, "rosa@northbuild.com").projects()
    later = Docket(store, User("rosa@northbuild.com", frozenset({"guest"})), GROUPS, DOMAINS, on=date(2026, 12, 21))
    assert later.projects() == []


def test_team_must_allow_guests_too(store, world):
    lee = as_(store, "lee@school.org")
    with pytest.raises(Invalid):
        lee.update_project("SYS", "Systems", "", "staff", True)  # IT doesn't allow guests
    with pytest.raises(Invalid):
        lee.add_member("SYS", "rosa@northbuild.com", "view", "2027-01-31")
    invite_rosa(store)
    as_(store, "admin@school.org", "admin").update_team(world["ops"]["id"], "Ops", "ops@school.org", "", False)
    assert as_(store, "rosa@northbuild.com").projects() == []


def test_guests_need_an_end_date_and_cant_lead(store, world):
    ray = as_(store, "ray@school.org")
    with pytest.raises(Invalid):
        ray.add_member("GYM", "rosa@northbuild.com", "edit", "")
    with pytest.raises(Invalid):
        ray.add_member("GYM", "rosa@northbuild.com", "lead", "2027-03-31")
    with pytest.raises(Invalid):
        ray.add_member("GYM", "rosa@northbuild.com", "edit", "2026-12-01")  # already past


def test_staff_role_never_lets_an_outsider_in(store, world):
    """An outside address that somehow arrives with the staff role still isn't a member anywhere."""
    invite_rosa(store)
    outsider = Docket(store, User("eve@gmail.com", frozenset({"guest"})), GROUPS, DOMAINS, on=TODAY)
    assert outsider.projects() == []


def test_guests_only_learn_about_people_on_their_project(store, world):
    invite_rosa(store, can="edit")
    rosa = as_(store, "rosa@northbuild.com")
    people = rosa.project_people(rosa.project("GYM"))
    assert "rosa@northbuild.com" in people and "ray@school.org" in people
    staff_view = as_(store, "ray@school.org")
    assert set(people) <= set(staff_view.project_people(staff_view.project("GYM")))


def test_inbox_hides_notes_from_projects_you_lost(store, world):
    invite_rosa(store, can="edit")
    ray = as_(store, "ray@school.org")
    ray.create_task("GYM", "Pick floor finish", assignee="rosa@northbuild.com")
    assert len(as_(store, "rosa@northbuild.com").inbox()) == 1
    ray.remove_member("GYM", "rosa@northbuild.com")
    assert as_(store, "rosa@northbuild.com").inbox() == []


# --- Tasks ----------------------------------------------------------------------

def test_task_keys_count_up_per_project(store, world):
    lee = as_(store, "lee@school.org")
    assert [lee.create_task("SYS", f"Task {i}")["key"] for i in range(3)] == ["SYS-1", "SYS-2", "SYS-3"]
    assert lee.create_task("HR", "Other project")["key"] == "HR-1"
    assert lee.task("sys-2")["title"] == "Task 1"


def test_assignee_must_be_on_the_project(store, world):
    lee = as_(store, "lee@school.org")
    lee.create_task("SYS", "Mine", assignee="kim@school.org")  # in the team's group
    with pytest.raises(Invalid):
        lee.create_task("SYS", "Theirs", assignee="stranger@gmail.com")


def test_assigning_notifies_and_fires_hooks(store, world):
    hooks = Recorder()
    lee = as_(store, "lee@school.org", hooks=hooks)
    lee.create_task("SYS", "Renew certificate", assignee="kim@school.org", due="2026-12-09")
    assert [e for e, _ in hooks.events] == ["task_created", "notified", "assigned"]
    kim = as_(store, "kim@school.org")
    assert kim.unread() == 1 and "assigned you SYS-1" in kim.inbox()[0]["text"]
    lee.update_task("SYS-1", {"status": "done"})
    assert "task_done" in [e for e, _ in hooks.events]


def test_bad_input_is_refused(store, world):
    lee = as_(store, "lee@school.org")
    for kwargs in ({"title": ""}, {"title": "x" * 201}, {"title": "ok", "due": "tomorrow"},
                   {"title": "ok", "status": "finished"}, {"title": "ok", "start": "2026-12-10", "due": "2026-12-09"}):
        with pytest.raises(Invalid):
            lee.create_task("SYS", **kwargs)


def test_links_only_allow_web_addresses_and_know_google_files(store, world):
    lee = as_(store, "lee@school.org")
    lee.create_task("SYS", "Doc it")
    with pytest.raises(Invalid):
        lee.add_link("SYS-1", "javascript:alert(1)")
    lee.add_link("SYS-1", "https://docs.google.com/document/d/abc/edit", "Runbook")
    lee.add_link("SYS-1", "https://docs.google.com/spreadsheets/d/xyz/edit")
    links = lee.task("SYS-1")["links"]
    assert [(l["label"], l["title"]) for l in links] == [("DOC", "Runbook"), ("SHEET", "Google Sheet")]


def test_comments_mention_people_on_the_project(store, world):
    hooks = Recorder()
    lee = as_(store, "lee@school.org", hooks=hooks)
    lee.create_task("SYS", "Certificate")
    lee.add_comment("SYS-1", "@kim can you test? cc @nobody and @ray")
    mentioned = [d["to"] for e, d in hooks.events if e == "mentioned"]
    assert mentioned == ["kim@school.org"]  # ray isn't in IT, nobody doesn't exist
    assert "kim@school.org" in lee.task("SYS-1")["watchers"]


def test_checklist(store, world):
    lee = as_(store, "lee@school.org")
    lee.create_task("SYS", "Certificate")
    lee.add_check("SYS-1", "Make it")
    lee.add_check("SYS-1", "Upload it")
    lee.toggle_check("SYS-1", 0)
    assert [c["done"] for c in lee.task("SYS-1")["checklist"]] == [True, False]
    lee.remove_check("SYS-1", 1)
    assert len(lee.task("SYS-1")["checklist"]) == 1


def test_waiting_on_tasks_no_loops(store, world):
    lee = as_(store, "lee@school.org")
    for t in ("A", "B", "C"):
        lee.create_task("SYS", t)
    lee.update_task("SYS-2", {"waits_on": "SYS-1"})
    lee.update_task("SYS-3", {"waits_on": "SYS-2"})
    with pytest.raises(Invalid, match="loop"):
        lee.update_task("SYS-1", {"waits_on": "SYS-3"})
    with pytest.raises(Invalid):
        lee.update_task("SYS-1", {"waits_on": "SYS-1"})
    with pytest.raises(Invalid):
        lee.update_task("SYS-1", {"waits_on": "HR-1"})


def test_moving_a_task_pushes_tasks_that_wait_on_it(store, world):
    lee = as_(store, "lee@school.org")
    lee.create_task("SYS", "Order firewall", start="2026-12-01", due="2026-12-04")
    lee.create_task("SYS", "Install firewall", start="2026-12-07", due="2026-12-09")
    lee.create_task("SYS", "Unrelated", start="2026-12-07", due="2026-12-08")
    lee.update_task("SYS-2", {"waits_on": "SYS-1"})
    moved = lee.move_dates("SYS-1", "2026-12-03", "2026-12-10")
    assert moved == ["SYS-1", "SYS-2"]
    t2 = lee.task("SYS-2")
    assert (t2["start"], t2["due"]) == ("2026-12-11", "2026-12-13")  # keeps its length
    assert lee.task("SYS-3")["start"] == "2026-12-07"


def test_my_tasks_tabs(store, world):
    lee = as_(store, "lee@school.org")
    lee.create_task("SYS", "For Kim", assignee="kim@school.org")
    kim = as_(store, "kim@school.org")
    kim.create_task("SYS", "Mine", assignee="kim@school.org")
    assert [t["title"] for t in kim.my_tasks("assigned")] == ["For Kim", "Mine"]
    assert [t["title"] for t in lee.my_tasks("watching")] == ["For Kim"]
    assert [t["title"] for t in lee.my_tasks("created")] == ["For Kim"]


def test_old_done_tasks_leave_the_board(store, world):
    lee = as_(store, "lee@school.org")
    lee.create_task("SYS", "Old")
    lee.update_task("SYS-1", {"status": "done"})
    store.update("tasks", lee.task("SYS-1")["id"], {"done_at": lee.task("SYS-1")["done_at"] - timedelta(days=20)})
    assert lee.project_tasks("SYS") == []
    assert len(lee.project_tasks("SYS", include_old_done=True)) == 1


# --- Goals and people ---------------------------------------------------------

def test_goal_progress_counts_tasks_but_hides_private_project_names(store, world):
    lee = as_(store, "lee@school.org")
    lee.create_task("SYS", "One")
    lee.create_task("HR", "Two")
    lee.update_task("SYS-1", {"status": "done"})
    goal_id = lee.create_goal("No surprise outages", "lee@school.org", "2027-06-12")
    lee.update_goal(goal_id, ["SYS", "HR"])
    g = lee.goal(goal_id)
    assert (g["done"], g["total"], g["percent"]) == (1, 2, 50)
    kim_view = as_(store, "kim@school.org").goal(goal_id)
    assert sorted(p["name"] for p in kim_view["projects"]) == ["A private project", "Systems"]
    with pytest.raises(Forbidden):
        as_(store, "kim@school.org").add_goal_update(goal_id, "at_risk", "Not mine to update")
    lee.add_goal_update(goal_id, "at_risk", "Firewall is late")
    assert lee.goal(goal_id)["status"] == "at_risk"


def test_tasks_link_to_goals_and_count_once(store, world):
    lee = as_(store, "lee@school.org")
    lee.create_task("SYS", "In the goal's project")
    lee.create_task("HR", "Private hiring step")
    own = lee.create_task("TASK", "My own step")
    goal_id = lee.create_goal("No surprise outages", "lee@school.org", "2027-06-12")
    lee.update_goal(goal_id, ["SYS"])
    assert (lee.goal(goal_id)["done"], lee.goal(goal_id)["total"]) == (0, 1)
    kim = as_(store, "kim@school.org")
    # Anyone who can edit a task can link it; it counts once even when its project is already in the goal.
    kim.update_task("SYS-1", {"goal_ids": [goal_id]})
    lee.update_task("HR-1", {"goal_ids": [goal_id], "status": "done"})
    lee.update_task(own["key"], {"goal_ids": [goal_id]})
    g = lee.goal(goal_id)
    assert (g["done"], g["total"]) == (1, 3)
    assert sorted(t["title"] for t in g["tasks"]) == ["In the goal's project", "My own step", "Private hiring step"]
    # Kim sees that a private task counts, not what it is.
    seen = {t["title"]: t for t in kim.goal(goal_id)["tasks"]}
    assert "Private hiring step" not in seen and seen["A private task"]["key"] is None
    assert seen["A private task"]["project"] == "" and "My own step" not in seen
    assert [x["id"] for x in lee.task_goals(lee.task("HR-1"))] == [goal_id]
    assert "goals this counts toward" in " ".join(h["text"] for h in lee.history(lee.task("HR-1")))
    with pytest.raises(Invalid):
        lee.update_task("SYS-1", {"goal_ids": ["no-such-goal"]})
    with pytest.raises(Invalid):
        lee.update_task("SYS-1", {"goal_ids": goal_id})
    lee.update_task("SYS-1", {"goal_ids": []})
    assert lee.goal(goal_id)["total"] == 3   # still in SYS, which the goal follows


def test_guests_cant_see_or_set_goals_on_tasks(store, world):
    lee = as_(store, "lee@school.org")
    goal_id = lee.create_goal("Open the gym", "lee@school.org", "")
    invite_rosa(store, can="edit")
    ray = as_(store, "ray@school.org")
    ray.create_task("GYM", "Paint")
    ray.update_task("GYM-1", {"goal_ids": [goal_id]})
    rosa = as_(store, "rosa@northbuild.com")
    t = rosa.task("GYM-1")
    assert rosa.task_goals(t) == [] and rosa.goal_choices() == []
    with pytest.raises(Invalid):
        rosa.update_task("GYM-1", {"goal_ids": []})
    with pytest.raises(NotFound):
        rosa.goal(goal_id)


def test_kim_cant_drop_a_private_project_from_a_goal_by_saving(store, world):
    lee = as_(store, "lee@school.org")
    goal_id = lee.create_goal("Goal", "kim@school.org", "")
    admin = as_(store, "admin@school.org", "admin")
    admin.update_goal(goal_id, ["SYS", "HR"])
    as_(store, "kim@school.org").update_goal(goal_id, ["SYS"])
    assert len(admin.goal(goal_id)["projects"]) == 2


def test_workload_for_leads_and_admins_only(store, world):
    lee = as_(store, "lee@school.org")
    lee.create_task("SYS", "Late", assignee="kim@school.org", due="2026-12-01")
    lee.create_task("SYS", "Soon", assignee="kim@school.org", due="2026-12-15")
    data = lee.workload()
    kim = next(p for p in data["people"] if p["email"] == "kim@school.org")
    assert (kim["open"], kim["overdue"], kim["weeks"]) == (2, 1, [0, 1, 0, 0])
    assert not as_(store, "kim@school.org").can_see_people()
    with pytest.raises(Forbidden):
        as_(store, "kim@school.org").workload()
    # Ray leads only GYM, so he doesn't see Kim's SYS work.
    assert as_(store, "ray@school.org").workload()["people"] == []


def test_timeline_puts_waiting_tasks_under_what_they_wait_on(store, world):
    from docket import timeline
    lee = as_(store, "lee@school.org")
    lee.create_task("SYS", "Order", start="2026-12-01", due="2026-12-03")
    lee.create_task("SYS", "Other", start="2026-12-02", due="2026-12-04")
    lee.create_task("SYS", "Install", start="2026-12-10", due="2026-12-12")
    lee.create_task("SYS", "No dates")
    lee.update_task("SYS-3", {"waits_on": "SYS-1"})
    tl = timeline.layout(lee.project_tasks("SYS"), [], TODAY, group_by_project=False)
    rows = [r["key"] for r in tl["rows"] if r["kind"] == "task"]
    assert rows == ["SYS-1", "SYS-3", "SYS-2"]
    assert [t["key"] for t in tl["undated"]] == ["SYS-4"]
    late = next(r for r in tl["rows"] if r.get("key") == "SYS-1")
    assert late["late"] and late["span"] == 3
    assert next(r for r in tl["rows"] if r.get("key") == "SYS-3")["at_risk"]


# --- Teams with people added in Docket ---------------------------------------------

def test_team_members_added_in_docket_can_edit_open_projects(store, world):
    admin = as_(store, "admin@school.org", "admin")
    sam = as_(store, "sam@school.org")
    with pytest.raises(NotFound):
        sam.create_task("SYS", "Not on Docket yet")  # not on the list, a team or a project: sees nothing
    admin.add_team_member(world["it"]["id"], "sam@school.org", lead=True)
    sam = as_(store, "sam@school.org")
    sam.create_task("SYS", "Now on the team")
    rows = {r["email"]: r for r in sam.team_members(sam.team(world["it"]["id"]))}
    assert rows["sam@school.org"]["lead"] and rows["lee@school.org"]["via_group"]
    # As a team lead, Sam can add and remove people; Kim (group member, not a lead) can't.
    sam.add_team_member(world["it"]["id"], "pat@school.org")
    with pytest.raises(Forbidden):
        as_(store, "kim@school.org").add_team_member(world["it"]["id"], "zed@school.org")
    with pytest.raises(Invalid):
        sam.add_team_member(world["it"]["id"], "rosa@northbuild.com")  # outsiders join projects, not teams
    with pytest.raises(Invalid):
        sam.remove_team_member(world["it"]["id"], "sam@school.org")  # the last lead stays
    sam.remove_team_member(world["it"]["id"], "pat@school.org")
    assert "pat@school.org" not in {r["email"] for r in sam.team_members(sam.team(world["it"]["id"]))}


def test_team_members_dont_open_private_projects(store, world):
    admin = as_(store, "admin@school.org", "admin")
    admin.add_team_member(world["it"]["id"], "sam@school.org")
    with pytest.raises(NotFound):
        as_(store, "sam@school.org").project("HR")


def test_guests_never_learn_team_members(store, world):
    admin = as_(store, "admin@school.org", "admin")
    admin.add_team_member(world["ops"]["id"], "sam@school.org")
    invite_rosa(store)
    rosa = as_(store, "rosa@northbuild.com")
    assert "sam@school.org" not in rosa.project_people(rosa.project("GYM"))
    with pytest.raises(NotFound):
        rosa.team(world["ops"]["id"])


# --- Tasks outside projects --------------------------------------------------------

def test_own_tasks_are_private_to_maker_and_assignee(store, world):
    kim = as_(store, "kim@school.org")
    t = kim.create_task("TASK", "Book dentist")
    assert t["key"] == "TASK-1" and t["project"]["own"]
    assert [x["key"] for x in kim.my_tasks("created")] == ["TASK-1"]
    for other in (as_(store, "lee@school.org"), as_(store, "admin@school.org", "admin")):
        with pytest.raises(NotFound):
            other.task("TASK-1")  # not even admins
        assert other.search("dentist")["tasks"] == []
    assert kim.search("dentist")["tasks"][0]["key"] == "TASK-1"


def test_own_task_given_to_someone_else(store, world):
    kim = as_(store, "kim@school.org")
    kim.create_task("TASK", "Order cables", assignee="ray@school.org")
    ray = as_(store, "ray@school.org")
    assert [t["key"] for t in ray.my_tasks()] == ["TASK-1"]
    assert ray.inbox()[0]["task_key"] == "TASK-1"
    ray.update_task("TASK-1", {"status": "doing"})
    ray.add_comment("TASK-1", "On it")
    with pytest.raises(Forbidden):
        ray.delete_task("TASK-1")  # only the maker can delete it
    # Kim gives it to Lee instead: Ray can't see it any more, and hears nothing more.
    kim.update_task("TASK-1", {"assignee": "lee@school.org"})
    with pytest.raises(NotFound):
        ray.task("TASK-1")
    assert ray.inbox() == []
    assert "ray@school.org" not in kim.task("TASK-1")["watchers"]


def test_own_tasks_rules(store, world):
    kim = as_(store, "kim@school.org")
    with pytest.raises(Invalid):
        kim.create_task("TASK", "x", assignee="rosa@northbuild.com")
    with pytest.raises(Forbidden):
        as_(store, "rosa@northbuild.com").create_task("TASK", "x")
    kim.create_task("TASK", "Mine")
    with pytest.raises(Invalid):
        kim.update_task("TASK-1", {"waits_on": "SYS-1"})
    kim.add_comment("TASK-1", "note to @lee")
    assert as_(store, "lee@school.org").inbox() == []  # mentions can't reach anyone else
    with pytest.raises(Invalid):
        as_(store, "lee@school.org").create_project(world["it"]["id"], "TASK", "Clash")


# --- Delete, archive, comments ------------------------------------------------------

def test_deleting_tasks(store, world):
    lee, kim = as_(store, "lee@school.org"), as_(store, "kim@school.org")
    kim.create_task("SYS", "Kim's")
    lee.create_task("SYS", "Lee's", assignee="kim@school.org")
    kim.update_task("SYS-1", {"waits_on": "SYS-2"})
    with pytest.raises(Forbidden):
        kim.delete_task("SYS-2")  # made by Lee, and Kim isn't a lead
    hooks = Recorder()
    as_(store, "lee@school.org", hooks=hooks).delete_task("SYS-2")  # Lee leads SYS
    assert [e for e, _ in hooks.events] == ["task_deleted"]
    assert kim.task("SYS-1")["waits_on"] == [] and kim.inbox() == []
    kim.delete_task("SYS-1")
    with pytest.raises(NotFound):
        kim.task("SYS-1")


def test_archived_projects_are_read_only_until_brought_back(store, world):
    lee, kim = as_(store, "lee@school.org"), as_(store, "kim@school.org")
    kim.create_task("SYS", "Before", assignee="kim@school.org")
    with pytest.raises(Forbidden):
        kim.archive_project("SYS", True)
    lee.archive_project("SYS", True)
    kim = as_(store, "kim@school.org")
    assert kim.task("SYS-1")  # still readable
    assert kim.my_tasks() == []
    for action in (lambda: kim.create_task("SYS", "x"), lambda: kim.update_task("SYS-1", {"status": "done"}),
                   lambda: kim.add_comment("SYS-1", "x")):
        with pytest.raises(Forbidden):
            action()
    lee = as_(store, "lee@school.org")
    lee.archive_project("SYS", False)
    as_(store, "kim@school.org").create_task("SYS", "After")


def test_comments_can_be_edited_and_deleted_by_their_author(store, world):
    lee, kim = as_(store, "lee@school.org"), as_(store, "kim@school.org")
    kim.create_task("SYS", "Task")
    kim.add_comment("SYS-1", "Frist")
    c = kim.comments(kim.task("SYS-1"))[0]
    with pytest.raises(Forbidden):
        lee.edit_comment("SYS-1", c["id"], "Hijack")
    kim.edit_comment("SYS-1", c["id"], "First")
    c = kim.comments(kim.task("SYS-1"))[0]
    assert c["body"] == "First" and c["edited"]
    with pytest.raises(Forbidden):
        as_(store, "ray@school.org").delete_comment("SYS-1", c["id"])
    lee.delete_comment("SYS-1", c["id"])  # leads can tidy up
    assert kim.comments(kim.task("SYS-1")) == []


# --- Labels, repeats, reminders -----------------------------------------------------

def test_labels(store, world):
    kim = as_(store, "kim@school.org")
    kim.create_task("SYS", "Task", label_list="Network, network, urgent ")
    assert kim.task("SYS-1")["labels"] == ["network", "urgent"]
    kim.update_task("SYS-1", {"labels": "wifi"})
    assert kim.project_labels("SYS") == ["wifi"]
    with pytest.raises(Invalid):
        kim.update_task("SYS-1", {"labels": "<script>"})


def test_finishing_a_repeating_task_makes_the_next(store, world):
    kim = as_(store, "kim@school.org")
    with pytest.raises(Invalid):
        kim.create_task("SYS", "No date", repeat="weekly")
    kim.create_task("SYS", "Check backups", assignee="kim@school.org", start="2026-12-07", due="2026-12-08",
                    repeat="weekly", label_list="backups")
    kim.add_check("SYS-1", "Look at the log")
    kim.toggle_check("SYS-1", 0)
    kim.update_task("SYS-1", {"status": "done"})
    nxt = kim.task("SYS-2")
    assert (nxt["start"], nxt["due"], nxt["status"], nxt["repeat"]) == ("2026-12-14", "2026-12-15", "todo", "weekly")
    assert nxt["checklist"] == [{"text": "Look at the log", "done": False}] and nxt["labels"] == ["backups"]
    # Re-opening and finishing again doesn't make a second copy.
    kim.update_task("SYS-1", {"status": "todo"})
    kim.update_task("SYS-1", {"status": "done"})
    assert len(kim.project_tasks("SYS")) == 2


def test_repeating_own_task_stays_with_its_maker(store, world):
    kim = as_(store, "kim@school.org")
    kim.create_task("TASK", "Water plants", assignee="ray@school.org", due="2026-12-08", repeat="weekly")
    as_(store, "ray@school.org").update_task("TASK-1", {"status": "done"})
    assert kim.task("TASK-2")["due"] == "2026-12-15"
    assert as_(store, "ray@school.org").task("TASK-2")


def test_reminders_go_out_once_a_day_for_open_tasks_due_tomorrow(store, world):
    from docket.docket import send_reminders
    kim = as_(store, "kim@school.org")
    kim.create_task("SYS", "Due tomorrow", assignee="kim@school.org", due="2026-12-08")
    kim.create_task("SYS", "Done already", assignee="kim@school.org", due="2026-12-08", status="done")
    kim.create_task("SYS", "Nobody", due="2026-12-08")
    kim.create_task("TASK", "Mine too", assignee="kim@school.org", due="2026-12-08")
    hooks = Recorder()
    assert send_reminders(store, hooks, TODAY) == 2
    assert send_reminders(store, hooks, TODAY) == 0  # second visit the same day
    assert {n["task_key"] for n in kim.inbox()} >= {"SYS-1", "TASK-1"}
    assert [e for e, _ in hooks.events] == ["reminder", "reminder"]
    store.set("meta", "reminders", {"last": "2026-12-06"})
    assert send_reminders(store, hooks, TODAY) == 0  # already reminded for that date


def test_people_page_shows_own_tasks_you_gave_out(store, world):
    admin = as_(store, "admin@school.org", "admin")
    as_(store, "kim@school.org").create_task("TASK", "Kim's secret")
    admin.create_task("TASK", "For Ray", assignee="ray@school.org")
    rows = {r["email"]: r for r in admin.workload()["people"]}
    assert [t["key"] for t in rows["ray@school.org"]["tasks"]] == ["TASK-2"]
    assert "kim@school.org" not in rows



# --- Docket's people list -----------------------------------------------------------

def test_staff_see_nothing_until_added(store, world):
    sam = as_(store, "sam@school.org")
    assert not sam.can_use()
    assert sam.projects() == [] and sam.teams() == [] and sam.my_tasks() == []
    for action in (lambda: sam.project("SYS"), lambda: sam.goals(), lambda: sam.team(world["it"]["id"])):
        with pytest.raises(NotFound):
            action()
    with pytest.raises(Forbidden):
        sam.create_task("TASK", "Sneaky own task")
    admin = as_(store, "admin@school.org", "admin")
    admin.add_person("sam@school.org")
    sam = as_(store, "sam@school.org")
    assert sam.can_use() and sam.project("SYS")["level"] == "comment"  # open project: view and comment
    sam.create_task("TASK", "Now I can")
    admin.remove_person("sam@school.org")
    assert not as_(store, "sam@school.org").can_use()


def test_teams_and_projects_also_let_people_in(store, world):
    admin = as_(store, "admin@school.org", "admin")
    admin.add_team_member(world["ops"]["id"], "pat@school.org")
    assert as_(store, "pat@school.org").can_use()
    as_(store, "lee@school.org").add_member("HR", "zed@school.org", "comment")
    zed = as_(store, "zed@school.org")
    assert zed.can_use() and [p["key"] for p in zed.projects()] == ["HR", "SYS"]


def test_people_on_the_list_can_be_assigned_in_open_projects(store, world):
    admin = as_(store, "admin@school.org", "admin")
    admin.add_person("sam@school.org")
    lee = as_(store, "lee@school.org")
    lee.create_task("SYS", "For Sam", assignee="sam@school.org")
    with pytest.raises(Invalid):
        lee.create_task("HR", "Private project", assignee="sam@school.org")  # private: only its own people


def test_only_admins_manage_the_list_and_see_who_is_waiting(store, world):
    as_(store, "sam@school.org").seen()  # signed in, but not added
    admin = as_(store, "admin@school.org", "admin")
    d = admin.directory()
    assert [r["email"] for r in d["waiting"]] == ["sam@school.org"]
    assert {"lee@school.org", "kim@school.org"} <= {r["email"] for r in d["members"]}  # via Google Groups too
    for who in ("lee@school.org", "sam@school.org"):
        with pytest.raises(Forbidden):
            as_(store, who).directory()
        with pytest.raises(Forbidden):
            as_(store, who).add_person("x@school.org")
    with pytest.raises(Invalid):
        admin.add_person("rosa@northbuild.com")  # outsiders are guests on projects instead


def test_guests_dont_learn_the_people_list(store, world):
    as_(store, "admin@school.org", "admin").add_person("sam@school.org")
    invite_rosa(store)
    rosa = as_(store, "rosa@northbuild.com")
    assert "sam@school.org" not in rosa.project_people(rosa.project("GYM"))


# --- Who a Google file made from a task is shared with --------------------------------

def test_files_are_shared_like_the_project(store, world):
    lee = as_(store, "lee@school.org")
    lee.create_task("SYS", "Plan")
    lee.add_member("SYS", "ann@school.org", "comment")
    # Open project: its team edits (writer), Ann comments (commenter); never the maker; not all staff.
    assert lee.file_sharing(lee.task("SYS-1")) == [("ann@school.org", "commenter"), ("kim@school.org", "writer")]
    lee.create_task("HR", "Shortlist")
    assert lee.file_sharing(lee.task("HR-1")) == []  # private: only the people added, not the team
    invite_rosa(store, can="comment")
    ray = as_(store, "ray@school.org")
    ray.create_task("GYM", "Floor")
    assert ("rosa@northbuild.com", "commenter") in ray.file_sharing(ray.task("GYM-1"))
    ray.update_project("GYM", "Gym renovation", "", "private", False)  # guests turned off
    assert ray.file_sharing(as_(store, "ray@school.org").task("GYM-1")) == []


def test_own_task_files_go_to_the_assignee_only(store, world):
    kim = as_(store, "kim@school.org")
    kim.create_task("TASK", "Mine", assignee="ray@school.org")
    assert kim.file_sharing(kim.task("TASK-1")) == [("ray@school.org", "writer")]


def test_only_editors_attach_and_only_makers_reshare(store, world):
    lee, kim = as_(store, "lee@school.org"), as_(store, "kim@school.org")
    lee.create_task("SYS", "Plan")
    lee.attach_made_file("SYS-1", "Google Doc", "SYS-1 Plan", "https://docs.google.com/document/d/f1/edit", "f1", 2)
    link = lee.task("SYS-1")["links"][0]
    assert link["made_by_docket"] and link["label"] == "DOC"
    assert lee.made_file("SYS-1", 0)["file_id"] == "f1"
    with pytest.raises(Forbidden):
        kim.made_file("SYS-1", 0)  # it's in Lee's Drive
    with pytest.raises(Forbidden):
        as_(store, "ray@school.org").attach_made_file("SYS-1", "Google Doc", "x", "https://docs.google.com/x", "f2", 0)
    with pytest.raises(Invalid):
        lee.attach_made_file("SYS-1", "Google Doc", "x", "javascript:alert(1)", "f3", 0)



# --- Email: only people who can still see the task -----------------------------------

def test_emails_only_go_to_people_who_can_still_see_the_task(store, world):
    hooks = Recorder()
    lee = as_(store, "lee@school.org", hooks=hooks)
    lee.create_task("HR", "Shortlist")
    lee.add_member("HR", "ann@school.org", "comment")
    as_(store, "ann@school.org").watch("HR-1", True)
    lee.remove_member("HR", "ann@school.org")  # Ann still watches, but can't see HR any more
    hooks.events.clear()
    lee.add_comment("HR-1", "Salary range is 60-70k")
    emailed = [d["to"] for e, d in hooks.events if e == "notified"]
    assert "ann@school.org" not in emailed
    assert as_(store, "ann@school.org").inbox() == []  # and her inbox hides it too


def test_notifications_carry_their_kind_and_the_comment(store, world):
    hooks = Recorder()
    lee = as_(store, "lee@school.org", hooks=hooks)
    lee.create_task("SYS", "Plan", assignee="kim@school.org")
    lee.add_comment("SYS-1", "Ask @kim about the budget")
    kinds = {(d["to"], d["kind"]) for e, d in hooks.events if e == "notified"}
    assert ("kim@school.org", "assigned") in kinds and ("kim@school.org", "mentioned") in kinds
    mention = next(d for e, d in hooks.events if e == "notified" and d["kind"] == "mentioned")
    assert mention["detail"] == "Ask @kim about the budget"
    hooks.events.clear()
    as_(store, "kim@school.org", hooks=hooks).update_task("SYS-1", {"status": "done"})
    assert ("lee@school.org", "done") in {(d["to"], d["kind"]) for e, d in hooks.events if e == "notified"}


def test_email_choices_are_your_own(store, world):
    kim = as_(store, "kim@school.org")
    kim.seen()
    kim.set_email_prefs({"assigned": "1", "off": ""})
    from docket.integrations import email_prefs
    prefs = email_prefs(as_(store, "kim@school.org").people()["kim@school.org"])
    assert prefs["assigned"] and not prefs["mentioned"] and not prefs["off"]
    assert email_prefs(None)["mentioned"] and not email_prefs(None)["comment"]  # defaults


# --- Several assignees -----------------------------------------------------------------

def test_a_task_can_have_several_assignees(store, world):
    hooks = Recorder()
    lee = as_(store, "lee@school.org", hooks=hooks)
    lee.create_task("SYS", "Move the servers", assignees=["kim@school.org", "lee@school.org"], due="2026-12-08")
    t = lee.task("SYS-1")
    assert t["assignees"] == ["kim@school.org", "lee@school.org"] and t["assignee"] == "kim@school.org"
    assert [x["key"] for x in as_(store, "kim@school.org").my_tasks()] == ["SYS-1"]
    assert [x["key"] for x in lee.my_tasks()] == ["SYS-1"]
    assert [d["to"] for e, d in hooks.events if e == "assigned"] == ["kim@school.org"]  # not yourself
    with pytest.raises(Invalid):
        lee.add_assignee("SYS-1", "rosa@northbuild.com")  # not on the project
    lee.remove_assignee("SYS-1", "kim@school.org")
    assert lee.task("SYS-1")["assignees"] == ["lee@school.org"] and lee.task("SYS-1")["assignee"] == "lee@school.org"
    assert as_(store, "kim@school.org").my_tasks() == []
    assert "took Kim off this" in [h["text"] for h in lee.history(lee.task("SYS-1"))]
    with pytest.raises(Invalid):
        lee.update_task("SYS-1", {"assignees": [f"p{i}@school.org" for i in range(11)]})


def test_tasks_saved_with_one_assignee_still_work(store, world):
    lee = as_(store, "lee@school.org")
    lee.create_task("SYS", "Old style", assignee="kim@school.org")
    t = store.find("tasks")[0]
    store.set("tasks", t["id"], {k: v for k, v in t.items() if k not in ("id", "assignees")})  # as saved before
    kim = as_(store, "kim@school.org")
    assert [x["key"] for x in kim.my_tasks()] == ["SYS-1"]
    kim.add_assignee("SYS-1", "lee@school.org")
    assert kim.task("SYS-1")["assignees"] == ["kim@school.org", "lee@school.org"]


def test_everyone_on_a_task_counts_and_gets_reminded(store, world):
    from docket.docket import send_reminders
    admin = as_(store, "admin@school.org", "admin")
    admin.create_task("SYS", "Shared", assignees=["kim@school.org", "lee@school.org"], due="2026-12-08")
    rows = {r["email"]: r for r in admin.workload()["people"]}
    assert rows["kim@school.org"]["open"] == 1 and rows["lee@school.org"]["open"] == 1
    hooks = Recorder()
    assert send_reminders(store, hooks, TODAY) == 2
    assert {d["to"] for e, d in hooks.events if e == "reminder"} == {"kim@school.org", "lee@school.org"}


def test_own_task_with_several_people(store, world):
    kim = as_(store, "kim@school.org")
    kim.create_task("TASK", "Plan the trip", assignees=["ray@school.org", "lee@school.org"])
    assert as_(store, "ray@school.org").task("TASK-1") and as_(store, "lee@school.org").task("TASK-1")
    kim.remove_assignee("TASK-1", "ray@school.org")
    with pytest.raises(NotFound):
        as_(store, "ray@school.org").task("TASK-1")
    assert "ray@school.org" not in kim.task("TASK-1")["watchers"]


# --- Subtasks --------------------------------------------------------------------------

def test_subtasks_are_tasks_in_the_same_project(store, world):
    lee = as_(store, "lee@school.org")
    lee.create_task("SYS", "Move the servers")
    sub = lee.create_task(None, "Label the cables", assignee="kim@school.org", due="2026-12-10", parent="SYS-1")
    assert sub["key"] == "SYS-2" and sub["parent_id"] == lee.task("SYS-1")["id"]
    kim = as_(store, "kim@school.org")
    assert [t["key"] for t in kim.my_tasks()] == ["SYS-2"]
    assert [t["key"] for t in kim.subtasks(kim.task("SYS-1"))] == ["SYS-2"]
    assert kim.parent(kim.task("SYS-2"))["key"] == "SYS-1"
    with pytest.raises(Invalid):
        lee.create_task(None, "Too deep", parent="SYS-2")  # one level only
    with pytest.raises(Forbidden):
        as_(store, "ray@school.org").create_task(None, "Not my project", parent="SYS-1")  # ray can only comment


def test_deleting_a_task_deletes_its_subtasks(store, world):
    lee = as_(store, "lee@school.org")
    lee.create_task("SYS", "Main")
    lee.create_task(None, "Sub", parent="SYS-1", assignee="kim@school.org")
    lee.delete_task("SYS-1")
    for key in ("SYS-1", "SYS-2"):
        with pytest.raises(NotFound):
            lee.task(key)
    assert as_(store, "kim@school.org").my_tasks() == []


def test_subtasks_dont_reveal_what_people_cant_see(store, world):
    kim = as_(store, "kim@school.org")
    kim.create_task("TASK", "Kim's private plan")
    kim.create_task(None, "Ray's bit", assignee="ray@school.org", parent="TASK-1")
    ray = as_(store, "ray@school.org")
    sub = ray.task("TASK-2")
    assert ray.parent(sub) is None  # Ray sees his subtask, not Kim's main task
    with pytest.raises(NotFound):
        ray.task("TASK-1")
    lee = as_(store, "lee@school.org")
    lee.create_task("HR", "Private main")
    lee.create_task(None, "Private sub", parent="HR-1")
    invite_rosa(store)
    rosa = as_(store, "rosa@northbuild.com")
    for key in ("HR-1", "HR-2"):
        with pytest.raises(NotFound):
            rosa.task(key)
    with pytest.raises(NotFound):
        rosa.create_task(None, "Sneaky", parent="HR-1")


# --- The guests sign-in group ------------------------------------------------------------
