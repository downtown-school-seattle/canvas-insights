// Usage: how many people open each part of Insights each week, and what
// the records say about whether it's working. Insights admins only.
(function () {
  "use strict";

  const I = window.Insights;
  const { el } = I;
  const $ = (id) => document.getElementById(id);
  const view = $("view");
  const AREAS = { recovery: "Work recovery", requests: "Requests", eap: "Academic support", counseling: "College counseling", planner: "4-year plan", summary: "Summary email" };
  let role = "staff";

  function weekLabel(w) {  // "2026-W49" -> "Nov 30"
    const [y, n] = w.split("-W").map(Number);
    const jan4 = new Date(Date.UTC(y, 0, 4));
    const monday = new Date(jan4.getTime() - ((jan4.getUTCDay() + 6) % 7) * 86400000 + (n - 1) * 7 * 86400000);
    return monday.toLocaleDateString(undefined, { month: "short", day: "numeric", timeZone: "UTC" });
  }

  function opensTable(d) {
    const rows = d.weeks.filter((r) => r.role === role);
    const weeks = [...new Set(d.weeks.map((r) => r.week))].sort();
    if (!weeks.length) return el("p", { class: "empty", text: "Nothing counted yet. Page opens are counted from this deploy on." });
    const areas = Object.keys(d.labels).filter((a) => rows.some((r) => r.area === a));
    const max = Math.max(1, ...rows.map((r) => r.people));
    const cell = (a, w) => {
      const r = rows.find((x) => x.area === a && x.week === w);
      if (!r) return el("td", { class: "num zero", text: "–" });
      const lvl = Math.min(4, Math.ceil(r.people / max * 4));
      return el("td", { class: "num heat h" + lvl, title: r.opens + " opens by " + r.people + (r.people === 1 ? " person" : " people"), text: String(r.people) });
    };
    if (!areas.length) return el("p", { class: "empty", text: role === "student" ? "No students have opened Insights yet." : "No staff have opened Insights yet." });
    return el("div", { class: "table-wrap" }, el("table", { class: "usage-t" }, [
      el("thead", {}, el("tr", {}, [el("th", { scope: "col", text: "People each week" }), ...weeks.map((w) => el("th", { scope: "col", class: "num", text: weekLabel(w) }))])),
      el("tbody", {}, areas.map((a) => el("tr", {}, [el("th", { scope: "row", text: d.labels[a] }), ...weeks.map((w) => cell(a, w))]))),
    ]));
  }

  function draw(d) {
    const box = el("div");
    const pick = el("div", { class: "seg", role: "group", "aria-label": "Who" }, [["staff", "Staff"], ["student", "Students"]].map(([k, t]) =>
      el("button", { type: "button", class: "chip", "aria-pressed": String(role === k), text: t, on: { click: () => { role = k; draw(d); } } })));
    box.append(opensTable(d));
    const groups = {};
    d.outcomes.forEach((o) => { (groups[o.area] = groups[o.area] || []).push(o); });
    view.replaceChildren(
      el("section", { class: "sheet pad" }, [el("div", { class: "row wrap usage-head" }, [el("h2", { class: "sheet-h", text: "Who opens what" }), pick]),
        el("p", { class: "muted small", text: "Different people who opened each part, by week (hover for page opens). Counted when a page opens, not each click inside it." }), box]),
      el("h2", { class: "home-h", text: "Is it working? The last " + d.window_days + " days" }),
      el("div", { class: "pr-grid" }, Object.keys(AREAS).filter((a) => groups[a]).map((a) => el("section", { class: "sheet pad" }, [
        el("h3", { class: "sheet-h", text: AREAS[a] }),
        el("dl", { class: "outcomes" }, groups[a].flatMap((o) => [el("dt", { text: o.measure }),
          el("dd", {}, [el("strong", { text: o.value === null || o.value === undefined ? "–" : String(o.value) }), o.note ? el("span", { class: "muted small", text: " " + o.note }) : null])])),
      ]))),
    );
    $("loading").hidden = true;
    view.hidden = false;
  }

  I.api("/api/usage").then(draw).catch((e) => { $("status").textContent = e.message; $("status").className = "status error"; });
})();
