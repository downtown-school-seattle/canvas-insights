"""Quality checks on every demo page, the way someone would see it.

Starts the demo (invented people, a pretend Canvas) on a spare port and opens
each stop of the demo tour at desktop and phone width, then checks:

* **Accessibility** with axe-core: serious or critical problems fail.
* **Errors** in the browser console fail.
* **Phone layout**: a page wider than the phone's screen fails.
* **Dark mode**: each page is also opened with the dark theme, and checked for
  accessibility (contrast included) and errors.
* **Overlap**: a page's header or row of views drawn over what follows fails.
* **Layout** (desktop): content wider than its box, tables that scroll sideways,
  form boxes squeezed narrow, text squeezed to a word a line, tick boxes centred
  against a label that wraps, and charts drawn too flat to read all fail.
* **Every view**: each page's tabs are opened and checked too.
* **Screenshots** of each page at both widths are saved, so a reviewer can see
  what changed (CI keeps them with the run).

    python scripts/quality.py out/ [path/to/axe.min.js] [--only scheduler]

--only checks just the stops whose address has one of those words in it (comma-separated);
--sizes desktop,phone,dark checks just those sizes.

axe-core is a test-only download (`npm install axe-core`), never served.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts import demo_tour  # noqa: E402
from scripts.make_tour import serve  # noqa: E402

SIZES = {"desktop": (1280, 900, "light"), "phone": (390, 844, "light"), "dark": (1280, 900, "dark")}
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


# What a reader would call broken, found on the page as drawn. Each finding names the element.
LAYOUT = """() => {
  const out = [], seen = new Set();
  const name = (el) => {
    const c = (el.className && typeof el.className === "string") ? "." + el.className.trim().split(/\\s+/).slice(0, 2).join(".") : "";
    const t = (el.innerText || el.getAttribute("aria-label") || "").trim().replace(/\\s+/g, " ").slice(0, 40);
    return `${el.tagName.toLowerCase()}${c}${t ? ` "${t}"` : ""}`;
  };
  const add = (kind, el, extra = "") => { const k = kind + name(el); if (seen.has(k) || out.length > 12) return; seen.add(k); out.push(`${kind}: ${name(el)}${extra}`); };
  // Inside a closed <details> a box still reports a size, so ask the browser too.
  const visible = (el) => { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0 && getComputedStyle(el).visibility !== "hidden"
    && (!el.checkVisibility || el.checkVisibility()) && !el.closest("details:not([open]) > :not(summary)"); };
  const main = document.querySelector("#main") || document.body;
  // Content wider than its box (and not a box meant to scroll).
  for (const el of main.querySelectorAll("div, section, li, td, th, p, span, label, nav, form, fieldset, ul, ol")) {
    if (!visible(el)) continue;
    const cs = getComputedStyle(el);
    if (cs.overflowX === "auto" || cs.overflowX === "scroll" || cs.textOverflow === "ellipsis" || el.closest("svg, .u-table-wrap, .viz-wrap, .table-wrap, [data-scrolls], .u-tabs, .chips")) continue;
    if (cs.display === "inline") continue;
    if (el.clientWidth <= 2 || el.closest(".visually-hidden, .u-hide, .sr-only")) continue;   // screen-reader-only text
    if ((cs.overflowX === "hidden" || cs.overflowX === "clip") && el.getAttribute("role") === "img") continue;   // a chart that clips on purpose
    if (el.scrollWidth - el.clientWidth > 3) add("content wider than its box", el, ` (${el.scrollWidth}px in ${el.clientWidth}px)`);
  }
  // Tables that scroll sideways on a desktop screen.
  for (const w of main.querySelectorAll(".u-table-wrap, .table-wrap")) {
    if (visible(w) && w.scrollWidth - w.clientWidth > 3 && !w.closest(".viz-wrap")) add("table scrolls sideways", w.querySelector("table") || w, ` (${w.scrollWidth}px in ${w.clientWidth}px)`);
  }
  // Form boxes squeezed narrow.
  for (const el of main.querySelectorAll("input, select, textarea")) {
    if (!visible(el) || ["checkbox", "radio", "color", "hidden", "range", "file"].includes(el.type)) continue;
    if (el.tagName === "SELECT" && [...el.options].every((o) => o.text.length <= 3)) continue;   // a small number picker
    if (el.getBoundingClientRect().width < 64) add("form box squeezed", el, ` (${Math.round(el.getBoundingClientRect().width)}px wide)`);
  }
  // Text squeezed to a word (or a letter) a line.
  for (const el of main.querySelectorAll("p, span, a, label, td, th, li, button, h2, h3, strong")) {
    if (!visible(el) || el.children.length > 2) continue;
    const t = (el.textContent || "").trim();
    const r = el.getBoundingClientRect(), lh = parseFloat(getComputedStyle(el).lineHeight) || 20;
    if (t.length > 12 && r.width < 48 && r.height > lh * 3) add("text squeezed to a word a line", el, ` (${Math.round(r.width)}px wide)`);
  }
  // Tick boxes centred against a label that wraps.
  for (const box of main.querySelectorAll("input[type=checkbox], input[type=radio]")) {
    if (!visible(box)) continue;
    const row = box.closest("label") || box.parentElement;
    if (!row || row.closest("table")) continue;
    const rr = row.getBoundingClientRect(), br = box.getBoundingClientRect();
    const lh = parseFloat(getComputedStyle(row).lineHeight) || 20;
    if (rr.height < lh * 1.8) continue;
    // Where the label's first line of text starts.
    const walk = document.createTreeWalker(row, NodeFilter.SHOW_TEXT, { acceptNode: (n) => n.textContent.trim() ? 1 : 3 });
    const first = walk.nextNode();
    if (!first) continue;
    const rg = document.createRange(); rg.selectNodeContents(first);
    const line = rg.getClientRects()[0];
    if (line && (br.top + br.height / 2) - (line.top + line.height / 2) > lh * 0.6) add("tick box centred on a wrapped label", row);
  }
  // Charts drawn too flat to read: a line whose points barely move.
  for (const pl of main.querySelectorAll("svg polyline, svg path.line")) {
    if (!visible(pl)) continue;
    const b = pl.getBBox();
    if (b.width > 40 && b.height < 3 && (pl.getAttribute("points") || pl.getAttribute("d") || "").split(/[ ,LM]/).filter(Boolean).length > 6)
      add("chart too flat to read", pl.closest("svg"), ` (${b.height.toFixed(1)}px of movement)`);
  }
  // A button poking out of its card on either side (a row that can't wrap
  // pushes buttons out to the left, where no scroll width shows it).
  for (const b of main.querySelectorAll("button, a.u-btn, a.btn")) {
    const card = b.closest(".u-sheet, .sheet");
    if (!card || !visible(b) || b.closest(".u-table-wrap, .table-wrap, [role=dialog]")) continue;
    const r = b.getBoundingClientRect(), c = card.getBoundingClientRect();
    if (r.left < c.left - 1 || r.right > c.right + 1) add("button outside its card", b);
  }
  // A search box too narrow for its own hint ("Search students, classes, t").
  const ctx = document.createElement("canvas").getContext("2d");
  for (const i of main.querySelectorAll("input[placeholder]")) {
    if (!visible(i) || !i.placeholder) continue;
    const cs = getComputedStyle(i);
    ctx.font = `${cs.fontWeight} ${cs.fontSize} ${cs.fontFamily}`;
    const room = i.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight);
    if (ctx.measureText(i.placeholder).width > room + 2) add("search hint cut off", i, ` ("${i.placeholder}")`);
  }
  // A row of figures squeezed into one column on a wide screen.
  if (innerWidth > 900) for (const f of main.querySelectorAll(".u-figures")) {
    const kids = [...f.children].filter(visible);
    if (kids.length > 2 && new Set(kids.map((k) => Math.round(k.getBoundingClientRect().left))).size === 1) add("figures stacked in one column", f);
  }
  // A tab row's sliding underline is placed against the row itself: a row that
  // isn't a positioned box drops the underline somewhere down the page.
  for (const row of main.querySelectorAll(".u-tabs.u-ti")) {
    if (visible(row) && getComputedStyle(row).position === "static") add("tab underline not under its tabs", row);
  }
  // Controls drawn off the kit: a bordered field with other corners or height than the kit's,
  // or a tick box in the browser's own colour instead of the school's.
  const fieldSel = "select, textarea, input:not([type=hidden]):not([type=checkbox]):not([type=radio]):not([type=file]):not([type=color]):not([type=range])";
  for (const f of document.querySelectorAll(`#main :is(${fieldSel}), .u-panel :is(${fieldSel})`)) {
    if (!visible(f) || f.closest(".u-search")) continue;
    const cs = getComputedStyle(f);
    if (parseFloat(cs.borderTopWidth) === 0 || cs.borderTopStyle === "none") continue;
    if (!["7px", "8px"].includes(cs.borderTopLeftRadius)) add("field not shaped like the kit's", f, ` (corners ${cs.borderTopLeftRadius})`);
    const h = f.getBoundingClientRect().height;
    if (f.tagName !== "TEXTAREA" && (h < 28 || h > 40)) add("field not the kit's height", f, ` (${Math.round(h)}px)`);
  }
  for (const b of document.querySelectorAll("#main input[type=checkbox], #main input[type=radio], .u-panel input[type=checkbox], .u-panel input[type=radio]")) {
    if (visible(b) && getComputedStyle(b).accentColor === "auto") add("tick box in the browser's colours", b.closest("label") || b);
  }
  return out;
}"""


# Docket is its own app inside Insights: from its Home, every screen in its menu, each view of a
# project, a task open beside its list, and the pages its menus lead to.
DOCKET = ["/docket/my-tasks", "/docket/inbox", "/docket/ask", "/docket/ask?tab=mine", "/docket/ask?tab=approve",
          "/docket/p/SYS", "/docket/p/SYS?view=board", "/docket/p/SYS?view=calendar", "/docket/p/SYS?view=timeline",
          "/docket/p/SYS?view=dashboard", "/docket/t/SYS-3", "/docket/notes?project=SYS", "/docket/templates",
          "/docket/search?q=wifi", "/docket/projects/new"]


# Steps that open without anything chosen first (later ones need choices made on the way).
STEPS = {"/rollover": ["/rollover?copy.step=pick", "/rollover?copy.step=check"], "/settings": ["/settings/admins?setup=look"]}


def views(page, base: str) -> list[str]:
    """The tabs of the page now open, and Settings' pages: other views to check."""
    hrefs = page.evaluate("""() => [...document.querySelectorAll('#main .u-tabs a[href], #main .set-areas > .set-areas-group > ul > li > a[href]')]
        .map((a) => a.getAttribute('href')).filter((h) => h && h.startsWith('/') && !h.startsWith('/demo'))""")
    path = "/" + page.url.split("//", 1)[-1].split("/", 1)[-1].split("?")[0]
    for start, extra in STEPS.items():
        if path.startswith(start) or path.startswith("/demo" + start):
            hrefs += extra
    if page.url.split("?")[0].rstrip("/").endswith("/docket"):
        menu = page.evaluate("""() => [...document.querySelectorAll('aside a[href^="/docket/"], nav a[href^="/docket/"]')]
            .map((a) => a.getAttribute('href'))""")
        hrefs += DOCKET + [h for h in menu if "/t/" not in h]
    return list(dict.fromkeys(hrefs))


