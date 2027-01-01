"""The nightly job: reminders, clean-up and a copy for dashboards.

Run once a day as a Cloud Run job from the same image (see docs/SETUP.md):

    python -m insights.jobs

It does three things, each skipped if it isn't set up, and each failing on
its own without stopping the others (the job exits non-zero if any failed,
so Cloud Run and the alert in SETUP.md notice):

1. **The daily summary.** One email to each teacher or advisor with
   anything waiting on them across Insights: absences to approve, tests
   that need a time, work recovery parts, input on academic support plans,
   letter requests and 4-year plans to approve. Sent when something is new
   or due within two days, plus a roundup on Mondays; each person can
   choose weekly or none on their Home page. Never to students. Sent from a
   Workspace account through the Gmail API, with the same domain-wide
   delegation as calendar invites (one more scope).
2. **Clean-up.** Absences and bookings older than the "how long requests
   are kept" setting are deleted. 0 (the default) keeps everything.
3. **Dashboards.** If BIGQUERY_DATASET is set, the requests are copied into
   three BigQuery tables, replaced each night, so dashboards built on the
   old forms keep working. Students' email addresses aren't copied.
4. **Course evaluations.** If EVALS_BIGQUERY_TABLE is set, new responses
   are appended to that table in the school's columns (new questions get
   new columns), and one row per answer goes to `course_eval_answers` in
   BIGQUERY_DATASET. Older results already in that table are summarized
   (counts only, no names or comments) so teachers' results can show their
   earlier terms.
5. **AI use disclosure reminders.** Students Insights saw submit without
   a disclosure before today get one email, if the school allows messages
   to students and the teacher left automatic reminders on (disclosures.py).
"""

from __future__ import annotations

import json
import logging
import sys
import time
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from . import mail, settings_store
from .google import GoogleAuth, GoogleError
from .store import StoreError

log = logging.getLogger("insights.jobs")

ABSENCES, BOOKINGS, PEOPLE = "absences", "bookings", "people"
GMAIL_SCOPE = mail.GMAIL_SCOPE
BIGQUERY = "https://bigquery.googleapis.com/bigquery/v2"
BIGQUERY_UPLOAD = "https://bigquery.googleapis.com/upload/bigquery/v2"


def _today(school) -> date:
    return datetime.now(ZoneInfo(school.timezone)).date()


def _day(value: str) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


# --- 1. Reminders --------------------------------------------------------------------


# What each person has waiting, as one list of items:
#   {"key": stable id, "area": section, "line": text, "due": date | None}
SECTIONS = [("absences", "Planned absences to approve"), ("bookings", "Accommodated tests that need a time"),
            ("recovery", "Work recovery plans to fill in"), ("eap", "Input asked for on academic support plans"),
            ("letters", "Letter requests to accept or decline"), ("plans", "4-year plans to approve"),
            ("changes", "Schedule changes"), ("attendance", "Class attendance: lines reached this week"),
            ("meetings", "Asked by the support meeting"), ("runbook", "School-year runbook: coming due")]
DIGEST = "digest_state"   # per person: which items they've been told about, and when
PREFS = "people_prefs"    # per person: {"digest": "daily" | "weekly" | "off"}
SOON_DAYS = 2             # something due this soon sends a summary even if it isn't new


