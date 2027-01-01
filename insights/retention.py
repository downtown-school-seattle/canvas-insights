"""Data retention: the school's written policy for how long it keeps what, a
check of where things stand against it, what to do about each part, and the
buttons that do it.

**The policy** is a short list of rules the school sets on this page (each
with how long, and on or off), printed as plain paragraphs the school can
adopt, share and revisit each year. The starting rules are common practice
for a small school, not legal advice: the page says so, and each is a
number the school chooses.

**The check** reads what Insights can see:

* Google Workspace, as the admin named on Account changes: accounts
  suspended longer than the rule allows (how long, from when Insights
  suspended them, or "date unknown"), active accounts nobody has signed in
  to for longer than the rule allows, and active accounts the accounts check
  found for people the school's records no longer list.
* Insights itself: records about former students (Settings → Former
  students), how long planned absences and bookings are kept, and the
  history of changes Insights made in Canvas, Blackbaud and Google.
* Everything it can't see (Slack's message retention, last years' Canvas
  courses, Blackbaud's former families, Ravenna's applicants who didn't
  enroll, email retention and backups): a yearly review, ticked here with
  the date and who did it.

**The actions**, each chosen by an Insights admin, never automatic:

* hand a former account's Drive files to someone (Google's data transfer);
* delete Google accounts suspended longer than the policy allows, only
  after their Drive files were handed on (or the admin says none need to
  be), after typing the number of accounts to confirm. Google can restore
  a deleted account for 20 days;
* suspend accounts nobody has used for longer than the policy allows;
* delete Insights' own history of changes older than the policy allows;
* for former students' records, the existing download-then-delete in
  Settings → Former students.

Stored: the rules, the last check (counts and, for accounts, emails and
dates), which Drive transfers were started, and the yearly reviews
(``app_meta/retention``, ``app_meta/retention_last``). For Insights admins.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from flask import Blueprint, current_app, jsonify, request, session

from . import settings_store as ss
from .directory import DirectoryError, Google
from .store import StoreError

bp = Blueprint("retention", __name__)

CONFIG = ("app_meta", "retention")
LAST = ("app_meta", "retention_last")

# key: (title, default days or None, what the policy says, what the check looks at)
RULES = {
    "former_accounts": ("Google accounts of people who've left", 365,
                        "When someone leaves, their school Google account is suspended (Account changes). It's kept, "
                        "suspended, for {days} days, so files and email can be found if needed; before it's deleted, "
                        "their Drive files are handed to the person who took over their work.",
                        "Suspended accounts older than the rule."),
    "dormant": ("Accounts nobody uses", 180,
                "An active school account nobody has signed in to for {days} days is reviewed, and suspended if "
                "it's no longer needed.", "Active accounts with no sign-in for longer than the rule."),
    "insights_students": ("Insights' records about former students", 730,
                          "Insights' records about a student who has graduated or left (plans, requests, support "
                          "plans, counseling records) are downloaded for the school's files and deleted from "
                          "Insights {days} days after they leave.",
                          "Former students whose last course ended longer ago than the rule."),
    "requests": ("Planned absences and test bookings", 730,
                 "Planned absences and accommodated test bookings are kept for {days} days, then deleted by the "
                 "nightly job.", "Insights' \"how long requests are kept\" setting."),
    "history": ("History of changes Insights made", 730,
                "The history of changes Insights made in Canvas, Blackbaud and Google is kept for {days} days.",
                "Entries older than the rule."),
}
REVIEWS = {
    "slack": "Slack: message and file retention (Slack admin → Settings → Retention)",
    "canvas": "Canvas: courses from past years (concluded, and who can still see them)",
    "blackbaud": "Blackbaud: former families and candidates who didn't enroll",
    "ravenna": "Ravenna: applicants from past years who didn't enroll",
    "email": "Email and Drive: Google Vault retention rules and holds",
    "backups": "Backups: what's backed up, for how long, and that a restore works",
    "paper": "Paper and local files: anything outside the school's systems",
}
NOT_ADVICE = ("These rules are a starting point drawn from common practice at small schools, not legal advice. Check them "
              "against your state's rules for student records and employment records, and your insurer's and auditor's "
              "requirements, before adopting them.")


class RetentionError(Exception):
    def __init__(self, message: str, status: int = 409):
        super().__init__(message)
        self.message = message
        self.status = status


def _store():
    return current_app.extensions["request_store"]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _today() -> date:
    from zoneinfo import ZoneInfo

    try:
        return datetime.now(ZoneInfo(ss.school().timezone)).date()
    except Exception:  # noqa: BLE001
        return datetime.now(timezone.utc).date()


def _day(iso: str) -> date | None:
    try:
        return date.fromisoformat(str(iso)[:10])
    except ValueError:
        return None


# --- The policy ---------------------------------------------------------------------------------


def config() -> dict:
    doc = _store().get(*CONFIG) or {}
    rules = {k: {"on": True, "days": d, **(doc.get("rules") or {}).get(k, {})} for k, (_, d, _, _) in RULES.items()}
    return {"rules": rules, "reviews": doc.get("reviews") or {}, "transfers": doc.get("transfers") or {},
            "drive_to": doc.get("drive_to", ""), "adopted": doc.get("adopted") or {}}


def _save(change) -> dict:
    cfg = config()
    change(cfg)
    _store().put(*CONFIG, cfg)
    return cfg


def save_rules(body: dict, by: str) -> dict:
    def change(cfg):
        for k, v in (body.get("rules") or {}).items():
            if k not in RULES or not isinstance(v, dict):
                continue
            r = cfg["rules"][k]
            if "on" in v:
                r["on"] = bool(v["on"])
            if "days" in v:
                try:
                    r["days"] = max(1, min(3650 * 3, int(v["days"])))
                except (TypeError, ValueError):
                    raise RetentionError("Each rule's days should be a number.", 400) from None
        if "drive_to" in body:
            to = str(body["drive_to"] or "").strip().lower()[:200]
            if to and "@" not in to:
                raise RetentionError("Hand Drive files to an email address.", 400)
            cfg["drive_to"] = to
        if body.get("adopt"):
            cfg["adopted"] = {"at": _now(), "by": by}

    return _save(change)


def policy(cfg: dict | None = None) -> list[dict]:
    """The written policy: one paragraph for each rule that's on, then the yearly review."""
    cfg = cfg or config()
    out = []
    for k, (title, _, text, _) in RULES.items():
        r = cfg["rules"][k]
        if r["on"]:
            out.append({"key": k, "title": title, "text": text.replace("{days}", str(r["days"]))})
    out.append({"key": "reviews", "title": "Each year",
                "text": "Each summer, the school reviews what it keeps where Insights can't see: "
                        + "; ".join(v.split(":")[0] for v in REVIEWS.values()) + ". Each review is noted with the date "
                        "and who did it."})
    return out


