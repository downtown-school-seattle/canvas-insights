"""Tasks from meeting notes (docket/notes.py): which lines count, who they're for
and when, and that the API makes them only for people who can change the project."""

from datetime import date

from docket.notes import read
from docket.tests.test_api import as_, store, world  # noqa: F401  (fixtures)

PEOPLE = [("maya.chen@school.org", "Maya Chen"), ("luis.ortega@school.org", "Luis Ortega"),
          ("sam.okafor@school.org", "Sam Okafor"), ("sam.lee@school.org", "Sam Lee")]
THURSDAY = date(2026, 12, 24)
NOTES = """Faculty meeting, Dec 17
Attendees: Maya, Luis, Sam
We talked about the spring schedule. Maya: the gym is booked on Fridays.
Maya will send the revised bell schedule by Friday.
- [ ] Book the auditorium for the spring concert (Luis) by 1/15
- [x] Order chairs
Action: update the family handbook due Jan 30
@luis check the projector in 204 by tomorrow
Decisions:
- Keep advisory on Wednesdays
## Next steps
- Sam to email the parent volunteers
- Draft the field trip permission form by end of week
* Luis - renew the bus contract before 2027-02-01
Notes:
Random discussion line here.
"""


def test_action_items_are_found_with_who_and_when():
    got = [(i["title"], i["assignee"], i["due"]) for i in read(NOTES, PEOPLE, THURSDAY)]
    assert got == [
        ("Send the revised bell schedule", "maya.chen@school.org", "2026-12-25"),
        ("Book the auditorium for the spring concert", "luis.ortega@school.org", "2027-01-15"),  # next January
        ("Update the family handbook", None, "2027-01-30"),
        ("Check the projector in 204", "luis.ortega@school.org", "2026-12-25"),
        ("Sam to email the parent volunteers", None, None),  # two Sams: nobody, and the name stays in the title
        ("Draft the field trip permission form", None, "2026-12-25"),
        ("Renew the bus contract", "luis.ortega@school.org", "2027-02-01"),
    ]


def test_discussion_done_items_and_other_sections_are_left_out():
    titles = " ".join(i["title"] for i in read(NOTES, PEOPLE, THURSDAY))
    for left_out in ("gym", "Order chairs", "advisory", "Random", "Attendees"):
        assert left_out not in titles
    assert read("", PEOPLE, THURSDAY) == [] and read("Just a chat.\nNothing to do.", PEOPLE, THURSDAY) == []


def test_dates_people_write():
    def due(words):
        found = read(f"- [ ] Thing by {words}", PEOPLE, THURSDAY)
        return found[0]["due"] if found else "missing"
    assert due("today") == "2026-12-24" and due("Monday") == "2026-12-28" and due("Thursday") == "2026-12-31"
    assert due("next week") == "2026-12-28" and due("12/30") == "2026-12-30" and due("Jan 4, 2027") == "2027-01-04"
    assert due("4 January") == "2027-01-04" and due("1/4/27") == "2027-01-04" and due("13/45") is None


def test_the_api_reads_notes_and_makes_tasks_for_editors_only(as_, world):
    lee = as_("lee@school.org")
    r = lee.post("/api/projects/SYS/notes/read", {"notes": "- [ ] @kim renew the cert by 2026-12-30\n- [ ] Order cables"})
    assert r.status_code == 200, r.json
    items = r.json["items"]
    assert [(i["title"], i["assignee"], i["due"]) for i in items] == [
        ("Renew the cert", "kim@school.org", "2026-12-30"), ("Order cables", None, None)]
    r = lee.post("/api/projects/SYS/notes", {"items": items})
    assert r.status_code == 201 and len(r.json["made"]) == 2
    t = lee.get("/api/tasks/" + r.json["made"][0]).json["task"]
    assert t["assignees"] == ["kim@school.org"] and t["labels"] == ["meeting"] and t["due"] == "2026-12-30"
    # Kim hears once, not once a task.
    assert sum(1 for n in as_("kim@school.org").get("/api/inbox").json["items"] if n["kind"] == "assigned") >= 1
    # All or nothing: one bad line makes none.
    before = len(lee.get("/api/projects/SYS").json["tasks"])
    bad = [{"title": "Fine"}, {"title": "Someone outside", "assignee": "pat@gmail.com"}]
    assert lee.post("/api/projects/SYS/notes", {"items": bad}).status_code == 400
    assert len(lee.get("/api/projects/SYS").json["tasks"]) == before
    # Someone who can't change the project can neither read notes into it nor make tasks.
    ray = as_("ray@school.org")
    assert ray.post("/api/projects/SYS/notes/read", {"notes": "- [ ] x"}).status_code in (403, 404)
    assert ray.post("/api/projects/SYS/notes", {"items": [{"title": "x"}]}).status_code in (403, 404)
    assert ray.post("/api/projects/GYM/notes", {"items": [{"title": "Fix the hoop"}]}).status_code == 201


def test_meeting_tasks_go_into_the_chosen_section(as_, world):
    lee = as_("lee@school.org")
    lee.post("/api/projects/SYS/sections", {"name": "From meetings"})
    read = lee.post("/api/projects/SYS/notes/read", {"notes": "- [ ] Order cables"}).json
    [section] = read["sections"]
    made = lee.post("/api/projects/SYS/notes", {"section": section["id"], "items": read["items"]}).json["made"]
    assert lee.get("/api/tasks/" + made[0]).json["task"]["section_id"] == section["id"]
    assert lee.post("/api/projects/SYS/notes", {"section": "nope", "items": read["items"]}).status_code == 400