def waiting_by_teacher(store, today: date) -> dict[int, list[dict]]:
    """Everything each teacher or advisor still has to do, ignoring anything
    already over. Only staff are listed: nothing here goes to students."""
    out: dict[int, list[dict]] = {}

    def add(tid, item):
        if tid:
            out.setdefault(int(tid), []).append(item)

    for a in store.all(ABSENCES):
        end = _day(a.get("end"))
        if a.get("status") == "cancelled" or (end and end < today):
            continue
        for cid, c in (a.get("courses") or {}).items():
            if c.get("status") != "pending":
                continue
            for tid in c.get("teacher_ids") or []:
                add(tid, {"key": f"absence:{a['id']}:{cid}", "area": "absences", "due": _day(a.get("start")),
                          "line": f"{a.get('student_name', '')}, {c.get('name', '')}: {_when(a.get('start', ''), a.get('end', ''))}"})
    from .watch import describe

    for collection, area, label in ((ABSENCES, "absences", "approved"), ("recovery_plans", "recovery", "filled in")):
        for a in store.all(collection):
            if a.get("status") in ("cancelled", "closed"):
                continue
            for cid, c in (a.get("courses") or {}).items():
                ch = c.get("canvas_changes")
                if not ch:
                    continue
                for tid in c.get("teacher_ids") or []:
                    add(tid, {"key": f"changed:{a['id']}:{cid}:{ch.get('at', '')}", "area": area, "due": today,
                              "line": f"Canvas changed since you {label} it: {a.get('student_name', '')}, "
                                      f"{c.get('name', '')} ({describe(ch)})"})
    for b in store.all(BOOKINGS):
        day = _day(b.get("date"))
        if b.get("status") != "needs_time" or (day and day < today):
            continue
        what = (b.get("assessment") or {}).get("name", "")
        for tid in b.get("teacher_ids") or []:
            add(tid, {"key": f"booking:{b['id']}", "area": "bookings", "due": day,
                      "line": f"{b.get('student_name', '')}, {b.get('course_name', '')}" + (f" ({what})" if what else "")
                              + f": {_when(b.get('date', ''), b.get('date', ''))}"})
    for p in store.all("recovery_plans"):
        if p.get("status") == "closed":
            continue
        for cid, c in (p.get("courses") or {}).items():
            if c.get("status") != "waiting":
                continue
            for tid in c.get("teacher_ids") or []:
                add(tid, {"key": f"recovery:{p['id']}:{cid}", "area": "recovery", "due": _day(p.get("respond_by")),
                          "line": f"{p.get('student_name', '')}, {c.get('name', '')}"
                                  + (f": by {_when(p['respond_by'], p['respond_by'])}" if p.get("respond_by") else "")})
    for e in store.all("eap_cases"):
        if e.get("status") == "closed":
            continue
        for cid, c in (e.get("input") or {}).items():
            if c.get("text"):
                continue
            for tid in c.get("teacher_ids") or []:
                add(tid, {"key": f"eap:{e['id']}:{cid}", "area": "eap", "due": None,
                          "line": f"{e.get('student_name', '')}, {c.get('name', '')}"})
    due = _day((store.get("counsel_meta", "config") or {}).get("rec_due"))
    try:
        letters_on = "letters" in settings_store.school().counseling_parts and settings_store.feature_on("counseling")
    except RuntimeError:  # outside the app (a script or a test): count letters
        letters_on = True
    for s in store.all("counsel_students") if letters_on else []:
        for r in s.get("recs") or []:
            if r.get("status") == "requested":
                add(r.get("teacher_id"), {"key": f"letter:{s['id']}:{r.get('id')}", "area": "letters", "due": due,
                                          "line": s.get("name", "") + (f" ({r['course']})" if r.get("course") else "")})
    # Schedule changes: each part waiting on a teacher or advisor, and the
    # ones every approval is in on, for whoever processes them.
    try:
        registrars = settings_store.editor_ids("change_processors")
    except RuntimeError:  # outside the app
        registrars = []
    for ch in store.all("schedule_changes"):
        if ch.get("status") not in ("waiting", "ready"):
            continue
        what = ", ".join([f"drop {d.get('name', '')}" for d in ch.get("drops") or []] + [f"add {a.get('name', '')}" for a in ch.get("adds") or []])
        if ch.get("status") == "ready":
            for rid in registrars:
                add(rid, {"key": f"change:{ch['id']}:ready", "area": "changes", "due": None,
                          "line": f"Make in Blackbaud: {ch.get('student_name', '')}, {what}"})
            continue
        for key, p in (ch.get("approvals") or {}).items():
            if p.get("status") != "waiting":
                continue
            for tid in p.get("ids") or []:
                add(tid, {"key": f"change:{ch['id']}:{key}", "area": "changes", "due": None,
                          "line": f"{ch.get('student_name', '')}: {what}"})
    from .class_attendance import summary_lines

    for tid, items in summary_lines(store, datetime.now(timezone.utc)).items():
        for item in items:
            add(tid, item)
    for a in store.query("support_asks", "status", "==", "open"):
        add(a.get("to_id"), {"key": f"ask:{a['id']}", "area": "meetings", "due": _day(a.get("due") or ""),
                             "line": f"{a.get('student_name', '')}: {a.get('text', '')[:140]}"})
    from .runbook import summary_items

    try:  # needs the school's settings (the year's first month), so the app
        for owner, item in summary_items(store, today):
            add(owner, item)
    except RuntimeError:
        pass
    advisors = (store.get("planner_meta", "advisees") or {}).get("map") or {}
    for s in store.all("planner_students"):
        adv = advisors.get(str(s.get("student_id") or s["id"])) or []
        for label, plan in (s.get("plans") or {}).items():
            if plan.get("status") == "submitted":
                for a in [adv] if isinstance(adv, dict) else adv:
                    add(a.get("id"), {"key": f"plan:{s['id']}:{label}", "area": "plans", "due": None,
                                      "line": f"{s.get('name', '')}, {label}"})
    return out


def _when(start: str, end: str) -> str:
    a, b = _day(start), _day(end)
    if not a:
        return ""
    fmt = lambda d: d.strftime("%a %b ") + str(d.day)  # noqa: E731
    return fmt(a) if not b or a == b else f"{fmt(a)} to {fmt(b)}"


def should_send(items: list[dict], seen: dict, today: date, pref: str) -> bool:
    """Weekly: Mondays only. Daily: when something is new or due within two
    days, and a full roundup on Mondays. Never about nothing."""
    if not items or pref == "off":
        return False
    if today.weekday() == 0:
        return True
    if pref == "weekly":
        return False
    soon = today + timedelta(days=SOON_DAYS)
    return any(i["key"] not in seen or (i["due"] and today <= i["due"] <= soon) for i in items)


