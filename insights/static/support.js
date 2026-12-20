// Student support: every student across every current course. Builds the DOM
// with textContent only; names and comments come from Canvas.
(function () {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const listEl = $("list");
  const detailEl = $("detail");
  const state = {
    data: null, search: "", tag: "", flag: "", term: "",
    sort: { key: "flags", dir: -1 }, scrollY: 0,
    catalog: null, dirty: false, tagSearch: "", gapsOnly: false, openTags: new Set(),
    report: { period: "", data: null, q: "", onlyFix: true, sort: "fix" },
  };
  let tz;

  // --- helpers ---------------------------------------------------------------

  function el(tag, attrs, children) {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v === null || v === undefined || v === false) continue;
      if (k === "class") node.className = v;
      else if (k === "text") node.textContent = v;
      else node.setAttribute(k, v === true ? "" : v);
    }
    for (const c of [].concat(children || [])) {
      if (c === null || c === undefined || c === false) continue;
      node.append(c instanceof Node ? c : document.createTextNode(String(c)));
    }
    return node;
  }
  function marked(text, q) {
    text = String(text || "");
    if (!q) return document.createTextNode(text);
    const frag = document.createDocumentFragment();
    const lower = text.toLowerCase();
    let i = 0, j;
    while ((j = lower.indexOf(q, i)) !== -1) {
      if (j > i) frag.append(text.slice(i, j));
      frag.append(el("mark", { text: text.slice(j, j + q.length) }));
      i = j + q.length;
    }
    frag.append(text.slice(i));
    return frag;
  }
  function safeUrl(u) { return typeof u === "string" && /^https?:\/\//i.test(u) ? u : null; }
  function link(text, href) {
    const h = safeUrl(href);
    return h ? el("a", { href: h, target: "_blank", rel: "noopener" }, text) : document.createTextNode(text);
  }
  function date(iso) {
    return iso ? new Date(iso).toLocaleDateString(undefined, { month: "short", day: "numeric", timeZone: tz }) : "";
  }
  function pct(p) { return p === null || p === undefined ? "–" : Math.round(p) + "%"; }
  function listed(items) {
    return items.length < 2 ? items.join("") : items.slice(0, -1).join(", ") + " and " + items[items.length - 1];
  }
  // Term names like "2026-27 Fall Semester" shouldn't break at the hyphen.
  function listedNodes(items) {
    const out = [];
    items.forEach((x, i) => {
      if (i) out.push(i === items.length - 1 ? " and " : ", ");
      out.push(el("span", { class: "nowrap", text: x }));
    });
    return out;
  }
  function plural(n, one, many) { return n + " " + (n === 1 ? one : many || one + "s"); }
  const has = (text, q) => String(text || "").toLowerCase().includes(q);
  const fmtDate = (iso) => new Date(iso).toLocaleDateString(undefined, { month: "short", day: "numeric", timeZone: tz || undefined });

  const KIND_NAMES = { S: "Summative", F: "Formative" };
  function kindBadge(kind) {
    return kind ? el("span", { class: "kind kind-" + kind, title: KIND_NAMES[kind], "aria-label": KIND_NAMES[kind], text: kind }) : null;
  }
  function canvasUrl(path) { return safeUrl(state.data && state.data.canvas_url) ? state.data.canvas_url + path : null; }
  function speedGrader(courseId, assignmentId, studentId) {
    const href = canvasUrl("/courses/" + courseId + "/gradebook/speed_grader?assignment_id=" + assignmentId + "&student_id=" + studentId);
    return href ? el("a", { class: "sg", href, target: "_blank", rel: "noopener", title: "Open in SpeedGrader" }, "SpeedGrader") : null;
  }

  const SVG = "http://www.w3.org/2000/svg";
  function svg(tag, attrs, children) {
    const n = document.createElementNS(SVG, tag);
    for (const [k, v] of Object.entries(attrs || {})) if (v !== null && v !== undefined) n.setAttribute(k, v);
    for (const c of [].concat(children || [])) if (c) n.append(c);
    return n;
  }
  function svgTitle(text) { const t = document.createElementNS(SVG, "title"); t.textContent = text; return t; }
  function sparkline(rows, low) {
    const pts = rows.filter((r) => r.pct !== null && r.pct !== undefined && r.due_at)
      .slice().sort((a, b) => (a.due_at < b.due_at ? -1 : 1));
    if (pts.length < 2) return null;
    const w = 72, h = 22, pad = 3;
    const lo = Math.max(0, Math.min(50, ...pts.map((p) => p.pct)) - 5), hi = Math.max(100, ...pts.map((p) => p.pct));
    const x = (i) => pad + (i * (w - 2 * pad)) / (pts.length - 1);
    const y = (v) => h - pad - ((v - lo) / (hi - lo)) * (h - 2 * pad);
    const last = pts[pts.length - 1];
    return svg("svg", { class: "spark", width: w, height: h, viewBox: "0 0 " + w + " " + h, role: "img", "aria-label": "Score trend, latest " + pct(last.pct) }, [
      svgTitle(pts.map((p) => p.name + ": " + pct(p.pct)).join("\n")),
      svg("polyline", { points: pts.map((p, i) => x(i).toFixed(1) + "," + y(p.pct).toFixed(1)).join(" "), fill: "none", class: "spark-line" }),
      svg("circle", { cx: x(pts.length - 1), cy: y(last.pct), r: 2.5, class: last.pct < low ? "spark-dot low" : "spark-dot" }),
    ]);
  }

  function tagChips(tags, limit) {
    if (!tags.length) return null;
    const shown = limit && tags.length > limit + 1 ? tags.slice(0, limit) : tags;
    const out = el("span", { class: "dtags" }, shown.map((t) => {
      const b = el("button", { type: "button", class: "dtag", title: t + " · show only these students", text: t });
      b.addEventListener("click", (e) => { e.preventDefault(); e.stopPropagation(); state.tag = t; location.hash = ""; renderList(); });
      return b;
    }));
    if (tags.length > shown.length) out.append(el("span", { class: "dtag more", title: tags.slice(shown.length).join("\n"), text: "+" + (tags.length - shown.length) + " more" }));
    return out;
  }

  function flagChip(f) {
    const n = f.courses.length;
    return el("span", { class: "flag", title: f.label + ": " + f.courses.join(", ") }, f.label + (n > 1 ? " ×" + n : ""));
  }

  // --- School list ---------------------------------------------------------------

  const SORTS = {
    name: (s) => s.sortable_name.toLowerCase(),
    grade: (s) => (s.lowest_grade === null ? 999 : s.lowest_grade),
    missing: (s) => s.recent_missing * 1000 + s.missing,
    // Weighted by how serious each flag is (worked out by Insights), then
    // lowest grade, so a low grade outranks a small dip in scores.
    flags: (s) => s.concern * 1000 + (101 - (s.lowest_grade === null ? 101 : s.lowest_grade)),
  };
  function sortButton(key, label, num) {
    const on = state.sort.key === key;
    const arrow = on ? el("span", { class: "arrow", "aria-hidden": "true", text: state.sort.dir > 0 ? "▲" : "▼" }) : null;
    const said = on ? el("span", { class: "visually-hidden", text: state.sort.dir > 0 ? ", sorted low to high" : ", sorted high to low" }) : null;
    const b = el("button", { type: "button", class: "sort" + (on ? " on" : "") }, num ? [arrow, label, said] : [label, arrow, said]);
    b.addEventListener("click", () => {
      state.sort = on ? { key, dir: -state.sort.dir } : { key, dir: key === "name" || key === "grade" ? 1 : -1 };
      renderList();
    });
    return el("span", { class: num ? "col num" : "" }, b);
  }

  function renderList() {
    const d = state.data;
    if (!d.course_count) {
      listEl.replaceChildren(el("p", { class: "lede", text: "No Canvas term is in progress today, so there are no current courses to show. Student support reads courses in terms whose dates cover today (never the Default Term)." }));
      return;
    }
    const t = d.thresholds;
    const q = state.search.trim().toLowerCase();
    const counts = {};
    for (const s of d.students) for (const f of s.flags) counts[f.key] = (counts[f.key] || 0) + 1;
    const flagged = d.students.filter((s) => s.flags.length).length;

    let rows = d.students;
    if (state.tag) rows = rows.filter((s) => s.tags.includes(state.tag));
    if (state.flag) rows = rows.filter((s) => s.flags.some((f) => f.key === state.flag));
    if (q) rows = rows.filter((s) => has(s.name, q) || s.tags.some((x) => has(x, q)));
    const key = SORTS[state.sort.key];
    rows = rows.slice().sort((a, b) => {
      const x = key(a), y = key(b);
      return (x < y ? -1 : x > y ? 1 : 0) * state.sort.dir || a.sortable_name.localeCompare(b.sortable_name);
    });

    const lede = el("p", { class: "lede" }, [
      el("strong", { class: flagged ? "attention" : "", text: plural(flagged, "student") }),
      " of " + d.students.length + " have a support flag in at least one course, across " + plural(d.term_course_count, "current course") +
        " in ", ...listedNodes(d.term ? [d.term] : d.terms.map((x) => x.name)), ".",
      d.former_hidden ? el("span", { class: "muted", text: " Not listed: " + plural(d.former_hidden, "former student") +
        " Canvas still has enrolled (graduated, marked as left, or only in courses that have ended or don't count)." }) : null,
    ].filter(Boolean));
    // Which current terms to include (Canvas terms whose dates cover today).
    const termSelect = d.terms.length > 1 ? el("select", { class: "term-select", "aria-label": "Term" }, [
      el("option", { value: "", text: "All current terms" }),
      ...d.terms.map((x) => el("option", { value: x.name, text: x.name + " (" + plural(x.courses, "course") + ")" })),
    ]) : null;
    if (termSelect) {
      termSelect.value = d.term || "";
      termSelect.addEventListener("change", () => { state.term = termSelect.value; load(false); });
    }
    const skipped = d.skipped.length
      ? el("p", { class: "note", text: "Couldn't read " + plural(d.skipped.length, "course") + ": " + d.skipped.join(", ") + ". Your Canvas account may not have access to them." })
      : null;

    const search = el("input", { type: "search", id: "s-search", placeholder: "Search students or tags", "aria-label": "Search students or tags" });
    search.value = state.search;
    search.addEventListener("input", () => {
      const pos = search.selectionStart;
      state.search = search.value;
      renderList();
      const again = $("s-search");
      if (again) { again.focus(); again.setSelectionRange(pos, pos); }
    });

    // Differentiation tag filter: a searchable list (there are many).
    const tagInput = el("input", { type: "text", id: "s-tag", list: "s-tags", placeholder: "Differentiation tag", "aria-label": "Show only students with this differentiation tag", class: "tag-filter" });
    tagInput.value = state.tag;
    const tagList = el("datalist", { id: "s-tags" }, d.tags.map((x) => el("option", { value: x })));
    tagInput.addEventListener("change", () => { state.tag = d.tags.includes(tagInput.value) ? tagInput.value : ""; renderList(); });
    const clearTag = state.tag ? el("button", { type: "button", class: "control quiet", text: "Clear tag" }) : null;
    if (clearTag) clearTag.addEventListener("click", () => { state.tag = ""; renderList(); });

    const chip = (k, label, n) => {
      const b = el("button", { type: "button", class: "chip" + (k ? " flag-chip" : ""), "aria-pressed": state.flag === k ? "true" : "false" }, [label, el("span", { class: "count", text: String(n) })]);
      b.addEventListener("click", () => { state.flag = state.flag === k ? "" : k; renderList(); });
      return b;
    };
    const chips = el("div", { class: "chips", role: "group", "aria-label": "Show students" }, [
      chip("", "Everyone", d.students.length),
      ...Object.keys(d.flag_labels).filter((k) => counts[k]).map((k) => chip(k, d.flag_labels[k], counts[k])),
    ]);

    const roster = el("ul", { class: "roster" });
    roster.append(el("li", {}, el("div", { class: "row head school-cols" }, [
      sortButton("name", "Student"), el("span", { text: "Tags" }), sortButton("grade", "Lowest grade", true),
      sortButton("missing", "Missing, " + t.window_days + " days", true), sortButton("flags", "Concern"),
    ])));
    for (const s of rows) {
      const a = el("a", { class: "row school-cols", href: "#student=" + s.student_id }, [
        el("span", { class: "who-cell" }, [
          el("span", { class: "who" }, [el("span", { class: "name" }, marked(s.name, q)), el("span", { class: "sec", text: plural(s.course_count, "course") })]),
        ]),
        el("span", { class: "tag-col" }, tagChips(s.tags, 2)),
        el("span", { class: "col num stack" }, [
          el("span", { class: s.lowest_grade !== null && s.lowest_grade < t.low_grade ? "hot" : "", text: pct(s.lowest_grade) }),
          s.lowest_course ? el("span", { class: "sub", text: s.lowest_course }) : null,
        ]),
        el("span", { class: "col num" + (s.recent_missing >= t.missing ? " hot" : s.recent_missing ? "" : " zero"), text: String(s.recent_missing) }),
        s.flags.length ? el("span", { class: "flags" }, s.flags.map(flagChip)) : el("span", { class: "ok", text: "No flags" }),
      ]);
      roster.append(el("li", {}, a));
    }

    const filters = [state.tag ? "tagged " + state.tag : "", state.flag ? "flagged " + d.flag_labels[state.flag].toLowerCase() : ""].filter(Boolean);
    listEl.replaceChildren(...[
      lede, skipped,
      el("div", { class: "sheet" }, [
        el("div", { class: "tools" }, [el("div", { class: "search" }, search), el("span", { class: "tag-pick" }, [termSelect, tagInput, tagList, clearTag])]),
        el("div", { class: "tools subtle" }, chips),
        rows.length > 1 || filters.length ? el("p", { class: "count-line", text: plural(rows.length, "student") + (filters.length ? " " + filters.join(", ") : "") + "." }) : null,
        rows.length ? roster : el("p", { class: "empty", text: "No students match." }),
      ].filter(Boolean)),
      el("p", { class: "note", text: "Sorted by concern: a low grade, low summative average, missing work or nothing turned in counts three times as much as scores dropping or late work, and more courses count more; ties go to the lower grade. Flags use the same rules as the course view, in each course's current grading period." }),
    ].filter(Boolean));
  }

  // --- One student -------------------------------------------------------------------

  function comment(c, studentNote) {
    return el("blockquote", { class: "note-in-margin" + (c.by_student ? " student" : "") }, [
      el("p", { text: c.text }),
      el("cite", { text: (c.by_student ? "Student" : c.author || "Teacher") + (c.at ? ", " + date(c.at) : "") + (studentNote ? " · " + studentNote : "") }),
    ]);
  }

  function courseCard(c, s, low) {
    const missing = c.feedback.filter((r) => r.missing);
    const comments = [];
    for (const r of c.feedback) for (const cm of r.comments) if (!cm.by_student) comments.push({ ...cm, assignment: r.name });
    comments.sort((a, b) => (a.at < b.at ? 1 : -1));
    const courseLink = canvasUrl("/courses/" + c.course_id);

    const head = el("summary", { class: "course-head" }, [
      el("span", { class: "course-name" }, [el("span", { class: "caret", "aria-hidden": "true", text: "▶" }), el("span", { text: c.name })]),
      el("span", { class: "course-figs" }, [
        el("span", { class: "fig" }, [el("span", { class: "fig-label", text: "Grade" }), el("b", { class: c.current_score !== null && c.current_score < low ? "hot" : "", text: pct(c.current_score) })]),
        c.averages.all !== null && c.averages.all !== undefined
          ? el("span", { class: "fig", title: "Average score on graded work this grading period" }, [sparkline(c.feedback, low), el("span", { class: "fig-label", text: "Average" }), el("b", { text: pct(c.averages.all) })])
          : null,
        el("span", { class: "fig" }, [el("span", { class: "fig-label", text: "Missing" }), el("b", { class: missing.length ? "hot" : "zero", text: String(missing.length) })]),
      ]),
      c.flags.length ? el("span", { class: "flags" }, c.flags.map((f) => el("span", { class: "flag", title: f.detail, text: f.label }))) : el("span", { class: "ok", text: "No flags" }),
    ]);

    const body = el("div", { class: "course-body" }, [
      c.flags.length ? el("ul", { class: "why" }, c.flags.map((f) => el("li", {}, [el("strong", { text: f.label + ". " }), f.detail + "."]))) : null,
      missing.length ? el("div", { class: "block" }, [
        el("h3", { text: "Missing" }),
        el("ul", { class: "plain" }, missing.map((r) => el("li", {}, [
          el("span", { class: "titled" }, [kindBadge(r.kind) || el("span", { class: "kind kind-none", "aria-hidden": "true" }), link(r.name, r.url)]),
          el("span", { class: "when", text: r.due_at ? " due " + date(r.due_at) : "" }),
          speedGrader(c.course_id, r.assignment_id, s.student_id),
        ]))),
      ]) : null,
      comments.length ? el("div", { class: "block" }, [
        el("h3", { text: "Recent comments" }),
        ...comments.slice(0, 3).map((cm) => comment(cm, cm.assignment)),
        comments.length > 3 ? el("p", { class: "muted", text: plural(comments.length - 3, "more comment") + " in this course." }) : null,
      ]) : null,
      el("p", { class: "course-links" }, [
        courseLink ? el("a", { href: courseLink, target: "_blank", rel: "noopener" }, "Open course in Canvas") : null,
        el("span", { class: "muted", text: " · " + [c.term, c.period && c.period !== "All year" ? c.period : ""].filter(Boolean).join(", ") }),
      ]),
    ]);
    const det = el("details", { class: "course-card" + (c.flags.length ? " flagged" : "") }, [head, body]);
    det.open = c.flags.length > 0;
    return det;
  }

  async function showStudent(id) {
    const d = state.data;
    const t = d.thresholds;
    detailEl.replaceChildren(el("p", { class: "status", text: "Loading…" }));
    detailEl.hidden = false;
    listEl.hidden = true;
    let resp, body = {};
    try {
      resp = await fetch("/api/support/students/" + encodeURIComponent(id), { credentials: "same-origin" });
      body = await resp.json();
    } catch (e) {
      return detailEl.replaceChildren(el("p", { class: "status error", text: "Couldn't load this student. Choose Refresh to try again." }));
    }
    if (resp.status === 401 && body.reauth_url) { window.Insights.reauth(body.reauth_url); return; }
    if (!resp.ok) return detailEl.replaceChildren(backLink(), el("p", { class: "status error", text: body.message || "Couldn't load this student." }));
    const s = body.student;
    const flaggedCourses = s.courses.filter((c) => c.flags.length).length;
    detailEl.replaceChildren(
      backLink(),
      el("div", { class: "student-head", id: "student-head" }, [
        el("h2", { class: "student-name", text: s.name }),
        tagChips(s.tags),
      ]),
      el("p", { class: "lede" }, flaggedCourses
        ? [el("strong", { class: "attention", text: "Flags in " + flaggedCourses + " of " + plural(s.course_count, "course") }), ". Lowest grade " + pct(s.lowest_grade) + (s.lowest_course ? " in " + s.lowest_course : "") + "; " + plural(s.recent_missing, "assignment") + " missing in the last " + t.window_days + " days."]
        : ["No flags in any of " + plural(s.course_count, "course") + ". Lowest grade " + pct(s.lowest_grade) + (s.lowest_course ? " in " + s.lowest_course : "") + "."]),
      tagEditor(s, body.tag_grid),
      el("div", { class: "course-list" }, s.courses.map((c) => courseCard(c, s, body.low_grade))),
    );
    document.title = s.name + " · Student support";
    window.scrollTo(0, 0);
  }

  function backLink() {
    const back = state.from === "tags" ? "#tags" : "#";
    return el("a", { href: back, class: "back" }, back === "#tags" ? "← Differentiation tags" : "← All students");
  }

  // --- Differentiation tags --------------------------------------------------------------

  const tagsEl = $("tagsView");
  const csrf = (document.querySelector('meta[name="csrf-token"]') || {}).content || "";

  async function getCatalog(force) {
    if (state.catalog && !force) return state.catalog;
    const resp = await fetch("/api/support/tags", { credentials: "same-origin" });
    const body = await resp.json();
    if (resp.status === 401 && body.reauth_url) { window.Insights.reauth(body.reauth_url); throw new Error("reauth"); }
    if (!resp.ok) throw new Error(body.message || "Couldn't load the tags.");
    state.catalog = body;
    return body;
  }

  // Gives (add) or takes away (remove) one tag in some of a student's courses.
  async function changeTag(studentId, tag, add, remove) {
    const resp = await fetch("/api/support/students/" + studentId + "/tags", {
      method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
      body: JSON.stringify({ set: tag.set, name: tag.name, add, remove }),
    });
    let body = {};
    try { body = await resp.json(); } catch (e) { /* not JSON */ }
    if (resp.status === 401 && body.reauth_url) { window.Insights.reauth(body.reauth_url); throw new Error("reauth"); }
    if (!resp.ok) throw new Error(body.message || "Canvas didn't respond as expected (HTTP " + resp.status + ").");
    if (window.Insights) window.Insights.clearCache();
    state.dirty = true;
    state.catalog = null;
    return body;
  }

  // A change to one tag in every course (rename, merge, delete, create).
  async function central(path, body) {
    const resp = await fetch("/api/support/tags/" + path, {
      method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
      body: JSON.stringify(body),
    });
    let out = {};
    try { out = await resp.json(); } catch (e) { /* not JSON */ }
    if (resp.status === 401 && out.reauth_url) { window.Insights.reauth(out.reauth_url); throw new Error("reauth"); }
    if (!resp.ok) throw new Error(out.message || "Canvas didn't respond as expected (HTTP " + resp.status + ").");
    if (window.Insights) window.Insights.clearCache();
    state.dirty = true;
    state.catalog = out;  // the reply carries the updated tag list
    return out;
  }

  function centralLines(done, results) {
    const ok = results.filter((r) => r.ok), bad = results.filter((r) => !r.ok);
    const lines = [];
    if (ok.length) lines.push(el("li", { class: "ok-line", text: done(ok) }));
    for (const r of bad) lines.push(el("li", { class: "error", text: r.course + ": " + r.message }));
    return lines;
  }

  function outcome(tagLabel, results) {
    const done = results.filter((r) => r.ok), failed = results.filter((r) => !r.ok);
    const lines = [];
    const verb = (r) => (r.action === "add" ? "Added" : "Removed");
    for (const action of ["add", "remove"]) {
      const these = done.filter((r) => r.action === action);
      if (these.length) lines.push(el("li", { class: "ok-line", text: verb(these[0]) + " " + tagLabel + (action === "add" ? " in " : " from ") + listed(these.map((r) => r.course)) + "." }));
    }
    for (const r of failed) lines.push(el("li", { class: "error", text: r.course + ": " + r.message }));
    return lines;
  }

  function tagEditor(s, grid) {
    const box = el("section", { class: "sheet tag-editor", "aria-labelledby": "tag-editor-h" });
    let rows;  // [{tag, orig:Set, now:Set}]
    const results = el("ul", { class: "results", "aria-live": "polite" });

    function reset(g) {
      grid = g;
      rows = g.tags.map((t) => ({ tag: t, orig: new Set(t.in), now: new Set(t.in) }));
      draw();
    }

    function pending() {
      return rows.filter((r) => r.now.size !== r.orig.size || [...r.now].some((c) => !r.orig.has(c)));
    }

    function draw() {
      const courses = grid.courses;
      const table = el("table", { class: "tag-grid" }, [
        el("thead", {}, el("tr", {}, [
          el("th", { scope: "col", text: "Tag" }),
          ...courses.map((c) => el("th", { scope: "col", class: "course-col" + (c.not_needed ? " off" : ""), title: c.name + (c.not_needed ? " (" + c.not_needed + ": tags not needed)" : "") },
            [el("span", { text: c.name }), c.not_needed ? el("small", { text: c.not_needed }) : null])),
          el("th", { scope: "col", class: "visually-hidden", text: "All courses" }),
        ])),
        el("tbody", {}, rows.length ? rows.map((r) => {
          const changed = pending().includes(r);
          return el("tr", { class: changed ? "changed" : "" }, [
            el("th", { scope: "row", text: r.tag.label }),
            ...courses.map((c) => {
              const box = el("input", { type: "checkbox", "aria-label": r.tag.label + " in " + c.name });
              box.checked = r.now.has(c.course_id);
              box.addEventListener("change", () => { box.checked ? r.now.add(c.course_id) : r.now.delete(c.course_id); draw(); });
              return el("td", { class: "cell" + (r.orig.has(c.course_id) !== r.now.has(c.course_id) ? " diff" : "") }, box);
            }),
            el("td", { class: "row-actions" }, (() => {
              const needed = courses.filter((c) => !c.not_needed).map((c) => c.course_id);
              const all = needed.length > 0 && needed.every((c) => r.now.has(c));
              const b = el("button", { type: "button", class: "control quiet", text: all ? "None" : needed.length === courses.length ? "All courses" : "All active courses" });
              b.addEventListener("click", () => { r.now = all ? new Set() : new Set([...r.now, ...needed]); draw(); });
              return b;
            })()),
          ]);
        }) : el("tr", {}, el("td", { colspan: courses.length + 2, class: "muted", text: "No differentiation tags in any course yet." }))),
      ]);

      // Add a tag: pick any tag used at school, or type a new one.
      const input = el("input", { type: "text", list: "tag-options", class: "tag-filter", placeholder: "Choose a tag or type a new one", "aria-label": "Tag to add" });
      const options = el("datalist", { id: "tag-options" }, (state.catalog ? state.catalog.tags : []).map((t) => el("option", { value: t.label })));
      const addBtn = el("button", { type: "button", class: "control", text: grid.courses.some((c) => c.not_needed) ? "Add to active courses" : "Add to all courses" });
      const addRow = () => {
        const text = input.value.trim();
        if (!text) return;
        const known = state.catalog && state.catalog.tags.find((t) => t.label.toLowerCase() === text.toLowerCase());
        const tag = known ? { key: known.key, label: known.label, set: known.set, name: known.name } : { key: "new:" + text.toLowerCase(), label: text, set: "", name: text };
        const existing = rows.find((r) => r.tag.label.toLowerCase() === tag.label.toLowerCase());
        if (existing) existing.now = new Set(courses.map((c) => c.course_id));
        else rows.push({ tag, orig: new Set(), now: new Set(courses.filter((c) => !c.not_needed).map((c) => c.course_id)) });
        draw();
      };
      addBtn.addEventListener("click", addRow);
      input.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); addRow(); } });

      const changes = pending();
      const save = el("button", { type: "button", class: "control primary", text: changes.length ? "Save " + plural(changes.length, "change") + " in Canvas" : "Save in Canvas" });
      save.disabled = !changes.length;
      const undo = el("button", { type: "button", class: "control quiet", text: "Undo" });
      undo.disabled = !changes.length;
      undo.addEventListener("click", () => reset(grid));
      save.addEventListener("click", async () => {
        save.disabled = undo.disabled = true;
        save.textContent = "Saving…";
        const lines = [];
        let last = null;
        for (const r of changes) {
          const add = [...r.now].filter((c) => !r.orig.has(c)), remove = [...r.orig].filter((c) => !r.now.has(c));
          try {
            const body = await changeTag(s.student_id, r.tag, add, remove);
            last = body;
            lines.push(...outcome(r.tag.label, body.results));
          } catch (e) {
            if (e.message === "reauth") return;
            lines.push(el("li", { class: "error", text: r.tag.label + ": " + e.message }));
          }
        }
        if (last) {
          s.tags = last.tags;
          const head = $("student-head");
          if (head) head.replaceChildren(head.firstChild, ...[tagChips(s.tags)].filter(Boolean));
          reset(last.tag_grid);
        } else draw();
        results.replaceChildren(...lines);
      });

      box.replaceChildren(
        el("div", { class: "editor-head" }, [
          el("h3", { id: "tag-editor-h", text: "Differentiation tags" }),
          el("p", { class: "muted", text: "Check where this student should have each tag, then save. Changes are made in Canvas as you, course by course." }),
        ]),
        el("div", { class: "grid-wrap" }, table),
        el("div", { class: "editor-foot" }, [
          el("span", { class: "tag-pick" }, [input, options, addBtn]),
          el("span", { class: "save-bar" }, [undo, save]),
        ]),
        results,
      );
    }

    reset(grid);
    if (!state.catalog) getCatalog().then(() => draw()).catch(() => {});
    return box;
  }

  // Rename, merge, rename the set, or delete: in every course that has the tag.
  function manage(t, status) {
    const box = el("div", { class: "tag-manage" });
    const after = (lines) => { renderTags(state.catalog); const again = [...tagsEl.querySelectorAll(".tag-card")].find((d) => d.dataset.key === t.key); if (again) again.querySelector(".results").replaceChildren(...lines); else $("t-results").replaceChildren(...lines); };
    const fail = (e) => { if (e.message !== "reauth") status.replaceChildren(el("li", { class: "error", text: e.message })); };

    const nameIn = el("input", { type: "text", value: t.name, maxlength: "255", "aria-label": "New name for " + t.label });
    const renameBtn = el("button", { type: "button", class: "control", text: "Rename" });
    renameBtn.addEventListener("click", async () => {
      const name = nameIn.value.trim();
      if (!name || name === t.name) return;
      renameBtn.disabled = true; renameBtn.textContent = "Renaming in " + plural(t.course_count, "course") + "…";
      try {
        const out = await central("rename", { key: t.key, name });
        const merged = out.results.filter((r) => r.ok && r.merged).length;
        const label = t.set && t.set.toLowerCase() !== t.name.toLowerCase() ? t.set + ": " + name : name;
        const now = out.tags.find((x) => x.label.toLowerCase() === label.toLowerCase());
        if (now) { state.openTags.delete(t.key); state.openTags.add(now.key); t = Object.assign({}, t, { key: now.key }); }
        after(centralLines((ok) => "Renamed to " + name + " in " + plural(ok.length, "course") + (merged ? " (merged into the existing tag in " + plural(merged, "course") + ")" : "") + ".", out.results));
      } catch (e) { fail(e); renameBtn.disabled = false; renameBtn.textContent = "Rename"; }
    });
    const parts = [el("div", { class: "manage-row" }, [el("label", { class: "manage-label", text: "Name" }), nameIn, renameBtn])];
    parts.push(el("p", { class: "hint", text: t.set && t.set !== t.name
      ? "Renames this tag in every course. If a course already has a tag with that name in " + t.set + ", its students move into it."
      : "Renames this tag in every course. If a course already has a tag with that name, its students move into it." }));

    if (t.set && t.set.toLowerCase() !== t.name.toLowerCase()) {
      const setIn = el("input", { type: "text", value: t.set, maxlength: "255", "aria-label": "New name for the tag set " + t.set });
      const setBtn = el("button", { type: "button", class: "control", text: "Rename set" });
      setBtn.addEventListener("click", async () => {
        const v = setIn.value.trim();
        if (!v || v === t.set) return;
        setBtn.disabled = true;
        try {
          const out = await central("rename-set", { set: t.set, new_set: v });
          after(centralLines((ok) => "Renamed the set to " + v + " in " + plural(ok.length, "course") + ", for every tag in it.", out.results));
        } catch (e) { fail(e); setBtn.disabled = false; }
      });
      parts.push(el("div", { class: "manage-row" }, [el("label", { class: "manage-label", text: "Tag set" }), setIn, setBtn]));
    }

    const people = t.students.length;
    const del = el("button", { type: "button", class: "control danger-quiet", text: "Delete from " + plural(t.course_count, "course") + "…" });
    const confirmRow = el("div", { class: "confirm-row", hidden: true }, [
      el("p", { text: "Delete " + t.label + " from " + plural(t.course_count, "course") + (people ? ", taking it away from " + plural(people, "student") : "") + "? Insights can't undo this; it would have to be added again." }),
    ]);
    const yes = el("button", { type: "button", class: "control danger", text: "Delete it" });
    const no = el("button", { type: "button", class: "control quiet", text: "Keep it" });
    confirmRow.append(el("div", { class: "row" }, [yes, no]));
    del.addEventListener("click", () => { confirmRow.hidden = false; del.hidden = true; no.focus(); });
    no.addEventListener("click", () => { confirmRow.hidden = true; del.hidden = false; del.focus(); });
    yes.addEventListener("click", async () => {
      yes.disabled = true; yes.textContent = "Deleting…";
      try {
        const out = await central("delete", { key: t.key, confirm: t.course_count });
        state.openTags.delete(t.key);
        after(centralLines((ok) => "Deleted " + t.label + " from " + plural(ok.length, "course") + ".", out.results));
      } catch (e) { fail(e); yes.disabled = false; yes.textContent = "Delete it"; }
    });
    parts.push(el("div", { class: "manage-row end" }, [del]), confirmRow);
    box.append(el("details", { class: "manage" }, [el("summary", { text: "Rename or delete this tag" }), ...parts]));
    return box;
  }

  // A new tag, made in every course that needs tags.
  function newTagForm(cat) {
    const setIn = el("input", { type: "text", id: "nt-set", maxlength: "255", placeholder: "Optional, e.g. Reading support" });
    const nameIn = el("input", { type: "text", id: "nt-name", maxlength: "255", placeholder: "e.g. Extended time" });
    const btn = el("button", { type: "button", class: "control primary", text: "Create in " + plural(cat.courses_needing_tags, "course") });
    const out = { replaceChildren: (...n) => $("t-results").replaceChildren(...n) };
    btn.addEventListener("click", async () => {
      const name = nameIn.value.trim();
      if (!name) { out.replaceChildren(el("li", { class: "error", text: "Give the tag a name." })); nameIn.focus(); return; }
      btn.disabled = true; btn.textContent = "Creating…";
      try {
        const res = await central("create", { set: setIn.value.trim(), name });
        const lines = centralLines((ok) => "Created " + name + " in " + plural(ok.length, "course") + ". Add students from their page, or here once someone has it.", res.results);
        renderTags(state.catalog);
        $("t-results").replaceChildren(...lines);
      } catch (e) {
        if (e.message !== "reauth") out.replaceChildren(el("li", { class: "error", text: e.message }));
        btn.disabled = false; btn.textContent = "Create in " + plural(cat.courses_needing_tags, "course");
      }
    });
    return el("details", { class: "sheet new-tag" }, [
      el("summary", { class: "sheet-h", text: "New tag" }),
      el("p", { class: "muted", text: "Made in every course that needs tags, so teachers see the same tag everywhere. Leave the set empty for a tag on its own." }),
      el("div", { class: "new-tag-grid" }, [
        el("div", { class: "field" }, [el("label", { for: "nt-set", text: "Tag set" }), setIn]),
        el("div", { class: "field" }, [el("label", { for: "nt-name", text: "Tag" }), nameIn]),
        el("div", { class: "field end" }, btn),
      ]),
    ]);
  }

  function notNeededNote(cat) {
    const off = cat.courses_not_needing || [];
    const rule = [cat.active_only ? "courses that have ended or haven't started" : "", cat.skip_pattern ? "courses matching " + cat.skip_pattern : ""].filter(Boolean).join(" and ");
    if (!rule) return el("p", { class: "note", text: "Every current course counts: a student missing a tag in any of their courses shows as a gap. Change this in Settings." });
    return el("details", { class: "note off-courses" }, [
      el("summary", { text: "Gaps only count courses that need tags: not " + rule + ". " + (off.length ? plural(off.length, "course") + " left out." : "None are left out right now.") }),
      off.length ? el("ul", { class: "plain" }, off.map((c) => el("li", {}, [c.name, el("span", { class: "muted", text: c.why })]))) : null,
      el("p", { class: "muted", text: "Change this on the Settings page (Student support)." }),
    ]);
  }

  async function showTags() {
    tagsEl.hidden = false;
    document.title = "Differentiation tags · Student support";
    let cat;
    if (!state.catalog) tagsEl.replaceChildren(el("p", { class: "status", text: "Loading tags…" }));
    try { cat = await getCatalog(); } catch (e) {
      if (e.message !== "reauth") tagsEl.replaceChildren(el("p", { class: "status error", text: e.message }));
      return;
    }
    renderTags(cat);
  }

  function renderTags(cat) {
    const names = cat.course_names;
    const q = state.tagSearch.trim().toLowerCase();
    let tags = cat.tags;
    if (state.gapsOnly) tags = tags.filter((t) => t.gaps);
    if (q) tags = tags.filter((t) => has(t.label, q) || t.students.some((s) => has(s.name, q)));
    const withGaps = cat.tags.filter((t) => t.gaps).length;

    const search = el("input", { type: "search", id: "t-search", placeholder: "Search tags or students", "aria-label": "Search tags or students" });
    search.value = state.tagSearch;
    search.addEventListener("input", () => {
      const pos = search.selectionStart;
      state.tagSearch = search.value;
      renderTags(cat);
      const again = $("t-search");
      if (again) { again.focus(); again.setSelectionRange(pos, pos); }
    });
    const gapsBox = el("input", { type: "checkbox", id: "t-gaps" });
    gapsBox.checked = state.gapsOnly;
    gapsBox.addEventListener("change", () => { state.gapsOnly = gapsBox.checked; renderTags(cat); });

    const list = el("div", { class: "tag-list" }, tags.map((t) => {
      const det = el("details", { class: "tag-card" + (t.gaps ? " has-gaps" : "") });
      det.open = state.openTags.has(t.key) || (q && tags.length <= 3);
      det.addEventListener("toggle", () => { det.open ? state.openTags.add(t.key) : state.openTags.delete(t.key); });
      const status = el("ul", { class: "results", "aria-live": "polite" });

      async function fill(students, button) {
        button.disabled = true;
        const lines = [];
        for (const s of students) {
          button.textContent = "Adding… (" + (students.indexOf(s) + 1) + " of " + students.length + ")";
          try {
            const body = await changeTag(s.student_id, t, s.missing_from, []);
            lines.push(...outcome(t.label, body.results).map((li) => { li.textContent = s.name + ": " + li.textContent; return li; }));
          } catch (e) {
            if (e.message === "reauth") return;
            lines.push(el("li", { class: "error", text: s.name + ": " + e.message }));
          }
        }
        const fresh = await getCatalog(true).catch(() => cat);
        renderTags(fresh);
        const again = [...tagsEl.querySelectorAll(".tag-card")].find((d) => d.dataset.key === t.key);
        if (again) again.querySelector(".results").replaceChildren(...lines);
      }

      const gapped = t.students.filter((s) => s.missing_from.length);
      const fillAll = gapped.length > 1 ? el("button", { type: "button", class: "control", text: "Add for all " + gapped.length + " students in every course they take" }) : null;
      if (fillAll) fillAll.addEventListener("click", () => fill(gapped, fillAll));

      det.dataset.key = t.key;
      det.append(
        el("summary", { class: "tag-head" }, [
          el("span", { class: "course-name" }, [el("span", { class: "caret", "aria-hidden": "true", text: "▶" }), el("span", {}, marked(t.label, q))]),
          el("span", { class: "muted", text: plural(t.students.length, "student") + " · in " + plural(t.course_count, "course") }),
          t.gaps ? el("span", { class: "gap-badge", text: plural(t.gaps, "student") + " missing it in some courses" }) : el("span", { class: "ok", text: "Consistent" }),
        ]),
        el("div", { class: "course-body" }, [
          t.students.length ? el("ul", { class: "plain tag-students" }, t.students.map((s) => {
            const total = s.in.length + s.missing_from.length;
            const add = s.missing_from.length ? el("button", { type: "button", class: "control quiet", text: "Add in " + plural(s.missing_from.length, "more course") }) : null;
            if (add) add.addEventListener("click", () => fill([s], add));
            return el("li", {}, [
              el("a", { href: "#student=" + s.student_id, class: "who-link" }, marked(s.name, q)),
              el("span", { class: "muted", text: "in " + s.in.length + " of " + plural(total, "course") }),
              s.missing_from.length ? el("span", { class: "missing-from", text: "not in " + listed(s.missing_from.map((c) => names[c] || "a course")) }) : null,
              add,
            ]);
          })) : el("p", { class: "muted", text: "No students have this tag yet." }),
          fillAll ? el("p", {}, fillAll) : null,
          manage(t, status),
          status,
        ]),
      );
      return det;
    }));

    tagsEl.replaceChildren(
      el("p", { class: "lede" }, [
        plural(cat.tags.length, "differentiation tag") + " in current courses. ",
        withGaps ? el("strong", { text: plural(withGaps, "tag") + " " + (withGaps === 1 ? "is" : "are") + " missing" }) : "None are missing",
        withGaps ? " for some students in some of their courses." : " for any student in any of their courses.",
      ]),
      notNeededNote(cat),
      newTagForm(cat),
      el("ul", { class: "results central", id: "t-results", "aria-live": "polite" }),
      el("div", { class: "sheet" }, [
        el("div", { class: "tools" }, [
          el("div", { class: "search" }, search),
          el("label", { class: "check" }, [gapsBox, " Only tags with gaps"]),
        ]),
        tags.length ? list : el("p", { class: "empty", text: "No tags match." }),
      ]),
      el("p", { class: "note", text: "A tag counts as the same tag in every course when its tag set and name match. A gap isn't always a mistake: some tags only apply in some courses. Changes are made in Canvas as you, and Canvas only allows them where your role can manage differentiation tags; Canvas records who made each change." }),
    );
  }

  // --- Report cards -----------------------------------------------------------------------
  // Is each course's Canvas gradebook finished for a grading period? From the
  // same read as the student list (readiness.py).

  const reportsEl = $("reportsView");
  const on = (node, type, fn) => { node.addEventListener(type, fn); return node; };

  async function showReports() {
    reportsEl.hidden = false;
    document.title = "Report cards · Student support";
    const r = state.report;
    if (!r.data) reportsEl.replaceChildren(el("p", { class: "status", text: "Checking every course's gradebook…" }));
    try {
      const resp = await fetch("/api/support/readiness" + (r.period ? "?period=" + encodeURIComponent(r.period) : ""), { credentials: "same-origin" });
      const body = await resp.json().catch(() => ({}));
      if (resp.status === 401 && body.reauth_url) { window.Insights.reauth(body.reauth_url); return; }
      if (!resp.ok) throw new Error(body.message || "Couldn't check the gradebooks (HTTP " + resp.status + ").");
      r.data = body; r.period = body.period;
    } catch (e) { reportsEl.replaceChildren(el("p", { class: "status error", text: e.message })); return; }
    renderReports();
  }

  function fixCount(row, d) { return d.fix.reduce((n, k) => n + (row.counts[k] || 0), 0); }

  function renderReports() {
    const r = state.report, d = r.data;
    const q = r.q.trim().toLowerCase();
    let rows = d.rows.slice();
    const ready = rows.filter((x) => x.ready).length;
    if (r.onlyFix) rows = rows.filter((x) => !x.ready);
    if (q) rows = rows.filter((x) => has(x.name, q) || has(x.code, q) || x.teachers.some((t) => has(t, q)));
    const byTeacher = (x) => (x.teachers[0] || "~").toLowerCase();
    rows.sort(r.sort === "course" ? (a, b) => a.name.localeCompare(b.name)
      : r.sort === "teacher" ? (a, b) => byTeacher(a).localeCompare(byTeacher(b)) || a.name.localeCompare(b.name)
      : (a, b) => fixCount(b, d) - fixCount(a, d) || a.name.localeCompare(b.name));

    const period = on(el("select", { "aria-label": "Grading period", "data-filter": "" }, d.periods.map((p) => {
      const o = el("option", { value: p, text: p }); if (p === d.period) o.selected = true; return o; })), "change", (e) => { r.period = e.target.value; showReports(); });
    const search = on(el("input", { type: "search", id: "r-search", placeholder: "Find a course or teacher", "aria-label": "Find a course or teacher" }), "input", (e) => {
      const pos = e.target.selectionStart; r.q = e.target.value; renderReports();
      const again = $("r-search"); if (again) { again.focus(); again.setSelectionRange(pos, pos); } });
    search.value = r.q;
    const only = on(el("input", { type: "checkbox", id: "r-only" }), "change", (e) => { r.onlyFix = e.target.checked; renderReports(); });
    only.checked = r.onlyFix;
    const sort = on(el("select", { "aria-label": "Sort courses", "data-filter": "" }, [["fix", "Most to fix first"], ["course", "Course"], ["teacher", "Teacher"]].map(([v, t]) => {
      const o = el("option", { value: v, text: t }); if (v === r.sort) o.selected = true; return o; })), "change", (e) => { r.sort = e.target.value; renderReports(); });
    const copy = on(el("button", { type: "button", class: "control quiet", text: "Copy a list for teachers" }), "click", (e) => {
      const groups = {};
      d.rows.filter((x) => !x.ready).forEach((x) => (x.teachers.length ? x.teachers : ["No teacher listed"]).forEach((t) => { (groups[t] = groups[t] || []).push(x); }));
      const text = Object.keys(groups).sort().map((t) => t + "\n" + groups[t].map((x) => "- " + x.name + ": " +
        d.fix.filter((k) => x.counts[k]).map((k) => x.counts[k] + " " + d.labels[k].toLowerCase()).join("; ")).join("\n")).join("\n\n");
      window.Insights.copyText(("Report cards, " + d.period + ": what's left in Canvas\n\n" + text).trim(), e.target);
    });

    const list = rows.length ? el("div", { class: "report-list" }, rows.map((x) => courseReport(x, d)))
      : el("p", { class: "empty", text: r.onlyFix && !q ? "Every course is ready for " + d.period + "." : "No courses match." });
    reportsEl.replaceChildren(
      el("h2", { text: "Report cards" }),
      el("p", { class: "muted", text: "Is each course's Canvas gradebook finished? Grades don't flow to Blackbaud, so this is what to fix before they're copied over. Only work that counts toward the grade, and only current students." }),
      el("div", { class: "report-tools" }, [el("label", { class: "inline" }, ["Grading period ", period]), search,
        el("label", { class: "check", for: "r-only" }, [only, " Only courses with something to fix"]), sort, copy]),
      el("p", { class: "report-summary", role: "status" }, [el("strong", { text: ready + " of " + d.rows.length + (d.rows.length === 1 ? " course" : " courses") }), " ready for " + d.period + "." +
        (d.not_in_period ? " " + (d.not_in_period === 1 ? "1 course doesn't" : d.not_in_period + " courses don't") + " use this grading period." : "")]),
      list,
    );
  }

  function courseReport(x, d) {
    const chips = x.ready ? [el("span", { class: "rc-chip ok", text: "Ready" })]
      : d.fix.filter((k) => x.counts[k]).map((k) => el("span", { class: "rc-chip warn", text: x.counts[k] + " " + d.labels[k].toLowerCase() }));
    const looks = d.look.filter((k) => x.counts[k]).map((k) => el("span", { class: "rc-chip", text: x.counts[k] + " " + d.labels[k].toLowerCase() }));
    const section = (k) => !x.items[k].length ? null : el("div", { class: "report-kind" }, [
      el("h4", { text: d.labels[k] }),
      el("ul", {}, x.items[k].map((it) => el("li", {}, [
        it.url ? el("a", { href: it.url, target: "_blank", rel: "noopener", text: it.assignment }) : it.assignment,
        it.due_at ? el("span", { class: "muted", text: " · due " + fmtDate(it.due_at) }) : null,
        it.students.length ? el("span", { class: "muted", text: ": " + it.students.join(", ") + (it.count > it.students.length ? " and " + (it.count - it.students.length) + " more" : "") }) : null,
      ]))),
    ]);
    return el("details", { class: "report-course" + (x.ready ? " ready" : "") }, [
      el("summary", {}, [el("span", { class: "report-name" }, [el("strong", { text: x.name }), el("span", { class: "muted", text: " · " + (x.teachers.join(", ") || "No teacher listed") })]),
        el("span", { class: "report-chips" }, [...chips, ...looks])]),
      ...[...d.fix, ...d.look].map(section),
      el("p", {}, el("a", { href: x.gradebook, target: "_blank", rel: "noopener", text: "Open the gradebook in Canvas" })),
    ]);
  }

  // --- Shell ---------------------------------------------------------------------------

  function route() {
    if (!state.data) return;
    const m = location.hash.match(/student=(\d+)/);
    const onTags = location.hash.startsWith("#tags");
    const onReports = location.hash.startsWith("#reports");
    $("views").hidden = !!m;
    $("nav-students").setAttribute("aria-current", !m && !onTags && !onReports ? "page" : "false");
    $("nav-tags").setAttribute("aria-current", onTags ? "page" : "false");
    $("nav-reports").setAttribute("aria-current", onReports ? "page" : "false");
    reportsEl.hidden = !onReports;
    if (m) {
      if (listEl.hidden === false) state.scrollY = window.scrollY;
      state.from = tagsEl.hidden === false ? "tags" : state.from === "tags" && detailEl.hidden === false ? "tags" : "list";
      tagsEl.hidden = true;
      showStudent(m[1]);
    } else if (onTags) {
      detailEl.hidden = true;
      listEl.hidden = true;
      showTags();
    } else if (onReports) {
      detailEl.hidden = true;
      listEl.hidden = true;
      tagsEl.hidden = true;
      showReports();
    } else if (state.dirty) {
      load(false);  // tags changed: the list reads the updated copy (quick)
    } else {
      detailEl.hidden = true;
      tagsEl.hidden = true;
      listEl.hidden = false;
      document.title = "Student support · Insights";
      renderList();
      window.scrollTo(0, state.scrollY);
    }
  }

  function showError(message) {
    $("loading").hidden = false;
    $("loading").querySelector(".skeleton").hidden = true;
    $("status").className = "status error";
    $("status").textContent = message;
  }

  async function load(fresh) {
    const first = !state.data;
    $("loading").hidden = !first;
    $("refresh").disabled = true;
    $("updated").textContent = first ? "" : fresh ? "Refreshing… this reads every course" : "Loading…";
    let resp, body = {};
    try {
      const params = new URLSearchParams();
      if (fresh) params.set("refresh", "1");
      if (state.term) params.set("term", state.term);
      resp = await fetch("/api/support/students" + (params.toString() ? "?" + params : ""), { credentials: "same-origin" });
      try { body = await resp.json(); } catch (e) { /* not JSON */ }
    } catch (e) {
      $("refresh").disabled = false;
      return showError("Couldn't reach Insights. Check your connection, then choose Refresh.");
    }
    $("refresh").disabled = false;
    if (resp.status === 401 && body.reauth_url) { window.Insights.reauth(body.reauth_url); return; }
    if (!resp.ok) return showError(body.message || "Couldn't load the school (HTTP " + resp.status + ").");
    state.data = body;
    state.dirty = false;
    tz = body.school && body.school.timezone;
    $("loading").hidden = true;
    $("updated").textContent = "Updated " + new Date(body.generated_at).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit", timeZone: tz });
    route();
  }

  window.addEventListener("hashchange", route);
  $("refresh").addEventListener("click", () => load(true));
  load(false);
})();
