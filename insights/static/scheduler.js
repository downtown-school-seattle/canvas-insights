// Scheduler: next year's master schedule, built from students' requests.
// Set up the year (blocks, rooms, teachers, courses, rules), bring in
// students and their requests, build, compare builds, and export for the
// school's information system. Drafts (a copy of the year to try something
// in), the history of versions, comparing and merging back are on Versions.
(function () {
  "use strict";

  const I = window.Insights;
  const { el, status, plural, api, busy, shortDate, field } = I;
  const $ = (id) => document.getElementById(id);
  const view = $("view");
  const nav = $("views");
  const SCHOOL = $("kicker").textContent;
  let D = null;           // what /api/scheduler sent
  let year = new URLSearchParams(location.search).get("year") || "";
  let draft = new URLSearchParams(location.search).get("draft") || "";   // working in a draft, or "" for the main schedule
  let flash = "";
  const runs = {};        // build id -> the whole build, once opened

  const TABS = [["overview", "Overview"], ["blocks", "Blocks & rooms"], ["teachers", "Teachers"], ["courses", "Courses"],
    ["rules", "Rules & study hall"], ["students", "Students"], ["build", "Build"], ["export", "Export"], ["versions", "Versions"]];
  const TERMS = { Y: "Full year", S1: "Semester 1", S2: "Semester 2" };

  function setHead(t, k) { $("title").textContent = t; $("kicker").textContent = k || SCHOOL; }
  function flashNode() { if (!flash) return null; const n = status("ok", flash); flash = ""; return n; }
  function msgLine() { return el("p", { class: "status", role: "status" }); }
  function say(msg, text, kind) { msg.textContent = text; msg.className = "status" + (kind ? " " + kind : ""); }
  function sheet(title, hint, children) {
    return el("section", { class: "sheet pad" }, [title ? el("h2", { class: "sheet-h", text: title }) : null,
      hint ? el("p", { class: "muted", text: hint }) : null, ...[].concat(children || [])]);
  }
  function fig(v, l, hot) { return el("div", { class: "figure" + (hot ? " hot" : "") }, [el("span", { class: "value", text: String(v) }), el("span", { class: "label", text: l })]); }
  const S = () => D.setup;
  const byId = (list) => Object.fromEntries(list.map((x) => [x.id, x]));
  const cname = (id) => (byId(S().courses)[id] || {}).name || id;
  const ccode = (id) => (byId(S().courses)[id] || {}).code || id;
  const tname = (id) => (byId(S().teachers)[id] || {}).name || id;
  const bname = (id) => (byId(S().blocks)[id] || {}).name || id;
  const rname = (id) => (byId(S().rooms)[id] || {}).name || id;
  const clone = (x) => JSON.parse(JSON.stringify(x));
  const q = (extra) => "?year=" + encodeURIComponent(D ? D.year : year) + (draft ? "&draft=" + encodeURIComponent(draft) : "") + (extra || "");

  async function load() {
    D = await api("/api/scheduler" + (year ? "?year=" + encodeURIComponent(year) + (draft ? "&draft=" + encodeURIComponent(draft) : "") : ""));
    year = D.year;
    if (!D.draft) draft = "";
    return D;
  }
  async function send(path, body) {
    const out = await api(path, Object.assign({ year: D.year, draft }, body));
    if (out.setup) D = Object.assign(D, out);
    return out;
  }
  // Switch between the main schedule and a draft (the address says which, so links keep it).
  async function workOn(id, hash) {
    draft = id || "";
    history.replaceState(null, "", "?year=" + encodeURIComponent(year) + (draft ? "&draft=" + encodeURIComponent(draft) : "") + (hash || location.hash));
    $("loading").hidden = false; view.hidden = true;
    await load(); route(); window.scrollTo(0, 0);
  }
  async function saveParts(changes, msg, btn) {
    const done = btn ? busy(btn, "Saving…") : () => {};
    say(msg, "Saving…");
    try { await send("/api/scheduler/setup", { changes }); flash = "Saved."; route(); }
    catch (e) { say(msg, e.message, "error"); }
    finally { done(); }
  }
  function saveBar(getChanges, label) {
    const msg = msgLine();
    const btn = el("button", { type: "button", class: "control primary", text: label || "Save" });
    btn.addEventListener("click", () => saveParts(getChanges(), msg, btn));
    return el("div", { class: "form-foot sched-save" }, [btn, msg]);
  }

  // A row of checkboxes, one per block (or room, or anything with an id).
  function picks(items, chosen, label, onChange, textOf) {
    const set = new Set(chosen || []);
    const box = el("div", { class: "pick-chips", role: "group", "aria-label": label }, items.map((it) => el("label", { class: "pick-chip" }, [
      el("input", { type: "checkbox", checked: set.has(it.id), on: { change: (e) => {
        if (e.target.checked) set.add(it.id); else set.delete(it.id);
        onChange(items.map((x) => x.id).filter((id) => set.has(id)));
      } } }), el("span", { text: textOf ? textOf(it) : it.name })])));
    return box;
  }
  const blockText = (b) => b.name + (b.day ? " · " + b.day : "");
  function num(value, min, max, onInput, label) {
    return el("input", { type: "number", min: String(min), max: String(max), value: String(value), class: "narrow", "aria-label": label,
      on: { input: (e) => onInput(e.target.value === "" ? "" : Number(e.target.value)) } });
  }
  function text(value, onInput, attrs) {
    return el("input", Object.assign({ type: "text", value: value || "", on: { input: (e) => onInput(e.target.value) } }, attrs || {}));
  }
  function labelled(label, control, hint) {
    return el("label", { class: "sched-field" }, [el("span", { class: "sched-label", text: label }), control, hint ? el("span", { class: "hint", text: hint }) : null]);
  }
  function removeBtn(onClick, what) {
    return el("button", { type: "button", class: "control quiet small", text: "Remove", "aria-label": "Remove " + what, on: { click: onClick } });
  }

  // --- Overview ---------------------------------------------------------------------------

  function drawOverview() {
    setHead("Scheduler", "Master schedule for " + D.year);
    const s = S();
    const sections = s.courses.reduce((n, c) => n + c.sections, 0);
    const reqs = D.students.reduce((n, st) => n + st.requests.length, 0);
    const parts = [flashNode(), el("div", { class: "figures" }, [fig(s.courses.length, "courses"), fig(sections, "sections"),
      fig(s.teachers.length, "teachers"), fig(D.students.length, "students"), fig(reqs, "requests")])];
    if (!s.exists) {
      const msg = msgLine();
      const start = (from) => async (e) => {
        const done = busy(e.target, "Starting…");
        try { const out = await send("/api/scheduler/start", { from }); flash = out.message || "Started."; location.hash = "#courses"; route(); }
        catch (err) { say(msg, err.message, "error"); } finally { done(); }
      };
      parts.push(sheet("Start " + D.year, "Begin from what Insights already knows, then adjust. Nothing is final until you export it.", [
        el("div", { class: "sched-row" }, [
          D.has_previous ? el("button", { type: "button", class: "control primary", text: "Copy an earlier year's setup", on: { click: start("previous") } }) : null,
          el("button", { type: "button", class: D.has_previous ? "control" : "control primary", text: "Start from this year's courses", title: "Courses, sections and teachers from the scope & sequence's copy of Canvas, plus the 4-year planner's course list", on: { click: start("insights") } }),
          el("a", { class: "control quiet", href: "#blocks", text: "Start from scratch" })]),
        msg]));
    }
    const stops = D.issues.filter((i) => i.level === "stop");
    const warns = D.issues.filter((i) => i.level === "warn");
    parts.push(sheet(stops.length ? "Before you can build" : "Ready to build", stops.length ? null : "Everything needed is here. Warnings below are worth a look first.", [
      D.issues.length ? el("ul", { class: "plain sched-issues" }, [...stops, ...warns].map((i) => el("li", { class: "issue-" + i.level, text: i.text }))) : null,
      stops.length ? null : el("p", {}, el("a", { class: "control primary", href: "#build", text: "Build the schedule" }))]));
    parts.push(demandSheet());
    const conflicts = el("div", {}, el("p", { class: "muted", text: "Loading…" }));
    parts.push(sheet("Courses asked for together", "Pairs many students want in the same year. A course that runs once (a singleton) can't share a block with another the same students need.", conflicts));
    view.replaceChildren(...parts.filter(Boolean));
    if (D.students.length && S().courses.length) {
      api("/api/scheduler/conflicts" + q()).then((out) => {
        const rows = out.pairs.slice(0, 20);
        conflicts.replaceChildren(rows.length ? el("div", { class: "table-wrap" }, el("table", { class: "sched-t" }, [
          el("thead", {}, el("tr", {}, ["Course", "and", "Students", ""].map((t) => el("th", { scope: "col", class: t === "Students" ? "num" : null, text: t })))),
          el("tbody", {}, rows.map((r) => el("tr", {}, [el("td", { text: r.a_name }), el("td", { text: r.b_name }), el("td", { class: "num", text: String(r.students) }),
            el("td", {}, r.singletons === 2 ? el("span", { class: "kind-tag hot-tag", text: "Both run once" }) : r.singletons ? el("span", { class: "kind-tag", text: "One runs once" }) : null)])))])) : el("p", { class: "muted", text: "No pairs yet." }));
      }).catch((e) => conflicts.replaceChildren(status("error", e.message)));
    } else conflicts.replaceChildren(el("p", { class: "muted", text: "Add courses and students first." }));
  }

  function demandSheet() {
    const rows = D.demand.filter((d) => d.first || d.alternate || d.seats);
    if (!rows.length) return null;
    const cmap = byId(S().courses);
    rows.sort((a, b) => (b.first / Math.max(1, b.seats_max)) - (a.first / Math.max(1, a.seats_max)));
    return sheet("Requests and seats", "How many asked for each course, against the seats its sections hold. A course over its seats needs another section (or a bigger one).", el("div", { class: "table-wrap" }, el("table", { class: "sched-t", "data-sort": "sched-seats", "data-find": "Find a course" }, [
      el("thead", {}, el("tr", {}, ["Course", "Asked", "As an alternate", "Sections", "Seats", ""].map((t, i) => el("th", { scope: "col", class: i && i < 5 ? "num" : null, text: t })))),
      el("tbody", {}, rows.map((d) => {
        const c = cmap[d.course] || {};
        const over = d.first > d.seats_max;
        return el("tr", { class: over ? "over" : "" }, [el("th", { scope: "row" }, [el("a", { href: "#courses/" + d.course, text: c.name || d.course }), el("span", { class: "muted small", text: " " + (c.code || "") })]),
          el("td", { class: "num", text: String(d.first) }), el("td", { class: "num", text: String(d.alternate || "") }),
          el("td", { class: "num", text: c.sections === c.sections_max ? String(c.sections) : c.sections + "–" + c.sections_max }),
          el("td", { class: "num", text: String(d.seats_max) }),
          el("td", {}, over ? el("span", { class: "kind-tag hot-tag", text: (d.first - d.seats_max) + " over" }) : d.first && d.first < 0.5 * d.seats ? el("span", { class: "muted small", text: "Room to spare" }) : null)]);
      }))])));
  }

  // --- Blocks and rooms -------------------------------------------------------------------

  function drawBlocks() {
    setHead("Blocks & rooms", "Scheduler · " + D.year);
    const blocks = clone(S().blocks);
    const rooms = clone(S().rooms);
    const blockBody = el("tbody");
    const drawB = () => blockBody.replaceChildren(...blocks.map((b, i) => el("tr", {}, [
      el("td", {}, text(b.name, (v) => { b.name = v; }, { "aria-label": "Block name" })),
      el("td", {}, text(b.day, (v) => { b.day = v; }, { "aria-label": "Day", class: "narrow", placeholder: "A" })),
      el("td", {}, blocks.length > 1 ? removeBtn(() => { blocks.splice(i, 1); drawB(); }, b.name) : null)])));
    drawB();
    const roomBody = el("tbody");
    const drawR = () => roomBody.replaceChildren(...rooms.map((r, i) => el("tr", {}, [
      el("td", {}, text(r.name, (v) => { r.name = v; }, { "aria-label": "Room" })),
      el("td", {}, num(r.capacity, 1, 500, (v) => { r.capacity = v; }, "Seats")),
      el("td", {}, text((r.features || []).join(", "), (v) => { r.features = v.split(",").map((x) => x.trim()).filter(Boolean); }, { "aria-label": "Features", placeholder: "lab" })),
      el("td", {}, picks(S().blocks, r.unavailable, "Not available", (v) => { r.unavailable = v; }, (b) => b.name)),
      el("td", {}, removeBtn(() => { rooms.splice(i, 1); drawR(); }, r.name))])));
    drawR();
    view.replaceChildren(...[flashNode(),
      sheet("Blocks", "The blocks in the rotation. Blocks on the same day share a day name (A and B days, say): a teacher's “most a day” counts within a day.", [
        el("div", { class: "table-wrap" }, el("table", { class: "sched-t edit-t" }, [el("thead", {}, el("tr", {}, ["Block", "Day", ""].map((t) => el("th", { scope: "col", text: t })))), blockBody])),
        el("button", { type: "button", class: "control", text: "Add a block", on: { click: () => { const n = blocks.length + 1; let id = String(n); while (blocks.some((b) => b.id === id)) id += "b"; blocks.push({ id, name: "Block " + n, day: "" }); drawB(); } } }),
        saveBar(() => ({ blocks }), "Save blocks")]),
      sheet("Rooms", "Every room classes can meet in, with its seats. Features are words a course can ask for, like lab. A room kept for study hall is set on Rules & study hall.", [
        el("div", { class: "table-wrap" }, el("table", { class: "sched-t edit-t" }, [el("thead", {}, el("tr", {}, ["Room", "Seats", "Features", "Not available in", ""].map((t) => el("th", { scope: "col", text: t })))), roomBody])),
        el("button", { type: "button", class: "control", text: "Add a room", on: { click: () => { rooms.push({ id: "", name: "", capacity: 18, features: [], unavailable: [] }); drawR(); } } }),
        saveBar(() => ({ rooms }), "Save rooms")]),
    ].filter(Boolean));
  }

  // --- Teachers ---------------------------------------------------------------------------

  function drawTeachers() {
    setHead("Teachers", "Scheduler · " + D.year);
    const teachers = clone(S().teachers);
    const list = el("div", { class: "edit-cards" });
    const teaching = {};
    S().courses.forEach((c) => c.teachers.forEach((t) => { (teaching[t.id] = teaching[t.id] || []).push(c.name); }));
    const draw = (openIdx) => list.replaceChildren(...teachers.map((t, i) => {
      const sum = el("summary", {}, [el("strong", { text: t.name || "New teacher" }),
        el("span", { class: "muted small", text: " · " + (teaching[t.id] || []).length + " courses · up to " + t.max_sections + " sections" + (t.unavailable.length ? " · away " + t.unavailable.map(bname).join(", ") : "") })]);
      return el("details", { class: "edit-card", open: i === openIdx }, [sum, el("div", { class: "edit-grid" }, [
        labelled("Name", text(t.name, (v) => { t.name = v; })),
        labelled("Email", text(t.email, (v) => { t.email = v; }, { type: "email" })),
        labelled("ID in the information system", text(t.host_id, (v) => { t.host_id = v; }), "For the sections export"),
        labelled("Most sections", num(t.max_sections, 0, S().blocks.length, (v) => { t.max_sections = v; }), "0 for supervision only"),
        labelled("Most a day", num(t.max_per_day || 0, 0, S().blocks.length, (v) => { t.max_per_day = v; }), "0 for no limit"),
        labelled("Home room", el("select", { on: { change: (e) => { t.home_room = e.target.value; } } }, [el("option", { value: "", text: "None" }),
          ...S().rooms.map((r) => el("option", { value: r.id, text: r.name, selected: r.id === t.home_room }))]), "Their sections go here when they can"),
        el("div", { class: "wide" }, labelled("Can't teach in", picks(S().blocks, t.unavailable, "Can't teach in", (v) => { t.unavailable = v; }, blockText), "Part-time days, another role, a standing commitment")),
        el("div", { class: "wide" }, labelled("Would like free", picks(S().blocks, t.prefer_free, "Would like free", (v) => { t.prefer_free = v; }, blockText), "Kept free when it costs students nothing, e.g. for a later start")),
        el("div", { class: "wide" }, labelled("Note", text(t.note, (v) => { t.note = v; }))),
        (teaching[t.id] || []).length ? el("p", { class: "muted small wide", text: "Teaches: " + teaching[t.id].join(", ") }) : null,
        el("div", { class: "wide" }, removeBtn(() => { teachers.splice(i, 1); draw(); }, t.name || "this teacher")),
      ])]);
    }));
    draw();
    view.replaceChildren(...[flashNode(), sheet("Teachers", "Everyone who teaches or supervises study hall next year. Which courses each teaches is set on Courses.", [list,
      el("button", { type: "button", class: "control", text: "Add a teacher", on: { click: () => { teachers.push({ id: "", name: "", email: "", host_id: "", max_sections: S().blocks.length, max_per_day: 0, unavailable: [], prefer_free: [], home_room: "", note: "" }); draw(teachers.length - 1); } } }),
      saveBar(() => ({ teachers }), "Save teachers")])].filter(Boolean));
  }

  // --- Courses ----------------------------------------------------------------------------

  function drawCourses(focus) {
    setHead("Courses", "Scheduler · " + D.year);
    const courses = clone(S().courses);
    const list = el("div", { class: "edit-cards" });
    const find = el("input", { type: "search", placeholder: "Find a course", "aria-label": "Find a course" });
    const open = new Set(focus ? [focus] : []);
    const draw = () => {
      const t = find.value.trim().toLowerCase();
      list.replaceChildren(...courses.map((c, i) => [c, i]).filter(([c]) => !t || (c.name + " " + c.code).toLowerCase().includes(t)).map(([c, i]) => {
        const det = el("details", { class: "edit-card", id: "course-" + c.id, open: open.has(c.id) || open.has(i) }, [
          el("summary", {}, [el("strong", { text: c.name || "New course" }), el("span", { class: "muted small", text: " " + (c.code || "") + " · " +
            (c.sections === c.sections_max ? c.sections : c.sections + "–" + c.sections_max) + " × " + c.capacity + " · " + (TERMS[c.term] || c.term) + " · " +
            (c.teachers.length ? c.teachers.map((x) => tname(x.id)).join(", ") : "no teacher yet") })]),
          courseForm(c, () => { courses.splice(i, 1); draw(); })]);
        det.addEventListener("toggle", () => { if (det.open) open.add(c.id || i); else open.delete(c.id || i); });
        return det;
      }));
    };
    find.addEventListener("input", draw);
    draw();
    view.replaceChildren(...[flashNode(), sheet("Courses", "What next year offers. Sections: how many run; “up to” lets the scheduler open more if requests need them. Blocks and rooms left empty mean any.", [
      el("div", { class: "tools" }, el("div", { class: "search" }, find)), list,
      el("button", { type: "button", class: "control", text: "Add a course", on: { click: () => { courses.push({ id: "", code: "", name: "", bb_code: "", term: "Y", sections: 1, sections_max: 1, capacity: 18, min_size: 0, teachers: [], blocks: [], prefer_blocks: [], needs: [], rooms: [], spread: true, note: "" }); open.add(courses.length - 1); find.value = ""; draw(); } } }),
      saveBar(() => ({ courses }), "Save courses")])].filter(Boolean));
    if (focus) { const n = document.getElementById("course-" + focus); if (n) n.scrollIntoView({ block: "center" }); }
  }

  function courseForm(c, remove) {
    const teacherPicks = el("div", { class: "pick-chips", role: "group", "aria-label": "Who can teach it" }, S().teachers.map((t) => {
      const has = () => c.teachers.find((x) => x.id === t.id);
      const max = num(has() ? (has().max === 20 ? "" : has().max) : "", 0, 20, (v) => { const x = has(); if (x) x.max = v === "" ? 20 : v; }, "Most sections for " + t.name);
      max.placeholder = "any";
      max.hidden = !has();
      return el("span", { class: "pick-chip with-num" }, [el("label", {}, [el("input", { type: "checkbox", checked: !!has(), on: { change: (e) => {
        if (e.target.checked) c.teachers.push({ id: t.id, max: 20 }); else c.teachers = c.teachers.filter((x) => x.id !== t.id);
        max.hidden = !e.target.checked;
      } } }), el("span", { text: t.name })]), max]);
    }));
    return el("div", { class: "edit-grid" }, [
      labelled("Code", text(c.code, (v) => { c.code = v; })),
      labelled("Name", text(c.name, (v) => { c.name = v; })),
      labelled("Code in the information system", text(c.bb_code, (v) => { c.bb_code = v; }), "If it differs; used in exports"),
      labelled("Runs", el("select", { on: { change: (e) => { c.term = e.target.value; } } }, Object.entries(TERMS).map(([k, v]) => el("option", { value: k, text: v, selected: c.term === k })))),
      labelled("Sections", num(c.sections, 0, 20, (v) => { c.sections = v; if (c.sections_max < v) c.sections_max = v; }, "Sections")),
      labelled("Up to", num(c.sections_max, 0, 20, (v) => { c.sections_max = v; }, "Up to"), "More only if requests need them"),
      labelled("Seats a section", num(c.capacity, 1, 500, (v) => { c.capacity = v; }, "Seats")),
      labelled("Smallest it should run", num(c.min_size, 0, 500, (v) => { c.min_size = v; }, "Minimum"), "0 for no minimum"),
      el("div", { class: "wide" }, labelled("Who can teach it", teacherPicks, "Tick more than one and the scheduler chooses; the number caps a teacher's sections of it")),
      el("div", { class: "wide" }, labelled("Only in", picks(S().blocks, c.blocks, "Only in", (v) => { c.blocks = v; }, blockText), "A hard limit")),
      el("div", { class: "wide" }, labelled("Best in", picks(S().blocks, c.prefer_blocks, "Best in", (v) => { c.prefer_blocks = v; }, blockText), "A preference: Chemistry in blocks 1 and 4 so labs don't need resetting, say")),
      labelled("Needs a room with", text((c.needs || []).join(", "), (v) => { c.needs = v.split(",").map((x) => x.trim()).filter(Boolean); }, { placeholder: "lab" })),
      S().rooms.length ? el("div", { class: "wide" }, labelled("Only these rooms", picks(S().rooms, c.rooms, "Only these rooms", (v) => { c.rooms = v; }))) : null,
      el("label", { class: "check wide" }, [el("input", { type: "checkbox", checked: c.spread !== false, on: { change: (e) => { c.spread = e.target.checked; } } }),
        " Sections in different blocks when possible"]),
      el("div", { class: "wide" }, labelled("Note", text(c.note, (v) => { c.note = v; }))),
      el("div", { class: "wide" }, removeBtn(remove, c.name || "this course")),
    ]);
  }

  // A multi-pick of courses, as chips with a select to add one.
  function coursePicker(chosen, onChange, label) {
    let cur = (chosen || []).slice();
    const box = el("div", { class: "course-chips" });
    const draw = () => {
      const sel = el("select", { "aria-label": label || "Add a course", on: { change: (e) => { if (e.target.value) { cur.push(e.target.value); onChange(cur.slice()); draw(); } } } },
        [el("option", { value: "", text: label || "Add a course…" }), ...S().courses.filter((c) => !cur.includes(c.id)).map((c) => el("option", { value: c.id, text: c.name + " (" + c.code + ")" }))]);
      box.replaceChildren(...cur.map((id) => el("span", { class: "chip" }, [cname(id), el("button", { type: "button", class: "chip-x", "aria-label": "Remove " + cname(id), text: "×",
        on: { click: () => { cur = cur.filter((x) => x !== id); onChange(cur.slice()); draw(); } } })])), sel);
    };
    draw();
    return box;
  }

  // --- Rules, study hall, options ------------------------------------------------------------

  function drawRules() {
    setHead("Rules & study hall", "Scheduler · " + D.year);
    const rules = clone(S().rules);
    const duties = clone(S().duties);
    const opts = clone(S().options);
    const ruleList = el("div", { class: "edit-cards" });
    const drawRulesList = () => ruleList.replaceChildren(...rules.map((r, i) => el("div", { class: "rule-row" }, [
      el("select", { "aria-label": "Kind of rule", on: { change: (e) => { r.kind = e.target.value; } } }, [
        el("option", { value: "different_block", text: "Never in the same block", selected: r.kind === "different_block" }),
        el("option", { value: "same_block", text: "Always in the same block", selected: r.kind === "same_block" })]),
      coursePicker(r.courses, (v) => { r.courses = v; }),
      text(r.note, (v) => { r.note = v; }, { placeholder: "Why (optional)", "aria-label": "Why" }),
      removeBtn(() => { rules.splice(i, 1); drawRulesList(); }, "rule")])));
    drawRulesList();
    const dutyList = el("div", { class: "edit-cards" });
    const drawDuties = () => dutyList.replaceChildren(...duties.map((d, i) => el("div", { class: "edit-card flat" }, el("div", { class: "edit-grid" }, [
      labelled("Name", text(d.name, (v) => { d.name = v; })),
      labelled("People a block", num(d.per_block, 0, 20, (v) => { d.per_block = v; }, "People a block")),
      labelled("Most blocks a person", num(d.max_per_person, 0, S().blocks.length, (v) => { d.max_per_person = v; }, "Most a person")),
      labelled("Room", el("select", { on: { change: (e) => { d.room = e.target.value; } } }, [el("option", { value: "", text: "None" }), ...S().rooms.map((r) => el("option", { value: r.id, text: r.name, selected: r.id === d.room }))]), "Kept for it while it runs"),
      el("div", { class: "wide" }, labelled("In", picks(S().blocks, d.blocks, "Blocks", (v) => { d.blocks = v; }, blockText), "Empty means every block")),
      el("div", { class: "wide" }, labelled("Who can supervise", picks(S().teachers, d.staff, "Who can supervise", (v) => { d.staff = v; }))),
      el("div", { class: "wide" }, removeBtn(() => { duties.splice(i, 1); drawDuties(); }, d.name)),
    ]))));
    drawDuties();
    const pins = S().pins;
    view.replaceChildren(...[flashNode(),
      sheet("Rules between courses", "For what blocks and rooms can't say: two courses most of the same students take (never together), a pair of semester courses that share a block (always together), Biology and Chemistry labs that share setup.", [ruleList,
        el("button", { type: "button", class: "control", text: "Add a rule", on: { click: () => { rules.push({ kind: "different_block", courses: [], note: "" }); drawRulesList(); } } }),
        saveBar(() => ({ rules: rules.filter((r) => r.courses.length >= 2) }), "Save rules")]),
      sheet("Study hall and other supervision", "Supervision the schedule has to cover. Supervisors aren't given a class at the same time.", [dutyList,
        el("button", { type: "button", class: "control", text: "Add supervision", on: { click: () => { duties.push({ id: "", name: "Study hall", per_block: 1, blocks: [], staff: [], max_per_person: 2, room: "" }); drawDuties(); } } }),
        saveBar(() => ({ duties }), "Save supervision")]),
      sheet("Building", null, [
        el("div", { class: "edit-grid" }, [
          labelled("Time to spend", num(opts.time_limit, 10, D.max_time, (v) => { opts.time_limit = v; }, "Seconds"), "Seconds, up to " + D.max_time + ". Longer can find a better schedule for a big school."),
          el("label", { class: "check wide" }, [el("input", { type: "checkbox", checked: opts.seniors_first, on: { change: (e) => { opts.seniors_first = e.target.checked; } } }),
            " Older students first when not everyone can have everything"]),
          el("div", { class: "wide" }, labelled("4-year plans that count", picks([{ id: "approved", name: "Approved" }, { id: "submitted", name: "Sent to an advisor" }, { id: "draft", name: "Drafts" }],
            opts.plan_statuses, "Plans that count", (v) => { opts.plan_statuses = v; }))),
        ]),
        saveBar(() => ({ options: opts }), "Save")]),
      sheet("Pinned sections", pins.length ? "These stay where they are in the next build." : "None. Pin sections from a build to keep them put and rework the rest.", pins.length ? [
        el("ul", { class: "plain" }, pins.map((p) => el("li", { text: cname(p.course) + " section " + p.section + ": " + [p.block ? bname(p.block) : "", p.teacher ? tname(p.teacher) : "", p.room ? rname(p.room) : ""].filter(Boolean).join(", ") }))),
        saveBar(() => ({ pins: [] }), "Unpin all")] : null),
    ].filter(Boolean));
  }

  // --- Students and requests ---------------------------------------------------------------

  function requestsEditor(reqs, onChange) {
    let cur = clone(reqs || []);
    const box = el("div", { class: "req-editor" });
    const changed = () => onChange(clone(cur));
    const draw = () => {
      box.replaceChildren(...cur.map((r, i) => el("div", { class: "req-line" }, [
        el("span", { class: "req-course", text: cname(r.course) }),
        el("label", { class: "check small" }, [el("input", { type: "checkbox", checked: r.required, on: { change: (e) => { r.required = e.target.checked; changed(); } } }), " Required"]),
        el("span", { class: "small muted", text: "or else" }),
        coursePicker(r.alternates, (v) => { r.alternates = v; changed(); }, "Add an alternate…"),
        removeBtn(() => { cur.splice(i, 1); changed(); draw(); }, cname(r.course))])),
      el("select", { "aria-label": "Add a request", on: { change: (e) => { if (e.target.value) { cur.push({ course: e.target.value, required: true, alternates: [] }); changed(); draw(); } } } },
        [el("option", { value: "", text: "Add a course…" }), ...S().courses.filter((c) => !cur.some((r) => r.course === c.id)).map((c) => el("option", { value: c.id, text: c.name + " (" + c.code + ")" }))]));
    };
    draw();
    return box;
  }

  const stState = { q: "", grade: "", show: "" };
  function drawStudents(focus) {
    setHead("Students", "Scheduler · " + D.year);
    const msg = msgLine();
    const unknownBox = el("div");
    const showUnknown = (out) => {
      flash = "";
      say(msg, out.message || "Done.", "ok");
      unknownBox.replaceChildren((out.unknown || []).length ? el("div", { class: "status error" }, [
        "Not matched to a course (add the course, or its code in the information system, on Courses): ",
        out.unknown.map((u) => u.course + " (" + u.students + ")").join(", ")]) : "");
    };
    const act = (path, body, label) => async (e) => {
      const done = busy(e.target, label);
      try { const out = await send(path, body || {}); drawTable(); showUnknown(out); }
      catch (err) { say(msg, err.message, "error"); } finally { done(); }
    };
    const kind = el("select", { "aria-label": "What the file holds" }, [el("option", { value: "incoming", text: "Incoming students (a list of students)" }),
      el("option", { value: "students", text: "Current students (a list of students)" }), el("option", { value: "requests", text: "Course requests (a row per request)" })]);
    const file = el("input", { type: "file", accept: ".csv,.txt,text/csv", "aria-label": "CSV file" });
    file.addEventListener("change", async () => {
      const f = file.files[0];
      if (!f) return;
      say(msg, "Reading " + f.name + "…");
      try {
        const out = await send("/api/scheduler/students/import", { csv: await f.text(), incoming: kind.value === "incoming" });
        drawTable(); showUnknown(out);
        if (out.columns) msg.append(" Columns used: " + Object.values(out.columns).join(", ") + ".");
      } catch (err) { say(msg, err.message, "error"); }
      file.value = "";
    });
    const tools = sheet("Bring students in", "From approved 4-year plans (requests come with them), from a file exported from the school's information system (incoming students who aren't in Canvas yet, or requests made there), or one at a time.", [
      el("div", { class: "sched-row" }, [
        el("button", { type: "button", class: "control primary", text: "Bring in 4-year plans for " + D.year, on: { click: act("/api/scheduler/students/from-plans", {}, "Reading plans…") } }),
        el("a", { class: "control", href: "#student/new", text: "Add a student" }),
        S().templates.length ? el("button", { type: "button", class: "control", text: "Give students with no requests their grade's usual courses", on: { click: act("/api/scheduler/students/templates", {}, "Filling in…") } }) : null,
        D.blackbaud ? el("button", { type: "button", class: "control", text: "Fill in IDs and codes from Blackbaud", title: "Teachers' emails and courses' Blackbaud codes from this year's Blackbaud classes, and students' IDs from Canvas. Only empty fields are filled.", on: { click: act("/api/scheduler/from-blackbaud", {}, "Reading Blackbaud…") } }) : null]),
      el("div", { class: "sched-row import-row" }, [el("span", { text: "Import a CSV file:" }), kind, file]),
      el("p", { class: "hint", text: "Columns are found by name: an ID (host ID, student ID), first and last name or name, email, grade, and for requests the course code or name, with alternate and priority columns if the file has them." }),
      msg, unknownBox]);
    const find = el("input", { type: "search", placeholder: "Find a student", "aria-label": "Find a student", value: stState.q });
    const grade = el("select", { "aria-label": "Grade" }, [el("option", { value: "", text: "Every grade" }), ...[9, 10, 11, 12].map((g) => el("option", { value: String(g), text: "Grade " + g }))]);
    grade.value = stState.grade;
    const show = el("select", { "aria-label": "Show" }, [["", "Everyone"], ["none", "No requests yet"], ["incoming", "Incoming"], ["plan", "From 4-year plans"], ["import", "From a file"], ["manual", "Added here"]].map(([v, t]) => el("option", { value: v, text: t })));
    show.value = stState.show;
    const table = el("div");
    const drawTable = () => {
      stState.q = find.value; stState.grade = grade.value; stState.show = show.value;
      const t = find.value.trim().toLowerCase();
      const rows = D.students.filter((s) => (!t || s.name.toLowerCase().includes(t) || (s.host_id || "").includes(t))
        && (!grade.value || String(s.grade) === grade.value)
        && (!show.value || (show.value === "none" ? !s.requests.length : show.value === "incoming" ? s.incoming : s.source === show.value)))
        .sort((a, b) => (b.grade - a.grade) || a.name.localeCompare(b.name));
      table.replaceChildren(el("p", { class: "req-count", text: plural(rows.length, "student") }), rows.length ? el("div", { class: "table-wrap" }, el("table", { class: "sched-t", "data-sort": "sched-students" }, [
        el("thead", {}, el("tr", {}, ["Student", "Grade", "From", "Requests"].map((x) => el("th", { scope: "col", text: x })))),
        el("tbody", {}, rows.map((s) => el("tr", {}, [
          el("th", { scope: "row" }, el("a", { href: "#student/" + encodeURIComponent(s.id), text: s.name })),
          el("td", { class: "num", text: s.grade ? String(s.grade) : "" }),
          el("td", {}, [el("span", { class: "kind-tag", text: { plan: "4-year plan", import: "File", manual: "Added here" }[s.source] || s.source }), s.incoming ? el("span", { class: "kind-tag new-tag", text: "Incoming" }) : null]),
          el("td", { class: "small" }, s.requests.length ? s.requests.map((r, i) => [i ? ", " : "", el("span", { class: r.required ? "" : "muted", text: ccode(r.course) }), r.alternates.length ? el("span", { class: "muted", text: " (or " + r.alternates.map(ccode).join(", ") + ")" }) : null]).flat()
            : el("span", { class: "issue-warn", text: "None yet" }))])))])) : el("p", { class: "empty", text: D.students.length ? "Nothing matches." : "No students yet." }));
    };
    [find, grade, show].forEach((x) => x.addEventListener(x === find ? "input" : "change", drawTable));
    drawTable();
    const templates = clone(S().templates);
    const tplBox = el("div");
    const drawTpl = () => tplBox.replaceChildren(...[9, 10, 11, 12].map((g) => {
      let t = templates.find((x) => x.grade === g);
      return el("div", { class: "tpl-row" }, [el("strong", { text: "Grade " + g }), requestsEditor(t ? t.requests : [], (v) => {
        t = templates.find((x) => x.grade === g);
        if (t) t.requests = v; else templates.push({ grade: g, requests: v });
      })]);
    }));
    drawTpl();
    view.replaceChildren(...[flashNode(), tools,
      el("section", { class: "sheet" }, [el("div", { class: "tools req-tools" }, [el("div", { class: "search" }, find), grade, show]), table]),
      el("details", { class: "sheet pad" }, [el("summary", { class: "sheet-h", text: "Each grade's usual courses" }),
        el("p", { class: "muted", text: "For incoming students who haven't made requests yet: the courses most students in their grade take." }), tplBox,
        saveBar(() => ({ templates }), "Save usual courses")]),
      el("div", { class: "form-foot" }, el("button", { type: "button", class: "control danger-quiet", text: "Remove every student", on: { click: async (e) => {
        if (!confirm("Remove all " + D.students.length + " students and their requests for " + D.year + "? 4-year plans aren't touched.")) return;
        await act("/api/scheduler/students/delete", { all: true }, "Removing…")(e);
      } } })),
    ].filter(Boolean));
  }

  function drawStudent(id) {
    const s = id === "new" ? { id: "", name: "", first_name: "", last_name: "", email: "", host_id: "", grade: 9, source: "manual", incoming: true, requests: [], unavailable: [], note: "" }
      : clone(D.students.find((x) => x.id === id) || {});
    if (id !== "new" && !s.id) { view.replaceChildren(status("error", "That student isn't here any more."), el("a", { href: "#students", text: "Back to students" })); return; }
    setHead(s.name || "Add a student", "Scheduler · " + D.year);
    const msg = msgLine();
    const save = el("button", { type: "button", class: "control primary", text: "Save", on: { click: async () => {
      const done = busy(save, "Saving…");
      try { await send("/api/scheduler/students", { student: s }); flash = "Saved " + (s.name || "the student") + "."; location.hash = "#students"; }
      catch (e) { say(msg, e.message, "error"); } finally { done(); }
    } } });
    view.replaceChildren(el("p", {}, el("a", { href: "#students", class: "back", text: "← Students" })), sheet(null, s.source === "plan" ? "From their 4-year plan: bringing plans in again replaces these requests." : null, [
      el("div", { class: "edit-grid" }, [
        labelled("Name", text(s.name, (v) => { s.name = v; })),
        labelled("Grade next year", num(s.grade || "", 0, 13, (v) => { s.grade = v; }, "Grade")),
        labelled("First name", text(s.first_name, (v) => { s.first_name = v; })),
        labelled("Last name", text(s.last_name, (v) => { s.last_name = v; })),
        labelled("ID in the information system", text(s.host_id, (v) => { s.host_id = v; }), "For the exports"),
        labelled("Email", text(s.email, (v) => { s.email = v; }, { type: "email" })),
        el("label", { class: "check wide" }, [el("input", { type: "checkbox", checked: s.incoming, on: { change: (e) => { s.incoming = e.target.checked; } } }), " New to the school next year"]),
        el("div", { class: "wide" }, labelled("Can't be in class during", picks(S().blocks, s.unavailable, "Not available", (v) => { s.unavailable = v; }, blockText), "An internship, a class elsewhere, a late start")),
        el("div", { class: "wide" }, labelled("Requests, most important first", requestsEditor(s.requests, (v) => { s.requests = v; }), "Required: a course they need (English, a sequence). Alternates are taken, in order, if the first choice can't fit.")),
        el("div", { class: "wide" }, labelled("Note", text(s.note, (v) => { s.note = v; }))),
      ]),
      el("div", { class: "form-foot" }, [save, msg, s.id ? el("button", { type: "button", class: "control danger-quiet", text: "Remove", on: { click: async () => {
        if (!confirm("Remove " + s.name + " from " + D.year + "'s schedule?")) return;
        try { await send("/api/scheduler/students/delete", { ids: [s.id] }); flash = "Removed."; location.hash = "#students"; } catch (e) { say(msg, e.message, "error"); }
      } } }) : null])]));
  }

  // --- Build ------------------------------------------------------------------------------

  function pct(a, b) { return b ? Math.round(100 * a / b) + "%" : "–"; }
  function drawBuild() {
    setHead("Build", "Scheduler · " + D.year);
    const stops = D.issues.filter((i) => i.level === "stop");
    const msg = msgLine();
    const name = el("input", { type: "text", placeholder: "Build " + (D.runs.length + 1), "aria-label": "Name this build", maxlength: "80" });
    const secs = num(S().options.time_limit, 10, D.max_time, () => {}, "Seconds");
    const go = el("button", { type: "button", class: "control primary", text: "Build the schedule", disabled: stops.length > 0 });
    go.addEventListener("click", async () => {
      const t = Number(secs.value) || S().options.time_limit;
      const done = busy(go, "Building…");
      say(msg, "Building: placing sections, teachers and students together. This takes up to " + t + " seconds.");
      const started = Date.now();
      const prog = window.Insights.progress();
      msg.after(prog.node);
      prog.set(0, t, "Building… up to " + t + " seconds.");
      const tick = setInterval(() => {
        const s = Math.round((Date.now() - started) / 1000);
        prog.set(Math.min(s, t), t, s < t ? "Building… " + s + " of up to " + t + " seconds." : "Finishing up…");
      }, 1000);
      try {
        const out = await send("/api/scheduler/build", { name: name.value, time_limit: t });
        runs[out.run.id] = out.run;
        location.hash = "#run/" + out.run.id;
      } catch (e) { say(msg, e.message, "error"); }
      finally { clearInterval(tick); prog.node.remove(); done(); }
    });
    view.replaceChildren(...[flashNode(),
      sheet("Build a schedule", "Places every section in a block with a teacher, puts each student in sections for as many of their requests as fit, covers study hall, then gives each section a room. Each build is kept, so you can change something and compare.", [
        stops.length ? el("ul", { class: "plain sched-issues" }, stops.map((i) => el("li", { class: "issue-stop", text: i.text }))) : null,
        el("div", { class: "sched-row" }, [labelled("Name", name), labelled("Seconds", secs)]),
        el("div", { class: "form-foot" }, [go, msg])]),
      runsTable(),
    ].filter(Boolean));
  }

  function runsTable() {
    if (!D.runs.length) return sheet("Builds", "None yet.");
    return el("section", { class: "sheet" }, [el("h2", { class: "sheet-h pad-h", text: "Builds" }), el("div", { class: "table-wrap" }, el("table", { class: "sched-t" }, [
      el("thead", {}, el("tr", {}, ["Build", "Requests met", "Everything they asked", "Required not met", "Sections", "When"].map((t) => el("th", { scope: "col", text: t })))),
      el("tbody", {}, D.runs.map((r) => {
        const s = r.stats || {};
        return el("tr", {}, [el("th", { scope: "row" }, [el("a", { href: "#run/" + r.id, text: r.name }), r.chosen ? el("span", { class: "kind-tag chosen-tag", text: "Chosen" }) : null,
          r.status === "infeasible" || r.status === "error" || r.status === "timeout" ? el("span", { class: "kind-tag hot-tag", text: "No schedule" }) : null]),
          el("td", { class: "num", text: s.requests ? pct(s.met + s.alternates, s.requests) + (s.alternates ? " (" + s.alternates + " alternates)" : "") : "" }),
          el("td", { class: "num", text: s.students ? s.students_complete + " of " + s.students : "" }),
          el("td", { class: "num" + (s.unmet_required ? " hot" : ""), text: s.requests ? String(s.unmet_required) : "" }),
          el("td", { class: "num", text: s.sections ? String(s.sections) : "" }),
          el("td", { class: "small", text: shortDate(r.at) + " · " + r.by })]);
      }))]))]);
  }

  // --- One build ---------------------------------------------------------------------------

  async function drawRun(id, sub, seq) {
    let r = runs[id];
    if (!r) {
      view.replaceChildren(status("", "Loading the build…"));
      try { r = runs[id] = await api("/api/scheduler/runs/" + encodeURIComponent(id)); }
      catch (e) { view.replaceChildren(status("error", e.message), el("a", { href: "#build", text: "Back to builds" })); return; }
      if (seq !== routeSeq) return;
    }
    const res = r.result || {};
    setHead(r.name, "Scheduler · " + r.year + " · built " + shortDate(r.at) + " by " + r.by);
    const head = [el("p", {}, el("a", { href: "#build", class: "back", text: "← Builds" }))];
    if (!(res.sections || []).length) {
      view.replaceChildren(...head, sheet("No schedule", res.message || "", (res.reasons || []).length ? el("ul", {}, res.reasons.map((x) => el("li", { text: x }))) : null), runActions(r));
      return;
    }
    const st = res.stats;
    const subs = [["grid", "By teacher"], ["rooms", "By room"], ["students", "Students"], ["unmet", "Not met (" + st.unmet + ")"], ["sections", "Sections"]];
    const cur = (subs.find((x) => x[0] === sub) || subs[0])[0];
    head.push(el("p", { class: "muted", text: res.message + " " + (st.seconds ? "Took " + Math.round(st.seconds) + " seconds." : "") }),
      el("div", { class: "figures" }, [fig(pct(st.met + st.alternates, st.requests), "of requests met"), fig(st.students_complete + " of " + st.students, "students got everything"),
        fig(st.unmet_required, "required not met", st.unmet_required > 0), fig(st.alternates, "alternates used"), fig(st.sections, "sections"), fig(st.average_size, "average size")]),
      (res.warnings || []).length ? el("ul", { class: "plain sched-issues" }, res.warnings.map((w) => el("li", { class: "issue-warn", text: w }))) : null,
      el("nav", { class: "views sub-views", "aria-label": "Views of this build" }, subs.map(([k, t]) => el("a", { href: "#run/" + id + "/" + k, "aria-current": k === cur ? "page" : null, text: t }))));
    const body = cur === "rooms" ? roomGrid(res) : cur === "students" ? studentList(r) : cur === "unmet" ? unmetList(r) : cur === "sections" ? sectionList(res) : teacherGrid(res);
    view.replaceChildren(...[flashNode(), ...head, body, runActions(r)].filter(Boolean));
  }

  function secLabel(s) {
    return el("div", { class: "cell-sec" + (s.size > s.capacity ? " over" : "") }, [el("strong", { text: s.name }), s.term !== "Y" ? el("span", { class: "muted small", text: " " + s.term }) : null,
      el("span", { class: "small muted", text: [s.room_name || "", s.size + "/" + s.capacity].filter(Boolean).join(" · ") })]);
  }
  function gridTable(rowsHead, rows, cellFor) {
    const blocks = S().blocks;
    return el("section", { class: "sheet" }, el("div", { class: "table-wrap" }, el("table", { class: "sched-grid" }, [
      el("thead", {}, el("tr", {}, [el("th", { scope: "col", text: rowsHead }), ...blocks.map((b) => el("th", { scope: "col" }, [b.name, b.day ? el("span", { class: "muted small", text: " " + b.day }) : null]))])),
      el("tbody", {}, rows.map((row) => el("tr", {}, [el("th", { scope: "row", text: row.name }), ...blocks.map((b) => el("td", {}, cellFor(row, b.id)))])))])));
  }
  function teacherGrid(res) {
    const by = {};
    res.sections.forEach((s) => { ((by[s.teacher] = by[s.teacher] || {})[s.block] = by[s.teacher][s.block] || []).push(s); });
    const duty = {};
    (res.duties || []).forEach((d) => d.staff.forEach((t) => { ((duty[t] = duty[t] || {})[d.block] = duty[t][d.block] || []).push(d.name); }));
    const teachers = S().teachers.filter((t) => by[t.id] || duty[t.id]).map((t) => ({ id: t.id, name: t.name }));
    return gridTable("Teacher", teachers, (t, b) => [...((by[t.id] || {})[b] || []).map(secLabel),
      ...((duty[t.id] || {})[b] || []).map((n) => el("div", { class: "cell-duty", text: n }))]);
  }
  function roomGrid(res) {
    const by = {};
    res.sections.forEach((s) => { ((by[s.room || "none"] = by[s.room || "none"] || {})[s.block] = by[s.room || "none"][s.block] || []).push(s); });
    const rows = S().rooms.map((r) => ({ id: r.id, name: r.name }));
    if (by.none) rows.push({ id: "none", name: "No room" });
    const duty = {};
    S().duties.forEach((d) => { if (d.room) (res.duties || []).filter((x) => x.duty === d.id).forEach((x) => { (duty[d.room] = duty[d.room] || {})[x.block] = d.name; }); });
    return gridTable("Room", rows, (r, b) => [...((by[r.id] || {})[b] || []).map((s) => el("div", { class: "cell-sec" }, [el("strong", { text: s.name }), el("span", { class: "small muted", text: s.teacher_name + " · " + s.size })])),
      (duty[r.id] || {})[b] ? el("div", { class: "cell-duty", text: duty[r.id][b] }) : null]);
  }
  function studentList(r) {
    const res = r.result;
    const secs = byId(res.sections);
    const find = el("input", { type: "search", placeholder: "Find a student", "aria-label": "Find a student" });
    const only = el("select", { "aria-label": "Show" }, [["", "Everyone"], ["unmet", "Missing a request"], ["alt", "Given an alternate"]].map(([v, t]) => el("option", { value: v, text: t })));
    const box = el("div");
    const names = r.students || {};
    const ids = Object.keys(res.students).sort((a, b) => ((names[b] || {}).grade || 0) - ((names[a] || {}).grade || 0) || ((names[a] || {}).name || a).localeCompare((names[b] || {}).name || b));
    const draw = () => {
      const t = find.value.trim().toLowerCase();
      const rows = ids.filter((sid) => (!t || ((names[sid] || {}).name || sid).toLowerCase().includes(t))
        && (!only.value || (only.value === "unmet" ? res.students[sid].unmet.length : res.students[sid].alternates.length)));
      box.replaceChildren(el("p", { class: "req-count", text: plural(rows.length, "student") }), el("div", { class: "table-wrap" }, el("table", { class: "sched-grid students-grid", "data-sort": "sched-run-students", "data-find": "Find a student" }, [
        el("thead", {}, el("tr", {}, [el("th", { scope: "col", text: "Student" }), ...S().blocks.map((b) => el("th", { scope: "col", text: b.name })), el("th", { scope: "col", text: "Not met, or an alternate" })])),
        el("tbody", {}, rows.slice(0, 400).map((sid) => {
          const st = res.students[sid];
          const mine = st.sections.map((x) => secs[x]).filter(Boolean);
          return el("tr", {}, [el("th", { scope: "row" }, [(names[sid] || {}).name || sid, (names[sid] || {}).grade ? el("span", { class: "muted small", text: " " + names[sid].grade }) : null]),
            ...S().blocks.map((b) => el("td", { class: "small" }, mine.filter((s) => s.block === b.id).map((s) => el("div", { text: s.name + (s.term !== "Y" ? " (" + s.term + ")" : "") })))),
            el("td", { class: "small" }, [...st.unmet.map((u) => el("div", { class: u.required ? "issue-stop" : "issue-warn", title: u.reason, text: cname(u.course) })),
              ...st.alternates.map((a) => el("div", { class: "muted", text: cname(a.got) + " for " + cname(a.asked) }))])]);
        }))])));
    };
    find.addEventListener("input", draw); only.addEventListener("change", draw);
    draw();
    return el("section", { class: "sheet" }, [el("div", { class: "tools req-tools" }, [el("div", { class: "search" }, find), only]), box]);
  }
  function unmetList(r) {
    const res = r.result;
    const names = r.students || {};
    const by = {};
    Object.entries(res.students).forEach(([sid, st]) => st.unmet.forEach((u) => { (by[u.course] = by[u.course] || []).push({ sid, ...u }); }));
    const courses = Object.keys(by).sort((a, b) => by[b].length - by[a].length);
    if (!courses.length) return sheet("Every request met", "Every student got every course they asked for, or an alternate they listed.");
    return el("div", {}, courses.map((c) => sheet(cname(c) + " · " + plural(by[c].length, "student"), null, el("ul", { class: "plain unmet-list" }, by[c].map((u) => el("li", {}, [
      el("strong", { text: (names[u.sid] || {}).name || u.sid }), u.required ? el("span", { class: "kind-tag hot-tag", text: "Required" }) : null,
      el("span", { class: "muted small", text: " " + u.reason })]))))));
  }
  function sectionList(res) {
    return el("section", { class: "sheet" }, el("div", { class: "table-wrap" }, el("table", { class: "sched-t" }, [
      el("thead", {}, el("tr", {}, ["Section", "Block", "Teacher", "Room", "Students", "Runs"].map((t) => el("th", { scope: "col", text: t })))),
      el("tbody", {}, res.sections.map((s) => el("tr", { class: s.size > s.capacity ? "over" : "" }, [el("th", { scope: "row", text: s.name + " " + s.n }), el("td", { text: bname(s.block) }),
        el("td", { text: s.teacher_name }), el("td", { text: s.room_name || "" }), el("td", { class: "num", text: s.size + " of " + s.capacity }), el("td", { text: TERMS[s.term] || s.term })])))])));
  }

  function runActions(r) {
    const msg = msgLine();
    const base = "/api/scheduler/runs/" + encodeURIComponent(r.id);
    const rename = text(r.name, () => {}, { "aria-label": "Name", maxlength: "80" });
    const has = ((r.result || {}).sections || []).length;
    const doIt = (path, body, after) => async (e) => {
      const done = busy(e.target, "Saving…");
      try { const out = await send(path, body || {}); if (out.run) runs[r.id] = out.run; say(msg, out.message || "Saved.", "ok"); if (after) after(out); }
      catch (err) { say(msg, err.message, "error"); } finally { done(); }
    };
    return sheet("This build", null, [
      has ? el("div", { class: "sched-row" }, [el("span", { text: "Download for the information system:" }),
        el("a", { class: "control", href: base + "/export/sections.csv", download: "", text: "Sections" }),
        el("a", { class: "control", href: base + "/export/enrollments.csv", download: "", text: "Student enrollments" }),
        el("a", { class: "control quiet", href: base + "/export/grid.csv", download: "", text: "Master grid" })]) : null,
      has ? el("p", { class: "hint", text: "Column names follow the Export tab. Import sections first, then enrollments." }) : null,
      ...(has ? bbCheck(r.id) : []),
      el("div", { class: "sched-row" }, [
        has ? el("button", { type: "button", class: "control" + (r.chosen ? "" : " primary"), text: r.chosen ? "Chosen for " + r.year : "Choose this build", on: { click: doIt(base + "/update", { chosen: !r.chosen }, () => route()) } }) : null,
        has ? el("button", { type: "button", class: "control", text: "Pin these sections for the next build", title: "Keep every section's block, teacher and room; then change something and build again", on: { click: doIt(base + "/pin", {}) } }) : null,
        rename, el("button", { type: "button", class: "control quiet", text: "Rename", on: { click: doIt(base + "/update", { name: rename.value }, () => route()) } }),
        el("button", { type: "button", class: "control danger-quiet", text: "Delete", on: { click: async (e) => {
          if (!confirm("Delete " + r.name + "?")) return;
          await doIt(base + "/delete", {}, () => { delete runs[r.id]; flash = "Deleted."; location.hash = "#build"; })(e);
        } } })]),
      msg]);
  }

  // Will this build's files import into Blackbaud? (scheduler.py blackbaud_check)
  function bbCheck(runId) {
    const out = el("div", { "aria-live": "polite" });
    const btn = el("button", { type: "button", class: "control", text: "Ready for Blackbaud?", title: "Check the files against what Blackbaud's Data import needs (read only)" });
    btn.addEventListener("click", async () => {
      const done = busy(btn, "Checking…");
      try {
        const r = await api("/api/scheduler/runs/" + encodeURIComponent(runId) + "/blackbaud-check");
        out.replaceChildren(
          el("p", { class: "status " + (r.errors ? "error" : "ok"), role: "status", text: r.errors
            ? plural(r.errors, "thing") + " to fix before importing" + (r.warnings ? ", and " + plural(r.warnings, "thing") + " to check" : "") + "."
            : "Ready to import" + (r.warnings ? ", with " + plural(r.warnings, "thing") + " to check" : "") + ": " + plural(r.sections, "section") + ", " + plural(r.students, "student") + "." }),
          r.problems.length ? el("ul", { class: "bb-check" }, r.problems.map((p) => el("li", { class: p.level }, [
            el("strong", { text: p.level === "error" ? "Fix: " : "Check: " }), p.text,
            p.items.length ? el("span", { class: "muted", text: " " + p.items.join(", ") + (p.more ? " and " + p.more + " more" : "") }) : null]))) : null,
          el("p", { class: "hint", text: r.checked_blackbaud ? "Names were checked against Blackbaud (read only)." : "Connect Blackbaud to also check the school year, level, terms and course codes against it." }));
      } catch (e) { out.replaceChildren(el("p", { class: "status error", text: e.message })); }
      done();
    });
    return [btn, out];
  }

  // --- Export -------------------------------------------------------------------------------

  function drawExport() {
    setHead("Export", "Scheduler · " + D.year);
    const ex = clone(S().export);
    const LABELS = { sections: "Sections", enrollments: "Student enrollments", requests: "Course requests" };
    const editors = Object.keys(D.fields).map((kind) => {
      const cols = ex.columns[kind];
      const body = el("tbody");
      const draw = () => body.replaceChildren(...cols.map((c, i) => el("tr", {}, [
        el("td", {}, text(c.header, (v) => { c.header = v; }, { "aria-label": "Column name" })),
        el("td", {}, el("select", { "aria-label": "What goes in it", on: { change: (e) => { c.field = e.target.value; draw(); } } },
          Object.entries(D.fields[kind]).map(([k, v]) => el("option", { value: k, text: v, selected: k === c.field })))),
        el("td", {}, c.field === "fixed" ? text(c.value, (v) => { c.value = v; }, { "aria-label": "Text", placeholder: "Same in every row" }) : null),
        el("td", { class: "nowrap" }, [i ? el("button", { type: "button", class: "control quiet small", "aria-label": "Move up", text: "↑", on: { click: () => { cols.splice(i - 1, 0, cols.splice(i, 1)[0]); draw(); } } }) : null,
          removeBtn(() => { cols.splice(i, 1); draw(); }, c.header)])])));
      draw();
      // Blackbaud's Data import layouts for this file, in a click.
      const layouts = Object.entries(D.bb_layouts || {}).filter(([, l]) => l.kind === kind);
      const useLayout = layouts.map(([key, l]) => el("button", { type: "button", class: "control quiet", text: "Use Blackbaud's “" + l.name + "”",
        on: { click: () => { cols.splice(0, cols.length, ...l.columns.map(([h, f]) => ({ header: h, field: f, value: "" }))); draw(); } } }));
      return el("details", { class: "sheet pad", open: kind !== "requests" && !!layouts.length }, [el("summary", { class: "sheet-h", text: LABELS[kind] + " columns" }),
        layouts.length ? el("div", { class: "sched-row" }, useLayout) : null,
        el("div", { class: "table-wrap" }, el("table", { class: "sched-t edit-t" }, [el("thead", {}, el("tr", {}, ["Column name in the file", "What goes in it"].map((t) => el("th", { scope: "col", text: t })).concat(
          el("th", { scope: "col" }, el("span", { class: "visually-hidden", text: "Text" })), el("th", { scope: "col" }, el("span", { class: "visually-hidden", text: "Order" }))))), body])),
        el("button", { type: "button", class: "control", text: "Add a column", on: { click: () => { cols.push({ header: "", field: Object.keys(D.fields[kind])[0], value: "" }); draw(); } } })]);
    });
    const chosen = D.runs.find((r) => r.chosen);
    view.replaceChildren(...[flashNode(),
      sheet("Course requests", "Every student's requests (alternates after the course they stand in for), for the information system's course request import. No build needed.", [
        el("a", { class: "control primary", href: "/api/scheduler/export/requests.csv" + q(), download: "", text: "Download course requests" })]),
      sheet("Schedules", chosen ? "From the chosen build, " + chosen.name + "." : "Choose a build on the Build tab, or download from any build's page.", chosen ? el("div", { class: "sched-row" }, [
        el("a", { class: "control", href: "/api/scheduler/runs/" + chosen.id + "/export/sections.csv", download: "", text: "Sections" }),
        el("a", { class: "control", href: "/api/scheduler/runs/" + chosen.id + "/export/enrollments.csv", download: "", text: "Student enrollments" }),
        el("a", { class: "control quiet", href: "/api/scheduler/runs/" + chosen.id + "/export/grid.csv", download: "", text: "Master grid" }),
        ...bbCheck(chosen.id)]) : null),
      sheet("How the files are laid out", "Match these to the import templates in the school's information system. Changes apply to every download.", [
        el("div", { class: "edit-grid" }, [
          labelled("School year", text(ex.school_year, (v) => { ex.school_year = v; })),
          labelled("School level", text(ex.level, (v) => { ex.level = v; })),
          labelled("Full-year term name", text(ex.terms.Y, (v) => { ex.terms.Y = v; })),
          labelled("Semester 1 term name", text(ex.terms.S1, (v) => { ex.terms.S1 = v; })),
          labelled("Semester 2 term name", text(ex.terms.S2, (v) => { ex.terms.S2 = v; })),
          labelled("A full-year enrollment is a row for each of", text(ex.year_terms.join(", "), (v) => { ex.year_terms = v.split(",").map((x) => x.trim()).filter(Boolean); }), "Comma-separated; empty for one row"),
          labelled("Section identifier", text(ex.section_format, (v) => { ex.section_format = v; }), "{code} and {n} (the section number), e.g. {code}-{n}"),
          labelled("Schedule set", text(ex.schedule_set || "", (v) => { ex.schedule_set = v; }), "Blackbaud's schedule set, for the layout with blocks"),
        ])]),
      ...editors,
      saveBar(() => ({ export: ex }), "Save export settings"),
    ].filter(Boolean));
  }

  // --- Routing ------------------------------------------------------------------------------

  let routeSeq = 0;
  function yearPicker() {
    const sel = el("select", { "aria-label": "School year", "data-filter": "", on: { change: async (e) => {
      year = e.target.value;
      history.replaceState(null, "", "?year=" + encodeURIComponent(year) + location.hash);
      $("loading").hidden = false; view.hidden = true;
      await load(); route();
    } } }, D.years.map((y) => el("option", { value: y, text: y, selected: y === D.year })));
    return el("label", { class: "year-pick" }, ["Year ", sel]);
  }
  function route() {
    const seq = ++routeSeq;
    const h = location.hash.slice(1);
    const [top, a, b] = h.split("/");
    const tab = top === "run" ? "build" : top === "student" ? "students" : top === "compare" || top === "merge" ? "versions"
      : (TABS.find((t) => t[0] === top) || TABS[0])[0];
    nav.replaceChildren(...TABS.map(([k, t]) => el("a", { href: "#" + k, "aria-current": k === tab ? "page" : null, text: t })));
    nav.hidden = false;
    $("actions").replaceChildren(yearPicker());
    drawDraftBar();
    $("loading").hidden = true; view.hidden = false;
    if (top === "compare") return drawCompare(decodeURIComponent(a || "main"), decodeURIComponent(b || ""), seq);
    if (top === "merge" && a) return drawMerge(decodeURIComponent(a), seq);
    if (tab === "versions") return drawVersions(seq);
    if (top === "run" && a) return drawRun(decodeURIComponent(a), b, seq);
    if (top === "student" && a) return drawStudent(decodeURIComponent(a));
    if (tab === "blocks") return drawBlocks();
    if (tab === "teachers") return drawTeachers();
    if (tab === "courses") return drawCourses(a ? decodeURIComponent(a) : "");
    if (tab === "rules") return drawRules();
    if (tab === "students") return drawStudents();
    if (tab === "build") return drawBuild();
    if (tab === "export") return drawExport();
    return drawOverview();
  }

  // --- Drafts, versions, compare and merge --------------------------------------------------

  const when = (iso) => iso ? new Date(iso).toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }) : "";
  const STATUS = { open: "Open", merged: "Merged", set_aside: "Set aside" };

  function drawDraftBar() {
    const bar = $("draftBar");
    if (!D.draft) { bar.hidden = true; bar.replaceChildren(); return; }
    const d = D.draft;
    bar.hidden = false;
    bar.replaceChildren(el("div", { class: "draft-bar" + (d.status === "open" ? "" : " closed") }, [
      el("span", { class: "draft-flag", text: "Draft" }),
      el("strong", { text: d.name }),
      el("span", { class: "muted small", text: d.status === "open" ? "Changes here don't touch the main schedule." : STATUS[d.status] + ": look, but it can't be changed. Reopen it on Versions." }),
      el("span", { class: "draft-actions" }, [
        el("a", { class: "control quiet", href: "#compare/main/" + encodeURIComponent("draft:" + d.id), text: "Compare with main" }),
        d.status === "open" ? el("a", { class: "control", href: "#merge/" + encodeURIComponent(d.id), text: "Merge into main…" }) : null,
        el("button", { type: "button", class: "control quiet", text: "Back to the main schedule", on: { click: () => workOn("", "#versions") } })])]));
  }

  // The timeline: the main schedule's versions on the top line, each draft on
  // a line of its own branching from where it started, merges joining back,
  // and builds as small squares on the version they were built from. Click
  // two dots (or squares) to compare them.
  const SVG = "http://www.w3.org/2000/svg";
  function svgEl(tag, attrs, children) {
    const n = document.createElementNS(SVG, tag);
    for (const [k, v] of Object.entries(attrs || {})) if (v !== null && v !== undefined) n.setAttribute(k, v);
    for (const c of [].concat(children || [])) if (c) n.append(c);
    return n;
  }
  function timeline(T, onPick) {
    const lanes = [{ key: T.year, label: "Main schedule" }, ...T.drafts.map((d) => ({ key: T.year + "~" + d.id, label: d.name, draft: d }))];
    const laneOf = Object.fromEntries(lanes.map((l, i) => [l.key, i]));
    const vs = T.versions.filter((v) => v.key in laneOf);
    const col = Object.fromEntries(vs.map((v, i) => [v.id, i]));
    const X0 = 150, DX = 34, Y0 = 26, DY = 44;
    const x = (i) => X0 + i * DX, y = (lane) => Y0 + lane * DY;
    const width = X0 + Math.max(vs.length, 1) * DX + 30, height = Y0 + lanes.length * DY + 6;
    const g = [];
    lanes.forEach((l, i) => {
      const mine = vs.filter((v) => v.key === l.key);
      g.push(svgEl("text", { x: 8, y: y(i) + 4, class: "tl-lane" + (l.draft && l.draft.status !== "open" ? " tl-closed" : "") }, [document.createTextNode(l.label.length > 18 ? l.label.slice(0, 17) + "…" : l.label)]));
      if (mine.length) g.push(svgEl("line", { x1: x(col[mine[0].id]), y1: y(i), x2: x(col[mine[mine.length - 1].id]), y2: y(i), class: "tl-line" + (l.draft ? " tl-draft" : "") }));
      if (l.draft && mine.length) {
        const base = l.draft.base in col ? col[l.draft.base] : null;
        if (base !== null) g.push(svgEl("path", { d: `M${x(base)},${y(0)} C${x(base) + 14},${y(0)} ${x(col[mine[0].id]) - 14},${y(i)} ${x(col[mine[0].id])},${y(i)}`, class: "tl-branch" }));
        if (l.draft.status === "merged") {
          const m = vs.find((v) => v.key === T.year && (v.what || []).some((w) => w.indexOf("Merged draft “" + l.draft.name + "”") === 0));
          const last = mine[mine.length - 1];
          if (m) g.push(svgEl("path", { d: `M${x(col[last.id])},${y(i)} C${x(col[last.id]) + 14},${y(i)} ${x(col[m.id]) - 14},${y(0)} ${x(col[m.id])},${y(0)}`, class: "tl-merge" }));
        }
      }
    });
    vs.forEach((v) => {
      const lane = laneOf[v.key];
      const head = T.heads[v.key] === v.id;
      const dot = svgEl("circle", { cx: x(col[v.id]), cy: y(lane), r: head ? 7 : 5.5, class: "tl-dot" + (head ? " tl-head" : "") + (v.kept ? " tl-kept" : ""), tabindex: "0", role: "button",
        "aria-label": "Version of " + when(v.at) + " by " + v.by }, [svgEl("title", {}, [document.createTextNode(when(v.at) + " · " + v.by + "\n" + (v.what || []).join("; ") + (head ? "\n(now)" : ""))])]);
      const pick = () => onPick({ ref: "version:" + v.id, label: "version of " + when(v.at), node: dot });
      dot.addEventListener("click", pick);
      dot.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pick(); } });
      g.push(dot);
    });
    T.builds.forEach((b) => {
      if (!(b.version in col)) return;
      const lane = laneOf[b.space] !== undefined ? laneOf[b.space] : 0;
      const stack = T.builds.filter((o) => o.version === b.version && o.at < b.at).length;
      const sq = svgEl("rect", { x: x(col[b.version]) - 5, y: y(lane) + 11 + stack * 9, width: 10, height: 7, rx: 1.5, class: "tl-build" + (b.chosen ? " tl-chosen" : ""), tabindex: "0", role: "button",
        "aria-label": "Build " + b.name }, [svgEl("title", {}, [document.createTextNode("Build “" + b.name + "” · " + when(b.at) + (b.chosen ? " (chosen)" : ""))])]);
      const pick = () => onPick({ ref: "build:" + b.id, label: "build “" + b.name + "”", node: sq });
      sq.addEventListener("click", pick);
      sq.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pick(); } });
      g.push(sq);
    });
    return svgEl("svg", { viewBox: `0 0 ${width} ${height + 18}`, width, height: height + 18, class: "timeline", role: "img", "aria-label": "Versions, drafts and builds over time" }, g);
  }

  async function drawVersions(seq) {
    setHead("Versions", "Scheduler · " + D.year);
    view.replaceChildren(status("", "Loading versions…"));
    let T;
    try { T = await api("/api/scheduler/versions?year=" + encodeURIComponent(D.year)); } catch (e) { view.replaceChildren(status("error", e.message)); return; }
    if (seq !== routeSeq) return;
    const msg = msgLine();
    // Two picks on the timeline open Compare.
    let picked = null;
    const pickNote = el("p", { class: "muted small", text: "Click a dot (a saved version) or a square (a build), then another, to compare them." });
    const onPick = (p) => {
      if (!picked) { picked = p; p.node.classList.add("tl-picked"); pickNote.textContent = "Comparing " + p.label + " with… click another."; return; }
      location.hash = "#compare/" + encodeURIComponent(picked.ref) + "/" + encodeURIComponent(p.ref);
    };
    const drafts = T.drafts;
    const name = el("input", { type: "text", maxlength: "80", placeholder: "e.g. Chem in Block 3", "aria-label": "Name the draft: what it tries" });
    const from = el("select", { "aria-label": "Start from" }, [el("option", { value: "", text: "The main schedule as it is now" }),
      ...T.versions.filter((v) => v.key === T.year).slice().reverse().slice(1, 30).map((v) => el("option", { value: v.id, text: "The version of " + when(v.at) + " (" + v.by + ")" }))]);
    const make = el("button", { type: "button", class: "control primary", text: "Make a draft", on: { click: async (e) => {
      const done = busy(e.target, "Making…");
      try {
        const out = await api("/api/scheduler/drafts", { year: D.year, name: name.value, from: from.value });
        flash = out.message;
        await workOn(out.draft.id, "#overview");
      } catch (err) { say(msg, err.message, "error"); done(); }
    } } });
    const draftRow = (d) => {
      const act = (body, label) => async (e) => {
        const done = busy(e.target, label);
        try { await api("/api/scheduler/drafts/" + encodeURIComponent(d.id), body); route(); } catch (err) { say(msg, err.message, "error"); done(); }
      };
      return el("tr", { class: d.id === draft ? "current-draft" : null }, [
        el("th", { scope: "row" }, [d.name, d.id === draft ? el("span", { class: "kind-tag chosen-tag", text: "Working on it" }) : null]),
        el("td", { text: STATUS[d.status] + (d.merged_at ? " " + when(d.merged_at) : "") }),
        el("td", { class: "small", text: when(d.at) + " · " + d.by }),
        el("td", {}, el("div", { class: "sched-row tight" }, [
          d.id === draft ? null : el("button", { type: "button", class: "control", text: d.status === "open" ? "Work on it" : "Look at it", on: { click: () => workOn(d.id, "#overview") } }),
          el("a", { class: "control quiet", href: "#compare/main/" + encodeURIComponent("draft:" + d.id), text: "Compare with main" }),
          d.status === "open" ? el("a", { class: "control quiet", href: "#merge/" + encodeURIComponent(d.id), text: "Merge…" }) : null,
          d.status === "open" ? el("button", { type: "button", class: "control quiet", text: "Set aside", on: { click: act({ status: "set_aside" }, "…") } })
            : el("button", { type: "button", class: "control quiet", text: "Reopen", on: { click: act({ status: "open" }, "…") } })]))]);
    };
    const here = draft ? T.year + "~" + draft : T.year;
    const mine = T.versions.filter((v) => v.key === here).slice().reverse();
    const vRow = (v, i) => el("tr", {}, [
      el("td", { class: "small", text: when(v.at) }), el("td", { text: v.by }),
      el("td", { text: (v.what || []).join("; ") }),
      el("td", { class: "small muted", text: (v.counts.courses || 0) + " courses · " + (v.counts.sections || 0) + " sections · " + (v.counts.students || 0) + " students" }),
      el("td", {}, i === 0 ? el("span", { class: "kind-tag chosen-tag", text: "Now" }) : el("div", { class: "sched-row tight" }, [
        el("a", { class: "control quiet", href: "#compare/" + encodeURIComponent("version:" + v.id) + "/" + encodeURIComponent(draft ? "draft:" + draft : "main"), text: "Compare with now" }),
        D.draft && D.draft.status !== "open" ? null : el("button", { type: "button", class: "control quiet", text: "Restore", on: { click: async (e) => {
          if (!window.confirm("Make this version the current one? What's there now is kept as a version too, so this can be undone.")) return;
          const done = busy(e.target, "Restoring…");
          try { const out = await send("/api/scheduler/versions/" + encodeURIComponent(v.id) + "/restore", {}); flash = out.message; location.hash = "#overview"; route(); }
          catch (err) { say(msg, err.message, "error"); done(); }
        } } })]))]);
    view.replaceChildren(...[flashNode(),
      sheet("Timeline", null, !T.versions.length ? [el("p", { class: "muted", text: "Nothing saved yet. Every save from now on keeps a version here, along with drafts and builds, so you can compare any two or go back." })] : [el("div", { class: "timeline-wrap" }, timeline(T, onPick)),
        el("p", { class: "legend small muted" }, [el("span", { class: "lg lg-dot" }), " a saved version  ", el("span", { class: "lg lg-head" }), " where it is now  ",
          el("span", { class: "lg lg-build" }), " a build  ", el("span", { class: "lg lg-chosen" }), " the chosen build  ", el("span", { class: "lg lg-branch" }), " a draft, and its merge back"]),
        pickNote]),
      sheet("Drafts", "A draft is a copy of the year to try something in: change anything, build, compare, then merge what works back into the main schedule. A few people can each keep one.", [
        drafts.length ? el("div", { class: "table-wrap" }, el("table", { class: "sched-t" }, [
          el("thead", {}, el("tr", {}, ["Draft", "", "Made", ""].map((t) => el("th", { scope: "col", text: t })))),
          el("tbody", {}, drafts.map(draftRow))])) : el("p", { class: "muted", text: "No drafts yet." }),
        el("div", { class: "sched-row" }, [labelled("New draft", name), labelled("Start from", from), make]), msg]),
      sheet("History" + (D.draft ? " of “" + D.draft.name + "”" : " of the main schedule"), "Every save keeps a version (a few minutes of one person's changes are one version). Restoring one keeps what's there now as a version too.", [
        mine.length ? el("div", { class: "table-wrap" }, el("table", { class: "sched-t" }, [
          el("thead", {}, el("tr", {}, ["When", "Who", "What changed", "Then", ""].map((t) => el("th", { scope: "col", text: t })))),
          el("tbody", {}, mine.map(vRow))])) : el("p", { class: "muted", text: "Nothing saved yet." })]),
    ].filter(Boolean));
  }

  function refOptions(T) {
    const opts = [["main", "Main schedule (now)"], ...T.drafts.map((d) => ["draft:" + d.id, "Draft “" + d.name + "” (now)"]),
      ...T.builds.slice().reverse().map((b) => ["build:" + b.id, "Build “" + b.name + "”" + (b.space !== T.year ? " (draft)" : "") + " · " + when(b.at)]),
      ...T.versions.slice().reverse().slice(0, 40).map((v) => ["version:" + v.id, (v.key === T.year ? "Main" : "Draft") + " version · " + when(v.at) + " · " + v.by])];
    return opts;
  }

  async function drawCompare(a, b, seq) {
    setHead("Compare", "Scheduler · " + D.year);
    view.replaceChildren(status("", "Comparing…"));
    let T, C;
    try {
      T = await api("/api/scheduler/versions?year=" + encodeURIComponent(D.year));
      if (!b) b = draft ? "draft:" + draft : (T.drafts.find((d) => d.status === "open") ? "draft:" + T.drafts.find((d) => d.status === "open").id : "main");
      C = await api("/api/scheduler/compare?year=" + encodeURIComponent(D.year) + "&a=" + encodeURIComponent(a) + "&b=" + encodeURIComponent(b));
    } catch (e) { view.replaceChildren(status("error", e.message)); return; }
    if (seq !== routeSeq) return;
    const opts = refOptions(T);
    const pick = (cur, onChange) => {
      const sel = el("select", {}, opts.map(([v, t]) => el("option", { value: v, text: t, selected: v === cur })));
      if (!opts.some(([v]) => v === cur)) sel.prepend(el("option", { value: cur, text: cur, selected: true }));
      sel.addEventListener("change", () => onChange(sel.value));
      return sel;
    };
    const go = (na, nb) => { location.hash = "#compare/" + encodeURIComponent(na) + "/" + encodeURIComponent(nb); };
    const head = sheet("Compare", null, el("div", { class: "sched-row compare-pick" }, [
      labelled("From", pick(a, (v) => go(v, b))), el("button", { type: "button", class: "control quiet", text: "⇄", title: "Swap", on: { click: () => go(b, a) } }),
      labelled("To", pick(b, (v) => go(a, v)))]));
    const parts = [head];
    const ch = C.changes;
    if (ch === null) parts.push(sheet("Setup", "One of these builds was made before versions were kept, so its setup can't be shown."));
    else {
      const groups = {};
      ch.forEach((r) => { (groups[r.part_label] = groups[r.part_label] || []).push(r); });
      parts.push(sheet("What's different: " + plural(ch.length, "change"), ch.length ? "From " + C.a.label + " to " + C.b.label + "." : "The setup and students are the same.",
        Object.entries(groups).map(([g, rows]) => el("details", { class: "edit-card", open: rows.length <= 12 }, [
          el("summary", {}, [el("strong", { text: g }), el("span", { class: "muted small", text: " · " + plural(rows.length, "change") })]),
          el("div", { class: "table-wrap" }, el("table", { class: "sched-t diff-t" }, [
            el("thead", {}, el("tr", {}, ["", "", "From", "To"].map((t) => el("th", { scope: "col", text: t })))),
            el("tbody", {}, rows.flatMap((r) => r.kind === "changed"
              ? r.fields.map((f, i) => el("tr", { class: "k-changed" }, [el("th", { scope: "row", text: i === 0 ? r.label : "" }), el("td", { class: "muted small", text: f.label }),
                el("td", { class: "was", text: f.a }), el("td", { class: "now", text: f.b })]))
              : [el("tr", { class: "k-" + r.kind }, [el("th", { scope: "row", text: r.label }), el("td", { class: "muted small", text: r.kind === "added" ? "Added" : "Removed" }),
                el("td", { class: "was", text: r.kind === "removed" ? "✓" : "–" }), el("td", { class: "now", text: r.kind === "added" ? "✓" : "–" })])]))]))]))));
    }
    if (C.builds) {
      const B = C.builds;
      parts.push(sheet("The two builds", null, [
        el("div", { class: "table-wrap" }, el("table", { class: "sched-t" }, [
          el("thead", {}, el("tr", {}, ["", C.a.label, C.b.label, ""].map((t) => el("th", { scope: "col", text: t })))),
          el("tbody", {}, B.stats.map((s) => {
            const d = (typeof s.a === "number" && typeof s.b === "number") ? Math.round((s.b - s.a) * 10) / 10 : null;
            return el("tr", {}, [el("th", { scope: "row", text: s.label }), el("td", { class: "num", text: s.a === null || s.a === undefined ? "–" : String(s.a) }),
              el("td", { class: "num", text: s.b === null || s.b === undefined ? "–" : String(s.b) }), el("td", { class: "num muted", text: d ? (d > 0 ? "+" : "") + d : "" })]);
          }))]))]));
      parts.push(sheet("Master grid", B.sections.length ? "Sections that moved, changed teacher or room, or appear in only one build are marked." : "No section moved.",
        el("div", { class: "table-wrap" }, el("table", { class: "sched-t grid-compare" }, [
          el("thead", {}, el("tr", {}, ["Block", C.a.label, C.b.label].map((t) => el("th", { scope: "col", text: t })))),
          el("tbody", {}, B.grid.map((g) => el("tr", {}, [el("th", { scope: "row", text: g.block }),
            ...[g.a, g.b].map((cells) => el("td", {}, el("ul", { class: "plain cell-list" }, cells.map((c) => el("li", { class: c.moved ? "moved" : null, text: c.label })))))])))]))));
      if (B.sections.length) {
        const show = (x) => x ? [x.block, x.teacher, x.room, x.size + " students"].filter(Boolean).join(" · ") : "–";
        parts.push(sheet("Sections that changed (" + B.sections.length + ")", null, el("div", { class: "table-wrap" }, el("table", { class: "sched-t" }, [
          el("thead", {}, el("tr", {}, ["Section", "What", C.a.label, C.b.label].map((t) => el("th", { scope: "col", text: t })))),
          el("tbody", {}, B.sections.map((s) => el("tr", {}, [el("th", { scope: "row", text: s.label }), el("td", { class: "small", text: s.changed.join(", ") }),
            el("td", { class: "was", text: show(s.a) }), el("td", { class: "now", text: show(s.b) })])))]))));
      }
      parts.push(sheet("Students whose schedule changed: " + B.students_changed, null, B.students.length ? el("details", {}, [el("summary", { text: "Show them" }),
        el("div", { class: "table-wrap" }, el("table", { class: "sched-t" }, [
          el("thead", {}, el("tr", {}, ["Student", "Out", "In", "Not met"].map((t) => el("th", { scope: "col", text: t })))),
          el("tbody", {}, B.students.map((s) => el("tr", {}, [el("th", { scope: "row", text: s.name }), el("td", { class: "was", text: s.lost.join(", ") || "–" }),
            el("td", { class: "now", text: s.gained.join(", ") || "–" }), el("td", { class: "num", text: s.unmet_a + " → " + s.unmet_b })])))]))]) : null));
    } else if (a.startsWith("build:") || b.startsWith("build:")) {
      parts.push(sheet("Builds", "Choose a build on both sides to compare the schedules themselves."));
    }
    view.replaceChildren(...parts);
  }

  async function drawMerge(id, seq) {
    setHead("Merge a draft", "Scheduler · " + D.year);
    view.replaceChildren(status("", "Working out what changed…"));
    let P;
    try { P = await api("/api/scheduler/drafts/" + encodeURIComponent(id) + "/merge"); } catch (e) { view.replaceChildren(status("error", e.message)); return; }
    if (seq !== routeSeq) return;
    const msg = msgLine();
    const ticked = new Set(P.rows.filter((r) => r.default).map((r) => r.id));
    const keep = el("input", { type: "checkbox" });
    const btn = el("button", { type: "button", class: "control primary" });
    const bar = () => { btn.textContent = ticked.size ? "Merge " + plural(ticked.size, "change") + " into the main schedule" : "Tick the changes to merge"; btn.disabled = !ticked.size || P.draft.status !== "open"; };
    btn.addEventListener("click", async () => {
      if (!window.confirm("Put " + plural(ticked.size, "change") + " from “" + P.draft.name + "” into the main schedule? The main schedule as it is now is kept as a version, so this can be undone.")) return;
      const done = busy(btn, "Merging…");
      try {
        const out = await api("/api/scheduler/drafts/" + encodeURIComponent(id) + "/merge", { year: D.year, rows: [...ticked], keep_open: keep.checked });
        flash = out.message;
        await workOn(keep.checked ? id : "", "#versions");
      } catch (e) { say(msg, e.message, "error"); done(); }
    });
    const rowEl = (r) => {
      const box = el("input", { type: "checkbox", checked: ticked.has(r.id) });
      box.addEventListener("change", () => { if (box.checked) ticked.add(r.id); else ticked.delete(r.id); bar(); });
      const lines = (fields) => el("ul", { class: "plain small field-list" }, fields.map((f) => el("li", {}, [f.label ? el("span", { class: "muted", text: f.label + ": " }) : null,
        el("span", { class: "was", text: f.a }), " → ", el("span", { class: "now", text: f.b })])));
      return el("li", { class: "merge-row" + (r.conflict ? " conflict" : "") }, el("label", {}, [box, el("div", {}, [
        el("strong", { text: r.label }), el("span", { class: "muted small", text: " · " + r.part_label + " · " + { added: "added in the draft", removed: "removed in the draft", changed: "changed in the draft" }[r.kind] }),
        r.draft.length ? lines(r.draft) : null,
        r.conflict ? el("div", { class: "conflict-note" }, [el("strong", { text: "The main schedule changed this too since the draft was made:" }), lines(r.main),
          el("p", { class: "small", text: "Ticked, the draft's version replaces it; unticked, the main schedule's stays." })]) : null])]));
    };
    const groups = {};
    P.rows.forEach((r) => { (groups[r.part_label] = groups[r.part_label] || []).push(r); });
    bar();
    view.replaceChildren(
      sheet("Merge “" + P.draft.name + "” into the main schedule", P.rows.length
        ? "Everything the draft changed since it was made. Tick what to bring over." + (P.conflicts ? " " + plural(P.conflicts, "change") + " clash with the main schedule and start unticked." : "")
        : "The draft has nothing the main schedule doesn't already have.", [
        el("p", {}, el("a", { href: "#compare/main/" + encodeURIComponent("draft:" + id), text: "Compare the draft with the main schedule first" })),
        ...Object.entries(groups).map(([g, rows]) => el("div", { class: "merge-group" }, [el("h3", { class: "sub-h", text: g }), el("ul", { class: "plain merge-rows" }, rows.map(rowEl))])),
        el("label", { class: "check" }, [keep, " Keep the draft open afterwards (to keep working in it)"]),
        el("div", { class: "form-foot" }, [btn, msg])]));
  }

  window.addEventListener("hashchange", () => { if (D) { route(); window.scrollTo(0, 0); } });
  load().then(() => { route(); guides(); }).catch((e) => { $("status").textContent = e.message; $("status").className = "status error"; });

  // Step-by-step guide (guides.js) through a year's schedule, in order.
  function guides() {
    if (!window.Insights || !window.Insights.guides) return;
    window.Insights.guides("scheduler", [{ id: "scheduler-year", title: "Build next year's schedule", auto: true, steps: [
      { title: "Start the year", text: "Copy an earlier year's setup, or start from this year's courses in Insights. Everything can be changed afterwards, and every save is kept as a version.", go: "#overview", goText: "Go to the overview", here: () => !location.hash, target: /^(Copy an earlier year's setup|Start from)/ },
      { title: "Blocks and rooms", text: "The blocks in your rotation (with A and B day names if you use them), and each room's seats and features, like a lab.", go: "#blocks", target: "Add a block" },
      { title: "Teachers", text: "The most sections each teacher teaches, blocks they can't teach or would like free, and a home room.", go: "#teachers", target: "Add a teacher" },
      { title: "Courses", text: "Sections (and up to how many), seats, who can teach each course, blocks it must or should meet in, and rooms it needs.", go: "#courses", target: "Add a course" },
      { title: "Rules and study hall", text: "Courses that must never share a block, and who supervises study hall.", go: "#rules", target: "Add a rule" },
      { title: "Students' requests", text: "Bring in 4-year plans turns each student's plan for the year into requests (approved ones by default). Add incoming students from a CSV, or by hand.", go: "#students", target: /^Bring in 4-year plans/ },
      { title: "Build", text: "Build the schedule places sections, teachers, students and rooms together, meeting as many requests as it can. Each build is kept to compare; pin sections you like and build again.", go: "#build", target: "Build the schedule" },
      { title: "Export", text: "Download the files your student information system imports: sections, enrollments, the master grid and course requests. Rename columns to match your import on this tab.", go: "#export", target: "Download course requests" },
      { title: "Try ideas in a draft", text: "Make a draft to try a different arrangement without touching the main schedule, compare the two, and merge back what works.", go: "#versions", target: "Make a draft" },
    ] }]);
  }
})();