def reminder_text(name: str, items: list[dict], seen: dict, today: date, menu: str, canvas_url: str) -> tuple[str, str]:
    n = len(items)
    subject = f"{n} thing{'s' if n != 1 else ''} waiting for you in {menu}"
    lines = [f"Hi {name.split(' ')[0] if name else 'there'},", ""]
    soon = today + timedelta(days=SOON_DAYS)
    for area, title in SECTIONS:
        mine = sorted((i for i in items if i["area"] == area), key=lambda i: (i["due"] or date.max, i["line"]))
        if not mine:
            continue
        lines.append(title + ":")
        for i in mine:
            tags = []
            if i["key"] not in seen:
                tags.append("new")
            if i["due"] and i["due"] < today:
                tags.append("overdue")
            elif i["due"] and i["due"] <= soon:
                tags.append("soon")
            lines.append(f"- {i['line']}" + (f" [{', '.join(tags)}]" if tags else ""))
        lines.append("")
    lines += [f"Open {menu} from the left-hand menu in Canvas: {canvas_url}", "",
              "You get this on weekdays when something is new or due soon, and a roundup on Mondays. "
              f"To get it weekly or not at all, use the setting at the bottom of {menu}'s Home page."]
    return subject, "\n".join(lines)


def queue_ai_reminders(app) -> int:
    """AI use disclosures: queue the morning emails to students Insights saw
    submit without one (disclosures.morning_reminders), for "waiting emails"
    to send. Each student is reminded once per assignment."""
    from . import disclosures

    store = app.extensions["request_store"]
    if not store.all(disclosures.PENDING):
        return 0
    queued = 0
    for m in disclosures.morning_reminders(store, app.config["SETTINGS"]):
        store.create(mail.OUTBOX, {"to": m["to"], "to_id": m["to_id"], "subject": m["subject"], "body": m["body"],
                                   "reply_to": "", "created_at": mail.now_iso(), "tries": 0})
        store.update(disclosures.PENDING, m["key"], lambda d: {**d, "reminded_at": mail.now_iso(), "reminded_by": "automatic"})
        queued += 1
    log.info("AI disclosure reminders: queued %s", queued)
    return queued


def send_reminders(app, http, auth) -> int:
    s = app.config["SETTINGS"]
    school = settings_store.school()
    sender = s.reminder_sender or s.calendar_organizer
    if not school.teacher_reminders:
        log.info("reminders: turned off in settings")
        return 0
    if not sender:
        log.info("reminders: no REMINDER_SENDER or CALENDAR_ORGANIZER; skipped")
        return 0
    store = app.extensions["request_store"]
    today = _today(school)
    todo = waiting_by_teacher(store, today)
    sent, failed, error = 0, 0, ""
    for tid, items in todo.items():
        state = store.get(DIGEST, str(tid)) or {}
        seen = state.get("seen") or {}
        pref = (store.get(PREFS, str(tid)) or {}).get("digest") or "daily"
        if should_send(items, seen, today, pref):
            person = store.get(PEOPLE, str(tid)) or {}
            if not person.get("email"):
                log.warning("reminders: no email for %s (they haven't opened Insights yet)", tid)
                continue
            if person.get("student"):
                continue  # never to students
            subject, body = reminder_text(person.get("name", ""), items, seen, today, school.menu_label, s.canvas_base_url)
            try:
                mail.gmail_send(http, auth, sender, person["email"], subject, body)
            except Exception as e:  # noqa: BLE001 - try everyone; they'll hear tomorrow instead
                failed, error = failed + 1, str(e)
                log.warning("reminders: couldn't email %s: %s", tid, e)
                continue  # not marked as seen, so it's new again tomorrow
            sent += 1
            state["sent"] = str(today)
        elif pref != "daily":
            continue  # a weekly or no summary: tell them about it as new when they next get one
        # Remember what they've now heard about (or saw nothing new about).
        state["seen"] = {i["key"]: seen.get(i["key"], str(today)) for i in items}
        store.put(DIGEST, str(tid), state)
    log.info("reminders: sent %s", sent)
    if sent or failed:
        mail.record_gmail(store, ok=bool(sent), error=error)
    if failed:
        raise GoogleError(f"couldn't send {failed} summary email(s) from {sender}: {error[:200]}")
    return sent


class _Taken(Exception):
    pass


CLAIM_SECONDS = 600  # an email another run picked up this recently is left to it
MAX_TRIES = 3


def send_notices(app, http, auth) -> int:
    """Send the emails the web app queued (see mail.py). Each is claimed
    first, so two runs started close together don't both send it."""
    s = app.config["SETTINGS"]
    sender = s.reminder_sender or s.calendar_organizer
    store = app.extensions["request_store"]
    waiting = store.all(mail.OUTBOX)
    if not waiting:
        return 0
    if not sender:
        log.warning("notices: %s emails waiting but no REMINDER_SENDER or CALENDAR_ORGANIZER", len(waiting))
        return 0
    sent, failed, last_error = 0, 0, ""
    for doc in sorted(waiting, key=lambda d: d.get("created_at", "")):
        now = time.time()

        def claim(d):
            if now - float(d.get("claimed", 0) or 0) < CLAIM_SECONDS:
                raise _Taken()
            d["claimed"] = now
            d["tries"] = int(d.get("tries", 0) or 0) + 1

        try:
            doc = store.update(mail.OUTBOX, doc["id"], claim)
        except (_Taken, StoreError):
            continue
        try:
            mail.gmail_send(http, auth, sender, doc["to"], doc["subject"], doc["body"], doc.get("reply_to", ""))
        except Exception as e:  # noqa: BLE001 - try the rest, and this one again next run
            failed += 1
            last_error = str(e)
            if doc["tries"] >= MAX_TRIES:
                log.error("notices: gave up emailing %s (%s): %s", doc.get("to_id"), doc["subject"], e)
                store.delete(mail.OUTBOX, doc["id"])
            else:
                log.warning("notices: couldn't email %s, will retry: %s", doc.get("to_id"), e)
                store.update(mail.OUTBOX, doc["id"], lambda d: d.update(claimed=0))
            continue
        store.delete(mail.OUTBOX, doc["id"])
        sent += 1
    log.info("notices: sent %s", sent)
    if sent or failed:
        mail.record_gmail(store, ok=bool(sent), error=last_error)
    if sent:
        try:  # for Settings > Setup check
            store.put("app_meta", "notices", {"at": mail.now_iso()})
        except StoreError as e:
            log.warning("couldn't record the notices run: %s", e)
    if failed and not sent:
        raise GoogleError(f"couldn't send {failed} email(s)")
    return sent


