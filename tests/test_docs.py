"""Every link between the repository's documents points somewhere real, so
the docs stay easy to follow as they change."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = [p for p in [*ROOT.glob("*.md"), *(ROOT / "docs").rglob("*.md")]]
LINK = re.compile(r"\]\(([^)\s]+)\)")


def anchors(path: Path) -> set[str]:
    out = set()
    in_code = False
    for line in path.read_text().splitlines():
        if line.startswith("```"):
            in_code = not in_code
        if in_code:
            continue
        m = re.match(r"^#{1,6} (.+)", line)
        if m:  # GitHub's rule: lowercase, drop punctuation, spaces to hyphens
            out.add(re.sub(r"[^\w\- ]", "", m.group(1).strip().lower()).replace(" ", "-"))
    return out


def test_links_between_documents_resolve():
    broken = []
    for doc in DOCS:
        for target in LINK.findall(doc.read_text()):
            if re.match(r"^[a-z]+:", target):
                continue  # a web address
            file, _, anchor = target.partition("#")
            dest = (doc.parent / file).resolve() if file else doc
            if not dest.exists():
                broken.append(f"{doc.relative_to(ROOT)} → {target}")
            elif anchor and dest.suffix == ".md" and anchor not in anchors(dest):
                broken.append(f"{doc.relative_to(ROOT)} → {target} (no such heading)")
    assert not broken, "Broken links:\n" + "\n".join(broken)


def test_unreleased_changes_are_signed():
    """Each change not yet released says who made it, like *(Tim)*."""
    import re

    text = (ROOT / "CHANGELOG.md").read_text()
    m = re.search(r"^## Unreleased\n(.*?)(?=^##+ )", text, re.S | re.M)  # up to Upgrading or the next release
    if not m:
        return
    entries = re.split(r"\n(?=- )", m.group(1).strip())
    unsigned = [e.splitlines()[0] for e in entries if e.startswith("- ") and not re.search(r"\*\([A-Z][^)]*\)\*\s*$", e)]
    assert not unsigned, "Sign these CHANGELOG entries with who made them, like *(Tim)*: " + "; ".join(unsigned)