# --- The check ----------------------------------------------------------------------------------


def _since(iso: str, today: date) -> int | None:
    d = _day(iso)
    return (today - d).days if d else None


def _google_part(cfg: dict, today: date, google: Google | None) -> list[dict]:
    from . import accounts, lifecycle

    lc = lifecycle.config()
    if not lc.get("google_admin"):
        return [{"rule": "former_accounts", "level": "setup", "count": 0,
                 "text": "Name a Google Workspace admin on Account changes to check Google accounts."}]
    google = google or Google(lc["google_admin"])
    users = google.users()
    managed = lc.get("managed_units") or []
    people = {d["id"]: d for d in _store().all(lifecycle.PEOPLE)}
    transfers = cfg["transfers"]
    out = []
    r = cfg["rules"]["former_accounts"]
    if r["on"]:
        old, unknown = [], 0
        for u in users:
            if not u["suspended"] or not lifecycle._managed(u["unit"], managed):
                continue
            at = (people.get(u["email"]) or {}).get("suspended_at", "")
            age = _since(at, today) if at else None
            if age is None:
                unknown += 1
                last = _since(u.get("last_login") or "", today)
                if last is None or last < r["days"]:
                    continue
                age, how = last, "last signed in"
            else:
                how = "suspended"
            if age >= r["days"]:
                old.append({"email": u["email"], "name": u["name"], "id": u["id"], "days": age, "how": how,
                            "transfer": transfers.get(u["email"], {}).get("at", "")})
        out.append({"rule": "former_accounts", "level": "act" if old else "ok", "count": len(old), "items": old,
                    "text": (f"{len(old)} suspended account{'s' if len(old) != 1 else ''} past {r['days']} days."
                             if old else f"No suspended account is past {r['days']} days.")
                            + (f" {unknown} suspended before Insights kept track (judged by their last sign-in)." if unknown else "")})
    r = cfg["rules"]["dormant"]
    if r["on"]:
        idle = []
        for u in users:
            if u["suspended"] or not lifecycle._managed(u["unit"], managed):
                continue
            last = _since(u.get("last_login") or "", today)
            made = _since(u.get("created") or "", today)
            if (last is None or u.get("last_login", "").startswith("1970")) and made is not None and made >= r["days"]:
                idle.append({"email": u["email"], "name": u["name"], "days": made, "how": "never signed in"})
            elif last is not None and last >= r["days"] and not u.get("last_login", "").startswith("1970"):
                idle.append({"email": u["email"], "name": u["name"], "days": last, "how": "last signed in"})
        out.append({"rule": "dormant", "level": "review" if idle else "ok", "count": len(idle), "items": idle,
                    "text": f"{len(idle)} active account{'s' if len(idle) != 1 else ''} unused for {r['days']} days or more."
                    if idle else f"Every active account was used in the last {r['days']} days."})
    left = [x for x in ((_store().get(*accounts.LAST) or {}).get("rows") or []) if "left_google" in x.get("findings", [])]
    if left:
        out.append({"rule": "former_accounts", "level": "review", "count": len(left),
                    "items": [{"email": x["email"], "name": x["name"]} for x in left],
                    "text": f"The last accounts check found {len(left)} active Google account{'s' if len(left) != 1 else ''} for "
                            "people the school's records don't list. Mark the ones who've left on Account changes, and "
                            "they're suspended with everyone else.", "href": "/lifecycle"})
    return out


