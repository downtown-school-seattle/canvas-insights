"""AI use disclosures on assignments.

The school's AI use disclosure form, built into Canvas assignments:

* **Teachers require it** for an assignment from a switch at the bottom of
  Canvas's assignment edit page (the assignment_edit placement), or for
  several at once from the **AI disclosures** tab of Insights in the course.
* **Students fill it in** at the bottom of the assignment page (the
  assignment_view placement): either "No AI tools were used" or one row per
  tool (the tool, what they used it for, a link if there is one), signed by
  typing their name. They can change it until the work is graded. A copy is
  posted as a comment on their submission, from their own Canvas account, so
  teachers see it beside the work in SpeedGrader and it stays in Canvas.
  Right after they submit, Canvas reloads the page and the form asks for it.
* **Teachers see who has**: everyone who submitted with a disclosure,
  submitted without one, or hasn't submitted, each disclosure, and how many
  said they used AI; and remind those missing with a Canvas message from
  themselves (a preview first).
* **Reminders the next morning**: when Insights sees a student submitted
  without a disclosure (on the assignment page, or when the teacher opens the
  course in Insights), the nightly job emails them the next morning, once,
  if the school allows messages to students and the teacher left automatic
  reminders on. Insights keeps no one's Canvas sign-in, so it can't check
  Canvas overnight; that's why it reminds only about what it has seen.

Admins edit the form's wording in Settings → AI use disclosures.

Kept: which assignments require one (`ai_required`), each student's
disclosure (`ai_disclosures`: what they wrote, their typed name and when),
and who Insights has seen submit without one (`ai_pending`, removed once they
fill it in). No grades or submission content.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from flask import Blueprint, current_app, jsonify, render_template, request, session, url_for

from . import settings_store as ss
from .canvas import CanvasAuthError, CanvasClient, CanvasError, CanvasPermissionError
from .store import StoreError

bp = Blueprint("disclosures", __name__)

REQUIRED = "ai_required"
DISCLOSURES = "ai_disclosures"
PENDING = "ai_pending"
MAX_TOOLS = 12
LAUNCHES_KEPT = 12

# The form's wording: key -> (default, longest allowed). Admins change any of
# it in Settings; the defaults follow the school's 2026–27 template.
FORM_TEXT = {
    "title": ("AI use disclosure", 80),
    "intro": ("Tell your teacher whether and how you used AI tools on this assignment.", 400),
    "none_label": ("No AI tools were used on this assignment.", 160),
    "used_label": ("I used AI tools as described below:", 160),
    "tool_label": ("Tool", 40),
    "use_label": ("What I used it for", 60),
    "link_label": ("Link (if available)", 60),
    "tool_example": ("e.g., Grammarly", 80),
    "use_example": ("e.g., Suggested sentence rewrites; I accepted or rejected each one", 160),
    "link_example": ("e.g., a share link to the chat", 80),
    "coverage": ("This disclosure covers AI use at any stage of the assignment — planning, brainstorming, "
                 "outlining, drafting, revising, or reviewing — not just the final version.", 600),
    "signature_note": ("Typing your name carries the same weight as a handwritten signature.", 300),
    "group_note": ("For group work, every member fills in their own disclosure.", 300),
}


def form() -> dict:
    """The form's wording in effect: the school's changes over the defaults."""
    try:
        saved = json.loads(ss.school().ai_form or "{}")
    except ValueError:
        saved = {}
    return {k: (saved.get(k) or default) for k, (default, _) in FORM_TEXT.items()}


class Refusal(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


def _store():
    return current_app.extensions["request_store"]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _tz() -> ZoneInfo:
    return ZoneInfo(ss.school().timezone)


def lower_first(s: str) -> str:
    """'AI use disclosure' stays 'AI use disclosure' mid-sentence; 'Statement' becomes 'statement'."""
    return s if len(s) > 1 and s[1].isupper() else s[:1].lower() + s[1:]


def _key(*parts) -> str:
    return "-".join(str(p) for p in parts)


def _me() -> dict:
    u = session.get("user") or {}
    return {"id": int(u.get("canvas_user_id") or 0), "name": u.get("name", ""), "email": u.get("email", "")}


def _client() -> CanvasClient:
    from .oauth import current_token

    token = current_token()
    if token is None:
        raise CanvasAuthError("no token", 401)
    s = current_app.config["SETTINGS"]
    return CanvasClient(s.canvas_base_url, token, current_app.extensions["http"])


def _canvas_link(cid: int, aid: int) -> str:
    return current_app.config["SETTINGS"].canvas_base_url.rstrip("/") + f"/courses/{cid}/assignments/{aid}"


def is_on() -> bool:
    return ss.feature_on("disclosures")


# --- Who may do what ------------------------------------------------------------------------
#
# The two Canvas placements prove who someone is and their role in that
# assignment; Insights remembers the last few in the session. Teachers also
# reach the course's list from Insights in the course (course_navigation).


def remember_launch(cid: int, aid: int, teacher: bool) -> None:
    seen = dict(session.get("ai_launch") or {})
    seen.pop(_key(cid, aid), None)
    seen[_key(cid, aid)] = "teacher" if teacher else "student"
    session["ai_launch"] = dict(list(seen.items())[-LAUNCHES_KEPT:])
    if teacher:
        courses = dict(session.get("courses") or {})
        courses.setdefault(str(cid), {"title": "", "label": ""})
        session["courses"] = dict(list(courses.items())[-5:])


def _role(cid: int, aid: int | None = None) -> str:
    """'teacher' for someone who opened Insights in this course (or this
    assignment's edit page) as a teacher, 'student' for a student who opened
    this assignment, '' otherwise."""
    if not session.get("user"):
        return ""
    seen = session.get("ai_launch") or {}
    if aid is not None and seen.get(_key(cid, aid)):
        return seen[_key(cid, aid)]
    if str(cid) in (session.get("courses") or {}) and not session.get("student"):
        return "teacher"
    return ""


def _guard(fn, need_on: bool = True):
    def wrapper(*args, **kwargs):
        from .desk import _csrf_ok
        from .oauth import clear_token

        if need_on and not is_on():
            return jsonify({"error": "off", "message": "AI use disclosures are switched off for the school."}), 404
        if request.method != "GET" and not _csrf_ok():
            return jsonify({"error": "csrf", "message": "Reload the page and try again."}), 400
        try:
            return fn(*args, **kwargs)
        except Refusal as e:
            return jsonify({"error": "refused", "message": e.message}), e.status
        except CanvasAuthError:
            clear_token()
            session["go"] = request.referrer or url_for("home.page")
            return jsonify({"error": "reauth", "message": "Canvas needs you to sign in again.",
                            "reauth_url": url_for("oauth.start", next="go")}), 401
        except CanvasPermissionError:
            return jsonify({"error": "canvas", "message": "Canvas didn't let your account do that."}), 403
        except CanvasError:
            return jsonify({"error": "canvas", "message": "Canvas didn't respond as expected. Try again in a minute."}), 502
        except StoreError as e:
            current_app.logger.error("disclosures: %s", e)
            return jsonify({"error": "store", "message": "Couldn't save just now. Try again in a minute."}), 503

    wrapper.__name__ = fn.__name__
    return wrapper


def _guard_any(fn):
    """The same, for other parts of the assignment's page (What's expected),
    which have their own switches."""
    return _guard(fn, need_on=False)


# --- Requiring it ---------------------------------------------------------------------------


def requirement(cid: int, aid: int) -> dict:
    return _store().get(REQUIRED, _key(cid, aid)) or {}


def set_required(cid: int, aid: int, on: bool, name: str = "", auto_remind: bool | None = None) -> dict:
    me = _me()
    d = _store().get(REQUIRED, _key(cid, aid)) or {"course_id": cid, "assignment_id": aid}
    d.pop("id", None)
    d.update(required=bool(on), by_id=me["id"], by=me["name"], at=_now())
    if name:
        d["name"] = name[:200]
    if auto_remind is not None:
        d["auto_remind"] = bool(auto_remind)
    d.setdefault("auto_remind", True)
    _store().put(REQUIRED, _key(cid, aid), d)
    return d


# --- A student's disclosure -------------------------------------------------------------------


def _clean(body: dict) -> dict:
    no_ai = bool(body.get("no_ai"))
    tools = []
    for row in (body.get("tools") or [])[:MAX_TOOLS]:
        if not isinstance(row, dict):
            continue
        tool, use, link = (str(row.get(k) or "").strip() for k in ("tool", "use", "link"))
        if not (tool or use or link):
            continue
        if not tool or not use:
            raise Refusal(400, "For each AI tool, say which tool and what you used it for.")
        if link and not re.match(r"^https?://\S+$", link):
            raise Refusal(400, "A link should start with https://.")
        tools.append({"tool": tool[:80], "use": use[:1000], "link": link[:500]})
    if no_ai and tools:
        raise Refusal(400, "Choose either “no AI tools” or the tools you used, not both.")
    if not no_ai and not tools:
        raise Refusal(400, "Tick “no AI tools”, or add at least one tool you used.")
    signature = str(body.get("signature") or "").strip()[:120]
    if not signature:
        raise Refusal(400, "Type your name to sign.")
    return {"no_ai": no_ai, "tools": tools, "signature": signature}


def comment_text(d: dict, f: dict | None = None, updated: bool = False) -> str:
    """The disclosure as a plain-text submission comment, in the form's words."""
    f = f or form()
    lines = [f"--- {f['title'].upper()}{' (updated)' if updated else ''} ---"]
    if d["no_ai"]:
        lines.append("[x] " + f["none_label"])
    else:
        lines.append("[x] " + f["used_label"])
        for t in d["tools"]:
            lines += ["", f"{f['tool_label']}: {t['tool']}", f"{f['use_label']}: {t['use']}"]
            if t.get("link"):
                lines.append(f"{f['link_label']}: {t['link']}")
    lines += ["", f["coverage"], "", f"Signed: {d['signature']}   Date: {d['signed_on']}"]
    return "\n".join(lines)


