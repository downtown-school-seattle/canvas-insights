// Settings: day-to-day school settings, changed without a redeploy.
// Builds the DOM with textContent only.
(function () {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const view = $("view");
  const nav = $("views");
  const csrf = (document.querySelector('meta[name="csrf-token"]') || {}).content || "";
  let data = null;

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
  const plural = (n, one, many) => n + " " + (n === 1 ? one : many || one + "s");
  function status(kind, text) { return el("p", { class: "status" + (kind ? " " + kind : ""), role: "status", text }); }
  function when(iso) { return new Date(iso).toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }); }
  const copy = (v) => JSON.parse(JSON.stringify(v));
  let seq = 0;
  const fid = (name) => "f-" + name + "-" + (++seq);

  const I = window.Insights;
  async function api(path, body, more) {
    const opts = { credentials: "same-origin", headers: {}, keepalive: !!(more && more.keepalive) };
    if (body !== undefined) {
      opts.method = "POST";
      opts.headers["Content-Type"] = "application/json";
      opts.headers["X-CSRF-Token"] = csrf;
      opts.body = JSON.stringify(body);
    }
    let resp, out = {};
    try { resp = await fetch(path, opts); } catch (e) { throw new Error("Couldn't reach Insights. Check your connection and try again."); }
    try { out = await resp.json(); } catch (e) { /* not JSON */ }
    if (!resp.ok) throw new Error(out.message || "Something went wrong (HTTP " + resp.status + ").");
    if (opts.method === "POST" && window.Insights) window.Insights.clearCache();
    return out;
  }

  // Pick people from Canvas (by name or login). Returns an element; `list`
  // is changed in place: [{id, name}].
  function peoplePicker(list, label, onChange) {
    const id = "pp-" + Math.random().toString(36).slice(2, 9);
    const chips = el("ul", { class: "people-chips" });
    const results = el("ul", { class: "people-results", role: "listbox", "aria-label": "Matching people" });
    const note = el("p", { class: "hint", role: "status" });
    const drawChips = () => {
      chips.replaceChildren(...list.map((p, i) => el("li", {}, [p.name || "Canvas user " + p.id,
        el("button", { class: "chip-x", type: "button", "aria-label": "Remove " + (p.name || p.id), text: "×", on: { click: () => { list.splice(i, 1); drawChips(); if (onChange) onChange(); } } })])));
      if (!list.length) chips.append(el("li", { class: "muted none", text: "No one yet" }));
    };
    let timer = null, seq = 0;
    const input = el("input", { type: "search", id, autocomplete: "off", placeholder: "Type a name", on: { input: () => {
      clearTimeout(timer);
      const q = input.value.trim();
      if (q.length < 2) { results.replaceChildren(); note.textContent = ""; return; }
      timer = setTimeout(async () => {
        const mine = ++seq;
        try {
          const out = await api("/api/people?q=" + encodeURIComponent(q));
          if (mine !== seq) return;
          const rows = out.people.filter((p) => !list.some((x) => x.id === p.id));
          results.replaceChildren(...rows.map((p) => el("li", {}, el("button", { type: "button", class: "person-opt", on: { click: () => {
            list.push({ id: p.id, name: p.name }); drawChips(); results.replaceChildren(); input.value = ""; note.textContent = p.name + " added.";
            if (onChange) onChange(); input.focus();
          } } }, [el("span", { text: p.name }), p.detail ? el("span", { class: "muted", text: " " + p.detail }) : null]))));
          note.textContent = rows.length ? "" : "No one found. People who aren't Canvas admins appear here once they've opened Insights from Canvas.";
        } catch (e) { note.textContent = e.message; }
      }, 250);
    } } });
    drawChips();
    return el("div", { class: "field people-field" }, [chips, el("label", { for: id, text: label }), input, results, note]);
  }

  // --- Small editors --------------------------------------------------------------

  function numberField(f, draft, name, unit, hint) {
    const id = fid(name);
    return el("div", { class: "field num-field" }, [
      el("label", { for: id, text: f.label }),
      hint ? el("p", { class: "hint", text: hint }) : null,
      el("span", { class: "with-unit" }, [
        el("input", { type: "number", id, value: String(draft[name]), step: "any", on: { input: (e) => { draft[name] = e.target.value; } } }),
        unit ? el("span", { class: "muted", text: unit }) : null,
      ]),
      f.changed ? el("p", { class: "hint", text: "Changed here. The settings file says " + f.default + (unit ? " " + unit : "") + "." }) : null,
    ]);
  }

  function textRows(label, hint, list, placeholder) {
    const box = el("div", { class: "list-rows" });
    const draw = () => {
      box.replaceChildren(...list.map((v, i) => el("div", { class: "simple-row" }, [
        el("input", { type: "text", value: v, "aria-label": label + " " + (i + 1), placeholder, maxlength: "200", on: { input: (e) => { list[i] = e.target.value; } } }),
        el("button", { class: "control quiet", type: "button", text: "Remove", on: { click: () => { list.splice(i, 1); draw(); } } }),
      ])));
    };
    draw();
    return el("fieldset", { class: "field" }, [el("legend", { text: label }), hint ? el("p", { class: "hint", text: hint }) : null, box,
      el("p", {}, el("button", { class: "control", type: "button", text: "Add", on: { click: () => { list.push(""); draw(); box.querySelector(".simple-row:last-child input").focus(); } } }))]);
  }

  // --- Areas -------------------------------------------------------------------------

  function requestsArea(area) {
    const f = area.fields;
    const draft = {
      test_minutes: f.test_minutes.value, min_gap_minutes: f.min_gap_minutes.value,
      booking_notice_hours: f.booking_notice_hours.value, absence_lookahead_days: f.absence_lookahead_days.value,
      requests_keep_days: f.requests_keep_days.value,
      test_time_note: f.test_time_note ? f.test_time_note.value : "",
      absence_reasons: copy(f.absence_reasons.value), test_start_times: copy(f.test_start_times.value),
    };
    // One row per accommodation: its note and its sittings travel with it, so renaming keeps them.
    const accs = f.accommodations.value.map((name) => ({
      name, note: f.accommodation_notes.value[name] || "", blocks: (f.test_blocks.value[name] || []).join(", "),
    }));
    const accBox = el("div", { class: "list-rows" });
    const drawAccs = () => {
      accBox.replaceChildren(el("div", { class: "acc-row head", "aria-hidden": "true" }, [
        el("span", { text: "Accommodation" }), el("span", { text: "Shown to students when they choose it" }), el("span", { text: "Sittings (minutes)" }), el("span")]),
      ...accs.map((a, i) => el("div", { class: "acc-row" }, [
        el("input", { type: "text", value: a.name, "aria-label": "Accommodation", maxlength: "200", on: { input: (e) => { a.name = e.target.value; }, change: () => drawTags() } }),
        el("input", { type: "text", value: a.note, "aria-label": "Note shown to students", placeholder: "Optional", maxlength: "600", on: { input: (e) => { a.note = e.target.value; } } }),
        el("input", { type: "text", value: a.blocks, "aria-label": "Sittings in minutes", placeholder: "Standard", on: { input: (e) => { a.blocks = e.target.value; } } }),
        el("button", { class: "control quiet", type: "button", text: "Remove", on: { click: () => {
          // A tag that counted as it becomes its own accommodation instead.
          chosen.forEach((t) => { if (t.as === a) t.as = "new"; });
          accs.splice(i, 1); drawAccs(); drawTags();
        } } }),
      ])));
    };
    drawAccs();

    // Differentiation tags that count as accommodations. Each chosen tag points
    // at an accommodation row (so renaming the row keeps it), or "new": a new
    // accommodation named after the tag.
    const catalog = area.tag_catalog || { tags: [] };
    const chosen = new Map((f.accommodation_tags.value || []).map((t) => [t.key, { key: t.key, label: t.label, as: accs.find((a) => a.name === t.as) || "new" }]));
    const known = new Map(catalog.tags.map((t) => [t.key, t]));
    const tagRows = [...catalog.tags, ...[...chosen.values()].filter((t) => !known.has(t.key)).map((t) => ({ key: t.key, label: t.label, gone: true }))];
    const tagBox = el("div", { class: "tag-pick" });
    const tagCount = el("p", { class: "muted small", role: "status" });
    let tagQ = "";
    const bestMatch = (label) => {
      const l = label.toLowerCase();
      return accs.find((a) => a.name.trim() && (l.includes(a.name.trim().toLowerCase()) || a.name.trim().toLowerCase().includes(l.split(": ").pop()))) || "new";
    };
    const drawTags = () => {
      tagCount.textContent = chosen.size ? chosen.size + " of " + plural(tagRows.length, "tag") + " offered to students." : "No tags chosen: students choose from the whole list above.";
      const rows = tagRows.filter((t) => !tagQ || t.label.toLowerCase().includes(tagQ.toLowerCase()))
        .sort((a, b) => (chosen.has(b.key) - chosen.has(a.key)) || a.label.localeCompare(b.label));
      tagBox.replaceChildren(...(rows.length ? rows.map((t) => {
        const pick = chosen.get(t.key);
        const box = el("input", { type: "checkbox", checked: !!pick, "aria-label": "Offer " + t.label, on: { change: (e) => {
          if (e.target.checked) chosen.set(t.key, { key: t.key, label: t.label, as: bestMatch(t.label) }); else chosen.delete(t.key);
          drawTags();
        } } });
        const sel = el("select", { "aria-label": "Counts as", disabled: !pick, on: { change: (e) => { const p = chosen.get(t.key); p.as = e.target.value === "new" ? "new" : accs[Number(e.target.value)]; } } },
          [...accs.filter((a) => a.name.trim()).map((a) => el("option", { value: String(accs.indexOf(a)), text: a.name.trim(), selected: pick && pick.as === a })),
            el("option", { value: "new", text: "New: “" + t.label + "”", selected: pick && pick.as === "new" })]);
        return el("div", { class: "tag-row" + (pick ? " on" : "") }, [
          el("label", { class: "check" }, [box, " " + t.label]),
          el("span", { class: "muted small", text: t.gone ? "Not found in Canvas at the last read" : plural(t.students, "student") + " · " + plural(t.courses, "course") }),
          pick ? el("span", { class: "tag-as" }, [el("span", { class: "muted small", text: "counts as" }), sel]) : el("span")]);
      }) : [el("p", { class: "empty", text: tagRows.length ? "No tags match." : "" })]));
    };
    drawTags();
    const tagSection = section("Accommodations from differentiation tags",
      "Choose the differentiation tags that mean a test accommodation, and which accommodation each counts as. A student then sees only the accommodations their tags give them (from any of their courses), already ticked. Choose none to keep the whole list. Tags you leave out never appear.", [
        catalog.read_at ? el("p", { class: "hint", text: "Tags as Canvas had them when " + (catalog.read_by || "someone") + " last opened Student support, " + new Date(catalog.read_at * 1000).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) + ". Canvas hides tags from students, so that's when Insights reads them: open Student support to read them again." })
          : el("p", {}, ["Insights hasn't read differentiation tags yet. They're read whenever someone opens ", el("a", { href: "/support", text: "Student support" }), "; open it, then come back here."]),
        catalog.tags.length || chosen.size ? el("div", { class: "filters" }, [el("input", { type: "search", placeholder: "Find a tag", "aria-label": "Find a tag", on: { input: (e) => { tagQ = e.target.value; drawTags(); } } }), tagCount]) : null,
        tagBox]);
    const timesBox = el("div", { class: "list-rows" });
    const drawTimes = () => {
      timesBox.replaceChildren(...draft.test_start_times.map((row, i) => el("div", { class: "time-row" }, [
        el("input", { type: "time", value: row.time, "aria-label": "Start time", on: { input: (e) => { row.time = e.target.value; } } }),
        el("input", { type: "text", value: row.label, "aria-label": "How it's shown", placeholder: "e.g. 8:25 AM (blocks 1 / 4)", maxlength: "80", on: { input: (e) => { row.label = e.target.value; } } }),
        el("button", { class: "control quiet", type: "button", text: "Remove", on: { click: () => { draft.test_start_times.splice(i, 1); drawTimes(); } } }),
      ])));
    };
    drawTimes();

    const collect = () => {
      const notes = {}, blocks = {};
      for (const a of accs) {
        const name = a.name.trim();
        if (!name) continue;
        if (a.note.trim()) notes[name] = a.note.trim();
        const mins = a.blocks.split(/[,\s]+/).filter(Boolean).map(Number);
        if (mins.length) blocks[name] = mins;
      }
      const names = accs.map((a) => a.name.trim()).filter(Boolean);
      const tagMap = [...chosen.values()].map((t) => {
        const as = t.as === "new" ? t.label : t.as.name.trim();
        if (t.as === "new" && !names.includes(as)) names.push(as);
        return { key: t.key, label: t.label, as };
      });
      return Object.assign({}, draft, {
        accommodations: names, accommodation_tags: tagMap,
        accommodation_notes: notes, test_blocks: blocks,
        absence_reasons: draft.absence_reasons.map((s) => s.trim()).filter(Boolean),
      });
    };

    return [
      section("Test accommodations", "What students can ask for on an in-class summative. Leave sittings empty for the standard length; one number is one longer sitting, two numbers (like 70, 70) are two sittings on the same day.", [
        accBox,
        el("p", {}, el("button", { class: "control", type: "button", text: "Add an accommodation", on: { click: () => { accs.push({ name: "", note: "", blocks: "" }); drawAccs(); drawTags(); } } })),
      ]),
      tagSection,
      section("Test times", "", [
        el("fieldset", { class: "field" }, [el("legend", { text: "Start times" }), el("p", { class: "hint", text: "When students can start an accommodated test, and how each is shown." }), timesBox,
          el("p", {}, el("button", { class: "control", type: "button", text: "Add a time", on: { click: () => { draft.test_start_times.push({ time: "", label: "" }); drawTimes(); } } }))]),
        el("div", { class: "num-grid" }, [
          numberField(f.test_minutes, draft, "test_minutes", "minutes", "Without extended time."),
          numberField(f.min_gap_minutes, draft, "min_gap_minutes", "minutes"),
          numberField(f.booking_notice_hours, draft, "booking_notice_hours", "hours"),
        ]),
        (() => { const id = fid("ttn"); return el("div", { class: "field" }, [el("label", { for: id, text: "Note under the start times" }),
          el("p", { class: "hint", text: "Optional. Shown to students when they book, e.g. “There's no testing during lunch.”" }),
          el("input", { type: "text", id, value: draft.test_time_note, maxlength: "300", on: { input: (e) => { draft.test_time_note = e.target.value; } } })]); })(),
      ]),
      section("Planned absences", "", [
        textRows("Reasons", "What students choose from when they plan an absence.", draft.absence_reasons, "Reason"),
        el("div", { class: "num-grid" }, [numberField(f.absence_lookahead_days, draft, "absence_lookahead_days", "days", "Work due this soon after a student returns is listed too.")]),
      ]),
      section("Records", "", [
        el("div", { class: "num-grid" }, [numberField(f.requests_keep_days, draft, "requests_keep_days", "days",
          "Absences and test bookings are deleted this long after they're over. 0 keeps them.")]),
      ]),
      saveBar(area, collect),
    ];
  }

  function supportArea(area) {
    const f = area.fields;
    const draft = {};
    for (const k of Object.keys(f)) draft[k] = f[k].value;
    const tryBox = el("input", { type: "text", id: "tryTitle", placeholder: "Type an assignment title, e.g. (S) Unit 2 test" });
    const tryOut = el("p", { class: "hint", role: "status" });
    const check = () => {
      const title = tryBox.value;
      if (!title) { tryOut.textContent = ""; return; }
      try {
        const s = draft.summative_pattern && new RegExp(draft.summative_pattern, "i").test(title);
        const fm = draft.formative_pattern && new RegExp(draft.formative_pattern, "i").test(title);
        tryOut.textContent = s ? "Counts as summative." : fm ? "Counts as formative." : "Neither (its assignment group's name is checked next).";
      } catch (e) { tryOut.textContent = "One of the patterns isn't valid."; }
    };
    tryBox.addEventListener("input", check);
    const pattern = (name, hint) => {
      const id = fid(name);
      return el("div", { class: "field" }, [el("label", { for: id, text: f[name].label }), el("p", { class: "hint", text: hint }),
        el("input", { type: "text", id, value: draft[name], class: "mono", on: { input: (e) => { draft[name] = e.target.value; check(); } } })]);
    };
    return [
      section("Flags in Student support and course views", "A student is flagged when any of these is true. Lower numbers flag more students.", [
        el("div", { class: "num-grid" }, [
          numberField(f.low_grade_threshold, draft, "low_grade_threshold", "%", "Current grade below this."),
          numberField(f.low_summative_threshold, draft, "low_summative_threshold", "%", "Summative average below this."),
          numberField(f.missing_flag_threshold, draft, "missing_flag_threshold", "assignments", "Missing this many in the recent window."),
          numberField(f.late_threshold, draft, "late_threshold", "assignments", "Late this many in the recent window."),
          numberField(f.recent_window_days, draft, "recent_window_days", "days", "What counts as recent."),
          numberField(f.decline_points, draft, "decline_points", "points", "Recent scores this far below earlier ones."),
          numberField(f.decline_window, draft, "decline_window", "scores", "How many scores count as recent."),
        ]),
      ]),
      section("Differentiation tags", "Student support shows a tag as missing when a student has it in some of their courses but not others. These say which courses count.", [
        el("div", { class: "field" }, [el("label", { class: "check", for: "tagsActive" }, [
          el("input", { type: "checkbox", id: "tagsActive", checked: draft.diff_tags_active_only, on: { change: (e) => { draft.diff_tags_active_only = e.target.checked; } } }),
          " Tags are only needed in active courses"]),
          el("p", { class: "hint", text: "Leaves out courses whose own dates in Canvas say they've ended or haven't started, like a fall semester course in a year-long term once it's over. New tags made from Student support go only to courses that need them." })]),
        (() => { const id = fid("skip"); return el("div", { class: "field" }, [el("label", { for: id, text: f.diff_tags_skip_pattern.label }),
          el("p", { class: "hint", text: "Optional. A pattern tried on the course name and code, e.g. Advisory|Study hall. Empty: every course counts." }),
          el("input", { type: "text", id, value: draft.diff_tags_skip_pattern, class: "mono", on: { input: (e) => { draft.diff_tags_skip_pattern = e.target.value; } } })]); })(),
      ]),
      el("details", { class: "sheet pad advanced" }, [
        el("summary", { class: "sheet-h", text: "Advanced: how Insights reads assignment titles" }),
        el("p", { class: "muted", text: "Patterns are regular expressions, matched without regard to capitals. The title is checked first, then its assignment group's name." }),
        pattern("summative_pattern", "Default: \\(S\\)|summative"),
        pattern("formative_pattern", "Default: \\(F\\)|formative"),
        el("div", { class: "field" }, [el("label", { for: "tryTitle", text: "Try a title" }), tryBox, tryOut]),
        pattern("section_label_pattern", "Optional. One part in brackets becomes the block label, e.g. (Block ?\\d+). Empty uses section names as they are."),
      ]),
      saveBar(area, () => draft),
    ];
  }

  function curriculumArea(area) {
    const f = area.fields;
    const rows = copy(f.departments.value);
    const codes = area.course_codes || [];
    const box = el("div", { class: "list-rows" });
    const unmatched = el("p", { class: "hint", role: "status" });
    const matches = (pattern) => { try { const rx = new RegExp(pattern, "i"); return codes.filter((c) => rx.test(c)); } catch (e) { return null; } };
    const refresh = () => {
      const taken = new Set();
      box.querySelectorAll(".dept-row:not(.head)").forEach((rowEl, i) => {
        const m = matches(rows[i].pattern);
        const out = rowEl.querySelector(".matches");
        if (m === null) { out.textContent = "Not a valid pattern"; out.className = "matches bad"; return; }
        const mine = m.filter((c) => !taken.has(c));
        mine.forEach((c) => taken.add(c));
        out.textContent = mine.length ? mine.join(", ") : codes.length ? "No courses match" : "";
        out.className = "matches";
      });
      const left = codes.filter((c) => !taken.has(c));
      unmatched.textContent = codes.length ? (left.length ? "Not matched (shown under Other): " + left.join(", ") : "Every course matches a department.") : "Course codes appear here once Scope & sequence has read courses from Canvas.";
    };
    const draw = () => {
      box.replaceChildren(el("div", { class: "dept-row head", "aria-hidden": "true" }, [el("span", { text: "Department" }), el("span", { text: "Course codes that match" }), el("span", { text: "Courses" }), el("span")]),
        ...rows.map((r, i) => el("div", { class: "dept-row" }, [
          el("input", { type: "text", value: r.name, "aria-label": "Department", maxlength: "80", on: { input: (e) => { r.name = e.target.value; } } }),
          el("input", { type: "text", class: "mono", value: r.pattern, "aria-label": "Course code pattern", placeholder: "e.g. ^E\\d", on: { input: (e) => { r.pattern = e.target.value; refresh(); } } }),
          el("span", { class: "matches" }),
          el("button", { class: "control quiet", type: "button", text: "Remove", on: { click: () => { rows.splice(i, 1); draw(); } } }),
        ])));
      refresh();
    };
    draw();
    return [
      section("Departments from course codes", "Each course goes to the first department whose pattern matches its Canvas course code. Patterns are regular expressions: ^E\\d means “starts with E and a digit”. Curriculum leads can still move a single course under Scope & sequence → Shared lists.", [
        box, unmatched,
        el("p", {}, el("button", { class: "control", type: "button", text: "Add a department", on: { click: () => { rows.push({ name: "", pattern: "" }); draw(); } } })),
      ]),
      el("p", { class: "fine" }, ["Skills, themes and other shared lists are kept on Scope & sequence: ", el("a", { href: "/curriculum#lists", text: "Shared lists" }), "."]),
      saveBar(area, () => ({ departments: rows.filter((r) => r.name.trim() || r.pattern.trim()) })),
    ];
  }

  function plannerArea(area) {
    const seeAll = { advisors_see_all: area.fields.advisors_see_all ? area.fields.advisors_see_all.value : true };
    return [
      section("4-year planner", "Graduation requirements, the course list, and the hours for service learning and PE are set on the planner itself, by the people below.", [
        el("p", {}, el("a", { class: "control", href: "/planner#setup", text: "Open planner setup" })),
      ]),
      peopleBlock("advisors", "Advisors", "Advisors approve plans and write notes. Add someone here first, then give them their advisees below. Students see only their own plan.", area.advisors || []),
      adviseesBlock(),
      section("What advisors see", "", [
        el("label", { class: "check" }, [el("input", { type: "checkbox", checked: seeAll.advisors_see_all, on: { change: (e) => { seeAll.advisors_see_all = e.target.checked; } } }),
          " Advisors can open every student's plan, not only their advisees'"]),
        el("p", { class: "hint", text: "Either way, advisors' student list starts with their own advisees, and a student's plan goes to their own advisor." }),
        saveBar(area, () => seeAll),
      ]),
    ];
  }

  // Who advises whom: a table to change one at a time or several at once,
  // and a paste box for a list exported from the school's information system.
  function adviseesBlock() {
    const box = el("section", { class: "sheet pad", id: "advisees" }, [el("h2", { class: "sheet-h", text: "Advisees" }), status("", "Loading students…")]);
    let d = null;
    const f = { q: "", adv: "", cls: "" };
    const picked = new Set();
    const msg = el("p", { class: "status", role: "status" });
    const load = async () => {
      try { d = await api("/api/planner/advisees"); draw(); } catch (e) { box.replaceChildren(el("h2", { class: "sheet-h", text: "Advisees" }), status("error", e.message)); }
    };
    const save = async (body, said) => {
      msg.textContent = "Saving…"; msg.className = "status";
      try { d = await api("/api/planner/advisees", body); picked.clear(); draw(); msg.textContent = said; msg.className = "status ok"; }
      catch (e) { msg.textContent = e.message; msg.className = "status error"; }
    };
    const advName = (id) => ((d.advisors.find((a) => a.id === id) || {}).name || "");
    function draw() {
      if (!d.advisors.length) {
        box.replaceChildren(el("h2", { class: "sheet-h", text: "Advisees" }), el("p", { class: "muted", text: "Add advisors above and save, then come back here to give each one their advisees." }));
        return;
      }
      const counts = {};
      d.students.forEach((s) => { (s.advisor_ids.length ? s.advisor_ids : [0]).forEach((a) => { counts[a] = (counts[a] || 0) + 1; }); });
      const years = [...new Set(d.students.map((s) => s.class_of).filter(Boolean))].sort();
      const q = el("input", { type: "search", placeholder: "Find a student", "aria-label": "Find a student", value: f.q, on: { input: (e) => { f.q = e.target.value; rows(); } } });
      const advSel = el("select", { "aria-label": "Advisor", "data-filter": "", on: { change: (e) => { f.adv = e.target.value; rows(); } } }, [
        el("option", { value: "", text: "Every advisor" }), el("option", { value: "none", text: "No advisor yet (" + (counts[0] || 0) + ")" }),
        ...d.advisors.map((a) => el("option", { value: String(a.id), text: a.name + " (" + (counts[a.id] || 0) + ")" }))]);
      advSel.value = f.adv;
      const clsSel = el("select", { "aria-label": "Class year", "data-filter": "", on: { change: (e) => { f.cls = e.target.value; rows(); } } }, [el("option", { value: "", text: "Every class" }), ...years.map((y) => el("option", { value: String(y), text: "Class of " + y }))]);
      clsSel.value = f.cls;
      const tbody = el("tbody");
      const bulkSel = el("select", { "aria-label": "Advisor for the selected students" }, [el("option", { value: "", text: "Choose an advisor" }), ...d.advisors.map((a) => el("option", { value: String(a.id), text: a.name }))]);
      const each = (fn) => { const o = {}; picked.forEach((id) => { o[id] = fn(id); }); return o; };
      const bulk = el("div", { class: "row wrap bulk-advisees" }, [el("span", { class: "picked" }), bulkSel,
        el("button", { type: "button", class: "control primary", text: "Add", on: { click: () => {
          if (!bulkSel.value || !picked.size) return;
          save({ add: each(() => Number(bulkSel.value)) }, advName(Number(bulkSel.value)) + " now advises " + plural(picked.size, "more student") + ".");
        } } }),
        el("button", { type: "button", class: "control", text: "Remove", on: { click: () => {
          if (!bulkSel.value || !picked.size) return;
          save({ remove: each(() => Number(bulkSel.value)) }, advName(Number(bulkSel.value)) + " removed from " + plural(picked.size, "student") + ".");
        } } }),
        el("button", { type: "button", class: "control quiet", text: "Clear all advisors", on: { click: () => {
          if (!picked.size) return;
          save({ set: each(() => null) }, plural(picked.size, "student") + " now have no advisor.");
        } } })]);
      const shown = () => d.students.filter((s) => (!f.q || s.name.toLowerCase().includes(f.q.toLowerCase())) &&
        (!f.cls || String(s.class_of) === f.cls) && (!f.adv || (f.adv === "none" ? !s.advisor_ids.length : s.advisor_ids.includes(Number(f.adv)))));
      function rows() {
        const list = shown();
        const ids = new Set(list.map((s) => s.id));
        [...picked].forEach((id) => { if (!ids.has(id)) picked.delete(id); });
        const all = el("input", { type: "checkbox", "aria-label": "Select every student shown", checked: list.length && list.every((s) => picked.has(s.id)) });
        all.addEventListener("change", () => { list.forEach((s) => all.checked ? picked.add(s.id) : picked.delete(s.id)); rows(); });
        head.replaceChildren(el("tr", {}, [el("th", { class: "pick-cell" }, all), el("th", { text: "Student" }), el("th", { text: "Class" }), el("th", { text: "Advisors" })]));
        tbody.replaceChildren(...list.map((s) => {
          const box2 = el("input", { type: "checkbox", "aria-label": "Select " + s.name, checked: picked.has(s.id), on: { change: (e) => { e.target.checked ? picked.add(s.id) : picked.delete(s.id); bulkState(); } } });
          const others = d.advisors.filter((a) => !s.advisor_ids.includes(a.id));
          const sel = others.length ? el("select", { class: "add-adv", "aria-label": "Add an advisor for " + s.name, on: { change: (e) => {
            if (e.target.value) save({ add: { [s.id]: Number(e.target.value) } }, advName(Number(e.target.value)) + " now advises " + s.name + ".");
          } } }, [el("option", { value: "", text: s.advisor_ids.length ? "+ Add" : "Choose an advisor" }), ...others.map((a) => el("option", { value: String(a.id), text: a.name }))]) : null;
          const nm = (id) => advName(id) || (s.advisor_names || {})[id] || "Someone";
          const chips = s.advisor_ids.map((id) => el("span", { class: "adv-chip" }, [nm(id),
            el("button", { type: "button", class: "chip-x", "aria-label": "Remove " + nm(id) + " as " + s.name + "'s advisor", text: "×",
              on: { click: () => save({ remove: { [s.id]: id } }, nm(id) + " no longer advises " + s.name + ".") } })]));
          return el("tr", {}, [el("td", { class: "pick-cell" }, box2), el("th", { scope: "row", text: s.name }), el("td", { text: s.class_of || "" }),
            el("td", {}, el("div", { class: "adv-cell" }, [...chips, sel].filter(Boolean)))]);
        }));
        if (!list.length) tbody.append(el("tr", {}, el("td", { colspan: "4", class: "empty", text: d.students.length ? "No students match." : "No current students yet. An admin reads every student from Canvas on the 4-year planner's Students tab." })));
        bulkState();
      }
      function bulkState() { bulk.querySelector(".picked").textContent = picked.size ? plural(picked.size, "student") + " selected:" : "Tick students to assign several at once."; }
      const head = el("thead");
      const paste = el("textarea", { rows: "6", placeholder: "One student per line: the student, then their advisor or advisors. Names or school emails, separated by a comma or tab.\nmaya.okafor@school.org, Riley Advisor\nLindqvist, Theo, Riley Advisor, Sam Rivera" });
      const pmsg = el("div", { "aria-live": "polite" });
      const run = async (apply) => {
        pmsg.replaceChildren(status("", apply ? "Saving…" : "Checking…"));
        try {
          const out = await api("/api/planner/advisees/import", { text: paste.value, apply });
          if (apply) await load();
          pmsg.replaceChildren(...[
            status(out.matched.length ? "ok" : "error", (apply ? "Saved " : "Ready to save ") + plural(out.matched.length, "student") + "." + (out.problems.length ? " " + plural(out.problems.length, "line") + " didn't match:" : "")),
            out.problems.length ? el("ul", { class: "plain small problems" }, out.problems.slice(0, 30).map((p) => el("li", { text: "Line " + p.line + ": " + p.why + " · " + p.text }))) : null,
            !apply && out.matched.length ? el("button", { type: "button", class: "control primary", text: "Save " + plural(out.matched.length, "student"), on: { click: () => run(true) } }) : null,
          ].filter(Boolean));
        } catch (e) { pmsg.replaceChildren(status("error", e.message)); }
      };
      box.replaceChildren(el("h2", { class: "sheet-h", text: "Advisees" }),
        el("p", { class: "muted", text: (d.students.length - (counts[0] || 0)) + " of " + plural(d.students.length, "current student") + " have an advisor." + (counts[0] ? " " + counts[0] + " don't yet." : "") }),
        el("div", { class: "tools advisee-tools" }, [el("div", { class: "search" }, q), advSel, clsSel]),
        bulk,
        el("div", { class: "table-wrap advisee-table" }, el("table", { "data-sort": "settings-advisees" }, [head, tbody])), msg,
        el("details", { class: "paste-box" }, [el("summary", { text: "Paste a list from your student information system or a spreadsheet" }),
          el("p", { class: "hint", text: "Export advisees with the student's name or email and the advisor's name, copy the rows, and paste them here. A student with two advisors can be on two lines or have both in one line. Each student pasted gets exactly the advisors named. Advisors must be on the list above. You'll see what matched before anything is saved." }),
          paste, el("div", { class: "form-foot" }, [
            el("button", { type: "button", class: "control", text: "Check the list", on: { click: () => run(false) } }),
            data.blackbaud ? el("button", { type: "button", class: "control", text: "Read advisories from Blackbaud", on: { click: async (ev) => {
              const btn = ev.target, label = btn.textContent;
              btn.disabled = true; btn.textContent = "Reading Blackbaud…";
              const done = () => { btn.disabled = false; btn.textContent = label; };
              try {
                const out = await api("/api/blackbaud/advisees");
                paste.value = out.text;
                pmsg.replaceChildren(status("", "Read " + plural(out.students, "student") + " in " + plural(out.groups, "advisory", "advisories") + " (" + out.year + ") from Blackbaud. Checking…"));
                await run(false);
              } catch (e) { pmsg.replaceChildren(status("error", e.message)); }
              done();
            } } }) : null]), pmsg]));
      rows();
    }
    load();
    return box;
  }

  // Former students: graduated or left. Download what Insights keeps, then
  // delete it for good.
  function formerBlock() {
    const box = el("section", { class: "sheet pad", id: "former" }, [el("h2", { class: "sheet-h", text: "Former students" }), status("", "Loading…")]);
    const picked = new Set();
    const parts = new Set();
    let d = null;
    const msg = el("p", { class: "status", role: "status" });
    const load = async () => {
      try { d = await api("/api/cleanup/former"); Object.keys(d.parts).forEach((k) => { if (k !== "counseling") parts.add(k); }); draw(); }
      catch (e) { box.replaceChildren(el("h2", { class: "sheet-h", text: "Former students" }), status("error", e.message)); }
    };
    const download = async () => {
      if (!picked.size) return;
      msg.textContent = "Getting their records…"; msg.className = "status";
      try {
        const out = await api("/api/cleanup/former/export", { ids: [...picked], parts: [...parts] });
        const url = URL.createObjectURL(new Blob([JSON.stringify(out, null, 2)], { type: "application/json" }));
        const a = el("a", { href: url, download: "former-students-" + new Date().toISOString().slice(0, 10) + ".json" });
        document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(url), 2000);
        msg.textContent = "Downloaded " + plural(picked.size, "student") + "'s records."; msg.className = "status ok";
      } catch (e) { msg.textContent = e.message; msg.className = "status error"; }
    };
    const remove = async () => {
      if (!picked.size || !parts.size) return;
      const what = [...parts].map((k) => d.parts[k].split(" (")[0].toLowerCase()).join(", ");
      if (!window.confirm("Delete " + what + " for " + plural(picked.size, "student") + " for good? This can't be undone. Download their records first if the school needs to keep them.")) return;
      msg.textContent = "Deleting…"; msg.className = "status";
      try {
        const out = await api("/api/cleanup/former/delete", { ids: [...picked], parts: [...parts], confirm: true });
        const n = picked.size; picked.clear(); d = out; draw();
        msg.textContent = "Deleted " + plural(out.deleted, "record") + " for " + plural(n, "student") + "."; msg.className = "status ok";
      } catch (e) { msg.textContent = e.message; msg.className = "status error"; }
    };
    // Someone still listed as current: a course that never ends, or one student.
    const stillBox = el("details", { class: "still-current" }, [el("summary", { text: "Someone who's left still shows as current?" })]);
    let stillOpen = false;
    stillBox.addEventListener("toggle", () => { stillOpen = stillBox.open; if (stillBox.open) drawStill(); });
    async function drawStill() {
      const body = el("div", { class: "still-body" }, status("", "Looking at courses…"));
      stillBox.replaceChildren(stillBox.firstChild, body);
      let L;
      try { L = await api("/api/cleanup/lingering"); } catch (e) { body.replaceChildren(status("error", e.message)); return; }
      const saveIgnored = async (ids, said) => {
        try {
          await api("/api/settings/planner", { values: { not_current_courses: ids } });
          msg.textContent = said; msg.className = "status ok"; await load(); stillBox.open = true;
        } catch (e) { msg.textContent = e.message; msg.className = "status error"; }
      };
      const ignoredIds = L.ignored.map((c) => c.id);
      const courseLine = (c) => (c.code ? c.code + " " : "") + c.name + (c.term ? " (" + c.term + ")" : "");
      const parts1 = [el("h3", { class: "sub-h", text: "A course students stay in" }),
        el("p", { class: "hint", text: "Students are current while they're in any active course. If they stay enrolled in one that never ends (Health, an advisory) after they've left, it keeps them current. Courses that are the only one for some students:" })];
      parts1.push(L.courses.length ? el("ul", { class: "plain still-list" }, L.courses.map((c) => el("li", {}, [
        el("div", { class: "todo-main" }, [el("strong", { text: courseLine(c) }),
          el("span", { class: "muted small", text: plural(c.only, "student") + " in only this course" + (c.names.length ? ": " + c.names.join(", ") + (c.only > c.names.length ? "…" : "") : "") + " · " + c.students + " in it in all" })]),
        el("button", { type: "button", class: "control", text: "Doesn't count", on: { click: () => saveIgnored([...ignoredIds, c.id], courseLine(c) + " no longer makes anyone current.") } })]))) : el("p", { class: "muted", text: "No course is the only one keeping anyone current." }));
      if (L.ignored.length) parts1.push(el("p", { class: "muted small", text: "Not counted:" }), el("ul", { class: "plain still-list" }, L.ignored.map((c) => el("li", {}, [
        el("span", { class: "todo-main", text: courseLine(c) }),
        el("button", { type: "button", class: "control quiet", text: "Count it again", on: { click: () => saveIgnored(ignoredIds.filter((i) => i !== c.id), courseLine(c) + " counts again.") } })]))));
      const q = el("input", { type: "search", placeholder: "Find a current student", "aria-label": "Find a current student" });
      const hits = el("ul", { class: "plain still-list" });
      const day = el("input", { type: "date", value: new Date().toLocaleDateString("en-CA"), "aria-label": "Left on" });
      let t = null;
      q.addEventListener("input", () => { clearTimeout(t); t = setTimeout(async () => {
        if (q.value.trim().length < 2) return hits.replaceChildren();
        try {
          const r = await api("/api/cleanup/current?q=" + encodeURIComponent(q.value.trim()));
          hits.replaceChildren(...(r.students.length ? r.students.map((s) => el("li", {}, [el("span", { class: "todo-main" }, [el("strong", { text: s.name }), el("span", { class: "muted small", text: " " + (s.email || "") })]),
            el("button", { type: "button", class: "control", text: "Mark as left", on: { click: async () => {
              try { d = await api("/api/cleanup/left", { id: s.id, on: day.value }); msg.textContent = s.name + " is now listed as a former student."; msg.className = "status ok"; draw(); }
              catch (e) { msg.textContent = e.message; msg.className = "status error"; }
            } } })])) : [el("li", { class: "muted", text: "No current student by that name." })]));
        } catch (e) { hits.replaceChildren(el("li", { class: "error", text: e.message })); }
      }, 250); });
      body.replaceChildren(...parts1, el("h3", { class: "sub-h", text: "One student" }),
        el("p", { class: "hint", text: "Mark someone as left when Canvas still has them in a course. Insights treats them as a former student from that date; Canvas isn't changed, so remove them from the course there too." }),
        el("div", { class: "row wrap" }, [q, el("label", { class: "wr-due" }, ["Left on ", day])]), hits);
    }

    function draw() {
      const head = [el("h2", { class: "sheet-h", text: "Former students" }),
        el("p", { class: "hint", text: "Students who've graduated or aren't in any active course, from the 4-year planner's last read of Canvas" + (d.read_at ? " (" + new Date(d.read_at).toLocaleDateString() + ")" : "") + ". Read every student from Canvas on the 4-year planner first if it's been a while. Between terms, when nobody is in a course, only graduates are listed." })];
      head.push(stillBox);
      if (stillOpen && !stillBox.open) stillBox.open = true;
      if (!d.students.length) { box.replaceChildren(...head, el("p", { class: "empty", text: "No former students with records in Insights." }), msg); return; }
      const years = [...new Set(d.students.map((s) => s.class_of).filter(Boolean))].sort();
      const all = el("input", { type: "checkbox", "aria-label": "Select every former student", checked: d.students.every((s) => picked.has(s.id)),
        on: { change: (e) => { d.students.forEach((s) => e.target.checked ? picked.add(s.id) : picked.delete(s.id)); draw(); } } });
      const label = { planner: "4-year plan", requests: "requests", recovery: "recovery plans", eap: "support plans", counseling: "counseling records",
        attendance: "attendance counts", transitions: "arrival or exit checklists", changes: "schedule changes", disclosures: "AI disclosures",
        personal: "notifications and settings" };
      const rows = d.students.map((s) => el("tr", {}, [
        el("td", { class: "pick-cell" }, el("input", { type: "checkbox", checked: picked.has(s.id), "aria-label": "Select " + s.name, on: { change: (e) => { e.target.checked ? picked.add(s.id) : picked.delete(s.id); bar(); } } })),
        el("th", { scope: "row" }, [s.name, el("span", { class: "muted small block", text: s.email || "" })]),
        el("td", {}, [s.why, s.marked ? el("button", { type: "button", class: "control quiet small", text: "Undo", on: { click: async () => {
          try { d = await api("/api/cleanup/left", { id: s.id, undo: true }); picked.delete(s.id); msg.textContent = s.name + " is current again."; msg.className = "status ok"; draw(); }
          catch (e) { msg.textContent = e.message; msg.className = "status error"; }
        } } }) : null]),
        el("td", { class: "small", text: Object.entries(s.holds).filter(([, n]) => n).map(([k, n]) => (["planner", "counseling", "attendance"].includes(k)) ? label[k] : n + " " + label[k]).join(", ") || "Nothing else" }),
      ]));
      const pickYear = years.length > 1 ? el("select", { "aria-label": "Select a class", on: { change: (e) => {
        if (!e.target.value) return; d.students.filter((s) => String(s.class_of) === e.target.value).forEach((s) => picked.add(s.id)); draw();
      } } }, [el("option", { value: "", text: "Select a class…" }), ...years.map((y) => el("option", { value: String(y), text: "Class of " + y }))]) : null;
      const partBoxes = Object.entries(d.parts).map(([k, l]) => el("label", { class: "check" }, [el("input", { type: "checkbox", checked: parts.has(k),
        on: { change: (e) => { e.target.checked ? parts.add(k) : parts.delete(k); } } }), " " + l]));
      const count = el("span", { class: "picked" });
      const bar = () => { count.textContent = picked.size ? plural(picked.size, "student") + " selected" : "Tick students to download or delete their records."; };
      box.replaceChildren(...head,
        el("div", { class: "table-wrap former-table" }, el("table", {}, [
          el("thead", {}, el("tr", {}, [el("th", { class: "pick-cell" }, all), el("th", { text: "Student" }), el("th", { text: "Why" }), el("th", { text: "Insights still keeps" })])),
          el("tbody", {}, rows)])),
        el("div", { class: "row wrap bulk-advisees" }, [count, pickYear].filter(Boolean)),
        el("fieldset", { class: "field" }, [el("legend", { text: "What to delete" }), el("div", { class: "checks stacked" }, partBoxes),
          el("p", { class: "hint", text: "College counseling is left unticked so past classes stay in Results by college. Deleting the 4-year plan also deletes class attendance, arrivals and exits, schedule changes, AI disclosures, and their notifications and settings, since the student then leaves this list. Course evaluation answers are anonymous and aren't affected." })]),
        el("div", { class: "form-foot" }, [el("button", { type: "button", class: "control", text: "Download their records", on: { click: download } }),
          el("button", { type: "button", class: "control danger", text: "Delete for good", on: { click: remove } })]), msg);
      bar();
    }
    load();
    return box;
  }

  function adminsArea(area) {
    const owners = area.owners || [];
    const off = new Set(area.fields.features_off ? area.fields.features_off.value : []);
    const boxes = (area.features || []).map((f) => el("label", { class: "check" }, [
      el("input", { type: "checkbox", checked: !off.has(f.key), on: { change: (e) => { if (e.target.checked) off.delete(f.key); else off.add(f.key); } } }),
      " " + f.label]));
    const f = area.fields;
    const msgs = { student_messages: f.student_messages ? f.student_messages.value : false,
      teacher_reminders: f.teacher_reminders ? f.teacher_reminders.value : true, first_notice: f.first_notice ? f.first_notice.value : "now" };
    const radio = (v, label, hint) => el("label", { class: "check" }, [el("input", { type: "radio", name: "firstNotice", value: v, checked: msgs.first_notice === v,
      on: { change: () => { msgs.first_notice = v; } } }), " " + label, hint ? el("span", { class: "hint", text: " " + hint }) : null]);
    const messages = section("Messages and emails", "Teachers and advisors get an email when something needs them (once the notices job is set up, and once they've opened Insights), otherwise a Canvas message. Students get Canvas messages. There's also a summary email from the nightly job.", [
      el("label", { class: "check" }, [el("input", { type: "checkbox", checked: msgs.student_messages, on: { change: (e) => { msgs.student_messages = e.target.checked; } } }),
        " Send messages and calendar invites to students"]),
      el("p", { class: "hint", text: "Leave this off until you roll Insights out to students. Teachers' decisions still show on students' pages; students just aren't messaged or invited." }),
      el("label", { class: "check" }, [el("input", { type: "checkbox", checked: msgs.teacher_reminders, on: { change: (e) => { msgs.teacher_reminders = e.target.checked; } } }),
        " Send teachers and advisors a summary email of what's waiting for them"]),
      el("p", { class: "hint", text: "Everything across Insights in one email: absences, test times, recovery plans, plan input, letters, plans to approve. Weekdays when something is new or due within two days, plus a Monday roundup. Each person can choose weekly or none on their Home page." }),
      el("fieldset", { class: "field" }, [el("legend", { text: "When a teacher is first asked to do something" }),
        radio("now", "Tell them right away", "(an email, or a Canvas message if Insights can't email them; one per teacher, naming all their classes)"),
        radio("digest", "Leave it to the next summary email", "(fewer messages; only while the summary is on)")]),
      saveBar(area, () => msgs),
    ]);
    const lookV = { new_look: f.new_look ? f.new_look.value !== false : true };
    const lookArea = section("The new look", "Pages rebuilt to keep themselves current and open details in a side panel without leaving the list. Each person can still choose the classic look on Your settings; this sets what everyone else sees.", [
      el("label", { class: "check" }, [el("input", { type: "checkbox", checked: lookV.new_look, on: { change: (e) => { lookV.new_look = e.target.checked; } } }),
        " Use the new look where a page has one"]),
      saveBar(area, () => lookV),
    ]);
    const link = { canvas_link: f.canvas_link ? f.canvas_link.value || "" : "" };
    const linkIn = el("input", { type: "url", value: link.canvas_link, placeholder: "https://…/accounts/1/external_tools/123?launch_type=global_navigation",
      "aria-label": "Insights' link in Canvas", on: { input: (e) => { link.canvas_link = e.target.value.trim(); } } });
    const sharing = section("Links to pages", "Copy link, at the top of every page, copies a link to that page that opens inside Canvas, to send to a colleague. They see the page only if they could already open it.", [
      (() => { const id = fid("clink"); linkIn.id = id; return el("div", { class: "field" }, [el("label", { for: id, text: "Insights' link in Canvas (usually found on its own)" }),
        el("p", { class: "hint", text: "Insights learns this the first time someone opens it from Canvas's left-hand menu. If Copy link doesn't appear, open Insights from that menu, copy the address from the browser's address bar, and paste it here." }), linkIn]); })(),
      saveBar(area, () => link),
    ]);
    const out = [section("What Insights does here", "Switch off anything your school doesn't use: it leaves the menu, and its pages and data stay put until it's switched back on.", [
      el("div", { class: "checks feature-checks" }, boxes),
      el("p", { class: "muted small" }, ["Not sure what's used? ", el("a", { href: "/usage", text: "See how often each part is opened" }), "."]),
      saveBar(area, () => ({ features_off: [...off] })),
    ]), setupCheck(), aboutSchool(area), schoolLook(area), lookArea, messages, sharing, formerBlock(),
    peopleBlock("attendance", "Attendance alerts", "The people who watch class attendance (often the dean of students, counselors and student support): they see every student's absences and tardies in each class, set the lines on Class attendance, and hear when a student reaches one. Advisors always hear about their own advisees. Insights admins can too.", area.attendance || []),
    peopleBlock("canvas_tools", "Canvas tools", "The people who give teachers access to earlier courses and run the Canvas check-up (often whoever looks after Canvas). Their changes in Canvas need a Canvas admin role. Insights admins, and the Courses & rosters people, can too.", area.canvas_tools || []),
    peopleBlock("transitions", "Arrivals and exits", "The people who handle students joining or leaving partway through the year (often the registrar and the academic dean): they start a checklist for each student on Arrivals & exits. Making Canvas changes from it also needs a Canvas admin role. Insights admins can too.", area.transitions || [])];
    if (owners.length) out.push(section("Always admins", "Set when Insights was deployed, so they can't be removed here.", [
      el("ul", { class: "plain" }, owners.map((o) => el("li", { text: o.name }))),
    ]));
    return out;
  }

  function eapArea(area) {
    const draft = { eap_low_cutoff: area.fields.eap_low_cutoff.value,
      eap_teachers_see: area.fields.eap_teachers_see ? area.fields.eap_teachers_see.value : true };
    return [section("Academic support (EAP)", "The team starts Extra Accountability Procedures plans by hand, records the meeting and plan, asks teachers for input and checks in until the student is back on track. Nothing is started automatically.", [
      el("p", {}, el("a", { class: "control", href: "/eap", text: "Open academic support" })),
      el("div", { class: "num-grid" }, [numberField(area.fields.eap_low_cutoff, draft, "eap_low_cutoff", "%", "In the Canvas snapshots on a plan, a score below this counts as a C- or lower.")]),
      el("label", { class: "check" }, [el("input", { type: "checkbox", checked: draft.eap_teachers_see, on: { change: (e) => { draft.eap_teachers_see = e.target.checked; } } }),
        " Teachers see their students' plans", el("span", { class: "hint", text: " The student's current teachers read the whole plan (never the family log or the team's notes on causes) and add quick notes like “came to office hours”. Off: a teacher sees a plan only to give input when asked." })]),
      saveBar(area, () => draft),
    ])];
  }

  function counselingArea(area) {
    const f = area.fields.counseling_grades;
    const chosen = new Set(f ? f.value : [11, 12]);
    const boxes = [9, 10, 11, 12].map((g) => el("label", { class: "check" }, [
      el("input", { type: "checkbox", checked: chosen.has(g), on: { change: (e) => { if (e.target.checked) chosen.add(g); else chosen.delete(g); } } }), " Grade " + g]));
    const pf = area.fields.counseling_parts;
    const parts = new Set(pf ? pf.value : ["questionnaires", "lists", "letters", "notes"]);
    const fb = area.fields.counseling_feedback;
    const PARTS = [
      ["questionnaires", "Questionnaires", "Build forms for a class year (activities, post-conference, senior checklist…), see who hasn't answered, every answer and a CSV."],
      ["lists", "College lists, deadlines and results", "Each student keeps their list, plan and where each application stands; counselors see deadlines and results by college. Leave off if Scoir or Naviance does this."],
      ["letters", "Letter requests to teachers", "Students ask teachers they've had, answer the teacher's questions, and teachers accept or decline. Leave off if letters go through Scoir or Naviance."],
      ["notes", "Counselor notes", "Private notes on each student, seen only by counselors."]];
    const partBoxes = PARTS.map(([k, label, hint]) => el("label", { class: "check part-check" }, [
      el("input", { type: "checkbox", checked: parts.has(k), on: { change: (e) => { if (e.target.checked) parts.add(k); else parts.delete(k); } } }),
      el("span", {}, [el("strong", { text: label }), el("span", { class: "hint", text: " " + hint })])]));
    const feedback = el("textarea", { rows: "4", maxlength: "4000", placeholder: "What's useful, what could go, what's missing, what Scoir already does better…" });
    feedback.value = fb ? fb.value || "" : "";
    return [section("College counseling", "Counselors build questionnaires for each class year, follow every student's college list and recommendation letters, and see each student's answers in one place.", [
      el("p", {}, el("a", { class: "control", href: "/counseling", text: "Open college counseling" })),
      el("fieldset", { class: "field" }, [el("legend", { text: "Parts in use" }), el("div", { class: "checks stacked" }, partBoxes),
        el("p", { class: "hint", text: "Anything switched off leaves College counseling for students, teachers and counselors. What was saved stays put if it's switched back on." })]),
      el("div", { class: "field" }, [el("label", { for: "cFeedback", text: "Notes for the Insights admins" }), Object.assign(feedback, { id: "cFeedback" }),
        el("p", { class: "hint", text: "Tell whoever runs Insights what to keep, change or remove. Saved here with your name in the history below." })]),
      el("fieldset", { class: "field" }, [el("legend", { text: "Students who see College counseling" }), el("div", { class: "checks" }, boxes),
        el("p", { class: "hint", text: "These grades see it in the menu and keep a college list. Any other class sees it only while a questionnaire is open for them, and then only the questionnaire. Which classes can ask for letters is set on the Letters page in College counseling." })]),
      saveBar(area, () => ({ counseling_grades: [...chosen].sort((a, b) => a - b), counseling_parts: [...parts], counseling_feedback: feedback.value })),
    ])];
  }

  // AI use disclosures: the form students fill in on assignments that ask for
  // one, in the school's words, and the morning reminder.
  function disclosuresArea(area) {
    const f = area.fields.ai_form ? area.fields.ai_form.value || {} : {};
    const draft = { ai_form: { ...f }, ai_reminders: area.fields.ai_reminders ? area.fields.ai_reminders.value !== false : true };
    const PARTS = [
      ["title", "Title", 80], ["intro", "Under the title", 400, true], ["none_label", "The “no AI” choice", 160], ["used_label", "The “I used AI” choice", 160],
      ["tool_label", "Column: the tool", 40], ["use_label", "Column: what it was used for", 60], ["link_label", "Column: a link", 60],
      ["tool_example", "Example in the tool box", 80], ["use_example", "Example in the “used it for” box", 160], ["link_example", "Example in the link box", 80],
      ["coverage", "What the disclosure covers", 600, true], ["signature_note", "Under the signature", 300, true], ["group_note", "For group work", 300, true]];
    const fields = PARTS.map(([k, label, max, long]) => {
      const id = "aiF-" + k;
      const input = el(long ? "textarea" : "input", Object.assign({ id, maxlength: String(max) }, long ? { rows: "2" } : { type: "text" }));
      input.value = f[k] || "";
      input.addEventListener("input", () => { draft.ai_form[k] = input.value; });
      return el("div", { class: "field" }, [el("label", { for: id, text: label }), input]);
    });
    const remind = el("input", { type: "checkbox", checked: draft.ai_reminders, on: { change: (e) => { draft.ai_reminders = e.target.checked; } } });
    return [section("AI use disclosures", "Teachers ask for the school's AI use disclosure on an assignment from the bottom of its Edit page in Canvas, or from Insights in the course. Students fill it in at the bottom of the assignment, and a copy goes into SpeedGrader as their comment. Here is the form's wording: leave a box empty for the default.", [
      el("label", { class: "check" }, [remind, " Remind students the morning after they submit without one",
        el("span", { class: "hint", text: " Once, by email, for assignments whose teacher leaves automatic reminders on. Needs “Messages and calendar invites to students” on (Insights admins), and the sending account. Insights reminds only about submissions it has seen: on the assignment page, or when the teacher opens the course in Insights." })]),
      el("fieldset", { class: "field" }, [el("legend", { text: "The form" }), ...fields]),
      saveBar(area, () => draft),
    ])];
  }

  function roleArea(key, title, hint, link, linkText) {
    return [section(title, hint, [el("p", {}, el("a", { class: "control", href: link, text: linkText }))])];
  }

  function evalsArea() {
    return [section("Course evaluations", "Questions, terms and results are on the Course evaluations page. Reviewers are the only people who see responses: being a Canvas admin isn't enough, so add yourself below if you review.", [
      el("p", {}, el("a", { class: "control", href: "/evals#review", text: "Open course evaluations" })),
    ])];
  }

  // The school's name, time zone and calendar, kept here rather than in the
  // deployment's settings.
  function aboutSchool(area) {
    const f = area.fields;
    const v = { name: f.name ? f.name.value : "", timezone: f.timezone ? f.timezone.value : "",
      menu_label: f.menu_label ? f.menu_label.value : "Insights", year_start_month: f.year_start_month ? f.year_start_month.value : 7 };
    const months = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
    const text = (key, label, hint, attrs) => {
      const id = fid(key);
      return el("div", { class: "field" }, [el("label", { for: id, text: label }), hint ? el("p", { class: "hint", text: hint }) : null,
        el("input", Object.assign({ id, type: "text", value: String(v[key] || ""), on: { input: (e) => { v[key] = e.target.value; } } }, attrs || {}))]);
    };
    const mid = fid("ysm");
    return section("About your school", "Used in messages, emails, documents and school-year dates.", [
      text("name", "School name"),
      text("timezone", "Time zone", "As a time zone name, like America/Los_Angeles or America/New_York.", { spellcheck: "false" }),
      text("menu_label", "What Insights is called", "Match the name of the link in Canvas's left-hand menu; messages say where to look."),
      el("div", { class: "field" }, [el("label", { for: mid, text: "School year starts in" }),
        el("select", { id: mid, on: { change: (e) => { v.year_start_month = Number(e.target.value); } } },
          months.map((m, i) => el("option", { value: String(i + 1), text: m, selected: Number(v.year_start_month) === i + 1 })))]),
      saveBar(area, () => v),
    ]);
  }

  // The school's look: its logo (uploaded, or copied from a web address)
  // and main color, on every page, printed document and email.
  function schoolLook(area) {
    const f = area.fields;
    const val = (k, d) => (f[k] && f[k].value != null ? f[k].value : d);
    let source = val("logo_source", "");
    const preview = el("div", { class: "logo-preview" });
    const msg = el("p", { class: "status", role: "status" });
    const showLogo = (src) => {
      preview.replaceChildren(src ? el("img", { src, alt: "The school's logo as it shows on pages" })
        : el("p", { class: "muted", text: "No logo. Pages show the school's name only." }));
    };
    showLogo(source ? "/school/logo?v=" + Date.now() : "");
    const send = async (body, doing) => {
      msg.textContent = doing; msg.className = "status";
      try {
        const out = await api("/api/settings/logo", body);
        source = out.source; if (f.logo_source) f.logo_source.value = out.source; if (f.logo_link) f.logo_link.value = out.link;
        showLogo(out.logo); msg.textContent = out.logo ? "Saved. Pages show it on their next open." : "Logo removed."; msg.className = "status ok";
        draw();
      } catch (e) { msg.textContent = e.message; msg.className = "status error"; }
    };
    const fileId = fid("logoFile"), linkId = fid("logoLink");
    const file = el("input", { type: "file", id: fileId, accept: "image/png,image/jpeg,image/gif,image/webp,image/svg+xml", on: { change: () => {
      const picked = file.files && file.files[0];
      if (!picked) return;
      if (picked.size > 700 * 1024) { msg.textContent = "That file is " + Math.round(picked.size / 1024) + " KB; keep it under 700 KB."; msg.className = "status error"; return; }
      const reader = new FileReader();
      reader.onload = () => send({ data: reader.result }, "Uploading…");
      reader.onerror = () => { msg.textContent = "Couldn't read that file."; msg.className = "status error"; };
      reader.readAsDataURL(picked);
    } } });
    const link = el("input", { type: "url", id: linkId, placeholder: "https://www.school.org/logo.png", value: val("logo_link", "") });
    const copy = el("button", { type: "button", class: "control", text: "Use this address", on: { click: () => send({ link: link.value }, "Reading the logo from that address…") } });
    const remove = el("button", { type: "button", class: "control quiet", text: "Remove the logo", on: { click: () => send({ remove: true }, "Removing…") } });
    const choices = el("div");
    const draw = () => {
      choices.replaceChildren(
        el("div", { class: "field" }, [el("label", { for: fileId, text: "Upload a logo" }),
          el("p", { class: "hint", text: "A PNG, JPEG, WebP or SVG under 700 KB. A wide logo on a clear or white background works best; it shows about 40 pixels tall." }), file]),
        el("div", { class: "field" }, [el("label", { for: linkId, text: "Or use one from a web address" }),
          el("p", { class: "hint", text: "The address of the image itself (try right-clicking the logo on your school's website → Copy image address). Insights keeps a copy, so it works inside Canvas and in emails; choose Use this address again after the logo changes." }),
          el("div", { class: "inline-row" }, [link, copy])]),
        source ? el("p", {}, remove) : null);
    };
    draw();

    const colorId = fid("brandColor");
    const current = val("brand_color", "");
    const v = { brand_color: current };
    const swatch = el("input", { type: "color", "aria-label": "Pick the school color", value: current || "#1f4e8c" });
    const hex = el("input", { type: "text", id: colorId, class: "short", placeholder: "#1f4e8c", value: current, spellcheck: "false", maxlength: "7" });
    swatch.addEventListener("input", () => { hex.value = swatch.value; v.brand_color = swatch.value; });
    hex.addEventListener("input", () => { v.brand_color = hex.value.trim(); if (/^#[0-9a-f]{6}$/i.test(hex.value.trim())) swatch.value = hex.value.trim(); });
    const reset = el("button", { type: "button", class: "control quiet", text: "Use Insights' blue", on: { click: () => { hex.value = ""; v.brand_color = ""; swatch.value = "#1f4e8c"; } } });
    return section("Logo and color", "Your school's logo and main color, on every page, printed document and email Insights sends.", [
      el("div", { class: "field" }, [el("p", { class: "label-like", text: "Logo" }), preview]), choices, msg,
      el("div", { class: "field" }, [el("label", { for: colorId, text: "School color" }),
        el("p", { class: "hint", text: "Used for links, buttons and the edge of each page. It must be dark enough for white text on it; if it's too light, Insights suggests the nearest darker shade." }),
        el("div", { class: "inline-row" }, [swatch, hex, reset])]),
      saveBar(area, () => v),
    ]);
  }

  // Is this copy set up right? Each line says how to fix what isn't.
  function setupCheck() {
    const results = el("div");
    const run = el("button", { type: "button", class: "control", text: "Run the setup check" });
    const icon = { ok: "✓", warn: "!", fail: "✕", skip: "–" };
    const draw = (out) => {
      results.replaceChildren(el("ul", { class: "plain check-lines" }, out.lines.map((l) => el("li", { class: "check-line st-" + l.status }, [
        el("span", { class: "check-icon", "aria-hidden": "true", text: icon[l.status] || "" }),
        el("div", {}, [el("strong", { text: l.label }), el("span", { class: "visually-hidden", text: " (" + l.status + ")" }),
          l.detail ? el("p", { class: "check-detail", text: l.detail }) : null,
          l.fix && l.status !== "ok" ? el("p", { class: "hint", text: l.fix }) : null,
          l.key === "choices" && out.pending.length ? keepButton() : null]),
      ]))));
    };
    const keepButton = () => {
      const b = el("button", { type: "button", class: "control", text: "Keep in Insights" });
      b.addEventListener("click", async () => {
        b.disabled = true; b.textContent = "Keeping…";
        try { await api("/api/setup/keep", {}); go(); } catch (e) { b.disabled = false; b.textContent = e.message; }
      });
      return b;
    };
    const go = async () => {
      run.disabled = true; results.replaceChildren(el("p", { class: "status", text: "Checking…" }));
      try { draw(await api("/api/setup/check")); } catch (e) { results.replaceChildren(el("p", { class: "status error", text: e.message })); }
      run.disabled = false;
    };
    run.addEventListener("click", go);
    return section("Setup check", "Checks Canvas, storage, the nightly job and your settings, and says how to fix anything that isn't right. It never changes Canvas.", [
      el("p", {}, run), results]);
  }

  function slug(t) { return "sec-" + t.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, ""); }
  function section(title, hint, children) {
    return el("section", { class: "sheet pad", id: slug(title) }, [el("h2", { class: "sheet-h", text: title }), hint ? el("p", { class: "muted", text: hint }) : null, ...children]);
  }

  // Settings save themselves. A switch, a choice or a colour saves as soon as
  // it's made; typing saves once you move on from this part of the page (or
  // leave the page). The footer says what was saved.
  const pending = new Set();
  const flushAll = () => pending.forEach((f) => f(true));
  window.addEventListener("pagehide", flushAll);
  document.addEventListener("visibilitychange", () => { if (document.hidden) flushAll(); });
  const TEXTY = "input[type=text], input[type=number], input[type=time], input[type=url], input[type=email], input:not([type]), textarea";

  function saveBar(area, collect) {
    const msg = el("p", { class: "status", role: "status", text: "Changes save as you make them." });
    const foot = el("div", { class: "save-bar autosave" }, [msg]);
    let timer = 0, saving = false, again = false, last = "";
    try { last = JSON.stringify(collect()); } catch (e) { /* drawn before its values */ }
    const typingHere = () => { const a = document.activeElement, sec = foot.parentElement; return !!(sec && a && sec.contains(a) && a.matches(TEXTY)); };
    const save = async (now) => {
      clearTimeout(timer); timer = 0;
      if (now !== true && typingHere()) { timer = setTimeout(save, 1000); return; }   // still typing here
      pending.delete(save);
      const values = collect(), sig = JSON.stringify(values);
      if (sig === last) { if (!saving) { msg.textContent = msg.dataset.saved || "Changes save as you make them."; msg.className = "status" + (msg.dataset.saved ? " ok" : ""); } return; }
      if (saving) { again = true; return; }
      saving = true; msg.textContent = "Saving…"; msg.className = "status";
      try {
        const out = await api("/api/settings/" + area.key, { values }, { keepalive: now === true });
        last = sig; Object.assign(area, out.area); data.history = out.history;
        msg.dataset.saved = out.changed.length ? "Saved: " + out.changed.join(", ") + "." : "Saved.";
        msg.textContent = msg.dataset.saved; msg.className = "status ok";
      } catch (e) { msg.textContent = e.message.replace(/([^.!?])$/, "$1.") + " Change it to try again."; msg.className = "status error"; }
      saving = false;
      if (again) { again = false; save(); }
    };
    foot.edited = (e) => {
      pending.add(save);
      const t = e.target, texty = t.matches(TEXTY);
      if (e.type === "input" && texty) { msg.textContent = "Saves when you move on."; msg.className = "status"; clearTimeout(timer); timer = setTimeout(save, 4000); return; }
      clearTimeout(timer); timer = setTimeout(save, texty ? 300 : 450);
    };
    return foot;
  }
  // One listener for every card: an edit goes to the nearest footer that
  // holds it (the card's own, or a part's within it).
  const footFor = (t) => {
    for (let n = t.parentElement; n && n !== view; n = n.parentElement) {
      const f = [...n.children].find((c) => c.classList && c.classList.contains("autosave"));
      if (f) return f;
    }
    return null;
  };
  ["input", "change"].forEach((type) => view.addEventListener(type, (e) => {
    if (!(e.target instanceof Element) || !e.target.matches("input, select, textarea") || e.target.closest("[data-filter]") || e.target.type === "file") return;
    const f = footFor(e.target); if (f && f.edited) f.edited(e);
  }));

  function editorsBlock(area) {
    const names = { requests: "Requests settings", support: "Student support settings", curriculum: "Scope & sequence's shared lists, and every course page",
      evals: "nothing here on their own: only the people below see course evaluation responses",
      recovery: "every work recovery plan", counseling: "every student's college counseling page",
      disclosures: "the AI use disclosure form's wording and the morning reminder",
      planner: "the planner's requirements and course list, record transfer credit, PE and service hours, and change how a course counts. They can also see every plan" };
    if (area.key === "admins") return peopleBlock("admins", "Insights admins", "Insights admins name the people for every other area here, change every setting, see every student's requests and run school-wide reads from Canvas. Once anyone is named, a Canvas admin role on its own (such as Advisor) isn't enough." + ((area.owners || []).length ? "" : " Keep at least one."), area.editors);
    if (area.key === "recovery") return peopleBlock("recovery", "Coordinators", "Coordinators start work recovery plans, see every plan and remind teachers. Insights admins can too. Teachers see only their own students' plans; students see their own.", area.editors);
    if (area.key === "eap") return peopleBlock("eap", "Academic support team", "Only these people (for example the Academic Dean and the Director of Student Support) start plans, see every plan and the team's notes, and log contact with families. Insights admins can too. Advisors read their advisees' plans; teachers see a plan only when asked for input.", area.editors);
    if (area.key === "scheduler") return peopleBlock("scheduler", "Schedulers", "The people who build next year's master schedule (often the Academic Dean). They set up blocks, rooms, teachers and courses, bring in students' requests, build schedules and export them for the school's information system. Insights admins can too. Nobody else sees the scheduler.", area.editors);
    if (area.key === "rosters") return peopleBlock("rosters", "Courses & rosters", "The people who keep Canvas's courses and class lists in step with Blackbaud (often the registrar or whoever uploads courses to Canvas now). They compare Canvas with Blackbaud, choose which changes to make, and make them with their own Canvas sign-in, which needs a Canvas admin role. Insights admins can too.", area.editors);
    if (area.key === "counseling") return peopleBlock("counseling", "Counselors", "Counselors see every student's college counseling page: questionnaire answers, college lists and recommendation letters. Insights admins can too.", area.editors);
    if (area.key === "evals") return peopleBlock("evals", "Reviewers", "Reviewers see every response, choose when results go to each teacher, can reveal a student's name (logged), and change the questions for future terms. Canvas admins choose them, but don't see responses unless they're named here.", area.editors);
    return peopleBlock(area.key, "Who can change these", "Insights admins can always change " + names[area.key] + ". These people can too." + (area.key === "curriculum" ? " They're the curriculum leads." : ""), area.editors);
  }

  function peopleBlock(key, title, hint, current) {
    const parts = [el("h2", { class: "sheet-h", text: title }), el("p", { class: "muted", text: hint })];
    if (data.admin) {
      const people = current.map((p) => Object.assign({}, p));
      const msg = el("p", { class: "status", role: "status", text: "Changes save as you make them." });
      // Adding or removing someone saves at once, with an Undo for a few seconds.
      let saved = JSON.stringify(people), timer = 0;
      const save = async () => {
        const before = JSON.parse(saved), now = JSON.stringify(people);
        if (now === saved) return;
        msg.textContent = "Saving…"; msg.className = "status";
        try {
          const out = await api("/api/settings/" + key + "/editors", { people });
          const area = data.areas.find((a) => a.key === out.area.key);
          if (area) Object.assign(area, out.area);
          data.history = out.history; saved = now;
          msg.textContent = "Saved."; msg.className = "status ok";
          I.toast("Saved: " + title + ".", { undo: async () => {
            try { await api("/api/settings/" + key + "/editors", { people: before }); people.splice(0, people.length, ...before); saved = JSON.stringify(before); render(location.hash.slice(1)); I.toast("Put back."); }
            catch (e) { I.toast(e.message, { kind: "error" }); }
          } });
        } catch (e) { msg.textContent = e.message; msg.className = "status error"; }
      };
      parts.push(peoplePicker(people, "Add someone", () => { clearTimeout(timer); timer = setTimeout(save, 250); }),
        el("div", { class: "form-foot autosave-people" }, [msg]));
    } else {
      parts.push(current.length ? el("ul", { class: "plain" }, current.map((e) => el("li", { text: e.name }))) : el("p", { class: "muted", text: "Only Canvas admins." }));
    }
    return el("section", { class: "sheet pad", id: "people-" + key }, parts);
  }

  function historyBlock(key) {
    const lists = { planner: ["advisors"], requests: ["absence_viewers", "booking_viewers"] }[key] || [];
    const rows = (data.history || []).filter((h) => h.area === key || lists.includes(h.area)).slice(0, 15);
    if (!rows.length) return null;
    return el("details", { class: "sheet pad history" }, [
      el("summary", { text: "Recent changes" }),
      el("ul", { class: "plain" }, rows.map((h) => el("li", {}, [el("span", { class: "when", text: when(h.at) }), " " + h.by + ": " + h.what]))),
    ]);
  }

  // --- Page -----------------------------------------------------------------------------

  function render(hash) {
    const [key, anchor] = (hash || "").split("/");
    const area = data.areas.find((a) => a.key === key) || data.areas[0];
    nav.replaceChildren(...data.areas.map((a) => el("a", { href: "#" + a.key, "aria-current": a.key === area.key ? "page" : null, text: a.label })));
    nav.hidden = false;
    const body = areaBody(area);
    view.replaceChildren(...[searchBox(), area.key === "admins" ? gettingStarted() : null, ...body, editorsBlock(area), historyBlock(area.key),
      area.key === "admins" ? allHistory() : null].filter(Boolean));
    view.hidden = false;
    if (anchor) {
      const target = document.getElementById(anchor);
      if (target) { target.scrollIntoView({ block: "start" }); target.classList.add("flash"); setTimeout(() => target.classList.remove("flash"), 1600); }
    }
  }

  // Each area's own sections.
  function areaBody(area) {
    return area.key === "requests" ? [...requestsArea(area),
        peopleBlock("absence_viewers", "Can see every planned absence", "For attendance or learning support: they see every student's planned absences and the work plans, read-only. Teachers always see absences in their own classes.", area.absence_viewers || []),
        peopleBlock("booking_viewers", "Can see every accommodation booking", "For learning support: they see every student's accommodated test bookings, read-only. Teachers always see bookings in their own classes.", area.booking_viewers || [])]
      : area.key === "support" ? supportArea(area)
      : area.key === "planner" ? plannerArea(area) : area.key === "evals" ? evalsArea()
      : area.key === "admins" ? adminsArea(area)
      : area.key === "recovery" ? roleArea("recovery", "Work recovery", "Coordinators start work recovery plans for a student after a long absence or a mid-year transfer, see every plan, and nudge teachers who haven't filled in their part.", "/recovery", "Open work recovery")
      : area.key === "eap" ? eapArea(area)
      : area.key === "counseling" ? counselingArea(area)
      : area.key === "disclosures" ? disclosuresArea(area)
      : area.key === "rosters" ? roleArea("rosters", "Courses & rosters", "Checks Canvas's courses, sections and class lists against Blackbaud. Nothing changes until someone ticks a change and applies it; removing a student only makes their enrollment inactive, and a run can be undone. Connecting Blackbaud, and the school's choices, are on the Blackbaud page's Setup.", "/blackbaud", "Open Blackbaud")
      : area.key === "scheduler" ? roleArea("scheduler", "Scheduler", "Builds next year's master schedule from students' course requests: approved 4-year plans, a list exported from the school's information system, or requests typed in. Sections, teachers, students and rooms are placed together, and the result exports as files the information system imports.", "/scheduler", "Open the scheduler")
      : curriculumArea(area);
  }

  // Search every area's settings: built once (each area drawn off-screen),
  // then matched on titles, labels and help.
  let index = null;
  function buildIndex() {
    index = [];
    for (const area of data.areas) {
      let nodes = [];
      try { nodes = [...areaBody(area), editorsBlock(area)].filter(Boolean); } catch (e) { continue; }
      const box = el("div", {}, nodes);
      box.querySelectorAll("section[id], details[id], .sheet[id], [id^='sec-'], [id^='people-']").forEach((sec) => {
        const h = sec.querySelector("h2, h3, summary, legend");
        const title = (h ? h.textContent : "").trim();
        if (!title) return;
        index.push({ area: area.key, areaLabel: area.label, id: sec.id, title, text: sec.textContent.toLowerCase() });
      });
      index.push({ area: area.key, areaLabel: area.label, id: "", title: area.label, text: (area.label + " " + box.textContent).toLowerCase() });
    }
  }
  function searchBox() {
    const input = el("input", { type: "search", class: "set-search-in", placeholder: "Search settings: a setting, a list of people, a word…", "aria-label": "Search settings", autocomplete: "off" });
    const list = el("ul", { class: "plain set-search-list", role: "listbox", hidden: true });
    input.addEventListener("input", () => {
      const q = input.value.trim().toLowerCase();
      if (q.length < 2) { list.hidden = true; return; }
      if (!index) buildIndex();
      const words = q.split(/\s+/);
      const all = index.filter((x) => words.every((w) => x.text.includes(w) || x.title.toLowerCase().includes(w)));
      const withSection = new Set(all.filter((x) => x.id).map((x) => x.area));
      const hits = all.filter((x) => x.id || !withSection.has(x.area))
        .sort((a, b) => (b.title.toLowerCase().includes(q) - a.title.toLowerCase().includes(q)) || (!!b.id - !!a.id)).slice(0, 10);
      list.replaceChildren(...(hits.length ? hits.map((x) => el("li", {}, el("a", { href: "#" + x.area + (x.id ? "/" + x.id : ""), on: { click: () => { list.hidden = true; input.value = ""; } } },
        [el("span", { class: "muted", text: x.areaLabel + (x.id ? " › " : "") }), x.id ? x.title : ""]))) : [el("li", { class: "muted", text: "Nothing matches." })]));
      list.hidden = false;
    });
    input.addEventListener("keydown", (e) => { if (e.key === "Escape") { input.value = ""; list.hidden = true; } if (e.key === "Enter") { const a = list.querySelector("a"); if (a) a.click(); location.hash = a ? a.getAttribute("href") : location.hash; } });
    return el("div", { class: "set-search" }, [input, list]);
  }

  // Every change, from every area: who changed what, and when (admins).
  function allHistory() {
    const rows = data.history || [];
    if (!rows.length) return null;
    const label = Object.fromEntries(data.areas.map((a) => [a.key, a.label]));
    const q = el("input", { type: "search", placeholder: "Find a change, a person or an area", "aria-label": "Find a change" });
    const ul = el("ul", { class: "plain" });
    const draw = () => {
      const t = q.value.trim().toLowerCase();
      ul.replaceChildren(...rows.filter((h) => !t || (h.by + " " + h.what + " " + (label[h.area] || h.area)).toLowerCase().includes(t)).slice(0, 200)
        .map((h) => el("li", {}, [el("span", { class: "when", text: when(h.at) }), " ", el("strong", { text: h.by || "Insights" }), ": " + h.what + " ",
          el("span", { class: "kind-tag", text: label[h.area] || h.area })])));
    };
    q.addEventListener("input", draw); draw();
    return el("details", { class: "sheet pad history", id: "sec-activity" }, [el("summary", { text: "Everything that changed (" + rows.length + ")" }), q, ul]);
  }

  // Getting started: the steps that set up Insights, each done or not.
  function gettingStarted() {
    const box = el("section", { class: "sheet pad getting-started", id: "start" }, [el("h2", { class: "sheet-h", text: "Getting started" }), el("p", { class: "status", text: "Loading…" })]);
    const draw = (out) => {
      const bar = el("div", { class: "gs-bar", role: "img", "aria-label": out.done + " of " + out.of + " steps done" }, el("span"));
      bar.firstChild.style.width = Math.round(100 * out.done / Math.max(1, out.of)) + "%";
      const flip = (li, on) => { if (!li) return; li.classList.toggle("done", on); const t = li.querySelector(".gs-tick"); if (t) t.textContent = on ? "✓" : ""; };
      const mark = (body, li) => window.Insights.instant({ apply: () => flip(li, body.done), revert: () => flip(li, !body.done),
        send: () => api("/api/setup/steps", body), after: draw });
      box.replaceChildren(
        el("div", { class: "gs-head" }, [el("h2", { class: "sheet-h", text: "Getting started" }),
          el("span", { class: "muted", text: out.done + " of " + out.of + " done" + (out.done >= out.of ? ". Insights is set up." : "") })]),
        bar,
        el("ol", { class: "gs-steps" }, out.steps.map((st) => el("li", { class: st.done ? "done" : "" }, [
          el("span", { class: "gs-tick", "aria-hidden": "true", text: st.done ? "✓" : "" }),
          el("div", {}, [
            el("a", { href: st.href, text: st.title }), st.optional ? el("span", { class: "gs-opt", text: "Optional" }) : null,
            el("span", { class: "visually-hidden", text: st.done ? " (done)" : " (not done yet)" }),
            el("p", { class: "hint", text: st.detail }),
            st.mark ? el("button", { type: "button", class: "control quiet small", text: st.done ? "Not done yet" : "Mark done",
              on: { click: (e) => mark({ key: st.key, done: !st.done }, e.target.closest("li")) } }) : null,
          ]),
        ]))),
        out.done < out.of ? el("p", { class: "hint" }, [out.hidden ? "Hidden from Home. " : "Shown on Home for Insights admins until it's done. ",
          el("button", { type: "button", class: "control quiet small", text: out.hidden ? "Show it on Home" : "Hide it from Home",
            on: { click: () => mark({ key: "hidden", hide: !out.hidden }) } })]) : null,
      );
    };
    api("/api/setup/steps").then(draw).catch((e) => box.replaceChildren(el("h2", { class: "sheet-h", text: "Getting started" }), el("p", { class: "status error", text: e.message })));
    return box;
  }

  window.addEventListener("hashchange", () => { if (data) render(location.hash.slice(1)); });
  api("/api/settings").then((out) => {
    data = out;
    $("loading").hidden = true;
    if (data.admin && !data.admins_listed) {
      // Without INSIGHTS_ADMINS, every Canvas admin role (advisors too) can change who does what.
      view.before(el("p", { class: "status error", role: "alert" }, ["Every Canvas admin, including custom admin roles such as Advisor, can change these settings and choose people. ",
        el("a", { href: "#admins", text: "Name the Insights admins" }), " to limit it to them."]));
    }
    render(location.hash.slice(1));
  }).catch((e) => { $("status").textContent = e.message; $("status").className = "status error"; });
})();
