// Test & project calendar: major work due each school day, by class year,
// with the days a student has too much of it.
(function () {
  "use strict";

  const I = window.Insights;
  const { el, api, plural } = I;
  const $ = (id) => document.getElementById(id);
  const view = $("view");
  let data = null, start = "", openDay = "";

  const dayName = (d) => new Date(d + "T12:00:00").toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric" });
  const when = (iso) => iso ? new Date(iso).toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }) : "";
  const addDays = (d, n) => { const x = new Date(d + "T12:00:00"); x.setDate(x.getDate() + n); return x.toISOString().slice(0, 10); };

  async function load() {
    try {
      data = await api("/api/workload" + (start ? "?start=" + start : ""));
      start = start || data.days[0];
      $("loading").hidden = true; view.hidden = false;
      draw();
      if (data.can_read && (data.stale || !data.read_at) && !load.tried) { load.tried = true; readNow(true); }
    } catch (e) { $("status").textContent = e.message; $("status").className = "status error"; }
  }

  async function readNow(quiet) {
    const s = $("wlStatus");
    if (s) { s.textContent = "Reading every course's major work from Canvas… (a minute or so)"; s.className = "status"; }
    try { await api("/api/workload/read", quiet ? { if_stale: true } : {}); await load(); }
    catch (e) { if (s) { s.textContent = e.message; s.className = "status error"; } }
  }

  function head() {
    const nav = el("div", { class: "inline-row" }, [
      el("button", { type: "button", class: "control quiet", text: "← Earlier", on: { click: () => { start = addDays(start, -7); load(); } } }),
      el("button", { type: "button", class: "control quiet", text: "This week", on: { click: () => { start = ""; load(); } } }),
      el("button", { type: "button", class: "control quiet", text: "Later →", on: { click: () => { start = addDays(start, 7); load(); } } }),
    ]);
    return el("div", { class: "view-head" }, [nav,
      el("span", { class: "muted", text: data.read_at ? "Read from Canvas " + I.ago(data.read_at) + " · " + plural(data.courses, "course") : "Not read from Canvas yet." + (data.can_read ? "" : " It's read when an Insights admin opens it.") }),
      data.can_read ? el("button", { type: "button", class: "control", text: "Read Canvas now", on: { click: () => readNow(false) } }) : null,
      el("span", { id: "wlStatus", class: "status", role: "status" })]);
  }

  function cell(d, n, heavy, label) {
    const cls = "wl-cell" + (heavy ? " is-heavy" : n ? " is-busy" : "");
    return el("button", { type: "button", class: cls, "aria-pressed": String(openDay === d), on: { click: () => { openDay = openDay === d ? "" : d; draw(); } } },
      [n ? el("span", { class: "wl-n", text: String(n) }) : el("span", { class: "wl-n muted", text: "·" }), heavy ? el("span", { class: "wl-heavy", text: heavy + " heavy" }) : null,
        el("span", { class: "visually-hidden", text: " " + label + ", " + dayName(d) + (n ? ": with major work due" : ": nothing due") + (heavy ? ", " + data.limit + " or more for " + heavy : "") })]);
  }

  function grid() {
    const days = data.days;
    const weeks = [];
    for (let i = 0; i < days.length; i += 5) weeks.push(days.slice(i, i + 5));
    const rows = [];
    if (data.mine.length) rows.push(["Your students", (d) => data.grid[d].mine.busy, (d) => data.grid[d].mine.heavy.length]);
    data.years.forEach((y) => rows.push(["Class of " + y, (d) => data.grid[d].years[y].busy, (d) => data.grid[d].years[y].heavy]));
    if (data.grid[days[0]] && data.grid[days[0]].years[""] !== undefined && days.some((d) => data.grid[d].years[""].busy)) {
      rows.push(["Others", (d) => data.grid[d].years[""].busy, (d) => data.grid[d].years[""].heavy]);
    }
    return weeks.map((w) => el("div", { class: "table-wrap" }, el("table", { class: "sums wl-table", "data-nosort": "" }, [
      el("thead", {}, el("tr", {}, [el("th", { scope: "col", text: "Students with major work due" })].concat(w.map((d) => el("th", { scope: "col", class: d === openDay ? "is-open" : "" }, [dayName(d), el("span", { class: "block fine", text: plural(data.grid[d].items.length, "item") })]))))),
      el("tbody", {}, rows.map(([label, busy, heavy]) => el("tr", {}, [el("th", { scope: "row", text: label })].concat(w.map((d) => el("td", {}, cell(d, busy(d), heavy(d), label))))))),
    ])));
  }

  function detail() {
    if (!openDay) return null;
    const g = data.grid[openDay];
    const mine = g.mine.heavy;
    return el("section", { class: "sheet pad wl-detail" }, [
      el("h2", { class: "sheet-h", text: dayName(openDay) }),
      g.items.length ? el("ul", { class: "plain" }, g.items.map((it) => el("li", {}, [el("strong", { text: it.course }), " · " + it.name, it.mine ? el("span", { class: "kind-tag", text: "Yours" }) : null])))
        : el("p", { class: "muted", text: "No major work due." }),
      mine.length ? el("div", {}, [el("h3", { text: "Your students with " + data.limit + " or more" }),
        el("ul", { class: "plain" }, mine.map((s) => el("li", {}, [el("strong", { text: s.name }), ": " + s.items.join("; ")])))]) : null,
    ]);
  }

  function tryBox() {
    if (!data.mine.length) return null;
    const course = el("select", { id: "wlCourse" }, data.mine.map((c) => el("option", { value: String(c.id), text: c.name })));
    const day = el("input", { type: "date", id: "wlDay", value: addDays(data.days[0], 7) });
    const out = el("div", { role: "status" });
    const go = el("button", { type: "button", class: "control primary", text: "Check this date", on: { click: async () => {
      out.replaceChildren(el("p", { class: "muted", text: "Checking…" }));
      try {
        const r = await api("/api/workload/try?course=" + course.value + "&day=" + day.value);
        out.replaceChildren(
          el("p", {}, [el("strong", { text: r.already + " of " + r.students }), " students in " + r.course + " already have major work due on " + dayName(r.day) + "."]),
          r.own.length ? el("p", { class: "fine", text: "This course already has: " + r.own.join(", ") }) : null,
          r.over.length ? el("div", {}, [el("p", { text: plural(r.over.length, "student") + " would have " + r.limit + " or more:" }),
            el("ul", { class: "plain" }, r.over.map((s) => el("li", {}, [el("strong", { text: s.name }), ": " + s.items.join("; ")])))])
            : el("p", { class: "status ok", text: "Nobody would reach " + r.limit + " that day." }));
      } catch (e) { out.replaceChildren(el("p", { class: "status error", text: e.message })); }
    } } });
    return el("section", { class: "sheet pad" }, [el("h2", { class: "sheet-h", text: "Try a date" }),
      el("p", { class: "muted", text: "Before you set a test or project's due date: how many of your students already have major work due that day." }),
      el("div", { class: "inline-row" }, [el("label", { for: "wlCourse", text: "Course " }), course, el("label", { for: "wlDay", text: " Due " }), day, go]), out]);
  }

  function settingsBox() {
    if (!data.manage) return null;
    const n = el("input", { type: "number", id: "wlLimit", class: "short", min: "2", max: "10", value: String(data.limit) });
    const msg = el("span", { class: "status", role: "status" });
    return el("details", { class: "sheet pad" }, [el("summary", { text: "What counts as a heavy day" }),
      el("div", { class: "inline-row" }, [el("label", { for: "wlLimit", text: "A student has a heavy day with " }), n, el("span", { text: " or more major items due" }),
        el("button", { type: "button", class: "control", text: "Save", on: { click: async () => {
          try { await api("/api/workload/settings", { limit: Number(n.value) }); msg.textContent = "Saved."; msg.className = "status ok"; load(); }
          catch (e) { msg.textContent = e.message; msg.className = "status error"; }
        } } }), msg])]);
  }

  function draw() {
    view.replaceChildren(head(),
      el("p", { class: "muted", text: "Each number is how many students have major work (tests, projects, essays: what Insights calls summative) due that day; heavy is " + data.limit + " or more. Choose a day for what's due." }),
      tryBox(), ...grid(), detail(), settingsBox());
  }

  load().then(() => {
    if (!I.guides || !data) return;
    I.guides("workload", [{ id: "workload", title: "Plan around busy days", auto: true, steps: [
      { title: "Each school day", text: "How many students have major work due, by class year, and how many have a heavy day." },
      { title: "Choose a day", text: "To see what's due across courses, and which of your students have a heavy day." },
      { title: "Before you set a date", text: "Try a date shows how many of your students already have something due that day.", target: "#wlCourse" },
    ] }]);
  });
})();
