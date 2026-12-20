// Class attendance: each student's absences and tardies in each class, read
// from a Blackbaud list, with watch and alert lines for each term or class.
(function () {
  "use strict";

  const I = window.Insights;
  const { el, api, status, plural } = I;
  const $ = (id) => document.getElementById(id);
  const view = $("view"), nav = $("views");
  let base = null;

  const WHAT = { email: "Student's email", name: "Student's name", first: "First name", last: "Last name",
    course: "Class (section)", date: "Date", kind: "Attendance or excuse type", category: "Excused or not (optional)",
    term: "Term", teacher: "Teacher's email (optional)" };
  const KIND = { absent: "An absence", excused: "An excused absence", tardy: "A tardy", ignore: "Not counted" };
  const LEVEL = { alert: "Alert", watch: "Watch" };

  function tabs(active) {
    const views = [["students", base.manage ? "Students" : "Your advisees"]];
    if (base.manage) views.push(["setup", "Setup"]);
    nav.replaceChildren(...views.map(([k, t]) => el("a", { href: "#" + k, "aria-current": active === k ? "page" : null, text: t })));
    nav.hidden = views.length < 2;
  }
  function sheet(title, hint, children) {
    return el("section", { class: "sheet pad" }, [el("h2", { class: "sheet-h", text: title }), hint ? el("p", { class: "muted", text: hint }) : null, ...[].concat(children)]);
  }
  function when(iso) { return iso ? new Date(iso).toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }) : ""; }
  function day(s) { return s ? new Date(s + "T12:00:00").toLocaleDateString(undefined, { month: "short", day: "numeric" }) : ""; }
  function tag(level) { return level ? el("span", { class: "state att-" + level, text: LEVEL[level] }) : null; }
  function lineText(c) { return c.course + (c.term ? " (" + c.term + ")" : "") + ": " + c.count + (c.level === "alert" ? " of " + c.alert : " (watch " + c.watch + ", alert " + c.alert + ")"); }

  async function reload() { base = await api("/api/class-attendance"); }

  function readBar() {
    const last = base.config.last_read || {};
    const msg = el("span", { class: "status", role: "status" });
    const btn = el("button", { type: "button", class: "control", text: "Read now", disabled: !base.config.list.list_id || !base.blackbaud, on: { click: async () => {
      btn.disabled = true; msg.textContent = "Reading the attendance list from Blackbaud…"; msg.className = "status";
      try {
        const out = await api("/api/class-attendance/read", {});
        await reload(); route();
      } catch (e) { msg.textContent = e.message; msg.className = "status error"; btn.disabled = false; }
    } } });
    return el("div", { class: "view-head" }, [
      el("span", { class: "muted", text: last.at ? "Read from Blackbaud " + I.ago(last.at) + (last.by ? " (" + last.by + ")" : "") + " · " + plural(last.students || 0, "student") + " with absences or tardies"
        + (last.unmatched ? " · " + plural(last.unmatched, "row") + " matched no student" : "") : "Not read from Blackbaud yet." }),
      btn, msg]);
  }

  // --- Students -------------------------------------------------------------------

  let filt = { level: "flagged", q: "", year: "", mine: false };
  function drawStudents() {
    tabs("students");
    if (!base.config.list.list_id) {
      view.replaceChildren(el("p", { class: "lede", text: "Each student's absences and tardies in each class, from Blackbaud, with lines for each term that flag students to their advisors and to the people who watch attendance." }),
        el("div", { class: "note-bar" }, base.manage ? ["Choose the Blackbaud attendance list first, on ", el("a", { href: "#setup", text: "Setup" }), "."] : ["Not set up yet."]));
      return;
    }
    const all = base.students;
    const counts = { alert: all.filter((s) => s.level === "alert").length, watch: all.filter((s) => s.level === "watch").length };
    const chip = (k, t, n) => el("button", { type: "button", class: "chip", "aria-pressed": String(filt.level === k), on: { click: () => { filt.level = k; drawStudents(); } } },
      [t + " ", n == null ? null : el("span", { class: "count", text: String(n) })]);
    const years = [...new Set(all.map((s) => s.class_of).filter(Boolean))].sort();
    const q = el("input", { type: "search", placeholder: "Find a student or class", value: filt.q, "aria-label": "Find a student or class", on: { input: (e) => { filt.q = e.target.value; draw(); } } });
    const yr = years.length > 1 ? el("select", { "aria-label": "Class of", on: { change: (e) => { filt.year = e.target.value; draw(); } } },
      [el("option", { value: "", text: "Every class year" })].concat(years.map((y) => el("option", { value: String(y), text: "Class of " + y, selected: String(y) === filt.year })))) : null;
    const anyMine = base.manage && all.some((s) => s.mine);
    const mine = anyMine ? el("label", { class: "check" }, [el("input", { type: "checkbox", checked: filt.mine, on: { change: (e) => { filt.mine = e.target.checked; draw(); } } }), " My advisees"]) : null;
    const box = el("div");
    const draw = () => {
      const t = filt.q.trim().toLowerCase();
      const rows = all.filter((s) => (filt.level === "all" || (filt.level === "flagged" ? s.level : s.level === filt.level))
        && (!filt.year || String(s.class_of) === filt.year) && (!filt.mine || s.mine)
        && (!t || s.name.toLowerCase().includes(t) || s.classes.some((c) => c.course.toLowerCase().includes(t))));
      box.replaceChildren(el("p", { class: "req-count", text: plural(rows.length, "student") }), rows.length ? el("div", { class: "table-wrap" }, el("table", { class: "sums att-table att-list" }, [
        el("thead", {}, el("tr", {}, ["Student", "Class of", "Advisor", "Classes at a line", "Absences", "Last 2 weeks", "Tardies"].map((h) => el("th", { scope: "col", text: h })))),
        el("tbody", {}, rows.map((s) => {
          const at = s.classes.filter((c) => c.level);
          return el("tr", {}, [
            el("th", { scope: "row" }, [el("a", { href: "#student/" + s.id, text: s.name }), s.new ? el("span", { class: "kind-tag", text: "New this week" }) : null]),
            el("td", { text: s.class_of || "" }), el("td", { text: s.advisor || "" }),
            el("td", {}, at.length ? el("ul", { class: "plain small-list" }, at.map((c) => el("li", {}, [tag(c.level), " ", lineText(c)]))) : el("span", { class: "muted", text: "None" })),
            el("td", { class: "num", text: String(s.absences) }), el("td", { class: "num", text: String(s.recent) }), el("td", { class: "num", text: String(s.tardies) }),
          ]);
        }))])) : el("p", { class: "muted", text: all.length ? "Nobody matches." : "Nobody has absences or tardies in the list yet." }));
    };
    draw();
    const r = base.config.rule;
    view.replaceChildren(readBar(),
      el("p", { class: "muted", text: "A student is flagged when their absences in one class reach its term's watch or alert line (the school's: watch " + r.watch + ", alert " + r.alert + ")"
        + (r.excused ? ", excused absences included" : ", not counting excused absences") + (r.tardies ? ", with every " + r.tardies + " tardies counting as one absence" : "") + ". Their advisor hears on Home and in the summary email." }),
      el("section", { class: "sheet" }, [el("div", { class: "tools req-tools" }, [el("div", { class: "search" }, q), yr, mine]),
        el("div", { class: "chips att-chips" }, [chip("flagged", "At a line", counts.alert + counts.watch), chip("alert", "Alert", counts.alert), chip("watch", "Watch", counts.watch), chip("all", "Everyone in the list", all.length)]),
        box]));
  }

  function drawStudent(id) {
    tabs("students");
    const s = base.students.find((x) => String(x.id) === String(id));
    if (!s) { view.replaceChildren(el("p", { class: "back" }, el("a", { href: "#students", text: "← Students" })), status("", "No absences or tardies for this student in Blackbaud's list this year.")); return; }
    view.replaceChildren(el("p", { class: "back" }, el("a", { href: "#students", text: "← Students" })),
      sheet(s.name, [s.class_of ? "Class of " + s.class_of : "", s.advisor ? "Advisor: " + s.advisor : ""].filter(Boolean).join(" · "), [
        el("div", { class: "table-wrap" }, el("table", { class: "sums att-table" }, [
          el("thead", {}, el("tr", {}, ["Class", "Absences", "Excused", "Tardies", "Counted", "Lines", "Last 2 weeks", "Last"].map((h) => el("th", { scope: "col", text: h })))),
          el("tbody", {}, s.classes.map((c) => el("tr", {}, [
            el("th", { scope: "row" }, [c.course, c.term ? el("span", { class: "block fine", text: c.term }) : null]),
            el("td", { class: "num", text: String(c.absent + c.excused) }), el("td", { class: "num", text: String(c.excused) }), el("td", { class: "num", text: String(c.tardy) }),
            el("td", { class: "num" }, [String(c.count), " ", tag(c.level)]),
            el("td", { class: "fine", text: "watch " + c.watch + " · alert " + c.alert }),
            el("td", { class: "num", text: String(c.recent) }), el("td", { text: day(c.last) }),
          ])))])),
        el("p", { class: "fine", text: "Counted: what the lines are measured against (absences" + (base.config.rule.excused ? ", excused ones included" : " that aren't excused") + (base.config.rule.tardies ? ", plus one for every " + base.config.rule.tardies + " tardies" : "") + "). Blackbaud has each day." }),
        el("p", {}, el("a", { class: "control", href: "/students#" + s.id, text: "Open their profile" })),
      ]));
  }

  // --- Setup ----------------------------------------------------------------------------

  async function drawSetup() {
    tabs("setup");
    const cfg = JSON.parse(JSON.stringify(base.config));
    const parts = [];
    if (!base.blackbaud) parts.push(el("div", { class: "note-bar" }, ["Connect Blackbaud first: ", el("a", { href: "/blackbaud#setup", text: "Blackbaud → Setup" }), ". The list is read with that connection."]));
    let lists = [];
    if (base.blackbaud) {
      try { lists = (await api("/api/class-attendance/lists")).lists; } catch (e) { parts.push(status("error", e.message)); }
    }
    let kindValues = (cfg.seen.kinds || []).map((v) => ({ value: v, guess: (cfg.guesses || {})[v] || "absent" }));
    const kindsBox = el("div");
    const drawKinds = () => {
      kindsBox.replaceChildren(kindValues.length ? el("div", { class: "form-grid two" }, kindValues.map((k, i) => {
        const id = "kind-" + i;
        const cur = cfg.kinds[k.value] || k.guess || "absent";
        return el("div", { class: "field" }, [el("label", { for: id, text: k.value || "(blank)" }), el("select", { id, on: { change: (e) => { cfg.kinds[k.value] = e.target.value; } } },
          Object.entries(KIND).map(([v, t]) => el("option", { value: v, text: t, selected: v === cur })))]);
      })) : el("p", { class: "muted", text: "Choose the list to see its attendance types." }));
    };
    const colsBox = el("div");
    const c = cfg.list;
    const sel = el("select", { id: "attList", on: { change: async () => {
      c.list_id = Number(sel.value); c.name = sel.selectedOptions[0] ? sel.selectedOptions[0].textContent : ""; c.columns = {};
      await showCols();
    } } }, [el("option", { value: "0", text: lists.length ? "Choose a list" : "No lists to choose from" })].concat(lists.map((l) =>
      el("option", { value: String(l.id), text: (l.category ? l.category + " · " : "") + l.name, selected: l.id === c.list_id }))));
    const showCols = async () => {
      if (!c.list_id) { colsBox.replaceChildren(); return; }
      colsBox.replaceChildren(status("", "Reading the list's columns…"));
      try {
        const out = await api("/api/class-attendance/lists/" + c.list_id + "/columns");
        const found = Object.assign({}, out.found, c.columns);
        const known = new Set(kindValues.map((k) => k.value));
        out.kinds.forEach((k) => { if (!known.has(k.value)) kindValues.push(k); });
        drawKinds();
        colsBox.replaceChildren(el("p", { class: "hint", text: plural(out.rows, "row") + " read. Insights found these columns by their names; change any that's wrong." }),
          el("div", { class: "form-grid two" }, Object.entries(WHAT).map(([k, t]) => {
            const id = "acol-" + k;
            return el("div", { class: "field" }, [el("label", { for: id, text: t }), el("select", { id, on: { change: (e) => { c.columns[k] = e.target.value; } } },
              [el("option", { value: "", text: "—" })].concat(out.columns.map((n) => el("option", { value: n, text: n, selected: found[k] === n }))))]);
          })));
      } catch (e) { colsBox.replaceChildren(status("error", e.message)); }
    };
    if (c.list_id) showCols(); else drawKinds();

    const num = (obj, f, label, id) => el("label", { class: "inline-pick", for: id }, [label + " ", el("input", { id, type: "number", class: "short", step: "1", min: "0", max: "200", value: obj[f] == null ? "" : String(obj[f]),
      on: { input: (e) => { obj[f] = e.target.value; } } })]);
    const r = cfg.rule;
    const tardies = el("input", { type: "number", class: "short", id: "attTardies", min: "0", max: "200", step: "1", value: String(r.tardies), on: { input: (e) => { r.tardies = e.target.value; } } });

    // Terms: every term seen in the list, and any set before.
    const terms = [...new Set([...(cfg.seen.terms || []), ...Object.keys(cfg.terms)])];
    const termBox = el("div", { class: "att-lines" }, terms.length ? terms.map((t, i) => {
      if (!cfg.terms[t]) {
        const yr = /year|^full|^fy$/i.test(t.replace(/[^a-z]/gi, ""));
        cfg.terms[t] = { watch: yr ? r.watch * 2 : r.watch, alert: yr ? r.alert * 2 : r.alert };
      }
      return el("div", { class: "inline-row" }, [el("strong", { class: "att-name", text: t }), num(cfg.terms[t], "watch", "Watch at", "tw-" + i), num(cfg.terms[t], "alert", "alert at", "ta-" + i)]);
    }) : [el("p", { class: "muted", text: "Terms show here once the list has been read (it needs a Term column). Until then, the school's lines apply to every class." })]);

    // Classes with their own lines.
    const courseBox = el("div", { class: "att-lines" });
    const drawCourses = () => {
      const names = Object.keys(cfg.courses);
      courseBox.replaceChildren(...names.map((n, i) => el("div", { class: "inline-row" }, [el("strong", { class: "att-name", text: n }),
        num(cfg.courses[n], "watch", "Watch at", "cw-" + i), num(cfg.courses[n], "alert", "alert at", "ca-" + i),
        el("button", { type: "button", class: "control quiet small", text: "Remove", on: { click: () => { delete cfg.courses[n]; drawCourses(); } } })])));
      if (!names.length) courseBox.append(el("p", { class: "muted", text: "None: every class uses its term's lines." }));
    };
    drawCourses();
    const addable = (cfg.seen.courses || []);
    const pick = el("select", { id: "attAdd", "aria-label": "A class" }, [el("option", { value: "", text: addable.length ? "Choose a class" : "No classes read yet" })].concat(addable.map((n) => el("option", { value: n, text: n }))));
    const add = el("button", { type: "button", class: "control", text: "Give it its own lines", disabled: !addable.length, on: { click: () => {
      if (!pick.value || cfg.courses[pick.value]) return;
      cfg.courses[pick.value] = { watch: r.watch, alert: r.alert }; drawCourses();
    } } });

    const msg = el("span", { class: "status", role: "status" });
    const save = el("button", { type: "button", class: "control primary", text: "Save setup", on: { click: async () => {
      msg.textContent = "Saving…"; msg.className = "status";
      try {
        await api("/api/class-attendance/config", { list: cfg.list, kinds: cfg.kinds, rule: cfg.rule, terms: cfg.terms, courses: cfg.courses });
        await reload();
        msg.textContent = "Saved. Students were counted again with these lines."; msg.className = "status ok";
      } catch (e) { msg.textContent = e.message; msg.className = "status error"; }
    } } });

    parts.push(
      el("p", { class: "lede", text: "Blackbaud's API gives absences one day at a time and not by class, so make an advanced list in Blackbaud (Reporting → Manage lists) with one row per absence or tardy in a class, and choose it here. The account Insights connects to Blackbaud with needs access to it." }),
      sheet("The attendance list", "Columns: the student's email (or name), the class (section), the date, the attendance or excuse type, and the term. Optional: whether it's excused, and the teacher's email (so teachers see their own classes on a profile).",
        [el("div", { class: "field" }, [el("label", { for: "attList", text: "Blackbaud list" }), sel]), colsBox]),
      sheet("What each attendance type counts as", "From the types in the list. Field trips and school activities usually aren't counted.", kindsBox),
      sheet("The school's lines", "For any class without its term's or its own. Lines are absences in one class this school year.", [
        el("div", { class: "inline-row" }, [num(r, "watch", "Watch at", "attWatch"), num(r, "alert", "alert at", "attAlert")]),
        el("p", {}, el("label", { class: "check" }, [el("input", { type: "checkbox", checked: r.excused, on: { change: (e) => { r.excused = e.target.checked; } } }), " Count excused absences"])),
        el("p", {}, el("label", { class: "inline-pick", for: "attTardies" }, ["Every ", tardies, " tardies count as one absence (0: tardies don't count)"])),
      ]),
      sheet("Lines for each term", "A full-year class meets about twice as often as a semester's, so its lines start here at twice the school's. Change any; they apply once you save.", termBox),
      sheet("Classes with their own lines", "For a class that meets more or less often than others in its term.", [courseBox, el("div", { class: "inline-row" }, [pick, add])]),
      el("div", { class: "save-bar" }, [save, msg]),
    );
    view.replaceChildren(...parts);
  }

  function route() {
    const h = location.hash.slice(1);
    $("loading").hidden = true; view.hidden = false;
    if (h === "setup" && base.manage) return drawSetup();
    if (h.startsWith("student/")) return drawStudent(h.slice(8));
    return drawStudents();
  }

  window.addEventListener("hashchange", () => { if (base) route(); });
  // While the page is open, the list keeps itself current (common.js live).
  window.Insights.liveData("/api/class-attendance", () => base, (d) => { if (!base) return; base = d; return route(); });
  api("/api/class-attendance").then((out) => {
    base = out; route(); guides();
    // Read again if the last read is a few hours old; redraw if anything changed.
    api("/api/class-attendance/refresh", {}).then(async (o) => { if (o && o.read) { await reload(); if (!/setup/.test(location.hash)) route(); } }).catch(() => {});
  }).catch((e) => { $("status").textContent = e.message; $("status").className = "status error"; });

  function guides() {
    if (!I.guides || !base.manage) return;
    I.guides("attendance", [{ id: "attendance-setup", title: "Set up class attendance", auto: !base.config.list.list_id, steps: [
      { title: "Make a list in Blackbaud", text: "In Blackbaud, Reporting → Manage lists: an advanced list with one row per absence or tardy in a class (the student's email, the class, the date, the attendance type, the term). Give the account Insights connects with access to it.", go: "#setup", goText: "Open Setup" },
      { title: "Choose it here", text: "Pick the list. Insights finds the columns by their names; fix any it gets wrong.", target: "#attList" },
      { title: "What each type counts as", text: "Absences, excused absences, tardies, or not counted (field trips, school activities).", target: "What each attendance type counts as" },
      { title: "Set the lines", text: "The school's watch and alert lines, then each term's (full-year classes meet more), and any class's own.", target: "#attWatch" },
      { title: "Save, then read", text: "Save, then Read now on Students. After that, Insights reads the list every few hours while people use it, and advisors hear when an advisee reaches a line.", target: "Save setup" },
    ] }]);
  }
})();