def purge(app) -> int:
    school = settings_store.school()
    keep = int(school.requests_keep_days or 0)
    if keep <= 0:
        log.info("clean-up: requests are kept (no limit set)")
        return 0
    cutoff = _today(school) - timedelta(days=keep)
    store = app.extensions["request_store"]
    gone = 0
    for a in store.all(ABSENCES):
        end = _day(a.get("end"))
        if end and end < cutoff:
            store.delete(ABSENCES, a["id"])
            gone += 1
    for b in store.all(BOOKINGS):
        day = _day(b.get("date"))
        if day and day < cutoff:
            store.delete(BOOKINGS, b["id"])
            gone += 1
    log.info("clean-up: deleted %s requests over before %s", gone, cutoff)
    return gone


# --- 3. Dashboards -------------------------------------------------------------------------


TABLES = {
    "absences": [
        ("id", "STRING"), ("student_id", "INT64"), ("student_name", "STRING"), ("start_date", "DATE"),
        ("end_date", "DATE"), ("reasons", "STRING"), ("status", "STRING"), ("course_count", "INT64"),
        ("approved_count", "INT64"), ("created_at", "TIMESTAMP"), ("updated_at", "TIMESTAMP")],
    "absence_courses": [
        ("absence_id", "STRING"), ("course_id", "INT64"), ("course_name", "STRING"), ("teachers", "STRING"),
        ("status", "STRING"), ("decided_by", "STRING"), ("decided_at", "TIMESTAMP"), ("new_due_dates", "INT64")],
    "bookings": [
        ("id", "STRING"), ("student_id", "INT64"), ("student_name", "STRING"), ("course_id", "INT64"),
        ("course_name", "STRING"), ("teachers", "STRING"), ("assessment", "STRING"), ("test_date", "DATE"),
        ("start_time", "STRING"), ("accommodations", "STRING"), ("minutes", "INT64"), ("status", "STRING"),
        ("created_at", "TIMESTAMP")],
}


def _ts(v):
    return v or None


def rows(store) -> dict[str, list[dict]]:
    out = {k: [] for k in TABLES}
    for a in store.all(ABSENCES):
        courses = a.get("courses") or {}
        out["absences"].append({
            "id": a["id"], "student_id": a.get("student_id"), "student_name": a.get("student_name"),
            "start_date": a.get("start"), "end_date": a.get("end"), "reasons": "; ".join(a.get("reasons") or []),
            "status": a.get("status"), "course_count": len(courses),
            "approved_count": sum(1 for c in courses.values() if c.get("status") == "approved"),
            "created_at": _ts(a.get("created_at")), "updated_at": _ts(a.get("updated_at"))})
        for cid, c in courses.items():
            out["absence_courses"].append({
                "absence_id": a["id"], "course_id": int(cid) if str(cid).isdigit() else None,
                "course_name": c.get("name"), "teachers": ", ".join(c.get("teacher_names") or []),
                "status": c.get("status"), "decided_by": c.get("decided_by") or None,
                "decided_at": _ts(c.get("decided_at")), "new_due_dates": len(c.get("new_due") or {})})
    for b in store.all(BOOKINGS):
        out["bookings"].append({
            "id": b["id"], "student_id": b.get("student_id"), "student_name": b.get("student_name"),
            "course_id": b.get("course_id"), "course_name": b.get("course_name"),
            "teachers": ", ".join(b.get("teacher_names") or []), "assessment": (b.get("assessment") or {}).get("name"),
            "test_date": b.get("date"), "start_time": b.get("start") or None,
            "accommodations": "; ".join(b.get("accommodations") or []), "minutes": sum(b.get("blocks") or []) or None,
            "status": b.get("status"), "created_at": _ts(b.get("created_at"))})
    return out


