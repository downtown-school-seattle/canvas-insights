"""The nightly job: reminders, clean-up and a copy for dashboards.

Run once a day as a Cloud Run job from the same image (see docs/SETUP.md):

    python -m insights.jobs

It does three things, each skipped if it isn't set up, and each failing on
its own without stopping the others (the job exits non-zero if any failed,
so Cloud Run and the alert in SETUP.md notice):

1. **Reminders.** One email to each teacher with requests waiting on them:
   planned absences to approve, and test bookings that need a time. Sent
   from a Workspace account through the Gmail API, with the same
   domain-wide delegation as calendar invites (one more scope).
2. **Clean-up.** Absences and bookings older than the "how long requests
   are kept" setting are deleted. 0 (the default) keeps everything.
3. **Dashboards.** If BIGQUERY_DATASET is set, the requests are copied into
   three BigQuery tables, replaced each night, so dashboards built on the
   old forms keep working. Students' email addresses aren't copied.
"""

from __future__ import annotations

import base64
import json
import logging
import sys
import time
from datetime import date, datetime, timedelta, timezone
from email.message import EmailMessage
from zoneinfo import ZoneInfo

from . import settings_store
from .google import GoogleAuth, GoogleError

log = logging.getLogger("insights.jobs")

ABSENCES, BOOKINGS, PEOPLE = "absences", "bookings", "people"
GMAIL_SCOPE = "https://www.googleapis.com/auth/gmail.send"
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


def waiting_by_teacher(store, today: date) -> dict[int, dict]:
    """What each teacher still has to do, ignoring anything already over."""
    out: dict[int, dict] = {}

    def slot(tid):
        return out.setdefault(int(tid), {"absences": [], "bookings": []})

    for a in store.all(ABSENCES):
        end = _day(a.get("end"))
        if a.get("status") == "cancelled" or (end and end < today):
            continue
        for c in (a.get("courses") or {}).values():
            if c.get("status") != "pending":
                continue
            for tid in c.get("teacher_ids") or []:
                slot(tid)["absences"].append({"student": a.get("student_name", ""), "course": c.get("name", ""),
                                              "start": a.get("start", ""), "end": a.get("end", "")})
    for b in store.all(BOOKINGS):
        day = _day(b.get("date"))
        if b.get("status") != "needs_time" or (day and day < today):
            continue
        for tid in b.get("teacher_ids") or []:
            slot(tid)["bookings"].append({"student": b.get("student_name", ""), "course": b.get("course_name", ""),
                                          "date": b.get("date", ""), "assessment": (b.get("assessment") or {}).get("name", "")})
    return out


def _when(start: str, end: str) -> str:
    a, b = _day(start), _day(end)
    if not a:
        return ""
    fmt = lambda d: d.strftime("%a %b ") + str(d.day)  # noqa: E731
    return fmt(a) if not b or a == b else f"{fmt(a)} to {fmt(b)}"


def reminder_text(name: str, todo: dict, menu: str, canvas_url: str) -> tuple[str, str]:
    n = len(todo["absences"]) + len(todo["bookings"])
    subject = f"{n} request{'s' if n != 1 else ''} waiting for you in {menu}"
    lines = [f"Hi {name.split(' ')[0] if name else 'there'},", ""]
    if todo["absences"]:
        lines.append("Planned absences to review:")
        lines += [f"- {x['student']}, {x['course']}: {_when(x['start'], x['end'])}" for x in todo["absences"]]
        lines.append("")
    if todo["bookings"]:
        lines.append("Accommodated tests that need a time:")
        lines += [f"- {x['student']}, {x['course']}" + (f" ({x['assessment']})" if x["assessment"] else "")
                  + f": {_when(x['date'], x['date'])}" for x in todo["bookings"]]
        lines.append("")
    lines += [f"Open {menu} from the left-hand menu in Canvas: {canvas_url}", "",
              "You get this once a day while something is waiting for you."]
    return subject, "\n".join(lines)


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
    todo = waiting_by_teacher(store, _today(school))
    if not todo:
        return 0
    token = auth.delegated_token(sender, GMAIL_SCOPE)
    sent = 0
    for tid, items in todo.items():
        person = store.get(PEOPLE, str(tid)) or {}
        if not person.get("email"):
            log.warning("reminders: no email for teacher %s (they haven't opened Insights yet)", tid)
            continue
        subject, body = reminder_text(person.get("name", ""), items, school.menu_label, s.canvas_base_url)
        msg = EmailMessage()
        msg["To"], msg["From"], msg["Subject"] = person["email"], sender, subject
        msg.set_content(body)
        raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
        resp = http.post("https://gmail.googleapis.com/gmail/v1/users/me/messages/send",
                         json={"raw": raw}, headers={"Authorization": f"Bearer {token}"}, timeout=20)
        if resp.status_code >= 300:
            raise GoogleError(f"Gmail returned HTTP {resp.status_code}: {resp.text[:200]}")
        sent += 1
    log.info("reminders: sent %s", sent)
    return sent


# --- 2. Clean-up -----------------------------------------------------------------------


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
        config = {"configuration": {"load": {
            "destinationTable": {"projectId": project, "datasetId": dataset, "tableId": f"requests_{table}"},
            "schema": {"fields": [{"name": n, "type": t} for n, t in TABLES[table]]},
            "sourceFormat": "NEWLINE_DELIMITED_JSON", "writeDisposition": "WRITE_TRUNCATE",
            "createDisposition": "CREATE_IF_NEEDED"}}}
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
                break
            time.sleep(2)
        else:
            raise GoogleError(f"BigQuery took too long to load {table}")
        total += len(data)
        log.info("dashboards: %s rows in %s.requests_%s", len(data), dataset, table)
    return total


# --- Running it -------------------------------------------------------------------------------


def run(app, http=None, auth=None) -> bool:
    http = http or app.extensions["http"]
    auth = auth or GoogleAuth(http)
    ok = True
    with app.app_context():
        for name, step in (("reminders", lambda: send_reminders(app, http, auth)),
                           ("clean-up", lambda: purge(app)),
                           ("dashboards", lambda: export_bigquery(app, http, auth))):
            try:
                step()
            except Exception as e:  # noqa: BLE001 - one failing step shouldn't stop the rest
                ok = False
                log.error("nightly %s failed: %s", name, e)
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


def main() -> int:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(CloudFormatter())
    logging.basicConfig(level=logging.INFO, handlers=[handler])
    app = job_app()
    started = datetime.now(timezone.utc)
    ok = run(app)
    log.info("nightly job %s in %.0fs", "finished" if ok else "FINISHED WITH ERRORS",
             (datetime.now(timezone.utc) - started).total_seconds())
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
