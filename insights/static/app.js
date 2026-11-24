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
    feedback: document.getElementById("panel-feedback"),
    missing: document.getElementById("panel-missing"),
    blind: document.getElementById("panel-blind"),
  };
  const tabs = {
    feedback: document.getElementById("tab-feedback"),
    missing: document.getElementById("tab-missing"),
    blind: document.getElementById("tab-blind"),
  };

  const state = { data: null, group: "all", tab: "feedback", showAll: false };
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
        el("td", {}, link(a.name, a.url)),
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
        ? el("ul", { class: "items" }, r.missing_items.map((m) => el("li", {}, [link(m.name, m.url), " · due " + shortDate(m.due_at)])))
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
              el("td", {}, link(a.name, a.url)),
              el("td", { class: "when", text: shortDate(a.due_at) }),
              el("td", { class: "num", text: a.students_without_score ? plural(a.students_without_score, "student") + " with no score" : "" }),
            ])
          )))),
        ]);
      })
      .filter(Boolean);
    return [stats, ...cards];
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
    const v = d.views[state.group] || d.views.all;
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

  selectTab("feedback", false);
  load();
})();