def _my_submission(client: CanvasClient, cid: int, aid: int) -> dict:
    subs = client.get_all(f"/courses/{cid}/students/submissions",
                          {"student_ids[]": ["self"], "assignment_ids[]": [aid]})
    return subs[0] if subs else {}


def _submitted(sub: dict) -> bool:
    return bool(sub.get("submitted_at")) or sub.get("workflow_state") in ("submitted", "pending_review")


def _graded(sub: dict) -> bool:
    return sub.get("workflow_state") == "graded" and (sub.get("grade") is not None or sub.get("score") is not None)


def note_missing(cid: int, aid: int, sid: int, name: str, assignment: str, submitted_at: str, email: str = "") -> None:
    """Remember that this student submitted without a disclosure (for the
    morning reminder and their Home), unless they've filled one in."""
    if _store().get(DISCLOSURES, _key(cid, aid, sid)):
        return
    key = _key(cid, aid, sid)
    old = _store().get(PENDING, key) or {}
    if old.get("submitted_at") == submitted_at and (old.get("email") or not email):
        return
    _store().put(PENDING, key, {**old, "course_id": cid, "assignment_id": aid, "student_id": sid,
                                "student_name": name or old.get("student_name", ""), "assignment": assignment or old.get("assignment", ""),
                                "submitted_at": submitted_at or old.get("submitted_at") or _now(),
                                "email": email or old.get("email", ""), "seen_at": _now()})


