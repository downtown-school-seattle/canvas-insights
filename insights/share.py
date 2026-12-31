"""Links to a page in Insights that open inside Canvas.

Insights runs in a frame inside Canvas, so the address bar only ever shows
Canvas's link to the tool, never the page inside it. A shared link instead
points at that Canvas link with a launch_url Canvas passes on as the LTI
launch's target, carrying the page to open:

  https://canvas/accounts/1/external_tools/123?launch_type=global_navigation
      &launch_url=https://insights/lti/launch?view=support&go=/students%232003

The person who opens it signs in through Canvas as usual, and sees the page
only if they could already open it themselves.

Insights learns the account and tool IDs from launches (the canvas_tool_id
custom field); an admin can paste the link instead (Settings > Insights
admins), which also covers a developer key that doesn't send the field yet.
"""

from __future__ import annotations

import re
from urllib.parse import parse_qs, quote, urlparse

from flask import current_app

from .settings_store import school as school_settings
from .store import StoreError

META, DOC = "app_meta", "canvas_link"
# Pages a shared link can open: the first part of the path.
PAGES = {"home", "requests", "students", "support", "recovery", "eap", "planner", "curriculum", "evals",
         "counseling", "settings", "usage", "admin-tools", "lifecycle", "admits", "retention", "advisory", "summer", "signatures", "class-calendars", "signin"}


def parse_canvas_link(url: str) -> dict | None:
    m = re.search(r"/accounts/(\d+)/external_tools/(\d+)", url or "")
    return {"account_id": m.group(1), "tool_id": m.group(2)} if m else None


def safe_path(path: str) -> str:
    """A page in Insights, or "" for anything else (another site, an API...)."""
    path = (path or "").strip()
    if not path.startswith("/") or path.startswith("//") or "\\" in path or any(ord(c) < 32 for c in path):
        return ""
    first = re.split(r"[/?#]", path[1:], maxsplit=1)[0]
    return path[:500] if first in PAGES else ""


def destination(target_link_uri: str) -> str:
    """The page a shared link asked for, from the launch's target."""
    try:
        go = (parse_qs(urlparse(target_link_uri).query).get("go") or [""])[0]
    except ValueError:
        return ""
    return safe_path(go)


def remember_tool(custom: dict) -> None:
    """Keep the account and tool IDs from a menu launch, for building links."""
    raw = str(custom.get("canvas_tool_id") or "").strip()
    account = str(custom.get("canvas_root_account_id") or "").strip()
    if not raw.isdigit() or not account.isdigit():
        return
    found = {"account_id": account, "tool_id": str(int(raw) % 10**13)}  # global ID -> this Canvas's ID
    try:
        store = current_app.extensions["request_store"]
        if (store.get(META, DOC) or {}) != found:
            store.put(META, DOC, found)
    except StoreError:
        pass


def link_parts() -> dict | None:
    """What the page needs to build a link: the Canvas link up to launch_url=,
    and the launch address up to go=. None when Insights can't tell."""
    ids = parse_canvas_link(school_settings().canvas_link)
    if not ids:
        try:
            ids = current_app.extensions["request_store"].get(META, DOC)
        except StoreError:
            ids = None
    if not ids:
        return None
    s = current_app.config["SETTINGS"]
    from .lti import SUPPORT_VIEW

    return {"canvas": f"{s.canvas_base_url}/accounts/{ids['account_id']}/external_tools/{ids['tool_id']}"
                      f"?launch_type=global_navigation&launch_url=",
            "launch": f"{s.launch_url}?{SUPPORT_VIEW}&go="}


def link_to(path: str) -> str:
    parts = link_parts()
    if not parts or not safe_path(path):
        return ""
    return parts["canvas"] + quote(parts["launch"] + quote(path, safe=""), safe="")
