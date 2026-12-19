// 4-year planner: what a student has taken, is taking and plans to take,
// against the graduation requirements. Builds the DOM with textContent only.
(function () {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const view = $("view");
  const nav = $("views");
  const csrf = (document.querySelector('meta[name="csrf-token"]') || {}).content || "";
  let base = null;     // /api/planner
  let plan = null;     // the plan on screen
  let roster = null;   // /api/planner/students, for advisors
  let hiddenCount = 0; // stored plans of students not in an active course
  let myAdvisees = new Set(); // the signed-in advisor's own students
  const SCHOOL = $("kicker").textContent;

  // --- Helpers -------------------------------------------------------------

  function el(tag, attrs, children) {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v === null || v === undefined || v === false) continue;
      if (k === "class") node.className = v;
      else if (k === "text") node.textContent = v;
      else if (k === "on") for (const [ev, fn] of Object.entries(v)) node.addEventListener(ev, fn);
      else if (k === "value") node.value = v;
      else if (k === "checked") node.checked = !!v;
      else node.setAttribute(k, v === true ? "" : v);
    }
    for (const c of [].concat(children || [])) {
      if (c === null || c === undefined || c === false) continue;
      node.append(c instanceof Node ? c : document.createTextNode(String(c)));
    }
    return node;
  }
  function status(kind, text) { return el("p", { class: "status" + (kind ? " " + kind : ""), role: "status", text }); }
  function when(iso) { return iso ? new Date(iso).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" }) : ""; }
  const FRAC = { 0.25: "¼", 0.5: "½", 0.75: "¾" };
  function fmt(n) {
    n = Math.round((Number(n) || 0) * 4) / 4;
    const whole = Math.floor(n), part = n - whole;
    if (!part) return String(whole);
    return (whole ? String(whole) : "") + FRAC[part];
  }
  const plural = (n, one, many) => n + " " + (n === 1 ? one : many || one + "s");
  function credits(n) { return fmt(n) + " " + (n > 0 && n <= 1 ? "credit" : "credits"); }
  const KNOWN = ["english", "language", "math", "science", "history", "art", "health", "pe", "interdisciplinary", "electives"];
  function subjClass(id) { return "s-" + (KNOWN.includes(id) ? id : "other"); }
  function reqName(id) { const r = (base.requirements || []).find((x) => x.id === id); return r ? r.name : "Electives"; }
  function canvasName(item) { return item.name || item.code || "Course"; }

  async function api(path, body) {
    const opts = { credentials: "same-origin", headers: {} };
    if (body !== undefined) {
      opts.method = "POST";
      opts.headers["Content-Type"] = "application/json";
      opts.headers["X-CSRF-Token"] = csrf;
      opts.body = JSON.stringify(body);
    }
    let resp, out = {};
    try { resp = await fetch(path, opts); } catch (e) { throw new Error("Couldn't reach Insights. Check your connection and try again."); }
    try { out = await resp.json(); } catch (e) { /* not JSON */ }
    if (resp.status === 401 && out.reauth_url) { window.Insights.reauth(out.reauth_url); throw new Error("Signing you in to Canvas…"); }
    if (!resp.ok) throw new Error(out.message || "Something went wrong (HTTP " + resp.status + ").");
    if (opts.method === "POST" && window.Insights) window.Insights.clearCache();
    return out;
  }

  // Run a change, show its result in `msg`, and redraw with the plan that comes back.
  async function act(msg, fn) {
    if (msg) { msg.textContent = "Saving…"; msg.className = "status"; }
    try {
      let out = await fn();
      if (out && out.columns && out.can && out.can.sample) out = await reflow(out);
      if (out && out.columns) { plan = out; drawPlan(); }
      return out;
    } catch (e) {
      if (msg) { msg.textContent = e.message; msg.className = "status error"; }
      else announce(e.message, true);
      return null;
    }
  }
  const live = el("p", { class: "visually-hidden", role: "status", "aria-live": "polite" });
  document.body.append(live);
  function announce(text, bad) {
    live.textContent = text;
    if (bad) {
      const box = $("planError");
      if (box) { box.textContent = text; box.hidden = false; }
    }
  }

  // --- Bricks: one per half credit ------------------------------------------------
  // Solid = earned, striped = this year, outlined = planned, dashed = still needed.

  function bricks(r, label) {
    const row = el("span", { class: "bricks " + subjClass(r.id), "aria-hidden": "true" });
    const add = (n, cls) => { for (let i = 0; i < Math.round(n * 2); i++) row.append(el("span", { class: "brick " + cls })); };
    add(r.earned, "earned"); add(r.current, "current"); add(r.planned, "planned"); add(r.missing, "missing");
    if (label) row.setAttribute("title", label);
    return row;
  }
  function reqSentence(r) {
    if (!r.credits) return r.waived ? "Waived" : "Not required";
    const parts = [fmt(r.earned) + " of " + fmt(r.credits) + " earned"];
    if (r.current) parts.push(fmt(r.current) + " this year");
    if (r.planned) parts.push(fmt(r.planned) + " planned");
    if (r.missing) parts.push(fmt(r.missing) + " still needed");
    return parts.join(", ");
  }

  function legend() {
    const k = (cls, text) => el("li", {}, [el("span", { class: "brick " + cls, "aria-hidden": "true" }), text]);
    return el("ul", { class: "brick-key", "aria-label": "Key" }, [
      k("earned", "Earned"), k("current", "This year"), k("planned", "Planned"), k("missing", "Still needed")]);
  }

  // --- One student's plan -------------------------------------------------------------

  function summaryLine(p) {
    const t = p.totals;
    const need = p.gaps.filter((g) => g.missing).length;
    const checks = p.gaps.filter((g) => !g.missing).length;
    const head = el("p", { class: "plan-lede" });
    head.append(el("strong", { class: "big", text: fmt(t.earned) }), " of " + fmt(t.required) + " credits earned");
    if (t.current) head.append(", " + fmt(t.current) + " in progress");
    if (t.planned) head.append(", " + fmt(t.planned) + " planned");
    head.append(".");
    const verdict = p.on_track
      ? el("p", { class: "verdict ok", text: t.planned || t.current ? "Every requirement is covered once this year and the plan are done." : "Every requirement is met." })
      : el("p", { class: "verdict gap" }, ["Not covered yet: ", p.gaps.map((g) => g.missing ? g.name + " (" + credits(g.missing) + ")" : g.name).join("; "), "."]);
    if (need + checks === 0 && !t.required) verdict.textContent = "";
    return el("div", { class: "plan-summary" }, [head, verdict]);
  }

  function itemBlock(item, col) {
    const can = plan.can;
    const blk = el("li", { class: "blk " + subjClass(item.subject) + " st-" + item.status });
    blk.style.setProperty("--cr", String(Math.max(0.5, Math.min(2, item.credits || 0.5))));
    const sub = [];
    if (isGoa(item)) sub.push("GOA");
    else if (item.code) sub.push(item.code);
    sub.push(credits(item.credits));
    if (item.status === "current") sub.push("this year");
    if (item.status === "planned") sub.push("planned");
    if (item.status === "none") sub.push("no credit");
    blk.append(
      el("span", { class: "blk-name", text: canvasName(item) }),
      el("span", { class: "blk-sub", text: sub.join(", ") }),
    );
    const tags = [];
    if (item.counts_as === "electives") tags.push("Counts as an elective");
    else if (item.subject !== "electives") tags.push(reqName(item.subject));
    if (item.lab && item.subject === "science") tags.push("Lab");
    if (item.kind === "transfer") tags.push("Transfer" + (item.school ? ": " + item.school : ""));
    if (isGoa(item)) tags.push("Global Online Academy");
    if (item.auto) tags.push("Suggested");
    if (item.summer) tags.push("Over the summer" + (item.where ? ": " + item.where : ""));
    if (item.kind === "summer") tags.push("Summer" + (item.school ? ": " + item.school : ""));
    if (item.source === "record" && item.hours) tags.push(fmt(item.hours) + " hours");
    if (tags.length) blk.append(el("span", { class: "blk-tag", text: tags.join(". ") }));
    if (item.note) blk.append(el("span", { class: "blk-note", text: item.note }));

    if (item.source === "plan" && can.plan && col.when !== "past") {
      blk.append(el("button", { class: "blk-x", type: "button", "aria-label": "Remove " + canvasName(item) + " from the plan", text: "×", on: { click: () => {
        const label = col.year;
        const courses = col.items.filter((i) => i.source === "plan" && i.id !== item.id).map(planCourse);
        const body = { year: label, courses };
        // A suggestion removed stays removed: nothing's suggested in that subject that year.
        if (item.auto) body.no_flow = [...new Set((col.plan.no_flow || []).concat([item.subject]))];
        act(null, () => api(studentUrl() + "/plan", body)).then((out) => { if (out) announce(canvasName(item) + " removed."); });
      } } }));
    }
    if (item.source === "canvas" && can.record) blk.append(overrideEditor(item));
    return blk;
  }

  function planCourse(i) { return { id: i.id, code: i.code, name: i.name, subject: i.subject, credits: i.credits, provider: i.provider || "", summer: !!i.summer, where: i.where || "", auto: !!i.auto }; }

  // Sample plans fill themselves in: from what's been taken or planned so far,
  // each later year gets the usual next course in each subject (marked
  // "Suggested"). Courses someone chose stay put; removing a suggestion keeps
  // that subject empty for that year; changing an earlier year redoes the
  // suggestions after it.
  function flowPlan(p) {
    const cols = p.columns;
    const taken = new Set(beforeEntry().map((c) => c.code.toLowerCase()));
    const active = new Set();  // subjects with a numbered course so far
    const note = (i) => { const c = (i.code || "").toLowerCase(); if (c) { taken.add(c); if (codeStep(i.code)) active.add(i.subject); } };
    const changes = [];
    for (const col of cols) {
      const plannable = !col.before_entry && col.when !== "past";
      if (!plannable) { col.items.filter((i) => i.status !== "none").forEach(note); continue; }
      const fixed = col.items.filter((i) => !(i.source === "plan" && i.auto));
      const have = new Set(fixed.map((i) => i.subject));
      const skip = new Set(col.plan.no_flow || []);
      const plannedHere = new Set(fixed.map((i) => (i.code || "").toLowerCase()).filter(Boolean));
      const autos = [];
      for (const subject of active) {
        if (have.has(subject) || skip.has(subject)) continue;
        const pick = options(subject, taken, plannedHere).find((o) => o.rank === "next");
        if (pick) { autos.push({ ...pick.c, id: "", auto: true }); plannedHere.add(pick.c.code.toLowerCase()); }
      }
      const before = col.items.filter((i) => i.source === "plan" && i.auto).map((i) => i.code).sort().join("|");
      const after = autos.map((i) => i.code).sort().join("|");
      if (before !== after) changes.push({ year: col.year, courses: fixed.filter((i) => i.source === "plan").map(planCourse).concat(autos) });
      fixed.concat(autos).forEach(note);
    }
    return changes;
  }

  async function reflow(out) {
    for (let n = 0; n < 4; n++) {  // each year's suggestions can change the next year's
      const changes = flowPlan(out);
      if (!changes.length) break;
      for (const ch of changes) out = await api("/api/planner/students/" + out.student.id + "/plan", ch);
    }
    return out;
  }
  const summerLabel = (col) => "Summer before grade " + col.grade;
  const isGoa = (c) => c && c.provider === "goa";
  function studentUrl() { return "/api/planner/students/" + plan.student.id; }
  // The academic core (English, math...) shows first; art, PE, health and the
  // rest show apart from it. Setup says which requirements are core.
  const coreIds = () => new Set((base.requirements || []).filter((r) => r.core).map((r) => r.id));
  const OTHER_LABEL = "Art, PE, health and more";
  // Courses everyone takes before joining (Algebra 1, say): never offered, but
  // they count as taken when working out what comes next.
  const beforeEntry = () => base.before_entry || [];

  // How one Canvas course counts, for the people named for the planner.
  function overrideEditor(item) {
    const d = el("details", { class: "blk-edit" });
    const subj = el("select", { "aria-label": "Counts toward" }, base.requirements.map((r) => el("option", { value: r.id, text: r.name })));
    subj.value = item.subject;
    const cr = el("input", { type: "number", step: "0.25", min: "0", max: "4", value: String(item.credits), "aria-label": "Credits" });
    const lab = el("input", { type: "checkbox", checked: item.lab });
    const none = el("input", { type: "checkbox", checked: item.no_credit });
    const note = el("input", { type: "text", value: item.note || "", maxlength: "300", placeholder: "Why (optional)", "aria-label": "Why" });
    const msg = el("p", { class: "status", role: "status" });
    const save = (body) => act(msg, () => api(studentUrl() + "/courses/" + item.course_id, body));
    d.append(el("summary", { text: "How it counts" }), el("div", { class: "blk-form" }, [
      el("label", {}, ["Counts toward ", subj]),
      el("label", {}, ["Credits ", cr]),
      el("label", { class: "check" }, [lab, " Lab science"]),
      el("label", { class: "check" }, [none, " No credit"]),
      note,
      el("div", { class: "row" }, [
        el("button", { class: "control primary", type: "button", text: "Save", on: { click: () => save({ subject: subj.value, credits: cr.value, lab: lab.checked, no_credit: none.checked, note: note.value }) } }),
        el("button", { class: "control quiet", type: "button", text: "Reset", on: { click: () => save({}) } }),
      ]),
      msg,
    ]));
    return d;
  }

  function planStatus(col) {
    const s = col.plan.status;
    if (col.when === "past") return null;
    const map = {
      draft: ["draft", "Draft"], submitted: ["waiting", "Waiting for an advisor"],
      approved: ["approved", "Approved"], changes: ["changes", "Changes asked for"],
    };
    const [cls, text] = map[s] || map.draft;
    const hasPlan = col.items.some((i) => i.source === "plan");
    if (s === "draft" && (!hasPlan || plan.can.sample)) return null;
    const box = el("div", { class: "plan-state " + cls }, [el("span", { class: "state-dot", "aria-hidden": "true" }), el("strong", { text })]);
    if (s === "approved" && col.plan.decided_by) box.append(el("span", { class: "muted", text: " by " + col.plan.decided_by + ", " + when(col.plan.decided_at) }));
    if (col.plan.note) box.append(el("p", { class: "plan-note", text: col.plan.note }));
    return box;
  }

  function columnActions(col) {
    const can = plan.can;
    if (col.when === "past" || col.before_entry) return null;
    const out = el("div", { class: "col-actions" });
    const hasPlan = col.items.some((i) => i.source === "plan");
    if (can.plan) {
      out.append(addCourse(col));
      if (hasPlan && !can.sample && col.plan.status !== "submitted" && col.plan.status !== "approved") {
        const msg = el("p", { class: "status", role: "status" });
        out.append(el("button", { class: "control primary send", type: "button", text: "Send to my advisor", on: { click: () =>
          act(msg, () => api(studentUrl() + "/plan/submit", { year: col.year })).then((o) => { if (o) announce("Sent. Your advisor will look at it."); }) } }), msg);
      }
    }
    if (can.approve && col.plan.status === "submitted") out.append(el("p", { class: "muted small", text: "Approve it or ask for changes at the top of the page." }));
    return out.childNodes.length ? out : null;
  }

  function decide(col) {
    const note = el("textarea", { rows: "3", maxlength: "1000", "aria-label": "Note for the student", placeholder: "Note for the student (needed to ask for changes)" });
    const msg = el("p", { class: "status", role: "status" });
    const send = (decision) => act(msg, () => api(studentUrl() + "/plan/decision", { year: col.year, decision, note: note.value }))
      .then((o) => { if (o) { announce(decision === "approve" ? "Plan approved." : "Changes asked for."); roster = null; } });
    return el("div", { class: "decide" }, [note, el("div", { class: "row" }, [
      el("button", { class: "control primary", type: "button", text: "Approve " + col.year, on: { click: () => send("approve") } }),
      el("button", { class: "control", type: "button", text: "Ask for changes", on: { click: () => send("changes") } }),
    ]), msg]);
  }

  // The course picker: the school's course list, searchable, grouped by requirement.
  function addCourse(col) {
    const d = el("details", { class: "add-course" });
    const q = el("input", { type: "search", placeholder: "Search courses", "aria-label": "Search courses for " + col.year, autocomplete: "off" });
    const list = el("ul", { class: "pick-list" });
    const msg = el("p", { class: "status", role: "status" });
    const planned = () => col.items.filter((i) => i.source === "plan").map(planCourse);
    // Over the summer before this year, for credit (and where).
    const summer = el("input", { type: "checkbox", "aria-label": "Over the summer before grade " + col.grade });
    const whereSummer = el("input", { type: "text", maxlength: "120", placeholder: "Where, e.g. a summer program", "aria-label": "Where over the summer", hidden: true });
    summer.addEventListener("change", () => { whereSummer.hidden = !summer.checked; if (summer.checked) whereSummer.focus(); });
    const add = (c) => {
      const course = summer.checked ? { ...c, summer: true, where: whereSummer.value.trim() } : c;
      return act(msg, () => api(studentUrl() + "/plan", { year: col.year, courses: planned().concat([course]) }))
        .then((o) => { if (o) announce((c.name || c.code) + (summer.checked ? " added for the summer before " : " added to ") + col.year + "."); });
    };
    const summerRow = col.when === "future" ? el("div", { class: "summer-pick" }, [el("label", { class: "check" }, [summer, " " + summerLabel(col) + ", for credit"]), whereSummer]) : null;
    const taken = new Set(plan.columns.flatMap((c) => c.items).map((i) => (i.code || "").toLowerCase()).filter(Boolean));
    const draw = () => {
      const term = q.value.trim().toLowerCase();
      const rows = (base.catalog || []).filter((c) => !taken.has(c.code.toLowerCase()) &&
        (!term || (c.name + " " + c.code + " " + reqName(c.subject)).toLowerCase().includes(term)));
      const groups = {};
      rows.forEach((c) => { const g = isGoa(c) ? "goa" : c.subject; (groups[g] = groups[g] || []).push(c); });
      const core = coreIds();
      const keys = Object.keys(groups).filter((g) => g !== "goa");
      const order = keys.filter((g) => core.has(g)).concat(keys.filter((g) => !core.has(g)), groups.goa ? ["goa"] : []);
      list.replaceChildren(...order.map((s) => el("li", { class: "pick-group" + (s === "goa" ? " pick-goa" : "") }, [
        el("p", { class: "pick-h " + (s === "goa" ? "goa-h" : subjClass(s)), text: s === "goa" ? "Global Online Academy" : reqName(s) }),
        el("ul", {}, groups[s].slice(0, 40).map((c) => el("li", {}, el("button", { type: "button", class: "pick " + subjClass(c.subject), on: { click: () => add(c) } }, [
          el("span", { class: "pick-name", text: c.name }),
          el("span", { class: "muted", text: " " + (isGoa(c) ? "counts toward " + reqName(c.subject) : c.code) + ", " + credits(c.credits) + (c.lab ? ", lab" : "") }),
          c.note && !(isGoa(c) && c.note === "Global Online Academy") ? el("span", { class: "pick-note", text: c.note }) : null,
        ])))),
      ])));
      if (!rows.length) list.append(el("li", { class: "muted", text: base.catalog.length ? "Nothing matches. Add it below if it's not on the list." : "The course list is empty. Add your course below." }));
    };
    q.addEventListener("input", draw);
    d.addEventListener("toggle", () => { if (d.open) { draw(); q.focus(); } });

    // Something not on the list: Global Online Academy, a summer course.
    const name = el("input", { type: "text", maxlength: "160", placeholder: "Course name", "aria-label": "Course name" });
    const subj = el("select", { "aria-label": "Counts toward" }, base.requirements.map((r) => el("option", { value: r.id, text: r.name })));
    subj.value = "electives";
    const cr = el("select", { "aria-label": "Credits" }, [["0.5", "½ credit"], ["1", "1 credit"]].map(([v, t]) => el("option", { value: v, text: t })));
    cr.value = "1";
    cr.value = base.goa ? "0.5" : "1";
    const where = base.goa ? el("select", { "aria-label": "Where", on: { change: () => { cr.value = where.value === "goa" ? "0.5" : "1"; } } }, [["goa", "Global Online Academy"], ["", "Somewhere else (a summer course…)"]].map(([v, t]) => el("option", { value: v, text: t }))) : null;
    const other = el("details", { class: "other-course" }, [el("summary", { text: base.goa ? "A GOA course, or one not on the list?" : "Not on the list?" }), el("div", { class: "row wrap" }, [where, name, subj, cr,
      el("button", { class: "control", type: "button", text: "Add", on: { click: () => { if (name.value.trim()) add({ name: name.value.trim(), subject: subj.value, credits: cr.value, code: "", provider: where ? where.value : "" }); } } })].filter(Boolean))]);

    d.append(el("summary", { class: "control add-btn", text: "Add a course" }), el("div", { class: "pick" }, [summerRow, q, list, other, msg].filter(Boolean)));
    return d;
  }

  function wall(p) {
    const cols = p.columns.map((col) => {
      const head = el("div", { class: "col-head" }, [
        el("h2", { class: "grade", text: "Grade " + col.grade }),
        el("p", { class: "col-year" }, [col.year, col.when === "now" ? el("span", { class: "now", text: "Now" }) : null]),
        el("p", { class: "col-credits", text: credits(col.credits) }),
        col.before_entry ? el("p", { class: "col-before", text: "Before joining" }) : null,
      ]);
      const items = el("ul", { class: "blks", "aria-label": "Grade " + col.grade + " courses" });
      const anyCore = col.items.some((i) => i.core && !i.summer);
      let divided = false;
      for (const i of col.items) {
        // A quiet line between the academic core and the rest.
        if (anyCore && !divided && !i.summer && !i.core) {
          items.append(el("li", { class: "blk-divide", text: OTHER_LABEL }));
          divided = true;
        }
        items.append(itemBlock(i, col));
      }
      if (!col.items.length) {
        items.append(el("li", { class: "blk-empty", text: col.before_entry ? "Before joining. Transfer credit shows here." : col.when === "future" || p.can.sample ? "Nothing planned yet." : "No courses in Canvas." }));
      }
      return el("section", { class: "col when-" + col.when + (col.before_entry ? " before" : ""), "aria-label": "Grade " + col.grade + ", " + col.year }, [
        head, planStatus(col), items, columnActions(col)]);
    });
    const out = el("div", { class: "wall" }, cols);
    if (p.other && p.other.length) {
      out.append(el("section", { class: "col other" }, [el("div", { class: "col-head" }, [el("h2", { class: "grade", text: "Outside these years" })]),
        el("ul", { class: "blks" }, p.other.map((i) => itemBlock(i, { when: "past", items: [] })))]));
    }
    return out;
  }

  function requirementsPanel(p) {
    const row = (r) => el("li", { class: "req" + (r.missing ? " short" : "") }, [
      el("span", { class: "req-name", text: r.name }),
      bricks(r, reqSentence(r)),
      el("span", { class: "req-text", text: reqSentence(r) }),
      r.waived ? el("span", { class: "req-check", text: fmt(r.waived) + " waived" }) : null,
      ...r.checks.map((c) => el("span", { class: "req-check " + (c.met ? "met" : "unmet") }, [el("span", { "aria-hidden": "true", text: c.met ? "✓ " : "○ " }), c.label + (c.met ? (c.state === "earned" ? "" : c.state === "current" ? " (this year)" : " (planned)") : ": not yet")])),
    ]);
    const core = p.requirements.filter((r) => r.core);
    const other = p.requirements.filter((r) => !r.core);
    const head = el("div", { class: "sheet-h-row" }, [el("h2", { class: "sheet-h", text: "Graduation requirements" }), legend()]);
    if (!core.length) return el("section", { class: "sheet pad reqs" }, [head, el("ul", { class: "req-list" }, p.requirements.map(row))]);
    // Service hours sit with art, PE and health, apart from the academic core.
    const s = p.service;
    const service = s.needed ? el("li", { class: "req req-service" + (s.done < s.needed ? " short" : "") }, [
      el("span", { class: "req-name", text: "Service learning" }),
      (() => { const bar = el("span", { class: "meter", "aria-hidden": "true" }, el("span", { class: "fill" + (s.done >= s.needed ? " done" : "") })); bar.firstChild.style.setProperty("width", Math.min(100, (s.done / s.needed) * 100) + "%"); return bar; })(),
      el("span", { class: "req-text", text: fmt(s.done) + " of " + fmt(s.needed) + " hours" }),
    ]) : null;
    return el("section", { class: "sheet pad reqs" }, [head,
      el("h3", { class: "req-group", text: "Academic core" }),
      el("ul", { class: "req-list" }, core.map(row)),
      other.length || service ? el("h3", { class: "req-group other", text: OTHER_LABEL }) : null,
      other.length || service ? el("ul", { class: "req-list req-other" }, other.map(row).concat(service ? [service] : [])) : null,
    ].filter(Boolean));
  }

  function servicePanel(p) {
    const s = p.service;
    const years = s.years.map((y) => {
      const pct = y.needed ? Math.min(100, (y.hours / y.needed) * 100) : 100;
      const bar = el("span", { class: "meter", "aria-hidden": "true" }, el("span", { class: "fill" + (y.hours >= y.needed ? " done" : "") }));
      bar.firstChild.style.setProperty("width", pct + "%");
      return el("li", { class: y.current ? "cur" : "" }, [
        el("span", { class: "svc-year", text: "Grade " + y.grade }), bar,
        el("span", { class: "svc-hours", text: fmt(y.hours) + " of " + fmt(y.needed) + " hours" + (y.past && y.hours < y.needed ? ", short" : "") }),
      ]);
    });
    const pe = p.requirements.find((r) => r.id === "pe");
    return el("section", { class: "sheet pad side" }, [
      el("h2", { class: "sheet-h", text: "Service learning" }),
      el("p", { class: "muted", text: fmt(base.rules.service_hours_per_year) + " hours each year you're here. " + fmt(s.done) + " of " + fmt(s.needed) + " so far." }),
      s.years.length ? el("ul", { class: "svc" }, years) : el("p", { class: "muted", text: "Set the class year to see this." }),
      el("h2", { class: "sheet-h", text: "PE" }),
      el("p", { class: "muted", text: fmt(p.pe_hours) + " hours recorded" + (pe ? ", " + fmt(pe.earned) + " of " + fmt(pe.credits) + " credits. " : ". ") + fmt(base.rules.pe_hours_per_half_credit) + " hours of a class or sport is half a credit." }),
    ]);
  }

  function recordsPanel(p) {
    if (!p.can.record && !p.records.length) return null;
    const kinds = base.record_kinds;
    const list = el("ul", { class: "plain records" }, p.records.map((r) => el("li", {}, [
      el("span", { class: "rec-kind", text: kinds[r.kind] || r.kind }),
      el("span", { text: (r.title || reqName(r.subject)) + (r.hours ? ", " + fmt(r.hours) + " hours" : "") + (r.credits ? ", " + credits(r.credits) + (r.kind === "waiver" ? " waived" : " toward " + reqName(r.subject)) : "") + (r.year ? ", " + r.year + "-" + String(r.year + 1).slice(2) : "") }),
      r.note ? el("span", { class: "muted", text: r.note }) : null,
      el("span", { class: "muted", text: (r.by ? r.by + ", " : "") + when(r.at) }),
      p.can.record ? el("button", { class: "control quiet", type: "button", text: "Remove", "aria-label": "Remove " + (r.title || kinds[r.kind]), on: { click: () => act(null, () => api(studentUrl() + "/records/" + r.id + "/delete", {})) } }) : null,
    ])));
    const parts = [el("h2", { class: "sheet-h", text: "Credit and hours from outside Canvas" }),
      p.records.length ? list : el("p", { class: "muted", text: "Nothing recorded yet." })];
    if (p.can.record) parts.push(recordForm(p));
    return el("section", { class: "sheet pad" }, parts);
  }

  function recordForm(p) {
    const kinds = base.record_kinds;
    const years = p.columns.map((c) => c.year);
    const f = {
      kind: el("select", { id: "rk" }, Object.entries(kinds).filter(([k]) => k !== "goa" || base.goa).map(([k, v]) => el("option", { value: k, text: v }))),
      title: el("input", { type: "text", id: "rt", maxlength: "160" }),
      school: el("input", { type: "text", id: "rs", maxlength: "160", placeholder: "Optional" }),
      subject: el("select", { id: "rsub" }, base.requirements.map((r) => el("option", { value: r.id, text: r.name }))),
      credits: el("input", { type: "number", id: "rc", step: "0.25", min: "0.25", max: "10", value: "1" }),
      hours: el("input", { type: "number", id: "rh", step: "0.25", min: "0.25", value: "" }),
      year: el("select", { id: "ry" }, [el("option", { value: "", text: "Not a particular year" }), ...years.map((y) => el("option", { value: y, text: y }))]),
      lab: el("input", { type: "checkbox", id: "rl" }),
      note: el("input", { type: "text", id: "rn", maxlength: "600" }),
      code: el("select", { id: "rcode" }, [el("option", { value: "", text: "None of ours" }),
        ...(base.before_entry || []).concat(base.catalog || []).filter((c) => c.code && !isGoa(c)).map((c) => el("option", { value: c.code, text: c.name + " (" + c.code + ")" }))]),
    };
    f.code.addEventListener("change", () => {
      const c = (base.before_entry || []).concat(base.catalog || []).find((x) => x.code === f.code.value);
      if (!c) return;
      if (!f.title.value) f.title.value = c.name;
      f.subject.value = c.subject;
      if (c.credits) f.credits.value = String(c.credits);
      f.lab.checked = !!c.lab;
    });
    f.year.value = base.this_year;
    const lab = (id, text, input, cls) => el("div", { class: "field " + (cls || "") }, [el("label", { for: id, text }), input]);
    const wrap = {
      code: lab("rcode", "Same as our course", f.code),
      title: lab("rt", "Course or activity", f.title), school: lab("rs", "School", f.school),
      subject: lab("rsub", "Counts toward", f.subject), credits: lab("rc", "Credits", f.credits),
      hours: lab("rh", "Hours", f.hours), year: lab("ry", "School year", f.year),
      lab: el("div", { class: "field" }, el("label", { class: "check", for: "rl" }, [f.lab, " Lab science"])),
      note: lab("rn", "Note", f.note),
    };
    const shape = () => {
      const k = f.kind.value;
      const show = {
        transfer: ["code", "title", "school", "subject", "credits", "year", "lab", "note"],
        credit: ["code", "title", "subject", "credits", "year", "lab", "note"],
        goa: ["title", "subject", "credits", "year", "lab", "note"],
        summer: ["code", "title", "school", "subject", "credits", "year", "lab", "note"],
        pe: ["title", "hours", "year", "note"],
        service: ["title", "hours", "year", "note"],
        waiver: ["subject", "credits", "note"],
      }[k];
      for (const [name, w] of Object.entries(wrap)) w.hidden = !show.includes(name);
      wrap.note.querySelector("label").textContent = k === "waiver" ? "Why it's waived" : "Note";
      wrap.school.querySelector("label").textContent = k === "summer" ? "Where" : "School";
      f.title.placeholder = k === "pe" ? "e.g. Cross-country, fall season" : k === "service" ? "e.g. Food bank" : k === "goa" ? "e.g. Astronomy" : "";
      if (k === "goa" && f.credits.value === "1") f.credits.value = "0.5";
      if (k === "transfer") f.year.value = years[0];
    };
    f.kind.addEventListener("change", shape);
    shape();
    const msg = el("p", { class: "status", role: "status" });
    const submit = () => {
      const body = { kind: f.kind.value, code: wrap.code.hidden ? "" : f.code.value, title: f.title.value, school: f.school.value, subject: f.subject.value, credits: f.credits.value,
        hours: f.hours.value, year: f.year.value, lab: f.lab.checked, note: f.note.value };
      act(msg, () => api(studentUrl() + "/records", body)).then((o) => { if (o) announce("Recorded."); });
    };
    return el("details", { class: "record-form" }, [el("summary", { class: "control", text: "Record credit or hours" }),
      el("div", { class: "rec-grid" }, [lab("rk", "What", f.kind), ...Object.values(wrap)]),
      el("div", { class: "form-foot" }, [msg, el("button", { class: "control primary", type: "button", text: "Record it", on: { click: submit } })])]);
  }

  function notesPanel(p) {
    const can = p.can;
    const list = el("ol", { class: "notes" }, p.notes.map((n) => el("li", { class: n.from_student ? "from-student" : "from-advisor" }, [
      el("p", { class: "note-by" }, [el("strong", { text: n.by }), " ", el("span", { class: "muted", text: when(n.at) })]),
      el("p", { class: "note-text", text: n.text }),
    ])));
    const parts = [el("h2", { class: "sheet-h", text: "Notes" }),
      p.notes.length ? list : el("p", { class: "muted", text: p.can.sample ? "No notes yet. Notes here are seen by every advisor." : can.approve ? "No notes yet. Notes here are seen by the student and every advisor." : "Questions for your advisor? Write them here. Advisors see your notes." })];
    if (can.note) {
      const t = el("textarea", { rows: "2", maxlength: "1500", id: "noteText" });
      const msg = el("p", { class: "status", role: "status" });
      parts.push(el("div", { class: "field" }, [el("label", { for: "noteText", text: "Add a note" }), t]),
        el("div", { class: "form-foot" }, [msg, el("button", { class: "control", type: "button", text: "Add note", on: { click: () => {
          if (t.value.trim()) act(msg, () => api(studentUrl() + "/notes", { text: t.value })).then((o) => { if (o) { announce("Note added."); const n = $("noteText"); if (n) n.focus(); } });
        } } })]));
    }
    return el("section", { class: "sheet pad" }, parts);
  }

  function profilePanel(p) {
    if (!p.can.record) return null;
    const cls = el("input", { type: "number", id: "classOf", min: "2000", max: "2100", value: String(p.student.class_of || "") });
    const ent = el("select", { id: "entered" }, [9, 10, 11, 12].map((g) => el("option", { value: String(g), text: "Grade " + g })));
    ent.value = String(p.student.entered_grade || 9);
    const msg = el("p", { class: "status", role: "status" });
    return el("details", { class: "sheet pad profile" }, [el("summary", { class: "sheet-h", text: "Class year and transfers" }),
      el("p", { class: "muted", text: p.can.sample ? "When this sample student would graduate, and the grade they'd join in. Record what they've taken elsewhere above." : "The class year comes from the school email address unless it's set here. For a transfer student, choose the grade they joined in, then record their transfer credit above." }),
      el("div", { class: "row wrap" }, [
        el("div", { class: "field" }, [el("label", { for: "classOf", text: "Class of" }), cls]),
        el("div", { class: "field" }, [el("label", { for: "entered", text: "Joined in" }), ent]),
      ]),
      el("div", { class: "form-foot" }, [msg, el("button", { class: "control", type: "button", text: "Save", on: { click: () =>
        act(msg, () => api(studentUrl() + "/profile", { class_of: cls.value, entered_grade: ent.value })) } })])]);
  }

  function logPanel(p) {
    if (!p.log || !p.log.length) return null;
    return el("details", { class: "sheet pad history" }, [el("summary", { text: "History" }),
      el("ul", { class: "plain" }, p.log.map((h) => el("li", {}, [el("span", { class: "when", text: when(h.at) }), " " + h.by + ": " + h.what])))]);
  }

  // Does a year's plan fit that year's schedule (built in the Scheduler)?
  // For advisors: a section of each course with a seat, none at once.
  function fitPanel(p) {
    const years = (p.fit_years || []).filter((y) => p.columns.some((c) => c.year === y && c.items.some((i) => i.source === "plan")));
    if (!years.length) return null;
    const out = el("div", { class: "fit-result" });
    const buttons = years.map((y) => el("button", { type: "button", class: "control", text: "Does the " + y + " plan fit the schedule?", on: { click: async (e) => {
      const done = window.Insights.busy(e.target, "Checking…");
      try { showFit(out, await api(studentUrl() + "/fit?year=" + encodeURIComponent(y))); }
      catch (err) { out.replaceChildren(el("p", { class: "status error", text: err.message })); }
      finally { done(); }
    } } }));
    return el("section", { class: "sheet pad fit-panel" }, [el("h2", { class: "sheet-h", text: "Next year's schedule" }),
      el("p", { class: "muted", text: "Checks this plan against the schedule being built for the year: a section of each course with a seat, none meeting at once." }),
      el("div", { class: "fit-actions" }, buttons), out]);
  }

  function showFit(box, f) {
    const parts = [];
    const from = "From " + (f.build.chosen ? "the chosen schedule" : "the latest schedule") + ", “" + f.build.name + "”.";
    if (f.fits) parts.push(el("p", { class: "status ok", text: "It fits: every course has a section with a seat, none at the same time. " + from }));
    else parts.push(el("p", { class: "status waiting-note", text: (f.unplaced.length ? plural(f.unplaced.length, "course") + " can't fit as planned. " : "") +
      (f.not_offered.length ? "Not on next year's schedule: " + f.not_offered.join(", ") + ". " : "") + from }));
    if (f.placed.length) {
      parts.push(el("div", { class: "table-wrap" }, el("table", { class: "fit-t" }, [
        el("thead", {}, el("tr", {}, ["Block", "Course", "Teacher", "Room", "Seats left"].map((t) => el("th", { scope: "col", text: t })))),
        el("tbody", {}, f.placed.map((x) => el("tr", {}, [el("td", { text: x.block_name + (x.day ? " · " + x.day : "") + (x.term !== "Y" ? " (" + x.term + ")" : "") }),
          el("td", { text: x.name + " · section " + x.section }), el("td", { text: x.teacher }), el("td", { text: x.room }), el("td", { class: "num", text: String(x.seats_left) })])))])));
    }
    for (const u of f.unplaced) {
      parts.push(el("div", { class: "fit-miss" }, [el("p", {}, [el("strong", { text: u.name }), u.core ? el("span", { class: "muted", text: " (academic core)" }) : null, u.reason ? " " + u.reason : " can't fit."]),
        u.options.length ? el("p", { class: "small" }, ["Fits instead: ", u.options.map((o) => o.name + " (" + o.block_name + ", " + plural(o.seats_left, "seat") + ")").join("; ")])
          : el("p", { class: "small muted", text: "Nothing else in the subject fits the free blocks." })]));
    }
    if (f.free_blocks.length) parts.push(el("p", { class: "small muted", text: "Free: " + f.free_blocks.join(", ") + "." }));
    box.replaceChildren(...parts);
  }

  function drawPlan() {
    const p = plan;
    const sample = !!p.can.sample;
    const mine = p.can.plan && !sample;
    $("title").textContent = sample ? p.student.name : mine ? "Your 4-year plan" : p.student.name;
    $("kicker").textContent = sample
      ? "Sample plan · Class of " + p.student.class_of + " · Joins in grade " + p.student.entered_grade + (p.sample.by ? " · Made by " + p.sample.by : "")
      : (p.student.class_of ? "Class of " + p.student.class_of : "Class year not known") + (p.advisor && p.advisor.name ? ((p.advisor.ids || []).length > 1 ? " · Advisors: " : " · Advisor: ") + p.advisor.name : "");
    const actions = $("actions");
    actions.replaceChildren();
    if (p.can.refresh) {
      const msg = el("span", { class: "updated", role: "status", text: p.student.fetched_at ? "From Canvas " + when(p.student.fetched_at) : "" });
      actions.append(msg, el("button", { class: "control", type: "button", text: "Check Canvas again", on: { click: async (e) => {
        e.target.disabled = true; msg.textContent = "Reading your courses…";
        await act(null, () => api(studentUrl() + "/refresh", {}));
        e.target.disabled = false;
      } } }));
    } else if (p.student.fetched_at) {
      actions.append(el("span", { class: "updated", text: "From Canvas " + when(p.student.fetched_at) }));
    }
    if (sample) {
      actions.append(el("button", { class: "control quiet", type: "button", text: "Delete sample", on: { click: async (e) => {
        if (!window.confirm("Delete the sample plan “" + p.student.name + "”? This can't be undone.")) return;
        const done = window.Insights.busy(e.target, "Deleting…");
        try { await api("/api/planner/samples/" + p.student.id + "/delete", {}); location.hash = "samples"; }
        catch (err) { done(); announce(err.message, true); }
      } } }));
    }
    const back = sample ? el("p", { class: "back" }, el("a", { href: "#samples", text: "All sample plans" }))
      : !mine && base.me.advisor ? el("p", { class: "back" }, [el("a", { href: "#students", text: "All students" }), el("span", { class: "sep", "aria-hidden": "true", text: " · " }), el("a", { href: "/students#" + p.student.id, text: "Profile" })]) : null;
    const err = el("p", { class: "status error", id: "planError", role: "alert", hidden: true });
    // The advisor's decision first, apart from the plan.
    const waitingCols = p.can.approve ? p.columns.filter((c) => p.awaiting.includes(c.year) && c.plan.status === "submitted") : [];
    const awaiting = waitingCols.length ? window.Insights.asked({ lede: p.student.name + " sent a plan for you to approve. The whole 4-year plan is below.",
      items: waitingCols.map((c) => {
        const names = c.items.filter((i) => i.source === "plan").map((i) => canvasName(i));
        return { title: "Approve or ask for changes: " + c.year, sub: plural(names.length, "planned course"),
          body: [names.length ? el("p", {}, names.join(", ")) : null, c.plan.note ? el("p", { class: "plan-note", text: c.plan.note }) : null, decide(c)].filter(Boolean) };
      }) }) : null;
    const help = sample
      ? el("p", { class: "hint first-time", text: "A sample plan isn't anyone's: use it to show a family what the years could look like. Record what they've taken elsewhere (choose “Same as our course” where one matches), or add their first year's courses: the later years fill in with the usual next course in each subject, marked Suggested. Add or remove courses to change it; a removed suggestion stays removed. Nothing here is sent to anyone, and every advisor can see and change it." })
      : mine && !p.notes.length && !p.columns.some((c) => c.items.some((i) => i.source === "plan"))
      ? el("p", { class: "hint first-time", text: "Your courses so far come from Canvas. Plan the years ahead with “Add a course”, then send each year to your advisor." }) : null;
    const next = p.columns.find((c) => c.when === "future" && !c.before_entry);
    if (!next) planView = "years";
    const toggle = next ? el("div", { class: "view-toggle", role: "group", "aria-label": "How to show the plan" }, [["years", "Four years"], ["next", "Plan " + next.year]].map(([k, t]) =>
      el("button", { type: "button", class: "control" + (planView === k ? " on" : ""), "aria-pressed": planView === k ? "true" : "false", text: t, on: { click: () => { planView = k; drawPlan(); } } }))) : null;
    // Course requests for next year: the deadline, while the window is open.
    const w = p.requests_window;
    const wcol = w && p.columns.find((c) => c.year === w.year);
    const sent = wcol && ["submitted", "approved"].includes(wcol.plan && wcol.plan.status);
    const requests = w && mine ? el("div", { class: "note-bar requests-bar" + (sent ? " sent" : "") }, [
      el("strong", { text: sent ? "Your " + w.year + " plan is sent. " : "Course requests for " + w.year + " are due " + new Date(w.closes + "T12:00:00").toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" }) + ". " }),
      sent ? "Your advisor approves it; you can still change it until requests close." : "Plan next year's courses, then send the year to your advisor.",
      w.note ? el("span", { class: "block", text: w.note }) : null]) : null;
    view.replaceChildren(...[back, err, requests, awaiting, awaiting ? window.Insights.fullHeading("The whole plan") : null, summaryLine(p), help, toggle, planView === "next" ? nextYear(p, next) : wall(p),
      fitPanel(p),
      el("div", { class: "below" }, [requirementsPanel(p), servicePanel(p)]),
      recordsPanel(p), profilePanel(p), notesPanel(p), logPanel(p)].filter(Boolean));
    view.hidden = false;
  }

  // --- Next year: where each subject can go from here ------------------------------------
  // One row per requirement: what the student has taken, then the courses that
  // usually come next. Pick one (click, or drag it to next year's list).

  let planView = "years";
  const SVGNS = "http://www.w3.org/2000/svg";

  function codeStep(code) {
    const m = /^([A-Za-z]+)\s?(\d)/.exec(code || "");
    return m ? { prefix: m[1].toUpperCase(), level: Number(m[2]) } : null;
  }

  // Sort a subject's courses for one student: "next" (the usual next step),
  // "also" (open now), "later" (needs something first).
  function options(subject, taken, planned) {
    const cat = (base.catalog || []).filter((c) => c.subject === subject && !planned.has(c.code.toLowerCase()) && !taken.has(c.code.toLowerCase()));
    const takenCodes = [...taken];
    const steps = {};
    for (const code of takenCodes) {
      const st = codeStep(code);
      if (st) steps[st.prefix] = Math.max(steps[st.prefix] || 0, st.level);
    }
    const lowest = {};
    for (const c of cat) { const st = codeStep(c.code); if (st) lowest[st.prefix] = Math.min(lowest[st.prefix] || 99, st.level); }
    const anyTaken = Object.keys(steps).length > 0;
    return cat.map((c) => {
      const after = (c.after || []).map((x) => x.toLowerCase());
      if (after.length) {
        const met = after.some((x) => taken.has(x));
        return { c, rank: met ? "next" : "later", why: met ? "" : "After " + c.after.join(" or ") };
      }
      const st = codeStep(c.code);
      if (st && steps[st.prefix] !== undefined) {
        if (st.level === steps[st.prefix] + 1) return { c, rank: "next", why: "" };
        if (st.level <= steps[st.prefix]) return { c, rank: "also", why: "" };
        return { c, rank: "later", why: "After level " + (st.level - 1) };
      }
      if (st && !anyTaken && st.level === lowest[st.prefix]) return { c, rank: "next", why: "" };
      if (st && anyTaken && lowest[st.prefix] === st.level) return { c, rank: "also", why: "" };
      return { c, rank: st && st.level > (lowest[st.prefix] || 0) ? "later" : "also", why: "" };
    }).sort((a, b) => ["next", "also", "later"].indexOf(a.rank) - ["next", "also", "later"].indexOf(b.rank) || a.c.code.localeCompare(b.c.code));
  }

  function nextYear(p, col) {
    const can = p.can.plan;
    const items = p.columns.flatMap((c) => c.items);
    // A course planned for the summer counts as done when ranking what comes
    // next: Algebra 2 over the summer puts Precalculus next.
    const summerDone = items.filter((i) => i.source === "plan" && i.summer && i.year <= Number(col.year.slice(0, 4)));
    const taken = new Set(items.filter((i) => i.status === "earned" || i.status === "current").concat(summerDone, beforeEntry()).map((i) => (i.code || "").toLowerCase()).filter(Boolean));
    const plannedAll = new Set(items.filter((i) => i.source === "plan").map((i) => (i.code || "").toLowerCase()).filter(Boolean));
    const nextItems = col.items.filter((i) => i.source === "plan");
    const yearItems = nextItems.filter((i) => !i.summer);
    const summerItems = nextItems.filter((i) => i.summer);
    const mode = { summer: window.__plannerSummer === col.year };
    const whereIn = el("input", { type: "text", maxlength: "120", placeholder: "Where, e.g. a summer program", "aria-label": "Where over the summer", value: window.__plannerWhere || "" });
    whereIn.addEventListener("input", () => { window.__plannerWhere = whereIn.value; });
    const msg = el("p", { class: "status", role: "status" });
    const save = (courses, said) => act(msg, () => api(studentUrl() + "/plan", { year: col.year, courses })).then((o) => { if (o) announce(said); });
    const add = (c) => save(nextItems.map(planCourse).concat([{ code: c.code, name: c.name, subject: c.subject, credits: c.credits, provider: c.provider || "",
      ...(mode.summer ? { summer: true, where: whereIn.value.trim() } : {}) }]),
      (c.name || c.code) + (mode.summer ? " added for the summer before " : " added to ") + col.year + ".");
    const remove = (i) => save(nextItems.filter((x) => x.id !== i.id).map(planCourse), (i.name || i.code) + " taken off " + col.year + ".");

    const rows = [];
    const anyCore = p.requirements.some((r) => r.core);
    let divided = false;
    for (const r of p.requirements.filter((x) => x.core).concat(p.requirements.filter((x) => !x.core))) {
      const history = items.filter((i) => i.subject === r.id && (i.status === "earned" || i.status === "current")).sort((a, b) => a.year - b.year)
        .concat(summerDone.filter((i) => i.subject === r.id));
      const here = (mode.summer ? summerItems : yearItems).filter((i) => i.subject === r.id);
      const opts = can ? options(r.id, taken, plannedAll) : [];
      if (!history.length && !here.length && !opts.length) continue;
      if (anyCore && !divided && !r.core) {
        rows.push(el("div", { class: "fgroup", text: OTHER_LABEL }));
        divided = true;
      }
      const need = r.missing > 0;
      // With nothing taken here yet, start from what everyone takes before joining.
      const before = history.length ? [] : beforeEntry().filter((b) => b.subject === r.id).map((b) =>
        el("span", { class: "fchip before " + subjClass(r.id), title: b.name + ", taken before joining", "data-end": "1" }, [
          el("span", { class: "fchip-code", text: "Before joining" }), el("span", { class: "fchip-name", text: b.name })]));
      const chips = before.concat(history.map((i) => el("span", { class: "fchip " + (i.summer ? "summer" : i.status === "current" ? "now" : "done") + " " + subjClass(i.subject), title: i.summer ? i.name + ", planned over the summer" : i.name, "data-end": "1" }, [
        el("span", { class: "fchip-code", text: i.summer ? "Summer" : i.code || "" }), el("span", { class: "fchip-name", text: canvasName(i) }),
        i.summer && can && col.plan.status !== "approved" && i.year === Number(col.year.slice(0, 4)) ? el("button", { type: "button", class: "chip-x", "aria-label": "Take " + canvasName(i) + " off the summer", text: "×", on: { click: () => remove(i) } }) : null])));
      const optChip = (o) => {
        const chip = el("button", { type: "button", class: "fchip opt rank-" + o.rank + " " + subjClass(r.id), draggable: "true", "data-code": o.c.code,
          title: o.why || "Add to " + col.year, "aria-label": "Add " + o.c.name + " to " + col.year + (o.why ? " (" + o.why + ")" : ""),
          on: { click: () => add(o.c), dragstart: (e) => { e.dataTransfer.setData("text/plain", o.c.code); e.dataTransfer.effectAllowed = "copy"; tray.classList.add("drop-ready"); },
                dragend: () => tray.classList.remove("drop-ready", "drop-over") } }, [
          el("span", { class: "fchip-code", text: o.c.code }), el("span", { class: "fchip-name", text: o.c.name }),
          o.why ? el("span", { class: "fchip-why", text: o.why }) : el("span", { class: "fchip-cr", text: (isGoa(o.c) ? "GOA · " : "") + credits(o.c.credits) })]);
        return chip;
      };
      const top = opts.filter((o) => o.rank === "next");
      const rest = opts.filter((o) => o.rank !== "next");
      const shown = top.length ? top : rest.slice(0, 3);
      const hidden = top.length ? rest : rest.slice(3);
      const optBox = el("div", { class: "fopts" }, shown.map(optChip));
      if (hidden.length) {
        const more = el("details", { class: "fmore" }, [el("summary", { text: plural(hidden.length, "other option") }), el("div", { class: "fopts" }, hidden.map(optChip))]);
        optBox.append(more);
      }
      const plannedHere = here.map((i) => el("span", { class: "fchip planned " + subjClass(r.id), "data-code": i.code }, [el("span", { class: "fchip-code", text: isGoa(i) ? "GOA" : i.code || "" }), el("span", { class: "fchip-name", text: canvasName(i) }),
        can && col.plan.status !== "approved" ? el("button", { type: "button", class: "chip-x", "aria-label": "Take " + canvasName(i) + " off", text: "×", on: { click: () => remove(i) } }) : null]));
      // A second (or third) course in the same subject: seniors often take two
      // sciences or two histories. The options stay a click away.
      let another = null;
      if (plannedHere.length && can && opts.length && col.plan.status !== "approved") {
        another = el("details", { class: "fmore fanother" }, [el("summary", { text: "Add another " + r.name.toLowerCase() + " course" }), el("div", { class: "fopts" }, opts.map(optChip))]);
      }
      rows.push(el("div", { class: "frow" + (need ? " needs" : ""), "data-subject": r.id }, [
        el("div", { class: "fsubj" }, [el("strong", { class: subjClass(r.id), text: r.name }),
          el("span", { class: need ? "fneed" : "muted", text: need ? fmt(r.missing) + " still needed" : "Met" })]),
        el("div", { class: "fpast" }, chips.length ? chips : [el("span", { class: "muted small", text: "Nothing yet" })]),
        el("div", { class: "fnext" }, plannedHere.length ? [...plannedHere, another].filter(Boolean) : can ? [optBox] : [el("span", { class: "muted small", text: mode.summer ? "Nothing over the summer" : "Nothing planned" })]),
        (() => { const svg = document.createElementNS(SVGNS, "svg"); svg.setAttribute("class", "flines"); svg.setAttribute("aria-hidden", "true"); return svg; })(),
      ]));
    }
    // Next year's list: a drop target, with credits so far.
    const total = nextItems.reduce((a, i) => a + i.credits, 0);
    const tray = el("aside", { class: "ftray", "aria-label": col.year + " plan" }, [
      el("h3", { text: "Grade " + col.grade + ", " + col.year }),
      el("p", { class: "muted", text: credits(total) + (can ? ". Click a course, or drag it here." : "") }),
      summerItems.length ? el("p", { class: "ftray-sub", text: summerLabel(col) }) : null,
      summerItems.length ? el("ul", { class: "plain ftray-list" }, summerItems.map((i) => el("li", {}, [
        el("span", { class: "dot " + subjClass(i.subject), "aria-hidden": "true" }), el("span", { class: "ftray-name", text: canvasName(i) + (i.where ? " (" + i.where + ")" : "") }), el("span", { class: "muted", text: fmt(i.credits) }),
        can && col.plan.status !== "approved" ? el("button", { type: "button", class: "chip-x", "aria-label": "Take " + canvasName(i) + " off", text: "×", on: { click: () => remove(i) } }) : null]))) : null,
      summerItems.length ? el("p", { class: "ftray-sub", text: "During " + col.year }) : null,
      el("ul", { class: "plain ftray-list" }, yearItems.length ? yearItems.map((i) => el("li", {}, [
        el("span", { class: "dot " + subjClass(i.subject), "aria-hidden": "true" }), el("span", { class: "ftray-name", text: canvasName(i) + (isGoa(i) ? " (GOA)" : "") }), el("span", { class: "muted", text: fmt(i.credits) }),
        can && col.plan.status !== "approved" ? el("button", { type: "button", class: "chip-x", "aria-label": "Take " + canvasName(i) + " off", text: "×", on: { click: () => remove(i) } }) : null,
      ])) : [el("li", { class: "muted", text: "Nothing yet." })]),
      planStatus(col), columnActions(col), msg,
    ]);
    if (can) {
      tray.addEventListener("dragover", (e) => { e.preventDefault(); tray.classList.add("drop-over"); });
      tray.addEventListener("dragleave", () => tray.classList.remove("drop-over"));
      tray.addEventListener("drop", (e) => {
        e.preventDefault();
        tray.classList.remove("drop-ready", "drop-over");
        const code = e.dataTransfer.getData("text/plain");
        const c = (base.catalog || []).find((x) => x.code === code);
        if (c) add(c);
      });
    }
    // Choose whether clicks add to the year or to the summer before it.
    const modeBar = can && col.plan.status !== "approved" ? el("div", { class: "fmode" }, [
      el("span", { class: "muted", text: "Adding to:" }),
      el("div", { class: "seg", role: "group", "aria-label": "Adding to" }, [[false, col.year], [true, summerLabel(col)]].map(([s, t]) =>
        el("button", { type: "button", class: "chip", "aria-pressed": String(mode.summer === s), text: t, on: { click: () => {
          window.__plannerSummer = s ? col.year : null; window.Insights.keepScroll(drawPlan);
        } } }))),
      mode.summer ? whereIn : null,
      mode.summer ? el("span", { class: "muted small", text: "For credit, so next year's options move up: Algebra 2 over the summer puts Precalculus next." }) : null,
    ]) : null;
    const flow = el("div", { class: "flow" }, [
      el("div", { class: "flow-head", "aria-hidden": "true" }, [el("span", { text: "Requirement" }), el("span", { text: "Taken and taking" }), el("span", { text: mode.summer ? summerLabel(col) : "Next year" })]),
      ...rows]);
    const box = el("div", { class: "nextyear" }, [modeBar, flow, tray].filter(Boolean));
    // Lines from each subject's latest course to its options, drawn once laid out.
    const draw = () => {
      for (const row of flow.querySelectorAll(".frow")) {
        const svg = row.querySelector("svg");
        const from = [...row.querySelectorAll(".fpast .fchip")].pop();
        const tos = row.querySelectorAll(".fnext > .fopts > .fchip, .fnext > .fchip");
        while (svg.firstChild) svg.firstChild.remove();
        if (!from || !tos.length) continue;
        const rb = row.getBoundingClientRect();
        svg.setAttribute("width", String(rb.width)); svg.setAttribute("height", String(rb.height));
        const a = from.getBoundingClientRect();
        const x1 = a.right - rb.left, y1 = a.top + a.height / 2 - rb.top;
        for (const t of tos) {
          const b = t.getBoundingClientRect();
          const x2 = b.left - rb.left, y2 = b.top + b.height / 2 - rb.top;
          if (x2 <= x1) continue;
          const path = document.createElementNS(SVGNS, "path");
          const mid = (x1 + x2) / 2;
          path.setAttribute("d", "M" + x1 + "," + y1 + " C" + mid + "," + y1 + " " + mid + "," + y2 + " " + x2 + "," + y2);
          path.setAttribute("class", t.classList.contains("planned") ? "fline chosen" : "fline");
          svg.append(path);
        }
      }
    };
    requestAnimationFrame(() => requestAnimationFrame(draw));
    window.removeEventListener("resize", window.__plannerFlow || (() => {}));
    window.__plannerFlow = () => requestAnimationFrame(draw);
    window.addEventListener("resize", window.__plannerFlow);
    flow.addEventListener("toggle", () => requestAnimationFrame(draw), true);
    return el("div", {}, [
      el("p", { class: "hint flow-hint", text: plan.can.sample ? "Each row starts with what's been taken so far. Highlighted courses are the usual next step; the rest are open too." : can ? "Each row starts with what you've taken. Highlighted courses are the usual next step; the rest are open to you too. Your advisor approves the final list." : "What this student has taken in each subject, and what's planned for " + col.year + "." }),
      box]);
  }

  // --- Advisors: every student --------------------------------------------------------

  const filters = { show: "", cls: "", q: "" };

  function miniBar(r) {
    const t = r.totals;
    const total = Math.max(t.required, t.earned + t.current + t.planned) || 1;
    const bar = el("span", { class: "mini", "aria-hidden": "true" });
    [["earned", t.earned], ["current", t.current], ["planned", t.planned]].forEach(([k, v]) => {
      const seg = el("span", { class: "seg " + k });
      seg.style.setProperty("width", (v / total * 100) + "%");
      bar.append(seg);
    });
    return bar;
  }

  // One line on where a student's plan stands, most urgent first.
  function planPill(r) {
    if (r.awaiting.length) return el("span", { class: "pill waiting", text: "Waiting for you: " + r.awaiting.join(", ") });
    if (r.senior && !r.on_track) return el("span", { class: "pill bad", title: r.gap_names.join(", "), text: "Senior, not covered: " + r.gap_names.join(", ") });
    if (r.next_status === "changes") return el("span", { class: "pill gap", text: "Changes asked for " + r.next_year });
    if (r.next_status === "none") return el("span", { class: "pill none", text: "No plan for " + r.next_year });
    if (r.next_status === "approved") return el("span", { class: "pill ok", text: r.on_track ? "Approved, covered" : "Approved" });
    if (r.next_status === "draft") return el("span", { class: "pill none", text: "Draft for " + r.next_year });
    return r.on_track ? el("span", { class: "pill ok", text: "Covered" }) : el("span", { class: "pill gap", text: "Not covered: " + r.gap_names.join(", ") });
  }

  let bulkNote = "";
  async function drawStudents() {
    $("title").textContent = "4-year plans";
    $("kicker").textContent = SCHOOL;
    const actions = $("actions");
    actions.replaceChildren();
    if (base.me.admin) {
      const msg = el("span", { class: "updated", role: "status" });
      actions.append(msg, el("button", { class: "control", type: "button", text: "Read every student from Canvas", on: { click: async (e) => {
        e.target.disabled = true; msg.textContent = "Reading every student's courses. This takes a minute or two…";
        try {
          const out = await api("/api/planner/refresh", {});
          msg.textContent = "Read " + out.students + " current students" + (out.not_current ? " (left out " + out.not_current + " not in an active course)" : "") + "." + (out.skipped.length ? " Couldn't read: " + out.skipped.join(", ") + "." : "");
          roster = null; drawStudents();
        } catch (err) { msg.textContent = err.message; }
        e.target.disabled = false;
      } } }));
    }
    if (!roster) {
      view.replaceChildren(status("", "Loading students…")); view.hidden = false;
      const mine = routeSeq;
      let got;
      try { const out = await api("/api/planner/students"); got = out.students; hiddenCount = out.not_current || 0; myAdvisees = new Set(out.mine || []); } catch (e) { if (mine === routeSeq) view.replaceChildren(status("error", e.message)); return; }
      if (mine !== routeSeq) return;  // they've moved on to another view
      roster = got;
    }
    const classes = [...new Set(roster.map((r) => r.class_of).filter(Boolean))].sort();
    if (!filters.show) filters.show = myAdvisees.size ? "mine" : "all";
    const tests = {
      mine: (r) => myAdvisees.has(r.id),
      all: () => true,
      waiting: (r) => r.awaiting.length,
      seniors: (r) => r.senior && !r.on_track,
      noplan: (r) => r.next_status === "none",
    };
    const counts = {};
    for (const k of Object.keys(tests)) counts[k] = roster.filter(tests[k]).length;
    const chip = (key, text) => el("button", { type: "button", class: "chip", "aria-pressed": String(filters.show === key), on: { click: () => { filters.show = key; drawStudents(); } } },
      [text + " ", el("span", { class: "count", text: String(counts[key]) })]);
    const clsSel = el("select", { "aria-label": "Class year", "data-filter": "", on: { change: (e) => { filters.cls = e.target.value; drawStudents(); } } },
      [el("option", { value: "", text: "Every class" }), ...classes.map((c) => el("option", { value: String(c), text: "Class of " + c }))]);
    clsSel.value = filters.cls;
    const search = el("input", { type: "search", placeholder: "Find a student", "aria-label": "Find a student", value: filters.q, on: { input: (e) => { filters.q = e.target.value; drawRows(); } } });
    const tbody = el("tbody");
    const caption = el("p", { class: "muted", role: "status" });
    // Advisors approve several sent plans at once.
    const canBulk = !!base.me.advisor;
    const picked = new Map();  // student id -> year labels
    const bulkMsg = el("span", { class: "status ok", role: "status", text: bulkNote, hidden: !bulkNote });
    bulkNote = "";
    const bulkBtn = el("button", { type: "button", class: "control primary", text: "Approve", disabled: true });
    const bulkBar = canBulk ? el("div", { class: "bulk-approve", hidden: true }, [el("span", { class: "picked" }), bulkBtn, bulkMsg]) : null;
    const syncBulk = () => {
      if (!bulkBar) return;
      const n = [...picked.values()].reduce((a, ys) => a + ys.length, 0);
      bulkBar.hidden = !n && !bulkMsg.textContent;
      bulkBar.querySelector(".picked").textContent = n ? plural(n, "plan") + " selected" : "";
      bulkBtn.disabled = !n; bulkBtn.textContent = n ? "Approve " + plural(n, "plan") : "Approve";
    };
    bulkBtn.addEventListener("click", async () => {
      const plans = [...picked.entries()].flatMap(([sid, ys]) => ys.map((y) => ({ student_id: sid, year: y })));
      if (!plans.length || !window.confirm("Approve " + plural(plans.length, "plan") + "? Students see that they're approved.")) return;
      const done = window.Insights.busy(bulkBtn, "Approving…");
      try {
        const out = await api("/api/planner/plans/approve", { plans });
        picked.clear(); roster = null; done();
        bulkNote = "Approved " + plural(out.approved.length, "plan") + (out.skipped.length ? "; " + out.skipped.length + " skipped (already decided, or not yours)" : "") + ".";
        drawStudents();
      } catch (e) { done(); bulkMsg.textContent = e.message; bulkMsg.className = "status error"; }
    });
    const pickable = (r) => r.awaiting.length && r.id !== base.me.id;
    const allBox = canBulk ? el("input", { type: "checkbox", "aria-label": "Select every plan shown that's waiting for approval" }) : null;
    let shownRows = [];
    if (allBox) allBox.addEventListener("change", () => {
      shownRows.filter(pickable).forEach((r) => { if (allBox.checked) picked.set(r.id, r.awaiting.slice()); else picked.delete(r.id); });
      drawRows(); syncBulk();
    });
    function drawRows() {
      const rows = roster.filter((r) => (tests[filters.show] || tests.all)(r) &&
        (!filters.cls || String(r.class_of) === filters.cls) && (!filters.q || (r.name || "").toLowerCase().includes(filters.q.toLowerCase())));
      // Only what's shown stays selected: a filter never leaves hidden plans ticked.
      shownRows = rows;
      const ids = new Set(rows.map((r) => r.id));
      [...picked.keys()].forEach((id) => { if (!ids.has(id)) picked.delete(id); });
      if (allBox) {
        const can = rows.filter(pickable);
        allBox.disabled = !can.length;
        allBox.checked = can.length > 0 && can.every((r) => picked.has(r.id));
        allBox.indeterminate = !allBox.checked && can.some((r) => picked.has(r.id));
      }
      syncBulk();
      caption.textContent = (rows.length === roster.length ? plural(roster.length, "current student") : rows.length + " of " + plural(roster.length, "current student")) +
        " (in at least one active course)." + (hiddenCount ? " Not listed: " + plural(hiddenCount, "student") + " who " + (hiddenCount === 1 ? "isn't" : "aren't") + " in an active course (graduated or left)." : "");
      tbody.replaceChildren(...rows.map((r) => el("tr", {}, [
        canBulk ? el("td", { class: "pick-cell" }, r.awaiting.length && r.id !== base.me.id ? el("input", { type: "checkbox", checked: picked.has(r.id), "aria-label": "Select " + (r.name || "student") + "'s plan to approve",
          on: { change: (e) => { if (e.target.checked) picked.set(r.id, r.awaiting.slice()); else picked.delete(r.id); syncBulk(); syncAll(); } } }) : null) : null,
        el("th", { scope: "row" }, el("a", { href: "#student/" + r.id, text: r.name || "Student " + r.id })),
        el("td", { class: "num", text: r.class_of || "" }),
        el("td", {}, el("div", { class: "credits-cell" }, [miniBar(r), el("span", { class: "num", text: fmt(r.totals.earned) + " of " + fmt(r.totals.required) + (r.totals.current ? ", " + fmt(r.totals.current) + " now" : "") })])),
        el("td", { class: "num", text: fmt(r.service.done) + " of " + fmt(r.service.needed) + " h" }),
        el("td", {}, [planPill(r), r.advisor && !myAdvisees.has(r.id) ? el("span", { class: "muted adv-name", text: " " + r.advisor }) : null]),
      ].filter(Boolean))));
      if (!rows.length) tbody.append(el("tr", {}, el("td", { colspan: canBulk ? "6" : "5", class: "empty", text: roster.length ? "No students match." : (base.me.admin ? "No plans yet. Use “Read every student from Canvas”, or students' plans appear when they open them." : "No plans yet. Students' plans appear here once they open them, or a Canvas admin reads every student from Canvas.") })));
    }
    function syncAll() {
      if (!allBox) return;
      const can = shownRows.filter(pickable);
      allBox.checked = can.length > 0 && can.every((r) => picked.has(r.id));
      allBox.indeterminate = !allBox.checked && can.some((r) => picked.has(r.id));
    }
    drawRows();
    syncBulk();
    // Plans your advisees sent you, first.
    const sentToMe = roster.filter((r) => myAdvisees.has(r.id) && r.awaiting.length);
    const askedPart = sentToMe.length ? window.Insights.asked({ lede: "Plans your advisees sent you to approve. Every student is listed below.",
      items: sentToMe.map((r) => ({ title: r.name, sub: (r.class_of ? "Class of " + r.class_of + " · " : "") + r.awaiting.join(" and "),
        body: el("p", {}, el("a", { href: "#student/" + r.id, text: "Look over and approve" })) })) }) : null;
    view.replaceChildren(...[askedPart, askedPart ? window.Insights.fullHeading("Every student") : null,
      el("div", { class: "filters" }, [myAdvisees.size ? chip("mine", "My advisees") : null, chip("all", "All current"), chip("waiting", "Waiting for approval"), chip("seniors", "Seniors not covered"), chip("noplan", "No plan for next year"), clsSel, search]),
      caption, bulkBar,
      el("div", { class: "table-wrap sheet" }, el("table", { class: "roster plans", "data-sort": "planner-roster" }, [
        el("thead", {}, el("tr", {}, [...(canBulk ? [""] : []), "Student", "Class", "Credits earned", "Service", "Where it stands"].map((h) => h ? el("th", { scope: "col", text: h }) : el("th", { scope: "col", class: "pick-cell" }, allBox)))),
        tbody])),
    ].filter(Boolean));
    view.hidden = false;
  }

  // --- Sample plans: for showing a family what the years could look like ---------------

  async function drawSamples() {
    $("title").textContent = "Sample plans";
    $("kicker").textContent = SCHOOL;
    $("actions").replaceChildren();
    view.replaceChildren(status("", "Loading sample plans…")); view.hidden = false;
    const mine = routeSeq;
    let rows;
    try { rows = (await api("/api/planner/samples")).samples; } catch (e) { if (mine === routeSeq) view.replaceChildren(status("error", e.message)); return; }
    if (mine !== routeSeq) return;
    const year = Number((base.this_year || "").slice(0, 4)) || new Date().getFullYear();
    const name = el("input", { id: "sName", type: "text", maxlength: "120", placeholder: "Transfer into 10th grade, Spanish 2" });
    const entered = el("select", { id: "sEntered" }, [9, 10, 11, 12].map((g) => el("option", { value: String(g), text: "Grade " + g })));
    const cls = el("input", { id: "sClass", type: "number", min: "2000", max: "2100", value: String(year + 4) });
    // Joining in grade g next school year (starting year + 1) means graduating
    // in June of year + 2 + (12 - g): grade 12 next year is the class of year + 2.
    const classFor = (g) => String(year + 2 + (12 - g));
    entered.addEventListener("change", () => { cls.value = classFor(Number(entered.value)); });
    entered.value = "10"; cls.value = classFor(10);
    const msg = el("p", { class: "status", role: "status" });
    const make = el("button", { class: "control primary", type: "button", text: "Make sample plan", on: { click: async () => {
      const done = window.Insights.busy(make, "Making…");
      try {
        const out = await api("/api/planner/samples", { name: name.value, class_of: cls.value, entered_grade: entered.value });
        location.hash = "student/" + out.id;
      } catch (e) { done(); msg.textContent = e.message; msg.className = "status error"; }
    } } });
    const list = rows.length
      ? el("ul", { class: "plain samples" }, rows.map((r) => el("li", {}, [
        el("a", { href: "#student/" + r.id, text: r.name }),
        el("span", { class: "muted", text: " · Class of " + r.class_of + ", joins in grade " + r.entered_grade + (r.by ? " · " + r.by : "") + (r.changed_at ? " · changed " + when(r.changed_at) : "") }),
      ])))
      : el("p", { class: "muted", text: "No sample plans yet." });
    view.replaceChildren(
      el("p", { class: "muted", text: "A sample plan isn't anyone's. Use one to show a family what the years could look like: record courses taken elsewhere as transfer credit, then plan each year. Every advisor can see them. Name them by situation rather than by family, and delete them when you're done." }),
      el("section", { class: "sheet pad" }, [el("h2", { class: "sheet-h", text: "New sample plan" }),
        el("div", { class: "row wrap" }, [
          el("div", { class: "field grow" }, [el("label", { for: "sName", text: "Name" }), name]),
          el("div", { class: "field" }, [el("label", { for: "sEntered", text: "Joins in" }), entered]),
          el("div", { class: "field" }, [el("label", { for: "sClass", text: "Class of" }), cls]),
        ]),
        el("div", { class: "form-foot" }, [make, msg])]),
      el("section", { class: "sheet pad" }, [el("h2", { class: "sheet-h", text: "Sample plans" }), list]),
    );
  }

  // --- Setup: requirements, rules and the course list -------------------------------

  function drawSetup() {
    $("title").textContent = "Planner setup";
    $("kicker").textContent = SCHOOL;
    $("actions").replaceChildren();
    const reqs = base.requirements.map((r) => Object.assign({}, r));
    const rules = Object.assign({}, base.rules);
    let cat = null;
    const msg = el("p", { class: "status", role: "status" });
    const reqBox = el("div", { class: "list-rows" });
    const drawReqs = () => reqBox.replaceChildren(el("div", { class: "req-row head", "aria-hidden": "true" }, [el("span", { text: "Requirement" }), el("span", { text: "Credits" }), el("span", { text: "Note shown to students" }), el("span", { text: "Academic core" }), el("span")]),
      ...reqs.map((r, i) => el("div", { class: "req-row" }, [
        el("input", { type: "text", value: r.name, maxlength: "80", "aria-label": "Requirement", on: { input: (e) => { r.name = e.target.value; } } }),
        el("input", { type: "number", value: String(r.credits), step: "0.5", min: "0", "aria-label": "Credits for " + r.name, on: { input: (e) => { r.credits = e.target.value; } } }),
        el("input", { type: "text", value: r.note || "", maxlength: "200", "aria-label": "Note for " + r.name, on: { input: (e) => { r.note = e.target.value; } } }),
        el("input", { type: "checkbox", checked: !!r.core, "aria-label": (r.name || "This requirement") + " is part of the academic core", on: { change: (e) => { r.core = e.target.checked; } } }),
        r.id === "electives" ? el("span") : el("button", { class: "control quiet", type: "button", text: "Remove", on: { click: () => { reqs.splice(i, 1); drawReqs(); } } }),
      ])));
    drawReqs();
    const num = (key, label, hint) => el("div", { class: "field" }, [el("label", { for: "r-" + key, text: label }), el("p", { class: "hint", text: hint }),
      el("input", { type: "number", id: "r-" + key, value: String(rules[key]), on: { input: (e) => { rules[key] = e.target.value; } } })]);

    // Which requirement a course counts toward, from its code, tried in order.
    rules.subjects = (rules.subjects || []).map((x) => Object.assign({}, x));
    const subjBox = el("div", { class: "list-rows" });
    const drawSubj = () => subjBox.replaceChildren(el("div", { class: "subj-row head", "aria-hidden": "true" }, ["Code pattern", "Counts toward", "Lab", ""].map((h) => el("span", { text: h }))),
      ...rules.subjects.map((x, i) => el("div", { class: "subj-row" }, [
        el("input", { type: "text", class: "mono", value: x.pattern, maxlength: "100", placeholder: "e.g. ^M\\d", "aria-label": "Course code pattern", on: { input: (e) => { x.pattern = e.target.value; } } }),
        (() => { const s = el("select", { "aria-label": "Counts toward", on: { change: (e) => { x.subject = e.target.value; } } }, reqs.map((r) => el("option", { value: r.id || "", text: r.name }))); s.value = x.subject; return s; })(),
        el("input", { type: "checkbox", checked: !!x.lab, "aria-label": "Lab science", on: { change: (e) => { x.lab = e.target.checked; } } }),
        el("button", { class: "control quiet", type: "button", text: "Remove", on: { click: () => { rules.subjects.splice(i, 1); drawSubj(); } } }),
      ])));
    drawSubj();

    const catBox = el("div", { class: "list-rows" });
    cat = (base.own_catalog || []).map((c) => ({ code: c.code, name: c.name, subject: c.subject, credits: c.credits, lab: !!c.lab, level: c.level || "", note: c.note || "", offered: c.offered !== false, before_entry: !!c.before_entry, after: (c.after || []).join(", "), provider: c.provider || "" }));
    const drawCat = () => catBox.replaceChildren(el("div", { class: "cat-row head" + (base.goa ? " with-goa" : ""), "aria-hidden": "true" }, ["Code", "Name", "Counts toward", "Credits", "Lab", "Level", "Comes after", "Offered", "Before joining", ...(base.goa ? ["GOA"] : []), ""].map((h) => el("span", { text: h }))),
      ...cat.map((c, i) => el("div", { class: "cat-row" + (base.goa ? " with-goa" : "") }, [
        el("input", { type: "text", value: c.code, maxlength: "40", class: "mono", "aria-label": "Code", on: { input: (e) => { c.code = e.target.value; } } }),
        el("input", { type: "text", value: c.name, maxlength: "160", "aria-label": "Name", on: { input: (e) => { c.name = e.target.value; } } }),
        (() => { const s = el("select", { "aria-label": "Counts toward", on: { change: (e) => { c.subject = e.target.value; } } }, reqs.map((r) => el("option", { value: r.id || "", text: r.name }))); s.value = c.subject; return s; })(),
        el("input", { type: "number", value: String(c.credits), step: "0.25", min: "0.25", "aria-label": "Credits", on: { input: (e) => { c.credits = e.target.value; } } }),
        el("input", { type: "checkbox", checked: c.lab, "aria-label": "Lab science", on: { change: (e) => { c.lab = e.target.checked; } } }),
        el("input", { type: "number", value: String(c.level || ""), min: "1", max: "6", "aria-label": "Language level", on: { input: (e) => { c.level = e.target.value; } } }),
        el("input", { type: "text", value: c.after, maxlength: "200", class: "mono", placeholder: "e.g. M200", "aria-label": "Comes after these course codes", on: { input: (e) => { c.after = e.target.value; } } }),
        el("input", { type: "checkbox", checked: c.offered, "aria-label": "Offered", on: { change: (e) => { c.offered = e.target.checked; } } }),
        el("input", { type: "checkbox", checked: c.before_entry, "aria-label": "Taken before joining, without credit here", title: "Taken before joining, without credit here", on: { change: (e) => { c.before_entry = e.target.checked; } } }),
        base.goa ? el("input", { type: "checkbox", checked: c.provider === "goa", "aria-label": "A Global Online Academy course", on: { change: (e) => { c.provider = e.target.checked ? "goa" : ""; } } }) : null,
        el("button", { class: "control quiet", type: "button", text: "Remove", on: { click: () => { cat.splice(i, 1); drawCat(); } } }),
      ].filter(Boolean))));
    // GOA's catalog, pasted: "Course name, counts toward, credits" per line.
    const goaPaste = el("textarea", { rows: "5", placeholder: "One GOA course per line: name, then what it counts toward and credits if not an elective worth ½.\nAstronomy, Science, 0.5\nMultivariable Calculus, Math, 1\nGlobal Health" });
    const goaMsg = el("p", { class: "status", role: "status" });
    const goaBox = base.goa ? el("details", { class: "paste-box" }, [el("summary", { text: "Add Global Online Academy courses" }),
      el("p", { class: "hint", text: "Paste this year's GOA courses. Each becomes a course students can plan, marked GOA. Save changes afterwards." }), goaPaste,
      el("div", { class: "form-foot" }, el("button", { type: "button", class: "control", text: "Add to the list", on: { click: () => {
        const byName = (s) => reqs.find((r) => r.name.toLowerCase() === s.toLowerCase() || (r.id || "") === s.toLowerCase());
        let n = 0;
        goaPaste.value.split("\n").map((l) => l.trim()).filter(Boolean).forEach((line) => {
          const cells = line.split(/\t|,/).map((x) => x.trim()).filter(Boolean);
          const nm = cells[0]; const req = cells[1] && byName(cells[1]); const credit = Number(cells[2] || cells[1]) || 0.5;
          const code = "GOA-" + nm.toUpperCase().replace(/[^A-Z0-9]+/g, "").slice(0, 12);
          if (cat.some((c) => c.code === code)) return;
          cat.push({ code, name: nm, subject: req ? req.id : "electives", credits: credit, lab: false, level: "", note: "Global Online Academy", offered: true, before_entry: false, after: "", provider: "goa" });
          n += 1;
        });
        drawCat(); goaMsg.textContent = plural(n, "GOA course") + " added. Save changes to keep them."; goaMsg.className = "status ok";
      } } })), goaMsg]) : null;
    drawCat();

    const save = async () => {
      msg.textContent = "Saving…"; msg.className = "status";
      try {
        await api("/api/planner/config", { requirements: reqs, rules, catalog: cat });
        base = await api("/api/planner");
        msg.textContent = "Saved."; msg.className = "status ok";
      } catch (e) { msg.textContent = e.message; msg.className = "status error"; }
    };
    view.replaceChildren(
      el("section", { class: "sheet pad" }, [el("h2", { class: "sheet-h", text: "Graduation requirements" }),
        el("p", { class: "muted", text: "Credit beyond a requirement counts as electives. Language and science checks (level 3, lab credits) follow the course list's levels and lab marks. Requirements marked Academic core show first on every plan; the rest (art, PE, health…) show apart from them, with service hours." }),
        reqBox, el("p", {}, el("button", { class: "control", type: "button", text: "Add a requirement", on: { click: () => { reqs.splice(reqs.length - 1, 0, { name: "", credits: 1, note: "", core: false }); drawReqs(); } } }))]),
      el("section", { class: "sheet pad" }, [el("h2", { class: "sheet-h", text: "Hours and class years" }),
        el("div", { class: "num-grid" }, [
          num("service_hours_per_year", "Service hours each year", "Counted for every year a student is enrolled."),
          num("pe_hours_per_half_credit", "PE hours for half a credit", "Recorded PE hours become credit at this rate."),
        ]),
        el("div", { class: "field" }, [el("label", { for: "r-cy", text: "Class year from the school email" }),
          el("p", { class: "hint", text: "A pattern whose part in brackets is the class year: (\\d{2})@ reads 28 from name28@school.org." }),
          el("input", { type: "text", id: "r-cy", class: "mono", value: rules.class_year_pattern || "", on: { input: (e) => { rules.class_year_pattern = e.target.value; } } })])]),
      el("section", { class: "sheet pad" }, [el("h2", { class: "sheet-h", text: "Subjects from course codes" }),
        el("p", { class: "muted", text: "For courses read from Canvas that aren't on the course list: the first pattern that matches a course's code says what it counts toward. Anything that matches none is an elective. For a language, a digit in brackets is the level: ^L(\\d)." }),
        subjBox, el("p", {}, el("button", { class: "control", type: "button", text: "Add a pattern", on: { click: () => { rules.subjects.push({ pattern: "", subject: "electives", lab: false }); drawSubj(); } } }))]),
      el("section", { class: "sheet pad" }, [el("h2", { class: "sheet-h", text: "Course list" }),
        el("p", { class: "muted", text: "Students plan from this year's courses on Scope & sequence plus the courses here. Add courses that aren't in Canvas yet, set credits and lab marks, or untick Offered to hide one. “Comes after” shapes the next-year view: a course shows as a next step for students who've taken one of those codes. Without it, the number in the code is used (M300 follows M200). Tick “Before joining” for a course students take before they come (Algebra 1, say) that you don't give credit for: it's never offered, and everyone counts as having taken it, so the course after it shows as the next step." }),
        catBox, el("p", {}, el("button", { class: "control", type: "button", text: "Add a course", on: { click: () => { cat.push({ code: "", name: "", subject: "electives", credits: 1, lab: false, level: "", note: "", offered: true, before_entry: false, after: "", provider: "" }); drawCat(); } } })), goaBox].filter(Boolean)),
      el("div", { class: "save-bar" }, [el("button", { class: "control primary", type: "button", text: "Save changes", on: { click: save } }), msg]),
    );
    view.hidden = false;
  }

  // --- Page --------------------------------------------------------------------------

  let routeSeq = 0;
  async function route() {
    const mine = ++routeSeq;
    const h = location.hash.slice(1);
    const me = base.me;
    const tabs = [];
    if (base.plan) tabs.push(["mine", "My plan"]);
    if (me.advisor) tabs.push(["students", "Students"]);
    if (me.advisor) tabs.push(["samples", "Sample plans"]);
    if (me.editor) tabs.push(["setup", "Setup"]);
    const current = h.startsWith("student/-") ? "samples" : h.startsWith("student/") ? "students" : (tabs.find((t) => t[0] === h) || tabs[0] || [""])[0];
    nav.replaceChildren(...tabs.map(([k, t]) => el("a", { href: "#" + k, "aria-current": k === current ? "page" : null, text: t })));
    nav.hidden = tabs.length < 2;
    $("loading").hidden = true;
    if (h.startsWith("student/") && me.advisor) {
      view.replaceChildren(status("", "Loading the plan…")); view.hidden = false;
      try {
        const got = await api("/api/planner/students/" + encodeURIComponent(h.slice(8)));
        if (mine === routeSeq) { plan = got; drawPlan(); }
      } catch (e) { if (mine === routeSeq) view.replaceChildren(status("error", e.message)); }
    } else if (current === "students") drawStudents();
    else if (current === "samples") drawSamples();
    else if (current === "setup") drawSetup();
    else if (base.plan) { plan = base.plan; drawPlan(); }
    else {
      view.replaceChildren(status("", me.student
        ? "There's nothing to show yet. Your plan starts from your courses in Canvas; if you've just joined, check back once you're in your classes."
        : "4-year plans are for students and their advisors. A Canvas admin can name advisors on the Settings page."));
      view.hidden = false;
    }
  }

  window.addEventListener("hashchange", () => { if (base) route(); });
  window.Insights.cached("/api/planner", 60000).then((out) => { base = out; route(); })
    .catch((e) => { $("status").textContent = e.message; $("status").className = "status error"; });
})();