@bp.route("/ai-disclosure/<int:cid>/<int:aid>")
def page(cid, aid):
    """The page inside Canvas's assignment page (or edit page)."""
    from . import expected
    from .desk import csrf_token

    wx = expected.any_on()
    if not is_on() and not wx:
        return render_template("ai_disclosure.html", off=True, wx=False, csrf="", cid=cid, aid=aid, role="")
    role = _role(cid, aid)
    if not role:
        return render_template("message.html", title="Open this from the assignment in Canvas",
                               message="Reload the assignment page in Canvas."), 401
    return render_template("ai_disclosure.html", off=not is_on(), wx=wx, csrf=csrf_token(), cid=cid, aid=aid, role=role,
                           edit=request.args.get("edit") == "1")


@bp.route("/api/ai-disclosure/<int:cid>/<int:aid>", methods=["GET", "POST"])
@_guard
def mine(cid, aid):
    role = _role(cid, aid)
    if not role:
        raise Refusal(401, "Reload the assignment page in Canvas.")
    req = requirement(cid, aid)
    if role == "teacher":
        return jsonify({"role": "teacher", "required": bool(req.get("required")), "auto_remind": req.get("auto_remind", True),
                        "summary": summary(cid, aid) if req.get("required") else None,
                        "course_link": url_for("web.course", course_id=cid) + "#disclosures"})
    me = _me()
    doc = _store().get(DISCLOSURES, _key(cid, aid, me["id"]))
    if request.method == "GET":
        if not req.get("required") and not doc:
            return jsonify({"role": "student", "required": False})
        client = _client()
        sub = _my_submission(client, cid, aid)
        if _submitted(sub) and not doc and req.get("required"):
            note_missing(cid, aid, me["id"], me["name"], req.get("name", ""), sub.get("submitted_at") or "", me["email"])
        return jsonify({"role": "student", "required": bool(req.get("required")), "form": form(), "mine": doc,
                        "submitted": _submitted(sub), "locked": _graded(sub), "name": me["name"]})

    if not req.get("required") and not doc:
        raise Refusal(400, "This assignment doesn't ask for an AI use disclosure.")
    client = _client()
    sub = _my_submission(client, cid, aid)
    if _graded(sub):
        raise Refusal(409, "Your teacher has graded this, so the disclosure can't change now. Ask them if something needs correcting.")
    clean = _clean(request.get_json(silent=True) or {})
    today = datetime.now(_tz()).date()
    d = {**clean, "course_id": cid, "assignment_id": aid, "assignment": req.get("name", ""), "student_id": me["id"],
         "student_name": me["name"], "signed_on": f"{today:%b} {today.day}, {today.year}", "at": _now(),
         "versions": int((doc or {}).get("versions", 0)) + 1, "first_at": (doc or {}).get("first_at") or _now()}
    # The copy for SpeedGrader, from the student's own Canvas account.
    try:
        client.put(f"/courses/{cid}/assignments/{aid}/submissions/self",
                   {"comment[text_comment]": comment_text(d, updated=bool(doc))})
        d["comment_at"] = _now()
        d.pop("comment_error", None)
    except (CanvasPermissionError, CanvasError) as e:
        current_app.logger.warning("disclosure comment for %s/%s: %s", cid, aid, e)
        d["comment_error"] = "Canvas didn't take the copy for SpeedGrader"
    _store().put(DISCLOSURES, _key(cid, aid, me["id"]), d)
    try:
        _store().delete(PENDING, _key(cid, aid, me["id"]))
    except StoreError:
        pass
    return jsonify({"role": "student", "required": bool(req.get("required")), "form": form(), "mine": d,
                    "submitted": _submitted(sub), "locked": False, "name": me["name"]})


