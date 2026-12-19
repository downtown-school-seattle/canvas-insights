// Scope & sequence: course pages, vertical alignment and themes.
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
  function fullDate(iso) {
    return iso ? new Date(iso).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" }) : "";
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
    if (resp.status === 401 && out.reauth_url) { window.Insights.reauth(out.reauth_url); throw new Error("Signing in to Canvas again…"); }
    if (!resp.ok) throw new Error(out.message || "Something went wrong (HTTP " + resp.status + ").");
    if (opts.method === "POST" && window.Insights) window.Insights.clearCache();
    return out;
  }

  // --- Shared lists: list types (Skills, Themes, ...) and their items ------------

  function kinds() { return data.lists.kinds || []; }
  function itemById(id) { return (data.lists.items || []).find((i) => i.id === id); }
  function itemName(id) { const i = itemById(id); return i ? i.name + (i.retired ? " (retired)" : "") : null; }
  function checksOf(u, kindId) { return ((u.checks || {})[kindId]) || []; }
  function anyChecks(u) { return kinds().some((k) => checksOf(u, k.id).length); }
  function checkCount(u) { return kinds().reduce((n, k) => n + checksOf(u, k.id).length, 0); }
  // The items a course in this department picks from, grouped for display.
  function groupsFor(kind, dept, keep) {
    const live = (i) => i.kind === kind.id && (!i.retired || (keep && keep.has(i.id)));
    const all = (data.lists.items || []).filter(live);
    if (!kind.per_department) return [{ label: kind.name, items: all }];
    return [
      { label: "School-wide " + kind.name.toLowerCase(), items: all.filter((i) => !i.department) },
      { label: dept + " " + kind.name.toLowerCase(), items: all.filter((i) => i.department === dept) },
    ];
  }

  function gradeLabel(g) { return g ? (/^\d+$/.test(g.trim()) ? "Grade " : "Grades ") + g : ""; }

  function pageState(c) {
    const p = c.page;
    if (p.private) return { key: "draft", label: "Draft in progress" };
    if (!p.exists || (!p.units.length && !p.description)) return { key: "none", label: "Not started" };
    if (p.status === "reviewed") return { key: "reviewed", label: "Reviewed" };
    if (p.status === "ready") return { key: "ready", label: "Ready for review" };
    const written = p.units.filter(unitWritten).length;
    return { key: "draft", label: "Draft: " + written + " of " + plural(p.units.length, "unit") + " written" };
  }
  function unitWritten(u) { return !!(u.title && u.description && anyChecks(u)); }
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

  // --- Documents (linked from Canvas, or pasted) ------------------------------

  const DOC_KINDS = { doc: "Doc", sheet: "Sheet", slides: "Slides", form: "Form", drawing: "Drawing", folder: "Folder",
    file: "File", pdf: "PDF", video: "Video", image: "Image", site: "Site", link: "Link" };
  function docKind(d) { return el("span", { class: "doc-kind", text: DOC_KINDS[d.kind] || "Link" }); }
  function docLink(d) { return el("span", { class: "doc-line" }, [docKind(d), " ", link(d.title || d.link_text || d.url, d.url)]); }
  function unitDoc(d) { return { key: d.key, url: d.url, title: d.title || d.link_text || d.url, kind: d.kind || "link" }; }
  function accessNote(d) {
    if (d.open === false) return { warn: true, text: "You can't open this in Drive" };
    if (!d.access) return null;
    if (d.access === "anyone") return { warn: false, text: "Anyone with the link" };
    if (d.access.indexOf("domain:") === 0) return { warn: false, text: "Anyone at " + d.access.slice(7) };
    return { warn: true, text: "Only people it's shared with" };
  }
  function placeText(p) {
    const from = p.course && p.course.indexOf(data.year) !== 0 ? " (" + p.course + ")" : "";
    if (p.where === "module") return "Linked in the module " + p.name + from;
    if (p.where === "assignment") return "In the assignment " + p.name + from;
    if (p.where === "page") return "On the page " + p.name + from;
    return "In the syllabus" + from;
  }
  // This course's documents from Canvas, read once while its page is being edited.
  function courseDocs(c) {
    if (!editing || editing.key !== c.key) return api("/api/curriculum/courses/" + encodeURIComponent(c.key) + "/documents");
    if (!editing.docs) editing.docs = api("/api/curriculum/courses/" + encodeURIComponent(c.key) + "/documents");
    return editing.docs;
  }

  // --- Navigation ------------------------------------------------------------

  const VIEWS = [["map", "Overview"], ["align", "Vertical alignment"], ["across", "Across departments"],
    ["timeline", "Timeline"], ["graph", "Connections"]];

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
    if (name === "across" || name === "themes") return renderAcross(arg);
    if (name === "timeline") return renderTimeline(arg);
    if (name === "graph") return renderGraph(arg);
    if (name === "progress" && data.me.lead) return renderProgress();
    if (name === "lists" && data.me.lead) return renderLists(arg);
    return renderMap();
  }

  async function load(y) {
    $("loading").hidden = false;
    $("status").textContent = "Loading scope & sequence…";
    $("status").className = "status";
    try {
      data = await api("/api/curriculum" + (y ? "?year=" + encodeURIComponent(y) : ""));
    } catch (e) {
      $("status").textContent = e.message;
      $("status").className = "status error";
      return false;
    }
    year = data.year;
    if ($("settingsLink")) $("settingsLink").hidden = !data.me.settings;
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
    const reviewed = courses.filter((c) => pageState(c).key === "reviewed").length;
    const parts = [];
    parts.push(el("p", { class: "lede" }, [
      el("strong", { text: plural(courses.length, "course") }), " in ", el("strong", { text: plural(data.departments.length, "department") }),
      ". ", plural(started, "course") + (started === 1 ? " has" : " have") + " a unit plan started",
      [ready ? ready + " ready for review" : "", reviewed ? reviewed + " reviewed" : ""].filter(Boolean).map((x) => ", " + x).join("") + ".",
    ]));
    if (!editable()) parts.push(el("p", { class: "note-bar", text: data.year + " is kept as a record and can't be changed." }));
    if (data.refreshed && data.refreshed.skipped && data.refreshed.skipped.length)
      parts.push(status("error", "Canvas wouldn't show " + data.refreshed.skipped.join(", ") + "."));
    if (!courses.length) {
      parts.push(el("div", { class: "sheet empty-state" }, [
        el("h2", { text: "No courses yet" }),
        el("p", { text: "Courses appear here once their teachers open Scope & sequence, or when a Canvas admin opens it to read every course at once." }),
      ]));
      view.replaceChildren(...parts);
      return;
    }
    // What's asked of you first: your courses' pages, and (for leads) pages to review.
    const yours = courses.filter((c) => c.mine);
    const toReview = data.me.lead && editable() ? courses.filter((c) => pageState(c).key === "ready" && !c.page.private) : [];
    const items = [];
    if (yours.length) {
      const open = yours.filter((c) => !["ready", "reviewed"].includes(pageState(c).key)).length;
      items.push({ title: "Write your courses' pages", sub: open ? plural(open, "course") + " not marked ready yet" : "all marked ready", done: !open,
        body: el("div", { class: "tiles" }, yours.map(tile)) });
    }
    if (toReview.length) items.push({ title: "Review pages marked ready", sub: plural(toReview.length, "course"), body: el("div", { class: "tiles" }, toReview.map(tile)) });
    if (items.length && editable()) {
      parts.push(window.Insights.asked({ lede: "Every course is below.", items }));
    } else if (yours.length) {
      parts.push(el("section", { class: "sheet yours" }, [el("h2", { class: "sheet-h", text: "Your courses" }), el("div", { class: "tiles" }, yours.map(tile))]));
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
    if (editable() && (data.me.lead || (data.me.keys || []).length)) parts.push(earlierBox());
    parts.push(el("p", { class: "fine", text: "Summatives are Canvas assignments marked (S) or in a summative group. Their type comes from keyword rules on the title, and teachers can correct it on the course page." }));
    view.replaceChildren(...parts);
  }

  // A course not running this school year (taught every other year, or
  // last offered a while ago) can still be added, from its Canvas
  // course in an earlier year.
  function earlierBox() {
    const box = el("details", { class: "sheet pad earlier" }, [el("summary", { class: "sheet-h", text: "Add a course from an earlier year" })]);
    const q = el("input", { type: "search", placeholder: data.me.lead ? "Search Canvas by course name or code" : "Search your earlier courses", "aria-label": "Search earlier courses" });
    const list = el("div");
    const msg = el("p", { class: "status", role: "status" });
    let seq = 0, loaded = false;
    const search = async () => {
      const mine = ++seq;
      list.replaceChildren(status("", "Reading Canvas…"));
      let out;
      try { out = await api("/api/curriculum/earlier?q=" + encodeURIComponent(q.value.trim())); } catch (e) { if (mine === seq) list.replaceChildren(status("error", e.message)); return; }
      if (mine !== seq) return;
      list.replaceChildren(out.courses.length ? el("ul", { class: "plain earlier-list" }, out.courses.map((c) => {
        const btn = el("button", { type: "button", class: "control" + (c.added ? " quiet" : ""), text: c.added ? "Remove from " + data.year : "Add to " + data.year });
        btn.addEventListener("click", async () => {
          if (c.added) {
            if (!confirm("Remove " + c.name + " from " + data.year + "? A page already written for it is kept.")) return;
            btn.disabled = true;
            try { await api("/api/curriculum/earlier/remove", { canvas_id: c.id }); await load(year); renderMap(); }
            catch (e) { msg.textContent = e.message; msg.className = "status error"; btn.disabled = false; }
            return;
          }
          btn.disabled = true; btn.textContent = "Reading its summatives…";
          try {
            const r = await api("/api/curriculum/earlier", { canvas_id: c.id, q: q.value.trim() });
            await load(year);
            location.hash = "#course/" + encodeURIComponent(r.key);
          } catch (e) { msg.textContent = e.message; msg.className = "status error"; btn.disabled = false; btn.textContent = "Add to " + data.year; }
        });
        return el("li", { class: "earlier-row" }, [
          el("div", {}, [el("strong", { text: c.name }), el("span", { class: "muted", text: " " + [c.code, c.term, c.year, c.teachers.join(", ")].filter(Boolean).join(" · ") })]),
          btn]);
      })) : el("p", { class: "muted", text: q.value.trim() ? "No earlier course matches." : "No earlier courses found." }));
    };
    let t = null;
    q.addEventListener("input", () => { clearTimeout(t); t = setTimeout(search, 350); });
    box.addEventListener("toggle", () => { if (box.open && !loaded) { loaded = true; search(); } });
    box.append(
      el("p", { class: "muted", text: "For a course that isn't running this year, like one taught every other year. Its summatives come from that year's Canvas course, and its Canvas teachers can write its page here." + (data.me.lead ? " Leads can add any course; teachers can add their own." : "") }),
      el("div", { class: "search" }, q), msg, list);
    return box;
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
      typeof c.earlier === "string" ? el("span", { class: "tile-grades", text: "From " + c.earlier.replace("-", "\u2011") }) : null,
      pill(state),
      c.source === "manual" ? null : el("span", { class: "tile-ev" }, total ? bar : el("span", { class: "muted", text: "No summatives in Canvas yet" })),
    ]);
  }

  // --- Course page -------------------------------------------------------------

  async function renderCourse(key) {
    renderNav("map");
    const c = byKey(key);
    if (!c) {
      view.replaceChildren(el("p", { class: "back" }, el("a", { href: "#map", text: "← Scope & sequence" })), status("error", "That course isn't in " + data.year + "'s scope & sequence."));
      return;
    }
    view.replaceChildren(el("p", { class: "back" }, el("a", { href: "#map", text: "← Scope & sequence" })), status("", "Loading " + c.name + "…"));
    let detail;
    try {
      detail = await api("/api/curriculum/courses/" + encodeURIComponent(key) + "?year=" + encodeURIComponent(data.year));
    } catch (e) {
      view.replaceChildren(el("p", { class: "back" }, el("a", { href: "#map", text: "← Scope & sequence" })), status("error", e.message));
      return;
    }
    c.earlierSums = (detail.earlier_years || []).flatMap((e) => e.summatives.map((s) => Object.assign({}, s, { from: e.year, by: e.teachers.join(", ") })));
    if (editing && editing.key === key) return renderEditor(c, detail);
    renderCourseView(c, detail);
  }

  function courseHead(c, detail, actions) {
    const meta = [c.code, c.department, gradeLabel(c.grades), c.teachers.join(", "), c.terms.join(", ")].filter(Boolean).join(" · ");
    return el("header", { class: "course-top" }, [
      el("div", {}, [
        el("p", { class: "back" }, el("a", { href: "#map", text: "← Scope & sequence" })),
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
    if (!c.page.private && (c.page.status === "ready" || c.page.status === "reviewed")) {
      if (data.me.lead && editable()) parts.push(reviewBox(c));
      else if (c.page.status === "reviewed" && c.page.reviewed_by) parts.push(el("p", { class: "note-bar", text: "Reviewed by " + c.page.reviewed_by + " " + ago(c.page.reviewed_at) + "." }));
    }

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
      c.page.description ? el("p", { class: "prose", text: c.page.description })
        : c.catalog ? el("div", {}, [el("p", { class: "prose", text: c.catalog }), el("p", { class: "fine muted", text: "From the course catalog, until the course page has its own." })])
          : el("p", { class: "muted", text: "No description yet." }),
    ]));

    const unitsSection = el("section", { class: "units" }, [el("h3", { class: "section-h", text: "Units" })]);
    if (!c.page.units.length) {
      unitsSection.append(el("div", { class: "sheet pad empty-state" }, [
        el("p", { text: detail.can_edit ? "No units yet. Write the page to add them: each unit gets a description, about how many class sessions, " + data.lists.big_idea_label.toLowerCase() + ", example summatives, materials, and checks against the shared lists." : "No units written yet." }),
      ]));
    }
    c.page.units.forEach((u, i) => unitsSection.append(unitCard(c, u, i)));
    parts.push(unitsSection);

    if (c.source !== "manual") parts.push(summativesTable(c, null));
    if (c.code) parts.push(earlierYearsBlock(c, detail, false));
    if (detail.comments) parts.push(commentsBlock(c, detail));
    if (detail.review_record && detail.review_record.length) {
      parts.push(el("details", { class: "sheet pad history" }, [
        el("summary", { text: "Review history (" + detail.review_record.length + ")" }),
        el("ul", { class: "plain" }, detail.review_record.map((r) => el("li", {}, [
          el("span", { class: "when", text: fullDate(r.at) + " (" + r.year + ")" }), " " + OUTCOME[r.outcome] + (r.by ? " by " + r.by : ""),
          r.note ? el("span", { class: "muted", text: ": “" + r.note + "”" }) : null,
        ]))),
      ]));
    }
    if (detail.history.length) {
      parts.push(el("details", { class: "sheet pad history" }, [
        el("summary", { text: "Changes (" + detail.history.length + ")" }),
        el("ul", { class: "plain" }, detail.history.map((h) => el("li", {}, [el("span", { class: "when", text: ago(h.at) }), " " + h.by + ": " + h.what]))),
      ]));
    }
    view.replaceChildren(...parts);
  }

  // For curriculum leads: mark a ready page reviewed, or send it back with what to change.
  function reviewBox(c) {
    const reviewed = c.page.status === "reviewed";
    const msg = el("p", { class: "status", role: "status" });
    const note = el("textarea", { id: "sendBack", rows: "3", placeholder: "What should the teacher change? They'll see this as a comment on the page." });
    const back = el("div", { class: "send-back", hidden: true }, [
      el("label", { for: "sendBack", text: "What to change" }), note,
      el("div", { class: "form-foot" }, [
        el("button", { class: "control", type: "button", text: "Send back", on: { click: () => act("send_back") } }),
        el("button", { class: "control", type: "button", text: "Cancel", on: { click: () => { back.hidden = true; } } }),
      ]),
    ]);
    const act = async (action) => {
      if (action === "send_back" && !note.value.trim()) { msg.textContent = "Say what to change, so the teacher knows."; msg.className = "status error"; note.focus(); return; }
      box.querySelectorAll("button").forEach((b) => { b.disabled = true; });
      msg.textContent = "Saving…"; msg.className = "status";
      try {
        const out = await api("/api/curriculum/courses/" + encodeURIComponent(c.key) + "/review", { action, comment: note.value });
        c.page = Object.assign({}, c.page, out.page);
        renderCourse(c.key);
      } catch (e) {
        msg.textContent = e.message; msg.className = "status error";
        box.querySelectorAll("button").forEach((b) => { b.disabled = false; });
      }
    };
    const buttons = [];
    if (!reviewed) buttons.push(el("button", { class: "control primary", type: "button", text: "Mark reviewed", on: { click: () => act("reviewed") } }));
    buttons.push(el("button", { class: "control", type: "button", text: "Send back to the teacher", on: { click: () => { back.hidden = false; note.focus(); } } }));
    const box = el("section", { class: "sheet pad review-box" }, [
      el("h3", { class: "sheet-h", text: reviewed ? "Reviewed" : "Ready for your review" }),
      el("p", { class: "muted", text: reviewed
        ? "Reviewed by " + c.page.reviewed_by + " " + ago(c.page.reviewed_at) + ". If its teacher changes the page, it comes back here for review."
        : "Its teacher marked this page ready. Read it through, then mark it reviewed, or send it back with what to change. Sending it back makes it a draft again, seen only by " + c.department + " and curriculum leads." }),
      el("div", { class: "form-foot" }, [...buttons, msg]),
      back,
    ]);
    return box;
  }

  // This year's summatives, then the same course's from earlier years.
  function allSums(c) { return c.summatives.concat(c.earlierSums || []); }

  // The same course code in earlier years, with whichever teacher.
  function earlierYearsBlock(c, detail, open) {
    const years = detail.earlier_years || [];
    const can = editable() && (detail.can_edit || data.me.lead);
    const msg = el("span", { class: "status", role: "status" });
    const btn = can ? el("button", { type: "button", class: "control", text: years.length ? "Look again in Canvas" : "Look for earlier years in Canvas" }) : null;
    if (btn) btn.addEventListener("click", async () => {
      btn.disabled = true; msg.textContent = "Reading Canvas…"; msg.className = "status";
      try {
        const out = await api("/api/curriculum/courses/" + encodeURIComponent(c.key) + "/earlier-years", {});
        msg.textContent = "Found " + plural(out.courses, "earlier course") + "."; msg.className = "status ok";
        renderCourse(c.key);
      } catch (e) { msg.textContent = e.message; msg.className = "status error"; btn.disabled = false; }
    });
    const body = years.length ? el("ul", { class: "plain earlier-years" }, years.map((e) => el("li", {}, [
      el("details", {}, [el("summary", {}, [el("strong", { text: e.year }), el("span", { class: "muted", text: " · " + [e.term, e.teachers.join(", "), plural(e.summatives.length, "summative")].filter(Boolean).join(" · ") })]),
        el("ul", { class: "plain sums-mini" }, e.summatives.map((s) => el("li", {}, [link(s.name, s.url), el("span", { class: "muted", text: " · " + data.types[s.type] + ", " + shortDate(s.due_at) })])))]),
    ]))) : el("p", { class: "muted", text: detail.earlier_read_at ? "No earlier Canvas courses with " + (c.code || "this code") + " were found." : "Not looked for yet." });
    // Teachers can ask for access to these courses (Canvas tools gives it).
    const askMsg = el("span", { class: "status", role: "status" });
    const ask = years.length && editable() && detail.can_edit ? el("button", { type: "button", class: "control quiet", text: "Ask for access to these courses in Canvas", on: { click: async () => {
      ask.disabled = true; askMsg.textContent = "Asking…"; askMsg.className = "status";
      try {
        const out = await api("/api/canvas/access/requests", { courses: years.map((e) => e.canvas_id), names: years.map((e) => e.year + (e.term ? ", " + e.term : "") + (e.teachers.length ? " (" + e.teachers.join(", ") + ")" : "")) });
        askMsg.textContent = out.already ? "Already asked. You'll find them in Canvas once someone gives access." : "Asked. Whoever looks after Canvas will give you access; the courses then show in Canvas, where you can look and copy from them.";
        askMsg.className = "status ok";
      } catch (e) { askMsg.textContent = e.message; askMsg.className = "status error"; ask.disabled = false; }
    } } }) : null;
    return el("details", { class: "sheet pad earlier-wrap", open: open || null }, [
      el("summary", { class: "sheet-h", text: "Earlier years of " + (c.code || "this course") + (years.length ? " (" + years.length + ")" : "") }),
      el("p", { class: "muted", text: "Canvas courses with the same code from earlier years, whoever taught them. Their summatives can be a unit's examples." + (data.me.lead ? "" : " You'll find the ones you taught; curriculum leads find every teacher's.") }),
      body, btn ? el("div", { class: "form-foot" }, [btn, msg]) : null,
      ask ? el("div", { class: "form-foot" }, [ask, askMsg]) : null,
    ]);
  }

  function unitCard(c, u, i) {
    const blank = !u.description && !u.big_ideas && !anyChecks(u) && !(u.examples || []).length && !u.materials && !(u.documents || []).length;
    if (blank) {
      return el("article", { class: "sheet unit" }, el("div", { class: "unit-head blank" }, [
        el("h4", { text: u.title || "Unit " + (i + 1) }), el("span", { class: "muted", text: "Not written yet" })]));
    }
    const rows = [];
    const row = (label, content) => rows.push(el("div", { class: "u-row" }, [el("div", { class: "u-label", text: label }), el("div", { class: "u-val" }, content)]));
    const missing = (text) => el("span", { class: "muted", text });
    row("Description", u.description ? el("p", { class: "prose", text: u.description }) : missing("Not written"));
    row(data.lists.big_idea_label, u.big_ideas ? el("p", { class: "prose", text: u.big_ideas }) : missing("Not written"));
    kinds().forEach((k, ki) => {
      const checked = checksOf(u, k.id).filter((s) => itemName(s.id));
      if (!checked.length && !k.per_department) return;
      row(k.name, checked.length ? el("ul", { class: "noted" }, checked.map((s) =>
        el("li", {}, [el("span", { class: ki === 0 ? "skill-chip" : "theme-chip", text: itemName(s.id) }), s.note ? " " + s.note : el("span", { class: "muted", text: " No sentence yet" })]))) : missing("None checked"));
    });
    const examples = (u.examples || []).map((id) => allSums(c).find((s) => s.id === id)).filter(Boolean);
    row("Example summatives", examples.length ? el("ul", { class: "plain" }, examples.map((s) => el("li", {}, [link(s.name, s.url),
      el("span", { class: "muted", text: " · " + data.types[s.type] + ", " + (s.from ? s.from + (s.by ? " (" + s.by + ")" : "") : shortDate(s.due_at)) })]))) : missing("None chosen"));
    row("Materials and texts", u.materials ? el("p", { class: "prose", text: u.materials }) : missing("Not listed"));
    if ((u.documents || []).length) row("Documents", el("ul", { class: "plain doc-list" }, u.documents.map((d) => el("li", {}, docLink(d)))));
    const links = (u.links || []).map(byKey).filter(Boolean);
    if (links.length) {
      row("Connects to", el("p", {}, links.flatMap((l, j) => [j ? ", " : "", el("a", { href: "#course/" + encodeURIComponent(l.key), text: l.name })])));
    }
    return el("article", { class: "sheet unit" }, [
      el("div", { class: "unit-head" }, [
        el("h4", { text: u.title || "Unit " + (i + 1) }),
        el("span", { class: "muted", text: u.sessions ? "About " + plural(u.sessions, "class session") : "" }),
      ]),
      el("div", { class: "u-rows" }, rows),
    ]);
  }

  function summativesTable(c, draft, startUnit) {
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
    const picked = new Set();
    const heads = ["Summative", "Due", "Type", "Example in"];
    const table = el("table", { class: "sums" }, [
      el("thead", {}, el("tr", {}, [startUnit ? el("th", { scope: "col" }, el("span", { class: "visually-hidden", text: "Choose" })) : null,
        ...heads.map((h) => el("th", { scope: "col", text: h }))])),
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
        startUnit ? el("td", { class: "pick-cell" }, el("input", { type: "checkbox", "aria-label": "Choose " + s.name,
          on: { change: (e) => { e.target.checked ? picked.add(s.id) : picked.delete(s.id); } } })) : null,
        el("td", {}, link(s.name, s.url)),
        el("td", { class: "when", text: shortDate(s.due_at) }),
        el("td", {}, typeCell),
        el("td", { class: "muted", text: (exampleOf[s.id] || []).join(", ") }),
      ]));
    }
    table.append(body);
    if (startUnit) {
      wrap.append(el("p", { class: "pad muted", text: "A quick way to start: check the summatives that belong together, then start a unit with them as its examples." }));
    }
    wrap.append(el("div", { class: "table-wrap" }, table));
    if (startUnit) {
      wrap.append(el("div", { class: "pad form-foot start-unit" }, el("button", { class: "control", type: "button", text: "Start a unit with the checked summatives",
        on: { click: () => { if (picked.size) startUnit([...picked]); } } })));
    }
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
      description: c.page.description || c.catalog || "",
      status: c.page.status || "draft",
      types: Object.assign({}, detail.types || {}),
      units: JSON.parse(JSON.stringify(c.page.units || [])).map((u, i, all) => Object.assign(
        { checks: {}, examples: [], links: [], documents: [] }, u, { _open: all.length === 1 || !unitWritten(u) })),
    };
  }

  function blankUnit() {
    return { id: uid(), title: "", sessions: "", description: "", big_ideas: "", checks: {}, examples: [], materials: "", links: [], documents: [] };
  }

  function renderEditor(c, detail) {
    const draft = editing.draft;
    const msg = el("p", { class: "status", role: "status" });
    const save = el("button", { class: "control primary", type: "button", text: "Save" });
    const cancel = el("button", { class: "control", type: "button", text: "Cancel", on: { click: () => { editing = null; renderCourseView(c, detail); } } });
    const ready = el("input", { type: "checkbox", id: "ready", checked: draft.status === "ready" || draft.status === "reviewed", on: { change: (e) => { draft.status = e.target.checked ? "ready" : "draft"; } } });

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

    const desc = el("textarea", { id: "desc", rows: "6", value: draft.description, on: { input: (e) => { draft.description = e.target.value; } } });
    const unitsBox = el("div", { class: "unit-editors" });
    const drawUnits = () => {
      unitsBox.replaceChildren(...draft.units.map((u, i) => unitEditor(c, draft, u, i, drawUnits)));
      if (!draft.units.length) unitsBox.append(el("p", { class: "muted", text: "No units yet." }));
    };
    drawUnits();

    const bar = el("div", { class: "save-bar" }, [save, cancel, msg]);
    view.replaceChildren(
      courseHead(c, detail, []),
      el("p", { class: "lede", text: "Describe the course as it is taught now. Open a unit to write it; check items from the shared lists and add a sentence on how each shows up." }),
      el("section", { class: "sheet" }, [el("div", { class: "field desc-field" }, [
        el("label", { for: "desc", text: "Course description" }),
        el("p", { class: "hint", text: !c.page.description && c.catalog
          ? "Filled in from the course catalog. Change it if the course is taught differently now; it's kept when you save. The course guide uses this text."
          : "What students study and why. If the course already has a description, paste it here. The course guide uses this text." }),
        desc,
        c.catalog && c.page.description && c.page.description.trim() !== c.catalog.trim()
          ? el("p", {}, el("button", { class: "control quiet", type: "button", text: "Use the catalog description", on: { click: () => {
            if (draft.description.trim() && !confirm("Replace this description with the one from the course catalog?")) return;
            draft.description = c.catalog; desc.value = c.catalog; desc.focus();
          } } })) : null])]),
      el("h3", { class: "section-h", text: "Units" }),
      unitsBox,
      el("p", { class: "unit-adds" }, [el("button", { class: "control", type: "button", text: "Add a unit", on: { click: () => {
        draft.units.push(Object.assign(blankUnit(), { _open: true })); drawUnits();
        const inputs = unitsBox.querySelectorAll(".unit-title"); if (inputs.length) inputs[inputs.length - 1].focus();
      } } }), c.source !== "manual" ? el("button", { class: "control", type: "button", text: "Start units from Canvas modules", on: { click: (e) => {
        const next = e.target.closest("p").nextElementSibling;
        if (next && next.classList.contains("modules-panel")) { next.remove(); return; }
        e.target.closest("p").after(modulesPanel(c, draft, () => { drawUnits(); const p = view.querySelector(".modules-panel"); if (p) p.remove(); unitsBox.scrollIntoView({ block: "start" }); }));
      } } }) : null]),
      c.source !== "manual" ? summativesTable(c, draft, (ids) => {
        draft.units.push(Object.assign(blankUnit(), { _open: true, examples: ids }));
        drawUnits();
        const inputs = unitsBox.querySelectorAll(".unit-title");
        if (inputs.length) { inputs[inputs.length - 1].scrollIntoView({ block: "center" }); inputs[inputs.length - 1].focus(); }
      }) : null,
      c.code ? earlierYearsBlock(c, detail, !(detail.earlier_years || []).length) : null,
      el("div", { class: "sheet ready-box" }, [el("label", { class: "check", for: "ready" }, [ready, " Ready for review"]),
        el("p", { class: "hint", text: c.page.status === "reviewed"
          ? "A curriculum lead has reviewed this page. If you change it, it goes back to them for review."
          : "While it's a draft, only " + c.department + " teachers and curriculum leads can read this page. Mark it ready to share it with everyone and send it to the curriculum leads for review." })]),
      bar,
    );
  }

  // For teachers who organize Canvas by unit: tick the modules that are
  // units, and each becomes one, in order, with its summatives as examples.
  function modulesPanel(c, draft, done) {
    const box = el("section", { class: "sheet pad modules-panel" }, [el("h3", { class: "sheet-h", text: "Start units from Canvas modules" }), status("", "Reading modules from Canvas…")]);
    (async () => {
      let out, docs = [];
      try { out = await api("/api/curriculum/courses/" + encodeURIComponent(c.key) + "/modules"); }
      catch (e) { box.replaceChildren(box.firstChild, status("error", e.message)); return; }
      try { docs = (await courseDocs(c)).documents; } catch (e) { docs = []; }
      const head = box.firstChild;
      if (!out.sources.length) {
        box.replaceChildren(head, el("p", { class: "muted", text: "No modules found in this course's Canvas courses" + (out.skipped.length ? " that you can open" : "") + ". Add units by hand instead." }));
        return;
      }
      const known = new Set(allSums(c).map((s) => s.id));
      let src = out.sources[0];
      const picked = new Set();
      const listBox = el("div");
      const addBtn = el("button", { class: "control primary", type: "button" });
      const sync = () => { addBtn.disabled = !picked.size; addBtn.textContent = picked.size ? "Add " + plural(picked.size, "unit") : "Add units"; };
      const draw = () => {
        picked.clear();
        src.modules.forEach((m) => { if (m.unit_like) picked.add(m.id); });
        listBox.replaceChildren(el("ul", { class: "plain module-list" }, src.modules.map((m) => {
          const cid = "mod" + m.id;
          const n = m.summatives.filter((id) => known.has(id)).length;
          const nd = docs.filter((d) => d.module_ids.indexOf(src.canvas_id + ":" + m.id) >= 0).length;
          return el("li", {}, el("label", { class: "check", for: cid }, [
            el("input", { type: "checkbox", id: cid, checked: picked.has(m.id), on: { change: (e) => { e.target.checked ? picked.add(m.id) : picked.delete(m.id); sync(); } } }),
            el("span", {}, [m.name || "Untitled module", el("span", { class: "muted", text: " · " + plural(m.items, "item") + (n ? ", " + plural(n, "summative") : "") + (nd ? ", " + plural(nd, "document") : "") })]),
          ]));
        })));
        sync();
      };
      const pick = out.sources.length > 1 ? el("select", { "aria-label": "Which Canvas course", on: { change: (e) => { src = out.sources.find((s) => String(s.canvas_id) === e.target.value); draw(); } } },
        out.sources.map((s) => el("option", { value: String(s.canvas_id), text: s.label }))) : el("p", { class: "muted", text: "From " + src.label + "." });
      addBtn.addEventListener("click", () => {
        const mods = src.modules.filter((m) => picked.has(m.id));
        const empty = draft.units.length === 1 && !draft.units[0].title && !draft.units[0].description;
        if (empty) draft.units = [];
        mods.forEach((m, i) => draft.units.push(Object.assign(blankUnit(), { title: m.name.replace(/^\s*unit\s*\d+\s*[:.\-\u2013\u2014]\s*/i, "") || m.name, examples: m.summatives.filter((id) => known.has(id)),
          documents: docs.filter((d) => d.module_ids.indexOf(src.canvas_id + ":" + m.id) >= 0).map(unitDoc).slice(0, 40), _open: i === 0 })));
        done();
      });
      draw();
      box.replaceChildren(head,
        el("p", { class: "muted", text: "Tick the modules that are units. Each becomes a unit, in order, titled like the module, with the summatives inside it as examples and the Google documents linked in it as its documents. Empty modules, and ones named like weeks or resources, start unticked. Nothing changes in Canvas, and nothing is saved until you choose Save." }),
        pick, listBox,
        out.skipped.length ? el("p", { class: "muted small", text: "Canvas wouldn't show you " + out.skipped.join("; ") + " (teachers can read only their own courses)." }) : null,
        el("div", { class: "form-foot" }, [addBtn]));
    })();
    return box;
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
      plural(checkCount(u), "item") + " checked", plural((u.examples || []).length, "example"),
      (u.documents || []).length ? plural(u.documents.length, "document") : "",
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

    // One box per shared list: checkboxes, each with a sentence.
    const listBoxes = kinds().map((k) => {
      u.checks[k.id] = checksOf(u, k.id).slice();
      const list = u.checks[k.id];
      const box = el("fieldset", { class: "field picks" }, [el("legend", { text: k.name }),
        el("p", { class: "hint", text: "Check what this unit really develops, and say in one sentence how it shows up." })]);
      let any = false;
      for (const group of groupsFor(k, c.department, new Set(list.map((x) => x.id)))) {
        if (!group.items.length) continue;
        any = true;
        if (k.per_department) box.append(el("p", { class: "pick-group", text: group.label }));
        for (const item of group.items) box.append(noteCheck(list, item, k.id));
      }
      if (!any) box.append(el("p", { class: "muted", text: "This list is empty. Curriculum leads add to it under Shared lists." }));
      return box;
    });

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
    const older = {};
    for (const s of c.earlierSums || []) (older[s.from + (s.by ? " (" + s.by + ")" : "")] = older[s.from + (s.by ? " (" + s.by + ")" : "")] || []).push(s);
    const olderKeys = Object.keys(older);
    if (olderKeys.length) {
      exBox.append(el("details", { class: "ex-older", open: (u.examples || []).some((x) => (c.earlierSums || []).some((s) => s.id === x)) || !c.summatives.length || null }, [
        el("summary", { text: "From earlier years of this course (" + olderKeys.length + ")" }),
        ...olderKeys.map((label) => el("div", {}, [el("p", { class: "hint", text: label }), el("div", { class: "ex-grid" }, older[label].map((s) => {
          const cid = id("ex" + s.id);
          return el("label", { class: "check", for: cid }, [
            el("input", { type: "checkbox", id: cid, checked: u.examples.includes(s.id), on: { change: (e) => {
              u.examples = e.target.checked ? u.examples.concat(s.id) : u.examples.filter((x) => x !== s.id);
            } } }),
            el("span", {}, [s.name, el("span", { class: "muted", text: " · " + shortDate(s.due_at) })]),
          ]);
        }))])),
      ]));
    }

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
        ...listBoxes.filter((b, j) => kinds()[j].per_department), exBox,
        input("materials", "Materials and texts", { rows: "2" }),
        docsField(c, u),
        ...listBoxes.filter((b, j) => !kinds()[j].per_department), linkBox,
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

  // A unit's documents: chosen from the Google documents linked in this
  // course's Canvas (grouped by module), or pasted.
  function docsField(c, u) {
    u.documents = (u.documents || []).slice();
    const has = (key) => u.documents.some((d) => d.key === key);
    const ticks = [];
    const syncTicks = () => ticks.forEach(([box, key]) => { box.checked = has(key); });
    const chosen = el("ul", { class: "plain doc-list" });
    const drawChosen = () => {
      chosen.replaceChildren(...(u.documents.length ? u.documents.map((d) => el("li", {}, [docLink(d), " ",
        el("button", { class: "control quiet small", type: "button", text: "Remove", "aria-label": "Remove " + d.title, on: { click: () => {
          u.documents = u.documents.filter((x) => x.key !== d.key); drawChosen(); syncTicks();
          chosen.closest("details.unit-edit").dispatchEvent(new Event("change"));
        } } })]))
        : [el("li", { class: "muted", text: "None yet." })]));
    };
    const toggle = (d, on) => {
      if (on && !has(d.key)) u.documents.push(unitDoc(d));
      if (!on) u.documents = u.documents.filter((x) => x.key !== d.key);
      drawChosen(); syncTicks();
    };
    drawChosen();

    const tick = (d, extra) => {
      const cid = "doc-" + uid();
      const box = el("input", { type: "checkbox", id: cid, checked: has(d.key), on: { change: (e) => toggle(d, e.target.checked) } });
      ticks.push([box, d.key]);
      const note = accessNote(d);
      return el("div", { class: "doc-pick" }, [
        el("label", { class: "check", for: cid }, [box, " ", docKind(d), " ", el("span", { text: d.title || d.link_text || d.url })]),
        el("p", { class: "doc-meta" }, [
          (d.places || []).slice(0, 2).map(placeText).join("; "),
          note ? el("span", { class: note.warn ? "doc-warn" : "", text: (d.places || []).length ? " · " + note.text : note.text }) : null,
          d.also_in && d.also_in.length ? " · Also in " + d.also_in.join(", ") : "",
          " · ", link("Open", d.url),
        ]),
        extra || null,
      ]);
    };

    const picker = el("details", { class: "doc-picker" }, [
      el("summary", { text: "Choose from documents linked in Canvas" + (c.doc_count ? " (" + c.doc_count + ")" : "") }),
    ]);
    const body = el("div", { class: "doc-picker-body" }, status("", "Looking for documents linked in Canvas…"));
    picker.append(body);
    const fill = async () => {
      let out;
      try { out = await courseDocs(c); } catch (e) { body.replaceChildren(status("error", e.message)); return; }
      const docs = out.documents;
      const notes = [];
      if (out.problem) notes.push(status("error", out.problem));
      if (out.skipped.length) notes.push(el("p", { class: "hint", text: "Canvas wouldn't show this course's " + out.skipped.join(" or ") + ", so links there aren't listed. Ask an Insights admin to check the setup." }));
      if (!docs.length) {
        body.replaceChildren(...notes, el("p", { class: "muted", text: "No Google Docs, Slides, Sheets, Forms or Drive folders are linked in this course's Canvas modules, assignments, pages or syllabus" + (out.fetched_at ? " (read " + ago(out.fetched_at) + ")" : "") + ". Paste a link below instead." }), againBtn());
        return;
      }
      // Group by Canvas module; the module named like this unit comes first and open.
      const norm = (t) => (t || "").toLowerCase().replace(/^\s*unit\s*\d+\s*[:.\-\u2013\u2014]\s*/, "").replace(/[^a-z0-9]+/g, " ").trim();
      const title = norm(u.title);
      const groups = new Map();
      for (const d of docs) {
        const m = (d.places || []).find((p) => p.module);
        const name = m ? m.module : "Not in a module";
        if (!groups.has(name)) groups.set(name, []);
        groups.get(name).push(d);
      }
      const names = [...groups.keys()].sort((a, b) => {
        const am = title && norm(a) && (norm(a).indexOf(title) >= 0 || title.indexOf(norm(a)) >= 0);
        const bm = title && norm(b) && (norm(b).indexOf(title) >= 0 || title.indexOf(norm(b)) >= 0);
        if (am !== bm) return am ? -1 : 1;
        if ((a === "Not in a module") !== (b === "Not in a module")) return a === "Not in a module" ? 1 : -1;
        return 0;
      });
      ticks.length = 0;
      body.replaceChildren(...notes,
        out.drive ? null : el("p", { class: "hint", text: "Titles are the words of each link in Canvas." }),
        ...names.map((name, gi) => el("details", { class: "doc-group", open: gi === 0 || groups.size === 1 || null }, [
          el("summary", { text: name + " (" + groups.get(name).length + ")" }),
          ...groups.get(name).map((d) => tick(d, d.children && d.children.length ? el("details", { class: "doc-children" }, [
            el("summary", { text: "In this folder (" + d.children.length + ")" }),
            ...d.children.map((ch) => tick(Object.assign({ places: [] }, ch))),
          ]) : null)),
        ])),
        againBtn());
    };
    const againBtn = () => {
      const msg = el("span", { class: "status", role: "status" });
      const btn = el("button", { class: "control quiet", type: "button", text: "Look in Canvas again", on: { click: async () => {
        btn.disabled = true; msg.textContent = "Reading Canvas…"; msg.className = "status";
        try { await api("/api/curriculum/refresh", {}); if (editing) editing.docs = null; await fill(); }
        catch (e) { msg.textContent = e.message; msg.className = "status error"; btn.disabled = false; }
      } } });
      return el("div", { class: "form-foot" }, [btn, msg]);
    };
    picker.addEventListener("toggle", () => { if (picker.open && !picker.dataset.loaded) { picker.dataset.loaded = "1"; fill(); } });

    // Paste any link.
    const urlId = "u" + u.id + "-docurl";
    const url = el("input", { type: "url", id: urlId, placeholder: "https://…", maxlength: "500" });
    const name = el("input", { type: "text", "aria-label": "What it is", placeholder: "What it is (optional)", maxlength: "200" });
    const pasteMsg = el("span", { class: "status", role: "status" });
    const add = el("button", { class: "control", type: "button", text: "Add link", on: { click: () => {
      const v = url.value.trim();
      if (!/^https:\/\/[^\s/]+\.[^\s]+$/.test(v)) { pasteMsg.textContent = "Paste a web address starting with https://"; pasteMsg.className = "status error"; url.focus(); return; }
      if (!u.documents.some((d) => d.url === v)) u.documents.push({ key: "new:" + v, url: v, title: name.value.trim() || v, kind: "link" });
      url.value = ""; name.value = ""; pasteMsg.textContent = ""; drawChosen();
    } } });

    return el("fieldset", { class: "field picks docs-field" }, [
      el("legend", { text: "Documents" }),
      el("p", { class: "hint", text: "Handouts, slides, folders and other documents for this unit. Teachers and leads who read the page can open them if Drive lets them." }),
      chosen, picker,
      el("div", { class: "doc-paste" }, [el("label", { for: urlId, text: "Or paste a link" }), el("div", { class: "doc-paste-row" }, [url, name, add]), pasteMsg]),
    ]);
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
      el("label", { class: "check", for: cid, title: item.description || null }, [box, " " + item.name + (item.retired ? " (retired)" : "")]),
      note,
    ]);
  }

  // --- Vertical alignment ----------------------------------------------------------

  function deptPicker(active, base, suffix) {
    const sel = el("select", { id: "dept", "data-filter": "", on: { change: (e) => { location.hash = base + "/" + encodeURIComponent(e.target.value) + (suffix ? "/" + encodeURIComponent(suffix) : ""); } } },
      data.departments.map((d) => el("option", { value: d, text: d, selected: d === active })));
    return el("label", { class: "inline-pick", for: "dept" }, ["Department ", sel]);
  }

  function renderAlign(arg) {
    renderNav("align");
    if (!data.departments.length) { view.replaceChildren(status("", "No courses here yet.")); return; }
    let [dept, kindId] = (arg || "").split("/");
    dept = data.departments.includes(dept) ? dept : data.departments[0];
    const kind = kinds().find((k) => k.id === kindId) || kinds()[0];
    if (!kind) { view.replaceChildren(status("", "There are no shared lists yet.")); return; }
    const courses = deptCourses(dept);
    const used = new Set(courses.flatMap((c) => c.page.units.flatMap((u) => checksOf(u, kind.id).map((x) => x.id))));
    const groups = groupsFor(kind, dept, used);
    const hidden = courses.filter((c) => c.page.private).length;
    const kindSel = el("select", { id: "kind", "data-filter": "", on: { change: (e) => { location.hash = "#align/" + encodeURIComponent(dept) + "/" + encodeURIComponent(e.target.value); } } },
      kinds().map((k) => el("option", { value: k.id, text: k.name, selected: k.id === kind.id })));
    const noun = kind.name.toLowerCase();
    const parts = [
      el("div", { class: "view-head" }, [deptPicker(dept, "#align", kind.id), el("label", { class: "inline-pick", for: "kind" }, ["List ", kindSel])]),
      el("p", { class: "lede", text: "Where each of the " + noun + " shows up across " + dept + ". A cell fills in when a teacher checks it on a unit." }),
      hidden ? el("p", { class: "note-bar", text: plural(hidden, "course page") + " in " + dept + (hidden === 1 ? " is" : " are") + " still a draft, so " + (hidden === 1 ? "it isn't" : "they aren't") + " shown here until " + (hidden === 1 ? "it's" : "they're") + " marked ready." }) : null,
    ];
    const hasItems = groups.some((g) => g.items.length);
    if (!hasItems) {
      parts.push(el("div", { class: "sheet pad empty-state" }, [
        el("p", { text: "There's nothing on the " + noun + " list" + (kind.per_department ? " for " + dept + " or the whole school" : "") + " yet. Once curriculum leads add to it, and teachers check items on their units, this grid shows where each one is taught." }),
        data.me.lead ? el("p", {}, el("a", { href: "#lists/" + encodeURIComponent(kind.id), text: "Add to the list" })) : null,
      ]));
    } else {
      const table = el("table", { class: "align" });
      table.append(el("thead", {}, el("tr", {}, [el("th", { scope: "col", text: kind.name }),
        ...courses.map((c) => el("th", { scope: "col" }, [el("span", { class: "muted", text: c.code }), el("a", { href: "#course/" + encodeURIComponent(c.key), text: c.name })]))])));
      const body = el("tbody");
      for (const g of groups) {
        if (!g.items.length) continue;
        body.append(el("tr", { class: "group" }, el("th", { scope: "colgroup", colspan: String(courses.length + 1), text: g.label })));
        for (const s of g.items) {
          let n = 0;
          const cells = courses.map((c) => {
            const hits = c.page.units.map((u) => ({ u, s: checksOf(u, kind.id).find((x) => x.id === s.id) })).filter((h) => h.s);
            if (hits.length) n += 1;
            return el("td", { class: hits.length ? "hit" : "miss" }, hits.length ? hits.map((h) =>
              el("div", { class: "hit-item" }, [el("span", { class: "hit-unit", text: "✓ " + (h.u.title || "Untitled unit") }), h.s.note ? el("span", { class: "hit-note", text: h.s.note }) : null]))
              : el("span", { class: "visually-hidden", text: "Not checked" }));
          });
          body.append(el("tr", {}, [el("th", { scope: "row" }, [s.name + (s.retired ? " (retired)" : ""), el("span", { class: "muted block", text: n ? "In " + n + " of " + courses.length : "Not checked in any course" })]), ...cells]));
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
        el("h2", { class: "sheet-h", text: "How " + dept + " assesses, from Canvas" }),
        el("p", { class: "pad muted", text: "Counts of this year's summatives by type. Useful for spotting gaps before units are checked against the lists." }),
        notes.length ? el("ul", { class: "findings" }, notes.map((n) => el("li", { text: n }))) : null,
        el("div", { class: "table-wrap" }, t),
      ]));
    }
    view.replaceChildren(...parts);
  }

  // --- Across departments: where one list item shows up school-wide ---------------

  function renderAcross(arg) {
    renderNav("across");
    let [kindId, itemId] = (arg || "").split("/");
    const kind = kinds().find((k) => k.id === kindId) || kinds().find((k) => !k.per_department) || kinds()[0];
    if (!kind) { view.replaceChildren(status("", "There are no shared lists yet.")); return; }
    const kindChips = el("div", { class: "chips" }, kinds().map((k) =>
      el("a", { class: "chip", href: "#across/" + encodeURIComponent(k.id), "aria-current": k.id === kind.id ? "true" : null, text: k.name })));
    const items = (data.lists.items || []).filter((i) => i.kind === kind.id && !i.retired);
    const lede = el("p", { class: "lede", text: "Where one item shows up in everything we teach, across departments. Teachers check it on a unit and say how it shows up." });
    if (!items.length) {
      view.replaceChildren(lede, kindChips, el("div", { class: "sheet pad empty-state" }, [
        el("p", { text: "The " + kind.name.toLowerCase() + " list is empty. Once curriculum leads add to it and teachers check items on their units, this page gathers where each one shows up." }),
        data.me.lead ? el("p", {}, el("a", { href: "#lists/" + encodeURIComponent(kind.id), text: "Add to the list" })) : null,
      ]));
      return;
    }
    const item = items.find((i) => i.id === itemId) || items[0];
    const pick = el("select", { id: "item", "data-filter": "", on: { change: (e) => { location.hash = "#across/" + encodeURIComponent(kind.id) + "/" + encodeURIComponent(e.target.value); } } },
      items.map((i) => el("option", { value: i.id, text: i.name + (i.department ? " (" + i.department + ")" : ""), selected: i.id === item.id })));
    const byDept = data.departments.map((dept) => {
      const rows = [];
      for (const c of deptCourses(dept)) for (const u of c.page.units) {
        const hit = checksOf(u, kind.id).find((x) => x.id === item.id);
        if (hit) rows.push({ c, u, note: hit.note });
      }
      return { dept, rows };
    });
    const total = byDept.reduce((a, d) => a + d.rows.length, 0);
    const drafts = data.courses.filter((c) => c.page.private).length;
    const list = el("section", { class: "sheet" }, [
      el("div", { class: "pad" }, [el("h2", { class: "theme-title", text: item.name }), item.description ? el("p", { class: "muted", text: item.description }) : null]),
      ...byDept.filter((d) => d.rows.length).map((d) => el("div", { class: "theme-dept" }, [
        el("h3", { text: d.dept }),
        el("ul", { class: "plain" }, d.rows.map((r) => el("li", {}, [
          el("span", {}, [el("a", { href: "#course/" + encodeURIComponent(r.c.key), text: r.c.name }), ", " + (r.u.title || "untitled unit")]),
          r.note ? el("span", { class: "block", text: r.note }) : el("span", { class: "block muted", text: "No sentence yet" }),
        ]))),
      ])),
      total ? null : el("p", { class: "pad muted", text: "No units check this yet." }),
    ]);
    const counts = el("section", { class: "sheet pad" }, [
      el("h3", { class: "sheet-h", text: "Units by department" }),
      el("dl", { class: "counts" }, byDept.flatMap((d) => [el("dt", { text: d.dept }), el("dd", { class: d.rows.length ? "" : "muted", text: d.rows.length || "None yet" })])),
      el("p", { class: "fine", text: "A gap is a question for the department, not a judgment." }),
      drafts ? el("p", { class: "fine", text: plural(drafts, "draft page") + " from other departments " + (drafts === 1 ? "isn't" : "aren't") + " counted until marked ready." }) : null,
    ]);
    view.replaceChildren(lede, kindChips, el("label", { class: "inline-pick", for: "item" }, [kind.name.replace(/s$/, "") + " ", pick]), el("div", { class: "split" }, [list, counts]));
  }

  // --- SVG helpers -------------------------------------------------------------

  const SVGNS = "http://www.w3.org/2000/svg";
  function svg(tag, attrs, children) {
    const node = document.createElementNS(SVGNS, tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v === null || v === undefined || v === false) continue;
      if (k === "text") node.textContent = v;
      else if (k === "on") for (const [ev, fn] of Object.entries(v)) node.addEventListener(ev, fn);
      else node.setAttribute(k, String(v));
    }
    for (const c of [].concat(children || [])) if (c) node.append(c);
    return node;
  }
  function clip(text, n) { text = text || ""; return text.length > n ? text.slice(0, n - 1).trimEnd() + "…" : text; }
  // One tooltip for a chart: follows the pointer, or the focused mark.
  function tooltipFor(wrap) {
    const tip = el("div", { class: "viz-tip", role: "tooltip", hidden: true });
    wrap.append(tip);
    return {
      show(target, lines) {
        tip.replaceChildren(...lines.map((l, i) => el(i ? "span" : "strong", { class: "block", text: l })));
        tip.hidden = false;
        const box = wrap.getBoundingClientRect(), r = target.getBoundingClientRect();
        let left = r.left - box.left + wrap.scrollLeft + r.width / 2 + 12;
        if (left + 260 > wrap.scrollLeft + box.width) left = r.left - box.left + wrap.scrollLeft - 262;
        tip.style.left = Math.max(4, left) + "px";
        tip.style.top = Math.max(4, r.top - box.top + r.height / 2 - 18) + "px";
      },
      hide() { tip.hidden = true; },
    };
  }

  // --- Timeline: every summative on its due date, and units where they fall ------

  function grades(g) {
    const out = new Set();
    for (const part of String(g || "").split(/[,;/ ]+/)) {
      const m = part.match(/^(\d{1,2})\s*[-\u2013\u2014]\s*(\d{1,2})$/);
      if (m) { for (let x = +m[1]; x <= +m[2] && x - m[1] < 13; x++) out.add(x); }
      else if (/^\d{1,2}$/.test(part)) out.add(+part);
    }
    return [...out];
  }
  const DAY = 86400000;
  function weekOf(t) { const d = new Date(t); d.setHours(0, 0, 0, 0); d.setDate(d.getDate() - ((d.getDay() + 6) % 7)); return d.getTime(); }

  function renderTimeline(arg) {
    renderNav("timeline");
    let [by, dept, typeArg] = (arg || "").split("/");
    by = ["grade", "course", "department"].indexOf(by) >= 0 ? by : "grade";
    dept = data.departments.indexOf(dept) >= 0 ? dept : "";
    const shownTypes = new Set((typeArg || "").split(",").filter((t) => data.types[t]));
    const typeOn = (t) => !shownTypes.size || shownTypes.has(t);
    const go = (b, d, ts) => { location.hash = "#timeline/" + b + "/" + encodeURIComponent(d) + "/" + [...ts].join(","); };

    const courses = data.courses.filter((c) => !dept || c.department === dept);
    const items = [];
    for (const c of courses) for (const s of c.summatives) {
      if (!s.due_at || !typeOn(s.type)) continue;
      items.push({ c, s, t: new Date(s.due_at).getTime() });
    }
    const undated = courses.reduce((n, c) => n + c.summatives.filter((s) => !s.due_at && typeOn(s.type)).length, 0);

    // Lanes.
    let lanes = [];
    if (by === "grade") {
      const byGrade = new Map();
      for (const c of courses) for (const g of (grades(c.grades).length ? grades(c.grades) : ["none"])) {
        if (!byGrade.has(g)) byGrade.set(g, []);
        byGrade.get(g).push(c);
      }
      const keys = [...byGrade.keys()].sort((a, b) => (a === "none") - (b === "none") || a - b);
      lanes = keys.map((g) => ({ label: g === "none" ? "No grade" : "Grade " + g, courses: new Set(byGrade.get(g)), muted: g === "none" }));
    } else if (by === "department") {
      lanes = data.departments.filter((d) => !dept || d === dept).map((d) => ({ label: d, courses: new Set(courses.filter((c) => c.department === d)) }));
    } else {
      for (const d of data.departments.filter((d) => !dept || d === dept)) {
        const dc = courses.filter((c) => c.department === d);
        if (!dc.length) continue;
        lanes.push({ header: d });
        for (const c of dc) lanes.push({ label: c.name, sub: c.code, courses: new Set([c]), course: c });
      }
    }
    lanes = lanes.filter((l) => l.header || l.courses.size);

    // Controls: one row above the chart.
    const bySel = el("select", { id: "tlBy", on: { change: (e) => go(e.target.value, dept, shownTypes) } },
      [["grade", "Grade"], ["course", "Course"], ["department", "Department"]].map(([v, t]) => el("option", { value: v, text: t, selected: v === by })));
    const deptSel = el("select", { id: "tlDept", on: { change: (e) => go(by, e.target.value, shownTypes) } },
      [el("option", { value: "", text: "Every department", selected: !dept })].concat(data.departments.map((d) => el("option", { value: d, text: d, selected: d === dept }))));
    const chips = el("div", { class: "chips type-chips", role: "group", "aria-label": "Summative types" }, TYPE_ORDER.map((t) => {
      const on = typeOn(t);
      return el("button", { type: "button", class: "chip", "aria-pressed": on ? "true" : "false", on: { click: () => {
        const next = new Set(shownTypes.size ? shownTypes : TYPE_ORDER);
        on ? next.delete(t) : next.add(t);
        go(by, dept, next.size === TYPE_ORDER.length || !next.size ? new Set() : next);
      } } }, [el("span", { class: "type-swatch type-" + t }), data.types[t]]);
    }));
    const controls = el("div", { class: "view-head viz-filters" }, [
      el("label", { class: "inline-pick", for: "tlBy" }, ["Rows by ", bySel]),
      el("label", { class: "inline-pick", for: "tlDept" }, ["Show ", deptSel]),
      chips,
    ]);
    const lede = el("p", { class: "lede", text: by === "course"
      ? "Every summative on its due date in Canvas, course by course. A bar above a course's summatives is a unit, from its first example summative to its last."
      : "Every summative on its due date in Canvas, by " + (by === "grade" ? "grade" : "department") + ". The shading under each row is how many fall in that week; darker is busier." });

    if (!items.length) {
      view.replaceChildren(lede, controls, el("div", { class: "sheet pad empty-state" }, el("p", {
        text: data.courses.some((c) => c.summatives.length) ? "No summatives with due dates match these choices." : "No summatives with due dates in Canvas yet." })));
      return;
    }

    // Time scale: the school year, trimmed to the months with summatives.
    const ys = new Date((data.year_start || data.year.slice(0, 4) + "-08-01") + "T00:00:00");
    const month = (d, n) => new Date(d.getFullYear(), d.getMonth() + n, 1);
    const tMin = Math.min(...items.map((i) => i.t)), tMax = Math.max(...items.map((i) => i.t));
    let start = month(ys, 1), end = month(ys, 11);
    if (tMin < start.getTime()) start = month(new Date(tMin), 0);
    if (tMax >= end.getTime()) end = month(new Date(tMax), 1);
    const wrap = el("div", { class: "viz-wrap sheet" });
    view.replaceChildren(lede, controls, wrap);
    const narrow = (wrap.clientWidth || 900) < 600;
    const W = Math.max(narrow ? 620 : 760, Math.round(wrap.clientWidth || 900)), padR = 16;
    const labelW = by === "course" ? (narrow ? 150 : 210) : (narrow ? 92 : 140);
    // Row names sit in their own column that stays put while the chart scrolls.
    const PW = W - labelW;
    const x = (t) => 6 + (t - start.getTime()) / (end.getTime() - start.getTime()) * (PW - padR - 6);
    const ROW = by === "course" ? 44 : 40, HEAD = 26, TOP = 30;
    let y = TOP;
    const rows = [];
    for (const l of lanes) { rows.push({ l, y, h: l.header ? HEAD : ROW }); y += l.header ? HEAD : ROW; }
    const H = y + 24;
    const chart = svg("svg", { class: "viz timeline", viewBox: "0 0 " + PW + " " + H, width: PW, height: H, role: "group", "aria-label": "Timeline of summatives" });
    const names = el("div", { class: "tl-names" });
    names.style.width = labelW + "px"; names.style.height = H + "px";
    const place = (node, top, height) => { node.style.top = top + "px"; node.style.height = height + "px"; names.append(node); };

    // Months.
    for (let m = new Date(start); m < end; m = month(m, 1)) {
      const x0 = x(m.getTime()), x1 = x(month(m, 1).getTime());
      chart.append(svg("line", { class: "grid", x1: x0, x2: x0, y1: TOP - 6, y2: H - 24 }));
      const withYear = m.getMonth() === 0 || m.getTime() === start.getTime();
      chart.append(svg("text", { class: "axis", x: (x0 + x1) / 2, y: 16, "text-anchor": "middle",
        text: m.toLocaleDateString(undefined, withYear ? { month: "short", year: "numeric" } : { month: "short" }) }));
    }
    const tip = tooltipFor(wrap);
    const findings = [];
    const listRows = [];
    // Layers: row backgrounds and shading, then today's line, then the marks.
    const bgG = svg("g"), midG = svg("g");
    chart.append(bgG, midG);

    for (const { l, y: ry, h } of rows) {
      if (l.header) {
        place(el("div", { class: "tl-name tl-head", text: l.header }), ry, h);
        continue;
      }
      bgG.append(svg("rect", { class: "lane", x: 0, y: ry + 2, width: PW, height: h - 4 }));
      place(el("div", { class: "tl-name" + (l.muted ? " muted" : "") }, l.course
        ? el("a", { href: "#course/" + encodeURIComponent(l.course.key), title: l.label, text: l.label }) : l.label), ry + 2, h - 4);
      const mine = items.filter((i) => l.courses.has(i.c));
      // Busy weeks, as shading under the row (by grade or department).
      if (by !== "course") {
        const weeks = new Map();
        for (const i of mine) { const w = weekOf(i.t); weeks.set(w, (weeks.get(w) || 0) + 1); }
        let top = null;
        for (const [w, n] of weeks) {
          const lvl = n >= 6 ? 4 : n >= 4 ? 3 : n >= 2 ? 2 : 1;
          bgG.append(svg("rect", { class: "heat heat-" + lvl, x: x(w), y: ry + 4, width: Math.max(2, x(w + 7 * DAY) - x(w) - 1), height: h - 8, rx: 2 }));
          if (!top || n > top[1]) top = [w, n];
        }
        if (top && top[1] >= 3 && !l.muted) {
          const cs = new Set(mine.filter((i) => weekOf(i.t) === top[0]).map((i) => i.c.key)).size;
          findings.push(l.label + ": busiest week starts " + shortDate(new Date(top[0]).toISOString()) + ", with " + plural(top[1], "summative") + " in " + plural(cs, "course") + ".");
        }
      }
      // Units: from their first example summative to their last.
      if (l.course) {
        const sums = allSums(l.course);
        l.course.page.units.forEach((u, ui) => {
          const ts = (u.examples || []).map((id) => sums.find((s) => s.id === id)).filter((s) => s && s.due_at && !s.from).map((s) => new Date(s.due_at).getTime());
          if (!ts.length) return;
          const x0 = x(Math.min(...ts)) - 4, x1 = x(Math.max(...ts)) + 4, bw = Math.max(8, x1 - x0);
          const name = u.title || "Unit " + (ui + 1);
          const bar = svg("g", { class: "unit-band", tabindex: "0", "aria-label": "Unit: " + name }, [
            svg("rect", { x: x0, y: ry + 3, width: bw, height: 14, rx: 4 }),
            bw > 40 ? svg("text", { class: "unit-label", x: x0 + 5, y: ry + 13.5, text: clip(name, Math.floor((bw - 8) / 6)) }) : null]);
          const lines = ["Unit " + (ui + 1) + ": " + (u.title || "untitled"), plural(ts.length, "example summative") + ", " + shortDate(new Date(Math.min(...ts)).toISOString()) + " to " + shortDate(new Date(Math.max(...ts)).toISOString())];
          bar.addEventListener("mouseenter", () => tip.show(bar, lines)); bar.addEventListener("focus", () => tip.show(bar, lines));
          bar.addEventListener("mouseleave", tip.hide); bar.addEventListener("blur", tip.hide);
          chart.append(bar);
        });
      }
      // Summatives: one dot each; same-day ones stack.
      const day = new Map();
      const cy = ry + h / 2 + (by === "course" ? 8 : 0);
      for (const i of mine.sort((a, b) => a.t - b.t)) {
        const d = Math.floor(i.t / DAY), n = day.get(d) || 0;
        day.set(d, n + 1);
        const off = Math.max(-12, Math.min(12, n === 0 ? 0 : (n % 2 ? -1 : 1) * Math.ceil(n / 2) * 7));
        const lines = [i.s.name, i.c.name + " · " + data.types[i.s.type] + " · " + fullDate(i.s.due_at)];
        const dot = svg("circle", { class: "dot t-" + i.s.type, cx: x(i.t), cy: cy + off, r: 5 });
        const target = svg("a", { href: safeUrl(i.s.url) || "#course/" + encodeURIComponent(i.c.key), target: safeUrl(i.s.url) ? "_blank" : null,
          rel: "noopener", "aria-label": lines.join(", ") }, [svg("circle", { class: "hit", cx: x(i.t), cy: cy + off, r: 9 }), dot]);
        target.addEventListener("mouseenter", () => tip.show(dot, lines)); target.addEventListener("focus", () => tip.show(dot, lines));
        target.addEventListener("mouseleave", tip.hide); target.addEventListener("blur", tip.hide);
        chart.append(target);
        listRows.push({ lane: l.label, i });
      }
    }
    // Today.
    const now = Date.now();
    if (now > start.getTime() && now < end.getTime()) {
      midG.append(svg("line", { class: "today", x1: x(now), x2: x(now), y1: TOP - 6, y2: H - 20 }));
      chart.append(svg("text", { class: "today-label", x: x(now), y: H - 6, "text-anchor": "middle", text: "Today" }));
    }
    wrap.append(el("div", { class: "tl-row" }, [names, chart]));
    // On a phone the chart scrolls sideways: start it at today.
    if (wrap.scrollWidth > wrap.clientWidth && now > start.getTime() && now < end.getTime()) wrap.scrollLeft = Math.max(0, labelW + x(now) - wrap.clientWidth * 0.6);

    const notPlaced = by === "course" ? courses.reduce((n, c) => n + c.page.units.filter((u) => !(u.examples || []).some((id) => { const s = c.summatives.find((x) => x.id === id); return s && s.due_at; })).length, 0) : 0;
    const after = [];
    if (findings.length) after.push(el("section", { class: "sheet pad" }, [el("h3", { class: "sheet-h", text: "Busiest weeks" }),
      el("ul", { class: "findings" }, findings.map((f) => el("li", { text: f }))),
      el("p", { class: "fine", text: "Counts every summative in Canvas for those courses, so a student sees only the ones in their own classes." })]));
    const notes = [];
    if (undated) notes.push(plural(undated, "summative") + " with no due date in Canvas " + (undated === 1 ? "isn't" : "aren't") + " shown.");
    if (notPlaced) notes.push(plural(notPlaced, "unit") + " with no dated example summatives " + (notPlaced === 1 ? "isn't" : "aren't") + " placed.");
    if (by === "grade" && lanes.some((l) => l.muted)) notes.push("Courses with no grade set are in their own row" + (data.me.lead ? "; set grades under Shared lists → Courses." : "."));
    if (notes.length) after.push(el("p", { class: "fine", text: notes.join(" ") }));
    // The same, as a list by week.
    const weeks = new Map();
    for (const r of listRows) { const w = weekOf(r.i.t); if (!weeks.has(w)) weeks.set(w, []); weeks.get(w).push(r); }
    after.push(el("details", { class: "sheet pad" }, [el("summary", { text: "As a list, week by week" }),
      el("div", { class: "table-wrap" }, el("table", { class: "sums" }, [
        el("thead", {}, el("tr", {}, ["Week of", by === "course" ? "Course" : by === "grade" ? "Grade" : "Department", "Summative", "Type"].map((h) => el("th", { scope: "col", text: h })))),
        el("tbody", {}, [...weeks.keys()].sort((a, b) => a - b).flatMap((w) => weeks.get(w).map((r, j) => el("tr", {}, [
          el("td", { class: "when", text: j ? "" : shortDate(new Date(w).toISOString()) }), el("td", { text: r.lane }),
          el("td", {}, [link(r.i.s.name, r.i.s.url), by === "course" ? null : el("span", { class: "muted", text: " · " + r.i.c.name })]),
          el("td", { text: data.types[r.i.s.type] })])))),
      ]))]));
    view.append(...after);
  }

  // --- Connections: start from one course, list item or document --------------

  function buildGraph() {
    const nodes = new Map(), adj = new Map();
    const node = (id, kind, label, extra) => {
      if (!nodes.has(id)) { nodes.set(id, Object.assign({ id, kind, label }, extra || {})); adj.set(id, new Map()); }
      return nodes.get(id);
    };
    const tie = (a, b, why) => {
      if (a === b) return;
      for (const [p, q] of [[a, b], [b, a]]) {
        const m = adj.get(p);
        const e = m.get(q) || { weight: 0, why: [] };
        e.weight += 1;
        if (why && e.why.indexOf(why) < 0 && e.why.length < 6) e.why.push(why);
        m.set(q, e);
      }
    };
    const kindIndex = {};
    kinds().forEach((k, i) => { kindIndex[k.id] = i; });
    for (const c of data.courses) node("c:" + c.key, "course", c.name, { course: c, sub: [c.code, c.department].filter(Boolean).join(" · ") });
    for (const c of data.courses) {
      const cid = "c:" + c.key;
      c.page.units.forEach((u, ui) => {
        const unit = u.title || "Unit " + (ui + 1);
        for (const k of kinds()) for (const ch of checksOf(u, k.id)) {
          const it = itemById(ch.id);
          if (!it) continue;
          node("i:" + it.id, kindIndex[k.id] === 0 ? "item0" : "item", it.name, { list: k.name, sub: k.name.replace(/s$/, "") + (it.department ? " · " + it.department : "") });
          tie(cid, "i:" + it.id, unit + (ch.note ? ": " + ch.note : ""));
        }
        for (const l of u.links || []) if (byKey(l)) tie(cid, "c:" + l, "“" + unit + "” connects to " + byKey(l).name);
        for (const d of u.documents || []) {
          node("d:" + d.key, "doc", d.title, { url: d.url, sub: DOC_KINDS[d.kind] || "Link" });
          tie(cid, "d:" + d.key, "On the unit “" + unit + "”");
        }
      });
    }
    for (const [key, after] of Object.entries(data.prereqs || {})) for (const p of after) {
      if (nodes.has("c:" + key) && nodes.has("c:" + p)) tie("c:" + key, "c:" + p, byKey(key).name + " comes after " + byKey(p).name);
    }
    for (const d of data.shared_docs || []) {
      node("d:" + d.key, "doc", d.title || "Untitled document", { url: d.url, sub: DOC_KINDS[d.kind] || "Link" });
      for (const k of d.keys) if (nodes.has("c:" + k) && !adj.get("c:" + k).has("d:" + d.key)) tie("c:" + k, "d:" + d.key, "Linked in its Canvas course");
    }
    return { nodes, adj };
  }

  const GRAPH_KINDS = [["course", "Course"], ["item0", ""], ["item", ""], ["doc", "Document"]];
  let graphTrail = [];

  function renderGraph(arg) {
    renderNav("graph");
    const g = buildGraph();
    const first = (data.me.keys || []).map((k) => "c:" + k).find((id) => g.nodes.has(id)) || [...g.nodes.keys()][0];
    const id = g.nodes.has(arg) ? arg : first;
    const lede = el("p", { class: "lede", text: "Pick a course, a skill or theme, or a document, and see what it's connected to: the lists its units check, courses its units link to or come after, and documents. Click anything to explore from there." });
    if (!id) {
      view.replaceChildren(lede, el("div", { class: "sheet pad empty-state" }, el("p", { text: "There are no courses here yet." })));
      return;
    }
    const center = g.nodes.get(id);
    if (graphTrail[graphTrail.length - 1] !== id) {
      const at = graphTrail.indexOf(id);
      graphTrail = at >= 0 ? graphTrail.slice(0, at + 1) : graphTrail.concat(id).slice(-6);
    }
    const kindLabel = (n) => n.kind === "course" ? "Course" : n.kind === "doc" ? "Document" : n.list || "List item";

    // The picker, grouped like the legend.
    const groups = [["Courses", (n) => n.kind === "course"]].concat(kinds().map((k) => [k.name, (n) => n.list === k.name]), [["Documents", (n) => n.kind === "doc"]]);
    const pick = el("select", { id: "gPick", on: { change: (e) => { location.hash = "#graph/" + encodeURIComponent(e.target.value); } } },
      groups.map(([label, test]) => {
        const ns = [...g.nodes.values()].filter(test).filter((n) => n.kind === "course" || g.adj.get(n.id).size).sort((a, b) => a.label.localeCompare(b.label));
        return ns.length ? el("optgroup", { label }, ns.map((n) => el("option", { value: n.id, text: n.label, selected: n.id === id }))) : null;
      }));
    const trail = graphTrail.length > 1 ? el("p", { class: "trail" }, ["Path: ", ...graphTrail.flatMap((t, i) => {
      const n = g.nodes.get(t);
      if (!n) return [];
      return [i ? " → " : "", t === id ? el("strong", { text: n.label }) : el("a", { href: "#graph/" + encodeURIComponent(t), text: n.label })];
    })]) : null;

    // Ring 1: what it's tied to. Ring 2: what's tied to two or more of those.
    const ring1 = [...g.adj.get(id).entries()].map(([nid, e]) => ({ n: g.nodes.get(nid), e }));
    const order = { course: 0, item0: 1, item: 2, doc: 3 };
    ring1.sort((a, b) => order[a.n.kind] - order[b.n.kind] || b.e.weight - a.e.weight || a.n.label.localeCompare(b.n.label));
    const MAX1 = 28, MAX2 = 14;
    const shown1 = ring1.slice(0, MAX1);
    const in1 = new Set(shown1.map((r) => r.n.id));
    const second = new Map();
    for (const r of shown1) for (const [nid] of g.adj.get(r.n.id)) {
      if (nid === id || in1.has(nid)) continue;
      if (!second.has(nid)) second.set(nid, []);
      second.get(nid).push(r.n.id);
    }
    const ring2 = [...second.entries()].filter(([, via]) => via.length >= 2).map(([nid, via]) => ({ n: g.nodes.get(nid), via }))
      .sort((a, b) => b.via.length - a.via.length || a.n.label.localeCompare(b.n.label)).slice(0, MAX2);

    const wrap = el("div", { class: "viz-wrap sheet graph-wrap" });
    const side = el("section", { class: "sheet pad graph-side" });
    const legend = el("div", { class: "legend" }, GRAPH_KINDS.map(([k, label], i) => {
      const name = label || (kinds()[k === "item0" ? 0 : 1] || {}).name;
      if (!name || (k === "item" && kinds().length < 2)) return null;
      return el("span", { class: "legend-item" }, [graphSwatch(k), k === "item" && kinds().length > 2 ? "Other lists" : name]);
    }));
    view.replaceChildren(lede, el("div", { class: "view-head" }, [el("label", { class: "inline-pick", for: "gPick" }, ["Start from ", pick]), legend]), trail,
      el("div", { class: "graph-split" }, [wrap, side]));

    const W = Math.max(340, Math.min(860, Math.round(wrap.clientWidth || 700)));
    const H = Math.round(Math.max(360, W * 0.78));
    const cx = W / 2, cy = H / 2;
    const small = W < 520;
    const room = W / 2 - (small ? 92 : 150);
    const r1 = Math.min(Math.min(W, H) * (ring2.length ? 0.27 : 0.36), room), r2 = Math.min(Math.min(W, H) * 0.44, small ? W / 2 - 16 : room + 40);
    const chart = svg("svg", { class: "viz graph", viewBox: "0 0 " + W + " " + H, width: W, height: H, role: "group", "aria-label": "Connections of " + center.label });
    const tip = tooltipFor(wrap);
    const pos = new Map([[id, [cx, cy]]]);
    shown1.forEach((r, i) => { const a = -Math.PI / 2 + (i / Math.max(1, shown1.length)) * Math.PI * 2; pos.set(r.n.id, [cx + r1 * Math.cos(a), cy + r1 * Math.sin(a)]); });
    // Ring 2 sits outside, near the middle of what it's tied to.
    const taken = [];
    ring2.forEach((r, ri) => {
      let sx = 0, sy = 0;
      for (const v of r.via) { const [px, py] = pos.get(v); sx += px - cx; sy += py - cy; }
      let a = Math.atan2(sy, sx);
      if (!isFinite(a) || (sx === 0 && sy === 0)) a = ri * 2.399;
      for (let tries = 0; tries < 24 && taken.some((t) => Math.abs(Math.atan2(Math.sin(a - t), Math.cos(a - t))) < 0.22); tries++) a += 0.23;
      taken.push(a);
      pos.set(r.n.id, [cx + r2 * Math.cos(a), cy + r2 * Math.sin(a)]);
    });

    const edges = svg("g", { class: "edges" });
    chart.append(edges);
    for (const r of ring2) for (const v of r.via) {
      const [x1, y1] = pos.get(v), [x2, y2] = pos.get(r.n.id);
      edges.append(svg("line", { class: "edge faint", x1, y1, x2, y2, "data-a": v, "data-b": r.n.id }));
    }
    for (const r of shown1) {
      const [x2, y2] = pos.get(r.n.id);
      edges.append(svg("line", { class: "edge", x1: cx, y1: cy, x2, y2, "stroke-width": Math.min(4, 1 + r.e.weight * 0.6), "data-a": id, "data-b": r.n.id }));
    }
    const highlight = (nid) => {
      chart.classList.toggle("focusing", !!nid);
      edges.querySelectorAll("line").forEach((ln) => ln.classList.toggle("lit", !!nid && (ln.dataset.a === nid || ln.dataset.b === nid)));
    };
    const drawNode = (n, [px, py], ring, lines) => {
      const big = ring === 0;
      const shape = graphShape(n.kind, px, py, big ? 11 : ring === 1 ? 7 : 6);
      const a = svg("a", { href: "#graph/" + encodeURIComponent(n.id), class: "gnode ring" + ring, "aria-label": kindLabel(n) + ": " + n.label + (lines[1] ? ". " + lines[1] : "") });
      a.append(svg("circle", { class: "hit", cx: px, cy: py, r: 14 }), shape);
      if (big || !small || ring === 1) {
        const right = px >= cx - 1;
        const space = big ? W : right ? W - px - 16 : px - 16;  // keep labels inside the picture
        const n2 = Math.max(6, Math.min(big ? 34 : small ? 14 : ring === 1 ? 24 : 20, Math.floor(space / 6.6)));
        a.append(svg("text", { class: "glabel" + (big ? " center" : ""), x: big ? px : px + (right ? 12 : -12), y: big ? py + 28 : py + 4,
          "text-anchor": big ? "middle" : right ? "start" : "end", text: clip(n.label, n2) }));
      }
      a.addEventListener("mouseenter", () => { tip.show(shape, lines); highlight(n.id); });
      a.addEventListener("focus", () => { tip.show(shape, lines); highlight(n.id); });
      a.addEventListener("mouseleave", () => { tip.hide(); highlight(null); });
      a.addEventListener("blur", () => { tip.hide(); highlight(null); });
      chart.append(a);
    };
    for (const r of ring2) drawNode(r.n, pos.get(r.n.id), 2, [r.n.label, "Through " + r.via.map((v) => g.nodes.get(v).label).slice(0, 3).join(", ") + (r.via.length > 3 ? " and " + (r.via.length - 3) + " more" : "")]);
    for (const r of shown1) drawNode(r.n, pos.get(r.n.id), 1, [r.n.label, kindLabel(r.n) + (r.n.sub && r.n.kind !== "course" ? "" : r.n.sub ? " · " + r.n.sub : ""), ...r.e.why.slice(0, 2).map((w) => clip(w, 90))]);
    drawNode(center, [cx, cy], 0, [center.label, center.sub || kindLabel(center)]);
    if (!shown1.length) chart.append(svg("text", { class: "axis", x: cx, y: cy + 52, "text-anchor": "middle", text: "Nothing connected yet." }));
    wrap.append(chart);

    // The same, in words.
    const head = [el("h3", { class: "sheet-h", text: center.label }), el("p", { class: "muted", text: center.sub || kindLabel(center) })];
    if (center.kind === "course") head.push(el("p", {}, el("a", { href: "#course/" + encodeURIComponent(center.course.key), text: "Open the course page" })));
    if (center.kind === "doc" && center.url) head.push(el("p", {}, link("Open the document", center.url)));
    const sections = [];
    const listOf = (label, rs) => {
      if (!rs.length) return;
      sections.push(el("h4", { class: "graph-h", text: label + " (" + rs.length + ")" }), el("ul", { class: "plain graph-list" }, rs.map((r) => el("li", {}, [
        el("a", { href: "#graph/" + encodeURIComponent(r.n.id), text: r.n.label }),
        r.e.why.length ? el("span", { class: "block muted", text: clip(r.e.why.join("; "), 220) }) : null,
      ]))));
    };
    listOf("Courses", ring1.filter((r) => r.n.kind === "course"));
    for (const k of kinds()) listOf(k.name, ring1.filter((r) => r.n.list === k.name));
    listOf("Documents", ring1.filter((r) => r.n.kind === "doc"));
    if (ring2.length) {
      sections.push(el("h4", { class: "graph-h", text: "Also related, through these" }), el("ul", { class: "plain graph-list" }, ring2.map((r) => el("li", {}, [
        el("a", { href: "#graph/" + encodeURIComponent(r.n.id), text: r.n.label }),
        el("span", { class: "block muted", text: "Through " + r.via.map((v) => g.nodes.get(v).label).join(", ") }),
      ]))));
    }
    if (!sections.length) sections.push(el("p", { class: "muted", text: center.kind === "course"
      ? "Nothing yet. Connections come from its units: checks against the shared lists, links to other courses, and documents."
      : "Nothing yet." }));
    const hiddenDrafts = data.courses.filter((c) => c.page.private).length;
    if (hiddenDrafts) sections.push(el("p", { class: "fine", text: plural(hiddenDrafts, "draft page") + " from other departments " + (hiddenDrafts === 1 ? "isn't" : "aren't") + " included until marked ready." }));
    if (ring1.length > MAX1) sections.push(el("p", { class: "fine", text: "The picture shows the first " + MAX1 + "; everything is listed here." }));
    side.replaceChildren(...head, ...sections);
  }

  function graphShape(kind, px, py, r) {
    if (kind === "course") return svg("circle", { class: "shape k-course", cx: px, cy: py, r });
    if (kind === "item0") return svg("rect", { class: "shape k-item0", x: px - r * 0.8, y: py - r * 0.8, width: r * 1.6, height: r * 1.6, rx: 2, transform: "rotate(45 " + px + " " + py + ")" });
    if (kind === "item") return svg("rect", { class: "shape k-item", x: px - r * 0.85, y: py - r * 0.85, width: r * 1.7, height: r * 1.7, rx: 3 });
    return svg("rect", { class: "shape k-doc", x: px - r * 0.8, y: py - r, width: r * 1.6, height: r * 2, rx: 2 });
  }
  function graphSwatch(kind) {
    const s = svg("svg", { class: "g-swatch", viewBox: "0 0 16 16", width: 14, height: 14, "aria-hidden": "true" });
    s.append(graphShape(kind, 8, 8, 6));
    return s;
  }

  // --- Progress and documents ----------------------------------------------------------

  // Pages their teachers marked ready, for the curriculum leads to review.
  function waitingBox() {
    const waiting = data.courses.filter((c) => pageState(c).key === "ready");
    return el("section", { class: "sheet pad" }, [
      el("h3", { class: "sheet-h", text: waiting.length ? plural(waiting.length, "course page") + " to review" : "Nothing to review" }),
      waiting.length
        ? el("ul", { class: "plain review-list" }, waiting.map((c) => el("li", {}, [
          el("a", { href: "#course/" + encodeURIComponent(c.key), text: c.name }),
          el("span", { class: "muted", text: " · " + [c.department, c.page.updated_by ? "marked ready by " + c.page.updated_by : "", c.page.updated_at ? ago(c.page.updated_at) : ""].filter(Boolean).join(" · ") }),
        ])))
        : el("p", { class: "muted", text: "When a teacher marks their course page ready, it's listed here. Open it to mark it reviewed or send it back." }),
    ]);
  }

  function renderProgress() {
    renderNav("progress");
    const t = el("table", { class: "progress", "data-sort": "curriculum-progress" }, [el("thead", {}, el("tr", {}, ["Department", "Courses", "Started", "Units written", "Ready for review", "Reviewed", "On department lists"].map((h, i) => el("th", { scope: "col", class: i ? "num" : null, text: h }))))]);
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
        el("td", { class: "num", text: dc.filter((c) => pageState(c).key === "reviewed").length }),
        el("td", { class: "num", text: (data.lists.items || []).filter((i) => i.department === dept && !i.retired).length }),
      ]));
    }
    t.append(tb);
    const docs = [
      ["guide", "Course guide and pathways", "Every course with its description, in order for each department."],
      ["sequence", "Unit plans", "Each course's units: what we cover, when and why."],
      ["themes", "Skills and themes across courses", "Every item on the shared lists, and the units that check it."],
      ["reviews", "Course review record", "Every course page's reviews by school year: who reviewed it, when, and what was sent back."],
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
    const older = el("button", { class: "control", type: "button", text: "Read earlier years of every course" });
    older.addEventListener("click", async () => {
      older.disabled = true; rmsg.textContent = "Reading earlier years from Canvas. This can take a minute…"; rmsg.className = "status";
      try {
        const out = await api("/api/curriculum/earlier-years", {});
        rmsg.textContent = "Read " + plural(out.courses, "earlier course") + " with the same codes as this year's." + (out.skipped.length ? " Canvas wouldn't show " + out.skipped.join(", ") + "." : "");
        rmsg.className = "status ok";
      } catch (e) { rmsg.textContent = e.message; rmsg.className = "status error"; }
      older.disabled = false;
    });
    const lastRead = data.courses.map((c) => c.fetched_at).filter(Boolean).sort().pop();
    // Fetched rather than linked: inside Canvas a plain download link can fail
    // silently, and this way any problem is shown here.
    const docMsg = el("p", { class: "status", role: "status" });
    const docButton = (k, year) => {
      const b = el("button", { type: "button", class: "control", text: "Download" });
      b.addEventListener("click", async () => {
        b.disabled = true;
        docMsg.className = "status"; docMsg.textContent = "Building the document…";
        try {
          const resp = await fetch("/api/curriculum/export/" + k + "?year=" + encodeURIComponent(year), { credentials: "same-origin" });
          if (!resp.ok) {
            let why = "";
            try { why = (await resp.json()).message || ""; } catch (e) { /* not JSON */ }
            throw new Error(why || "Couldn't build the document (error " + resp.status + "). Try again, or reload the page.");
          }
          const name = ((resp.headers.get("Content-Disposition") || "").match(/filename="([^"]+)"/) || [])[1] || k + ".html";
          const url = URL.createObjectURL(await resp.blob());
          const a = el("a", { href: url, download: name });
          document.body.append(a); a.click(); a.remove();
          setTimeout(() => URL.revokeObjectURL(url), 60000);
          docMsg.textContent = "Downloaded " + name + ". Open it from your downloads.";
        } catch (e) { docMsg.textContent = e.message; docMsg.className = "status error"; }
        b.disabled = false;
      });
      return b;
    };
    view.replaceChildren(
      editable() ? waitingBox() : null,
      el("section", { class: "sheet" }, [el("h3", { class: "sheet-h", text: "Unit plans, " + data.year }), el("div", { class: "table-wrap" }, t),
        el("p", { class: "pad fine", text: "A unit counts as written when it has a title, a description and at least one item checked." })]),
      el("div", { class: "split" }, [
        el("section", { class: "sheet pad" }, [
          el("h3", { class: "sheet-h", text: "Documents for the self-study" }),
          el("p", { class: "muted", text: "Built from Scope & sequence as it is now. Each downloads as a web page you can open, print to PDF, or upload to Google Drive as a Doc." }),
          el("ul", { class: "doc-list" }, docs.map(([k, name, about]) => el("li", {}, [
            el("div", {}, [el("strong", { text: name }), el("span", { class: "block muted", text: about })]),
            docButton(k, data.year),
          ]))),
          docMsg,
        ]),
        el("section", { class: "sheet pad" }, [
          el("h3", { class: "sheet-h", text: "Canvas" }),
          el("p", { class: "muted", text: lastRead ? "Summatives last read " + ago(lastRead) + ". They're read again automatically when teachers open Scope & sequence." : "Not read yet." }),
          editable() ? el("div", { class: "form-foot" }, [refresh, older, rmsg]) : null,
          editable() ? el("p", { class: "muted", text: "Earlier years: Canvas courses with the same codes from the last eight years, whoever taught them, so course pages can use their summatives as examples." }) : null,
        ]),
      ]),
      data.me.lead ? reviewRecord() : null,
    );
  }

  // Every course's reviews, year by year: how the program is looked at and refined over time.
  const OUTCOME = { reviewed: "Reviewed", sent_back: "Sent back", changed: "Changed after review" };
  function reviewRecord() {
    const box = el("section", { class: "sheet" }, [el("h3", { class: "sheet-h pad", text: "Review record" }), status("", "Loading…")]);
    api("/api/curriculum/reviews").then((d) => {
      const years = d.years.slice(0, 4);
      const recent = [data.year, years.find((y) => y < data.year) || ""];
      const stale = (c) => !c.last || !recent.includes(c.last.year);
      const only = el("input", { type: "checkbox", id: "rrStale" });
      const tbody = el("tbody");
      const cell = (yr) => {
        if (!yr) return el("td", { class: "muted", text: "–" });
        const done = yr.reviews.filter((r) => r.outcome === "reviewed").pop();
        const back = yr.reviews.filter((r) => r.outcome === "sent_back").length;
        const bits = [];
        if (done) bits.push(el("span", { text: "Reviewed " + fullDate(done.at) + (done.by ? ", " + done.by : "") }));
        if (back) bits.push(el("span", { class: "block muted", text: "Sent back " + (back > 1 ? back + " times" : "once") }));
        if (!bits.length) bits.push(el("span", { class: "muted", text: { draft: "Draft", ready: "Ready, not reviewed", reviewed: "Reviewed" }[yr.status] || "" }));
        return el("td", {}, bits);
      };
      const draw = () => {
        const rows = d.courses.filter((c) => !only.checked || stale(c));
        tbody.replaceChildren(...rows.map((c) => el("tr", {}, [
          el("td", { class: "muted", text: c.department }),
          el("th", { scope: "row" }, el("a", { href: "#course/" + encodeURIComponent(c.key), text: c.name })),
          el("td", { text: c.last ? fullDate(c.last.at) + (c.last.by ? ", " + c.last.by : "") : "Never" }),
          ...years.map((y) => cell(c.years[y])),
        ])));
        if (!rows.length) tbody.append(el("tr", {}, el("td", { colspan: String(3 + years.length), class: "muted", text: "Every course has been reviewed this year or last." })));
      };
      only.addEventListener("change", draw);
      draw();
      box.replaceChildren(
        el("h3", { class: "sheet-h pad", text: "Review record" }),
        el("p", { class: "pad muted", text: "Who reviewed each course page and when, school year by school year, kept for good: a record of how the program is looked at and refined over time. Download it above as the course review record." }),
        el("label", { class: "pad check", for: "rrStale" }, [only, " Only courses not reviewed this year or last"]),
        el("div", { class: "table-wrap" }, el("table", { class: "progress review-record" }, [
          el("thead", {}, el("tr", {}, ["Department", "Course", "Last reviewed", ...years].map((h) => el("th", { scope: "col", text: h })))),
          tbody,
        ])),
      );
    }).catch((e) => box.replaceChildren(el("h3", { class: "sheet-h pad", text: "Review record" }), status("error", e.message)));
    return box;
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

  function usage(id) { return usageDetail(id).units; }
  // How many units check an item, and in which courses.
  function usageDetail(id) {
    let units = 0;
    const courses = [];
    for (const c of data.allCourses) {
      let here = 0;
      for (const u of c.page.units) for (const k of kinds()) if (checksOf(u, k.id).some((x) => x.id === id)) here += 1;
      if (here) { units += here; courses.push(c.name); }
    }
    return { units, courses };
  }

  // One list (a kind, and for per-department kinds one department): rename,
  // describe, add, retire or restore, remove when unused. Find and sort
  // change only the view, until "Use this order" puts the sort on the list.
  function itemsEditor(kind, dept) {
    const mine = (i) => i.kind === kind.id && (!kind.per_department || (i.department || "") === dept);
    const rows = (data.lists.items || []).filter(mine).map((x) => Object.assign({}, x));
    const box = el("div", { class: "list-rows" });
    const msg = el("p", { class: "status", role: "status" });
    const uses = new Map(rows.filter((r) => r.id).map((r) => [r.id, usageDetail(r.id)]));
    const usedBy = (r) => (r.id && uses.get(r.id)) || { units: 0, courses: [] };
    const find = el("input", { type: "search", placeholder: "Find an item", "aria-label": "Find an item" });
    const sort = el("select", { "aria-label": "Sort" }, [
      ["list", "List order"], ["az", "A to Z"], ["most", "Most used first"], ["unused", "Not used first"],
    ].map(([v, t]) => el("option", { value: v, text: t })));
    const count = el("span", { class: "muted" });
    const reorder = el("button", { class: "control quiet", type: "button", text: "Use this order", title: "Teachers see the list in this order. Save to keep it.", hidden: true });
    const byName = (a, b) => a.name.localeCompare(b.name, undefined, { sensitivity: "base", numeric: true });
    const sorted = (list) => {
      const s = list.slice();
      if (sort.value === "az") s.sort(byName);
      if (sort.value === "most") s.sort((a, b) => usedBy(b).units - usedBy(a).units || byName(a, b));
      if (sort.value === "unused") s.sort((a, b) => (usedBy(a).units ? 1 : 0) - (usedBy(b).units ? 1 : 0) || byName(a, b));
      return s;
    };
    const draw = () => {
      const q = find.value.trim().toLowerCase();
      // A new, still-blank row always shows, so Add works while searching.
      const shown = (r) => !q || !r.name.trim() || (r.name + " " + (r.description || "")).toLowerCase().includes(q);
      const live = sorted(rows.filter((r) => !r.retired && shown(r))), retired = sorted(rows.filter((r) => r.retired && shown(r)));
      const all = rows.filter((r) => !r.retired);
      const unused = all.filter((r) => r.id && !usedBy(r).units).length;
      const nRetired = rows.length - all.length;
      count.textContent = [plural(all.length, "item"), unused ? unused + " not used yet" : "", nRetired ? nRetired + " retired" : ""].filter(Boolean).join(" · ");
      reorder.hidden = sort.value === "list" || !!q;
      const rowEl = (r) => {
        const { units: used, courses } = usedBy(r);
        return el("div", { class: "list-row" + (r.retired ? " retired" : "") }, [
          el("input", { type: "text", value: r.name, title: r.name || null, "aria-label": "Name", placeholder: "Name", maxlength: "120", disabled: r.retired, on: { input: (e) => { r.name = e.target.value; e.target.title = r.name; } } }),
          el("input", { type: "text", value: r.description || "", "aria-label": "What it means", placeholder: "What it means (optional)", maxlength: "600", disabled: r.retired, on: { input: (e) => { r.description = e.target.value; } } }),
          el("span", { class: "muted nowrap", title: courses.length ? courses.join(", ") : null, text: used ? "In " + plural(used, "unit") : r.id ? "Not used" : "" }),
          r.retired
            ? el("button", { class: "control quiet", type: "button", text: "Restore", on: { click: () => { r.retired = false; draw(); } } })
            : used
              ? el("button", { class: "control quiet", type: "button", text: "Retire", title: "Keeps it on the units that use it; it can't be newly checked", on: { click: () => { r.retired = true; draw(); } } })
              : el("button", { class: "control quiet", type: "button", text: "Remove", on: { click: () => { rows.splice(rows.indexOf(r), 1); draw(); } } }),
        ]);
      };
      box.replaceChildren(...live.map(rowEl));
      if (!live.length) box.append(el("p", { class: "muted", text: q ? "Nothing matches." : "Nothing on this list yet." }));
      if (retired.length) box.append(el("p", { class: "pick-group", text: "Retired: still shown on units that checked them, but can't be newly checked" }), ...retired.map(rowEl));
    };
    find.addEventListener("input", draw);
    sort.addEventListener("change", draw);
    reorder.addEventListener("click", () => {
      const order = sorted(rows.filter((r) => !r.retired)).concat(rows.filter((r) => r.retired));
      rows.splice(0, rows.length, ...order);
      sort.value = "list"; draw();
      msg.textContent = "Order changed. Save to keep it."; msg.className = "status";
    });
    draw();
    // Paste a list from a document: one item per line, "Name: what it means" optional.
    const pasteId = "paste-" + kind.id;
    const pasteBox = el("textarea", { id: pasteId, rows: "6", placeholder: "Close reading: Annotating a text for meaning and craft\nWriting an argument\n…" });
    const paste = el("div", { class: "field paste", hidden: true }, [
      el("label", { for: pasteId, text: "Paste items, one per line" }),
      el("p", { class: "hint", text: "Add what each means after a colon if you like. Items already on the list are skipped. Nothing is saved until you press Save." }),
      pasteBox,
      el("p", {}, el("button", { class: "control", type: "button", text: "Add these to the list", on: { click: () => {
        const have = new Set(rows.map((r) => r.name.trim().toLowerCase()));
        let added = 0;
        for (const line of pasteBox.value.split("\n")) {
          const clean = line.replace(/^\s*([-*•\u2022]|\d+[.)])\s*/, "").trim();
          if (!clean) continue;
          const at = clean.indexOf(":");
          const name = (at > 0 ? clean.slice(0, at) : clean).trim().slice(0, 120);
          if (!name || have.has(name.toLowerCase())) continue;
          have.add(name.toLowerCase());
          rows.push({ id: "", kind: kind.id, department: kind.per_department ? dept : "", name, description: at > 0 ? clean.slice(at + 1).trim().slice(0, 600) : "", retired: false });
          added += 1;
        }
        pasteBox.value = ""; paste.hidden = true; draw();
        msg.textContent = added ? plural(added, "item") + " added. Save to keep them." : "Nothing new to add."; msg.className = "status";
      } } })),
    ]);
    const label = kind.per_department ? (dept ? dept + " " : "School-wide ") + kind.name.toLowerCase() : kind.name;
    return el("section", { class: "sheet pad" }, [
      el("h3", { class: "sheet-h", text: label }),
      el("p", { class: "muted", text: "Renaming keeps every unit that checked an item connected. Items in use can't be removed; retire them or merge them instead. Teachers see the list in list order." }),
      rows.length > 1 ? el("div", { class: "list-tools" }, [el("div", { class: "search" }, find), sort, reorder, count]) : null,
      box,
      paste,
      el("div", { class: "form-foot" }, [
        el("button", { class: "control", type: "button", text: "Paste a list", on: { click: () => { paste.hidden = !paste.hidden; if (!paste.hidden) pasteBox.focus(); } } }),
        el("button", { class: "control", type: "button", text: "Add", on: { click: () => {
          rows.push({ id: "", kind: kind.id, department: kind.per_department ? dept : "", name: "", description: "", retired: false });
          find.value = ""; sort.value = "list"; draw();
          const inputs = box.querySelectorAll(".list-row:not(.retired) input[type=text]"); if (inputs.length) inputs[inputs.length - 2].focus();
        } } }),
        el("button", { class: "control primary", type: "button", text: "Save", on: { click: () => {
          const others = (data.lists.items || []).filter((i) => !mine(i));
          saveLists({ items: others.concat(rows.filter((r) => r.name.trim())) }, msg).then((ok) => { if (ok) renderLists(kind.id, dept); });
        } } }),
        msg,
      ]),
    ]);
  }

  // Merge: fold several items into one, across every unit this year.
  function mergePanel(kind) {
    const items = (data.lists.items || []).filter((i) => i.kind === kind.id);
    if (items.length < 2) return null;
    const label = (i) => i.name + (i.department ? " (" + i.department + ")" : kind.per_department ? " (school-wide)" : "") + (i.retired ? " (retired)" : "");
    const keep = el("select", { id: "keep" }, items.map((i) => el("option", { value: i.id, text: label(i) })));
    const picks = el("div", { class: "link-grid" });
    const chosen = new Set();
    const draw = () => picks.replaceChildren(...items.filter((i) => i.id !== keep.value).map((i) => {
      const cid = "mg-" + i.id;
      return el("label", { class: "check", for: cid }, [el("input", { type: "checkbox", id: cid, checked: chosen.has(i.id), on: { change: (e) => { e.target.checked ? chosen.add(i.id) : chosen.delete(i.id); } } }), " " + label(i) + (usage(i.id) ? " · " + plural(usage(i.id), "unit") : "")]);
    }));
    keep.addEventListener("change", () => { chosen.delete(keep.value); draw(); });
    draw();
    const msg = el("p", { class: "status", role: "status" });
    const btn = el("button", { class: "control primary", type: "button", text: "Merge", on: { click: async () => {
      const merge = [...chosen].filter((id) => id !== keep.value);
      if (!merge.length) { msg.textContent = "Check at least one item to merge in."; msg.className = "status error"; return; }
      const names = merge.map((id) => itemById(id).name).join(", ");
      if (!confirm("Merge " + names + " into " + itemById(keep.value).name + "? Every unit this year that checked them will check " + itemById(keep.value).name + " instead, with their sentences combined. Earlier years aren't changed.")) return;
      btn.disabled = true; msg.textContent = "Merging…"; msg.className = "status";
      try {
        const out = await api("/api/curriculum/lists/merge", { keep: keep.value, merge });
        await load(year);
        renderLists(kind.id);
        view.prepend(status("ok", out.message + " " + plural(out.units, "unit") + " updated."));
      } catch (e) { msg.textContent = e.message; msg.className = "status error"; btn.disabled = false; }
    } } });
    return el("details", { class: "sheet pad merge" }, [
      el("summary", { class: "sheet-h", text: "Merge items" }),
      el("p", { class: "muted", text: "For when two items mean the same thing, like a department skill that's become a school-wide one. Units keep their sentences." }),
      el("div", { class: "field" }, [el("label", { for: "keep", text: "Keep" }), keep]),
      el("p", { class: "pick-group", text: "Merge into it" }), picks,
      el("div", { class: "form-foot" }, [btn, msg]),
    ]);
  }

  // Course descriptions pasted from the catalog (the school's information
  // system or website). A course page with no description starts from it.
  function catalogPanel() {
    const have = data.allCourses.filter((c) => c.catalog).length;
    const box = el("textarea", { id: "catalog", rows: "6", placeholder: "Code or name [tab] Description\nMATH101\tAlgebra 1 builds…" });
    const msg = el("p", { class: "status", role: "status" });
    const missed = el("div");
    const send = async (body) => {
      msg.textContent = "Saving…"; msg.className = "status"; missed.replaceChildren();
      try {
        const out = await api("/api/curriculum/catalog", body);
        if (body.clear) { msg.textContent = "Removed the catalog descriptions."; }
        else {
          msg.textContent = "Matched " + out.matched + " course" + (out.matched === 1 ? "" : "s") + ". " + out.count + " now have a catalog description.";
          box.value = "";
          if (out.missed.length) missed.replaceChildren(el("p", { class: "muted", text: "No course matched: " + out.missed.join("; ") + ". Check the code or name against the list above." }));
        }
        await load(year);  // the map and course pages pick them up
      } catch (e) { msg.textContent = e.message; msg.className = "status error"; }
    };
    return el("section", { class: "sheet pad" }, [
      el("h3", { class: "sheet-h", text: "Course descriptions from the catalog" }),
      el("p", { class: "muted", text: "Paste the descriptions your school already publishes, one course per row: its code or name, then the description. Copy two columns from a spreadsheet, or paste a CSV export with Code, Name and Description columns. A course page without a description starts from this text, and the course guide shows it until the page has its own." }),
      el("label", { for: "catalog", class: "visually-hidden", text: "Catalog descriptions" }), box,
      missed,
      el("div", { class: "form-foot" }, [
        el("button", { class: "control primary", type: "button", text: "Add descriptions", on: { click: () => { if (box.value.trim()) send({ text: box.value }); } } }),
        have ? el("button", { class: "control quiet", type: "button", text: "Remove all " + have, on: { click: () => { if (confirm("Remove every catalog description? Course pages keep what they've saved.")) send({ clear: true }); } } }) : null,
        msg,
      ]),
      have ? el("p", { class: "fine muted", text: have + " course" + (have === 1 ? " has" : "s have") + " a catalog description." }) : null,
    ]);
  }

  function renderLists(section, dept) {
    renderNav("lists");
    const lists = data.lists;
    const sub = kinds().map((k) => [k.id, k.name]).concat([["courses", "Courses"], ["setup", "Lists and labels"]]);
    let [sec, d] = (section || "").split("/");
    if (dept !== undefined) d = dept;
    sec = sub.some(([k]) => k === sec) ? sec : sub[0][0];
    const tabs = el("div", { class: "chips" }, sub.map(([k, label]) => el("a", { class: "chip", href: "#lists/" + encodeURIComponent(k), "aria-current": k === sec ? "true" : null, text: label })));
    const parts = [
      el("p", { class: "lede", text: "The lists everyone picks from, for " + data.year + ". Earlier years keep the lists they had." }),
      tabs,
    ];
    const kind = kinds().find((k) => k.id === sec);

    if (kind) {
      if (kind.per_department) {
        const depts = [""].concat(data.departments.filter((x) => x !== "Other"));
        d = depts.includes(d || "") ? (d || "") : "";
        const pick = el("select", { id: "listdept", "data-filter": "", on: { change: (e) => renderLists(kind.id, e.target.value) } },
          depts.map((x) => el("option", { value: x, text: x || "School-wide", selected: x === d })));
        parts.push(el("label", { class: "inline-pick", for: "listdept" }, ["Whose list ", pick]));
      }
      parts.push(itemsEditor(kind, kind.per_department ? d : ""), mergePanel(kind));
    }

    if (sec === "courses") {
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

      parts.push(catalogPanel());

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
          el("button", { class: "control quiet", type: "button", text: "Remove", on: { click: () => { manual.splice(i, 1); drawManual(); } } }),
          el("details", { class: "manual-editors" }, [
            el("summary", { text: (m.editors = (m.editors || []).filter((x) => x && x.id)).length ? "Who can edit (" + m.editors.length + ")" : "Who can edit" }),
            peoplePicker(m.editors, "Add someone"),
          ]),
        ])));
        if (!manual.length) mbox.append(el("p", { class: "muted", text: "None yet." }));
      };
      drawManual();
      parts.push(el("section", { class: "sheet pad" }, [
        el("h3", { class: "sheet-h", text: "Courses that aren't in Canvas" }),
        el("p", { class: "muted", text: "Intensives, art, PE, service learning, advisory: anything taught that Canvas doesn't list, so nothing is left out." }),
        mbox,
        el("div", { class: "form-foot" }, [
          el("button", { class: "control", type: "button", text: "Add a course", on: { click: () => { manual.push({ name: "", department: "", grades: "", teachers: [], editors: [] }); drawManual(); } } }),
          el("button", { class: "control primary", type: "button", text: "Save", on: { click: () => saveLists({ manual }, mmsg) } }),
          mmsg,
        ]),
      ]));
    }


    if (sec === "setup") {
      const kmsg = el("p", { class: "status", role: "status" });
      const krows = kinds().map((k) => Object.assign({}, k));
      const kbox = el("div", { class: "list-rows" });
      const drawKinds = () => {
        kbox.replaceChildren(...krows.map((k, i) => el("div", { class: "kind-row" }, [
          el("input", { type: "text", value: k.name, "aria-label": "List name", placeholder: "e.g. Outcomes", maxlength: "60", on: { input: (e) => { k.name = e.target.value; } } }),
          el("label", { class: "check" }, [el("input", { type: "checkbox", checked: k.per_department, on: { change: (e) => { k.per_department = e.target.checked; } } }), " Departments add their own items too"]),
          el("button", { class: "control quiet", type: "button", text: "Remove", on: { click: () => {
            if ((lists.items || []).some((x) => x.kind === k.id)) { kmsg.textContent = "“" + k.name + "” still has items. Remove or merge them first."; kmsg.className = "status error"; return; }
            krows.splice(i, 1); drawKinds();
          } } }),
        ])));
      };
      drawKinds();
      parts.push(el("section", { class: "sheet pad" }, [
        el("h3", { class: "sheet-h", text: "Shared lists" }),
        el("p", { class: "muted", text: "Each list gets checkboxes on every unit, a vertical alignment grid and an across-departments view. Rename one at any time; units stay connected." }),
        kbox,
        el("div", { class: "form-foot" }, [
          el("button", { class: "control", type: "button", text: "Add a list", on: { click: () => { krows.push({ id: "", name: "", per_department: false }); drawKinds(); } } }),
          el("button", { class: "control primary", type: "button", text: "Save", on: { click: () => saveLists({ kinds: krows.filter((k) => k.name.trim()) }, kmsg).then((ok) => { if (ok) renderLists("setup"); }) } }),
          kmsg,
        ]),
      ]));

      const lmsg = el("p", { class: "status", role: "status" });
      const label = el("select", { id: "biglabel" }, data.big_idea_labels.map((l) => el("option", { value: l, text: l, selected: l === lists.big_idea_label })));
      const deptsBox = el("textarea", { id: "xdepts", rows: "3", value: (lists.extra_departments || []).join("\n") });
      parts.push(el("section", { class: "sheet pad" }, [
        el("h3", { class: "sheet-h", text: "Labels and departments" }),
        el("div", { class: "field" }, [el("label", { for: "biglabel", text: "What units list" }),
          el("p", { class: "hint", text: "Essential questions or enduring understandings. This renames the field everywhere and keeps what teachers wrote." }), label]),
        el("div", { class: "field" }, [el("label", { for: "xdepts", text: "More departments, one per line" }),
          el("p", { class: "hint", text: "For courses outside the usual departments, such as Intensives or Arts. Departments that come from course codes are set on the Settings page." }), deptsBox]),
        el("div", { class: "form-foot" }, [el("button", { class: "control primary", type: "button", text: "Save", on: { click: () => saveLists({
          big_idea_label: label.value, departments: deptsBox.value.split("\n").map((s) => s.trim()).filter(Boolean),
        }, lmsg) } }), lmsg]),
      ]));
      parts.push(el("p", { class: "fine" }, ["Who counts as a curriculum lead is set on the ", el("a", { href: "/settings#curriculum", text: "Settings page" }), "."]));
    }
    view.replaceChildren(...parts.filter(Boolean));
  }

  // --- Start ------------------------------------------------------------------------

  $("year").addEventListener("change", async (e) => { if (await load(e.target.value)) route(); });
  window.addEventListener("hashchange", route);
  load().then((ok) => { if (ok) { route(); guides(); } });

  // Step-by-step guides (guides.js), for teachers writing their course page
  // and for anyone exploring the curriculum.
  function guides() {
    if (!window.Insights || !window.Insights.guides) return;
    const mine = data.courses.filter((c) => c.mine && c.can_edit);
    const first = mine[0];
    const writing = (data.me.keys || []).length > 0;
    window.Insights.guides("curriculum", [
      { id: "cmap-write", title: "Write your course's page", auto: writing && editable() && !!first, steps: [
        { title: "Your courses come first", text: "Scope & sequence keeps each course's unit plan. Your own courses are at the top of the overview, each with how far its page has got." + (first ? " Open " + first.name + " to start." : ""),
          go: "#map", goText: "Go to the overview", here: () => !location.hash, done: () => /^#course\//.test(location.hash),
          target: first ? () => [...document.querySelectorAll("#view a")].find((a) => a.offsetParent && a.getAttribute("href") === "#course/" + encodeURIComponent(first.key)) : null },
        { title: "Start writing", text: "Choose Write this course's page (or Edit). If you taught it last year, Start from last year copies your units first.",
          target: /^(Write this course's page|Edit)$/, done: () => !!document.querySelector(".unit-editors") },
        { title: "Units from Canvas, if you use modules", text: "If your Canvas course is organized by unit, Start units from Canvas modules turns each module into a unit, with its summatives as examples and the documents linked in it attached. Otherwise add units by hand.",
          target: "Start units from Canvas modules" },
        { title: "Write each unit", text: "Open a unit: a title, about how many class sessions, a few sentences, and its essential questions. Then check the skills it really develops, each with one sentence on how it shows up.",
          target: ".unit-edit > summary" },
        { title: "Attach its documents", text: "Under Documents, choose from documents linked in Canvas: the handouts, slides and folders already in your course, grouped by module. Or paste any link.",
          target: "Choose from documents linked in Canvas" },
        { title: "Save, then mark it ready", text: "Save as often as you like: while it's a draft only your department and the curriculum leads see it. When it's done, tick Ready for review and save; the leads review it next.",
          target: ".ready-box" },
      ] },
      { id: "cmap-explore", title: "Explore the curriculum", steps: [
        { title: "Vertical alignment", text: "Pick a department and a list (skills, themes) to see where each item shows up across its courses, and how the department assesses.", go: "#align", target: "Vertical alignment" },
        { title: "Timeline", text: "Every summative on its due date. Rows by grade show which weeks are busiest for students; rows by course show each unit's span.", go: "#timeline", target: "Timeline" },
        { title: "Connections", text: "Start from a course, a skill or a document and see what it's tied to. Click anything to explore from there; the list beside the picture says why each connection is there.", go: "#graph", target: "Connections" },
      ] },
    ]);
  }
})();
