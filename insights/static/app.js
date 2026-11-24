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
  const TABS = ["students", "feedback", "missing", "blind"];
  const panels = Object.fromEntries(TABS.map((t) => [t, $("panel-" + t)]));
  const tabs = Object.fromEntries(TABS.map((t) => [t, $("tab-" + t)]));

  const state = {
    data: null, group: "all", tag: "all", tab: "students",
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
  // name, like "DTS Managed 1", repeats on every tag and is left to the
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

  function entry(r, q, lowBelow) {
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
        scoreCell(r, lowBelow),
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

  function sortButton(key, label, alignNum) {
    const on = state.sort.key === key;
    const b = el("button", { type: "button", class: "sort" }, [
      label, el("span", { class: "arrow", "aria-hidden": "true", text: on ? (state.sort.dir > 0 ? "▲" : "▼") : "" }),
    ]);
    b.addEventListener("click", () => {
      state.sort = on ? { key, dir: -state.sort.dir } : { key, dir: key === "name" || key === "tags" ? 1 : -1 };
      render();
    });
    return el("span", { class: alignNum ? "col num" : "", "aria-sort": on ? (state.sort.dir > 0 ? "ascending" : "descending") : null }, b);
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
      sortButton("name", "Student"), withTags ? sortButton("tags", "Tags") : null, sortButton("grade", "Canvas grade", true),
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
        el("span", { class: "col num", text: pct(average(tagged)) }),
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
        rows.length ? el("ul", { class: "timeline" }, rows.map((r) => entry(r, q, t.low_grade))) : el("p", { class: "empty", text: empty }),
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

  function renderFeedback(v) {
    const s = v.summary;
    const figures = el("div", { class: "figures" }, [
      figure(String(s.awaiting), "submissions waiting for a grade" + (s.awaiting ? ", across " + plural(s.assignments_awaiting, "assignment") : ""), s.awaiting > 0),
      figure(days(s.oldest_wait_days), "longest current wait"),
      figure(days(s.median_turnaround_days), "typical time from submission to grade"),
      figure(share(s.comment_rate), "of graded work has a comment"),
    ]);
    if (!v.assignments.length) return [figures, emptySheet("Nothing has been submitted or graded" + inTagText() + " yet.")];
    const table = el("table", {}, [
      el("thead", {}, el("tr", {}, [
        el("th", { text: "Assignment" }), el("th", { text: "Due" }),
        el("th", { class: "num", text: "Submitted" }), el("th", { class: "num", text: "Graded" }),
        el("th", { class: "num", text: "Waiting" }), el("th", { class: "num", text: "Longest wait" }),
        el("th", { class: "num", text: "Typical turnaround" }), el("th", { class: "num", text: "With comments" }),
      ])),
      el("tbody", {}, v.assignments.map((a) => el("tr", {}, [
        el("td", {}, titled(a.name, a.url, a.kind)),
        el("td", { class: "when", text: a.due_at ? date(a.due_at) : "No due date" }),
        num(a.submitted), num(a.graded), num(a.awaiting, (n) => n > 0),
        el("td", { class: "num", text: days(a.oldest_wait_days) }),
        el("td", { class: "num", text: days(a.median_turnaround_days) }),
        el("td", { class: "num", text: a.graded ? share(a.with_comments / a.graded) : "–" }),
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
          ? el("ul", { class: "items" }, r.missing_items.map((m) => el("li", {}, [titled(m.name, m.url, m.kind), el("span", { class: "when", text: m.due_at ? "due " + date(m.due_at) : "" })])))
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
    render();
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
    tagsEl.hidden = tags.length < 2;
    const nodes = [el("span", { class: "show-label", text: "Show" })];
    tags.forEach((t, i) => {
      if (t.type === "group" && tags[i - 1] && tags[i - 1].type !== "group") nodes.push(el("span", { class: "chip-gap", "aria-hidden": "true" }));
      const b = el("button", { type: "button", class: "chip", "aria-pressed": state.tag === t.key ? "true" : "false" }, [
        t.type === "kind" ? kindBadge(t.key.slice(5)) : null, t.label, el("span", { class: "count", text: String(t.count) }),
      ]);
      b.addEventListener("click", () => { state.tag = t.key; render(); });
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
      panels[k].hidden = !on || !state.data;
    }
    if (focus) tabs[name].focus();
  }

  function render() {
    const d = state.data;
    if (!d) return;
    if (!d.tags.some((t) => t.key === state.tag)) state.tag = "all";
    renderTags();
    const byTag = d.views[state.group] || d.views.all;
    const v = byTag[state.tag] || byTag.all;
    panels.students.replaceChildren(...renderStudents(d.students).filter(Boolean));
    panels.feedback.replaceChildren(...renderFeedback(v.feedback));
    panels.missing.replaceChildren(...renderMissing(v.missing));
    panels.blind.replaceChildren(...renderBlind(v.blind_spots));
    selectTab(state.tab, false);
  }

  function showError(message) {
    loadingEl.hidden = true;
    statusEl.hidden = false;
    statusEl.className = "status error";
    statusEl.textContent = message;
    $("updated").textContent = "";
  }

  async function load() {
    const first = !state.data;
    loadingEl.hidden = !first;
    statusEl.hidden = !first;
    statusEl.className = "status";
    statusEl.textContent = "Reading this course from Canvas…";
    $("updated").textContent = first ? "" : "Refreshing…";
    $("refresh").disabled = true;
    let resp;
    try {
      resp = await fetch("/api/courses/" + encodeURIComponent(courseId) + "/insights", { credentials: "same-origin" });
    } catch (e) {
      $("refresh").disabled = false;
      return showError("Couldn't reach Insights. Check your connection, then choose Refresh.");
    }
    $("refresh").disabled = false;
    let body = {};
    try { body = await resp.json(); } catch (e) { /* not JSON */ }
    if (resp.status === 401 && body.error === "reauth" && body.reauth_url) { window.location.assign(body.reauth_url); return; }
    if (!resp.ok) return showError(body.message || "Insights couldn't load this course (HTTP " + resp.status + "). Choose Refresh to try again.");

    state.data = body;
    tz = body.school && body.school.timezone;
    $("course-name").textContent = body.course.name;
    if (!body.views[state.group]) state.group = "all";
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
      const i = TABS.indexOf(name);
      selectTab(TABS[(i + (e.key === "ArrowRight" ? 1 : TABS.length - 1)) % TABS.length], true);
      e.preventDefault();
    });
  }
  $("refresh").addEventListener("click", load);
  // Inside Canvas the course menu is already there.
  if (window.self !== window.top) $("back").hidden = true;

  selectTab("students", false);
  load();
})();
