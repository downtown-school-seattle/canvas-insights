"""Emails to teachers, sent right away.

The web app can't send email itself: only the nightly job's service
account has Gmail delegation (see docs/SETUP.md), and that should stay
true. So when a teacher needs to hear about something, the app puts the
email in the "outbox" collection and starts the small `insights-notices`
Cloud Run job, which sends whatever is waiting and exits. The nightly job
also empties the outbox, so nothing queued is lost if a start fails.

If the notices job isn't set up (or there's no sender, or Insights doesn't
know a teacher's email address yet), teachers get a Canvas message instead,
as before. See notify.deliver.
"""

from __future__ import annotations

import base64
import logging
import threading
import time
from datetime import datetime, timezone
from email.message import EmailMessage

from .google import GoogleAuth, GoogleError

log = logging.getLogger("insights.mail")

OUTBOX = "outbox"
JOB = "insights-notices"
GMAIL_SCOPE = "https://www.googleapis.com/auth/gmail.send"
GMAIL_SEND = "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"
RETRY_OFF = 600  # after the job turns out not to exist, wait this long before trying it again


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


GMAIL_STATUS = ("app_meta", "gmail")  # the jobs' last Gmail result, for the app and the setup check


def record_gmail(store, ok: bool, error: str = "") -> None:
    """Remember whether the last email the jobs tried went out. The app stops
    queuing emails (and uses Canvas messages) while Gmail is failing."""
    try:
        store.put(*GMAIL_STATUS, {"ok": ok, "at": now_iso(), "error": error[:300]})
    except Exception as e:  # noqa: BLE001 - only bookkeeping
        log.warning("couldn't record the Gmail result: %s", e)


def gmail_failing(store) -> str:
    """The last Gmail error, if the last email the jobs tried failed."""
    try:
        last = store.get(*GMAIL_STATUS) or {}
    except Exception:  # noqa: BLE001
        return ""
    return "" if last.get("ok", True) else (last.get("error") or "Gmail refused the last email.")


def gmail_send(http, auth, sender: str, to: str, subject: str, body: str, reply_to: str = "") -> None:
    msg = EmailMessage()
    msg["To"], msg["From"], msg["Subject"] = to, sender, subject
    if reply_to and reply_to.lower() != sender.lower():
        msg["Reply-To"] = reply_to
    msg.set_content(body)
    try:
        from .branding import email_html

        msg.add_alternative(email_html(body), subtype="html")
    except Exception as e:  # noqa: BLE001 - the plain text still goes
        log.warning("couldn't add the school's look to an email: %s", e)
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
    token = auth.delegated_token(sender, GMAIL_SCOPE)
    resp = http.post(GMAIL_SEND, json={"raw": raw}, headers={"Authorization": f"Bearer {token}"}, timeout=20)
    if resp.status_code >= 300:
        raise GoogleError(f"Gmail returned HTTP {resp.status_code}: {resp.text[:200]}")


class Notices:
    """The web app's side: knows whether email can go out, and starts the job."""

    def __init__(self, settings, http, auth=None):
        self.sender = settings.reminder_sender or settings.calendar_organizer
        self.http = http
        self.auth = auth or GoogleAuth(http)
        self._off_until = 0.0
        self._url = ""
        self._lock = threading.Lock()

    @property
    def enabled(self) -> bool:
        return bool(self.sender) and time.time() >= self._off_until

    def _job_url(self) -> str:
        if not self._url:
            self._url = (f"https://run.googleapis.com/v2/projects/{self.auth.project_id()}"
                         f"/locations/{self.auth.region()}/jobs/{JOB}:run")
        return self._url

    def start(self) -> bool:
        """Start the notices job. False if it couldn't be started (it isn't
        set up, or Insights may not start it), so the caller can fall back."""
        try:
            resp = self.http.post(self._job_url(), json={}, headers={"Authorization": f"Bearer {self.auth.token()}"},
                                  timeout=10)
        except Exception as e:  # noqa: BLE001 - email is best effort; the caller falls back
            log.warning("couldn't start the notices job: %s", e)
            return False
        if resp.status_code < 300:
            return True
        if resp.status_code in (403, 404):
            with self._lock:
                self._off_until = time.time() + RETRY_OFF
            log.info("notices job not set up or not allowed (HTTP %s); using Canvas messages", resp.status_code)
        else:
            log.warning("couldn't start the notices job: HTTP %s %s", resp.status_code, resp.text[:200])
        return False


class NoNotices:
    enabled = False
    sender = ""

    def start(self) -> bool:
        return False


def make_notices(settings, http):
    if not (settings.reminder_sender or settings.calendar_organizer):
        return NoNotices()
    return Notices(settings, http)
