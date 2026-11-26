// Curriculum map: scope and sequence, vertical alignment and themes.
// Builds the DOM with textContent only; everything shown was written by
// people or read from Canvas.
(function () {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const view = $("view");
  const nav = $("views");
  const csrf = (document.querySelector('meta[name="csrf-token"]') || {}).content || "";
  let data = null;       // /api/curriculum
  let year = "";
  let editing = null;    // the course page being edited: {key, draft}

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
  const plural = (n, one, many) => n + " " + (n === 1 ? one : many || one + "s");
  function safeUrl(u) { return typeof u === "string" && /^https?:\/\//i.test(u) ? u : null; }
  function link(text, href) {
    const h = safeUrl(href);
    return h ? el("a", { href: h, target: "_blank", rel: "noopener" }, text) : document.createTextNode(text);
  }
  function shortDate(iso) {
    if (!iso) return "No due date";
    return new Date(iso).toLocaleDateString(undefined, { month: "short", day: "numeric" });
  }
  function ago(iso) {
    if (!iso) return "";
    return new Date(iso).toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
  }
  function status(kind, text) { return el("p", { class: "status" + (kind ? " " + kind : ""), role: "status", text }); }
  function uid() { return Math.random().toString(36).slice(2, 12); }
  function byKey(key) { return data.courses.find((c) => c.key === key); }
  function deptCourses(dept) { return data.courses.filter((c) => c.department === dept); }
  function editable() { return data.year === data.current_year; }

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
    if (resp.status === 401 && out.reauth_url) { location.assign(out.reauth_url); throw new Error("Signing in to Canvas again…"); }
    if (!resp.ok) throw new Error(out.message || "Something went wrong (HTTP " + resp.status + ").");
    return out;
  }

  function skillLists(dept) {
    const lists = data.lists;
    return [
      { label: "School-wide skills", items: lists.school_skills || [] },
      { label: dept + " skills", items: (lists.department_skills || {})[dept] || [] },
    ];
  }
  function skillName(id) {
    for (const s of data.lists.school_skills || []) if (s.id === id) return s.name;
    for (const list of Object.values(data.lists.department_skills || {})) for (const s of list) if (s.id === id) return s.name;
    return null;
  }
  function themeName(id) { const t = (data.lists.themes || []).find((x) => x.id === id); return t ? t.name : null; }

  function gradeLabel(g) { return g ? (/^\d+$/.test(g.trim()) ? "Grade " : "Grades ") + g : ""; }

  function pageState(c) {
    const p = c.page;
    if (p.private) return { key: "draft", label: "Draft in progress" };
    if (!p.exists || (!p.units.length && !p.description)) return { key: "none", label: "Not started" };
    if (p.status === "ready") return { key: "ready", label: "Ready for review" };
    const written = p.units.filter(unitWritten).length;
    return { key: "draft", label: "Draft: " + written + " of " + plural(p.units.length, "unit") + " written" };
  }
  function unitWritten(u) { return !!(u.title && u.description && (u.skills || []).length); }
  function pill(state) { return el("span", { class: "pill pill-" + state.key, text: state.label }); }

  const TYPE_ORDER = ["test", "writing", "project", "lab", "oral", "other"];
  function typeCounts(c) {
    const counts = {};
    for (const it of c.summatives) counts[it.type] = (counts[it.type] || 0) + 1;
    return counts;
  }
  function typeBar(c) {
    const counts = typeCounts(c);
    const total = c.summatives.length;
    const label = TYPE_ORDER.filter((t) => counts[t]).map((t) => counts[t] + " " + data.types[t].toLowerCase()).join(", ");
    const bar = el("span", { class: "type-bar", role: "img", "aria-label": label || "No summatives" });
    for (const t of TYPE_ORDER) {
      if (!counts[t]) continue;
      const seg = el("span", { class: "type-seg type-" + t, title: counts[t] + " " + data.types[t].toLowerCase() });
      seg.style.flexGrow = String(counts[t]);
      bar.append(seg);
    }
    return { bar, total, label };
  }
  function typeLegend() {
    return el("div", { class: "legend" }, TYPE_ORDER.map((t) =>
      el("span", { class: "legend-item" }, [el("span", { class: "type-swatch type-" + t }), data.types[t]])));
  }

  // --- Navigation ------------------------------------------------------------

  const VIEWS = [["map", "Map"], ["align", "Vertical alignment"], ["themes", "Themes"]];

  function renderNav(active) {
    const items = VIEWS.slice();
    if (data.me.lead) items.push(["progress", "Progress and documents"], ["lists", "Shared lists"]);
    nav.replaceChildren(...items.map(([key, label]) =>
      el("a", { href: "#" + key, "aria-current": active === key ? "page" : null, text: label })));
    nav.hidden = false;
  }

  function route() {
    if (!data) return;
    const [name, ...rest] = location.hash.replace(/^#/, "").split("/");
    const arg = decodeURIComponent(rest.join("/"));
    if (editing && !(name === "course" && arg === editing.key)) editing = null;
    view.hidden = false;
    $("loading").hidden = true;
    window.scrollTo(0, 0);
    if (name === "course" && arg) return renderCourse(arg);
    if (name === "align") return renderAlign(arg);
    if (name === "themes") return renderThemes(arg);
    if (name === "progress" && data.me.lead) return renderProgress();
    if (name === "lists" && data.me.lead) return renderLists(arg);
    return renderMap();
  }

  async function load(y) {
    $("loading").hidden = false;
    $("status").textContent = "Loading the map…";
    $("status").className = "status";
    try {
      data = await api("/api/curriculum" + (y ? "?year=" + encodeURIComponent(y) : ""));
    } catch (e) {
      $("status").textContent = e.message;
      $("status").className = "status error";
      return false;
    }
    year = data.year;
    data.allCourses = data.courses;  // leads also get hidden courses, to unhide them
    data.courses = data.courses.filter((c) => !c.hidden);
    const pick = $("year");
    pick.replaceChildren(...data.years.map((y) => el("option", { value: y, text: y + (y === data.current_year ? " (this year)" : ""), selected: y === year })));
    $("yearPick").hidden = data.years.length < 2;
    $("loading").hidden = true;
    return true;
  }

  // --- Map -------------------------------------------------------------------

  function renderMap() {
    renderNav("map");
    const courses = data.courses;
    const started = courses.filter((c) => pageState(c).key !== "none").length;
    const ready = courses.filter((c) => pageState(c).key === "ready").length;
    const parts = [];
    parts.push(el("p", { class: "lede" }, [
      el("strong", { text: plural(courses.length, "course") }), " in ", el("strong", { text: plural(data.departments.length, "department") }),
      ". ", plural(started, "course") + (started === 1 ? " has" : " have") + " a scope and sequence started",
      ready ? ", " + ready + " ready for review." : ".",
    ]));
    if (!editable()) parts.push(el("p", { class: "note-bar", text: data.year + " is kept as a record and can't be changed." }));
    if (data.refreshed && data.refreshed.skipped && data.refreshed.skipped.length)
      parts.push(status("error", "Canvas wouldn't show " + data.refreshed.skipped.join(", ") + "."));
    if (!courses.length) {
      parts.push(el("div", { class: "sheet empty-state" }, [
        el("h2", { text: "No courses yet" }),
        el("p", { text: "Courses appear here once their teachers open the map, or when a Canvas admin opens it to read every course at once." }),
      ]));
      view.replaceChildren(...parts);
      return;
    }
    const mine = data.me.keys || [];
    if (mine.length) {
      const yours = courses.filter((c) => c.mine);
      parts.push(el("section", { class: "sheet yours" }, [
        el("h2", { class: "sheet-h", text: "Your courses" }),
        el("div", { class: "tiles" }, yours.map(tile)),
      ]));
    }
    parts.push(el("div", { class: "map-head" }, [el("h2", { text: "All courses" }), typeLegend()]));
    for (const dept of data.departments) {
      const dc = deptCourses(dept);
      if (!dc.length) continue;
      const dStarted = dc.filter((c) => pageState(c).key !== "none").length;
      parts.push(el("section", { class: "sheet dept" }, [
        el("div", { class: "dept-head" }, [
          el("h3", { text: dept }),
          el("span", { class: "muted", text: dStarted + " of " + plural(dc.length, "course") + " started" }),
          el("a", { href: "#align/" + encodeURIComponent(dept), text: "Vertical alignment" }),
        ]),
        el("div", { class: "tiles" }, dc.map(tile)),
      ]));
    }
    parts.push(el("p", { class: "fine", text: "Summatives are Canvas assignments marked (S) or in a summative group. Their type comes from keyword rules on the title, and teachers can correct it on the course page." }));
    view.replaceChildren(...parts);
  }

  function tile(c) {
    const state = pageState(c);
    const { bar, total } = typeBar(c);
    return el("a", { class: "tile" + (c.mine ? " mine" : ""), href: "#course/" + encodeURIComponent(c.key) }, [
      el("span", { class: "tile-top" }, [
        el("span", { class: "tile-code", text: c.code || (c.source === "manual" ? "Not in Canvas" : "") }),
        c.mine ? el("span", { class: "tile-mine", text: "Yours" }) : null,
      ]),
      el("span", { class: "tile-name", text: c.name }),
      c.grades ? el("span", { class: "tile-grades", text: gradeLabel(c.grades) }) : null,
      pill(state),
      c.source === "manual" ? null : el("span", { class: "tile-ev" }, total ? bar : el("span", { class: "muted", text: "No summatives in Canvas yet" })),
    ]);
  }

  // --- Course page -------------------------------------------------------------

  async function renderCourse(key) {
    renderNav("map");
    const c = byKey(key);
    if (!c) {
      view.replaceChildren(el("p", { class: "back" }, el("a", { href: "#map", text: "← Curriculum map" })), status("error", "That course isn't on the " + data.year + " map."));
      return;
    }
    view.replaceChildren(el("p", { class: "back" }, el("a", { href: "#map", text: "← Curriculum map" })), status("", "Loading " + c.name + "…"));
    let detail;
    try {
      detail = await api("/api/curriculum/courses/" + encodeURIComponent(key) + "?year=" + encodeURIComponent(data.year));
    } catch (e) {
      view.replaceChildren(el("p", { class: "back" }, el("a", { href: "#map", text: "← Curriculum map" })), status("error", e.message));
      return;
    }
    if (editing && editing.key === key) return renderEditor(c, detail);
    renderCourseView(c, detail);
  }

  function courseHead(c, detail, actions) {
    const meta = [c.code, c.department, gradeLabel(c.grades), c.teachers.join(", "), c.terms.join(", ")].filter(Boolean).join(" · ");
    return el("header", { class: "course-top" }, [
      el("div", {}, [
        el("p", { class: "back" }, el("a", { href: "#map", text: "← Curriculum map" })),
        el("h2", { class: "course-title", text: c.name }),
        el("p", { class: "muted", text: meta }),
      ]),
      el("div", { class: "course-actions" }, [pill(pageState(c)), ...actions]),
    ]);
  }

  function renderCourseView(c, detail) {
    const actions = [];
    if (detail.can_edit) {
      if (!c.page.units.length && detail.last_year && detail.last_year.units) {
        actions.push(el("button", { class: "control", type: "button", on: { click: () => copyLastYear(c) }, text: "Start from " + detail.last_year.year }));
      }
      actions.push(el("button", { class: "control primary", type: "button", text: c.page.exists && c.page.units.length ? "Edit" : "Write this course's page",
        on: { click: () => { editing = { key: c.key, draft: draftFrom(c, detail) }; renderEditor(c, detail); } } }));
    }
    const parts = [courseHead(c, detail, actions)];
    if (!editable()) parts.push(el("p", { class: "note-bar", text: "This is the " + data.year + " record. It can't be changed." }));

    if (c.page.private) {
      parts.push(el("div", { class: "sheet pad empty-state" }, [
        el("p", { text: "This page is a draft. " + c.department + " teachers and curriculum leads can read it now; everyone else will see it once its teacher marks it ready for review." }),
      ]));
      if (c.source !== "manual") parts.push(summativesTable(c, null));
      view.replaceChildren(...parts);
      return;
    }
    parts.push(el("section", { class: "sheet pad" }, [
      el("h3", { class: "sheet-h", text: "Course description" }),
      c.page.description ? el("p", { class: "prose", text: c.page.description }) : el("p", { class: "muted", text: "No description yet." }),
    ]));

    const unitsSection = el("section", { class: "units" }, [el("h3", { class: "section-h", text: "Units" })]);
    if (!c.page.units.length) {
      unitsSection.append(el("div", { class: "sheet pad empty-state" }, [
        el("p", { text: detail.can_edit ? "No units yet. Write the page to add them: each unit gets a description, about how many class sessions, " + data.lists.big_idea_label.toLowerCase() + ", skills, example summatives, materials and themes." : "No units written yet." }),
      ]));
    }
    c.page.units.forEach((u, i) => unitsSection.append(unitCard(c, u, i)));
    parts.push(unitsSection);

    if (c.source !== "manual") parts.push(summativesTable(c, null));
    if (detail.comments) parts.push(commentsBlock(c, detail));
    if (detail.history.length) {
      parts.push(el("details", { class: "sheet pad history" }, [
        el("summary", { text: "Changes (" + detail.history.length + ")" }),
        el("ul", { class: "plain" }, detail.history.map((h) => el("li", {}, [el("span", { class: "when", text: ago(h.at) }), " " + h.by + ": " + h.what]))),
      ]));
    }
    view.replaceChildren(...parts);
  }

  function unitCard(c, u, i) {
    const blank = !u.description && !u.big_ideas && !(u.skills || []).length && !(u.examples || []).length && !u.materials;
    if (blank) {
      return el("article", { class: "sheet unit" }, el("div", { class: "unit-head blank" }, [
        el("h4", { text: u.title || "Unit " + (i + 1) }), el("span", { class: "muted", text: "Not written yet" })]));
    }
    const rows = [];
    const row = (label, content) => rows.push(el("div", { class: "u-row" }, [el("div", { class: "u-label", text: label }), el("div", { class: "u-val" }, content)]));
    const missing = (text) => el("span", { class: "muted", text });
    row("Description", u.description ? el("p", { class: "prose", text: u.description }) : missing("Not written"));
    row(data.lists.big_idea_label, u.big_ideas ? el("p", { class: "prose", text: u.big_ideas }) : missing("Not written"));
    row("Skills", (u.skills || []).length ? el("ul", { class: "noted" }, u.skills.filter((s) => skillName(s.id)).map((s) =>
      el("li", {}, [el("span", { class: "skill-chip", text: skillName(s.id) }), s.note ? " " + s.note : el("span", { class: "muted", text: " No sentence yet" })]))) : missing("None checked"));
    const examples = (u.examples || []).map((id) => c.summatives.find((s) => s.id === id)).filter(Boolean);
    row("Example summatives", examples.length ? el("ul", { class: "plain" }, examples.map((s) => el("li", {}, [link(s.name, s.url), el("span", { class: "muted", text: " · " + data.types[s.type] + ", " + shortDate(s.due_at) })]))) : missing("None chosen"));
    row("Materials and texts", u.materials ? el("p", { class: "prose", text: u.materials }) : missing("Not listed"));
    const themes = (u.themes || []).filter((t) => themeName(t.id));
    const links = (u.links || []).map(byKey).filter(Boolean);
    if (themes.length || links.length) {
      row("Themes and connections", el("div", {}, [
        themes.length ? el("ul", { class: "noted" }, themes.map((t) => el("li", {}, [el("span", { class: "theme-chip", text: themeName(t.id) }), t.note ? " " + t.note : ""]))) : null,
        links.length ? el("p", {}, ["Connects to ", ...links.flatMap((l, j) => [j ? ", " : "", el("a", { href: "#course/" + encodeURIComponent(l.key), text: l.name })])]) : null,
      ]));
    }
    return el("article", { class: "sheet unit" }, [
      el("div", { class: "unit-head" }, [
        el("h4", { text: u.title || "Unit " + (i + 1) }),
        el("span", { class: "muted", text: u.sessions ? "About " + plural(u.sessions, "class session") : "" }),
      ]),
      el("div", { class: "u-rows" }, rows),
    ]);
  }

  function summativesTable(c, draft) {
    const exampleOf = {};
    for (const u of (draft ? draft.units : c.page.units)) for (const id of u.examples || []) (exampleOf[id] = exampleOf[id] || []).push(u.title || "untitled unit");
    const wrap = el("details", { class: "sheet sums-wrap", open: draft ? true : null }, [
      el("summary", { class: "sheet-h-row" }, [
        el("h3", { class: "sheet-h", text: c.summatives.length ? plural(c.summatives.length, "summative") + " in Canvas this year" : "Summatives in Canvas" }),
        el("span", { class: "muted", text: c.fetched_at ? "Read from Canvas " + ago(c.fetched_at) : "" }),
      ]),
    ]);
    if (!c.summatives.length) {
      wrap.append(el("p", { class: "pad muted", text: "No summatives in Canvas yet. Assignments count when their title has (S) or they're in a summative assignment group." }));
      return wrap;
    }
    const table = el("table", { class: "sums" }, [
      el("thead", {}, el("tr", {}, ["Summative", "Due", "Type", "Example in"].map((h) => el("th", { scope: "col", text: h })))),
    ]);
    const body = el("tbody");
    for (const s of c.summatives) {
      let typeCell;
      if (draft) {
        const sel = el("select", { "aria-label": "Type of " + s.name, on: { change: (e) => { draft.types[String(s.id)] = e.target.value; } } },
          Object.entries(data.types).map(([k, v]) => el("option", { value: k, text: v, selected: (draft.types[String(s.id)] || s.type) === k })));
        typeCell = sel;
      } else typeCell = data.types[s.type];
      body.append(el("tr", {}, [
        el("td", {}, link(s.name, s.url)),
        el("td", { class: "when", text: shortDate(s.due_at) }),
        el("td", {}, typeCell),
        el("td", { class: "muted", text: (exampleOf[s.id] || []).join(", ") }),
      ]));
    }
    table.append(body);
    wrap.append(el("div", { class: "table-wrap" }, table));
    return wrap;
  }

  function commentsBlock(c, detail) {
    const list = el("ul", { class: "comments" });
    const fill = (comments) => list.replaceChildren(...(comments.length ? comments.map((m) =>
      el("li", {}, [el("p", { class: "c-meta" }, [el("strong", { text: m.by }), " · " + ago(m.at)]), el("p", { class: "prose", text: m.text })]))
      : [el("li", { class: "muted", text: "No comments yet." })]));
    fill(detail.comments);
    const parts = [el("h3", { class: "sheet-h", text: "Department comments" }),
      el("p", { class: "muted", text: "Seen by " + c.department + " teachers and curriculum leads." }), list];
    if (detail.can_comment) {
      const box = el("textarea", { id: "comment", rows: "3", placeholder: "A question or suggestion about this course's sequence" });
      const msg = el("p", { class: "status", role: "status" });
      const btn = el("button", { class: "control", type: "button", text: "Add comment", on: { click: async () => {
        if (!box.value.trim()) { msg.textContent = "Write a comment first."; msg.className = "status error"; return; }
        btn.disabled = true;
        try {
          const out = await api("/api/curriculum/courses/" + encodeURIComponent(c.key) + "/comments", { text: box.value });
          fill(out.comments); box.value = ""; msg.textContent = "Comment added."; msg.className = "status ok";
          c.page.comment_count = out.comments.length;
        } catch (e) { msg.textContent = e.message; msg.className = "status error"; }
        btn.disabled = false;
      } } });
      parts.push(el("div", { class: "comment-form" }, [el("label", { for: "comment", text: "Add a comment" }), box, el("div", { class: "form-foot" }, [btn, msg])]));
    }
    return el("section", { class: "sheet pad" }, parts);
  }

  async function copyLastYear(c) {
    try {
      const out = await api("/api/curriculum/courses/" + encodeURIComponent(c.key) + "/copy", {});
      c.page = out.page;
      route();
    } catch (e) { view.prepend(status("error", e.message)); }
  }

  // --- Editing a course page ----------------------------------------------------

  function draftFrom(c, detail) {
    return {
      description: c.page.description || "",
      status: c.page.status || "draft",
      types: Object.assign({}, detail.types || {}),
      units: JSON.parse(JSON.stringify(c.page.units || [])).map((u, i, all) => Object.assign(
        { skills: [], themes: [], examples: [], links: [] }, u, { _open: all.length === 1 || !unitWritten(u) })),
    };
  }

  function blankUnit() {
    return { id: uid(), title: "", sessions: "", description: "", big_ideas: "", skills: [], examples: [], materials: "", themes: [], links: [] };
  }

  function renderEditor(c, detail) {
    const draft = editing.draft;
    const msg = el("p", { class: "status", role: "status" });
    const save = el("button", { class: "control primary", type: "button", text: "Save" });
    const cancel = el("button", { class: "control", type: "button", text: "Cancel", on: { click: () => { editing = null; renderCourseView(c, detail); } } });
    const ready = el("input", { type: "checkbox", id: "ready", checked: draft.status === "ready", on: { change: (e) => { draft.status = e.target.checked ? "ready" : "draft"; } } });

    save.addEventListener("click", async () => {
      save.disabled = true; msg.textContent = "Saving…"; msg.className = "status";
      try {
        const out = await api("/api/curriculum/courses/" + encodeURIComponent(c.key), {
          description: draft.description, status: draft.status, types: draft.types,
          units: draft.units.map((u) => { const out = Object.assign({}, u, { sessions: u.sessions === "" ? null : u.sessions }); delete out._open; return out; }),
        });
        c.page = out.page;
        for (const s of c.summatives) if (draft.types[String(s.id)]) s.type = draft.types[String(s.id)];
        editing = null;
        renderCourse(c.key);
      } catch (e) { msg.textContent = e.message; msg.className = "status error"; save.disabled = false; }
    });

    const desc = el("textarea", { id: "desc", rows: "4", value: draft.description, on: { input: (e) => { draft.description = e.target.value; } } });
    const unitsBox = el("div", { class: "unit-editors" });
    const drawUnits = () => {
      unitsBox.replaceChildren(...draft.units.map((u, i) => unitEditor(c, draft, u, i, drawUnits)));
      if (!draft.units.length) unitsBox.append(el("p", { class: "muted", text: "No units yet." }));
    };
    drawUnits();

    const bar = el("div", { class: "save-bar" }, [save, cancel, msg]);
    view.replaceChildren(
      courseHead(c, detail, []),
      el("p", { class: "lede", text: "Describe the course as it is taught now. Open a unit to write it; check skills from the shared lists and add a sentence on how each shows up." }),
      el("section", { class: "sheet" }, [el("div", { class: "field desc-field" }, [
        el("label", { for: "desc", text: "Course description" }),
        el("p", { class: "hint", text: "Two or three sentences on what students study and why. The course guide uses this text." }),
        desc])]),
      el("h3", { class: "section-h", text: "Units" }),
      unitsBox,
      el("p", {}, el("button", { class: "control", type: "button", text: "Add a unit", on: { click: () => {
        draft.units.push(Object.assign(blankUnit(), { _open: true })); drawUnits();
        const inputs = unitsBox.querySelectorAll(".unit-title"); if (inputs.length) inputs[inputs.length - 1].focus();
      } } })),
      c.source !== "manual" ? summativesTable(c, draft) : null,
      el("div", { class: "sheet ready-box" }, [el("label", { class: "check", for: "ready" }, [ready, " Ready for review"]),
        el("p", { class: "hint", text: "While it's a draft, only " + c.department + " teachers and curriculum leads can read this page. Mark it ready to share it with everyone." })]),
      bar,
    );
  }

  function unitEditor(c, draft, u, i, redraw) {
    const n = i + 1;
    const id = (name) => "u" + u.id + "-" + name;
    const input = (name, label, attrs, hint) => {
      const tag = attrs && attrs.rows ? "textarea" : "input";
      const node = el(tag, Object.assign({ id: id(name), value: u[name] == null ? "" : String(u[name]),
        on: { input: (e) => { u[name] = e.target.value; } } }, attrs || {}));
      return el("div", { class: "field" }, [el("label", { for: id(name), text: label }), hint ? el("p", { class: "hint", text: hint }) : null, node]);
    };

    const move = (d) => { const j = i + d; if (j < 0 || j >= draft.units.length) return; [draft.units[i], draft.units[j]] = [draft.units[j], draft.units[i]]; redraw(); };
    const summaryLine = () => [
      plural((u.skills || []).length, "skill"), plural((u.examples || []).length, "example"),
      u.sessions ? plural(Number(u.sessions), "session") : "",
    ].filter(Boolean).join(" · ");
    const actions = el("div", { class: "row-actions" }, [
      el("button", { class: "control quiet", type: "button", text: "Move up", disabled: i === 0, on: { click: () => move(-1) } }),
      el("button", { class: "control quiet", type: "button", text: "Move down", disabled: i === draft.units.length - 1, on: { click: () => move(1) } }),
      el("button", { class: "control quiet", type: "button", text: "Remove unit", on: { click: () => {
        if ((u.title || u.description) && !confirm("Remove " + (u.title || "this unit") + "?")) return;
        draft.units.splice(i, 1); redraw();
      } } }),
    ]);

    // Skills: checkboxes from the shared lists, each with a sentence.
    const skillBox = el("fieldset", { class: "field picks" }, [el("legend", { text: "Skills" }),
      el("p", { class: "hint", text: "Check the skills this unit develops, and say in one sentence how each shows up." })]);
    let anySkills = false;
    for (const group of skillLists(c.department)) {
      if (!group.items.length) continue;
      anySkills = true;
      skillBox.append(el("p", { class: "pick-group", text: group.label }));
      for (const s of group.items) skillBox.append(noteCheck(u.skills, s, "skill"));
    }
    if (!anySkills) skillBox.append(el("p", { class: "muted", text: "The shared skill lists are empty. Curriculum leads add them under Shared lists." }));

    // Example summatives, from this course's Canvas summatives.
    const exBox = el("fieldset", { class: "field picks" }, [el("legend", { text: "Example summatives" })]);
    if (c.summatives.length) {
      exBox.append(el("p", { class: "hint", text: "Choose a few that show the unit. They don't have to be every summative." }));
      const grid = el("div", { class: "ex-grid" });
      exBox.append(grid);
      for (const s of c.summatives) {
        const cid = id("ex" + s.id);
        grid.append(el("label", { class: "check", for: cid }, [
          el("input", { type: "checkbox", id: cid, checked: u.examples.includes(s.id), on: { change: (e) => {
            u.examples = e.target.checked ? u.examples.concat(s.id) : u.examples.filter((x) => x !== s.id);
          } } }),
          el("span", {}, [s.name, el("span", { class: "muted", text: " · " + shortDate(s.due_at) })]),
        ]));
      }
    } else exBox.append(el("p", { class: "muted", text: c.source === "manual" ? "This course isn't in Canvas; describe its assessments in the unit description." : "No summatives in Canvas yet." }));

    // Themes.
    const themes = data.lists.themes || [];
    const themeBox = themes.length ? el("fieldset", { class: "field picks" }, [el("legend", { text: "Cross-cutting themes" }),
      el("p", { class: "hint", text: "Only if the theme is a real part of the unit. Say how it shows up." }),
      ...themes.map((t) => noteCheck(u.themes, t, "theme"))]) : null;

    // Connections to other courses.
    const others = data.courses.filter((o) => o.key !== c.key);
    const linkBox = el("details", { class: "field picks", open: u.links.length ? true : null }, [
      el("summary", { text: "Connections to other courses" + (u.links.length ? " (" + u.links.length + ")" : "") }),
      el("div", { class: "link-grid" }, others.map((o) => {
        const cid = id("ln-" + o.key);
        return el("label", { class: "check", for: cid }, [
          el("input", { type: "checkbox", id: cid, checked: u.links.includes(o.key), on: { change: (e) => {
            u.links = e.target.checked ? u.links.concat(o.key) : u.links.filter((x) => x !== o.key);
          } } }), " " + o.name]);
      })),
    ]);

    const sumTitle = el("span", { class: "unit-sum-title", text: "Unit " + n + (u.title ? ": " + u.title : "") });
    const sumMeta = el("span", { class: "muted", text: summaryLine() });
    const node = el("details", { class: "sheet unit-edit", open: u._open ? true : null }, [
      el("summary", { class: "unit-sum" }, [sumTitle, sumMeta]),
      el("div", { class: "unit-body" }, [
        el("div", { class: "form-grid two" }, [
          input("title", "Unit title", { type: "text", class: "unit-title", maxlength: "200" }),
          input("sessions", "About how many class sessions", { type: "number", min: "1", max: "200", inputmode: "numeric" }),
        ]),
        input("description", "Description", { rows: "3" }, "A few sentences: what students learn in this unit."),
        input("big_ideas", data.lists.big_idea_label, { rows: "2" }, "One per line."),
        skillBox, exBox,
        input("materials", "Materials and texts", { rows: "2" }),
        themeBox, linkBox,
        actions,
      ]),
    ]);
    node.addEventListener("toggle", () => { u._open = node.open; });
    node.addEventListener("input", () => {
      sumTitle.textContent = "Unit " + n + (u.title ? ": " + u.title : "");
      sumMeta.textContent = summaryLine();
    });
    node.addEventListener("change", () => { sumMeta.textContent = summaryLine(); });
    return node;
  }

  function noteCheck(list, item, kind) {
    const found = () => list.find((x) => x.id === item.id);
    const cid = kind + "-" + uid();
    const note = el("input", { type: "text", class: "pick-note", "aria-label": "How " + item.name + " shows up", placeholder: "How it shows up in this unit",
      value: (found() || {}).note || "", hidden: !found(), maxlength: "600",
      on: { input: (e) => { const f = found(); if (f) f.note = e.target.value; } } });
    const box = el("input", { type: "checkbox", id: cid, checked: !!found(), on: { change: (e) => {
      if (e.target.checked) { if (!found()) list.push({ id: item.id, note: note.value }); note.hidden = false; note.focus(); }
      else { const j = list.findIndex((x) => x.id === item.id); if (j >= 0) list.splice(j, 1); note.hidden = true; }
    } } });
    return el("div", { class: "pick" }, [
      el("label", { class: "check", for: cid, title: item.description || null }, [box, " " + item.name]),
      note,
    ]);
  }

  // --- Vertical alignment ----------------------------------------------------------

  function deptPicker(active, base) {
    const sel = el("select", { id: "dept", on: { change: (e) => { location.hash = base + "/" + encodeURIComponent(e.target.value); } } },
      data.departments.map((d) => el("option", { value: d, text: d, selected: d === active })));
    return el("label", { class: "inline-pick", for: "dept" }, ["Department ", sel]);
  }

  function renderAlign(dept) {
    renderNav("align");
    if (!data.departments.length) { view.replaceChildren(status("", "No courses on the map yet.")); return; }
    dept = data.departments.includes(dept) ? dept : data.departments[0];
    const courses = deptCourses(dept);
    const groups = skillLists(dept);
    const hidden = courses.filter((c) => c.page.private).length;
    const parts = [
      el("div", { class: "view-head" }, [deptPicker(dept, "#align")]),
      el("p", { class: "lede", text: "Where each skill is taught across " + dept + ". A cell fills in when a teacher checks the skill on a unit." }),
      hidden ? el("p", { class: "note-bar", text: plural(hidden, "course page") + " in " + dept + (hidden === 1 ? " is" : " are") + " still a draft, so " + (hidden === 1 ? "it isn't" : "they aren't") + " shown here until " + (hidden === 1 ? "it's" : "they're") + " marked ready." }) : null,
    ];
    const hasSkills = groups.some((g) => g.items.length);
    if (!hasSkills) {
      parts.push(el("div", { class: "sheet pad empty-state" }, [
        el("p", { text: "There are no skills to align yet. Once curriculum leads add the school-wide and " + dept + " skill lists, and teachers check them on their units, this grid shows where each skill is taught." }),
        data.me.lead ? el("p", {}, el("a", { href: "#lists/skills", text: "Add skills" })) : null,
      ]));
    } else {
      const table = el("table", { class: "align" });
      table.append(el("thead", {}, el("tr", {}, [el("th", { scope: "col", text: "Skill" }),
        ...courses.map((c) => el("th", { scope: "col" }, [el("span", { class: "muted", text: c.code }), el("a", { href: "#course/" + encodeURIComponent(c.key), text: c.name })]))])));
      const body = el("tbody");
      for (const g of groups) {
        if (!g.items.length) continue;
        body.append(el("tr", { class: "group" }, el("th", { scope: "colgroup", colspan: String(courses.length + 1), text: g.label })));
        for (const s of g.items) {
          let n = 0;
          const cells = courses.map((c) => {
            const hits = c.page.units.map((u) => ({ u, s: (u.skills || []).find((x) => x.id === s.id) })).filter((h) => h.s);
            if (hits.length) n += 1;
            return el("td", { class: hits.length ? "hit" : "miss" }, hits.length ? hits.map((h) =>
              el("div", { class: "hit-item" }, [el("span", { class: "hit-unit", text: "✓ " + (h.u.title || "Untitled unit") }), h.s.note ? el("span", { class: "hit-note", text: h.s.note }) : null]))
              : el("span", { class: "visually-hidden", text: "Not checked" }));
          });
          body.append(el("tr", {}, [el("th", { scope: "row" }, [s.name, el("span", { class: "muted block", text: n ? "In " + n + " of " + courses.length : "Not checked in any course" })]), ...cells]));
        }
      }
      table.append(body);
      parts.push(el("div", { class: "table-wrap sheet" }, table));
    }

    // Evidence from Canvas, before or alongside the checked skills.
    const canvasCourses = courses.filter((c) => c.source !== "manual");
    if (canvasCourses.length) {
      const t = el("table", { class: "mix" }, [el("thead", {}, el("tr", {}, [el("th", { scope: "col", text: "Course" }),
        ...TYPE_ORDER.map((k) => el("th", { scope: "col", class: "num", text: data.types[k] })), el("th", { scope: "col", class: "num", text: "Total" })]))]);
      const tb = el("tbody");
      const totals = {};
      for (const c of canvasCourses) {
        const counts = typeCounts(c);
        for (const k of TYPE_ORDER) totals[k] = (totals[k] || 0) + (counts[k] || 0);
        tb.append(el("tr", {}, [el("th", { scope: "row" }, el("a", { href: "#course/" + encodeURIComponent(c.key), text: c.name })),
          ...TYPE_ORDER.map((k) => el("td", { class: "num" + (counts[k] ? "" : " zero"), text: counts[k] || "–" })), el("td", { class: "num", text: c.summatives.length })]));
      }
      t.append(tb);
      const notes = [];
      const keys = new Set(courses.map((c) => c.key));
      for (const r of data.repeats) {
        if (!r.keys.some((k) => keys.has(k))) continue;
        notes.push("“" + r.title + "” is a summative in " + r.keys.map((k) => (byKey(k) || {}).name || k).join(" and ") + ".");
      }
      parts.push(el("section", { class: "sheet" }, [
        el("h3", { class: "sheet-h", text: "How " + dept + " assesses, from Canvas" }),
        el("p", { class: "pad muted", text: "Counts of this year's summatives by type. Useful for spotting gaps before skills are checked." }),
        notes.length ? el("ul", { class: "findings" }, notes.map((n) => el("li", { text: n }))) : null,
        el("div", { class: "table-wrap" }, t),
      ]));
    }
    view.replaceChildren(...parts);
  }

  // --- Themes ---------------------------------------------------------------------

  function renderThemes(id) {
    renderNav("themes");
    const themes = data.lists.themes || [];
    if (!themes.length) {
      view.replaceChildren(el("div", { class: "sheet pad empty-state" }, [
        el("h2", { text: "No themes yet" }),
        el("p", { text: "Themes are the threads that run across departments, like Community and Belonging. Once curriculum leads add them, teachers tag units with them and this page gathers the evidence." }),
        data.me.lead ? el("p", {}, el("a", { href: "#lists/themes", text: "Add themes" })) : null,
      ]));
      return;
    }
    const theme = themes.find((t) => t.id === id) || themes[0];
    const chips = el("div", { class: "chips", role: "list" }, themes.map((t) =>
      el("a", { class: "chip", role: "listitem", href: "#themes/" + encodeURIComponent(t.id), "aria-current": t.id === theme.id ? "true" : null, text: t.name })));
    const byDept = [];
    for (const dept of data.departments) {
      const rows = [];
      for (const c of deptCourses(dept)) for (const u of c.page.units) {
        const t = (u.themes || []).find((x) => x.id === theme.id);
        if (t) rows.push({ c, u, note: t.note });
      }
      byDept.push({ dept, rows });
    }
    const total = byDept.reduce((a, d) => a + d.rows.length, 0);
    const drafts = data.courses.filter((c) => c.page.private).length;
    const list = el("section", { class: "sheet" }, [
      el("div", { class: "pad" }, [el("h2", { class: "theme-title", text: theme.name }), theme.description ? el("p", { class: "muted", text: theme.description }) : null]),
      ...byDept.filter((d) => d.rows.length).map((d) => el("div", { class: "theme-dept" }, [
        el("h3", { text: d.dept }),
        el("ul", { class: "plain" }, d.rows.map((r) => el("li", {}, [
          el("span", {}, [el("a", { href: "#course/" + encodeURIComponent(r.c.key), text: r.c.name }), ", " + (r.u.title || "untitled unit")]),
          r.note ? el("span", { class: "block", text: r.note }) : el("span", { class: "block muted", text: "No sentence yet" }),
        ]))),
      ])),
      total ? null : el("p", { class: "pad muted", text: "No units are tagged with this theme yet." }),
    ]);
    const counts = el("section", { class: "sheet pad" }, [
      el("h3", { class: "sheet-h", text: "Units by department" }),
      el("dl", { class: "counts" }, byDept.flatMap((d) => [el("dt", { text: d.dept }), el("dd", { class: d.rows.length ? "" : "muted", text: d.rows.length || "None yet" })])),
      el("p", { class: "fine", text: "A gap is a question for the department, not a judgment." }),
      drafts ? el("p", { class: "fine", text: plural(drafts, "draft page") + " from other departments " + (drafts === 1 ? "isn't" : "aren't") + " counted until marked ready." }) : null,
    ]);
    view.replaceChildren(
      el("p", { class: "lede", text: "Where each cross-cutting theme shows up in what we teach. Teachers tag a unit with a theme and say how it shows up." }),
      chips, el("div", { class: "split" }, [list, counts]));
  }

  // --- Progress and documents ----------------------------------------------------------

  function renderProgress() {
    renderNav("progress");
    const t = el("table", { class: "progress" }, [el("thead", {}, el("tr", {}, ["Department", "Courses", "Started", "Units written", "Ready for review", "Department skills"].map((h, i) => el("th", { scope: "col", class: i ? "num" : null, text: h }))))]);
    const tb = el("tbody");
    for (const dept of data.departments) {
      const dc = deptCourses(dept);
      const units = dc.flatMap((c) => c.page.units);
      tb.append(el("tr", {}, [
        el("th", { scope: "row" }, el("a", { href: "#align/" + encodeURIComponent(dept), text: dept })),
        el("td", { class: "num", text: dc.length }),
        el("td", { class: "num", text: dc.filter((c) => pageState(c).key !== "none").length }),
        el("td", { class: "num", text: units.length ? units.filter(unitWritten).length + " of " + units.length : "–" }),
        el("td", { class: "num", text: dc.filter((c) => pageState(c).key === "ready").length }),
        el("td", { class: "num", text: ((data.lists.department_skills || {})[dept] || []).length }),
      ]));
    }
    t.append(tb);
    const docs = [
      ["guide", "Course guide and pathways", "Every course with its description, in order for each department."],
      ["sequence", "Scope and sequence", "Each course's units: what we cover, when and why."],
      ["themes", "Cross-cutting themes", "Where each theme shows up, course by course."],
    ];
    const refresh = el("button", { class: "control", type: "button", text: data.me.admin ? "Read every course from Canvas again" : "Read my courses from Canvas again" });
    const rmsg = el("p", { class: "status", role: "status" });
    refresh.addEventListener("click", async () => {
      refresh.disabled = true; rmsg.textContent = "Reading Canvas…"; rmsg.className = "status";
      try {
        const out = await api("/api/curriculum/refresh", {});
        await load(year);
        renderProgress();
        $("view").prepend(status("ok", "Read " + plural(out.courses, "course") + " from Canvas." + (out.skipped.length ? " Canvas wouldn't show " + out.skipped.join(", ") + "." : "")));
      } catch (e) { rmsg.textContent = e.message; rmsg.className = "status error"; refresh.disabled = false; }
    });
    const lastRead = data.courses.map((c) => c.fetched_at).filter(Boolean).sort().pop();
    view.replaceChildren(
      el("section", { class: "sheet" }, [el("h3", { class: "sheet-h", text: "Scope and sequence, " + data.year }), el("div", { class: "table-wrap" }, t),
        el("p", { class: "pad fine", text: "A unit counts as written when it has a title, a description and at least one skill." })]),
      el("div", { class: "split" }, [
        el("section", { class: "sheet pad" }, [
          el("h3", { class: "sheet-h", text: "Documents for the self-study" }),
          el("p", { class: "muted", text: "Built from the map as it is now. Each downloads as a web page you can open, print to PDF, or upload to Google Drive as a Doc." }),
          el("ul", { class: "doc-list" }, docs.map(([k, name, about]) => el("li", {}, [
            el("div", {}, [el("strong", { text: name }), el("span", { class: "block muted", text: about })]),
            el("a", { class: "control", href: "/api/curriculum/export/" + k + "?year=" + encodeURIComponent(data.year), download: "", text: "Download" }),
          ]))),
        ]),
        el("section", { class: "sheet pad" }, [
          el("h3", { class: "sheet-h", text: "Canvas" }),
          el("p", { class: "muted", text: lastRead ? "Summatives last read " + ago(lastRead) + ". They're read again automatically when teachers open the map." : "Not read yet." }),
          editable() ? el("div", { class: "form-foot" }, [refresh, rmsg]) : null,
        ]),
      ]),
    );
  }

  // --- Shared lists (curriculum leads) -------------------------------------------------

  async function saveLists(body, msg) {
    msg.textContent = "Saving…"; msg.className = "status";
    try {
      await api("/api/curriculum/lists", body);
      await load(year);
      msg.textContent = "Saved."; msg.className = "status ok";
      return true;
    } catch (e) { msg.textContent = e.message; msg.className = "status error"; return false; }
  }

  function usage(kind, id) {
    let n = 0;
    for (const c of data.courses) for (const u of c.page.units) if ((u[kind] || []).some((x) => x.id === id)) n += 1;
    return n;
  }

  function listEditor(title, hint, items, kind, onSave) {
    const rows = items.map((x) => Object.assign({}, x));
    const box = el("div", { class: "list-rows" });
    const msg = el("p", { class: "status", role: "status" });
    const draw = () => {
      box.replaceChildren(...rows.map((r, i) => {
        const used = kind ? usage(kind, r.id) : 0;
        return el("div", { class: "list-row" }, [
          el("input", { type: "text", value: r.name, "aria-label": "Name", placeholder: "Name", maxlength: "120", on: { input: (e) => { r.name = e.target.value; } } }),
          el("input", { type: "text", value: r.description || "", "aria-label": "What it means", placeholder: "What it means (optional)", maxlength: "600", on: { input: (e) => { r.description = e.target.value; } } }),
          el("span", { class: "muted nowrap", text: used ? "In " + plural(used, "unit") : "" }),
          el("button", { class: "control quiet", type: "button", text: "Remove", on: { click: () => {
            if (used && !confirm(r.name + " is checked on " + plural(used, "unit") + ". Remove it from the list anyway?")) return;
            rows.splice(i, 1); draw();
          } } }),
        ]);
      }));
      if (!rows.length) box.append(el("p", { class: "muted", text: "None yet." }));
    };
    draw();
    return el("section", { class: "sheet pad" }, [
      el("h3", { class: "sheet-h", text: title }),
      hint ? el("p", { class: "muted", text: hint }) : null,
      box,
      el("div", { class: "form-foot" }, [
        el("button", { class: "control", type: "button", text: "Add", on: { click: () => { rows.push({ id: uid(), name: "", description: "" }); draw(); box.querySelectorAll("input")[rows.length * 2 - 2].focus(); } } }),
        el("button", { class: "control primary", type: "button", text: "Save", on: { click: () => onSave(rows.filter((r) => r.name.trim()), msg) } }),
        msg,
      ]),
    ]);
  }

  function renderLists(section) {
    renderNav("lists");
    const lists = data.lists;
    const sub = [["skills", "Skills"], ["themes", "Themes"], ["courses", "Courses"], ["people", "Leads and labels"]];
    section = sub.some(([k]) => k === section) ? section : "skills";
    const tabs = el("div", { class: "chips" }, sub.map(([k, label]) => el("a", { class: "chip", href: "#lists/" + k, "aria-current": k === section ? "true" : null, text: label })));
    const parts = [el("p", { class: "lede", text: "The lists everyone picks from. Only curriculum leads and Canvas admins can change them." }), tabs];

    if (section === "skills") {
      parts.push(listEditor("School-wide skills", "Skills every department may develop, in shared language (ALT's January list).", lists.school_skills || [], "skills",
        (rows, msg) => saveLists({ school_skills: rows }, msg)));
      const depts = data.departments.filter((d) => d !== "Other");
      const pick = el("select", { id: "skilldept" }, depts.map((d) => el("option", { value: d, text: d })));
      const holder = el("div");
      const draw = () => {
        const d = pick.value;
        holder.replaceChildren(listEditor(d + " skills", "Skills specific to " + d + " (the department's December list).", (lists.department_skills || {})[d] || [], "skills",
          (rows, msg) => saveLists({ department_skills: Object.assign({}, lists.department_skills || {}, { [d]: rows }) }, msg).then((ok) => { if (ok) renderLists("skills"); })));
      };
      pick.addEventListener("change", draw);
      if (depts.length) { parts.push(el("label", { class: "inline-pick", for: "skilldept" }, ["Department ", pick]), holder); draw(); }
    }

    if (section === "themes") {
      parts.push(listEditor("Cross-cutting themes", "Threads that run across departments, such as Community and Belonging or City as Campus.", lists.themes || [], "themes",
        (rows, msg) => saveLists({ themes: rows }, msg)));
    }

    if (section === "courses") {
      const msg = el("p", { class: "status", role: "status" });
      const meta = {};
      const deptOptions = data.departments.filter((d) => d !== "Other");
      const t = el("table", { class: "course-settings" }, [el("thead", {}, el("tr", {}, ["Course", "Department", "Grades", "Order", "Hide"].map((h) => el("th", { scope: "col", text: h }))))]);
      const tb = el("tbody");
      const deptRank = (d) => { const i = data.departments.indexOf(d); return i < 0 ? 99 : i; };
      const rows = data.allCourses.filter((c) => c.source !== "manual").slice().sort((a, b) => deptRank(a.department) - deptRank(b.department));
      for (const c of rows) {
        const m = meta[c.key] = { department: c.department === "Other" ? "" : c.department, grades: c.grades, order: c.order, hidden: c.hidden };
        tb.append(el("tr", {}, [
          el("th", { scope: "row" }, [c.name, el("span", { class: "muted block", text: c.code })]),
          el("td", {}, el("select", { "aria-label": "Department for " + c.name, on: { change: (e) => { m.department = e.target.value; } } },
            [el("option", { value: "", text: "Other" }), ...deptOptions.map((d) => el("option", { value: d, text: d, selected: d === c.department }))])),
          el("td", {}, el("input", { type: "text", class: "short", value: c.grades, placeholder: "e.g. 9 or 11–12", "aria-label": "Grades for " + c.name, on: { input: (e) => { m.grades = e.target.value; } } })),
          el("td", {}, el("input", { type: "number", class: "tiny", value: c.order == null ? "" : String(c.order), "aria-label": "Order of " + c.name, on: { input: (e) => { m.order = e.target.value === "" ? null : Number(e.target.value); } } })),
          el("td", {}, el("input", { type: "checkbox", checked: c.hidden, "aria-label": "Hide " + c.name, on: { change: (e) => { m.hidden = e.target.checked; } } })),
        ]));
      }
      t.append(tb);
      parts.push(el("section", { class: "sheet" }, [
        el("h3", { class: "sheet-h", text: "Courses from Canvas" }),
        el("p", { class: "pad muted", text: "Departments come from course codes; change one here if it's wrong. Order sets the sequence within a department (lower comes first). Hide test or duplicate courses." }),
        el("div", { class: "table-wrap" }, t),
        el("div", { class: "pad form-foot" }, [el("button", { class: "control primary", type: "button", text: "Save", on: { click: () => saveLists({ courses: meta }, msg) } }), msg]),
      ]));

      // Courses that aren't in Canvas.
      const manual = (lists.manual || []).map((m) => Object.assign({}, m));
      const mbox = el("div", { class: "list-rows" });
      const mmsg = el("p", { class: "status", role: "status" });
      const split = (s) => s.split(/[,\n]/).map((x) => x.trim()).filter(Boolean);
      const drawManual = () => {
        mbox.replaceChildren(...manual.map((m, i) => el("div", { class: "manual-row" }, [
          el("input", { type: "text", value: m.name || "", placeholder: "Course name", "aria-label": "Course name", on: { input: (e) => { m.name = e.target.value; } } }),
          el("select", { "aria-label": "Department", on: { change: (e) => { m.department = e.target.value; } } },
            [el("option", { value: "", text: "Department…" }), ...deptOptions.map((d) => el("option", { value: d, text: d, selected: d === m.department }))]),
          el("input", { type: "text", class: "short", value: m.grades || "", placeholder: "Grades", "aria-label": "Grades", on: { input: (e) => { m.grades = e.target.value; } } }),
          el("input", { type: "text", value: (m.teachers || []).join(", "), placeholder: "Teachers' names", "aria-label": "Teachers", on: { input: (e) => { m.teachers = split(e.target.value); } } }),
          el("input", { type: "text", value: (m.editors || []).join(", "), placeholder: "Who can edit (school emails)", "aria-label": "Who can edit", on: { input: (e) => { m.editors = split(e.target.value); } } }),
          el("button", { class: "control quiet", type: "button", text: "Remove", on: { click: () => { manual.splice(i, 1); drawManual(); } } }),
        ])));
        if (!manual.length) mbox.append(el("p", { class: "muted", text: "None yet." }));
      };
      drawManual();
      parts.push(el("section", { class: "sheet pad" }, [
        el("h3", { class: "sheet-h", text: "Courses that aren't in Canvas" }),
        el("p", { class: "muted", text: "Intensives, art, PE, service learning, advisory: anything taught that Canvas doesn't list, so nothing is left off the map." }),
        mbox,
        el("div", { class: "form-foot" }, [
          el("button", { class: "control", type: "button", text: "Add a course", on: { click: () => { manual.push({ name: "", department: "", grades: "", teachers: [], editors: [] }); drawManual(); } } }),
          el("button", { class: "control primary", type: "button", text: "Save", on: { click: () => saveLists({ manual }, mmsg) } }),
          mmsg,
        ]),
      ]));
    }

    if (section === "people") {
      const lmsg = el("p", { class: "status", role: "status" });
      const leads = el("textarea", { id: "leads", rows: "5", value: (lists.leads || []).join("\n") });
      const label = el("select", { id: "biglabel" }, data.big_idea_labels.map((l) => el("option", { value: l, text: l, selected: l === lists.big_idea_label })));
      const deptsBox = el("textarea", { id: "xdepts", rows: "3", value: data.departments.filter((d) => d !== "Other").join("\n") });
      parts.push(el("section", { class: "sheet pad" }, [
        el("h3", { class: "sheet-h", text: "Curriculum leads" }),
        el("div", { class: "field" }, [el("label", { for: "leads", text: "School email addresses, one per line" }),
          el("p", { class: "hint", text: "Leads can change these lists and every course page. Canvas admins always can." }), leads]),
        el("div", { class: "field" }, [el("label", { for: "biglabel", text: "What units list" }),
          el("p", { class: "hint", text: "ALT is choosing between essential questions and enduring understandings. This renames the field everywhere." }), label]),
        el("div", { class: "field" }, [el("label", { for: "xdepts", text: "Departments, one per line" }),
          el("p", { class: "hint", text: "Departments set in the school settings always appear. Add others here, such as Arts or Intensives." }), deptsBox]),
        el("div", { class: "form-foot" }, [el("button", { class: "control primary", type: "button", text: "Save", on: { click: () => saveLists({
          leads: leads.value.split(/\s+/).filter(Boolean), big_idea_label: label.value,
          departments: deptsBox.value.split("\n").map((s) => s.trim()).filter(Boolean),
        }, lmsg) } }), lmsg]),
      ]));
    }
    view.replaceChildren(...parts);
  }

  // --- Start ------------------------------------------------------------------------

  $("year").addEventListener("change", async (e) => { if (await load(e.target.value)) route(); });
  window.addEventListener("hashchange", route);
  load().then((ok) => { if (ok) route(); });
})();
