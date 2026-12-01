"""Canvas OAuth2: gets a token to read Canvas *as the signed-in teacher*.

The LTI launch proves who the person is; this token is what lets the tool read
the course through the Canvas API, with exactly that person's permissions.
The token lives only in the person's own (encrypted) session cookie.
"""

from __future__ import annotations

import time
from urllib.parse import urlencode

from flask import Blueprint, abort, current_app, redirect, render_template, request, session, url_for


bp = Blueprint("oauth", __name__, url_prefix="/oauth")

STATE_MAX_AGE = 900
REFRESH_MARGIN = 120  # refresh this many seconds before expiry


def _settings():
    return current_app.config["SETTINGS"]


def _http():
    return current_app.extensions["http"]


def _store(token: dict) -> None:
    session["tok"] = current_app.extensions["token_box"].seal(token)


def clear_token() -> None:
    session.pop("tok", None)


def _token_request(data: dict) -> dict | None:
    s = _settings()
    resp = _http().post(
        f"{s.canvas_base_url}/login/oauth2/token",
        data={"client_id": s.api_client_id, "client_secret": s.api_client_secret, **data},
        timeout=15,
    )
    if resp.status_code != 200:
        current_app.logger.warning("Canvas token request failed: HTTP %s", resp.status_code)
        return None
    return resp.json()


def current_token() -> str | None:
    """The signed-in teacher's Canvas access token, refreshed if near expiry."""
    tok = current_app.extensions["token_box"].open(session.get("tok"))
    user = session.get("user") or {}
    if not tok or tok.get("canvas_user_id") != user.get("canvas_user_id"):
        return None
    if tok.get("expires_at", 0) - REFRESH_MARGIN > time.time():
        return tok["access_token"]
    if not tok.get("refresh_token"):
        clear_token()
        return None
    fresh = _token_request({"grant_type": "refresh_token", "refresh_token": tok["refresh_token"]})
    if not fresh or "access_token" not in fresh:
        clear_token()
        return None
    tok["access_token"] = fresh["access_token"]
    tok["expires_at"] = time.time() + int(fresh.get("expires_in", 3600))
    _store(tok)
    return tok["access_token"]


@bp.route("/start")
def start():
    s = _settings()
    user = session.get("user")
    course = request.args.get("course", "")
    if request.args.get("next") == "support" and user and session.get("support"):
        course = "support"
    elif request.args.get("next") in ("desk", "curriculum", "planner", "evals", "home", "recovery", "counseling", "eap", "go") and user and session.get("desk"):
        course = request.args["next"]
    elif not user or course not in session.get("courses", {}):
        return render_template(
            "message.html",
            title="Open Insights from Canvas",
            message="Your session has ended. Open Insights again from the course navigation in Canvas.",
        ), 401

    # No per-browser binding is needed here: the callback only accepts a
    # token whose Canvas user is the person who launched, which already stops
    # someone from planting their own Canvas account in another session.
    state = current_app.extensions["state_signer"].dumps({"u": user["canvas_user_id"], "c": course})
    query = {
        "client_id": s.api_client_id,
        "response_type": "code",
        "redirect_uri": s.oauth_redirect_url,
        "state": state,
    }
    if s.api_scopes:
        query["scope"] = " ".join(s.api_scopes)
    return redirect(f"{s.canvas_base_url}/login/oauth2/auth?{urlencode(query)}")


@bp.route("/callback")
def callback():
    s = _settings()
    st = current_app.extensions["state_signer"].loads(request.args.get("state", ""), max_age=STATE_MAX_AGE)
    user = session.get("user") or {}
    if st is None:
        current_app.logger.warning("oauth callback: state invalid or expired")
        return render_template(
            "message.html",
            title="Couldn't connect to Canvas",
            message="The sign-in link expired. Open Insights again from Canvas.",
        ), 400
    if not user:
        current_app.logger.warning("oauth callback: no session cookie")
        return render_template(
            "message.html",
            title="Your browser blocked Insights' cookie",
            message="Canvas sent you back, but the browser didn't return Insights' sign-in cookie. "
            "Allow cookies for this site (including in Canvas), then open Insights again from Canvas.",
        ), 400
    if st.get("u") != user.get("canvas_user_id"):
        current_app.logger.warning("oauth callback: state is for a different user")
        return render_template(
            "message.html",
            title="Couldn't connect to Canvas",
            message="This sign-in was started by a different Canvas account. Open Insights again from Canvas.",
        ), 400

    if request.args.get("error"):
        return render_template(
            "message.html",
            title="Insights needs permission to read this course",
            message="Canvas asks once whether Insights may read courses as you. "
            "It can only see what you can already see in Canvas. "
            "Open Insights again from Canvas and choose Authorize to continue.",
        ), 403

    code = request.args.get("code")
    if not code:
        abort(400)
    tok = _token_request(
        {"grant_type": "authorization_code", "code": code, "redirect_uri": s.oauth_redirect_url}
    )
    if not tok or "access_token" not in tok:
        return render_template(
            "message.html",
            title="Couldn't connect to Canvas",
            message="Canvas did not issue a token. Check the API developer key settings (see the setup guide).",
        ), 502

    # The Canvas account that authorized must be the person who launched.
    token_user = str((tok.get("user") or {}).get("id", ""))
    if token_user != user.get("canvas_user_id"):
        clear_token()
        return render_template(
            "message.html",
            title="Signed in as someone else",
            message="Canvas authorized a different account than the one that opened Insights. "
            "Sign out of Canvas in this browser, sign back in as yourself, and open Insights again.",
        ), 403

    _store(
        {
            "canvas_user_id": token_user,
            "access_token": tok["access_token"],
            "refresh_token": tok.get("refresh_token"),
            "expires_at": time.time() + int(tok.get("expires_in", 3600)),
        }
    )
    session["authed_at"] = time.time()
    if st["c"] == "support":
        return redirect(url_for("support.page"))
    if st["c"] == "desk":
        return redirect(url_for("desk.page"))
    if st["c"] == "curriculum":
        return redirect(url_for("curriculum.page"))
    if st["c"] == "planner":
        return redirect(url_for("planner.page"))
    if st["c"] == "go":  # a shared link, after signing in
        from .share import safe_path

        return redirect(safe_path(session.pop("go", "")) or url_for("home.page"))
    if st["c"] == "home":  # only a launch signs in on its way Home
        return redirect(url_for("home.page", launch=1))
    if st["c"] in ("recovery", "counseling", "eap"):
        return redirect(url_for(st["c"] + ".page"))
    if st["c"] == "evals":
        return redirect(url_for("evals.page"))
    return redirect(url_for("web.course", course_id=st["c"]))