def _load(http, headers, project: str, dataset: str, table: str, data: list[dict], schema=None,
          disposition: str = "WRITE_TRUNCATE") -> None:
    """A BigQuery load job from rows, waiting for it to finish."""
    load = {"destinationTable": {"projectId": project, "datasetId": dataset, "tableId": table},
            "sourceFormat": "NEWLINE_DELIMITED_JSON", "writeDisposition": disposition,
            "createDisposition": "CREATE_IF_NEEDED"}
    if schema:
        load["schema"] = {"fields": [{"name": n, "type": t} for n, t in schema]}
    config = {"configuration": {"load": load}}
    body = "\n".join(json.dumps(r) for r in data)
    boundary = "insights-export"
    payload = (f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n{json.dumps(config)}\r\n"
               f"--{boundary}\r\nContent-Type: application/octet-stream\r\n\r\n{body}\r\n--{boundary}--")
    resp = http.post(f"{BIGQUERY_UPLOAD}/projects/{project}/jobs?uploadType=multipart", data=payload.encode(),
                     headers={**headers, "Content-Type": f"multipart/related; boundary={boundary}"}, timeout=60)
    if resp.status_code >= 300:
        raise GoogleError(f"BigQuery refused the {table} load (HTTP {resp.status_code}: {resp.text[:300]})")
    job = resp.json()["jobReference"]
    for _ in range(60):
        status = http.get(f"{BIGQUERY}/projects/{project}/jobs/{job['jobId']}",
                          params={"location": job.get("location", "")}, headers=headers, timeout=20).json()
        if status.get("status", {}).get("state") == "DONE":
            err = status["status"].get("errorResult")
            if err:
                raise GoogleError(f"BigQuery couldn't load {table}: {err.get('message')}")
            return
        time.sleep(2)
    raise GoogleError(f"BigQuery took too long to load {table}")


def export_bigquery(app, http, auth) -> int:
    s = app.config["SETTINGS"]
    if not s.bigquery_dataset:
        log.info("dashboards: no BIGQUERY_DATASET; skipped")
        return 0
    project = s.gcp_project or auth.project_id()
    dataset = s.bigquery_dataset
    headers = {"Authorization": f"Bearer {auth.token()}"}
    total = 0
    for table, data in rows(app.extensions["request_store"]).items():
        _load(http, headers, project, dataset, f"requests_{table}", data, TABLES[table])
        total += len(data)
        log.info("dashboards: %s rows in %s.requests_%s", len(data), dataset, table)
    # How Insights is used (counts only; see usage.py).
    from . import usage

    store, today = app.extensions["request_store"], _today(settings_store.school())
    weeks = usage.weekly(store, 520, today)
    _load(http, headers, project, dataset, "insights_usage", weeks, USAGE_SCHEMA)
    outs = [{"as_of": str(today), **o, "value": None if o["value"] is None else str(o["value"])}
            for o in usage.outcomes(store, today)]
    _load(http, headers, project, dataset, "insights_outcomes", outs, OUTCOMES_SCHEMA, "WRITE_APPEND")
    log.info("dashboards: %s usage rows, %s outcomes", len(weeks), len(outs))
    return total + len(weeks) + len(outs)


USAGE_SCHEMA = [("week", "STRING"), ("area", "STRING"), ("role", "STRING"), ("opens", "INT64"), ("people", "INT64")]
OUTCOMES_SCHEMA = [("as_of", "DATE"), ("area", "STRING"), ("measure", "STRING"), ("value", "STRING"), ("note", "STRING")]


# --- Course evaluations -----------------------------------------------------------------------

ANSWERS_TABLE = "course_eval_answers"
ANSWERS_SCHEMA = [
    ("response_id", "STRING"), ("school_year", "STRING"), ("semester", "STRING"), ("teacher", "STRING"),
    ("course", "STRING"), ("canvas_course_id", "INT64"), ("canvas_teacher_id", "INT64"), ("section", "STRING"),
    ("question_key", "STRING"), ("question", "STRING"), ("answer", "STRING"), ("answer_value", "INT64"),
    ("student_name", "STRING"), ("student_email", "STRING"), ("submitted_at", "TIMESTAMP")]


def _table_ref(value: str) -> tuple[str, str]:
    dataset, _, table = value.partition(".")
    if not dataset or not table:
        raise GoogleError("EVALS_BIGQUERY_TABLE should look like dataset.table")
    return dataset, table


def eval_rows(store) -> tuple[list[dict], list[dict], list[str], dict[str, str]]:
    """New responses as (wide rows in the school's columns, one row per
    answer, their ids, and each column's question text)."""
    from .evals import RESPONSES, TERMS, WINDOWS

    wide, long, ids, described = [], [], [], {}
    windows, terms = {}, {}
    for r in store.all(RESPONSES):
        if r.get("exported_at"):
            continue
        w = windows.setdefault(r["window_id"], store.get(WINDOWS, r["window_id"]) or {})
        t = terms.setdefault(r["term"], store.get(TERMS, r["term"]) or {})
        form = t.get("form") or {}
        scale = form.get("scale") or []
        base = {"school_year": t.get("school_year", ""), "semester": t.get("semester", ""),
                "teacher": w.get("teacher_label") or w.get("teacher_name", ""),
                "course": w.get("course_label") or w.get("course_name", "")}
        row = {"name": r.get("student_name", ""), "email": r.get("student_email", ""), **base,
               "date_submitted": r.get("submitted_at", ""), "response_id": r["id"]}
        row.update(r.get("answers") or {})
        row.update(r.get("comments") or {})
        wide.append(row)
        ids.append(r["id"])

        def add(section, key, question, answer, value=None):
            long.append({"response_id": r["id"], **base, "canvas_course_id": r.get("course_id"),
                         "canvas_teacher_id": r.get("teacher_id"), "section": section, "question_key": key,
                         "question": question, "answer": answer, "answer_value": value,
                         "student_name": r.get("student_name", ""), "student_email": r.get("student_email", ""),
                         "submitted_at": r.get("submitted_at") or None})

        for sec in form.get("sections") or []:
            for q in sec["questions"]:
                described.setdefault(q["key"], q["text"])
                a = (r.get("answers") or {}).get(q["key"])
                if a is not None:
                    add(sec["title"], q["key"], q["text"], a, scale.index(a) + 1 if a in scale else None)
            if sec.get("comment_key"):
                described.setdefault(sec["comment_key"], sec.get("comment_label", ""))
                c = (r.get("comments") or {}).get(sec["comment_key"])
                if c:
                    add(sec["title"], sec["comment_key"], sec.get("comment_label", ""), c)
        for o in form.get("open") or []:
            described.setdefault(o["key"], o["label"])
            c = (r.get("comments") or {}).get(o["key"])
            if c:
                add("Additional feedback", o["key"], o["label"], c)
    return wide, long, ids, described


