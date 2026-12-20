// Insights teacher page. Builds the DOM with textContent only: names and
// comments come from Canvas and are never treated as HTML.
(function () {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const courseId = $("app").dataset.courseId;
  const statusEl = $("status");
  const loadingEl = $("loading");
  const groupPicker = $("group-picker");
  const groupInput = $("group-input");
  const groupList = $("group-list");
  const groupClear = $("group-clear");
  const tagsEl = $("tags");
  const TABS = ["setup", "students", "feedback", "missing", "blind", "reports", "disclosures"];
  const OWN_DATA = ["setup", "disclosures"];   // tabs that load their own data, without the course's
  const panels = Object.fromEntries(TABS.map((t) => [t, $("panel-" + t)]));
  const tabs = Object.fromEntries(TABS.map((t) => [t, $("tab-" + t)]));

  const state = {
    data: null, group: "all", tag: "all", period: null, tab: "students",
    flag: "", search: "", commentsOnly: false, showAllMissing: false,
    sort: { key: "flags", dir: -1 }, open: new Set(),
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

  // Text with the search term highlighted, built without innerHTML.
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

  function link(text, href, q) {
    const safe = typeof href === "string" && /^https?:\/\//i.test(href);
    const body = marked(text, q);
    return safe ? el("a", { href, target: "_blank", rel: "noopener" }, body) : body;
  }

  const KIND_NAMES = { S: "Summative", F: "Formative" };
  function kindBadge(kind) {
    return kind ? el("span", { class: "kind kind-" + kind, title: KIND_NAMES[kind], "aria-label": KIND_NAMES[kind], text: kind }) : null;
  }
  function titled(name, url, kind, q) {
    return el("span", { class: "titled" }, [kindBadge(kind), link(name, url, q)]);
  }

  function date(iso) {
    return iso ? new Date(iso).toLocaleDateString(undefined, { month: "short", day: "numeric", timeZone: tz }) : "";
  }
  function days(n) {
    if (n === null || n === undefined) return "–";
    if (n < 1 / 24) return "under an hour";
    if (n < 1) return Math.round(n * 24) + " hr";
    return n.toFixed(1) + " days";
  }
  function share(x) { return x === null || x === undefined ? "–" : Math.round(x * 100) + "%"; }
  function pct(p) { return p === null || p === undefined ? "–" : Math.round(p) + "%"; }
  function plural(n, one, many) { return n + " " + (n === 1 ? one : many || one + "s"); }

  function figure(value, label, attention) {
    return el("div", { class: "figure" + (attention ? " attention" : "") }, [
      el("div", { class: "value", text: value }),
      el("div", { class: "label", text: label }),
    ]);
  }
  function num(n, hot) {
    return el("td", { class: "num" + (n === 0 ? " zero" : hot && hot(n) ? " hot" : ""), text: String(n) });
  }
  function emptySheet(text) { return el("div", { class: "sheet" }, el("p", { class: "empty", text })); }

  function tagLabel() {
    return (state.data.tags.find((t) => t.key === state.tag) || {}).label || "All work";
  }
  function inTagText() { return state.tag === "all" ? "" : " in " + tagLabel(); }
  function inTag(row) { return state.tag === "all" || (row.tags || []).includes(state.tag); }
  function inGroup(st) { return state.group === "all" || st.group_keys.includes(state.group); }
  // Each tag is a button: choosing it shows only students with that tag.
  // Differentiation tags, by key. Chips show the tag's own name (the set
  // name, like "School Managed 1", repeats on every tag and is left to the
  // picker); the full name is on hover. Each chip filters to its tag.
  function tagGroup(key) { return state.data.groups.find((g) => g.key === key); }
  function tagShort(key) { const g = tagGroup(key); return g ? g.short || g.label : ""; }
  function diffTags(keys, limit) {
    if (!keys || !keys.length) return null;
    const shown = limit && keys.length > limit + 1 ? keys.slice(0, limit) : keys;
    const more = keys.length - shown.length;
    const out = el("span", { class: "dtags" }, shown.map((k) => {
      const g = tagGroup(k);
      if (!g) return null;
      const b = el("button", { type: "button", class: "dtag", title: g.label + " · show only these students", text: g.short || g.label });
      b.addEventListener("click", (e) => { e.preventDefault(); e.stopPropagation(); setGroup(g.key); });
      return b;
    }).filter(Boolean));
    if (more) out.append(el("span", { class: "dtag more", title: keys.slice(shown.length).map(tagShort).join("\n"), text: "+" + more + " more" }));
    return out;
  }
  function average(rows) {
    let earned = 0, possible = 0;
    for (const r of rows) if (r.pct !== null && r.pct !== undefined) { earned += r.score; possible += r.points; }
    return possible ? (100 * earned) / possible : null;
  }


  // --- SpeedGrader and trends ------------------------------------------------------

  function speedGraderUrl(assignmentId, studentId) {
    const base = (state.data && state.data.canvas_url) || "";
    if (!/^https?:\/\//i.test(base)) return null;
    return base + "/courses/" + encodeURIComponent(courseId) + "/gradebook/speed_grader?assignment_id=" +
      encodeURIComponent(assignmentId) + (studentId ? "&student_id=" + encodeURIComponent(studentId) : "");
  }
  function speedGrader(assignmentId, studentId, label, strong) {
    const href = speedGraderUrl(assignmentId, studentId);
    return href ? el("a", { class: "sg" + (strong ? " strong" : ""), href, target: "_blank", rel: "noopener", title: "Open in SpeedGrader" }, label || "SpeedGrader") : null;
  }

  const SVG = "http://www.w3.org/2000/svg";
  function svg(tag, attrs, children) {
    const n = document.createElementNS(SVG, tag);
    for (const [k, v] of Object.entries(attrs || {})) if (v !== null && v !== undefined) n.setAttribute(k, v);
    for (const c of [].concat(children || [])) if (c) n.append(c);
    return n;
  }
  function svgTitle(text) { const t = document.createElementNS(SVG, "title"); t.textContent = text; return t; }

  // Scored work, oldest first, for a trend.
  function trendPoints(rows) {
    return rows.filter((r) => r.pct !== null && r.pct !== undefined && r.due_at)
      .slice().sort((a, b) => (a.due_at < b.due_at ? -1 : a.due_at > b.due_at ? 1 : 0));
  }
  function yScale(points, top, bottom) {
    const lo = Math.max(0, Math.min(50, ...points.map((p) => p.pct)) - 5);
    const hi = Math.max(100, ...points.map((p) => p.pct));
    return (v) => bottom - ((v - lo) / (hi - lo)) * (bottom - top);
  }

  // A small line beside the average: the shape of recent scores at a glance.
  function sparkline(points, low) {
    if (points.length < 2) return null;
    const w = 64, h = 20, pad = 3;
    const x = (i) => pad + (i * (w - 2 * pad)) / (points.length - 1);
    const y = yScale(points, pad, h - pad);
    const last = points[points.length - 1];
    return svg("svg", { class: "spark", width: w, height: h, viewBox: "0 0 " + w + " " + h, role: "img", "aria-label": "Score trend, last " + pct(last.pct) }, [
      svgTitle(points.map((p) => p.name + ": " + pct(p.pct)).join("\n")),
      svg("polyline", { points: points.map((p, i) => x(i).toFixed(1) + "," + y(p.pct).toFixed(1)).join(" "), fill: "none", class: "spark-line" }),
      svg("circle", { cx: x(points.length - 1), cy: y(last.pct), r: 2.5, class: last.pct < low ? "spark-dot low" : "spark-dot" }),
    ]);
  }

  // The larger trend inside a student: every score in date order, with the
  // school's low-grade line for reference.
  function trendChart(points, low) {
    if (points.length < 2) return null;
    const w = 640, h = 120, left = 36, right = 12, top = 12, bottom = h - 22;
    const x = (i) => left + (i * (w - left - right)) / (points.length - 1);
    const y = yScale(points, top, bottom);
    const grid = [50, 70, 90, 100].filter((v) => y(v) >= top - 1 && y(v) <= bottom + 1);
    const nodes = grid.map((v) => svg("g", {}, [
      svg("line", { x1: left, x2: w - right, y1: y(v), y2: y(v), class: v === low ? "grid low" : "grid" }),
      svg("text", { x: left - 6, y: y(v) + 4, class: "axis", "text-anchor": "end" }, document.createTextNode(v + "%")),
    ]));
    if (!grid.includes(low) && y(low) >= top && y(low) <= bottom) {
      nodes.push(svg("line", { x1: left, x2: w - right, y1: y(low), y2: y(low), class: "grid low" }));
    }
    nodes.push(svg("polyline", { points: points.map((p, i) => x(i).toFixed(1) + "," + y(p.pct).toFixed(1)).join(" "), fill: "none", class: "trend-line" }));
    points.forEach((p, i) => nodes.push(svg("circle", { cx: x(i), cy: y(p.pct), r: 4, class: p.pct < low ? "trend-dot low" : "trend-dot" },
      svgTitle(p.name + " · " + date(p.due_at) + " · " + pct(p.pct)))));
    nodes.push(svg("text", { x: left, y: h - 4, class: "axis" }, document.createTextNode(date(points[0].due_at))));
    nodes.push(svg("text", { x: w - right, y: h - 4, class: "axis", "text-anchor": "end" }, document.createTextNode(date(points[points.length - 1].due_at))));
    return el("figure", { class: "trend" }, [
      svg("svg", { viewBox: "0 0 " + w + " " + h, role: "img", "aria-label": "Scores over time, " + points.length + " assignments" }, nodes),
      el("figcaption", { text: "Scores in due-date order. The red line is " + low + "%. Point at a dot for the assignment." }),
    ]);
  }

  // --- Students --------------------------------------------------------------

  function scoreCell(r, lowBelow) {
    const parts = [];
    if (r.late) parts.push(el("span", { class: "tag-late", text: "Late" }));
    if (r.missing) parts.push(el("span", { class: "tag-missing", text: "Missing" }));
    if (r.excused) parts.push(el("span", { class: "none", text: "Excused" }));
    else if (r.score === null || r.score === undefined) {
      if (!r.missing) parts.push(el("span", { class: "none", text: "Not scored" }));
    } else {
      const pts = Number.isInteger(r.score) ? r.score : r.score.toFixed(1);
      parts.push(el("span", { class: "frac", text: r.points ? pts + " / " + r.points : String(pts) }));
      if (r.points) parts.push(el("span", { class: "pct" + (r.pct < lowBelow ? " low" : ""), text: pct(r.pct) }));
    }
    return el("span", { class: "score" }, parts);
  }

  function entry(r, q, lowBelow, studentId) {
    const notes = r.comments.map((c) =>
      el("blockquote", { class: "note-in-margin" + (c.by_student ? " student" : "") }, [
        el("p", {}, marked(c.text, q)),
        el("cite", { text: (c.by_student ? "Student" : c.author || "Teacher") + (c.at ? ", " + date(c.at) : "") }),
      ]));
    const marks = r.rubric.filter((m) => m.comments || (m.points !== null && m.points !== undefined));
    if (marks.length) {
      notes.push(el("ul", { class: "rubric", "aria-label": "Rubric" }, marks.map((m) => el("li", {}, [
        el("span", { class: "crit", text: m.criterion }),
        m.points !== null && m.points !== undefined ? el("span", { class: "pts", text: m.points + " pts" }) : null,
        m.comments ? el("span", { class: "rc" }, marked(m.comments, q)) : null,
      ]))));
    }
    return el("li", { class: "entry" }, [
      el("div", { class: "entry-top" }, [
        el("div", {}, [titled(r.name, r.url, r.kind, q), r.due_at ? el("span", { class: "entry-due", text: "due " + date(r.due_at) }) : null]),
        el("span", { class: "entry-right" }, [scoreCell(r, lowBelow), speedGrader(r.assignment_id, studentId)]),
      ]),
      ...notes,
    ]);
  }

  const has = (text, q) => String(text || "").toLowerCase().includes(q);
  const rowHas = (r, q) => has(r.name, q) || r.comments.some((c) => has(c.text, q)) || r.rubric.some((m) => has(m.comments, q));
  const hasComments = (r) => r.comments.length > 0 || r.rubric.some((m) => m.comments);

  function asText(st, rows) {
    const out = [st.name];
    for (const r of rows) {
      const lines = r.comments.filter((c) => !c.by_student).map((c) => "- " + c.text)
        .concat(r.rubric.filter((m) => m.comments).map((m) => "- " + m.criterion + ": " + m.comments));
      if (!lines.length) continue;
      out.push("", r.name + (r.pct !== null && r.pct !== undefined ? " (" + pct(r.pct) + ")" : ""), ...lines);
    }
    return out.join("\n");
  }

  const SORTS = {
    name: (s) => s.sortable_name.toLowerCase(),
    grade: (s) => (s.current_score === null ? -1 : s.current_score),
    average: (s) => { const a = average(s.feedback.filter(inTag)); return a === null ? -1 : a; },
    comments: (s) => s.comment_count,
    flags: (s) => s.flags.length,
    tags: (s) => (s.diff_tags.length ? "0" + s.diff_tags.map(tagShort).sort().join(", ").toLowerCase() : "1"),
  };

  function sortButton(key, label, alignNum, extraClass) {
    const on = state.sort.key === key;
    // The arrow appears only on the sorted column, on the side away from the
    // column's edge, so every label lines up with the values under it.
    const arrow = on ? el("span", { class: "arrow", "aria-hidden": "true", text: state.sort.dir > 0 ? "▲" : "▼" }) : null;
    const said = on ? el("span", { class: "visually-hidden", text: state.sort.dir > 0 ? ", sorted low to high" : ", sorted high to low" }) : null;
    const b = el("button", { type: "button", class: "sort" + (on ? " on" : "") }, alignNum ? [arrow, label, said] : [label, arrow, said]);
    b.addEventListener("click", () => {
      state.sort = on ? { key, dir: -state.sort.dir } : { key, dir: key === "name" || key === "tags" ? 1 : -1 };
      render();
    });
    return el("span", { class: [alignNum ? "col num" : "", extraClass || ""].join(" ").trim() || null }, b);
  }

  function renderStudents(sv) {
    const t = sv.thresholds;
    const q = state.search.trim().toLowerCase();
    const scope = sv.students.filter(inGroup);
    const counts = {};
    for (const s of scope) for (const f of s.flags) counts[f.key] = (counts[f.key] || 0) + 1;
    const flagged = scope.filter((s) => s.flags.length).length;

    // Name the chosen section or tag, so a filtered view is never mistaken for the class.
    const group = state.data.groups.find((g) => g.key === state.group);
    const lede = el("p", { class: "lede" });
    if (group && group.type !== "all") lede.append(el("span", { class: "dtag big", text: group.label }), " ");
    if (flagged) {
      lede.append(el("strong", { class: "attention", text: plural(flagged, "student") }),
        " of " + scope.length + " may need support. Open a student to see why, along with every grade and comment.");
    } else {
      lede.append("No support flags for these " + plural(scope.length, "student") + ". Open a student to see every grade and comment.");
    }

    const tagNote = state.data.diff_tags_note
      ? el("p", { class: "note", text: "Differentiation tags aren't showing: " + state.data.diff_tags_note + "." })
      : null;

    // One chip per flag that actually occurs, so nothing reads "0".
    const flagChip = (key, label, n) => {
      const b = el("button", { type: "button", class: "chip" + (key ? " flag-chip" : ""), "aria-pressed": state.flag === key ? "true" : "false" },
        [label, el("span", { class: "count", text: String(n) })]);
      b.addEventListener("click", () => { state.flag = state.flag === key ? "" : key; render(); });
      return b;
    };
    const chips = el("div", { class: "chips", role: "group", "aria-label": "Show students" }, [
      flagChip("", "Everyone", scope.length),
      ...Object.keys(sv.flag_labels).filter((k) => counts[k]).map((k) => flagChip(k, sv.flag_labels[k], counts[k])),
    ]);

    const search = el("input", { type: "search", id: "fb-search", placeholder: "Search names, assignments and comments", "aria-label": "Search names, assignments and comments" });
    search.value = state.search;
    search.addEventListener("input", () => {
      const pos = search.selectionStart;
      state.search = search.value;
      render();
      const again = $("fb-search");
      if (again) { again.focus(); again.setSelectionRange(pos, pos); }
    });

    let list = scope.filter((s) => !state.flag || s.flags.some((f) => f.key === state.flag));
    if (q) list = list.filter((s) => has(s.name, q) || s.feedback.some((r) => inTag(r) && rowHas(r, q)));
    const key = SORTS[state.sort.key];
    list = list.slice().sort((a, b) => {
      const x = key(a), y = key(b);
      const c = x < y ? -1 : x > y ? 1 : 0;
      return c * state.sort.dir || a.sortable_name.localeCompare(b.sortable_name);
    });

    const withTags = scope.some((s) => s.diff_tags.length);
    const rowClass = "row" + (withTags ? " with-tags" : "");
    const roster = el("ul", { class: "roster" });
    roster.append(el("li", {}, el("div", { class: rowClass + " head" }, [
      sortButton("name", "Student"), withTags ? sortButton("tags", "Tags", false, "tags-head") : null, sortButton("grade", "Canvas grade", true),
      sortButton("average", state.tag === "all" ? "Average" : tagLabel() + " avg", true),
      sortButton("comments", "Comments", true), sortButton("flags", "Flags"),
    ])));

    for (const st of list) {
      const tagged = st.feedback.filter(inTag);
      let rows = q && !has(st.name, q) ? tagged.filter((r) => rowHas(r, q)) : tagged;
      if (state.commentsOnly) rows = rows.filter(hasComments);
      const low = st.current_score !== null && st.current_score < t.low_grade;

      const summary = el("summary", { class: rowClass }, [
        el("span", { class: "who" }, [
          el("span", { class: "caret", "aria-hidden": "true", text: "▶" }),
          el("span", { class: "name" }, marked(st.name, q)),
          st.sections.length ? el("span", { class: "sec", text: st.sections.join(", ") }) : null,
          el("span", { class: "compact" + (low ? " hot" : ""), text: pct(st.current_score) }),
        ]),
        withTags ? el("span", { class: "tag-col" }, diffTags(st.diff_tags, 2)) : null,
        el("span", { class: "col num" + (low ? " hot" : ""), text: pct(st.current_score) }),
        el("span", { class: "col num avg" }, [sparkline(trendPoints(tagged), t.low_grade), el("span", { text: pct(average(tagged)) })]),
        el("span", { class: "col num" + (st.comment_count ? "" : " zero"), text: String(st.comment_count) }),
        st.flags.length
          ? el("span", { class: "flags" }, st.flags.map((f) => el("span", { class: "flag", title: f.detail, text: f.label })))
          : el("span", { class: "ok", text: "No flags" }),
      ]);

      const only = el("input", { type: "checkbox" });
      only.checked = state.commentsOnly;
      only.addEventListener("change", () => { state.commentsOnly = only.checked; state.open.add(st.student_id); render(); });
      const copy = el("button", { type: "button", class: "control quiet", text: "Copy comments" });
      copy.addEventListener("click", async () => {
        try { await navigator.clipboard.writeText(asText(st, rows)); copy.textContent = "Copied"; }
        catch (e) { copy.textContent = "Your browser blocked copying"; }
        setTimeout(() => { copy.textContent = "Copy comments"; }, 2500);
      });

      const empty = q ? "Nothing here matches your search."
        : state.commentsOnly ? "No comments on work" + inTagText() + " yet."
        : "No scored or commented work" + inTagText() + " yet.";
      const detail = el("div", { class: "detail" }, [
        st.flags.length ? el("ul", { class: "why" }, st.flags.map((f) => el("li", {}, [el("strong", { text: f.label + ". " }), f.detail + "."]))) : null,
        st.diff_tags.length > 2 ? el("p", { class: "all-tags" }, [el("span", { class: "muted", text: "Tags " }), diffTags(st.diff_tags)]) : null,
        trendChart(trendPoints(tagged), t.low_grade),
        el("div", { class: "detail-bar" }, [
          el("span", { class: "averages" }, [
            el("span", {}, ["Summative ", el("b", { text: pct(st.averages.S) })]),
            el("span", {}, ["Formative ", el("b", { text: pct(st.averages.F) })]),
            el("span", {}, ["All work ", el("b", { text: pct(st.averages.all) })]),
          ]),
          el("span", { class: "detail-actions" }, [
            el("label", { class: "toggle" }, [only, "Only work with comments"]),
            st.comment_count ? copy : null,
          ]),
        ]),
        rows.length ? el("ul", { class: "timeline" }, rows.map((r) => entry(r, q, t.low_grade, st.student_id))) : el("p", { class: "empty", text: empty }),
      ]);

      const det = el("details", {}, [summary, detail]);
      det.open = state.open.has(st.student_id) || (!!q && rows.length > 0);
      det.addEventListener("toggle", () => { if (det.open) state.open.add(st.student_id); else state.open.delete(st.student_id); });
      roster.append(el("li", {}, det));
    }

    return [
      lede,
      tagNote,
      el("div", { class: "sheet" }, [
        el("div", { class: "tools" }, [el("div", { class: "search" }, search), chips]),
        list.length ? roster : el("p", { class: "empty", text: q ? "No students or comments match “" + state.search.trim() + "”." : "No students have this flag." }),
      ]),
      el("details", { class: "help" }, [
        el("summary", { text: "How flags work" }),
        el("ul", {}, [
          el("li", { text: "Missing work: " + t.missing + " or more missing in the last " + t.window_days + " days." }),
          el("li", { text: "Low grade: Canvas current grade below " + t.low_grade + "%." }),
          el("li", { text: "Low summative average: below " + t.low_summative + "% on summative work." }),
          el("li", { text: "Scores dropping: the last " + t.decline_window + " scores average " + t.decline_points + " or more points below the " + t.decline_window + " before them." }),
          el("li", { text: "Often late: " + t.late + " or more late in the last " + t.window_days + " days." }),
          el("li", { text: "Nothing turned in lately: none of the work due in the last " + t.window_days + " days has been turned in or scored." }),
          el("li", { text: "Averages are points earned over points possible. Comments include rubric comments. Your school sets these thresholds." }),
        ]),
      ]),
    ];
  }

  // --- Grading -----------------------------------------------------------------

  // How the class did on one assignment: how many scores fell in each 5%
  // band (red below the low-grade line), with the median marked, on a scale
  // shared by every row so assignments compare.
  function spreadStrip(a, scale, low) {
    if (!a.spread || !a.spread.length) return el("span", { class: "muted", text: "–" });
    const step = 5, bins = Math.round((scale.hi - scale.lo) / step), w = 100, h = 24, bw = w / bins;
    const counts = new Array(bins).fill(0);
    a.spread.forEach((v) => { counts[Math.max(0, Math.min(bins - 1, Math.floor((Math.min(v, scale.hi - 0.01) - scale.lo) / step)))]++; });
    const most = Math.max(...counts), x = (v) => ((Math.min(scale.hi, Math.max(scale.lo, v)) - scale.lo) / (scale.hi - scale.lo)) * w;
    const lowest = a.spread[0], highest = a.spread[a.spread.length - 1];
    const summary = plural(a.spread.length, "graded score") + ": median " + pct(a.median_pct) + ", lowest " + pct(lowest) + ", highest " + pct(highest)
      + (low ? "; " + a.spread.filter((v) => v < low).length + " below " + low + "%" : "");
    const bars = counts.map((c, i) => {
      if (!c) return null;
      const bh = Math.max(3, (c / most) * (h - 6)), x0 = i * bw + 1, y0 = h - 2 - bh;
      return svg("rect", { x: x0.toFixed(1), y: y0.toFixed(1), width: Math.max(2, bw - 2).toFixed(1), height: bh.toFixed(1), rx: 1.5,
        class: "spread-bar" + (low && scale.lo + (i + 1) * step <= low ? " low" : "") });
    });
    return el("span", { class: "spread" }, [
      svg("svg", { class: "spread-svg", width: w, height: h + 5, viewBox: "0 0 " + w + " " + (h + 5), role: "img", "aria-label": summary }, [
        svgTitle(summary),
        svg("line", { x1: 0, x2: w, y1: h - 1.5, y2: h - 1.5, class: "spread-axis" }),
        low ? svg("line", { x1: x(low), x2: x(low), y1: 0, y2: h - 1, class: "spread-low" }) : null,
        ...bars,
        svg("path", { d: "M" + x(a.median_pct).toFixed(1) + "," + (h - 1) + " l-3.5,5 h7 z", class: "spread-median" }),
      ].filter(Boolean)),
      el("span", { class: "spread-med", text: pct(a.median_pct) }),
    ]);
  }

  function renderFeedback(v, low) {
    const s = v.summary;
    const figures = el("div", { class: "figures" }, [
      figure(String(s.awaiting), "submissions waiting for a grade" + (s.awaiting ? ", across " + plural(s.assignments_awaiting, "assignment") : ""), s.awaiting > 0),
      figure(days(s.oldest_wait_days), "longest current wait"),
      figure(days(s.median_turnaround_days), "typical time from submission to grade"),
      figure(share(s.comment_rate), "of graded work has a comment"),
    ]);
    if (!v.assignments.length) return [figures, emptySheet("Nothing has been submitted or graded" + inTagText() + " yet.")];
    const every = v.assignments.flatMap((a) => a.spread || []);
    const scale = { lo: Math.min(50, ...every.map((x) => Math.floor(x / 10) * 10)), hi: Math.max(100, ...every.map((x) => Math.ceil(x / 5) * 5)) };
    const table = el("table", {}, [
      el("thead", {}, el("tr", {}, [
        el("th", { text: "Assignment" }), el("th", { text: "Due" }),
        el("th", { class: "num", text: "Submitted" }), el("th", { class: "num", text: "Graded" }),
        el("th", { class: "num", text: "Waiting" }), el("th", { class: "num", text: "Longest wait" }),
        el("th", { class: "num", text: "Typical turnaround" }), el("th", { class: "num", text: "With comments" }),
        el("th", { text: "Scores", title: "How many graded scores fell in each 5% band; the mark underneath is the median" }),
      ])),
      el("tbody", {}, v.assignments.map((a) => el("tr", {}, [
        el("td", {}, [
          titled(a.name, a.url, a.kind),
          el("div", { class: "sg-line" }, a.awaiting
            ? speedGrader(a.assignment_id, null, "Grade " + a.awaiting + " in SpeedGrader", true)
            : speedGrader(a.assignment_id, null, "SpeedGrader")),
        ]),
        el("td", { class: "when", text: a.due_at ? date(a.due_at) : "No due date" }),
        num(a.submitted), num(a.graded), num(a.awaiting, (n) => n > 0),
        el("td", { class: "num", text: days(a.oldest_wait_days) }),
        el("td", { class: "num", text: days(a.median_turnaround_days) }),
        el("td", { class: "num", text: a.graded ? share(a.with_comments / a.graded) : "–" }),
        el("td", { class: "spread-cell" }, spreadStrip(a, scale, low)),
      ]))),
    ]);
    return [
      figures,
      el("div", { class: "sheet" }, el("div", { class: "table-wrap" }, table)),
      el("p", { class: "note", text: "Turnaround runs from submission to the last time Canvas recorded a grade, so regrading lengthens it. Paper work scored without an online submission counts as graded but has no turnaround." }),
    ];
  }

  // --- Missing work -------------------------------------------------------------

  function renderMissing(v) {
    const s = v.summary;
    const figures = el("div", { class: "figures" }, [
      figure(String(s.flagged), "students with " + s.threshold + "+ missing in the last " + s.window_days + " days", s.flagged > 0),
      figure(String(s.with_missing), "of " + plural(s.students, "student") + " have something missing"),
      figure(String(s.missing_total), "missing assignments"),
      figure(String(s.late_total), "late submissions"),
    ]);
    const visible = v.students.filter((r) => state.showAllMissing || r.missing > 0 || r.late > 0);
    const toggle = el("input", { type: "checkbox" });
    toggle.checked = state.showAllMissing;
    toggle.addEventListener("change", () => { state.showAllMissing = toggle.checked; render(); });

    const list = el("ul", { class: "roster" });
    if (visible.length) list.append(el("li", {}, el("div", { class: "row head missing-cols" }, [
      el("span", { text: "Student" }), el("span", { class: "col num", text: "Missing, last " + s.window_days + " days" }),
      el("span", { class: "col num", text: "Missing, all" }), el("span", { class: "col num", text: "Late" }), el("span", {}),
    ])));
    for (const r of visible) {
      list.append(el("li", {}, el("details", {}, [
        el("summary", { class: "row missing-cols" }, [
          el("span", { class: "who-cell" }, [
            el("span", { class: "who" }, [el("span", { class: "caret", "aria-hidden": "true", text: "▶" }), el("span", { class: "name", text: r.name }), r.sections.length ? el("span", { class: "sec", text: r.sections.join(", ") }) : null]),
            diffTags(r.diff_tags, 2),
          ]),
          el("span", { class: "col num" + (r.flagged ? " hot" : r.recent_missing ? "" : " zero"), text: String(r.recent_missing) }),
          el("span", { class: "col num" + (r.missing ? "" : " zero"), text: String(r.missing) }),
          el("span", { class: "col num" + (r.late ? "" : " zero"), text: String(r.late) }),
          el("span", { class: "flags" }, [
            el("span", { class: "compact", text: r.missing + " missing" + (r.late ? ", " + r.late + " late" : "") }),
            r.flagged ? el("span", { class: "flag", text: "Flagged" }) : null,
          ]),
        ]),
        r.missing_items.length
          ? el("ul", { class: "items" }, r.missing_items.map((m) => el("li", {}, [titled(m.name, m.url, m.kind), el("span", { class: "when", text: m.due_at ? "due " + date(m.due_at) : "" }), speedGrader(m.assignment_id, r.student_id)])))
          : el("p", { class: "items", text: "Nothing missing; " + plural(r.late, "late submission") + "." }),
      ])));
    }
    return [
      figures,
      el("div", { class: "sheet" }, [
        el("div", { class: "tools" }, el("label", { class: "toggle" }, [toggle, "Include students with nothing missing or late"])),
        visible.length ? list : el("p", { class: "empty", text: "Nothing missing or late" + inTagText() + " for these students." }),
      ]),
      el("p", { class: "note", text: "Canvas marks online work missing on its own. Paper and no-submission work only counts when it's marked Missing in the gradebook; Blind spots lists where that isn't happening." }),
    ];
  }

  // --- Blind spots ----------------------------------------------------------------

  const FIXES = {
    untracked_type: "To track it, set work that wasn't turned in to Missing in the gradebook, or collect it online.",
    no_due_date: "To track it, add a due date.",
    unpublished_past_due: "Publish it if students need it, or clear the due date if it isn't in use.",
  };

  function renderBlind(v) {
    const s = v.summary;
    const figures = el("div", { class: "figures" }, [
      figure(share(s.tracked_share), "of graded assignments Canvas can track as missing"),
      figure(String(s.by_reason.untracked_type), "paper or no-submission, nothing marked missing", s.by_reason.untracked_type > 0),
      figure(String(s.by_reason.no_due_date), "graded but no due date", s.by_reason.no_due_date > 0),
      figure(String(s.by_reason.unpublished_past_due), "unpublished and past due"),
    ]);
    if (!v.assignments.length) return [figures, emptySheet("No blind spots. Canvas can track every graded assignment" + inTagText() + ".")];
    const sheets = Object.keys(v.reasons).map((reason) => {
      const rows = v.assignments.filter((a) => a.reason === reason);
      if (!rows.length) return null;
      return el("div", { class: "sheet" }, [
        el("h2", { text: v.reasons[reason] }),
        el("p", { class: "fix", text: FIXES[reason] }),
        el("div", { class: "table-wrap" }, el("table", { class: "fixed" }, el("tbody", {}, rows.map((a) => el("tr", {}, [
          el("td", {}, titled(a.name, a.url, a.kind)),
          el("td", { class: "when", text: a.due_at ? date(a.due_at) : "No due date" }),
          el("td", { class: "num zero", text: a.students_without_score ? plural(a.students_without_score, "student") + " without a score" : "" }),
        ]))))),
      ]);
    }).filter(Boolean);
    return [figures, ...sheets];
  }


  // --- Students picker: search sections and differentiation tags ---------------

  let comboItems = [];
  let comboActive = -1;

  function groupLabel(key) {
    const g = state.data && state.data.groups.find((x) => x.key === key);
    return g ? (g.short && g.set ? g.short + " (" + g.set + ")" : g.short || g.label) : "All students";
  }

  function showGroupLabel() {
    groupInput.value = state.group === "all" ? "" : groupLabel(state.group);
    groupInput.placeholder = state.group === "all" ? "All students · type to search" : "Type to search";
    groupClear.hidden = state.group === "all";
  }

  function setGroup(key) {
    state.group = key;
    closeCombo();
    showGroupLabel();
    load(false);
  }

  function closeCombo() {
    groupList.hidden = true;
    groupInput.setAttribute("aria-expanded", "false");
    groupInput.removeAttribute("aria-activedescendant");
    comboActive = -1;
  }

  function openCombo(filter) {
    if (!state.data) return;
    const q = (filter || "").trim().toLowerCase();
    const groups = state.data.groups.filter((g) => !q || g.label.toLowerCase().includes(q));
    const sections = groups.filter((g) => g.type === "section");
    const tags = groups.filter((g) => g.type === "tag");
    comboItems = [];
    const nodes = [];
    const option = (g, label) => {
      const i = comboItems.length;
      comboItems.push(g);
      const li = el("li", { role: "option", id: "group-opt-" + i, class: "combo-opt" + (g.key === state.group ? " current" : ""), "aria-selected": g.key === state.group ? "true" : "false" }, [
        el("span", { class: "opt-name" }, [
          el("span", {}, marked(label || g.short || g.label, q)),
          g.set ? el("span", { class: "opt-set" }, marked(g.set, q)) : null,
        ]),
        el("span", { class: "count", text: String(g.students) }),
      ]);
      li.addEventListener("mousedown", (e) => { e.preventDefault(); setGroup(g.key); });
      return li;
    };
    if (!q) nodes.push(option(state.data.groups[0], "All students"));
    if (sections.length) nodes.push(el("li", { class: "combo-head", role: "presentation", text: "Sections" }), ...sections.map((g) => option(g)));
    if (tags.length) nodes.push(el("li", { class: "combo-head", role: "presentation", text: "Differentiation tags (" + tags.length + ")" }), ...tags.map((g) => option(g)));
    if (!comboItems.length) nodes.push(el("li", { class: "combo-empty", role: "presentation", text: "No sections or tags match “" + filter.trim() + "”." }));
    groupList.replaceChildren(...nodes);
    groupList.hidden = false;
    groupInput.setAttribute("aria-expanded", "true");
    moveActive(q && comboItems.length ? 0 : -1);
  }

  function moveActive(i) {
    const prev = $("group-opt-" + comboActive);
    if (prev) prev.classList.remove("active");
    comboActive = i;
    const cur = $("group-opt-" + i);
    if (cur) {
      cur.classList.add("active");
      cur.scrollIntoView({ block: "nearest" });
      groupInput.setAttribute("aria-activedescendant", cur.id);
    } else {
      groupInput.removeAttribute("aria-activedescendant");
    }
  }

  groupInput.addEventListener("focus", () => { groupInput.select(); openCombo(""); });
  groupInput.addEventListener("input", () => openCombo(groupInput.value));
  groupInput.addEventListener("blur", () => { closeCombo(); showGroupLabel(); });
  groupInput.addEventListener("keydown", (e) => {
    if (groupList.hidden && (e.key === "ArrowDown" || e.key === "ArrowUp")) { openCombo(""); e.preventDefault(); return; }
    if (e.key === "ArrowDown") { moveActive(Math.min(comboActive + 1, comboItems.length - 1)); e.preventDefault(); }
    else if (e.key === "ArrowUp") { moveActive(Math.max(comboActive - 1, 0)); e.preventDefault(); }
    else if (e.key === "Enter") { if (comboItems[comboActive]) setGroup(comboItems[comboActive].key); e.preventDefault(); }
    else if (e.key === "Escape") { closeCombo(); showGroupLabel(); groupInput.blur(); }
  });
  groupClear.addEventListener("click", () => setGroup("all"));

  // --- Shell --------------------------------------------------------------------

  function renderTags() {
    const tags = state.data.tags;
    const periods = state.data.periods || [];
    tagsEl.hidden = tags.length < 2 && periods.length < 2;
    const nodes = [];
    // Grading periods: a select, since it decides which work counts at all.
    if (periods.length > 1) {
      const sel = el("select", { class: "control period", "aria-label": "Grading period" },
        periods.map((p) => el("option", { value: p.key, text: p.label + (p.current ? " (now)" : "") })));
      sel.value = state.period || "all";
      sel.addEventListener("change", () => { state.period = sel.value; load(false); });
      nodes.push(sel, el("span", { class: "chip-gap", "aria-hidden": "true" }));
    }
    nodes.push(el("span", { class: "show-label", text: "Show" }));
    tags.forEach((t, i) => {
      if (t.type === "group" && tags[i - 1] && tags[i - 1].type !== "group") nodes.push(el("span", { class: "chip-gap", "aria-hidden": "true" }));
      const b = el("button", { type: "button", class: "chip", "aria-pressed": state.tag === t.key ? "true" : "false" }, [
        t.type === "kind" ? kindBadge(t.key.slice(5)) : null, t.label, el("span", { class: "count", text: String(t.count) }),
      ]);
      b.addEventListener("click", () => { state.tag = t.key; load(false); });
      nodes.push(b);
    });
    tagsEl.replaceChildren(...nodes);
  }

  function selectTab(name, focus) {
    state.tab = name;
    for (const k of TABS) {
      const on = k === name;
      tabs[k].setAttribute("aria-selected", on ? "true" : "false");
      tabs[k].tabIndex = on ? 0 : -1;
      panels[k].hidden = !on || (!state.data && !OWN_DATA.includes(k));
    }
    // Setup and AI disclosures have their own lists: the filters belong to the other tabs.
    for (const id of ["tags", "group-picker"]) { const n = $(id); if (n) n.classList.toggle("off-tab", OWN_DATA.includes(name)); }
    if (focus) tabs[name].focus();
  }

  // Report card readiness: is this gradebook finished for a grading period?
  // Its own period choice (by default one that just ended, or in progress).
  function renderReadiness(r) {
    if (!r) return [];
    const pick = el("select", { "aria-label": "Grading period", "data-filter": "" }, r.periods.map((p) => {
      const o = el("option", { value: p.key, text: p.label + (p.current ? " (in progress)" : p.ended ? " (ended)" : "") });
      if (p.key === r.period.key) o.selected = true;
      return o;
    }));
    pick.addEventListener("change", () => { state.readinessPeriod = pick.value; load(false); });
    const fixN = r.fix.reduce((n, k) => n + r.counts[k], 0);
    const kind = (k) => !r.items[k].length ? null : el("div", { class: "report-kind" }, [
      el("h4", { text: r.labels[k] + " (" + r.counts[k] + ")" }),
      el("ul", {}, r.items[k].map((it) => el("li", {}, [
        it.url ? el("a", { href: it.url, target: "_blank", rel: "noopener", text: it.assignment }) : it.assignment,
        it.due_at ? el("span", { class: "muted", text: " · due " + date(it.due_at) }) : null,
        it.students.length ? el("span", { class: "muted", text: ": " + it.students.join(", ") + (it.count > it.students.length ? " and " + (it.count - it.students.length) + " more" : "") }) : null,
      ]))),
    ]);
    const look = r.look.some((k) => r.counts[k]);
    return [
      el("div", { class: "report-tools" }, [el("label", { class: "inline" }, ["Grading period ", pick])]),
      el("p", { class: "status " + (r.ready ? "ok" : ""), role: "status", text: r.ready
        ? "Ready for report cards: nothing to fix in " + r.period.label + " (" + r.checked + " assignments that count checked)."
        : fixN + " thing" + (fixN === 1 ? "" : "s") + " to fix before " + r.period.label + " grades are copied to report cards." }),
      ...r.fix.map(kind),
      look ? el("h3", { text: "Worth a look" }) : null,
      ...r.look.map(kind),
      el("p", { class: "muted small", text: "Only work that counts toward the final grade, and only current students. “Past due, no score” means Canvas has no grade at all (not even 0): give a score or excuse it. “Not posted” grades are hidden from students and families until you post them." }),
    ];
  }

  function render() {
    const d = state.data;
    if (!d) return;
    renderTags();
    const v = d.views[d.selected.group][d.selected.tag];
    panels.students.replaceChildren(...renderStudents(d.students).filter(Boolean));
    panels.feedback.replaceChildren(...renderFeedback(v.feedback, d.students.thresholds.low_grade));
    panels.missing.replaceChildren(...renderMissing(v.missing));
    panels.blind.replaceChildren(...renderBlind(v.blind_spots));
    panels.reports.replaceChildren(...renderReadiness(d.readiness));
    selectTab(state.tab, false);
  }

  function showError(message) {
    loadingEl.hidden = true;
    statusEl.hidden = false;
    statusEl.className = "status error";
    statusEl.textContent = message;
    $("updated").textContent = "";
  }

  // Each filter change asks the server for just that view. The server keeps
  // the course from Canvas for two minutes, so this is quick; Refresh
  // (fresh = true) reads Canvas again.
  let loadSeq = 0;
  async function load(fresh) {
    const seq = ++loadSeq;
    const first = !state.data;
    loadingEl.hidden = !first;
    statusEl.hidden = !first;
    statusEl.className = "status";
    statusEl.textContent = "Reading this course from Canvas…";
    $("app").classList.toggle("busy", !first);
    if (fresh) $("updated").textContent = "Refreshing…";
    $("refresh").disabled = true;
    const params = new URLSearchParams({ group: state.group, tag: state.tag });
    if (state.period) params.set("period", state.period);
    if (state.readinessPeriod) params.set("readiness_period", state.readinessPeriod);
    if (fresh) params.set("refresh", "1");
    let resp, body = {};
    try {
      resp = await fetch("/api/courses/" + encodeURIComponent(courseId) + "/insights?" + params, { credentials: "same-origin" });
      try { body = await resp.json(); } catch (e) { /* not JSON */ }
    } catch (e) {
      if (seq !== loadSeq) return;
      $("refresh").disabled = false;
      $("app").classList.remove("busy");
      return showError("Couldn't reach Insights. Check your connection, then choose Refresh.");
    }
    if (seq !== loadSeq) return; // a newer filter change is on its way
    $("refresh").disabled = false;
    $("app").classList.remove("busy");
    if (resp.status === 401 && body.error === "reauth" && body.reauth_url) { window.Insights.reauth(body.reauth_url); return; }
    if (!resp.ok) return showError(body.message || "Insights couldn't load this course (HTTP " + resp.status + "). Choose Refresh to try again.");

    state.data = body;
    state.group = body.selected.group;
    state.tag = body.selected.tag;
    state.period = body.selected.period;
    tz = body.school && body.school.timezone;
    $("course-name").textContent = body.course.name;
    groupPicker.hidden = body.groups.length < 2;
    showGroupLabel();
    loadingEl.hidden = true;
    statusEl.hidden = true;
    $("updated").textContent = "Updated " + new Date(body.generated_at).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit", timeZone: tz });
    render();
  }

  for (const name of TABS) {
    tabs[name].addEventListener("click", () => selectTab(name, false));
    tabs[name].addEventListener("keydown", (e) => {
      if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
      const shown = TABS.filter((t) => !tabs[t].hidden);
      const i = shown.indexOf(name);
      selectTab(shown[(i + (e.key === "ArrowRight" ? 1 : shown.length - 1)) % shown.length], true);
      e.preventDefault();
    });
  }
  $("refresh").addEventListener("click", () => load(true));
  // Inside Canvas the course menu is already there.
  if (window.self !== window.top) $("back").hidden = true;

  selectTab("students", false);
  load(false);
})();
