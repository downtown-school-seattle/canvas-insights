// Course rollover: what next year's Canvas courses start with.
(function () {
  "use strict";

  const I = window.Insights;
  const { el, api, status, plural } = I;
  const $ = (id) => document.getElementById(id);
  const view = $("view"), nav = $("views");
  let data = null, year = "", mode = "", flash = null;

  const STATE = {
    empty: ["Empty", "st-waiting"], failed: ["Copy failed", "eap-open"], copying: ["Copying", "st-waiting"],
    copied: ["Copied", "st-done"], content: ["Has content", "st-done"], blueprint: ["Gets its blueprint", ""], unknown: ["Couldn't check", ""],
  };
  function tag(s) { const [t, c] = STATE[s] || [s, ""]; return el("span", { class: "state " + c, text: t }); }
  function when(iso) { return iso ? new Date(iso).toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }) : ""; }
  function sheet(title, hint, children) {
    return el("section", { class: "sheet pad" }, [el("h2", { class: "sheet-h", text: title }), hint ? el("p", { class: "muted", text: hint }) : null, ...[].concat(children)]);
  }

  async function load() {
    const q = new URLSearchParams();
    if (year) q.set("year", year);
    if (mode) q.set("view", mode);
    $("loading").hidden = false; $("status").textContent = "Reading the year's courses from Canvas…";
    try {
      data = await api("/api/rollover?" + q.toString());
      year = data.year || "";
      $("loading").hidden = true; view.hidden = false;
      draw();
    } catch (e) { $("status").textContent = e.message; $("status").className = "status error"; }
  }

  function tabs() {
    if (!data.manage) { nav.hidden = true; return; }
    const views = [["", "Every course"], ["mine", "Your courses"]];
    nav.replaceChildren(...views.map(([k, t]) => el("a", { href: "#" + (k || "all"), "aria-current": mode === k ? "page" : null, text: t,
      on: { click: (e) => { e.preventDefault(); mode = k; load(); } } })));
    nav.hidden = false;
  }

  function yearPick() {
    if ((data.years || []).length < 2) return null;
    return el("label", { class: "inline-pick" }, ["School year ", el("select", { on: { change: (e) => { year = e.target.value; load(); } } },
      data.years.map((y) => el("option", { value: y, text: y, selected: y === year })))]);
  }

  function draw() {
    tabs();
    if (!(data.years || []).length) {
      view.replaceChildren(el("p", { class: "lede", text: "Next year's Canvas courses start with the right content: last year's course, a teacher's own earlier course, or nothing, with due dates moved to the new term." }),
        el("div", { class: "note-bar" }, ["Courses & rosters hasn't been given a school year's Canvas terms yet (", el("a", { href: "/blackbaud#setup", text: "Blackbaud → Setup" }), "). Rollover works on the courses in those terms."]));
      return;
    }
    if (data.manage && !mode) return drawAll();
    return drawMine();
  }

  // --- Whoever runs Canvas ---------------------------------------------------------

  function settingsSheet() {
    const s = Object.assign({}, data.settings);
    const askThis = s.ask && s.year === year;
    const ask = el("input", { type: "checkbox", id: "rvAsk", checked: askThis });
    const dl = el("input", { type: "date", id: "rvDeadline", value: askThis ? s.deadline || "" : "" });
    const nd = el("select", { id: "rvDates" }, [["remove", "Remove its dates"], ["keep", "Keep them as they were"]].map(([v, t]) => el("option", { value: v, text: t, selected: s.no_dates === v })));
    const msg = el("span", { class: "status", role: "status" });
    const save = el("button", { type: "button", class: "control", text: "Save", on: { click: async () => {
      msg.textContent = "Saving…"; msg.className = "status";
      try {
        const out = await api("/api/rollover/settings", { year, ask: ask.checked, deadline: dl.value, no_dates: nd.value });
        data.settings = out.settings; msg.textContent = "Saved."; msg.className = "status ok";
      } catch (e) { msg.textContent = e.message; msg.className = "status error"; }
    } } });
    return sheet("How " + year + "'s courses get their content", null, [
      el("p", {}, el("label", { class: "check" }, [ask, " Ask teachers first: Courses & rosters leaves " + year + "'s new courses empty, and each teacher chooses here what theirs start with (their Home page asks them)"])),
      el("div", { class: "form-grid two" }, [
        el("div", { class: "field" }, [el("label", { for: "rvDeadline", text: "Teachers choose by" }), dl, el("p", { class: "hint", text: "After this, copy the rest yourself: they start with last year's course." })]),
        el("div", { class: "field" }, [el("label", { for: "rvDates", text: "When a course has no start and end dates" }), nd, el("p", { class: "hint", text: "Otherwise due dates move from the old course's dates to the new one's." })]),
      ]),
      el("div", { class: "form-foot" }, [save, msg]),
    ]);
  }

  function source(c) {
    if (c.copy && c.state !== "failed") return (c.copy.source_name || "an earlier course") + " · " + (c.copy.dates || "");
    if (c.choice && c.choice.blank) return "Start blank (" + (c.choice.by || "teacher") + "'s choice)";
    if (c.choice && c.choice.source_id) return c.choice.source_name + " (" + (c.choice.by || "teacher") + "'s choice)";
    if (c.default) return c.default.name + (c.default.term ? " (" + c.default.term + ")" : "") + " · last year's";
    if (c.state === "empty" || c.state === "failed") return "No earlier course has its code";
    return "";
  }

  function drawAll() {
    const shown = flash; flash = null;
    const picked = new Set();
    const counts = {};
    data.courses.forEach((c) => { counts[c.state] = (counts[c.state] || 0) + 1; });
    const can = (c) => (c.state === "empty" || c.state === "failed") && !(c.choice && c.choice.blank) && (c.default || (c.choice && c.choice.source_id));
    data.courses.forEach((c) => { if (can(c) && !(data.settings.ask && data.settings.year === year && !c.choice)) picked.add(c.id); });
    const go = el("button", { type: "button", class: "control primary" });
    const msg = el("span", { class: "status", role: "status" });
    const sync = () => { go.textContent = "Copy into " + plural(picked.size, "course"); go.disabled = !picked.size; };
    go.addEventListener("click", async () => {
      if (!window.confirm("Copy content into " + plural(picked.size, "course") + "? Each gets its teacher's choice, or last year's course, with due dates moved to " + year + ".")) return;
      go.disabled = true; msg.textContent = "Starting the copies in Canvas…"; msg.className = "status";
      try {
        const out = await api("/api/rollover/copy", { year, course_ids: [...picked] });
        msg.textContent = plural(out.copied.length, "copy") + " started" + (out.skipped.length ? "; " + out.skipped.length + " skipped: " + out.skipped.map((s) => (s.name || s.id) + " (" + s.why + ")").join("; ") : "") + ". They take a few minutes; reload to see them finish.";
        msg.className = out.skipped.length ? "status error" : "status ok";
        flash = [msg.textContent, msg.className];
        await load();
      } catch (e) { msg.textContent = e.message; msg.className = "status error"; go.disabled = false; }
    });
    sync();
    const rows = data.courses.map((c) => el("tr", {}, [
      el("td", {}, can(c) ? el("input", { type: "checkbox", "aria-label": "Copy into " + c.name, checked: picked.has(c.id),
        on: { change: (e) => { e.target.checked ? picked.add(c.id) : picked.delete(c.id); sync(); } } }) : null),
      el("th", { scope: "row" }, [c.name, el("span", { class: "block fine", text: [c.code, c.term].filter(Boolean).join(" · ") })]),
      el("td", { text: c.teachers.join(", ") || "—" }),
      el("td", {}, [tag(c.state), c.copy && c.copy.at ? el("span", { class: "block fine", text: "by " + (c.copy.by || "") + ", " + when(c.copy.at) + (c.copy.via === "rosters" ? " (Courses & rosters)" : "") }) : null]),
      el("td", { class: "fine", text: source(c) }),
    ]));
    const summary = Object.entries(counts).map(([k, n]) => n + " " + (STATE[k] || [k])[0].toLowerCase()).join(" · ");
    view.replaceChildren(
      el("div", { class: "view-head" }, [yearPick(), el("span", { class: "muted", text: plural(data.courses.length, "course") + " in " + year + "'s Canvas terms" + (summary ? ": " + summary : "") })]),
      shown ? el("p", { class: shown[1], role: "status", text: shown[0] }) : null,
      settingsSheet(),
      el("section", { class: "sheet" }, [
        el("div", { class: "table-wrap" }, el("table", { class: "sums rv-table" }, [
          el("thead", {}, el("tr", {}, ["", "Course", "Teachers", "Content", "Starts with"].map((h) => el("th", { scope: "col", text: h })))),
          el("tbody", {}, rows)])),
        el("div", { class: "form-foot pad" }, [go, msg]),
        el("p", { class: "fine pad", text: "Only empty courses (no modules or assignments) that aren't getting a blueprint can be ticked, so nothing is doubled. A copy brings the earlier course's pages, modules, assignments and files, never its students or their work." }),
      ]));
  }

  // --- A teacher's own courses --------------------------------------------------------

  function drawMine() {
    const s = data.settings;
    const intro = el("p", { class: "lede", text: data.courses.length ? "Choose what each of your " + year + " courses starts with. Due dates move to the new term." : "You aren't teaching any " + year + " courses in Canvas yet. They show here once they're made." });
    const cards = data.courses.map((c) => {
      const box = el("section", { class: "sheet pad rv-card" }, [el("h2", { class: "sheet-h" }, [c.name, " ", tag(c.state)]),
        c.term ? el("p", { class: "fine", text: c.term }) : null]);
      if (c.state === "copied" || c.state === "copying") {
        box.append(el("p", { text: (c.state === "copied" ? "Copied from " : "Copying from ") + (c.copy.source_name || "an earlier course") + " (" + (c.copy.dates || "") + ")." }));
        return box;
      }
      if (c.state === "content") { box.append(el("p", { class: "muted", text: "It already has content, so nothing will be copied into it." })); return box; }
      if (c.state === "blueprint") { box.append(el("p", { class: "muted", text: "It gets the school's blueprint content." })); return box; }
      const cur = c.choice ? (c.choice.blank ? "blank" : String(c.choice.source_id)) : "default";
      const name = "rv-" + c.id;
      const opts = [["default", "Last year's course of the same code (the school's choice)"]]
        .concat(data.sources.slice().sort((a, b) => (b.code === c.code) - (a.code === c.code))
          .map((src) => [String(src.id), src.name + " (" + [...new Set([src.year, src.term].filter(Boolean))].join(", ") + ")" + (src.code === c.code ? " · same course" : "")]))
        .concat([["blank", "Nothing: I'll start it from scratch"]]);
      const msg = el("span", { class: "status", role: "status" });
      const copyNow = el("button", { type: "button", class: "control primary", text: "Copy it now", hidden: !(c.choice && c.choice.source_id),
        on: { click: async () => {
          if (!window.confirm("Copy " + (c.choice.source_name || "that course") + " into " + c.name + " now?")) return;
          copyNow.disabled = true; msg.textContent = "Starting the copy in Canvas…"; msg.className = "status";
          try { await api("/api/rollover/copy-mine", { year, course_id: c.id, source_id: c.choice.source_id }); await load(); }
          catch (e) { msg.textContent = e.message; msg.className = "status error"; copyNow.disabled = false; }
        } } });
      const list = el("fieldset", { class: "plain-set" }, [el("legend", { class: "fine", text: "Start it with" })].concat(opts.map(([v, t]) =>
        el("label", { class: "check block" }, [el("input", { type: "radio", name, value: v, checked: v === cur, on: { change: async () => {
          msg.textContent = "Saving…"; msg.className = "status";
          try {
            const body = v === "default" ? { default: true } : v === "blank" ? { source_id: 0 } : { source_id: Number(v) };
            const out = await api("/api/rollover/choice", Object.assign({ year, course_id: c.id }, body));
            c.choice = out.choice; copyNow.hidden = !(c.choice && c.choice.source_id);
            msg.textContent = "Saved."; msg.className = "status ok";
          } catch (e) { msg.textContent = e.message; msg.className = "status error"; }
        } } }), " " + t]))));
      box.append(list, el("div", { class: "form-foot" }, [copyNow, msg]));
      return box;
    });
    view.replaceChildren(el("div", { class: "view-head" }, [yearPick(),
      s.ask && s.year === year && s.deadline ? el("span", { class: "muted", text: "Choose by " + new Date(s.deadline + "T12:00:00").toLocaleDateString(undefined, { month: "long", day: "numeric" }) + "." }) : null]),
      intro, ...cards);
  }

  load().then(() => {
    if (!I.guides || !data) return;
    I.guides("rollover", data.manage ? [{ id: "rollover-admin", title: "Get next year's courses ready", auto: false, steps: [
      { title: "Courses come from Courses & rosters", text: "Courses & rosters makes next year's courses from Blackbaud and enrolls teachers. Rollover fills them: it never makes, renames or removes a course." },
      { title: "Ask teachers first (optional)", text: "Tick Ask teachers first and set a date: Courses & rosters then leaves the year's new courses empty, and teachers choose on their Home page.", target: "#rvAsk" },
      { title: "Copy", text: "Tick the empty courses and copy. Each gets its teacher's choice, or last year's course of the same code, with due dates moved to the new term.", target: "Content" },
      { title: "Follow them", text: "Copies take a few minutes. Reload to see each finish; a failed one can be ticked again." },
    ] }] : [{ id: "rollover-teacher", title: "Choose what your courses start with", auto: true, steps: [
      { title: "One choice per course", text: "Last year's course (the school's choice), one of your own earlier courses, or nothing." },
      { title: "Your own course, now", text: "Choose one of your own earlier courses and Copy it now; the rest is copied for you." },
    ] }]);
  });
})();
