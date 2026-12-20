// A student's term at a glance, on their profile: absences, missing work and
// how graded work has gone, week by week, on one shared set of weeks so
// patterns line up. Read from Canvas as the person looking, each time
// (term_strip.py); nothing is kept. Drawn as SVG with the page's colours, a
// crosshair and a note for the week under the pointer (or chosen with the
// arrow keys), and the same numbers as a table.
(function () {
  "use strict";

  const I = window.Insights;
  const { el } = I;
  const NS = "http://www.w3.org/2000/svg";
  const svg = (tag, attrs, kids) => {
    const n = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs || {})) if (v !== null && v !== undefined) n.setAttribute(k, v);
    for (const c of [].concat(kids || [])) if (c) n.append(c instanceof Node ? c : document.createTextNode(String(c)));
    return n;
  };
  const md = (iso) => new Date(iso + "T12:00:00").toLocaleDateString(undefined, { month: "short", day: "numeric" });
  const pct = (v) => (v === null || v === undefined ? "–" : Math.round(v) + "%");
  const plural = I.plural;

  // Row heights (px) and the label column.
  const AXIS = 22, ABS = 34, MISS = 46, GRADE = 104, PLANS = 26, GAP = 10;

  function draw(box, d, width) {
    const n = d.weeks.length;
    const gutter = width < 520 ? 86 : 118, right = 40;
    const cw = Math.max(8, (width - gutter - right) / n);
    const W = gutter + cw * n + right;
    const rows = [["Absent", ABS], ["Missing work", MISS], ["Graded work", GRADE], ["Support", PLANS]];
    let y = AXIS;
    const top = {};
    rows.forEach(([k, h]) => { top[k] = y; y += h + GAP; });
    const H = y;
    const x = (i) => gutter + i * cw;
    const thisWeek = d.weeks.indexOf(d.weeks.filter((w) => w <= d.today).pop());

    const g = svg("svg", { viewBox: `0 0 ${W} ${H}`, width: W, height: H, class: "ts-svg", role: "img",
      "aria-label": "Term at a glance: " + n + " weeks from " + md(d.weeks[0]) + ". The table below has the same numbers." });

    // This week, shaded; month names along the top.
    if (thisWeek >= 0) g.append(svg("rect", { x: x(thisWeek), y: AXIS - 4, width: cw, height: H - AXIS + 4, class: "ts-now", rx: 3 }));
    let lastMonth = "", lastX = -99;
    d.weeks.forEach((w, i) => {
      const m = new Date(w + "T12:00:00").toLocaleDateString(undefined, { month: "short" });
      if (m === lastMonth) return;
      lastMonth = m;
      if (x(i) - lastX < 30) return;   // too close to the last one to read
      g.append(svg("text", { x: x(i) + 1, y: 13, class: "ts-month" }, m)); lastX = x(i);
    });
    // Row labels and baselines.
    rows.forEach(([k, h]) => {
      g.append(svg("text", { x: 0, y: top[k] + (k === "Graded work" ? 14 : h / 2 + 4), class: "ts-label" }, k));
      if (k !== "Support") g.append(svg("line", { x1: gutter, x2: W - right, y1: top[k] + h, y2: top[k] + h, class: "ts-base" }));
    });

    // Absent: school days off for planned absences.
    const bar = (i, v, max, rowTop, h, cls, label) => {
      if (!v) return;
      const bh = Math.max(3, (v / max) * (h - 12)), bw = Math.max(3, cw - 4);
      const bx = x(i) + (cw - bw) / 2, by = rowTop + h - bh;
      g.append(svg("path", { d: `M${bx},${rowTop + h} v${-(bh - 2)} q0,-2 2,-2 h${bw - 4} q2,0 2,2 v${bh - 2} z`, class: cls }));
      if (label && cw >= 14) g.append(svg("text", { x: bx + bw / 2, y: by - 3, class: "ts-val", "text-anchor": "middle" }, String(v)));
    };
    d.absent.forEach((v, i) => bar(i, v, 5, top.Absent, ABS, "ts-abs", true));
    const mMax = Math.max(3, ...d.missing);
    d.missing.forEach((v, i) => bar(i, v, mMax, top["Missing work"], MISS, "ts-miss", true));

    // Graded work: the running grade as a line, each week's own work as dots,
    // and the school's low-grade line.
    const vals = d.average.concat(d.week_average).filter((v) => v !== null);
    const lo = Math.max(0, Math.min(d.low_grade - 10, ...vals.map((v) => v - 5)));
    const gy = (v) => top["Graded work"] + 6 + (1 - (v - lo) / (100 - lo)) * (GRADE - 12);
    g.append(svg("line", { x1: gutter, x2: W - right, y1: gy(d.low_grade), y2: gy(d.low_grade), class: "ts-low" }));
    g.append(svg("text", { x: W - right + 4, y: gy(d.low_grade) + 4, class: "ts-axis" }, Math.round(d.low_grade) + "%"));
    g.append(svg("text", { x: W - right + 4, y: gy(100) + 4, class: "ts-axis" }, "100%"));
    let path = "", pen = false, last = null;
    d.average.forEach((v, i) => {
      if (v === null) { pen = false; return; }
      path += (pen ? "L" : "M") + (x(i) + cw / 2).toFixed(1) + "," + gy(v).toFixed(1);
      pen = true; last = i;
    });
    d.week_average.forEach((v, i) => { if (v !== null) g.append(svg("circle", { cx: x(i) + cw / 2, cy: gy(v), r: 4, class: "ts-dot" + (v < d.low_grade ? " is-low" : "") })); });
    if (path) g.append(svg("path", { d: path, class: "ts-line" }));
    if (last !== null) {
      g.append(svg("circle", { cx: x(last) + cw / 2, cy: gy(d.average[last]), r: 4, class: "ts-end" }));
      g.append(svg("text", { x: x(last) + cw / 2 + 8, y: gy(d.average[last]) - 6, class: "ts-val" }, pct(d.average[last])));
    }

    // Support: plans that started and check-ins, where they fell in the week.
    d.events.forEach((e) => {
      const i = d.weeks.indexOf(d.weeks.filter((w) => w <= e.day).pop());
      if (i < 0) return;
      const day = (new Date(e.day + "T12:00:00").getDay() + 6) % 7;
      const cx = x(i) + 3 + (day / 6) * (cw - 6), cy = top.Support + PLANS / 2;
      g.append(svg("path", { d: `M${cx},${cy - 6} l6,6 l-6,6 l-6,-6 z`, class: "ts-ev ts-ev-" + e.kind }));
    });

    // Hover and keys: a crosshair and the week's note.
    const cross = svg("rect", { x: 0, y: AXIS - 4, width: cw, height: H - AXIS + 4, class: "ts-cross", rx: 3, visibility: "hidden" });
    g.append(cross);
    const HINT = "Point at a week, or use the arrow keys, to see it in detail.";
    const tip = el("div", { class: "ts-tip", "aria-live": "polite" }, el("span", { class: "muted", text: HINT }));
    const show = (i) => {
      if (i < 0 || i >= n) { cross.setAttribute("visibility", "hidden"); tip.replaceChildren(el("span", { class: "muted", text: HINT })); return; }
      cross.setAttribute("x", x(i)); cross.setAttribute("visibility", "visible");
      const evs = d.events.filter((e) => e.day >= d.weeks[i] && (i + 1 >= n || e.day < d.weeks[i + 1]));
      const missBy = d.courses.filter((c) => c.missing && c.missing[i]).map((c) => c.name + (c.missing[i] > 1 ? " ×" + c.missing[i] : ""));
      tip.replaceChildren(
        el("strong", { text: "Week of " + md(d.weeks[i]) + (i === thisWeek ? " (this week)" : "") }),
        el("span", { text: d.absent[i] ? "Absent " + plural(d.absent[i], "day") + " (planned)" : "No planned absences" }),
        el("span", { text: d.missing[i] ? plural(d.missing[i], "piece") + " of work due this week now missing: " + missBy.join(", ") : "Nothing due this week is missing" }),
        d.late[i] ? el("span", { text: plural(d.late[i], "piece") + " turned in late" }) : null,
        el("span", { text: "Running grade " + pct(d.average[i]) + (d.week_average[i] !== null ? " · this week's graded work " + pct(d.week_average[i]) : "") }),
        ...evs.map((e) => el("span", { class: "ts-tip-ev", text: e.text + ", " + md(e.day) })));
    };
    let at = -1;
    g.addEventListener("pointermove", (e) => {
      const r = g.getBoundingClientRect(), px = (e.clientX - r.left) * (W / r.width);
      const i = Math.floor((px - gutter) / cw);
      if (i !== at) { at = i; show(i >= 0 && i < n ? i : -1); }
    });
    g.addEventListener("pointerleave", () => { at = -1; show(-1); });
    g.setAttribute("tabindex", "0");
    g.addEventListener("keydown", (e) => {
      if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
      e.preventDefault();
      at = Math.max(0, Math.min(n - 1, (at < 0 ? thisWeek : at) + (e.key === "ArrowRight" ? 1 : -1)));
      show(at);
    });
    g.addEventListener("focus", () => { if (at < 0) { at = thisWeek; show(at); } });
    g.addEventListener("blur", () => { at = -1; show(-1); });
    return [g, tip];
  }

  function table(d) {
    return el("details", { class: "ts-table" }, [el("summary", { text: "Show as a table" }),
      el("div", { class: "table-wrap" }, el("table", { class: "sums", "data-nosort": "" }, [
        el("thead", {}, el("tr", {}, ["Week of", "Absent (days)", "Missing", "Late", "Running grade", "That week's graded work", "Support"].map((h) => el("th", { scope: "col", text: h })))),
        el("tbody", {}, d.weeks.map((w, i) => el("tr", {}, [el("th", { scope: "row", text: md(w) }),
          el("td", { class: "num", text: String(d.absent[i]) }), el("td", { class: "num", text: String(d.missing[i]) }), el("td", { class: "num", text: String(d.late[i]) }),
          el("td", { class: "num", text: pct(d.average[i]) }), el("td", { class: "num", text: pct(d.week_average[i]) }),
          el("td", { text: d.events.filter((e) => e.day >= w && (i + 1 >= d.weeks.length || e.day < d.weeks[i + 1])).map((e) => e.text).join("; ") })]))),
      ]))]);
  }

  // The section, drawn once the profile is on screen; it reads Canvas.
  function section(sid) {
    const body = el("div", { class: "ts-body" }, [el("div", { class: "ts-loading", "aria-hidden": "true" }), el("p", { class: "muted small", text: "Reading Canvas…" })]);
    const sec = el("section", { class: "sheet pad ts", "aria-labelledby": "tsH" }, [
      el("div", { class: "sheet-h-row" }, [el("h2", { id: "tsH", class: "sheet-h", text: "Term at a glance" }),
        el("span", { class: "ts-key", "aria-hidden": "true" }, [el("span", { class: "k-abs" }), "absent", el("span", { class: "k-miss" }), "missing",
          el("span", { class: "k-line" }), "running grade", el("span", { class: "k-dot" }), "that week's work", el("span", { class: "k-ev" }), "support"])]),
      body]);
    I.api("/api/students/" + encodeURIComponent(sid) + "/term").then((d) => {
      if (!d.weeks.length) { body.replaceChildren(el("p", { class: "muted", text: "Nothing to show yet this term." })); return; }
      const chart = el("div", { class: "ts-chart" });
      const courses = d.courses.length ? el("ul", { class: "plain ts-courses" }, d.courses.map((c) => el("li", {}, c.unreadable
        ? [el("span", { text: c.name }), el("span", { class: "muted small", text: "your Canvas account can't read it" })]
        : [el("span", { text: c.name }), el("span", { class: "ts-c-grade" + (c.pct[c.pct.length - 1] !== null && c.pct[c.pct.length - 1] < d.low_grade ? " is-low" : ""), text: pct(c.pct.filter((v) => v !== null).pop()) }),
          el("span", { class: "muted small", text: (c.missing.reduce((a, b) => a + b, 0) ? c.missing.reduce((a, b) => a + b, 0) + " missing this term" : "nothing missing") })]))) : null;
      body.replaceChildren(chart,
        d.canvas_note ? el("p", { class: "fine", text: d.canvas_note }) : null,
        courses, table(d),
        el("p", { class: "fine", text: "Read from Canvas just now, as you; Insights keeps none of it. The running grade is the average of each course's percentage of graded work so far: close to Canvas's grade, but Canvas can weight assignment groups. Absences are the planned ones in Requests." }));
      let w = 0;
      const readout = el("div", { class: "ts-readout" });
      chart.after(readout);
      const paint = () => { const nw = chart.clientWidth; if (!nw || nw === w) return; w = nw; const [g, tip] = draw(chart, d, nw); chart.replaceChildren(g); readout.replaceChildren(tip); };
      paint();
      if (window.ResizeObserver) new ResizeObserver(paint).observe(chart);
    }).catch((e) => body.replaceChildren(el("p", { class: "status error", text: e.message })));
    return sec;
  }

  window.TermStrip = { section };
})();
