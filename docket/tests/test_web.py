"""Rules for the React front end (web/), checked on every build.

The server keeps people's data safe whatever the browser does, but these keep the
front end inside the app's security headers and away from the usual mistakes.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from docket.store import MemoryStore
from docket.tests.test_api import make

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "web" / "src"
DIST = ROOT.parent / "insights" / "static" / "docket"
CODE = sorted(p for p in SRC.rglob("*") if p.suffix in (".ts", ".tsx"))


def test_front_end_source_is_here():
    assert (SRC / "main.tsx").exists() and len(CODE) > 10


@pytest.mark.parametrize("pattern, why", [
    (r"dangerouslySetInnerHTML|\.innerHTML|outerHTML\s*=|insertAdjacentHTML|document\.write",
     "text from people must stay text: let React escape it"),
    (r"\beval\(|new Function\(|setTimeout\(\s*[\"'`]", "the security headers forbid running strings as code"),
    (r"https?://(?!localhost)[a-z0-9.-]+\.[a-z]{2,}", "the app talks only to itself (links people add are data, not code)"),
    (r"\bstyle=\"|<style|<script", "no inline styles or scripts: the security headers block them"),
    (r"injectCSS:\s*true|from \"sonner\"|react-remove-scroll|\b(Dialog|AlertDialog|Select|ScrollArea|NavigationMenu|HoverCard)(Primitive)?\b.*from \"radix-ui\"",
     "these add <style> tags the security headers block: use the native <dialog> in components/ui/dialog.tsx"),
    (r"modal(=\{true\}|\s*:\s*true)", "Radix's modal menus add a <style> tag; menus stay modal={false}"),
    (r"localStorage|sessionStorage|indexedDB|document\.cookie", "nothing about people is kept in the browser"),
    (r"fetch\(\s*[\"'`]", "every call goes through web/src/api.ts to Docket's own API"),
])
def test_front_end_follows_the_rules(pattern, why):
    found = []
    for path in CODE:
        for n, line in enumerate(path.read_text().splitlines(), 1):
            code = line.split("//")[0] if not line.lstrip().startswith(("*", "/*")) else ""
            if "https://" in line or "http://" in line:
                code = line  # a URL contains "//": check the whole line
            if re.search(pattern, code):
                found.append(f"{path.relative_to(ROOT)}:{n}: {line.strip()}")
    assert not found, why + "\n" + "\n".join(found)


# Each package runs with the app's access, so the list is short and IT approves changes
# to it (see CLAUDE.md). Why each one is here:
PACKAGES = {
    "react": "the page", "react-dom": "the page",
    "radix-ui": "accessible menus, popovers, tooltips, tabs and switches (shadcn's base)",
    "class-variance-authority": "shadcn's button and badge variants",
    "clsx": "joining class names", "tailwind-merge": "joining Tailwind class names",
    "lucide-react": "icons, drawn as inline SVG",
    "cmdk": "the Ctrl+K command palette and searchable pickers",
    "react-day-picker": "the date picker's calendar",
    "@dnd-kit/core": "drag and drop for lists, boards and the calendar, with touch support",
    "@tiptap/react": "the rich text editor", "@tiptap/pm": "the rich text editor's engine",
    "@tiptap/starter-kit": "basic formatting", "@tiptap/extension-list": "checklists in text",
    "@tiptap/extension-mention": "@mentions", "@tiptap/extensions": "the editor's placeholder",
    "@fontsource-variable/public-sans": "Insights' typeface for text, served from this app (no outside font host)",
    "@fontsource-variable/source-serif-4": "Insights' typeface for titles, served from this app",
}
BUILD_TOOLS = {"@types/react", "@types/react-dom", "esbuild", "typescript", "tailwindcss", "@tailwindcss/cli"}


def test_only_known_packages():
    pkg = json.loads((ROOT / "web" / "package.json").read_text())
    assert set(pkg["dependencies"]) <= set(PACKAGES), "a new package needs IT's approval: say why in the PR and add it here"
    assert set(pkg["devDependencies"]) <= BUILD_TOOLS
    for name, version in {**pkg["dependencies"], **pkg["devDependencies"]}.items():
        assert re.fullmatch(r"\d+\.\d+\.\d+", version), f"{name} must be pinned to one exact version"
    lock = json.loads((ROOT / "web" / "package-lock.json").read_text())
    for where, entry in lock["packages"].items():
        if where and entry.get("inBundle"):
            # Shipped inside its parent's download, which the parent's fingerprint covers.
            parent = where.rsplit("/node_modules/", 1)[0]
            assert lock["packages"][parent].get("integrity", "").startswith("sha512-"), where
        elif where:
            assert entry.get("integrity", "").startswith("sha512-"), f"{where} has no fingerprint in the lock file"
            assert entry.get("resolved", "").startswith("https://registry.npmjs.org/"), where


@pytest.mark.skipif(not (DIST / "manifest.json").exists(), reason="front end not built here (the container build does it)")
def test_built_page_loads_only_this_apps_files():
    manifest = json.loads((DIST / "manifest.json").read_text())
    c = make(MemoryStore(), "someone@school.org")
    page = c.get("/").get_data(as_text=True)
    for f in (manifest["js"], manifest["css"]):
        r = c.c.get(f"/static/docket/{f}")
        assert r.status_code == 200 and len(r.data) > 1000
    loaded = [u for u in re.findall(r'(?:src|href)="([^"]+)"', page) if "favicon" not in u]
    assert loaded == [f"/static/docket/{manifest['css']}", f"/static/docket/{manifest['js']}"]


def test_menus_open_inside_the_window_theyre_in():
    """The browser draws an open <dialog> over the rest of the page, so a menu put on the
    page itself opens behind the window it belongs to and can't be used."""
    menus = (SRC / "components" / "ui" / "menus.tsx").read_text()
    opened = re.findall(r"<\w+\.Portal\b[^>]*>", menus)
    assert len(opened) >= 4 and all("container={" in tag for tag in opened)  # menus, submenus, popovers, tooltips
    assert not [p.name for p in CODE if p.name != "menus.tsx" and ".Portal" in p.read_text()]
