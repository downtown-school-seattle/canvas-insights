// Academic records: the graduation audit, next year's course requests, and
// academic standing. Grades come from Blackbaud lists, read when someone runs
// the audit or the standing lists, and are never kept by Insights.
(function () {
  "use strict";

  const I = window.Insights;
  const { el, api, status, plural } = I;
  const $ = (id) => document.getElementById(id);
  const view = $("view"), nav = $("views");
  let base = null;

  const VIEWS = [["audit", "Graduation audit"], ["requests", "Course requests"], ["standing", "Academic standing"], ["setup", "Setup"]];
  const WHAT = { email: "Student's email", name: "Student's name", first: "First name", last: "Last name", student_id: "Student ID",
    code: "Course code", course: "Course", grade: "Grade", credits: "Credits", term: "Term or grading period", year: "School year" };

  function tabs(active) {
    nav.replaceChildren(...VIEWS.map(([k, t]) => el("a", { href: "#" + k, "aria-current": active === k ? "page" : null, text: t })));
    nav.hidden = false;
  }
  function sheet(title, hint, children) {
    return el("section", { class: "sheet pad" }, [el("h2", { class: "sheet-h", text: title }), hint ? el("p", { class: "muted", text: hint }) : null, ...[].concat(children)]);
  }
  function when(iso) { return iso ? new Date(iso).toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }) : ""; }
  function needsList(which) {
    const c = base.config[which];
    return !c.list_id ? el("div", { class: "note-bar" }, ["Choose the Blackbaud " + (which === "transcript" ? "transcript" : "grades") + " list first, on ",
      el("a", { href: "#setup", text: "Setup" }), "."]) : null;
  }

  // --- Graduation audit ---------------------------------------------------------

  let audit = null;
  function drawAudit() {
    tabs("audit");
    const last = base.config.last_audit || {};
    const msg = el("span", { class: "status", role: "status" });
    const run = el("button", { type: "button", class: "control primary", text: audit ? "Run it again" : "Run the audit", disabled: !base.config.transcript.list_id, on: { click: async () => {
      run.disabled = true; msg.textContent = "Reading the transcript list from Blackbaud…"; msg.className = "status";
      try { audit = await api("/api/records/audit", {}); drawAudit(); } catch (e) { msg.textContent = e.message; msg.className = "status error"; run.disabled = false; }
    } } });
    const parts = [
      el("p", { class: "lede", text: "Every current student's 4-year plan counted with Blackbaud's transcript instead of Canvas enrollments: failed, withdrawn and no-credit courses stop counting, Blackbaud's credits are used, and credit Blackbaud has that Canvas doesn't is added." }),
      needsList("transcript"),
      el("div", { class: "form-foot" }, [run, msg, last.at && !audit ? el("span", { class: "muted", text: "Last run " + when(last.at) + " by " + last.by }) : null]),
    ];
    if (audit) {
      let seniors = true, short = true;
      const box = el("div");
      const filters = el("div", { class: "chips" }, [
        el("button", { type: "button", class: "chip", "aria-pressed": "true", text: "Seniors only", on: { click: (e) => { seniors = !seniors; e.target.setAttribute("aria-pressed", String(seniors)); draw(); } } }),
        el("button", { type: "button", class: "chip", "aria-pressed": "true", text: "Short of a requirement", on: { click: (e) => { short = !short; e.target.setAttribute("aria-pressed", String(short)); draw(); } } }),
      ]);
      const draw = () => {
        const rows = audit.students.filter((s) => (!seniors || s.senior) && (!short || s.gaps.length));
        box.replaceChildren(rows.length ? el("div", { class: "table-wrap" }, el("table", { class: "sums audit" }, [
          el("thead", {}, el("tr", {}, ["Student", "Class of", "Advisor", "Short of", "What Blackbaud changed"].map((h) => el("th", { scope: "col", text: h })))),
          el("tbody", {}, rows.map((s) => el("tr", {}, [
            el("th", { scope: "row" }, el("a", { href: "/planner#student/" + s.id, text: s.name })),
            el("td", { text: s.class_of || "" }), el("td", { text: s.advisor }),
            el("td", {}, s.gaps.length ? s.gaps.join(", ") : el("span", { class: "muted", text: "Nothing" })),
            el("td", {}, [
              s.notes.length ? el("ul", { class: "plain small-list" }, s.notes.map((n) => el("li", { text: n }))) : el("span", { class: "muted", text: s.rows ? "Nothing" : "Not in the list" }),
              s.planner_gaps.join() !== s.gaps.join() ? el("span", { class: "block fine", text: "The plan alone shows: " + (s.planner_gaps.join(", ") || "nothing short") }) : null,
            ]),
          ])))])) : el("p", { class: "muted", text: "No students match." }));
      };
      draw();
      parts.push(sheet("Results", plural(audit.students.length, "current student") + " counted" + (audit.unmatched ? "; " + plural(audit.unmatched, "row") + " in the list matched no student (by email, then name)" : "") + ". Grades aren't kept: run it again for the latest.",
        [filters, box]));
    }
    view.replaceChildren(...parts.filter(Boolean));
  }

  // --- Course requests -------------------------------------------------------------

  async function drawRequests() {
    tabs("requests");
    view.replaceChildren(status("", "Loading…"));
    let st;
    try { st = await api("/api/records/requests"); } catch (e) { view.replaceChildren(status("error", e.message)); return; }
    const w = { year: st.window.year, opens: st.window.opens || "", closes: st.window.closes || "", note: st.window.note || "" };
    const msg = el("span", { class: "status", role: "status" });
    const field = (key, label, type) => { const id = "rq-" + key; return el("div", { class: "field" }, [el("label", { for: id, text: label }),
      el(type === "note" ? "textarea" : "input", { id, type: type === "note" ? null : type, rows: type === "note" ? "2" : null, value: w[key], on: { input: (e) => { w[key] = e.target.value; } } })]); };
    const save = el("button", { type: "button", class: "control primary", text: "Save the window", on: { click: async () => {
      msg.textContent = "Saving…"; msg.className = "status";
      try { base.config = (await api("/api/records/config", { requests: w })).config; drawRequests(); } catch (e) { msg.textContent = e.message; msg.className = "status error"; }
    } } });
    const remindMsg = el("span", { class: "status", role: "status" });
    const notSent = st.students.filter((s) => !["submitted", "approved"].includes(s.status));
    const remind = el("button", { type: "button", class: "control", text: "Remind the " + plural(notSent.length, "student") + " who haven't sent theirs", disabled: !notSent.length, on: { click: async () => {
      if (!confirm("Send a Canvas message to " + plural(notSent.length, "student") + " about their " + st.year + " plan?")) return;
      remind.disabled = true; remindMsg.textContent = "Sending…"; remindMsg.className = "status";
      try { const out = await api("/api/records/requests/remind", {}); remindMsg.textContent = "Sent " + out.sent + "."; remindMsg.className = "status ok"; }
      catch (e) { remindMsg.textContent = e.message; remindMsg.className = "status error"; remind.disabled = false; }
    } } });
    const LABEL = { none: "Not started", draft: "Started, not sent", submitted: "Sent to advisor", approved: "Approved", changes: "Changes asked for" };
    const counts = el("dl", { class: "counts" }, Object.entries(LABEL).flatMap(([k, t]) => [el("dt", { text: t }), el("dd", { text: st.counts[k] || 0 })]));
    view.replaceChildren(
      el("p", { class: "lede", text: "Students request next year's courses by planning the year on their 4-year plan and sending it to their advisor. Set when requests are open: students see the deadline on their plan and Home." }),
      sheet("The window", st.open ? "Open now." : "Not open now.", [
        el("div", { class: "form-grid two" }, [field("year", "Requests for", "text"), field("closes", "Due", "date"), field("opens", "Open from (optional)", "date")]),
        field("note", "A note for students (optional)", "note"),
        el("div", { class: "form-foot" }, [save, msg]),
      ]),
      sheet("Where plans stand for " + st.year, "Current students. Approved plans go to the Scheduler with Bring in 4-year plans.", [
        counts,
        el("div", { class: "form-foot" }, [remind, el("a", { class: "control quiet", href: "/api/records/requests.csv", download: "", text: "Download as CSV" }), remindMsg]),
        notSent.length ? el("details", {}, [el("summary", { text: plural(notSent.length, "student") + " not sent yet" }),
          el("ul", { class: "plain small-list" }, notSent.map((s) => el("li", {}, [el("a", { href: "/planner#student/" + s.id, text: s.name }),
            el("span", { class: "muted", text: " · " + LABEL[s.status] + (s.advisor ? " · " + s.advisor : "") })])))]) : null,
      ]),
    );
  }

  // --- Academic standing ------------------------------------------------------------

  let standing = null;
  function drawStanding() {
    tabs("standing");
    const msg = el("span", { class: "status", role: "status" });
    const term = el("select", { id: "stTerm" }, [el("option", { value: "", text: "The latest in the list" })].concat(
      (standing ? standing.terms : []).map((t) => el("option", { value: t, text: t, selected: standing && t === standing.term }))));
    const run = el("button", { type: "button", class: "control primary", text: standing ? "Run again" : "Make the lists", disabled: !base.config.grades.list_id, on: { click: async () => {
      run.disabled = true; msg.textContent = "Reading the grades list from Blackbaud…"; msg.className = "status";
      try { standing = await api("/api/records/standing", { term: term.value }); drawStanding(); } catch (e) { msg.textContent = e.message; msg.className = "status error"; run.disabled = false; }
    } } });
    const rules = base.config.standing;
    const NAMES = { high_honors: "High honors", honors: "Honors", probation: "Academic probation", watch: "Students to watch" };
    const ruleText = {
      high_honors: (r) => "GPA " + r.min_gpa + " or higher, no grade below " + r.lowest,
      honors: (r) => "GPA " + r.min_gpa + " or higher, no grade below " + r.lowest,
      probation: (r) => [r.failing ? "a failing grade" : "", r.below_count ? r.below_count + " or more grades below " + r.below : "", r.max_gpa ? "GPA below " + r.max_gpa : ""].filter(Boolean).join(", or "),
      watch: (r) => (r.below_count || 1) + " or more grades below " + r.below,
    };
    const parts = [
      el("p", { class: "lede", text: "Honor roll, probation and students to watch for one grading period, from Blackbaud's grades and your school's rules (change them on Setup)." }),
      needsList("grades"),
      el("div", { class: "view-head" }, [standing && standing.terms.length ? el("label", { class: "inline-pick", for: "stTerm" }, ["Grading period ", term]) : null, run, msg]),
    ];
    if (standing) {
      for (const k of ["probation", "watch", "high_honors", "honors"]) {
        if (!rules[k].on) continue;
        const rows = standing.lists[k];
        const copy = el("button", { type: "button", class: "control quiet small", text: "Copy the names", on: { click: () => I.copyText(rows.map((r) => r.name).join("\n"), copy) } });
        parts.push(sheet(NAMES[k] + " (" + rows.length + ")", ruleText[k](rules[k]), rows.length ? [
          el("ul", { class: "plain standing-list" }, rows.map((r) => el("li", {}, [el("strong", { text: r.name }), el("span", { class: "muted", text: " · " + r.why })]))),
          el("div", { class: "form-foot" }, copy)] : el("p", { class: "muted", text: "Nobody this period." })));
      }
      parts.push(el("p", { class: "fine", text: plural(standing.students, "student") + " in the list" + (standing.term ? " for " + standing.term : "") + ". Made " + when(standing.at) + "; grades aren't kept, so make the lists again for the latest." }));
    }
    view.replaceChildren(...parts.filter(Boolean));
  }

  // --- Setup ------------------------------------------------------------------------

  async function drawSetup() {
    tabs("setup");
    const cfg = JSON.parse(JSON.stringify(base.config));
    const parts = [];
    if (!base.blackbaud) parts.push(el("div", { class: "note-bar" }, ["Connect Blackbaud first: ", el("a", { href: "/blackbaud#setup", text: "Blackbaud → Setup" }), ". Lists are read with that connection."]));
    let lists = [];
    if (base.blackbaud) {
      try { lists = (await api("/api/records/lists")).lists; } catch (e) { parts.push(status("error", e.message)); }
    }
    const listPart = (which, title, hint) => {
      const c = cfg[which];
      const colsBox = el("div");
      const sel = el("select", { id: "ls-" + which, on: { change: async () => {
        c.list_id = Number(sel.value); c.name = sel.selectedOptions[0] ? sel.selectedOptions[0].textContent : ""; c.columns = {};
        await showCols();
      } } }, [el("option", { value: "0", text: lists.length ? "Choose a list" : "No lists to choose from" })].concat(lists.map((l) =>
        el("option", { value: String(l.id), text: (l.category ? l.category + " · " : "") + l.name, selected: l.id === c.list_id }))));
      const showCols = async () => {
        if (!c.list_id) { colsBox.replaceChildren(); return; }
        colsBox.replaceChildren(status("", "Reading the list's columns…"));
        try {
          const out = await api("/api/records/lists/" + c.list_id + "/columns");
          const found = Object.assign({}, out.found, c.columns);
          colsBox.replaceChildren(el("p", { class: "hint", text: plural(out.rows, "row") + " read. Insights found these columns by their names; change any that's wrong." }),
            el("div", { class: "form-grid two" }, Object.entries(WHAT).map(([k, t]) => {
              const id = "col-" + which + "-" + k;
              return el("div", { class: "field" }, [el("label", { for: id, text: t }), el("select", { id, on: { change: (e) => { c.columns[k] = e.target.value; } } },
                [el("option", { value: "", text: "—" })].concat(out.columns.map((n) => el("option", { value: n, text: n, selected: found[k] === n }))))]);
            })));
        } catch (e) { colsBox.replaceChildren(status("error", e.message)); }
      };
      if (c.list_id) showCols();
      return sheet(title, hint, [el("div", { class: "field" }, [el("label", { for: "ls-" + which, text: "Blackbaud list" }), sel]), colsBox]);
    };
    parts.push(
      el("p", { class: "lede", text: "Blackbaud's API doesn't let staff read grades directly, so make two advanced lists in Blackbaud (Reporting → Manage lists) and choose them here. The account Insights connects to Blackbaud with needs access to them." }),
      listPart("transcript", "Transcript list (graduation audit)", "One row per student per course: the student's email (or name), the course code and title, the final grade, the credits earned, and the school year."),
      listPart("grades", "Grades list (academic standing)", "One row per student per course for each grading period: the student's email (or name), the course, the grade, and the grading period."),
    );
    const failing = el("input", { type: "text", id: "failing", value: cfg.failing.join(", ") });
    const ruleBox = el("div", { class: "rules" }, Object.entries({ high_honors: "High honors", honors: "Honors", probation: "Academic probation", watch: "Students to watch" }).map(([k, t]) => {
      const r = cfg.standing[k];
      const num = (f, label, step) => el("label", { class: "inline-pick" }, [label + " ", el("input", { type: "number", class: "short", step: step || "0.01", min: "0", value: String(r[f]), on: { input: (e) => { r[f] = e.target.value; } } })]);
      const letter = (f, label) => el("label", { class: "inline-pick" }, [label + " ", el("select", { on: { change: (e) => { r[f] = e.target.value; } } },
        Object.keys(base.scale).map((g) => el("option", { value: g, text: g, selected: r[f] === g })))]);
      const fields = k === "probation" ? [num("failing", "Failing grades", "1"), num("below_count", "or this many grades", "1"), letter("below", "below"), num("max_gpa", "or GPA below")]
        : k === "watch" ? [num("below_count", "This many grades", "1"), letter("below", "below")]
          : [num("min_gpa", "GPA at least"), letter("lowest", "no grade below")];
      return el("fieldset", { class: "field" }, [el("legend", {}, el("label", { class: "check" }, [el("input", { type: "checkbox", checked: r.on, on: { change: (e) => { r.on = e.target.checked; } } }), " " + t])),
        el("div", { class: "inline-row" }, fields)]);
    }));
    const msg = el("span", { class: "status", role: "status" });
    const save = el("button", { type: "button", class: "control primary", text: "Save setup", on: { click: async () => {
      msg.textContent = "Saving…"; msg.className = "status";
      try {
        base.config = (await api("/api/records/config", { transcript: cfg.transcript, grades: cfg.grades, failing: failing.value, standing: cfg.standing })).config;
        msg.textContent = "Saved."; msg.className = "status ok";
      } catch (e) { msg.textContent = e.message; msg.className = "status error"; }
    } } });
    parts.push(sheet("Grades and the school's rules", "GPA uses a 4-point scale (A = 4, A- = 3.7 … F = 0), weighted by credits when the list has them. Grades that aren't letters (P, NC) don't count toward GPA.", [
      el("div", { class: "field" }, [el("label", { for: "failing", text: "Grades that earn no credit" }), el("p", { class: "hint", text: "Separated by commas." }), failing]),
      ruleBox,
    ]), el("div", { class: "save-bar" }, [save, msg]));
    view.replaceChildren(...parts);
  }

  function route() {
    const h = location.hash.slice(1);
    $("loading").hidden = true; view.hidden = false;
    if (h === "requests") return drawRequests();
    if (h === "standing") return drawStanding();
    if (h === "setup") return drawSetup();
    return drawAudit();
  }

  window.addEventListener("hashchange", () => { if (base) route(); });
  api("/api/records").then((out) => { base = out; route(); guides(); })
    .catch((e) => { $("status").textContent = e.message; $("status").className = "status error"; });

  function guides() {
    if (!I.guides) return;
    I.guides("records", [{ id: "records-setup", title: "Set up academic records", auto: !base.config.transcript.list_id && !base.config.grades.list_id, steps: [
      { title: "Make two lists in Blackbaud", text: "Blackbaud's API doesn't let staff read grades, so build two advanced lists in Blackbaud: a transcript (final grades and credits) and term grades. Give the account Insights connects with access to them.", go: "#setup", goText: "Open Setup" },
      { title: "Choose them here", text: "Pick each list. Insights reads its columns and finds the student, course, grade and credits by their names; fix any it gets wrong, then save.", target: "#ls-transcript" },
      { title: "Your school's rules", text: "Which grades earn no credit, and the rules for honors, high honors, probation and the watch list.", target: "#failing" },
      { title: "Run the audit", text: "The graduation audit counts each student's plan with Blackbaud's grades and lists the seniors short of a requirement.", go: "#audit", goText: "Open the audit", target: "Run the audit" },
      { title: "Next year's requests", text: "Set when course requests are due; students see it on their plan and Home. Remind the ones who haven't sent theirs.", go: "#requests", goText: "Open Course requests", target: "Save the window" },
    ] }]);
  }
})();