@bp.route("/api/ai-disclosure/<int:cid>/<int:aid>/require", methods=["POST"])
@_guard
def require(cid, aid):
    if _role(cid, aid) != "teacher":
        raise Refusal(403, "Only the course's teachers can change this.")
    body = request.get_json(silent=True) or {}
    name = str(body.get("name") or "")
    if not name:
        try:
            found = _client().get_all(f"/courses/{cid}/assignments", {"assignment_ids[]": [aid]})
            name = next((a.get("name", "") for a in found if int(a.get("id") or 0) == aid), "")
        except (CanvasError, CanvasPermissionError):
            name = ""
    doc = set_required(cid, aid, bool(body.get("required")), name,
                       None if "auto_remind" not in body else bool(body.get("auto_remind")))
    return jsonify({"required": doc["required"], "auto_remind": doc.get("auto_remind", True)})


# --- For the course's teachers ---------------------------------------------------------------


def _roster(client: CanvasClient, cid: int) -> list[dict]:
    people = {}
    for e in client.get_all(f"/courses/{cid}/enrollments", {"type[]": ["StudentEnrollment"], "state[]": ["active"]}):
        u = e.get("user") or {}
        uid = int(e.get("user_id") or u.get("id") or 0)
        if uid and uid not in people:
            people[uid] = {"id": uid, "name": u.get("name") or u.get("sortable_name") or str(uid),
                           "sortable_name": u.get("sortable_name") or u.get("name") or ""}
    return sorted(people.values(), key=lambda p: p["sortable_name"].lower())


def summary(cid: int, aid: int) -> dict:
    """Counts only, from what Insights keeps (for the edit page's switch)."""
    docs = _store().query(DISCLOSURES, "course_id", "==", cid)
    mine = [d for d in docs if d.get("assignment_id") == aid]
    return {"disclosed": len(mine), "used_ai": sum(1 for d in mine if not d.get("no_ai"))}