def export_evals(app, http, auth) -> int:
    from .evals import RESPONSES

    s = app.config["SETTINGS"]
    if not s.evals_bigquery_table:
        log.info("course evaluations: no EVALS_BIGQUERY_TABLE; skipped")
        return 0
    store = app.extensions["request_store"]
    wide, long, ids, described = eval_rows(store)
    if not ids:
        log.info("course evaluations: nothing new")
        return 0
    project = s.gcp_project or auth.project_id()
    dataset, table = _table_ref(s.evals_bigquery_table)
    headers = {"Authorization": f"Bearer {auth.token()}"}
    url = f"{BIGQUERY}/projects/{project}/datasets/{dataset}/tables/{table}"
    resp = http.get(url, headers=headers, timeout=20)
    if resp.status_code >= 300:
        raise GoogleError(f"Couldn't read {dataset}.{table} (HTTP {resp.status_code}: {resp.text[:300]})")
    fields = resp.json().get("schema", {}).get("fields", [])
    have = {f["name"] for f in fields}
    new = sorted({k for row in wide for k in row} - have)
    if new:
        # New questions get columns of their own, described by their text.
        patch = {"schema": {"fields": fields + [{"name": k, "type": "STRING", "mode": "NULLABLE",
                                                  "description": described.get(k, "")[:1000]} for k in new]}}
        r = http.patch(url, json=patch, headers=headers, timeout=30)
        if r.status_code >= 300:
            raise GoogleError(f"Couldn't add columns {new} to {dataset}.{table} (HTTP {r.status_code}: {r.text[:300]})")
        log.info("course evaluations: added columns %s", new)
    _load(http, headers, project, dataset, table, wide, disposition="WRITE_APPEND")
    if s.bigquery_dataset:
        _load(http, headers, project, s.bigquery_dataset, ANSWERS_TABLE, long, ANSWERS_SCHEMA, "WRITE_APPEND")
    stamp = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    for rid in ids:
        store.update(RESPONSES, rid, lambda d: {**d, "exported_at": stamp})
    log.info("course evaluations: %s responses appended to %s.%s", len(ids), dataset, table)
    return len(ids)


def delete_evals(app, http, auth) -> int:
    """Responses a reviewer deleted after they'd been copied to BigQuery:
    deleted there too (the school's table and course_eval_answers)."""
    from .evals import META

    s = app.config["SETTINGS"]
    store = app.extensions["request_store"]
    doc = store.get(META, "deleted") or {}
    ids = [i for i in doc.get("response_ids") or [] if isinstance(i, str) and i.replace("-", "").replace("_", "").isalnum()]
    if not ids or not s.evals_bigquery_table:
        return 0
    project = s.gcp_project or auth.project_id()
    headers = {"Authorization": f"Bearer {auth.token()}"}
    dataset, table = _table_ref(s.evals_bigquery_table)
    targets = [(dataset, table)]
    if s.bigquery_dataset:
        targets.append((s.bigquery_dataset, ANSWERS_TABLE))
    for ds, tb in targets:
        q = f"DELETE FROM `{project}.{ds}.{tb}` WHERE response_id IN UNNEST(@ids)"
        r = http.post(f"{BIGQUERY}/projects/{project}/queries", headers=headers, timeout=90, json={
            "query": q, "useLegacySql": False, "timeoutMs": 60000, "parameterMode": "NAMED",
            "queryParameters": [{"name": "ids", "parameterType": {"type": "ARRAY", "arrayType": {"type": "STRING"}},
                                 "parameterValue": {"arrayValues": [{"value": i} for i in ids]}}]})
        if r.status_code >= 300:
            raise GoogleError(f"Couldn't delete responses from {ds}.{tb} (HTTP {r.status_code}: {r.text[:300]})")
    store.put(META, "deleted", {"response_ids": []})
    log.info("course evaluations: deleted %s responses from BigQuery", len(ids))
    return len(ids)