def _insights_part(cfg: dict, today: date) -> list[dict]:
    from . import cleanup, outside

    out = []
    r = cfg["rules"]["insights_students"]
    if r["on"]:
        try:
            rows, _ = cleanup.former()
        except Exception as e:  # noqa: BLE001 - the planner hasn't read anyone yet
            current_app.logger.info("retention: former students: %s", e)
            rows = []
        old = []
        for x in rows:
            ended = _since(x.get("last_course_end") or "", today)
            grad = int(x["class_of"]) if str(x.get("class_of") or "").isdigit() else None
            age = ended if ended is not None else ((today - date(grad, 6, 30)).days if grad else None)
            if age is not None and age >= r["days"] and any(x.get("holds", {}).values()):
                old.append({"name": x["name"], "days": age, "why": x["why"]})
        out.append({"rule": "insights_students", "level": "act" if old else "ok", "count": len(old),
                    "items": old, "href": "/settings/former",
                    "text": f"{len(old)} former student{'s' if len(old) != 1 else ''} with records in Insights past "
                            f"{r['days']} days. Download and delete them in Settings → Former students." if old
                            else f"No former student's records in Insights are past {r['days']} days."})
    r = cfg["rules"]["requests"]
    if r["on"]:
        keep = int(ss.school().requests_keep_days or 0)
        level = "ok" if keep and keep <= r["days"] else "act"
        out.append({"rule": "requests", "level": level, "count": 0 if level == "ok" else 1, "href": "/settings/requests",
                    "text": ("Insights keeps every planned absence and booking (\"how long requests are kept\" is 0)."
                             if not keep else f"Insights keeps requests for {keep} days.")
                            + ("" if level == "ok" else f" Set it to {r['days']} days in Settings → Requests to match the policy.")})
    r = cfg["rules"]["history"]
    if r["on"]:
        cut = (today - timedelta(days=r["days"])).isoformat()
        old = [d for d in _store().all(outside.LOG) if (d.get("at") or "")[:10] < cut]
        out.append({"rule": "history", "level": "act" if old else "ok", "count": len(old),
                    "text": f"{len(old)} history entr{'ies' if len(old) != 1 else 'y'} older than {r['days']} days."
                    if old else f"No history entries are older than {r['days']} days."})
    return out


def _reviews_part(cfg: dict, today: date) -> list[dict]:
    out = []
    for k, title in REVIEWS.items():
        done = cfg["reviews"].get(k) or {}
        age = _since(done.get("at", ""), today)
        out.append({"rule": f"review:{k}", "level": "ok" if age is not None and age < 365 else "review", "title": title,
                    "count": 0 if age is not None and age < 365 else 1, "reviewed": done,
                    "text": f"Reviewed {done['at'][:10]} by {done.get('by', '')}." if done else "Not reviewed yet."})
    return out