@bp.route("/api/courses/<int:cid>/ai-disclosures")
@_guard
def course_view(cid):
    if _role(cid) != "teacher":
        raise Refusal(401, "Open Insights from this course's navigation in Canvas.")
    client = _client()
    assignments = [a for a in client.get_all(f"/courses/{cid}/assignments", {"order_by": "due_at"})
                   if a.get("published", True)]
    reqs = {int(d["assignment_id"]): d for d in _store().query(REQUIRED, "course_id", "==", cid) if d.get("required")}
    names = {int(a["id"]): a.get("name", "") for a in assignments}
    for aid, d in reqs.items():   # keep names current
        if names.get(aid) and d.get("name") != names[aid]:
            set_required(cid, aid, True, names[aid])
    out = {"form": form(), "auto_reminders": bool(ss.school().ai_reminders), "assignments": [
        {"id": int(a["id"]), "name": a.get("name", ""), "due_at": a.get("due_at"), "required": int(a["id"]) in reqs,
         "auto_remind": reqs.get(int(a["id"]), {}).get("auto_remind", True), "link": a.get("html_url") or _canvas_link(cid, int(a["id"]))}
        for a in assignments], "required": []}
    if not reqs:
        return jsonify(out)
    roster = _roster(client, cid)
    subs = client.get_all(f"/courses/{cid}/students/submissions",
                          {"student_ids[]": ["all"], "assignment_ids[]": list(reqs)})
    by = {(int(s.get("assignment_id") or 0), int(s.get("user_id") or 0)): s for s in subs}
    docs = {(int(d["assignment_id"]), int(d["student_id"])): d for d in _store().query(DISCLOSURES, "course_id", "==", cid)}
    pend = {(int(d["assignment_id"]), int(d["student_id"])): d for d in _store().query(PENDING, "course_id", "==", cid)}
    for aid in [int(a["id"]) for a in assignments if int(a["id"]) in reqs]:
        rows = []
        for p in roster:
            s = by.get((aid, p["id"]), {})
            d = docs.get((aid, p["id"]))
            state = "disclosed" if d else ("missing" if _submitted(s) else "not_submitted")
            if state == "missing":
                note_missing(cid, aid, p["id"], p["name"], names.get(aid, ""), s.get("submitted_at") or "",
                             (_store().get("people", str(p["id"])) or {}).get("email", ""))
            rows.append({"id": p["id"], "name": p["name"], "state": state, "submitted_at": s.get("submitted_at"),
                         "reminded_at": (pend.get((aid, p["id"])) or {}).get("reminded_at"),
                         "disclosure": {k: d.get(k) for k in ("no_ai", "tools", "signature", "signed_on", "at", "versions", "comment_at")} if d else None})
        out["required"].append({"id": aid, "name": names.get(aid, ""), "link": _canvas_link(cid, aid),
                                "auto_remind": reqs[aid].get("auto_remind", True), "rows": rows,
                                "counts": {k: sum(1 for r in rows if r["state"] == k) for k in ("disclosed", "missing", "not_submitted")}
                                | {"used_ai": sum(1 for r in rows if r["disclosure"] and not r["disclosure"]["no_ai"])}})
    return jsonify(out)


@bp.route("/api/courses/<int:cid>/ai-disclosures/require", methods=["POST"])
@_guard
def course_require(cid):
    if _role(cid) != "teacher":
        raise Refusal(401, "Open Insights from this course's navigation in Canvas.")
    body = request.get_json(silent=True) or {}
    ids = [int(i) for i in (body.get("assignment_ids") or []) if str(i).isdigit()][:200]
    if not ids:
        raise Refusal(400, "Choose an assignment.")
    names = {int(k): str(v) for k, v in (body.get("names") or {}).items() if str(k).isdigit()}
    on = bool(body.get("required"))
    for aid in ids:
        set_required(cid, aid, on, names.get(aid, ""), None if "auto_remind" not in body else bool(body.get("auto_remind")))
    return jsonify({"ok": True, "count": len(ids)})


def reminder(f: dict, assignment: str, link: str, teacher: str) -> tuple[str, str]:
    subject = f"{f['title']} needed: {assignment}"[:200]
    body = (f"You've submitted {assignment}, but there's no {lower_first(f['title'])} for it yet.\n\n"
            f"Open the assignment in Canvas and fill it in at the bottom of the page: {link}\n\n"
            f"{f['coverage']}" + (f"\n\n{teacher}" if teacher else ""))
    return subject, body


