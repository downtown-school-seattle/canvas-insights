// Blackbaud: a step-by-step setup guide, Courses & rosters (Canvas checked
// against Blackbaud, changed only where someone ticks a change), and
// recording planned absences in Blackbaud's attendance.
(function () {
  "use strict";

  const I = window.Insights;
  const { el, status, plural, api } = I;
  const $ = (id) => document.getElementById(id);
  const view = $("view");
  const nav = $("views");
  let D = null;            // /api/blackbaud
  let choices = null;      // /api/blackbaud/choices, for the year on Setup
  let plan = null;         // the comparison on screen
  let ticked = new Set();
  let kindFilter = "";
  // The rest of the compare's filters: text, where each change stands, only
  // what's new since the last compare, and classes folded away.
  const view0 = () => ({ q: "", state: "", newOnly: false, folded: new Set(), classState: "" });
  let F = view0();
  let year = "";

  const KINDS = {
    account: "Canvas account", link: "Link", course: "New course", section: "New section", rename_course: "Rename",
    rename_section: "Rename", teacher: "Teacher", enroll: "Add student", reactivate: "Switch back on", drop: "Make inactive",
    blueprint: "Blueprint", copy: "Copy last year", sync: "Sync blueprint",
  };

  function say(node, text, kind) { node.textContent = text; node.className = "status" + (kind ? " " + kind : ""); }
  function busy(btn, label) { return I.busy(btn, label); }
  function sheet(title, children, hint) {
    return el("section", { class: "sheet pad" }, [el("h2", { class: "sheet-h", text: title }), hint ? el("p", { class: "muted", text: hint }) : null, ...[].concat(children || [])]);
  }
  function copyRow(what, value) {
    const btn = el("button", { type: "button", class: "control quiet", text: "Copy" });
    btn.addEventListener("click", () => I.copyText(value, btn));
    return el("div", { class: "copy-row" }, [el("span", { class: "what", text: what }), el("code", { text: value || "(not set yet)" }), value ? btn : null]);
  }
  function linkOut(href, text) { return el("a", { href, target: "_blank", rel: "noopener", text }); }
  function when(iso) { return iso ? new Date(iso).toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }) : ""; }

  async function load() {
    D = await api("/api/blackbaud");
    year = year || D.year;
    tabs();
    route();
  }

  function tabs() {
    const items = [];
    if (D.can_run) items.push(["rosters", "Courses & rosters"]);
    if (D.can_run) items.push(["term", "End of term"]);
    if (D.can_record) items.push(["attendance", "Attendance"]);
    if (D.can_run || D.admin) items.push(["setup", "Setup"]);
    const cur = current();
    nav.replaceChildren(...items.map(([k, t]) => el("a", { href: "#" + k, "aria-current": k === cur ? "page" : null, text: t })));
    nav.hidden = items.length < 2;
  }

  function current() {
    const h = (location.hash || "").slice(1);
    if (["rosters", "term", "attendance", "setup"].includes(h)) {
      if ((h === "rosters" || h === "term") && !D.can_run) return D.can_record ? "attendance" : "setup";
      if (h === "attendance" && !D.can_record) return "rosters";
      return h;
    }
    if (!D.connection && (D.can_run || D.admin)) return "setup";
    return D.can_run ? "rosters" : "attendance";
  }

  function route() {
    tabs();
    const v = current();
    $("loading").hidden = true;
    view.hidden = false;
    if (v === "setup") return drawSetup();
    if (v === "attendance") return drawAttendance();
    if (v === "term") return drawTerm();
    return drawRosters();
  }
  window.addEventListener("hashchange", () => { if (D) route(); });

  // --- End of term (term_end.py) -----------------------------------------------------------
  // Canvas only: close courses that have ended, check next term's.

  let term = null, termTicked = new Set();
  function drawTerm() {
    const msg = el("p", { class: "status", role: "status" });
    const checkBtn = el("button", { type: "button", class: "control primary", text: term ? "Check again" : "Check Canvas", on: { click: async (ev) => {
      const done = busy(ev.target, "Checking every course…");
      try {
        term = await api("/api/term-end/check", {});
        termTicked = new Set([...term.ended, ...term.starting].filter((r) => r.default).map((r) => r.id));
        drawTerm();
      } catch (e) { done(); say(msg, e.message, "error"); }
    } } });
    const intro = sheet("End of term", [
      el("p", { text: "Two checks in Canvas: courses that have ended but students can still use, and next term's courses that aren't ready. Nothing changes until you tick it and choose Make changes; each change can be undone." }),
      el("p", { class: "hint", text: "Courses are never concluded here: in Canvas that concludes every enrollment, and unconcluding doesn't bring them back. Closing keeps students' read-only access, as at the end of a term." }),
      el("div", { class: "plan-head" }, [checkBtn]), msg]);
    if (!term) return view.replaceChildren(intro);
    const applied = term.applied || {};
    const rowEl = (r) => {
      const a = applied[r.id];
      const can = r.kind === "close" || r.kind === "publish";
      const box = can ? el("input", { type: "checkbox", checked: termTicked.has(r.id), disabled: (a && a.ok && !a.undone) || null,
        "aria-label": "Tick: " + r.label, on: { change: (e) => { if (e.target.checked) termTicked.add(r.id); else termTicked.delete(r.id); bar(); } } }) : null;
      return el("li", {}, el("label", {}, [box || el("span", { class: "no-box", "aria-hidden": "true" }),
        el("span", { class: "kind k-" + (r.kind === "close" ? "drop" : r.kind === "publish" ? "course" : "teacher"), text: r.kind === "close" ? "Close" : r.kind === "publish" ? "Publish" : "Check" }),
        el("span", {}, [r.label, el("span", { class: "muted", text: " · " + [r.term, r.teachers.join(", ") || "no teacher", r.kind === "close" ? plural(r.students, "student") : r.starts ? "starts " + r.starts : ""].filter(Boolean).join(" · ") }),
          a ? el("span", { class: "result " + (a.ok ? "ok" : "fail"), text: a.undone ? "  ↺ undone" : a.ok ? "  ✓ done" : "  ✕ " + a.message }) : null])]));
    };
    const applyBtn = el("button", { type: "button", class: "control primary" });
    const prog = I.progress(); prog.hide();
    const bar = () => {
      const n = [...term.ended, ...term.starting].filter((r) => termTicked.has(r.id) && !((applied[r.id] || {}).ok && !(applied[r.id] || {}).undone)).length;
      applyBtn.textContent = n ? "Make " + plural(n, "change") + " in Canvas" : "Tick the changes to make";
      applyBtn.disabled = !n;
    };
    applyBtn.addEventListener("click", async (ev) => {
      const ids = [...termTicked];
      if (!window.confirm("Make these changes in Canvas? Each can be undone afterwards.")) return;
      const done = busy(ev.target, "Making changes…");
      try {
        let out;
        do {
          out = await api("/api/term-end/runs/" + term.id + "/apply", { ids });
          term.applied = out.applied;
          const tried = ids.filter((i) => out.applied[i]).length;
          prog.set(tried, ids.length, tried + " of " + ids.length + " made" + (out.left ? "; still going…" : "."));
        } while (out.left > 0);
        drawTerm();
      } catch (e) { done(); prog.hide(); say(msg, e.message, "error"); }
    });
    const anyDone = Object.values(applied).some((a) => a.ok && !a.undone);
    const undoBtn = anyDone ? el("button", { type: "button", class: "control quiet", text: "Undo these changes", on: { click: async (ev) => {
      if (!window.confirm("Undo the changes made from this check?")) return;
      const done = busy(ev.target, "Undoing…");
      try { const out = await api("/api/term-end/runs/" + term.id + "/undo", {}); term.applied = out.applied; drawTerm(); if (out.failed) alert(plural(out.failed, "change") + " couldn't be undone: see the list."); }
      catch (e) { done(); say(msg, e.message, "error"); }
    } } }) : null;
    bar();
    view.replaceChildren(intro,
      sheet("Ended, still open to students (" + term.ended.length + ")", term.ended.length ? el("ul", { class: "plan-rows" }, term.ended.map(rowEl))
        : status("ok", "Every course whose end date has passed keeps to it."),
        "Courses in " + (term.terms.current.join(", ") || "the current term") + " whose own end date has passed, but that Canvas still lets students use, because they don't keep to their dates. Closing turns on “Students can only participate between these dates”."),
      sheet("Next term, not ready (" + term.starting.length + ")", term.starting.length ? el("ul", { class: "plan-rows" }, term.starting.map(rowEl))
        : status("ok", term.terms.soon.length ? "Every course in " + term.terms.soon.join(", ") + " is published, with a teacher, students and something in it." : "No term starts in the next three months."),
        "Publishing is the one change made here. No teacher or students, or nothing in it yet: use Courses & rosters (compare with Blackbaud, copy last year's course, blueprints)."),
      el("div", { class: "apply-bar" }, [applyBtn, prog.node, undoBtn]));
  }

  // --- Setup: the guide ---------------------------------------------------------------------

  function step(state, title, body) {
    const label = { ok: "Done", warn: "Needs a look", todo: "Next", wait: "Not yet", off: "Off" }[state] || "";
    return el("li", { class: "st-" + state }, el("div", {}, [el("h2", { text: title }), el("p", { class: "step-state", text: label }), ...[].concat(body)]));
  }

  // Step 10. Off unless an admin turns it on: planned absences in Insights
  // aren't attendance, and families report absences to Blackbaud as usual.
  function attendanceStep() {
    const on = !!D.config.record_attendance;
    const msg = el("p", { class: "status", role: "status" });
    const flip = el("button", { type: "button", class: "control", text: on ? "Turn it off" : "Turn it on", on: { click: async (ev) => {
      if (!on && !window.confirm("Let people record planned absences in Blackbaud's attendance? Each record is still sent one at a time, by a person, after they see exactly what will be sent.")) return;
      const done = busy(ev.target, "Saving…");
      try { const out = await api("/api/blackbaud/attendance-switch", { on: !on }); D.config = out.config; D.can_record = out.can_record; route(); }
      catch (e) { say(msg, e.message, "error"); done(); }
    } } });
    return [
      on ? el("p", { text: "On. The people who see every planned absence (Settings → Requests) and Insights admins can record a planned absence in Blackbaud's attendance, one at a time, from the Attendance tab, after seeing exactly what will be sent. Each needs the Attendance Manager role on their own Blackbaud account." })
        : el("p", { text: "Insights never records attendance in Blackbaud. Planned absences stay in Insights for teachers to plan around, and families report absences to Blackbaud the usual way." }),
      D.admin ? el("div", { class: "copy-row" }, [flip]) : el("p", { class: "hint", text: "Only Insights admins turn this on or off." }),
      msg];
  }

  function rolesList(have) {
    const mine = new Set((have || []).map((r) => r.toLowerCase()));
    const row = (r, optional) => el("li", {}, [
      el("strong", { text: r.name }), optional ? " (if needed)" : "", " — ", r.why, " ",
      have ? (mine.has(r.name.toLowerCase()) ? el("span", { class: "have", text: "✓ has it" }) : el("span", { class: optional ? "muted" : "missing", text: optional ? "not given" : "missing" })) : null]);
    return el("ul", { class: "roles" }, D.roles.read.map((r) => row(r, false)));
  }

  async function openSignin(purpose, msg) {
    try {
      const out = await api("/api/blackbaud/link", { purpose });
      window.open(out.url, "_blank", "noopener");
      say(msg, "Blackbaud's sign-in opened in a new tab. When it says you're done, come back and choose Check again.", "");
    } catch (e) { say(msg, e.message, "error"); }
  }

  function drawSetup() {
    $("title").textContent = "Connect Blackbaud";
    const s = D.setup;
    const conn = D.connection;
    const ready = D.ready;
    const missingRoles = conn ? D.roles.read.filter((r) => !(conn.roles || []).map((x) => x.toLowerCase()).includes(r.name.toLowerCase())) : [];
    const firstOpen = !ready ? 1 : !conn ? 6 : 8;
    const st = (n, done) => done ? "ok" : (n === firstOpen ? "todo" : "wait");

    const connectMsg = el("p", { class: "status", role: "status" });
    const checkBox = el("div");
    const checkBtn = el("button", { type: "button", class: "control", text: "Check access", on: { click: async (ev) => {
      const done = busy(ev.target, "Checking…");
      try {
        const out = await api("/api/blackbaud/check", { year });
        const li = ev.target.closest("li");
        if (out.check && li) {
          D.access_check = out.check;
          li.className = "st-" + (out.check.ok ? "ok" : "warn");
          li.querySelector(".step-state").textContent = out.check.ok ? "Done" : "Needs a look";
          const last = li.querySelector(".last-check");
          if (last) last.remove();
        }
        const icon = { ok: "✓", warn: "!", fail: "✕" };
        checkBox.replaceChildren(el("ul", { class: "plain check-lines" }, out.lines.map((l) => el("li", { class: "check-line st-" + l.status }, [
          el("span", { class: "check-icon", "aria-hidden": "true", text: icon[l.status] || "" }),
          el("div", {}, [el("strong", { text: l.label }), l.detail ? el("p", { class: "check-detail", text: l.detail }) : null,
            l.status !== "ok" && l.fix ? el("p", { class: "hint", text: l.fix }) : null])]))));
      } catch (e) { checkBox.replaceChildren(status("error", e.message)); }
      done();
    } } });

    const steps = [
      step(st(1, ready), "Register Insights with Blackbaud", [
        el("p", {}, ["Someone at the school with a Blackbaud ID signs in at ", linkOut("https://developer.blackbaud.com/apps", "SKY Developer → My applications"),
          ", chooses ", el("strong", { text: "Add" }), ", and fills in:"]),
        copyRow("Application name", "Insights for Canvas"),
        copyRow("Website URL", s.tool_url),
        copyRow("Redirect URI", s.redirect_url),
        el("p", { class: "hint", text: "The redirect URI must match exactly. Save, then keep the page open: step 3 needs the Application ID and the Application secret (Show)." }),
      ]),
      step(st(2, ready), "Get a SKY API subscription key", [
        el("p", {}, ["Still in SKY Developer, open your profile → ", linkOut("https://developer.blackbaud.com/subscriptions", "My subscriptions"),
          ". Subscribe to ", el("strong", { text: "SKY API Standard Edition" }), " if it isn't listed, then copy its ", el("strong", { text: "Primary key" }), "."]),
        el("p", { class: "hint", text: "The standard edition allows 25,000 calls a day. A full compare at a small school uses a few hundred." }),
      ]),
      step(st(3, ready), "Give Insights the three values", [
        ready ? status("ok", "Insights has the Application ID, the secret and the subscription key.")
          : el("p", {}, ["Whoever deployed Insights opens Google Cloud Shell in the Insights folder and runs the command below. It asks for the three values, keeps the secret and the key in Secret Manager, and redeploys."]),
        copyRow("In Cloud Shell", "python3 scripts/setup.py blackbaud"),
        ready ? null : el("p", { class: "hint", text: "By hand instead: BLACKBAUD_CLIENT_ID in deploy/env.yaml, and BLACKBAUD_CLIENT_SECRET and BLACKBAUD_SUBSCRIPTION_KEY as secrets (docs/BLACKBAUD.md). Reload this page after the redeploy." }),
      ]),
      step(conn ? "ok" : (ready ? "warn" : "wait"), "Allow the application in your school's Blackbaud", [
        el("p", {}, ["A Blackbaud ", el("strong", { text: "Marketplace admin" }), " at the school goes to ", linkOut("https://app.blackbaud.com/marketplace/manage", "Marketplace → Manage"),
          ", chooses ", el("strong", { text: "Connect app" }), ", pastes the Application ID, and connects it."]),
        copyRow("Application ID", s.application_id),
        el("p", { class: "hint", text: "Without this, step 6 ends on a Blackbaud page saying the application isn't allowed." }),
      ]),
      step(conn && !missingRoles.length ? "ok" : (conn ? "warn" : (ready ? "warn" : "wait")), "Make an account in Blackbaud for Insights", [
        el("p", { text: "A platform manager adds a user in Education Management just for Insights (for example “Insights Integration”), signed in with its own Blackbaud ID email that a person at the school can open. Nobody uses it day to day: Insights reads Blackbaud as this account. Give it only these roles:" }),
        rolesList(conn ? conn.roles : null),
        el("p", { class: "hint", text: "Insights only ever reads with this account; it can't send anything else (the code allows GET requests only). The people who record attendance use their own accounts with the Attendance Manager role." }),
      ]),
      step(st(6, !!conn), "Connect", [
        conn ? el("div", {}, [status("ok", "Connected as " + ((conn.user || {}).name || "?") + (conn.environment ? " (" + conn.environment + ")" : "") + " by " + (conn.connected_by || "?") + ", " + when(conn.connected_at) + "."),
          conn.refresh_expires_at ? el("p", { class: "hint", text: "The connection renews itself whenever Insights uses it, and lapses on " + I.shortDate(conn.refresh_expires_at) + " if it's never used before then." }) : null,
          missingRoles.length ? status("error", "This account doesn't have " + missingRoles.map((r) => r.name).join(" or ") + " yet. Add the role, then connect again.") : null])
          : el("p", {}, ["An Insights admin chooses ", el("strong", { text: "Connect Blackbaud" }), " and, in the tab that opens, signs in to Blackbaud ", el("strong", { text: "as the account from step 5" }), " (sign out of your own Blackbaud first, or use a private window) and allows access."]),
        D.admin ? el("div", { class: "copy-row" }, [
          el("button", { type: "button", class: "control" + (conn ? "" : " primary"), text: conn ? "Connect again" : "Connect Blackbaud", disabled: !ready, on: { click: () => openSignin("connect", connectMsg) } }),
          el("button", { type: "button", class: "control quiet", text: "Check again", on: { click: () => { load().catch((e) => say(connectMsg, e.message, "error")); } } }),
          conn ? el("button", { type: "button", class: "control danger-quiet", text: "Disconnect", on: { click: async () => {
            if (!window.confirm("Disconnect Blackbaud? Courses & rosters and attendance stop until someone connects again.")) return;
            try { await api("/api/blackbaud/disconnect", {}); await load(); } catch (e) { say(connectMsg, e.message, "error"); }
          } } }) : null]) : el("p", { class: "hint", text: "Only Insights admins connect Blackbaud." }),
        connectMsg,
      ]),
      step(!conn ? "wait" : !D.access_check ? "todo" : D.access_check.ok ? "ok" : "warn", "Check what Insights can read", [
        el("p", { text: "Tries each read Insights needs, once, and says what to do about any that fail. Nothing is changed anywhere." }),
        D.access_check ? el("p", { class: "muted small last-check", text: "Last checked " + when(D.access_check.at) + " by " + D.access_check.by + (D.access_check.ok ? ": everything needed worked." : ": something needed failed. Check again after fixing it.") }) : null,
        el("div", { class: "copy-row" }, [checkBtn]), checkBox,
      ]),
      step(conn && (D.config.terms || {})[year] ? "ok" : (conn ? "todo" : "wait"), "Your school's choices", [choicesBlock()]),
      step(s.canvas_scopes.length ? "warn" : "ok", "Canvas permissions", [
        el("p", { text: "Courses & rosters makes its changes in Canvas as the person who applies them, so they need a Canvas admin role. Name them on Settings → Courses & rosters." }),
        s.scopes_enforced && s.canvas_scopes.length ? el("div", {}, [
          el("p", { text: "Your Canvas API key limits what Insights may do. In Canvas → Admin → Developer Keys, edit Insights' API key and tick these too, then add them to API_SCOPES in deploy/env.yaml and redeploy:" }),
          el("ul", {}, s.canvas_scopes.map((x) => el("li", {}, el("code", { text: x })))),
          copyRow("All of them", s.canvas_scopes.join(" "))])
          : status("ok", s.scopes_enforced ? "The API key already allows everything Courses & rosters does." : "The API key doesn't limit scopes, so nothing to add."),
      ]),
      step(!D.config.record_attendance ? "off" : D.config.excuse_type_id ? "ok" : "todo", "Recording attendance in Blackbaud (optional)", attendanceStep()),
    ];
    view.replaceChildren(
      el("p", { class: "lede muted", text: "Ten steps, most of them once. Steps 1–5 happen in Blackbaud and Google Cloud; Insights shows what to copy at each one." }),
      el("ol", { class: "guide" }, steps),
      D.connection && D.can_run ? el("p", {}, el("a", { class: "control primary", href: "#rosters", text: "Go to Courses & rosters" })) : null,
    );
    if (conn) loadChoices();
  }

  // The school's choices (step 8).
  const choicesBox = el("div");
  function choicesBlock() {
    if (!D.connection) return el("p", { class: "muted", text: "Once Blackbaud is connected: which school levels to bring in, which Canvas term each Blackbaud term goes in, and how new courses and sections are named." });
    return choicesBox;
  }

  async function loadChoices() {
    choicesBox.replaceChildren(status("", "Reading Blackbaud and Canvas…"));
    try {
      choices = await api("/api/blackbaud/choices?year=" + encodeURIComponent(year));
      drawChoices();
    } catch (e) { choicesBox.replaceChildren(status("error", e.message)); }
  }

  function drawChoices() {
    const cfg = JSON.parse(JSON.stringify(D.config));
    const msg = el("p", { class: "status", role: "status" });
    const yearSel = el("input", { type: "text", value: year, size: "7", "aria-label": "School year", "data-filter": "", on: { change: (e) => { year = e.target.value.trim(); loadChoices(); } } });
    const levels = el("div", { class: "levels" }, choices.levels.length ? choices.levels.map((lv) => {
      const box = el("input", { type: "checkbox", checked: cfg.levels.includes(lv.id) });
      box.addEventListener("change", () => { cfg.levels = box.checked ? [...cfg.levels, lv.id] : cfg.levels.filter((x) => x !== lv.id); });
      return el("label", {}, [box, lv.name]);
    }) : el("span", { class: "muted", text: "No school levels read." }));
    const mapping = Object.assign({}, (cfg.terms || {})[year] || {});
    const termRows = (choices.blackbaud_terms || []).map((name) => {
      const sel = el("select", { "aria-label": "Canvas term for " + name }, [el("option", { value: "", text: name === "Full year" ? "Choose…" : "Same as Full year" }),
        ...choices.canvas_terms.map((t) => el("option", { value: String(t.id), text: t.name + (t.start ? " (" + t.start + ")" : "") }))]);
      sel.value = mapping[name] ? String(mapping[name]) : "";
      sel.addEventListener("change", () => { if (sel.value) mapping[name] = Number(sel.value); else delete mapping[name]; });
      return el("tr", {}, [el("th", { scope: "row", text: name }), el("td", {}, sel)]);
    });
    const input = (key, label, hint, attrs) => {
      const i = el("input", Object.assign({ type: "text", value: cfg[key] }, attrs || {}));
      i.addEventListener("input", () => { cfg[key] = i.type === "number" ? Number(i.value || 0) : i.value; preview(); });
      return I.field(label, i, hint);
    };
    const sample = el("p", { class: "hint" });
    const fill = (p, v) => p.replace(/\{(\w+)\}/g, (m, k) => v[k] || "").replace(/\(\s*\)/g, "").replace(/\s+/g, " ").trim();
    const preview = () => {
      const v = { course: "Algebra 1", code: "ALG1", label: "Block 2", block: "Block 2", identifier: "ALG1-2", term: "Full year", teacher: "Ana Ruiz", year };
      sample.textContent = "For example: course “" + fill(cfg.course_name, v) + "” (" + fill(cfg.course_code, v) + "), section “" + fill(cfg.section_name, v) + "”.";
    };
    const accounts = el("input", { type: "checkbox", checked: cfg.new_accounts, on: { change: (e) => { cfg.new_accounts = e.target.checked; } } });
    const toggle = (key, text) => el("label", { class: "check" }, [el("input", { type: "checkbox", checked: cfg[key], on: { change: (e) => { cfg[key] = e.target.checked; } } }), " " + text]);
    cfg.blueprints = (cfg.blueprints || []).slice();
    const bpBox = el("div");
    const drawBlueprints = () => {
      const bps = choices.blueprints || [];
      bpBox.replaceChildren(
        bps.length ? el("ul", { class: "plain bp-rows" }, cfg.blueprints.map((b, i) => {
          const pat = el("input", { type: "text", value: b.pattern, placeholder: "e.g. ^CHEM or Algebra", "aria-label": "Courses for this blueprint" });
          pat.addEventListener("input", () => { b.pattern = pat.value; });
          const sel = el("select", { "aria-label": "Blueprint" }, bps.map((x) => el("option", { value: String(x.id), text: x.name + (x.code ? " (" + x.code + ")" : ""), selected: x.id === b.course_id })));
          sel.addEventListener("change", () => { b.course_id = Number(sel.value); b.name = (bps.find((x) => x.id === b.course_id) || {}).name || ""; });
          return el("li", { class: "bp-row" }, [pat, el("span", { class: "muted", text: "use" }), sel,
            el("button", { type: "button", class: "control quiet", text: "Remove", on: { click: () => { cfg.blueprints.splice(i, 1); drawBlueprints(); } } })]);
        })) : el("p", { class: "muted", text: "Canvas has no blueprint courses in this account yet." }),
        bps.length ? el("button", { type: "button", class: "control quiet", text: "Add a blueprint", on: { click: () => { cfg.blueprints.push({ pattern: "", course_id: bps[0].id, name: bps[0].name }); drawBlueprints(); } } }) : null);
    };
    drawBlueprints();
    const save = el("button", { type: "button", class: "control primary", text: "Save choices", on: { click: async (ev) => {
      const done = busy(ev.target, "Saving…");
      try {
        const out = await api("/api/blackbaud/config", { changes: { levels: cfg.levels, terms: { [year]: mapping }, course_name: cfg.course_name,
          course_code: cfg.course_code, section_name: cfg.section_name, skip: cfg.skip, account_id: cfg.account_id,
          new_accounts: cfg.new_accounts, auth_provider: cfg.auth_provider, student_id: cfg.student_id,
          blueprints: cfg.blueprints, copy_last_year: cfg.copy_last_year, course_dates: cfg.course_dates } });
        D.config = out.config;
        say(msg, "Saved.", "ok");
      } catch (e) { say(msg, e.message, "error"); }
      done();
    } } });
    const idSel = el("select", { "aria-label": "Canvas SIS user IDs are" }, [["", "Work it out at the first compare"], ["user_id", "Blackbaud user IDs"], ["host_id", "Blackbaud host IDs"], ["student_id", "Blackbaud student IDs"]].map(([v, t]) => el("option", { value: v, text: t })));
    idSel.value = cfg.student_id || "";
    idSel.addEventListener("change", () => { cfg.student_id = idSel.value; });
    choicesBox.replaceChildren(
      choices.errors.length ? status("error", choices.errors.join(" ")) : null,
      el("div", { class: "bb-choices" }, [I.field("School year", yearSel, "Blackbaud calls it " + (choices.blackbaud_year || "…") + ". Terms are chosen per year."),
        I.field("Canvas's SIS user IDs are", idSel, "Which Blackbaud ID your Canvas SIS user IDs hold. If you're not sure, the first compare works it out.")]),
      el("h3", { class: "sub-h", text: "School levels to bring into Canvas" }), levels,
      el("p", { class: "hint", text: "None ticked means every level." }),
      el("h3", { class: "sub-h", text: "Which Canvas term each Blackbaud term goes in (" + year + ")" }),
      choices.canvas_terms.length ? el("table", { class: "term-map" }, el("tbody", {}, termRows))
        : status("error", "No Canvas terms read. Courses & rosters reads Canvas as you, which needs a Canvas admin role."),
      el("p", { class: "hint", text: "Full year is for classes that run more than one term. A one-term class goes in its term's Canvas term, or Full year's if you leave it." }),
      el("h3", { class: "sub-h", text: "Names for new courses and sections" }),
      el("div", { class: "bb-choices" }, [
        input("course_name", "Course name", "{course} {code} {term} {year}"),
        input("course_code", "Course code", "{code} {course} {year}"),
        input("section_name", "Section name", "{course} {label} (the block, or Blackbaud's section identifier) {block} {identifier} {teacher}"),
        input("skip", "Courses never brought into Canvas", "A pattern on the course code or name, e.g. ^(ADV|STUDY)", { placeholder: "e.g. Advisory|Study hall" }),
        input("account_id", "Canvas account for new courses", "Its number in Canvas (Admin → the account's address). 0 for the main account.", { type: "number", min: "0" })]),
      sample,
      el("h3", { class: "sub-h", text: "Getting new courses ready for teachers" }),
      el("p", { class: "hint", text: "Each is offered as a change to tick when a course is created, never done on its own." }),
      el("p", { class: "field-label", text: "Blueprints: courses whose code or name matches get linked to that blueprint" }), bpBox,
      toggle("copy_last_year", "A new course without a blueprint can start with last year's course of the same code (copied from the newest one Canvas has)"),
      toggle("course_dates", "One-term courses open and close with their Blackbaud term's dates"),
      el("h3", { class: "sub-h", text: "Students with no Canvas account" }),
      el("label", { class: "check" }, [accounts, " Offer to create their Canvas accounts (login: their school email; SIS ID: their Blackbaud student ID)"]),
      input("auth_provider", "Their login method", "Canvas's authentication provider ID (Admin → Authentication), e.g. google. Empty: Canvas's default."),
      el("div", { class: "form-foot" }, [save, msg]));
    preview();
  }

  // --- Courses & rosters -----------------------------------------------------------------------

  function drawRosters() {
    $("title").textContent = "Courses & rosters";
    if (!D.connection) {
      view.replaceChildren(sheet("Connect Blackbaud first", [el("p", { text: "Courses & rosters reads Blackbaud's classes through the school's connection." }), el("a", { class: "control primary", href: "#setup", text: "Open the setup guide" })]));
      return;
    }
    const msg = el("p", { class: "status", role: "status" });
    const yearIn = el("input", { type: "text", value: year, size: "7", "aria-label": "School year" });
    const compareBtn = el("button", { type: "button", class: "control primary", text: "Compare Canvas with Blackbaud", on: { click: async (ev) => {
      year = yearIn.value.trim();
      const done = busy(ev.target, "Reading Blackbaud and Canvas…");
      say(msg, "Reading every class in Blackbaud and every course in the Canvas term. This can take a minute.");
      try {
        plan = await api("/api/rosters/compare", { year });
        ticked = new Set(plan.rows.filter((r) => r.default).map((r) => r.id));
        kindFilter = ""; F = view0();
        D.watch = {};
        say(msg, "");
        drawPlan();
      } catch (e) { say(msg, e.message, "error"); }
      done();
    } } });
    const w = D.watch || {};
    view.replaceChildren(
      w.changed ? status("error", "Blackbaud's class rosters for " + w.year + " changed since the last compare (" + plural(w.changed, "section") + "). Compare again to see what that means for Canvas.") : null,
      sheet("Compare", [
        el("p", { text: "Reads the year's classes from Blackbaud and the courses in the Canvas terms chosen on Setup, and lists what's different. Nothing changes in Canvas until you tick changes and apply them." }),
        el("div", { class: "plan-head" }, [el("label", { text: "School year " }), yearIn, compareBtn]), msg]),
      runsBlock(),
      el("div", { id: "plan" }),
    );
  }

  function runsBlock() {
    if (!D.runs.length) return null;
    return sheet("Earlier compares", el("div", { class: "table-wrap" }, el("table", { class: "class-table" }, [
      el("thead", {}, el("tr", {}, ["When", "Year", "By", "Changes listed", "Made", ""].map((t) => el("th", { scope: "col", text: t })))),
      el("tbody", {}, D.runs.map((r) => el("tr", {}, [el("td", { text: when(r.at) }), el("td", { text: r.year }), el("td", { text: r.by }),
        el("td", { text: String(r.rows) }), el("td", { text: r.applied + (r.failed ? " (" + r.failed + " didn't work)" : "") + (r.undone ? ", undone" : "") }),
        el("td", {}, [el("button", { type: "button", class: "control quiet", text: "Open", on: { click: async () => {
          try { plan = await api("/api/rosters/runs/" + r.id); plan.id = r.id; ticked = new Set(); kindFilter = ""; F = view0(); drawPlan(); } catch (e) { window.alert(e.message); }
        } } }),
        r.applied && !r.undone ? el("button", { type: "button", class: "control danger-quiet", text: "Undo", on: { click: (ev) => undoRun(r.id, ev.target) } }) : null])]))),
    ])));
  }

  async function undoRun(id, btn) {
    if (!window.confirm("Undo this run? Enrollments it added become inactive, ones it made inactive are switched back on, names go back and links are removed. Courses, sections and accounts it created stay in Canvas for you to delete there.")) return;
    const done = busy(btn, "Undoing…");
    try {
      let out;
      do {
        out = await api("/api/rosters/runs/" + id + "/undo", {});
        if (out.left > 0) btn.textContent = "Undoing… " + out.left + " left";
      } while (out.left > 0);
      await load();
    } catch (e) { window.alert(e.message); }
    done();
  }

  function drawPlan() {
    const box = $("plan") || el("div", { id: "plan" });
    if (!box.isConnected) view.append(box);
    const applied = plan.applied || {};
    const stateOf = (r) => { const a = applied[r.id]; return a ? (a.ok ? "done" : "failed") : ticked.has(r.id) ? "ticked" : "unticked"; };
    const shows = (r) => (!kindFilter || r.kind === kindFilter) && (!F.newOnly || r.new)
      && (!F.state || (F.state === "todo" ? stateOf(r) !== "done" : stateOf(r) === F.state))
      && (!F.q || (r.label + " " + (r.group || "") + " " + (r.name || "")).toLowerCase().includes(F.q.toLowerCase()));
    let rows = plan.rows.filter(shows);
    const counts = plan.counts || {};
    const kinds = el("div", { class: "plan-kinds", role: "group", "aria-label": "Show" }, [
      el("button", { type: "button", class: "chip", "aria-pressed": String(!kindFilter), on: { click: () => { kindFilter = ""; drawPlan(); } } }, ["Everything ", el("span", { class: "count", text: String(plan.rows.length) })]),
      ...Object.keys(KINDS).filter((k) => counts[k]).map((k) => el("button", { type: "button", class: "chip", "aria-pressed": String(kindFilter === k), on: { click: () => { kindFilter = k; drawPlan(); } } }, [KINDS[k] + " ", el("span", { class: "count", text: String(counts[k]) })]))]);
    const groupOf = (r) => r.group || (r.kind === "sync" ? "Blueprints" : "Canvas accounts");
    const rowEl = (r, sync) => {
      const a = applied[r.id];
      const box = el("input", { type: "checkbox", checked: ticked.has(r.id), disabled: a && a.ok });
      box.addEventListener("change", () => { if (box.checked) ticked.add(r.id); else ticked.delete(r.id); sync(); bar(); });
      return el("li", {}, el("label", {}, [box, el("span", { class: "kind k-" + r.kind, text: KINDS[r.kind] }),
        r.new ? el("span", { class: "kind k-new", text: "New" }) : null, el("span", {}, [r.label,
        a ? el("span", { class: "result " + (a.ok ? "ok" : "fail"), text: a.ok ? "  ✓ done" + (a.existed ? " (it was already there)" : "") : "  ✕ " + a.message }) : null])]));
    };
    // One class's changes, with a box that ticks the ones shown and a fold.
    const groupEl = (g, rs) => {
      const open = rs.filter((r) => !(applied[r.id] || {}).ok);
      const all = el("input", { type: "checkbox", "aria-label": "Tick every change shown for " + g, disabled: !open.length });
      const count = el("span", { class: "muted small" });
      const sync = () => {
        const n = open.filter((r) => ticked.has(r.id)).length;
        all.checked = open.length > 0 && n === open.length;
        all.indeterminate = n > 0 && n < open.length;
        count.textContent = plural(rs.length, "change") + (open.length ? ", " + n + " ticked" : ", all done");
      };
      const list = el("ul", { class: "plan-rows", hidden: F.folded.has(g) }, rs.map((r) => rowEl(r, sync)));
      all.addEventListener("change", () => { open.forEach((r) => { if (all.checked) ticked.add(r.id); else ticked.delete(r.id); }); drawList(); bar(); });
      const fold = el("button", { type: "button", class: "control quiet small fold", "aria-expanded": String(!F.folded.has(g)), text: F.folded.has(g) ? "Show" : "Hide",
        on: { click: () => { if (F.folded.has(g)) F.folded.delete(g); else F.folded.add(g); drawList(); } } });
      sync();
      return el("div", { class: "plan-group" }, [el("div", { class: "group-head" }, [all, el("h3", { text: g }), count, fold]), list]);
    };
    const listBox = el("div");
    const shownNote = el("p", { class: "muted small", role: "status" });
    function drawList() {
      rows = plan.rows.filter(shows);
      const groups = {};
      rows.forEach((r) => { (groups[groupOf(r)] = groups[groupOf(r)] || []).push(r); });
      const filtered = rows.length !== plan.rows.length;
      shownNote.textContent = filtered ? rows.length + " of " + plural(plan.rows.length, "change") + " shown." : "";
      listBox.replaceChildren(...(rows.length ? Object.entries(groups).map(([g, rs]) => groupEl(g, rs))
        : plan.rows.length ? [el("p", { class: "empty" }, ["No changes match these filters. ",
          el("button", { type: "button", class: "control quiet", text: "Show everything", on: { click: () => { kindFilter = ""; F = Object.assign(view0(), { folded: F.folded }); drawPlan(); } } })])] : []));
    }
    const setAll = (on) => { rows.forEach((r) => { if (!(applied[r.id] || {}).ok) { if (on) ticked.add(r.id); else ticked.delete(r.id); } }); drawList(); bar(); };
    // Whatever the filters show: clear every tick, or go back to the ticks
    // the compare started with (made-inactive, weak links and renames off).
    const untickEverything = () => { ticked.clear(); drawList(); bar(); };
    const usualTicks = () => { ticked = new Set(plan.rows.filter((r) => r.default && !(applied[r.id] || {}).ok).map((r) => r.id)); drawList(); bar(); };
    // Text, state and new-only: they redraw just the list, so typing keeps its place.
    const find = el("input", { type: "search", placeholder: "Find a name or course", "aria-label": "Find a change", value: F.q,
      on: { input: (e) => { F.q = e.target.value; drawList(); bar(); } } });
    const stateSel = el("select", { "aria-label": "Show changes that are", on: { change: (e) => { F.state = e.target.value; drawList(); bar(); } } },
      [["", "Any state"], ["todo", "Not made yet"], ["ticked", "Ticked"], ["unticked", "Not ticked"], ["failed", "Didn't work"], ["done", "Done"]]
        .map(([v, t]) => el("option", { value: v, text: t, selected: F.state === v })));
    const newCount = plan.rows.filter((r) => r.new).length;
    const newOnly = plan.since ? el("label", { class: "check" }, [el("input", { type: "checkbox", checked: F.newOnly, disabled: !newCount && !F.newOnly,
      on: { change: (e) => { F.newOnly = e.target.checked; drawList(); bar(); } } }), " Only new since the last compare (" + newCount + ")"]) : null;
    const folding = el("span", { class: "fold-all" }, [
      el("button", { type: "button", class: "control quiet small", text: "Hide every class", on: { click: () => { rows.forEach((r) => F.folded.add(groupOf(r))); drawList(); } } }),
      el("button", { type: "button", class: "control quiet small", text: "Show every class", on: { click: () => { F.folded.clear(); drawList(); } } })]);
    const applyMsg = el("p", { class: "status", role: "status" });
    const applyBtn = el("button", { type: "button", class: "control primary" });
    // The kind filter is only a view: changes depend on each other (a section
    // needs its course), so ticks it hides stay ticked, and the bar says so.
    const hiddenNote = el("span", { class: "ticked-note" });
    const prog = I.progress();
    prog.hide();
    const bar = () => {
      const pending = plan.rows.filter((r) => ticked.has(r.id) && !(applied[r.id] || {}).ok);
      const n = pending.length;
      const hidden = pending.filter((r) => !shows(r)).length;
      applyBtn.textContent = n ? "Make " + plural(n, "change") + " in Canvas" : "Tick the changes to make";
      applyBtn.disabled = !n;
      hiddenNote.textContent = hidden ? plural(hidden, "ticked change") + " " + (hidden === 1 ? "isn't" : "aren't") + " shown by these filters but will be made too." : "";
    };
    applyBtn.addEventListener("click", async () => {
      const chosen = plan.rows.filter((r) => ticked.has(r.id) && !(applied[r.id] || {}).ok);
      const by = {};
      chosen.forEach((r) => { by[KINDS[r.kind]] = (by[KINDS[r.kind]] || 0) + 1; });
      if (!window.confirm("Make these changes in Canvas, as you?\n\n" + Object.entries(by).map(([k, n]) => "• " + k + ": " + n).join("\n") + "\n\nEach is recorded with this compare and can be undone.")) return;
      const done = busy(applyBtn, "Making changes…");
      try {
        let out, made = 0;
        do {
          out = await api("/api/rosters/runs/" + plan.id + "/apply", { rows: chosen.map((r) => r.id) });
          plan.applied = out.applied;
          made = chosen.filter((r) => (out.applied[r.id] || {}).ok).length;
          const tried = chosen.filter((r) => out.applied[r.id]).length;
          prog.set(tried, chosen.length, made + " of " + chosen.length + " made" + (out.left ? "; still going…" : "."));
        } while (out.left > 0);
        const failed = chosen.filter((r) => out.applied[r.id] && !out.applied[r.id].ok).length;
        prog.hide();
        drawPlan();
        const m = $("applyMsg");
        if (m) say(m, made + " made" + (failed ? "; " + failed + " didn't work (marked ✕, with Canvas's reason)." : "."), failed ? "error" : "ok");
        D = Object.assign(D, await api("/api/blackbaud"));
      } catch (e) { prog.hide(); say(applyMsg, e.message, "error"); }
      done();
    });
    applyMsg.id = "applyMsg";
    // The classes' status filter sits beside the table's own find box.
    setTimeout(() => { const f = classTable.closest(".table-wrap") && classTable.closest(".table-wrap").previousElementSibling;
      if (f && f.classList.contains("table-find")) f.prepend(classSel); else classTable.closest(".table-wrap").before(classSel); }, 0);
    drawList();
    bar();
    const classRows = (plan.classes || []).map((c) => {
      const pick = el("select", { "aria-label": "Canvas section for " + c.course + " " + c.label }, [
        el("option", { value: "", text: c.canvas ? "Linked: " + c.canvas.course + " · " + c.canvas.name : (c.link ? "Suggested: " + c.link.name + " (" + c.link.share + "%)" : "Not in Canvas yet") }),
        el("option", { value: "0", text: "Make it a new section" }),
        ...(plan.unlinked || []).map((s) => el("option", { value: String(s.id), text: "Link to " + s.course + " · " + s.name }))]);
      pick.addEventListener("change", async () => {
        try {
          await api("/api/rosters/link", { year: plan.year, lead: c.lead, section_id: pick.value === "" ? null : Number(pick.value) });
          pick.after(el("span", { class: "muted small", text: " Saved. Compare again to see what it means." }));
        } catch (e) { window.alert(e.message); }
      });
      const state = c.canvas ? "linked" : c.link ? "suggested" : "new";
      return el("tr", { "data-state": state, "data-off": F.classState && F.classState !== state ? "1" : null }, [el("td", { text: c.course }), el("td", { text: c.label }), el("td", { text: c.span }), el("td", { text: String(c.students) }),
        el("td", { text: (c.teachers || []).join(", ") }), el("td", {}, pick)]);
    });
    const classCounts = { linked: 0, suggested: 0, new: 0 };
    (plan.classes || []).forEach((c) => { classCounts[c.canvas ? "linked" : c.link ? "suggested" : "new"]++; });
    const classSel = el("select", { "aria-label": "Show classes that are", "data-filter": "", on: { change: (e) => {
      F.classState = e.target.value;
      classRows.forEach((tr) => { if (F.classState && tr.dataset.state !== F.classState) tr.dataset.off = "1"; else delete tr.dataset.off; });
      I.refreshTable(classTable);
    } } }, [["", "Every class"], ["linked", "Linked to a Canvas section (" + classCounts.linked + ")"], ["suggested", "With a suggested section (" + classCounts.suggested + ")"],
      ["new", "Not in Canvas yet (" + classCounts.new + ")"]].map(([v, t]) => el("option", { value: v, text: t, selected: F.classState === v })));
    const classTable = el("table", { class: "class-table", "data-sort": "bb-classes", "data-find": "Find a class or teacher" }, [
      el("thead", {}, el("tr", {}, ["Course", "Section", "Runs", "Students", "Teachers", "In Canvas"].map((t) => el("th", { scope: "col", text: t })))),
      el("tbody", {}, classRows)]);
    box.replaceChildren(
      sheet("What's different (" + plan.year + ", Blackbaud's " + plan.blackbaud_year + ")", [
        el("p", { class: "muted", text: "Compared " + when(plan.at) + " by " + plan.by + ". Students matched on " + ({ host_id: "Blackbaud host IDs", user_id: "Blackbaud user IDs", student_id: "Blackbaud student IDs" }[plan.student_id] || "nothing yet (no Canvas SIS IDs matched)") + " in Canvas's SIS IDs; teachers on email." }),
        plan.since ? el("p", { class: "muted small", text: "Last compared " + when(plan.since.at) + " by " + plan.since.by + ": " + (newCount ? plural(newCount, "change") + " " + (newCount === 1 ? "is" : "are") + " new since then (marked New)." : "nothing new since then.") }) : null,
        !plan.rows.length ? status("ok", "Canvas matches Blackbaud for these classes.") : null,
        plan.rows.length ? kinds : null,
        plan.rows.length ? el("div", { class: "filters plan-filters" }, [el("div", { class: "search" }, find), stateSel, newOnly]) : null,
        plan.rows.length ? el("div", { class: "plan-head" }, [el("button", { type: "button", class: "control quiet", text: "Tick all shown", on: { click: () => setAll(true) } }),
          el("button", { type: "button", class: "control quiet", text: "Untick all shown", on: { click: () => setAll(false) } }),
          el("button", { type: "button", class: "control quiet", text: "Untick everything", title: "Including changes the filters hide", on: { click: untickEverything } }),
          el("button", { type: "button", class: "control quiet", text: "Back to the usual ticks", title: "Everything ticked except made-inactive, links under 80% and renames", on: { click: usualTicks } }), folding,
          el("span", { class: "hint", text: "Made-inactive, links under 80% and renames start unticked." })]) : null,
        shownNote, listBox,
        el("div", { class: "apply-bar" }, [applyBtn, hiddenNote, prog.node, applyMsg])]),
      tellBlock(),
      problemsBlock(),
      sheet("Classes (" + (plan.classes || []).length + ")", [
        el("p", { class: "muted", text: "Each Blackbaud class and its Canvas section. To pair a class with an existing section by hand, or have it get a new one, choose here and compare again." }),
        el("div", { class: "table-wrap" }, classTable),
        (plan.skipped || []).length ? el("p", { class: "hint", text: "Left out by your pattern: " + plan.skipped.join(", ") }) : null]),
    );
  }

  // What couldn't be matched, by kind, to search and to copy for whoever fixes it.
  const PROBLEM_KINDS = [
    ["match", "Matching", /^Only \d+ of \d+ Blackbaud students matched/],
    ["student", "Students with no Canvas account", /has no Canvas account matching/],
    ["teacher", "Teachers not found in Canvas", /^Teacher .* isn't in Canvas/],
    ["setup", "Setup", /No Canvas term chosen|Couldn't read the blueprint/],
    ["other", "Other", /./],
  ];
  function problemsBlock() {
    const all = plan.problems || [];
    if (!all.length) return null;
    const kindOf = (p) => PROBLEM_KINDS.find(([, , re]) => re.test(p))[0];
    let q = "";
    const list = el("div");
    const count = el("span", { class: "muted small", role: "status" });
    const draw = () => {
      const shown = all.filter((p) => !q || p.toLowerCase().includes(q.toLowerCase()));
      count.textContent = q ? shown.length + " of " + all.length + " shown" : "";
      list.replaceChildren(...PROBLEM_KINDS.map(([k, label]) => {
        const ps = shown.filter((p) => kindOf(p) === k);
        if (!ps.length) return null;
        return el("details", { class: "problem-group", open: k === "match" || k === "setup" || all.length <= 12 || !!q },
          [el("summary", { text: label + " (" + ps.length + ")" }), el("ul", { class: "problems" }, ps.map((p) => el("li", { text: p })))]);
      }));
    };
    const find = el("input", { type: "search", placeholder: "Find a name or course", "aria-label": "Find a problem", on: { input: (e) => { q = e.target.value; draw(); } } });
    const copy = el("button", { type: "button", class: "control quiet", text: "Copy the list", on: { click: (e) => {
      const text = PROBLEM_KINDS.map(([k, label]) => { const ps = all.filter((p) => kindOf(p) === k); return ps.length ? label + "\n" + ps.map((p) => "- " + p).join("\n") : ""; }).filter(Boolean).join("\n\n");
      I.copyText(text, e.target);
    } } });
    draw();
    return sheet("Can't be matched (" + all.length + ")", [el("div", { class: "filters" }, [el("div", { class: "search" }, find), copy, count]), list],
      "Fix these in Blackbaud or Canvas (a missing email or SIS ID, usually), then compare again. Copy the list to send to whoever fixes them.");
  }

  // After applying: one message to each teacher with new courses, previewed first.
  function tellBlock() {
    const applied = plan.applied || {};
    const madeAny = plan.rows.some((r) => (r.kind === "course" || r.kind === "teacher") && (applied[r.id] || {}).ok);
    if (!madeAny || !plan.id) return null;
    const box = el("div");
    const msg = el("p", { class: "status", role: "status" });
    const preview = el("button", { type: "button", class: "control", text: "Preview the messages", on: { click: async (ev) => {
      const done = busy(ev.target, "Working them out…");
      try {
        const out = await api("/api/rosters/runs/" + plan.id + "/teachers", {});
        if (!out.messages.length) { box.replaceChildren(status("ok", out.already ? "Every teacher with new courses here has been told." : "No teacher has a new course from this compare.")); done(); return; }
        const send = el("button", { type: "button", class: "control primary", text: "Send " + plural(out.messages.length, "message"), on: { click: async (e2) => {
          const done2 = busy(e2.target, "Sending…");
          try { const r = await api("/api/rosters/runs/" + plan.id + "/teachers", { confirm: true }); box.replaceChildren(status("ok", "Sent " + r.sent + " of " + r.of + ".")); }
          catch (err) { say(msg, err.message, "error"); done2(); }
        } } });
        box.replaceChildren(...out.messages.map((m) => el("details", { class: "preview" }, [el("summary", { text: m.teacher + " · " + plural(m.courses, "course") }),
          el("p", { class: "small", text: m.subject }), el("pre", { class: "message-body", text: m.body })])), el("div", { class: "copy-row" }, [send]));
      } catch (e) { say(msg, e.message, "error"); }
      done();
    } } });
    return sheet("Tell teachers their courses are ready", [el("p", { class: "muted", text: "One message to each teacher with a new course from this compare: a link to each course, and whether it's linked to a blueprint, copied from last year, or empty. By email where Insights sends email, otherwise a Canvas message. You see them before anything is sent, and each teacher is told once." }),
      el("div", { class: "copy-row" }, [preview]), box, msg]);
  }

  // --- Attendance --------------------------------------------------------------------------------

  async function drawAttendance() {
    $("title").textContent = "Record planned absences";
    view.replaceChildren(status("", "Loading planned absences…"));
    let d;
    try { d = await api("/api/attendance"); } catch (e) { view.replaceChildren(status("error", e.message)); return; }
    const msg = el("p", { class: "status", role: "status" });
    const excuse = el("select", { "aria-label": "Excuse" }, [el("option", { value: "", text: "Choose the excuse…" }),
      ...d.excuses.map((x) => el("option", { value: String(x.id), text: x.name + (x.category ? " (" + x.category + ")" : "") }))]);
    excuse.value = d.excuse_type_id ? String(d.excuse_type_id) : "";
    const saveExcuse = el("button", { type: "button", class: "control quiet", text: "Use this every time", on: { click: async () => {
      try { await api("/api/blackbaud/attendance-choice", { changes: { excuse_type_id: Number(excuse.value || 0) } }); say(msg, "Saved as the usual excuse.", "ok"); }
      catch (e) { say(msg, e.message, "error"); }
    } } });
    const signin = d.me
      ? el("div", { class: "signin-bar" }, [status("ok", "Signed in to Blackbaud as " + d.me.name + " until " + when(d.me.until) + "."),
        el("button", { type: "button", class: "control quiet", text: "Sign out of Blackbaud", on: { click: async () => { await api("/api/blackbaud/disconnect", { me: true }); drawAttendance(); } } })])
      : el("div", { class: "signin-bar" }, [el("button", { type: "button", class: "control primary", text: "Sign in to Blackbaud", on: { click: () => openSignin("me", msg) } }),
        el("button", { type: "button", class: "control quiet", text: "Check again", on: { click: () => drawAttendance() } }),
        el("span", { class: "hint", text: "Records are sent as you, so Blackbaud checks your Attendance Manager role. The sign-in lasts an hour." })]);
    const row = (a) => {
      const cell = el("td");
      const action = () => {
        if (a.recorded) {
          cell.replaceChildren(el("span", { text: "Recorded " + when(a.recorded.at) + " by " + a.recorded.by + " (" + a.recorded.excuse + ")" }),
            a.changed_after ? el("p", { class: "status error", text: "The absence changed after it was recorded. Change the record in Blackbaud." }) : null);
          return;
        }
        if (a.status === "cancelled") { cell.textContent = "Cancelled"; return; }
        cell.replaceChildren(el("button", { type: "button", class: "control", text: "Record in Blackbaud", disabled: !d.me, title: d.me ? "" : "Sign in to Blackbaud first", on: { click: (ev) => previewIt(ev.target) } }));
      };
      const previewIt = async (btn) => {
        const done = busy(btn, "Checking…");
        try {
          const out = await api("/api/attendance/" + a.id, { excuse_type_id: Number(excuse.value || 0) });
          const p = out.preview;
          const confirmBtn = el("button", { type: "button", class: "control primary", text: "Send to Blackbaud", on: { click: async (ev) => {
            const done2 = busy(ev.target, "Sending…");
            try {
              const res = await api("/api/attendance/" + a.id, { excuse_type_id: Number(excuse.value || 0), confirm: true });
              Object.assign(a, res.absence);
              action();
            } catch (e) { cell.append(status("error", e.message)); done2(); }
          } } });
          cell.replaceChildren(el("div", { class: "preview" }, [el("p", { text: "Insights will send this one record to Blackbaud:" }), el("dl", {}, [
            el("dt", { text: "Student" }), el("dd", { text: p.student + " (Blackbaud " + p.blackbaud_id + ")" }),
            el("dt", { text: "Days" }), el("dd", { text: I.day(p.begin) + (p.days > 1 ? " to " + I.day(p.end) + " (" + p.days + " days)" : "") + ", all day" }),
            el("dt", { text: "Excuse" }), el("dd", { text: p.excuse }),
            el("dt", { text: "Comment" }), el("dd", { text: p.comment }),
            el("dt", { text: "Sent as" }), el("dd", { text: p.as })]),
            el("div", { class: "copy-row" }, [confirmBtn, el("button", { type: "button", class: "control quiet", text: "Cancel", on: { click: action } })])]));
        } catch (e) { cell.append(status("error", e.message)); done(); }
      };
      action();
      return el("tr", {}, [el("td", { text: a.student }), el("td", { text: I.day(a.start) + (a.end !== a.start ? " – " + I.day(a.end) : "") }),
        el("td", { text: a.reasons.join(", ") }), el("td", { text: { approved: "All teachers approved", changes: "Changes asked for", waiting: "Waiting on teachers" }[a.approval] || "" }), cell]);
    };
    view.replaceChildren(
      d.problem ? status("error", d.problem) : null,
      sheet("Your Blackbaud sign-in", [signin, el("div", { class: "copy-row" }, [el("label", { text: "Excuse " }), excuse, saveExcuse]), msg]),
      sheet("Planned absences", d.absences.length ? el("div", { class: "table-wrap" }, el("table", { class: "absence-table" }, [
        el("thead", {}, el("tr", {}, ["Student", "Dates", "Reasons", "Plan", "Blackbaud"].map((t) => el("th", { scope: "col", text: t })))),
        el("tbody", {}, d.absences.map(row))])) : el("p", { class: "empty", text: "No planned absences in the last " + 45 + " days or coming up." }),
      "One record per absence, covering its days. Insights sends nothing until you've seen it and chosen Send. Change or remove a record in Blackbaud."),
    );
  }

  load().then(guides).catch((e) => { $("status").textContent = e.message; $("status").className = "status error"; });

  // Step-by-step guide (guides.js) through a compare, for the people who keep
  // Canvas's courses in step.
  function guides() {
    if (!I.guides || !document.querySelector('a[href="#rosters"]')) return;
    I.guides("blackbaud", [{ id: "rosters-compare", title: "Bring Canvas in step with Blackbaud", auto: true, steps: [
      { title: "Compare", text: "Compare reads the year's classes from Blackbaud and the courses in your Canvas terms, and lists what's different. Nothing changes in Canvas yet.", go: "#rosters", goText: "Open Courses & rosters", target: "Compare Canvas with Blackbaud" },
      { title: "Read the list", text: "Each line is one change: a course or section to create, a student or teacher to add, someone to make inactive, a name to update. Filter to a class or a kind of change to work through it in pieces.", target: /^(Tick all shown|Untick all shown)$/ },
      { title: "Tick what to do", text: "Ticked changes are made. Making someone inactive and changing names start unticked, so nothing surprising happens; tick them only when you're sure.", target: /^(Tick all shown|Untick all shown)$/ },
      { title: "Make the changes", text: "Insights makes the ticked changes in Canvas as you, one at a time, and shows how each went. Every change can be undone afterwards from Earlier compares.", target: /^Make \d+ change/ },
      { title: "Tell teachers", text: "Preview the messages shows one message to each teacher with a new course: a link to it, and where its content came from. Send them when they look right.", target: "Preview the messages" },
    ] }]);
  }
})();
