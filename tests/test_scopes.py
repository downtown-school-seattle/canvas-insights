"""The Canvas API scopes in the setup guide and deploy/env.example.yaml
cover every Canvas call Insights makes, so a school that enforces scopes
isn't left with a feature that quietly fails."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CALL = re.compile(r"\.(get_all|get|post|put|delete)\(\s*f?\"(/[^\"?]+)")


def _shape(path: str) -> str:
    """/courses/{course['id']}/assignments -> /courses/:/assignments"""
    path = re.sub(r"\{[^}]*\}", ":", path)
    path = re.sub(r"/:[a-z_]+", "/:", path)
    return re.sub(r"/self(?=/|$)", "/:", path)


def calls() -> set[tuple[str, str]]:
    out = set()
    for f in (ROOT / "insights").glob("*.py"):
        for m in CALL.finditer(f.read_text()):
            verb = {"get_all": "GET", "get": "GET"}.get(m.group(1), m.group(1).upper())
            out.add((verb, _shape(m.group(2))))
    return out


def scopes(text: str) -> set[tuple[str, str]]:
    return {(m.group(1), _shape(m.group(2))) for m in re.finditer(r"url:(GET|POST|PUT|DELETE)\|/api/v1(/[^\s`]+)", text)}


def test_every_canvas_call_has_a_scope():
    made = calls()
    assert made, "found no Canvas calls; has the client changed?"
    for doc in ("docs/SETUP.md", "deploy/env.example.yaml"):
        listed = scopes((ROOT / doc).read_text())
        missing = sorted(made - listed)
        assert not missing, f"{doc} has no scope for {missing}"