def check(base: str, out: Path, axe_path: Path, only: str = "", sizes: tuple[str, ...] = ()) -> list[str]:
    from playwright.sync_api import sync_playwright

    axe = axe_path.read_text(encoding="utf-8")
    problems: list[str] = []
    report = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        done: set[tuple[str, str]] = set()
        for stop in demo_tour.stops():
            if only and not any(w in stop["route"] for w in only.split(",")):
                continue
            for size, (w, h, scheme) in SIZES.items():
                if sizes and size not in sizes:
                    continue
                ctx = browser.new_context(viewport={"width": w, "height": h}, color_scheme=scheme)
                if scheme == "dark":  # light is everyone's default, so dark is chosen the way Your settings would
                    # Kept dark even if the page sets its theme itself afterwards (Docket applies each person's choice
                    # once it loads), so every page really is checked in dark.
                    ctx.add_init_script("document.addEventListener('DOMContentLoaded', () => { const h = document.documentElement; h.dataset.theme = 'dark';"
                                        " new MutationObserver(() => { if (h.dataset.theme !== 'dark') h.dataset.theme = 'dark'; })"
                                        ".observe(h, { attributes: true, attributeFilter: ['data-theme'] }); });")
                page = ctx.new_page()
                errors: list[str] = []
                page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.goto(base + stop["route"])
                page.wait_for_load_state("networkidle")
                page.wait_for_timeout(600)
                todo = [None] + views(page, base)
                for view in todo:
                    if view is not None:
                        if (view, size) in done:
                            continue
                        page.goto(base + view)
                        page.wait_for_load_state("networkidle")
                        page.wait_for_timeout(500)
                    route = view or stop["route"]
                    done.add((route, size))
                    errors.clear()
                    problems.extend(look(page, axe, out, route, size, errors, report))
                ctx.close()
        browser.close()
    (out / "report.json").write_text(json.dumps(report, indent=2))
    return problems


