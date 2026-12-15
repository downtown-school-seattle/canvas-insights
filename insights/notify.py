"""Who hears about what, and when.

Every Canvas message Insights sends goes through here, so a school can
hold back messages to students until it rolls Insights out to them, and so
teachers get one message per request rather than one per class.

- Messages to students are off until an admin turns on "Send messages and
  calendar invites to students" (Settings > Insights admins). Students
  still see everything on their own pages.
- The first time a teacher is asked to do something (approve an absence,
  fill in a recovery plan, give input, write a letter...), they hear right
  away by default. A school can instead leave it to the daily summary
  email, which the nightly job sends (see jobs.py). That only applies when
  the summary is actually being sent; otherwise first messages go out
  right away, so nobody is left uninformed.
- Updates, cancellations and a coordinator's Remind button always go right
  away: someone chose to send them.
"""

from __future__ import annotations

from flask import current_app

from .canvas import CanvasClient, CanvasError
from .settings_store import school as school_settings


def students_on() -> bool:
    return bool(school_settings().student_messages)


def digest_running() -> bool:
    s = current_app.config["SETTINGS"]
    return bool(school_settings().teacher_reminders and (s.reminder_sender or s.calendar_organizer))


def first_right_away() -> bool:
    return school_settings().first_notice != "digest" or not digest_running()


def send(client: CanvasClient, recipients, subject: str, body: str, course_id: int | None = None,
         bulk: bool = False) -> bool:
    """A Canvas inbox message from the signed-in person. Best effort: what
    it's about is saved and visible in Insights even if this fails. With
    bulk=True, each recipient gets their own copy, in one call."""
    recipients = [str(r) for r in recipients if r]
    if not recipients:
        return False
    data = {"recipients[]": recipients, "subject": subject[:255], "body": body, "force_new": "true",
            "group_conversation": "false"}
    if bulk and len(recipients) > 1:
        data.update({"group_conversation": "true", "bulk_message": "true"})
    if course_id:
        data["context_code"] = f"course_{course_id}"
    try:
        client.post("/conversations", data)
        return True
    except CanvasError as e:
        current_app.logger.warning("couldn't send Canvas message: %s", e)
        return False


def to_student(client: CanvasClient, student_id, subject: str, body: str, course_id: int | None = None) -> bool:
    if not students_on():
        return False
    return send(client, [student_id], subject, body, course_id)


def join(names: list[str]) -> str:
    names = [n for n in names if n]
    if len(names) <= 1:
        return "".join(names)
    return ", ".join(names[:-1]) + " and " + names[-1]


def to_teachers(client: CanvasClient, courses: list[dict], subject, body, first: bool = False, who: bool = False):
    """One message per teacher, naming all of their classes involved.

    `courses` are dicts with "id", "name" and "teacher_ids"; `subject` and
    `body` are functions of the joined class names ("Algebra 1 and
    Chemistry"). With first=True, it's a first ask, which a school may
    leave to the daily summary. Returns how many teachers were messaged
    (with who=True, their ids)."""
    if first and not first_right_away():
        return [] if who else 0
    by_teacher: dict[int, list[dict]] = {}
    for c in courses:
        for t in c.get("teacher_ids") or []:
            if t and c not in by_teacher.setdefault(int(t), []):
                by_teacher[int(t)].append(c)
    sent = []
    for tid, cs in by_teacher.items():
        names = join([c.get("name", "") for c in cs])
        cid = cs[0].get("id")
        if send(client, [tid], subject(names), body(names), int(cid) if str(cid or "").isdigit() else None):
            sent.append(tid)
    return sent if who else len(sent)
