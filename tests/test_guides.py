"""The how-to guides keep up with the app: every page in the menu has a guide that names it, every menu
path a guide gives is the menu that page is really in, and every guide is listed in the guides index."""

import re
from pathlib import Path

from insights import spa

GUIDES = Path(__file__).resolve().parents[1] / "docs" / "guides"
MENUS = {label: key for key, label in spa.GROUPS.items()}


def _text(p: Path) -> str:
    return re.sub(r"\s+", " ", p.read_text()).replace("&", "and")


def test_every_menu_page_has_a_guide():
    every = " ".join(_text(p) for p in GUIDES.glob("*.md"))
    missing = [text for _key, _group, _endpoint, text, _flag in spa.LINKS if text.replace("&", "and") not in every]
    assert not missing, f"No guide names these pages: {missing}"


def test_menu_paths_in_guides_are_the_real_menus():
    where = {text.replace("&", "and"): group for _key, group, _endpoint, text, _flag in spa.LINKS}
    wrong, checked = [], []
    for p in GUIDES.glob("*.md"):
        for menu, page in re.findall(r"\*\*(\w+) → ([^*]+?)\*\*", _text(p)):
            page = page.strip()
            checked.append(page)
            if menu in MENUS and where.get(page) != MENUS[menu]:
                wrong.append(f"{p.name}: {menu} → {page}")
            if menu == "Academics":
                wrong.append(f"{p.name}: Academics → {page} (that menu is now Courses or Records)")
    assert not wrong, wrong
    assert len(checked) >= 10  # the pattern still finds the guides' menu paths


def test_every_guide_is_in_the_index():
    index = (GUIDES / "README.md").read_text()
    missing = [p.name for p in GUIDES.glob("*.md") if p.name != "README.md" and f"]({p.name})" not in index]
    assert not missing, missing