SETTLE = """async () => {
  const end = Date.now() + 3000;
  while (Date.now() < end) {
    const moving = document.getAnimations().filter(a => a.playState === "running"
      && (a.effect && a.effect.getComputedTiming ? a.effect.getComputedTiming().iterations : 1) !== Infinity);
    if (!moving.length) return;
    await Promise.race([Promise.all(moving.map(a => a.finished.catch(() => null))), new Promise(r => setTimeout(r, 500))]);
  }
}"""


def look(page, axe: str, out: Path, route: str, size: str, errors: list[str], report: list) -> list[str]:
    problems = []
    # Guides open by themselves on first visits: close them, as a reader would.
    # (Stop it with its own button: the new look draws the panel itself.)
    page.evaluate("document.querySelectorAll('.guide-panel [aria-label=\"Stop the guide\"]').forEach(b => b.click())")
    page.wait_for_timeout(150)
    # Let fades and slides finish first: text caught halfway through a fade-in is see-through, and axe
    # then reports a contrast problem that no reader ever sees (it failed now and then on slower runners).
    page.evaluate(SETTLE)
    name = route.strip("/").replace("/", "-").replace("?", "-").replace("=", "-") or "home"
    page.screenshot(path=str(out / f"{name}-{size}.png"), full_page=True)
    page.evaluate(axe)
    result = page.evaluate("async (skip) => (await axe.run(document, { rules: Object.fromEntries(skip.map(r => [r, { enabled: false }])) })).violations",
                           SKIP_RULES)
    serious = [v for v in result if v.get("impact") in FAIL_IMPACT]
    wide = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
    covers = page.evaluate(COVERS)
    layout = page.evaluate(LAYOUT) if size == "desktop" else []
    where = f"{route} ({size})"
    for v in serious:
        targets = [", ".join(n.get("target", [])) for n in v.get("nodes", [])[:3]]
        problems.append(f"{where}: {v['id']} ({v['impact']}): {v['help']} — {'; '.join(targets)}")
    for e in errors:
        problems.append(f"{where}: console error: {e[:200]}")
    for c in covers + layout:
        problems.append(f"{where}: {c}")
    if size == "phone" and wide > 2:
        problems.append(f"{where}: {wide}px wider than the phone's screen")
    if page.evaluate("!!document.querySelector('h1') && /out sick today|Page not found/.test(document.querySelector('h1').textContent)"):
        problems.append(f"{where}: opens the not-found page (a link or reload here is broken)")
    report.append({"page": where, "violations": [{"id": v["id"], "impact": v["impact"], "nodes": len(v["nodes"])} for v in result],
                   "errors": list(errors), "overflow": wide, "layout": layout})
    return problems


def main() -> int:
    args = sys.argv[1:]
    only, sizes = "", ()
    if "--only" in args:
        i = args.index("--only")
        only = args[i + 1]
        del args[i:i + 2]
    if "--sizes" in args:
        i = args.index("--sizes")
        sizes = tuple(args[i + 1].split(","))
        del args[i:i + 2]
    out = Path(args[0] if args else "quality")
    axe = Path(args[1] if len(args) > 1 else "node_modules/axe-core/axe.min.js")
    out.mkdir(parents=True, exist_ok=True)
    server, base = serve()
    try:
        problems = check(base, out, axe, only, sizes)
    finally:
        server.shutdown()
    for p in problems:
        print("✗", p)
    print(f"{len(problems)} problem(s); screenshots and report.json in {out}/")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