def import_eval_history(app, http, auth) -> int:
    """For each earlier term, teacher and course in the school's table:
    counts per question, and the comments without names. Teachers see the
    counts with their results; reviewers choose whether to share the
    comments. What reviewers decided (shared with, hidden comments) is kept
    when this runs again."""
    import hashlib

    from .evals import DEFAULT_FORM, HISTORY, META

    s = app.config["SETTINGS"]
    if not s.evals_bigquery_table:
        return 0
    store = app.extensions["request_store"]
    project = s.gcp_project or auth.project_id()
    dataset, table = _table_ref(s.evals_bigquery_table)
    headers = {"Authorization": f"Bearer {auth.token()}"}
    meta = store.get(META, "form") or {}
    form = meta.get("form") or DEFAULT_FORM
    scale = form["scale"]
    resp = http.get(f"{BIGQUERY}/projects/{project}/datasets/{dataset}/tables/{table}", headers=headers, timeout=20)
    if resp.status_code >= 300:
        raise GoogleError(f"Couldn't read {dataset}.{table} (HTTP {resp.status_code})")
    have = {f["name"] for f in resp.json().get("schema", {}).get("fields", [])}
    keys = [q["key"] for sec in form["sections"] for q in sec["questions"] if q["key"] in have]
    if not keys:
        return 0
    ckeys = [k for k in ([sec.get("comment_key") for sec in form["sections"]] + [o["key"] for o in form.get("open") or []])
             if k and k in have]
    where = "WHERE response_id IS NULL" if "response_id" in have else ""
    cols = ", ".join(f"`{k}`" for k in keys + ckeys)
    q = (f"SELECT school_year, semester, teacher, course, {cols} FROM `{project}.{dataset}.{table}` {where}")
    r = http.post(f"{BIGQUERY}/projects/{project}/queries", headers=headers, timeout=90,
                  json={"query": q, "useLegacySql": False, "maxResults": 20000, "timeoutMs": 60000})
    if r.status_code >= 300:
        raise GoogleError(f"BigQuery refused the history query (HTTP {r.status_code}: {r.text[:300]})")
    body = r.json()
    if not body.get("jobComplete", True):
        raise GoogleError("BigQuery took too long to summarize earlier results")
    groups: dict[tuple, dict] = {}
    for row in body.get("rows") or []:
        v = [c.get("v") for c in row["f"]]
        key = tuple(v[:4])
        g = groups.setdefault(key, {"n": 0, "counts": {k: [0] * len(scale) for k in keys},
                                    "comments": {k: [] for k in ckeys}})
        g["n"] += 1
        for k, ans in zip(keys, v[4:4 + len(keys)]):
            if ans in scale:
                g["counts"][k][scale.index(ans)] += 1
        for k, text in zip(ckeys, v[4 + len(keys):]):
            if text and str(text).strip():
                g["comments"][k].append(str(text).strip())
    kept = ("shared_with", "shared_with_name", "shared_by", "shared_at", "note", "hidden")
    for (year, semester, teacher, course), g in groups.items():
        doc_id = hashlib.sha256(f"{year}|{semester}|{teacher}|{course}".encode()).hexdigest()[:24]
        old = store.get(HISTORY, doc_id) or {}
        # Sorted so the order says nothing about who wrote what.
        comments = {k: sorted(v) for k, v in g["comments"].items()}
        store.put(HISTORY, doc_id, {"school_year": year or "", "semester": semester or "", "teacher": teacher or "",
                                    "course": course or "", "n": g["n"], "counts": g["counts"], "comments": comments,
                                    **{k: old[k] for k in kept if k in old}})
    log.info("course evaluations: summarized %s earlier term-course results", len(groups))
    return len(groups)


# --- Running it -------------------------------------------------------------------------------


def run(app, http=None, auth=None) -> bool:
    http = http or app.extensions["http"]
    auth = auth or GoogleAuth(http)
    ok, failed = True, {}
    with app.app_context():
        for name, step in (("AI disclosure reminders", lambda: queue_ai_reminders(app)),
                           ("waiting emails", lambda: send_notices(app, http, auth)),
                           ("reminders", lambda: send_reminders(app, http, auth)),
                           ("clean-up", lambda: purge(app)),
                           ("dashboards", lambda: export_bigquery(app, http, auth)),
                           ("course evaluations", lambda: export_evals(app, http, auth)),
                           ("deleted evaluations", lambda: delete_evals(app, http, auth)),
                           ("evaluation history", lambda: import_eval_history(app, http, auth))):
            try:
                step()
            except Exception as e:  # noqa: BLE001 - one failing step shouldn't stop the rest
                ok = False
                failed[name] = str(e)[:300]
                log.error("nightly %s failed: %s", name, e)
        try:  # for Settings > Setup check
            app.extensions["request_store"].put("app_meta", "nightly", {
                "at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"), "ok": ok, "failed": failed})
        except Exception as e:  # noqa: BLE001
            log.warning("couldn't record the nightly run: %s", e)
    return ok


class CloudFormatter(logging.Formatter):
    """One JSON line per message, so Cloud Logging sees each line's severity
    (the alert in docs/SETUP.md watches for ERROR)."""

    def format(self, record):
        return json.dumps({"severity": record.levelname, "message": record.getMessage(), "logger": record.name})


