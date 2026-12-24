"""The Python packages a build installs are exact and checked: every package
in requirements.in is pinned in requirements.txt, inside the versions
requirements.in accepts, with hashes."""

import re
from pathlib import Path

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

ROOT = Path(__file__).resolve().parent.parent


def _locked() -> dict[str, tuple[str, list[str]]]:
    text = (ROOT / "requirements.txt").read_text()
    out = {}
    for block in re.split(r"\n(?=[a-z0-9])", text, flags=re.I):
        m = re.match(r"([A-Za-z0-9_.-]+)==([^\s\\]+)", block)
        if m:
            out[canonicalize_name(m.group(1))] = (m.group(2), re.findall(r"--hash=sha256:[0-9a-f]{64}", block))
    return out


def test_every_package_is_pinned_with_hashes():
    locked = _locked()
    assert locked, "requirements.txt should list exact versions"
    for name, (version, hashes) in locked.items():
        assert hashes, f"{name} {version} has no hash: re-make requirements.txt (see requirements.in)"


def test_the_lock_matches_requirements_in():
    locked = _locked()
    for line in (ROOT / "requirements.in").read_text().splitlines():
        line = line.split("#")[0].strip()
        if not line:
            continue
        req = Requirement(line)
        name = canonicalize_name(req.name)
        assert name in locked, f"{req.name} is in requirements.in but not requirements.txt: run pip-compile (see requirements.in)"
        assert req.specifier.contains(locked[name][0], prereleases=True), \
            f"requirements.txt has {req.name} {locked[name][0]}, outside {req.specifier}: run pip-compile"


def test_workflows_pin_actions_to_commits():
    for wf in (ROOT / ".github" / "workflows").glob("*.yml"):
        for ref in re.findall(r"uses:\s*([^\s#]+)", wf.read_text()):
            assert re.search(r"@[0-9a-f]{40}$", ref), f"{wf.name}: {ref} should be pinned to a commit, with the version in a comment"