@bp.route("/api/courses/<int:cid>/ai-disclosures/remind", methods=["POST"])
@_guard
def remind(cid):
    """Preview the message; with confirm, send it as a Canvas message from
    this teacher to each student (one message each, so replies are private)."""
    from .notify import send

    if _role(cid) != "teacher":
        raise Refusal(401, "Open Insights from this course's navigation in Canvas.")
    body = request.get_json(silent=True) or {}
    aid = int(body.get("assignment_id") or 0)
    req = requirement(cid, aid)
    if not req.get("required"):
        raise Refusal(400, "This assignment doesn't ask for an AI use disclosure.")
    ids = [int(i) for i in (body.get("student_ids") or []) if str(i).isdigit()][:200]
    if not ids:
        raise Refusal(400, "Choose who to remind.")
    ids = [i for i in ids if not _store().get(DISCLOSURES, _key(cid, aid, i))]
    subject, text = reminder(form(), req.get("name") or "this assignment", _canvas_link(cid, aid), _me()["name"])
    if not body.get("confirm"):
        return jsonify({"subject": subject, "body": text, "count": len(ids)})
    if not send(_client(), [str(i) for i in ids], subject, text, course_id=cid, bulk=True):
        raise Refusal(502, "Canvas didn't send the message. Try again in a minute.")
    for sid in ids:   # so the morning email doesn't follow a reminder just sent
        key = _key(cid, aid, sid)
        old = _store().get(PENDING, key) or {"course_id": cid, "assignment_id": aid, "student_id": sid,
                                              "assignment": req.get("name", ""), "seen_at": _now()}
        old.pop("id", None)
        _store().put(PENDING, key, {**old, "reminded_at": _now(), "reminded_by": _me()["name"]})
    return jsonify({"sent": len(ids), "of": len(ids)})


# --- On students' Home, and the morning reminder ------------------------------------------------


def home_items() -> list[dict]:
    """A student's assignments submitted without the disclosure they need."""
    if not is_on() or not session.get("student"):
        return []
    try:
        me = _me()["id"]
        f = form()
        return [{"area": "ai_disclosure", "kind": "student", "href": _canvas_link(int(d["course_id"]), int(d["assignment_id"])),
                 "title": f"Fill in your {lower_first(f['title'])}: {d.get('assignment') or 'an assignment'}",
                 "detail": "You've submitted it; the form is at the bottom of the assignment page in Canvas.", "urgent": True}
                for d in _store().query(PENDING, "student_id", "==", me)
                if d.get("submitted_at") and requirement(int(d["course_id"]), int(d["assignment_id"])).get("required")
                and not _store().get(DISCLOSURES, _key(d["course_id"], d["assignment_id"], me))]
    except StoreError:
        return []


def morning_reminders(store, settings, now: datetime | None = None) -> list[dict]:
    """The nightly job's emails: one per student Insights saw submit without
    a disclosure before today, if the school allows messages to students and
    the assignment's teacher left automatic reminders on. Each student is
    reminded once per assignment; the teacher can remind again by hand."""
    s = ss.school()
    if not (ss.feature_on("disclosures") and s.ai_reminders and s.student_messages):
        return []
    now = now or datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=6)
    f = form()
    out = []
    for d in store.all(PENDING):
        if d.get("reminded_at") or not d.get("email"):
            continue
        try:
            when = datetime.fromisoformat(str(d.get("submitted_at") or d.get("seen_at")).replace("Z", "+00:00"))
        except ValueError:
            continue
        if when > cutoff:
            continue
        cid, aid, sid = int(d["course_id"]), int(d["assignment_id"]), int(d["student_id"])
        req = store.get(REQUIRED, _key(cid, aid)) or {}
        if not req.get("required") or not req.get("auto_remind", True) or store.get(DISCLOSURES, _key(cid, aid, sid)):
            continue
        link = settings.canvas_base_url.rstrip("/") + f"/courses/{cid}/assignments/{aid}"
        subject, body = reminder(f, d.get("assignment") or req.get("name") or "an assignment", link, "")
        out.append({"key": _key(cid, aid, sid), "to": d["email"], "to_id": sid, "subject": subject, "body": body})
    return out
