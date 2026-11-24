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
    const b = el("button", { type: "button", class: "sort" + (on ? " on" : "") }, num ? [arrow, label] : [label, arrow]);
    b.addEventListener("click", () => {
      state.sort = on ? { key, dir: -state.sort.dir } : { key, dir: key === "name" || key === "grade" ? 1 : -1 };
      renderList();
    });
    return el("span", { class: num ? "col num" : "", "aria-sort": on ? (state.sort.dir > 0 ? "ascending" : "descending") : null }, b);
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
    ]);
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
    if (resp.status === 401 && body.reauth_url) { location.assign(body.reauth_url); return; }
    if (!resp.ok) return detailEl.replaceChildren(backLink(), el("p", { class: "status error", text: body.message || "Couldn't load this student." }));
    const s = body.student;
    const flaggedCourses = s.courses.filter((c) => c.flags.length).length;
    detailEl.replaceChildren(
      backLink(),
      el("div", { class: "student-head" }, [
        el("h2", { class: "student-name", text: s.name }),
        tagChips(s.tags),
      ]),
      el("p", { class: "lede" }, flaggedCourses
        ? [el("strong", { class: "attention", text: "Flags in " + flaggedCourses + " of " + plural(s.course_count, "course") }), ". Lowest grade " + pct(s.lowest_grade) + (s.lowest_course ? " in " + s.lowest_course : "") + "; " + plural(s.recent_missing, "assignment") + " missing in the last " + t.window_days + " days."]
        : ["No flags in any of " + plural(s.course_count, "course") + ". Lowest grade " + pct(s.lowest_grade) + (s.lowest_course ? " in " + s.lowest_course : "") + "."]),
      el("div", { class: "course-list" }, s.courses.map((c) => courseCard(c, s, body.low_grade))),
    );
    document.title = s.name + " · Student support";
    window.scrollTo(0, 0);
  }

  function backLink() {
    const a = el("a", { href: "#", class: "back" }, "← All students");
    return a;
  }

  // --- Shell ---------------------------------------------------------------------------

  function route() {
    if (!state.data) return;
    const m = location.hash.match(/student=(\d+)/);
    if (m) {
      state.scrollY = window.scrollY;
      showStudent(m[1]);
    } else {
      detailEl.hidden = true;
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
    if (resp.status === 401 && body.reauth_url) { location.assign(body.reauth_url); return; }
    if (!resp.ok) return showError(body.message || "Couldn't load the school (HTTP " + resp.status + ").");
    state.data = body;
    tz = body.school && body.school.timezone;
    $("loading").hidden = true;
    $("updated").textContent = "Updated " + new Date(body.generated_at).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit", timeZone: tz });
    route();
  }

  window.addEventListener("hashchange", route);
  $("refresh").addEventListener("click", () => load(true));
  load(false);
})();
