// Insights teacher page. Builds the DOM with textContent only: assignment and
// student names come from Canvas and are never treated as HTML.
(function () {
  "use strict";

  const root = document.getElementById("app");
  const courseId = root.dataset.courseId;
  const statusEl = document.getElementById("status");
  const groupPicker = document.getElementById("group-picker");
  const groupSelect = document.getElementById("group");
  const panels = {
    students: document.getElementById("panel-students"),
    feedback: document.getElementById("panel-feedback"),
    missing: document.getElementById("panel-missing"),
    blind: document.getElementById("panel-blind"),
  };
  const tabs = {
    students: document.getElementById("tab-students"),
    feedback: document.getElementById("tab-feedback"),
    missing: document.getElementById("tab-missing"),
    blind: document.getElementById("tab-blind"),
  };

  const tagsEl = document.getElementById("tags");
  const state = {
    data: null, group: "all", tag: "all", tab: "students", showAll: false,
    flag: "", search: "", open: new Set(),
  };
  let tz = undefined;

  // --- helpers -------------------------------------------------------------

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

  function link(text, href) {
    const safe = typeof href === "string" && /^https?:\/\//i.test(href);
    return safe ? el("a", { href, target: "_blank", rel: "noopener" }, text) : document.createTextNode(text);
  }

  function shortDate(iso) {
    if (!iso) return "No due date";
    return new Date(iso).toLocaleDateString(undefined, { month: "short", day: "numeric", timeZone: tz });
  }

  function days(n) {
    if (n === null || n === undefined) return "–";
    if (n < 1 / 24) return "< 1 hr";
    if (n < 1) return Math.round(n * 24) + " hr";
    return n.toFixed(1) + " days";
  }

  function pct(x) {
    return x === null || x === undefined ? "–" : Math.round(x * 100) + "%";
  }

  function stat(value, label, flag) {
    return el("div", { class: "stat" + (flag ? " flag" : "") }, [
      el("div", { class: "value", text: value }),
      el("div", { class: "label", text: label }),
    ]);
  }

  function num(n, hotIf) {
    return el("td", { class: "num" + (n === 0 ? " zero" : hotIf && hotIf(n) ? " hot" : ""), text: String(n) });
  }

  function plural(n, one, many) {
    return n + " " + (n === 1 ? one : many || one + "s");
  }

  const KIND_NAMES = { S: "Summative", F: "Formative" };
  function kindBadge(kind) {
    return kind ? el("span", { class: "kind kind-" + kind, title: KIND_NAMES[kind], text: kind }) : null;
  }

  function titled(name, url, kind) {
    return el("span", { class: "titled" }, [kindBadge(kind), link(name, url)]);
  }

  function longDate(iso) {
    return iso ? new Date(iso).toLocaleDateString(undefined, { month: "short", day: "numeric", timeZone: tz }) : "";
  }

  function pctText(p) {
    return p === null || p === undefined ? "–" : Math.round(p) + "%";
  }

  function scoreText(r) {
    if (r.excused) return "Excused";
    if (r.score === null || r.score === undefined) return r.missing ? "No score" : "Not graded";
    const pts = Number.isInteger(r.score) ? r.score : r.score.toFixed(1);
    return r.points ? pts + "/" + r.points + " · " + pctText(r.pct) : String(pts);
  }

  function averageOf(rows) {
    let earned = 0, possible = 0;
    for (const r of rows) if (r.pct !== null && r.pct !== undefined) { earned += r.score; possible += r.points; }
    return possible ? (100 * earned) / possible : null;
  }

  function inTag(row) {
    return state.tag === "all" || (row.tags || []).includes(state.tag);
  }

  function inGroup(student) {
    return state.group === "all" || student.section_ids.includes(state.group);
  }

  // --- views ---------------------------------------------------------------

  function renderFeedback(v) {
    const s = v.summary;
    const stats = el("div", { class: "stats" }, [
      stat(String(s.awaiting), "submissions waiting to be graded, in " + plural(s.assignments_awaiting, "assignment"), s.awaiting > 0),
      stat(days(s.oldest_wait_days), "longest current wait"),
      stat(days(s.median_turnaround_days), "typical time from submission to grade"),
      stat(pct(s.comment_rate), "of graded work has a comment from you"),
    ]);

    if (!v.assignments.length) {
      return [stats, el("div", { class: "card" }, el("p", { class: "empty", text: "Nothing has been submitted or graded yet." }))];
    }

    const rows = v.assignments.map((a) =>
      el("tr", {}, [
        el("td", {}, titled(a.name, a.url, a.kind)),
        el("td", { class: "when", text: shortDate(a.due_at) }),
        num(a.submitted),
        num(a.graded),
        num(a.awaiting, (n) => n > 0),
        el("td", { class: "num", text: days(a.oldest_wait_days) }),
        el("td", { class: "num", text: days(a.median_turnaround_days) }),
        el("td", { class: "num", text: a.graded ? pct(a.with_comments / a.graded) : "–" }),
      ])
    );
    const table = el("table", {}, [
      el("thead", {}, el("tr", {}, [
        el("th", { text: "Assignment" }), el("th", { text: "Due" }),
        el("th", { class: "num", text: "Submitted" }), el("th", { class: "num", text: "Graded" }),
        el("th", { class: "num", text: "Waiting" }), el("th", { class: "num", text: "Longest wait" }),
        el("th", { class: "num", text: "Typical turnaround" }), el("th", { class: "num", text: "Commented" }),
      ])),
      el("tbody", {}, rows),
    ]);
    return [
      stats,
      el("div", { class: "card" }, el("div", { class: "table-wrap" }, table)),
      el("p", {
        class: "note",
        text: "Turnaround uses the time Canvas last recorded a grade, so regrading later makes it longer. " +
          "Paper work graded without an online submission counts as graded but has no turnaround.",
      }),
    ];
  }

  function renderMissing(v) {
    const s = v.summary;
    const stats = el("div", { class: "stats" }, [
      stat(String(s.flagged), "students with " + s.threshold + " or more missing in the last " + s.window_days + " days", s.flagged > 0),
      stat(String(s.with_missing), "of " + plural(s.students, "student") + " have missing work"),
      stat(String(s.missing_total), "missing assignments in total"),
      stat(String(s.late_total), "late submissions"),
    ]);

    const visible = v.students.filter((r) => state.showAll || r.missing > 0 || r.late > 0);
    const toggle = el("input", { type: "checkbox", id: "show-all" });
    toggle.checked = state.showAll;
    toggle.addEventListener("change", () => { state.showAll = toggle.checked; render(); });

    const list = el("ul", { class: "students" });
    if (visible.length) {
      list.append(el("li", { "aria-hidden": "true" }, el("div", { class: "student-row head" }, [
        el("span", { text: "Student" }),
        el("span", { class: "col num", text: "Missing, last " + s.window_days + " days" }),
        el("span", { class: "col num", text: "Missing, all" }),
        el("span", { class: "col num", text: "Late" }),
        el("span", { text: "" }),
      ])));
    }
    for (const r of visible) {
      const summary = el("summary", { class: "student-row" }, [
        el("span", {}, [el("span", { class: "name", text: r.name }), r.sections.length ? el("span", { class: "sec", text: r.sections.join(", ") }) : null]),
        el("span", { class: "col num" + (r.flagged ? " hot" : r.recent_missing ? "" : " zero"), text: String(r.recent_missing) }),
        el("span", { class: "col num" + (r.missing ? "" : " zero"), text: String(r.missing) }),
        el("span", { class: "col num" + (r.late ? "" : " zero"), text: String(r.late) }),
        el("span", { class: "flag-cell" }, [
          el("span", { class: "compact", text: r.missing + " missing" + (r.late ? " · " + r.late + " late" : "") }),
          r.flagged ? el("span", { class: "badge", text: "Flagged" }) : null,
        ]),
      ]);
      const items = r.missing_items.length
        ? el("ul", { class: "items" }, r.missing_items.map((m) => el("li", {}, [titled(m.name, m.url, m.kind), " · due " + shortDate(m.due_at)])))
        : el("p", { class: "items", text: "No missing work." });
      list.append(el("li", {}, el("details", {}, [summary, items])));
    }

    const card = el("div", { class: "card" }, [
      el("div", { class: "toolbar" }, [
        el("span", { text: visible.length ? "Select a student to see what's missing." : "" }),
        el("label", { for: "show-all" }, [toggle, "Show students with nothing missing"]),
      ]),
      visible.length ? list : el("p", { class: "empty", text: "No missing or late work in Canvas for these students." }),
    ]);
    return [
      stats,
      card,
      el("p", {
        class: "note",
        text: "Canvas marks online work missing automatically. Paper and no-submission work only counts if it's marked " +
          "missing by hand in the gradebook; the Blind spots tab lists where that isn't happening.",
      }),
    ];
  }

  const FIXES = {
    untracked_type: "To make it count: in the gradebook, set the status of work not turned in to Missing, or collect it online.",
    no_due_date: "To make it count: add a due date.",
    unpublished_past_due: "Publish it if students need it, or remove the due date if it isn't in use.",
  };

  function renderBlind(v) {
    const s = v.summary;
    const stats = el("div", { class: "stats" }, [
      stat(pct(s.tracked_share), "of graded assignments Canvas can track as missing"),
      stat(String(s.by_reason.untracked_type), "paper or no-submission, none marked missing", s.by_reason.untracked_type > 0),
      stat(String(s.by_reason.no_due_date), "graded with no due date", s.by_reason.no_due_date > 0),
      stat(String(s.by_reason.unpublished_past_due), "unpublished past their due date"),
    ]);
    if (!v.assignments.length) {
      return [stats, el("div", { class: "card" }, el("p", { class: "empty", text: "No blind spots: Canvas can track every graded assignment in this course." }))];
    }
    const cards = Object.keys(v.reasons)
      .map((reason) => {
        const rows = v.assignments.filter((a) => a.reason === reason);
        if (!rows.length) return null;
        return el("div", { class: "card" }, [
          el("h2", { text: v.reasons[reason] }),
          el("p", { class: "fix", text: FIXES[reason] }),
          el("div", { class: "table-wrap" }, el("table", { class: "fixed" }, el("tbody", {}, rows.map((a) =>
            el("tr", {}, [
              el("td", {}, titled(a.name, a.url, a.kind)),
              el("td", { class: "when", text: shortDate(a.due_at) }),
              el("td", { class: "num", text: a.students_without_score ? plural(a.students_without_score, "student") + " with no score" : "" }),
            ])
          )))),
        ]);
      })
      .filter(Boolean);
    return [stats, ...cards];
  }


  // --- Students: support flags and all feedback in one place ---------------

  function feedbackItem(r) {
    const pills = [];
    if (r.late) pills.push(el("span", { class: "pill late", text: "Late" }));
    if (r.missing) pills.push(el("span", { class: "pill missing", text: "Missing" }));
    const notes = [];
    for (const c of r.comments) {
      notes.push(el("blockquote", { class: "comment" + (c.by_student ? " from-student" : "") }, [
        el("p", { text: c.text }),
        el("cite", { text: (c.by_student ? "Student" : c.author || "Teacher") + (c.at ? " · " + longDate(c.at) : "") }),
      ]));
    }
    const marks = r.rubric.filter((m) => m.comments || m.points !== null);
    if (marks.length) {
      notes.push(el("ul", { class: "rubric" }, marks.map((m) => el("li", {}, [
        el("span", { class: "crit", text: m.criterion }),
        m.points !== null && m.points !== undefined ? el("span", { class: "pts", text: m.points + " pts" }) : null,
        m.comments ? el("span", { class: "rc", text: m.comments }) : null,
      ]))));
    }
    return el("li", { class: "fb" }, [
      el("div", { class: "fb-top" }, [
        el("div", {}, [titled(r.name, r.url, r.kind), el("span", { class: "fb-due", text: r.due_at ? "due " + longDate(r.due_at) : "" })]),
        el("div", { class: "fb-score" }, [...pills, el("span", { text: scoreText(r) })]),
      ]),
      ...notes,
    ]);
  }

  function matches(text, q) {
    return String(text || "").toLowerCase().includes(q);
  }

  function rowMatches(r, q) {
    return matches(r.name, q) || r.comments.some((c) => matches(c.text, q)) || r.rubric.some((m) => matches(m.comments, q));
  }

  function feedbackAsText(st, rows) {
    const lines = [st.name];
    for (const r of rows) {
      lines.push("", r.name + " (" + scoreText(r) + ")");
      for (const c of r.comments) if (!c.by_student) lines.push("- " + c.text);
      for (const m of r.rubric) if (m.comments) lines.push("- " + m.criterion + ": " + m.comments);
    }
    return lines.join("\n");
  }

  function renderStudents(sv) {
    const q = state.search.trim().toLowerCase();
    const tagLabel = (state.data.tags.find((t) => t.key === state.tag) || {}).label || "All work";
    const inScope = sv.students.filter(inGroup);
    const flaggedN = inScope.filter((s) => s.flags.length).length;

    // Flag filter chips
    const counts = {};
    for (const s of inScope) for (const f of s.flags) counts[f.key] = (counts[f.key] || 0) + 1;
    const filterChip = (key, label, n) => {
      const b = el("button", { type: "button", class: "chip small", "aria-pressed": state.flag === key ? "true" : "false" }, [label, el("span", { class: "count", text: String(n) })]);
      b.addEventListener("click", () => { state.flag = state.flag === key && key ? "" : key; render(); });
      return b;
    };
    const filters = el("div", { class: "chips flags", role: "group", "aria-label": "Filter students" }, [
      filterChip("", "All students", inScope.length),
      filterChip("flagged", "Any flag", flaggedN),
      ...Object.keys(sv.flag_labels).filter((k) => counts[k]).map((k) => filterChip(k, sv.flag_labels[k], counts[k])),
    ]);

    const search = el("input", { type: "search", id: "fb-search", placeholder: "Search names, assignments and comments", "aria-label": "Search feedback" });
    search.value = state.search;
    search.addEventListener("input", () => {
      state.search = search.value;
      const pos = search.selectionStart;
      render();
      const again = document.getElementById("fb-search");
      if (again) { again.focus(); again.setSelectionRange(pos, pos); }
    });

    let list = inScope.filter((s) =>
      !state.flag ? true : state.flag === "flagged" ? s.flags.length > 0 : s.flags.some((f) => f.key === state.flag));
    if (q) list = list.filter((s) => matches(s.name, q) || s.feedback.some((r) => inTag(r) && rowMatches(r, q)));

    const ul = el("ul", { class: "students roster" });
    ul.append(el("li", { "aria-hidden": "true" }, el("div", { class: "roster-row head" }, [
      el("span", { text: "Student" }),
      el("span", { class: "col num", text: "Grade" }),
      el("span", { class: "col num", text: state.tag === "all" ? "Average" : tagLabel + " avg" }),
      el("span", { class: "col num", text: "Comments" }),
      el("span", { text: "Flags" }),
    ])));
    for (const st of list) {
      const rows = st.feedback.filter(inTag).filter((r) => !q || matches(st.name, q) || rowMatches(r, q));
      const avg = averageOf(st.feedback.filter(inTag));
      const summary = el("summary", { class: "roster-row" }, [
        el("span", {}, [el("span", { class: "name", text: st.name }), st.sections.length ? el("span", { class: "sec", text: st.sections.join(", ") }) : null]),
        el("span", { class: "col num" + (st.current_score !== null && st.current_score < sv.thresholds.low_grade ? " hot" : ""), text: pctText(st.current_score) }),
        el("span", { class: "col num", text: pctText(avg) }),
        el("span", { class: "col num" + (st.comment_count ? "" : " zero"), text: String(st.comment_count) }),
        el("span", { class: "flag-list" }, st.flags.length ? st.flags.map((f) => el("span", { class: "badge", title: f.detail, text: f.label })) : [el("span", { class: "none", text: "—" })]),
      ]);
      const copy = el("button", { type: "button", class: "ghost small", text: "Copy feedback" });
      copy.addEventListener("click", async () => {
        try { await navigator.clipboard.writeText(feedbackAsText(st, rows)); copy.textContent = "Copied"; }
        catch (e) { copy.textContent = "Copy blocked by the browser"; }
      });
      const body = el("div", { class: "detail" }, [
        st.flags.length ? el("ul", { class: "flag-details" }, st.flags.map((f) => el("li", {}, [el("strong", { text: f.label + ": " }), f.detail]))) : null,
        el("div", { class: "detail-bar" }, [
          el("span", { class: "muted", text: ["Summative " + pctText(st.averages.S), "Formative " + pctText(st.averages.F)].join(" · ") }),
          rows.length ? copy : null,
        ]),
        rows.length
          ? el("ul", { class: "fb-list" }, rows.map(feedbackItem))
          : el("p", { class: "muted", text: q ? "No feedback matches your search." : "No graded or commented work" + (state.tag === "all" ? "" : " tagged " + tagLabel) + " yet." }),
      ]);
      const det = el("details", {}, [summary, body]);
      // While searching, open every student with a match so the matches show.
      det.open = state.open.has(st.student_id) || (!!q && rows.length > 0);
      det.addEventListener("toggle", () => { det.open ? state.open.add(st.student_id) : state.open.delete(st.student_id); });
      ul.append(el("li", {}, det));
    }

    const t = sv.thresholds;
    return [
      el("div", { class: "stats" }, [
        stat(String(flaggedN), "of " + plural(inScope.length, "student") + " have a support flag", flaggedN > 0),
        stat(String(counts.missing || 0), t.missing + "+ missing in " + t.window_days + " days", (counts.missing || 0) > 0),
        stat(String(counts.low_grade || 0), "current grade below " + t.low_grade + "%", (counts.low_grade || 0) > 0),
        stat(String(counts.declining || 0), "scores dropping " + t.decline_points + "+ points lately", (counts.declining || 0) > 0),
      ]),
      el("div", { class: "card" }, [
        el("div", { class: "toolbar stack" }, [search, filters]),
        list.length ? ul : el("p", { class: "empty", text: "No students match." }),
      ]),
      el("p", {
        class: "note",
        text: "Flags: " + t.missing + "+ missing assignments or " + t.late + "+ late in the last " + t.window_days +
          " days; current grade or summative average below " + t.low_grade + "% / " + t.low_summative +
          "%; last " + t.decline_window + " scores averaging " + t.decline_points +
          "+ points below the " + t.decline_window + " before; nothing turned in for " + t.window_days +
          " days while online work was due. Averages are points earned over points possible. Comments include rubric comments.",
      }),
    ];
  }

  function renderTags() {
    const tags = state.data.tags;
    tagsEl.hidden = tags.length < 2;
    tagsEl.replaceChildren(...tags.map((t, i) => {
      const b = el("button", { type: "button", class: "chip" + (t.type === "group" ? " group" : ""), "aria-pressed": state.tag === t.key ? "true" : "false" }, [
        t.type === "kind" ? kindBadge(t.key.slice(5)) : null,
        t.label,
        el("span", { class: "count", text: String(t.count) }),
      ]);
      b.addEventListener("click", () => { state.tag = t.key; render(); });
      const prev = tags[i - 1];
      return prev && prev.type !== "group" && t.type === "group" ? [el("span", { class: "chip-sep", "aria-hidden": "true" }), b] : b;
    }).flat());
  }

  // --- page ----------------------------------------------------------------

  function selectTab(name, focus) {
    state.tab = name;
    for (const [k, t] of Object.entries(tabs)) {
      const on = k === name;
      t.setAttribute("aria-selected", on ? "true" : "false");
      t.tabIndex = on ? 0 : -1;
      panels[k].hidden = !on;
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
    panels.students.replaceChildren(...renderStudents(d.students));
    panels.feedback.replaceChildren(...renderFeedback(v.feedback));
    panels.missing.replaceChildren(...renderMissing(v.missing));
    panels.blind.replaceChildren(...renderBlind(v.blind_spots));
    document.getElementById("generated").textContent =
      "Updated " + new Date(d.generated_at).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit", timeZone: tz }) + ".";
  }

  async function load() {
    statusEl.hidden = false;
    statusEl.className = "status";
    statusEl.textContent = "Loading this course from Canvas…";
    let resp;
    try {
      resp = await fetch("/api/courses/" + encodeURIComponent(courseId) + "/insights", { credentials: "same-origin" });
    } catch (e) {
      return showError("Couldn't reach Insights. Check your connection and try again.");
    }
    let body = {};
    try { body = await resp.json(); } catch (e) { /* not JSON */ }
    if (resp.status === 401 && body.error === "reauth" && body.reauth_url) {
      window.location.assign(body.reauth_url);
      return;
    }
    if (!resp.ok) return showError(body.message || "Something went wrong (HTTP " + resp.status + ").");

    state.data = body;
    tz = body.school && body.school.timezone;
    document.getElementById("course-name").textContent = body.course.name;
    groupSelect.replaceChildren(...body.groups.map((g) => el("option", { value: g.key, text: g.label + " (" + g.students + ")" })));
    if (!body.views[state.group]) state.group = "all";
    groupSelect.value = state.group;
    groupPicker.hidden = body.groups.length < 2;
    statusEl.hidden = true;
    render();
  }

  function showError(message) {
    statusEl.hidden = false;
    statusEl.className = "status error";
    statusEl.textContent = message;
  }

  for (const [name, t] of Object.entries(tabs)) {
    t.addEventListener("click", () => selectTab(name, false));
    t.addEventListener("keydown", (e) => {
      const order = Object.keys(tabs);
      const i = order.indexOf(name);
      if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
        const next = order[(i + (e.key === "ArrowRight" ? 1 : order.length - 1)) % order.length];
        selectTab(next, true);
        e.preventDefault();
      }
    });
  }
  groupSelect.addEventListener("change", () => { state.group = groupSelect.value; render(); });
  document.getElementById("refresh").addEventListener("click", load);

  // Inside Canvas the course menu is already there.
  if (window.self !== window.top) document.getElementById("back").hidden = true;

  selectTab("students", false);
  load();
})();
