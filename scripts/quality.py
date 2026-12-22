"""Quality checks on every demo page, the way someone would see it.

Starts the demo (invented people, a pretend Canvas) on a spare port and opens
each stop of the demo tour at desktop and phone width, then checks:

* **Accessibility** with axe-core: serious or critical problems fail.
* **Errors** in the browser console fail.
* **Phone layout**: a page wider than the phone's screen fails.
* **Overlap**: a page's header or row of views drawn over what follows fails.
* **Screenshots** of each page at both widths are saved, so a reviewer can see
  what changed (CI keeps them with the run).

    python scripts/quality.py out/ [path/to/axe.min.js] [--only scheduler]

--only checks just the stops whose address has those words in it.

axe-core is a test-only download (`npm install axe-core`), never served.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts import demo_tour  # noqa: E402
from scripts.make_tour import serve  # noqa: E402

SIZES = {"desktop": (1280, 900), "phone": (390, 844)}
FAIL_IMPACT = ("serious", "critical")
# Rules this checker can't judge fairly (axe reads colour from the page as
# drawn, and pretend data has no real names to check against).
SKIP_RULES = ["region", "landmark-one-main", "page-has-heading-one"]

# At the top of the page, a page's header and its row of views sit where the
# page puts them: neither may be drawn over what comes after it. (A sticky row
# given position: relative keeps its top offset and slides down over the page.)
COVERS = """() => {
  scrollTo(0, 0);
  const out = [];
  document.querySelectorAll("#main .u-head, #main .u-tabs").forEach((el) => {
    let next = el.nextElementSibling;
    while (next && !next.getBoundingClientRect().height) next = next.nextElementSibling;
    if (!next) return;
    const over = el.getBoundingClientRect().bottom - next.getBoundingClientRect().top;
    if (over > 1) out.push(`.${el.className.split(" ")[0]} is drawn ${Math.round(over)}px over the ${next.tagName.toLowerCase()} after it`);
  });
  return out;
}"""


def check(base: str, out: Path, axe_path: Path, only: str = "") -> list[str]:
    from playwright.sync_api import sync_playwright

    axe = axe_path.read_text(encoding="utf-8")
    problems: list[str] = []
    report = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for stop in demo_tour.stops():
            if only and only not in stop["route"]:
                continue
            for size, (w, h) in SIZES.items():
                ctx = browser.new_context(viewport={"width": w, "height": h})
                page = ctx.new_page()
                errors: list[str] = []
                page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.goto(base + stop["route"])
                page.wait_for_load_state("networkidle")
                page.wait_for_timeout(600)
                # Guides open by themselves on first visits: close them, as a reader would.
                # (Stop it with its own button: the new look draws the panel itself.)
                page.evaluate("document.querySelectorAll('.guide-panel [aria-label=\"Stop the guide\"]').forEach(b => b.click())")
                page.wait_for_timeout(150)
                name = stop["route"].strip("/").replace("/", "-") or "home"
                page.screenshot(path=str(out / f"{name}-{size}.png"), full_page=True)
                page.evaluate(axe)
                result = page.evaluate("async (skip) => (await axe.run(document, { rules: Object.fromEntries(skip.map(r => [r, { enabled: false }])) })).violations",
                                       SKIP_RULES)
                serious = [v for v in result if v.get("impact") in FAIL_IMPACT]
                wide = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
                covers = page.evaluate(COVERS)
                where = f"{stop['route']} ({size})"
                for v in serious:
                    targets = [", ".join(n.get("target", [])) for n in v.get("nodes", [])[:3]]
                    problems.append(f"{where}: {v['id']} ({v['impact']}): {v['help']} — {'; '.join(targets)}")
                for e in errors:
                    problems.append(f"{where}: console error: {e[:200]}")
                for c in covers:
                    problems.append(f"{where}: {c}")
                if size == "phone" and wide > 2:
                    problems.append(f"{where}: {wide}px wider than the phone's screen")
                report.append({"page": where, "violations": [{"id": v["id"], "impact": v["impact"], "nodes": len(v["nodes"])} for v in result],
                               "errors": errors, "overflow": wide})
                ctx.close()
        browser.close()
    (out / "report.json").write_text(json.dumps(report, indent=2))
    return problems


def main() -> int:
    args = sys.argv[1:]
    only = ""
    if "--only" in args:
        i = args.index("--only")
        only = args[i + 1]
        del args[i:i + 2]
    out = Path(args[0] if args else "quality")
    axe = Path(args[1] if len(args) > 1 else "node_modules/axe-core/axe.min.js")
    out.mkdir(parents=True, exist_ok=True)
    server, base = serve()
    try:
        problems = check(base, out, axe, only)
    finally:
        server.shutdown()
    for p in problems:
        print("✗", p)
    print(f"{len(problems)} problem(s); screenshots and report.json in {out}/")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
