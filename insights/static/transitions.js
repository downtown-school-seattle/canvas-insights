// Arrivals & exits: a checklist for each student joining or leaving mid-year.
(function () {
  "use strict";

  const I = window.Insights;
  const { el, api, status, plural } = I;
  const $ = (id) => document.getElementById(id);
  const view = $("view"), nav = $("views");
  let base = null;

  const KIND_LABEL = { arrival: "Arriving", exit: "Leaving", staff: "New staff" };
  function setHead(title) { $("title").textContent = title; document.title = title + " · " + $("kicker").textContent; }
  function day(iso) { return iso ? I.day(iso) : ""; }
  function tabs(active) {
    nav.replaceChildren(...[["open", "Open"], ["new", "Start a checklist"], ["closed", "Closed"]].map(([k, t]) =>
      el("a", { href: "#" + k, "aria-current": active === k ? "page" : null, text: t })));
    nav.hidden = false;
  }

  // --- Lists ---------------------------------------------------------------

  function drawList(which) {
    tabs(which);
    setHead("Arrivals & exits");
    const rows = base.cases.filter((c) => (which === "closed") === (c.status === "closed"));
    const card = (c) => el("li", {}, el("a", { class: "case-card", href: "#case/" + c.id }, [
      el("span", { class: "pill pill-" + (c.kind === "exit" ? "leave" : "arrive"), text: KIND_LABEL[c.kind] || c.kind }),
      el("strong", { text: c.student_name }),
      el("span", { class: "muted", text: (c.kind === "exit" ? "Last day " : "First day ") + day(c.date) }),
      c.of ? el("span", { class: "case-progress" }, [el("span", { class: "gs-bar small" }, el("span")), plural(c.done, "step") + " of " + c.of + " done"]) : null,
    ]));
    const list = el("ul", { class: "plain case-list" }, rows.map(card));
    list.querySelectorAll(".case-card").forEach((a, i) => {
      const c = rows[i];
      const bar = a.querySelector(".gs-bar > span");
      if (bar && c.of) bar.style.width = Math.round(100 * c.done / c.of) + "%";
    });
    view.replaceChildren(
      el("p", { class: "lede", text: "A checklist for each student who joins or leaves partway through the year: Canvas classes, their advisor, plans and requests, and who needs to know. Steps tick themselves off as they're done in Insights." }),
      which === "open" ? el("div", { class: "actions-bar" }, el("a", { class: "control primary", href: "#new", text: "Start a checklist" })) : null,
      rows.length ? list : el("div", { class: "sheet pad empty-state" }, el("p", { text: which === "closed" ? "No closed checklists yet." : "No open checklists. Start one when a student is about to join or leave." })),
    );
  }

  // --- Start ---------------------------------------------------------------

  function drawNew() {
    tabs("new");
    setHead("Start a checklist");
    let kind = "arrival", student = null;
    const msg = el("p", { class: "status", role: "status" });
    const pickKind = el("fieldset", { class: "field" }, [el("legend", { text: "Who" }),
      ...[["arrival", "A student joining mid-year", "A new student starting partway through a term."], ["exit", "A student leaving", "Withdrawing or transferring out before the end of the year."],
        ["staff", "New staff", "A teacher or staff member joining: accounts, courses, a mentor, sign-offs and 30/60/90-day check-ins."]]
        .map(([k, t, h]) => el("label", { class: "check" }, [el("input", { type: "radio", name: "kind", value: k, checked: k === kind, on: { change: () => {
          kind = k; dayLabel.textContent = k === "exit" ? "Last day" : "First day"; whoLabel.textContent = k === "staff" ? "Person" : "Student";
          q.placeholder = k === "staff" ? "Type their name" : "Type a student's name"; student = null; chosen.textContent = "Nobody chosen yet."; } } }),
          " ", el("strong", { text: t }), el("span", { class: "hint block", text: h })]))]);
    const q = el("input", { type: "search", id: "tStudent", placeholder: "Type a student's name", autocomplete: "off" });
    const found = el("ul", { class: "plain picks-list" });
    const chosen = el("p", { class: "muted", text: "No student chosen yet." });
    let t = null;
    q.addEventListener("input", () => {
      clearTimeout(t);
      t = setTimeout(async () => {
        const v = q.value.trim();
        if (v.length < 2) { found.replaceChildren(); return; }
        try {
          const out = kind === "staff" ? { students: (await api("/api/people?q=" + encodeURIComponent(v))).people }
            : await api("/api/transitions/students?q=" + encodeURIComponent(v));
          found.replaceChildren(...out.students.map((s) => el("li", {}, el("button", { type: "button", class: "control quiet", text: s.name + (s.email ? " · " + s.email : ""), on: { click: () => {
            student = s; chosen.textContent = "Chosen: " + s.name; chosen.className = ""; found.replaceChildren(); q.value = s.name;
          } } }))), kind !== "exit" && v.length > 3 ? el("li", {}, el("button", { type: "button", class: "control quiet", text: "Not in Canvas yet: use “" + v + "”", on: { click: () => {
            student = { id: 0, name: v }; chosen.textContent = "Chosen: " + v + " (not in Canvas yet)"; chosen.className = ""; found.replaceChildren();
          } } })) : null);
        } catch (e) { found.replaceChildren(el("li", {}, status("error", e.message))); }
      }, 300);
    });
    const dayLabel = el("label", { for: "tDate", text: "First day" });
    const whoLabel = el("label", { for: "tStudent", text: "Student" });
    const when = el("input", { type: "date", id: "tDate" });
    const note = el("textarea", { id: "tNote", rows: "3", placeholder: "Anything the others handling this should know: their last school, a family contact, records requested…" });
    const go = el("button", { type: "button", class: "control primary", text: "Start the checklist", on: { click: async () => {
      if (!student) { msg.textContent = kind === "staff" ? "Choose the person first." : "Choose the student first."; msg.className = "status error"; q.focus(); return; }
      go.disabled = true; msg.textContent = "Starting…"; msg.className = "status";
      try {
        const out = await api("/api/transitions", { kind, student_id: student.id, student_name: student.name, date: when.value, note: note.value });
        base = await api("/api/transitions");
        location.hash = "#case/" + out.id;
      } catch (e) { msg.textContent = e.message; msg.className = "status error"; go.disabled = false; }
    } } });
    view.replaceChildren(el("section", { class: "sheet pad" }, [
      pickKind,
      el("div", { class: "field" }, [whoLabel, q, found, chosen]),
      el("div", { class: "field" }, [dayLabel, when]),
      el("div", { class: "field" }, [el("label", { for: "tNote", text: "Notes" }), note, el("p", { class: "hint", text: "Seen by the people who handle arrivals and exits." })]),
      el("div", { class: "form-foot" }, [go, msg]),
    ]));
  }

  // --- One checklist ---------------------------------------------------------

  async function drawCase(id) {
    tabs("");
    view.replaceChildren(status("", "Loading…"));
    let c;
    try { c = await api("/api/transitions/" + encodeURIComponent(id)); } catch (e) { view.replaceChildren(status("error", e.message)); return; }
    paint(c);
  }

  function paint(c) {
    setHead((KIND_LABEL[c.kind] || "") + ": " + c.student_name);
    const done = c.steps.filter((s) => s.state === "done").length;
    const mentorPart = () => {
      const q = el("input", { type: "search", placeholder: "Type a colleague's name", "aria-label": "Mentor", autocomplete: "off" });
      const found = el("ul", { class: "plain picks-list" });
      let t = null;
      q.addEventListener("input", () => {
        clearTimeout(t);
        t = setTimeout(async () => {
          if (q.value.trim().length < 2) { found.replaceChildren(); return; }
          try {
            const out = await api("/api/people?q=" + encodeURIComponent(q.value.trim()));
            found.replaceChildren(...out.people.map((p) => el("li", {}, el("button", { type: "button", class: "control quiet", text: p.name, on: { click: async () => {
              try { paint(await api("/api/transitions/" + c.id, { mentor: { id: p.id, name: p.name } })); } catch (e) { view.prepend(status("error", e.message)); }
            } } }))));
          } catch (e) { found.replaceChildren(el("li", {}, status("error", e.message))); }
        }, 300);
      });
      return el("div", { class: "field" }, [q, found]);
    };

    // Show the step done (or not) straight away; put it back if Insights refuses.
    const flipStep = (li, on, num) => {
      if (!li) return;
      li.classList.toggle("done", on);
      const t = li.querySelector(".gs-tick"); if (t) t.textContent = on ? "✓" : num;
    };
    const tick = (s, on, li, num) => window.Insights.instant({ apply: () => flipStep(li, on, num), revert: () => flipStep(li, !on, num),
      send: () => api("/api/transitions/" + c.id, { tick: s.key, done: on }), after: paint });
    const stepEl = (s, i) => el("li", { class: "t-step" + (s.state === "done" ? " done" : "") + (s.optional || s.state === "later" ? " optional" : "") }, [
      el("span", { class: "gs-tick", "aria-hidden": "true", text: s.state === "done" ? "✓" : String(i + 1) }),
      el("div", {}, [
        el("h3", { class: "t-title" }, [s.title, s.optional ? el("span", { class: "gs-opt", text: "If it applies" }) : null,
          s.state === "later" ? el("span", { class: "gs-opt", text: "Later" }) : null,
          el("span", { class: "visually-hidden", text: s.state === "done" ? " (done)" : " (not done yet)" })]),
        el("p", { class: "hint", text: s.detail }),
        s.ticked_by ? el("p", { class: "fine", text: "Ticked by " + s.ticked_by + " " + day(s.ticked_at.slice(0, 10)) }) : null,
        (s.links || []).length ? el("p", {}, s.links.flatMap((l, j) => [j ? " · " : "", el("a", { href: l.href, text: l.text })])) : null,
        s.rosters ? rostersPart(c, s.rosters) : null,
        s.canvas ? enrollmentsPart(c) : null,
        s.mentor && c.status !== "closed" && s.state !== "done" ? mentorPart() : null,
        s.mentor && s.state === "done" && c.status !== "closed" ? el("button", { type: "button", class: "control quiet small", text: "Change mentor", on: { click: async () => {
          try { paint(await api("/api/transitions/" + c.id, { mentor: null })); } catch (e) { view.prepend(status("error", e.message)); }
        } } }) : null,
        el("div", { class: "t-actions" }, [
          s.href ? el("a", { class: "control quiet small", href: s.href, text: "Open" }) : null,
          c.status !== "closed" && !s.mentor && (s.manual || s.state !== "done" || s.ticked_by)
            ? el("button", { type: "button", class: "control quiet small", text: s.ticked_by ? "Untick" : "Mark done", on: { click: (e) => tick(s, !s.ticked_by, e.target.closest("li"), String(i + 1)) } }) : null,
        ]),
      ]),
    ]);
    const bar = el("div", { class: "gs-bar" }, el("span"));
    bar.firstChild.style.width = Math.round(100 * done / Math.max(1, c.steps.length)) + "%";
    const close = el("button", { type: "button", class: "control", text: c.status === "closed" ? "Reopen" : "Close the checklist", on: { click: async () => {
      try { paint(await api("/api/transitions/" + c.id, { status: c.status === "closed" ? "open" : "closed" })); base = await api("/api/transitions"); }
      catch (e) { view.prepend(status("error", e.message)); }
    } } });
    view.replaceChildren(
      el("p", { class: "back" }, el("a", { href: "#open", text: "← Every checklist" })),
      el("section", { class: "sheet pad" }, [
        el("p", { class: "lede", text: (c.kind === "exit" ? "Last day " : "First day ") + day(c.date) + ". " + done + " of " + c.steps.length + " steps done." }),
        c.status !== "closed" && c.steps.every((s) => s.state === "done" || s.optional || s.state === "later")
          ? el("p", { class: "all-done" }, [el("span", { "aria-hidden": "true", text: "✓ " }), "Everything that needs doing is done. Close the checklist when you're ready."]) : null,
        bar,
        c.note ? el("p", { class: "prose", text: c.note }) : null,
        el("ol", { class: "plain t-steps" }, c.steps.map(stepEl)),
        el("div", { class: "form-foot" }, [close]),
      ]),
      c.history.length ? el("details", { class: "sheet pad history" }, [el("summary", { text: "History (" + c.history.length + ")" }),
        el("ul", { class: "plain" }, c.history.map((h) => el("li", {}, [el("span", { class: "when", text: day(h.at.slice(0, 10)) }), " " + h.by + ": " + h.what])))]) : null,
    );
  }

  // Arrivals: this student's changes in the newest Courses & rosters compare.
  function rostersPart(c, r) {
    const box = el("div", { class: "t-part" });
    if (!r.run_id) {
      box.append(el("p", { class: "muted", text: "No compare yet." }), el("a", { class: "control small", href: "/blackbaud#rosters", text: "Compare in Courses & rosters" }));
      return box;
    }
    const msg = el("span", { class: "status", role: "status" });
    const todo = r.rows.filter((x) => !(x.result && x.result.ok));
    const rows = el("ul", { class: "plain t-rows" }, r.rows.map((x) => el("li", { class: x.result ? (x.result.ok ? "ok" : "bad") : "" }, [
      el("span", { text: x.label }), x.group ? el("span", { class: "muted", text: " · " + x.group }) : null,
      x.result ? el("span", { class: x.result.ok ? "ok-tag" : "bad-tag", text: x.result.ok ? " Made" : " Didn't work: " + (x.result.message || "") }) : null,
    ])));
    const make = todo.length && !r.undone ? el("button", { type: "button", class: "control primary small", text: "Make " + plural(todo.length, "change") + " in Canvas", on: { click: async () => {
      if (!confirm("Make these changes in Canvas, as you?\n\n" + todo.map((x) => "• " + x.label).join("\n"))) return;
      make.disabled = true; msg.textContent = "Making changes…"; msg.className = "status";
      try {
        let left = 1;
        while (left) { const out = await api("/api/rosters/runs/" + r.run_id + "/apply", { rows: todo.map((x) => x.id) }); left = out.left; }
        drawCase(c.id);
      } catch (e) { msg.textContent = e.message; msg.className = "status error"; make.disabled = false; }
    } } }) : null;
    box.append(el("p", { class: "fine", text: "From the compare of " + day(r.at.slice(0, 10)) + (r.by ? " by " + r.by : "") + ". Changes they need first (a new section, say) are included." }),
      r.rows.length ? rows : null, el("div", { class: "form-foot" }, [make, el("a", { class: "control quiet small", href: "/blackbaud#rosters", text: "Compare again" }), msg]));
    return box;
  }

  // Exits: the student's active enrollments, made inactive after a look.
  function enrollmentsPart(c) {
    const box = el("div", { class: "t-part" });
    const load = el("button", { type: "button", class: "control small", text: "Show their Canvas enrollments" });
    const msg = el("span", { class: "status", role: "status" });
    load.addEventListener("click", async () => {
      load.disabled = true; msg.textContent = "Reading Canvas…"; msg.className = "status";
      try {
        const out = await api("/api/transitions/" + c.id + "/enrollments");
        if (!out.enrollments.length) { box.replaceChildren(el("p", { class: "muted", text: "No active student enrollments in Canvas." })); return; }
        const picked = new Set(out.enrollments.map((e) => e.enrollment_id));
        const list = el("ul", { class: "plain t-rows" }, out.enrollments.map((e) => el("li", {}, el("label", { class: "check" }, [
          el("input", { type: "checkbox", checked: true, on: { change: (ev) => { ev.target.checked ? picked.add(e.enrollment_id) : picked.delete(e.enrollment_id); } } }),
          " " + e.course + (e.term ? " · " + e.term : "")]))));
        const go = el("button", { type: "button", class: "control primary small", text: "Make the ticked ones inactive", on: { click: async () => {
          if (!picked.size) return;
          if (!confirm("Make " + plural(picked.size, "enrollment") + " inactive in Canvas, as you? They can be switched back on in Canvas.")) return;
          go.disabled = true; msg.textContent = "Making them inactive…";
          try {
            const res = await api("/api/transitions/" + c.id + "/enrollments/inactivate", { enrollments: [...picked] });
            const bad = res.results.filter((x) => !x.ok);
            paint(res.case);
            if (bad.length) view.prepend(status("error", "Canvas didn't allow " + bad.map((x) => x.course || x.enrollment_id).join(", ") + ": " + (bad[0].message || "")));
          } catch (e) { msg.textContent = e.message; msg.className = "status error"; go.disabled = false; }
        } } });
        box.replaceChildren(el("p", { class: "fine", text: "Active enrollments as a student. Making them inactive removes the student from the class lists without deleting anything." }), list, el("div", { class: "form-foot" }, [go, msg]));
      } catch (e) { msg.textContent = e.message; msg.className = "status error"; load.disabled = false; }
    });
    box.append(el("div", { class: "form-foot" }, [load, msg]));
    return box;
  }

  function route() {
    const h = location.hash.slice(1);
    $("loading").hidden = true; view.hidden = false;
    if (h.indexOf("case/") === 0) return drawCase(h.slice(5));
    if (h === "new") return drawNew();
    return drawList(h === "closed" ? "closed" : "open");
  }

  window.addEventListener("hashchange", () => { if (base) route(); });
  // While the page is open, the list keeps itself current (common.js live).
  window.Insights.liveData("/api/transitions", () => base, (d) => { if (!base) return; base = d; return route(); });
  api("/api/transitions").then((out) => { base = out; route(); guides(); })
    .catch((e) => { $("status").textContent = e.message; $("status").className = "status error"; });

  function guides() {
    if (!I.guides) return;
    I.guides("transitions", [{ id: "transitions-start", title: "Handle a student joining or leaving", auto: true, steps: [
      { title: "Start a checklist", text: "One checklist per student joining or leaving, or new member of staff: choose which, the person, and their first or last day.", go: "#new", goText: "Open Start a checklist", target: "#tStudent" },
      { title: "Start it", text: "Start the checklist lists every step for that student, in order. Steps Insights can see (their advisor, open plans, upcoming requests) tick themselves off.", target: "Start the checklist", done: () => /^#case\//.test(location.hash) },
      { title: "Classes in Canvas", text: "Arriving: their changes from the newest Courses & rosters compare, made here as you. Leaving: their active enrollments, made inactive here (never deleted).", target: ".t-step" },
      { title: "The rest of the list", text: "Open goes to where each step is done. Mark done is for steps Insights can't see, like accommodations or records sent. Close the checklist when every step is done.", target: "Close the checklist" },
    ] }]);
  }
})();