def job_app():
    """A bare app for the job: settings, the store and HTTP, without the
    secrets or the web pages (see Settings.from_env)."""
    import requests
    from flask import Flask

    from .config import Settings
    from .store import make_store

    settings = Settings.from_env(secrets=False)
    http = requests.Session()
    http.headers["User-Agent"] = "canvas-insights-jobs"
    app = Flask("insights.jobs")
    app.config["SETTINGS"] = settings
    app.extensions.update(http=http, request_store=make_store(settings, http))
    return app


def _retention_if_set_up(app, retention):
    from . import lifecycle

    with app.app_context():
        if not lifecycle.config().get("google_admin"):
            return {"skipped": "no Google admin named"}
    return retention.run_automatic(app)


def accounts_job(app=None) -> int:
    """The accounts job (``python -m insights.jobs accounts``): Account changes'
    check and the changes the school left to Insights, the check for new
    students in Ravenna, and the data retention check (read only). Unlike the nightly job it reads Blackbaud, so it runs
    with the same settings and secrets as the web service (docs/SETUP.md)."""
    if app is None:
        from . import create_app
        from .config import Settings

        app = create_app(Settings.from_env())
    from . import admits, lifecycle, retention

    ok, failed = True, {}
    # Ravenna first: Account changes counts the new students its check finds in Blackbaud.
    for name, step in (("new students from Ravenna", lambda: admits.run_automatic(app)),
                       ("account changes", lambda: lifecycle.run_automatic(app)),
                       ("data retention check", lambda: _retention_if_set_up(app, retention))):
        try:
            log.info("accounts job: %s: %s", name, step())
        except Exception as e:  # noqa: BLE001 - one failing doesn't stop the other
            ok = False
            failed[name] = str(getattr(e, "message", "") or e)[:300]
            log.error("accounts job %s failed: %s", name, e)
    try:
        with app.app_context():
            app.extensions["request_store"].put("app_meta", "accounts_job", {
                "at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"), "ok": ok, "failed": failed})
    except Exception as e:  # noqa: BLE001
        log.warning("couldn't record the accounts job: %s", e)
    return 0 if ok else 1


def calendars_job(app=None) -> int:
    """The class calendars job (``python -m insights.jobs calendars``): everyone's classes from Blackbaud into
    their Google Calendar (class_calendars.py). Reads Blackbaud, so like the accounts job it runs with the web
    app's settings, secrets and service account (whose delegation has the calendar.events scope). Split
    across tasks when the Cloud Run job has more than one."""
    if app is None:
        from . import create_app
        from .config import Settings

        app = create_app(Settings.from_env())
    from . import class_calendars

    try:
        out = class_calendars.run(app)
    except Exception as e:  # noqa: BLE001 - logged for the alert, and noted for the page
        log.error("class calendars failed: %s", e)
        try:
            with app.app_context():
                app.extensions["request_store"].put(*class_calendars.STATUS, {
                    "at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "ok": False,
                    "error": str(getattr(e, "message", "") or e)[:300]})
        except Exception:  # noqa: BLE001
            pass
        return 1
    log.info("class calendars: %s", {k: v for k, v in out.items() if k != "errors"})
    return 0 if out.get("ok", True) else 1


def signin_job(app=None) -> int:
    """The sign-in job (``python -m insights.jobs signin``): the day's sign-in summary to Slack and the people
    named for sign-in, then a second look in the evening (signin.py). Reads Blackbaud, so it runs with the web
    app's settings, secrets and service account."""
    if app is None:
        from . import create_app
        from .config import Settings

        app = create_app(Settings.from_env())
    from . import signin

    out = signin.run(app)
    log.info("sign-in: %s", {k: v for k, v in out.items() if k != "notes"})
    return 0 if out.get("ok", True) else 1


def tasks_job(app=None) -> int:
    """The tasks job (``python -m insights.jobs tasks``): long work people start in Insights, such as building a
    schedule, done on the server one after another (tasks.py). Started by the app when someone starts such work;
    runs with the web app's settings, secrets and service account, so it can send notices."""
    if app is None:
        from . import create_app
        from .config import Settings

        app = create_app(Settings.from_env())
    from . import tasks

    n = tasks.run_queued(app)
    log.info("tasks: did %s", n)
    return 0


def main() -> int:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(CloudFormatter())
    logging.basicConfig(level=logging.INFO, handlers=[handler])
    app = job_app()
    if sys.argv[1:2] == ["accounts"]:  # the insights-accounts job: account changes and new students from Ravenna
        return accounts_job()
    if sys.argv[1:2] == ["calendars"]:  # the insights-calendars job: classes into everyone's Google Calendar
        return calendars_job()
    if sys.argv[1:2] == ["tasks"]:  # the insights-tasks job: long work people started, such as schedule builds
        return tasks_job()
    if sys.argv[1:2] == ["signin"]:  # the insights-signin job: the day's sign-in summary and alerts
        return signin_job()
    if sys.argv[1:2] == ["notices"]:  # the insights-notices job: just the waiting emails
        http = app.extensions["http"]
        with app.app_context():
            try:
                send_notices(app, http, GoogleAuth(http))
                return 0
            except Exception as e:  # noqa: BLE001
                log.error("notices failed: %s", e)
                return 1
    started = datetime.now(timezone.utc)
    ok = run(app)
    log.info("nightly job %s in %.0fs", "finished" if ok else "FINISHED WITH ERRORS",
             (datetime.now(timezone.utc) - started).total_seconds())
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
