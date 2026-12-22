"""Who hears about what, and when.

Every message Insights sends goes through here, so a school can hold back
messages to students until it rolls Insights out to them, and so teachers
get one message per request rather than one per class.

- Teachers, advisors and counselors hear by email when the notices job is
  set up (see mail.py) and Insights knows their address (anyone who has
  opened Insights). Otherwise, and always for students, it's a Canvas
  message from the person who did something.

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
- Once an admin connects Slack (slack.py), staff can also get notices as
  Slack messages, or get them in Slack instead of email.
"""

from __future__ import annotations

from flask import current_app, session

from .canvas import CanvasClient, CanvasError
from .settings_store import school as school_settings
from . import mail
from .mail import OUTBOX
from .store import StoreError


def students_on() -> bool:
    return bool(school_settings().student_messages)


def digest_running() -> bool:
    s = current_app.config["SETTINGS"]
    return bool(school_settings().teacher_reminders and (s.reminder_sender or s.calendar_organizer))


def first_right_away() -> bool:
    return school_settings().first_notice != "digest" or not digest_running()


INBOX = "inbox"          # what each person was told, for the bell in the menu bar


def log(people, subject: str, body: str, slack: bool = True) -> None:
    """Keep a copy of a notice for each person's notifications panel (best
    effort), and send it in Slack to those who chose Slack and email."""
    import re

    from .mail import now_iso

    try:
        store = current_app.extensions["request_store"]
        me = (session.get("user") or {}).get("name", "") if session else ""
        link = (re.search(r"https?://\S+", body or "") or [None])[0]
        for p in {int(x) for x in people if str(x or "").isdigit()}:
            store.create(INBOX, {"to_id": p, "subject": (subject or "")[:200], "body": " ".join((body or "").split())[:400],
                                 "link": (link or "").rstrip(").,")[:500], "from": me, "at": now_iso(), "read": False})
    except (StoreError, RuntimeError, KeyError) as e:
        current_app.logger.info("couldn't keep a copy for the notifications panel: %s", e)
    if slack:
        from . import slack as slack_

        slack_.also(people, subject, body)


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
        log(recipients, subject, body)
        return True
    except CanvasError as e:
        if course_id and e.status in (400, 401, 403):
            # Canvas refuses a course context the sender isn't in (a coordinator
            # writing about a class they don't teach): send it without one.
            data.pop("context_code", None)
            try:
                client.post("/conversations", data)
                log(recipients, subject, body)
                return True
            except CanvasError as e2:
                e = e2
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


def _link() -> str:
    from . import share

    try:
        return share.link_to("/home") or current_app.config["SETTINGS"].canvas_base_url
    except Exception:  # noqa: BLE001 - a link is a nicety
        return current_app.config["SETTINGS"].canvas_base_url


def _queue_emails(msgs: list[tuple[int, str, str]]) -> set[int]:
    """Email what can be emailed: (person id, subject, body) each. Returns
    the ids that will get an email; the rest need a Canvas message."""
    notices = current_app.extensions.get("notices")
    if not msgs or not notices or not notices.enabled:
        return set()
    store = current_app.extensions["request_store"]
    if mail.gmail_failing(store):  # the jobs can't send right now: Canvas messages until they can
        return set()
    me = session.get("user") or {}
    reply_to = me.get("email", "") if me else ""
    footer = (f"\n\nOpen {school_settings().menu_label}: {_link()}\n\n"
              + (f"Replies go to {me.get('name') or reply_to}." if reply_to else "Please don't reply to this email."))
    queued: dict[int, str] = {}
    try:
        for pid, subject, body in msgs:
            person = store.get("people", str(pid)) or {}
            if not person.get("email") or person.get("student") or pid in queued:
                continue
            queued[pid] = store.create(OUTBOX, {"to": person["email"], "to_id": pid, "subject": subject[:200],
                                                 "body": body + footer, "reply_to": reply_to,
                                                 "created_at": mail.now_iso(), "tries": 0})
    except StoreError as e:
        current_app.logger.warning("couldn't queue emails: %s", e)
    if queued and not notices.start():
        for doc_id in queued.values():
            try:
                store.delete(OUTBOX, doc_id)
            except StoreError:
                pass
        return set()
    for pid, subject, body in msgs:
        if pid in queued:
            log([pid], subject, body)
    return set(queued)


def deliver(client: CanvasClient, msgs: list[tuple[int, str, str, int | None]]) -> list[int]:
    """Tell staff: (person id, subject, body, course id) each. By email where
    possible, otherwise a Canvas message. Returns who was told."""
    msgs = [(int(p), sub, body, cid) for p, sub, body, cid in msgs if str(p or "").isdigit()]
    # People who chose Slack instead of email hear there first; anyone Slack can't reach falls back as usual.
    from . import slack

    slacked: set[int] = set()
    if slack.on():
        slacked = slack.send_many([(p, sub, body) for p, sub, body, _ in msgs if slack.choice(p) == "slack"])
        for p, sub, body, _ in msgs:
            if p in slacked:
                log([p], sub, body, slack=False)
    msgs = [m for m in msgs if m[0] not in slacked]
    emailed = _queue_emails([(p, sub, body) for p, sub, body, _ in msgs])
    told = [*slacked, *(p for p, *_ in msgs if p in emailed)]
    # The same words to several people is one Canvas call (each still gets their own copy).
    same: dict[tuple, list[int]] = {}
    for p, sub, body, cid in msgs:
        if p not in emailed and p not in same.setdefault((sub, body, cid), []):
            same[(sub, body, cid)].append(p)
    for (sub, body, cid), people in same.items():
        if people and send(client, people, sub, body, cid):
            told += people
    return told


def to_staff(client: CanvasClient, ids, subject: str, body: str, course_id: int | None = None) -> bool:
    """One message to some teachers or advisors (see deliver)."""
    return bool(deliver(client, [(i, subject, body, course_id) for i in ids if i]))


def to_teachers(client: CanvasClient, courses: list[dict], subject, body, first: bool = False, who: bool = False):
    """One message per teacher (by email where possible), naming all of
    their classes involved.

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
    msgs = []
    for tid, cs in by_teacher.items():
        names = join([c.get("name", "") for c in cs])
        cid = cs[0].get("id")
        msgs.append((tid, subject(names), body(names), int(cid) if str(cid or "").isdigit() else None))
    sent = deliver(client, msgs)
    return sent if who else len(sent)