def check(by: str, google: Google | None = None) -> dict:
    cfg = config()
    today = _today()
    findings, problems = [], []
    try:
        findings += _google_part(cfg, today, google)
    except DirectoryError as e:
        problems.append(f"Google Workspace: {e.message}")
    findings += _insights_part(cfg, today)
    findings += _reviews_part(cfg, today)
    out = {"at": _now(), "by": by, "findings": findings, "problems": problems,
           "counts": {lvl: sum(1 for f in findings if f["level"] == lvl) for lvl in ("act", "review", "ok", "setup")}}
    _store().put(*LAST, out)
    return out


# --- Actions -----------------------------------------------------------------------------------


def _last_items(rule: str) -> dict[str, dict]:
    last = _store().get(*LAST) or {}
    out = {}
    for f in last.get("findings") or []:
        if f["rule"] == rule:
            out.update({i["email"]: i for i in f.get("items") or [] if i.get("email")})
    return out


def transfer(emails: list[str], to: str, by: str, google: Google | None = None) -> dict:
    """Hand each former account's Drive files to ``to``."""
    from . import lifecycle

    if not to or "@" not in to:
        raise RetentionError("Name who should receive the files (an email address).", 400)
    lc = lifecycle.config()
    google = google or Google(lc["google_admin"])
    users = {u["email"]: u for u in google.users()}
    if to not in users or users[to]["suspended"]:
        raise RetentionError(f"{to} isn't an active Google account here.", 400)
    allowed = _last_items("former_accounts")
    results = {}
    for e in emails:
        if e not in allowed or e not in users:
            results[e] = {"ok": False, "message": "Not in the last check's list of former accounts. Check again."}
            continue
        try:
            tid = google.transfer_drive(users[e]["id"], users[to]["id"])
            _save(lambda cfg, e=e, tid=tid: cfg["transfers"].__setitem__(e, {"at": _now(), "by": by, "to": to, "id": tid}))
            results[e] = {"ok": True}
        except DirectoryError as err:
            results[e] = {"ok": False, "message": err.message}
    return results


def delete_accounts(emails: list[str], confirm: str, by: str, without_transfer: bool = False,
                    google: Google | None = None) -> dict:
    from . import lifecycle

    if str(confirm).strip() != str(len(emails)) or not emails:
        raise RetentionError(f"Type {len(emails)} (the number of accounts) to confirm deleting them.", 400)
    allowed = _last_items("former_accounts")
    transfers = config()["transfers"]
    lc = lifecycle.config()
    if any(e in (lc.get("never") or []) for e in emails):
        raise RetentionError("One of these is on Account changes' never-touch list.", 400)
    google = google or Google(lc["google_admin"])
    current = {u["email"]: u for u in google.users()}
    results = {}
    for e in emails:
        u = current.get(e)
        if e not in allowed:
            results[e] = {"ok": False, "message": "Not in the last check's list of accounts past the policy. Check again."}
        elif not u or not u["suspended"]:
            results[e] = {"ok": False, "message": "No longer suspended (or already gone): left alone."}
        elif not without_transfer and e not in transfers:
            results[e] = {"ok": False, "message": "Hand on their Drive files first, or say none need handing on."}
        else:
            try:
                google.delete_user(e)
                results[e] = {"ok": True}
            except DirectoryError as err:
                results[e] = {"ok": False, "message": err.message}
    ss.record("admins", f"Data retention: deleted {sum(1 for r in results.values() if r['ok'])} Google account(s) ({by})")
    return results


def suspend_dormant(emails: list[str], by: str, google: Google | None = None) -> dict:
    from . import lifecycle

    allowed = _last_items("dormant")
    lc = lifecycle.config()
    google = google or Google(lc["google_admin"])
    results = {}
    for e in emails:
        if e not in allowed or e in (lc.get("never") or []):
            results[e] = {"ok": False, "message": "Not in the last check's list of unused accounts."}
            continue
        try:
            google.suspend(e)
            lifecycle._upsert(lifecycle.PEOPLE, e, lambda d: {**(d or {}), "suspended_at": _now()})
            results[e] = {"ok": True}
        except DirectoryError as err:
            results[e] = {"ok": False, "message": err.message}
    return results


def trim_history(by: str) -> int:
    from . import outside

    days = config()["rules"]["history"]["days"]
    cut = (_today() - timedelta(days=days)).isoformat()
    n = 0
    for d in _store().all(outside.LOG):
        if (d.get("at") or "")[:10] < cut:
            _store().delete(outside.LOG, d["id"])
            n += 1
    ss.record("admins", f"Data retention: deleted {n} history entries older than {days} days ({by})")
    return n


