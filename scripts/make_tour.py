"""Build the screenshot tour: a static site of the demo's main pages.

    python scripts/make_tour.py [out_dir]     # default: site/

Starts the demo (invented people, a pretend Canvas) on a spare port, takes a
screenshot of each tour stop in scripts/demo_tour.py with Playwright, and
writes index.html beside them. The Pages workflow (.github/workflows/tour.yml)
runs this and publishes the folder. Needs: pip install playwright, then
python -m playwright install chromium.
"""

import html
import logging
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from werkzeug.serving import make_server  # noqa: E402

from scripts import demo_tour  # noqa: E402

REPO = "https://github.com/downtown-school-seattle/canvas-insights"
CODESPACE = "https://codespaces.new/downtown-school-seattle/canvas-insights?quickstart=1"
WIDTH, HEIGHT = 1120, 840


def serve():
    from scripts.demo import app

    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    server = make_server("localhost", 0, app, threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://localhost:{server.server_port}"


def shoot(base, out):
    from playwright.sync_api import sync_playwright

    taken = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for stop in demo_tour.stops():
            if not stop["tour"]:
                continue
            ctx = browser.new_context(viewport={"width": WIDTH, "height": HEIGHT}, device_scale_factor=2)
            page = ctx.new_page()
            page.goto(base + stop["route"])
            page.wait_for_load_state("networkidle")
            page.wait_for_timeout(500)
            name = stop["slug"] + ".png"
            page.screenshot(path=str(out / name))
            ctx.close()
            taken.append({**stop, "image": name})
            print("tour:", stop["route"], "->", name)
        browser.close()
    return taken


PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Insights tour</title>
<meta name="description" content="Screenshots of Insights, an open-source Canvas LTI tool, with invented demo data.">
<link rel="stylesheet" href="tour.css">
</head>
<body>
<header>
  <h1>Insights for Canvas</h1>
  <p class="lede">An open-source tool that runs inside Canvas for a school's teachers, students, advisors and
  leaders. These are screenshots of its demo: the people, courses and grades are all invented.</p>
  <p class="actions"><a class="button" href="{codespace}">Try the demo in GitHub Codespaces</a>
  <a href="{repo}">Code and setup guide</a></p>
  <p class="note">The Codespaces demo runs in your own GitHub account, using its free monthly allowance.
  It takes a couple of minutes to start.</p>
  <nav aria-label="Pages in this tour">{toc}</nav>
</header>
<main>
{sections}
</main>
<footer><p>Insights is shared as is, under the license in the repository. Screenshots made from the demo by
scripts/make_tour.py.</p></footer>
</body>
</html>
"""

CSS = """:root {
  --paper: #fbfbf9; --sheet: #fff; --graphite: #24272b; --pencil: #5f656d; --rule: #e3e3de; --ink: #1f4e8c;
  --sans: system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", sans-serif;
  --serif: Charter, "Bitstream Charter", "Sitka Text", Cambria, Georgia, serif;
  color-scheme: light;
}
* { box-sizing: border-box; }
body { margin: 0; background: var(--paper); color: var(--graphite); font: 16px/1.55 var(--sans); }
a { color: var(--ink); text-underline-offset: 2px; }
:focus-visible { outline: 2px solid var(--ink); outline-offset: 2px; }
header, main, footer { max-width: 1120px; margin: 0 auto; padding: 0 16px; }
header { padding-top: 56px; }
h1 { font: 600 40px/1.1 var(--serif); margin: 0 0 14px; }
.lede { font-size: 18px; max-width: 60ch; margin: 0 0 20px; }
.actions { display: flex; flex-wrap: wrap; gap: 12px 20px; align-items: center; margin: 0 0 8px; }
.button { background: var(--ink); color: #fff; text-decoration: none; padding: 9px 16px; border-radius: 8px; font-weight: 600; }
.button:hover { background: #173d70; }
.note { color: var(--pencil); font-size: 14px; max-width: 60ch; margin: 0 0 32px; }
nav { border-top: 1px solid var(--rule); border-bottom: 1px solid var(--rule); padding: 14px 0; display: grid;
  grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 4px 24px; }
nav h2 { font: 600 15px/1.4 var(--serif); margin: 0 0 4px; }
nav ul { list-style: none; margin: 0 0 8px; padding: 0; font-size: 14.5px; }
section.group > h2 { font: 600 28px/1.2 var(--serif); margin: 64px 0 0; }
article { margin: 32px 0 0; padding-top: 32px; border-top: 1px solid var(--rule); }
section.group > h2 + article { border-top: 0; padding-top: 0; margin-top: 16px; }
article h3 { font: 600 22px/1.25 var(--serif); margin: 0; }
article .who { color: var(--pencil); margin: 2px 0 6px; font-size: 15px; }
article p.text { max-width: 68ch; margin: 0 0 16px; }
figure { margin: 0; }
figure a { display: block; border: 1px solid var(--rule); border-radius: 8px; overflow: hidden; background: var(--sheet);
  box-shadow: 0 1px 2px rgba(36, 39, 43, .06); }
figure img { display: block; width: 100%; height: auto; }
footer { color: var(--pencil); font-size: 14px; padding: 56px 16px 48px; }
@media (max-width: 600px) { header { padding-top: 32px; } h1 { font-size: 32px; } .lede { font-size: 17px; } }
"""


def page(taken):
    e = html.escape
    groups = []
    for stop in taken:
        if not groups or groups[-1][0] != stop["group"]:
            groups.append((stop["group"], []))
        groups[-1][1].append(stop)
    toc, sections = [], []
    for group, stops in groups:
        toc.append(f"<div><h2>{e(group)}</h2><ul>" + "".join(
            f'<li><a href="#{e(s["slug"])}">{e(s["page"])}</a></li>' for s in stops) + "</ul></div>")
        arts = "".join(
            f'<article id="{e(s["slug"])}"><h3>{e(s["page"])}</h3><p class="who">As {e(s["who"])}</p>'
            f'<p class="text">{e(s["text"])}</p>'
            f'<figure><a href="{e(s["image"])}"><img src="{e(s["image"])}" width="{WIDTH}" height="{HEIGHT}" '
            f'loading="lazy" alt="Screenshot: {e(s["page"])}, as {e(s["who"])}"></a></figure></article>'
            for s in stops)
        sections.append(f'<section class="group"><h2>{e(group)}</h2>{arts}</section>')
    return PAGE.format(codespace=CODESPACE, repo=REPO, toc="".join(toc), sections="\n".join(sections))


def main(out="site"):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    server, base = serve()
    try:
        taken = shoot(base, out)
    finally:
        server.shutdown()
    (out / "tour.css").write_text(CSS)
    (out / "index.html").write_text(page(taken))
    (out / ".nojekyll").write_text("")
    print(f"Wrote {len(taken)} screenshots and index.html to {out}/")


if __name__ == "__main__":
    main(*sys.argv[1:2])