def reviewed(key: str, by: str, note: str = "") -> None:
    if key not in REVIEWS:
        raise RetentionError("Which review?", 400)
    _save(lambda cfg: cfg["reviews"].__setitem__(key, {"at": _now(), "by": by, "note": str(note or "")[:300]}))


def run_automatic(app) -> dict:
    """For the accounts job: check (read only), and tell the admins when something newly needs doing."""
    with app.app_context():
        before = (_store().get(*LAST) or {}).get("counts") or {}
        out = check("Accounts job")
        if out["counts"].get("act", 0) > before.get("act", 0):
            from .lifecycle import _tell_admins  # same bell and Slack as Account changes

            n = out["counts"]["act"]
            _tell_admins({"halted": f"Data retention: {n} part{'s' if n != 1 else ''} of the policy need{'s' if n == 1 else ''} acting on.",
                          "waiting": 0})
        return out["counts"]


# --- Routes ------------------------------------------------------------------------------------


def _admin_only(write: bool = False):
    from .desk import _csrf_ok

    if not (session.get("user") and session.get("desk")) or not ss.is_admin():
        return jsonify({"error": "forbidden", "message": "For Insights admins."}), 403
    if write and not _csrf_ok():
        return jsonify({"error": "csrf", "message": "Reload the page and try again."}), 400
    return None


def _who() -> str:
    return (session.get("user") or {}).get("name", "")


@bp.route("/retention")
def page():
    from flask import render_template

    from . import spa

    if not (session.get("user") and session.get("desk")) or not ss.is_admin():
        return render_template("message.html", title="Data retention", message="For Insights admins."), 403
    return spa.page("retention", "Data retention") or render_template(
        "message.html", title="Data retention", message="This page needs Insights' new look, which isn't built on this copy."), 200


def _view() -> dict:
    cfg = config()
    return {"config": cfg, "policy": policy(cfg), "last": _store().get(*LAST), "not_advice": NOT_ADVICE,
            "rules": {k: {"title": t, "checks": c} for k, (t, _, _, c) in RULES.items()}, "reviews": REVIEWS}


@bp.route("/api/retention", methods=["GET", "POST"])
def api():
    refused = _admin_only(write=request.method == "POST")
    if refused:
        return refused
    if request.method == "GET":
        return jsonify(_view())
    body = request.get_json(silent=True) or {}
    try:
        if "rules" in body or "drive_to" in body or body.get("adopt"):
            save_rules(body, _who())
        if body.get("check"):
            check(_who())
        return jsonify(_view())
    except RetentionError as e:
        return jsonify({"error": "retention", "message": e.message}), e.status
    except StoreError:
        return jsonify({"error": "store", "message": "Couldn't save just now. Try again in a minute."}), 503


@bp.route("/api/retention/act", methods=["POST"])
def act():
    refused = _admin_only(write=True)
    if refused:
        return refused
    body = request.get_json(silent=True) or {}
    what = body.get("action")
    emails = [str(x).strip().lower() for x in body.get("emails") or [] if "@" in str(x)][:200]
    try:
        if what == "transfer":
            to = str(body.get("to") or config()["drive_to"]).strip().lower()
            out = {"results": transfer(emails, to, _who())}
            started = [{"email": e, "id": (config()["transfers"].get(e) or {}).get("id", "")} for e, r in out["results"].items() if r.get("ok")]
            if started:
                from . import tasks

                out["task"] = tasks.view(tasks.start("drive", f"Handing on Drive files to {to}", link="/retention",
                                                     total=len(started), unit="accounts", refs=started,
                                                     stage="Google is moving the files"))
        elif what == "delete":
            out = {"results": delete_accounts(emails, str(body.get("confirm") or ""), _who(),
                                              without_transfer=bool(body.get("without_transfer")))}
        elif what == "suspend":
            out = {"results": suspend_dormant(emails, _who())}
        elif what == "trim_history":
            out = {"deleted": trim_history(_who())}
        elif what == "reviewed":
            reviewed(str(body.get("key") or ""), _who(), body.get("note", ""))
            out = {}
        else:
            return jsonify({"error": "bad", "message": "Do what?"}), 400
        check(_who())
        return jsonify({**out, **_view()})
    except RetentionError as e:
        return jsonify({"error": "retention", "message": e.message}), e.status
    except DirectoryError as e:
        return jsonify({"error": "directory", "message": e.message}), e.status
