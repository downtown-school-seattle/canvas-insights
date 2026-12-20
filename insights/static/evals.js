// Course evaluations: students answer, teachers open their courses and read
// shared results, reviewers see everything first. textContent only.
(function () {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const view = $("view");
  const nav = $("views");
  const csrf = (document.querySelector('meta[name="csrf-token"]') || {}).content || "";
  const SCHOOL = $("kicker").textContent;
  let base = null;  // /api/evals
  let poll = null;
  let routeSeq = 0;

  // --- Helpers ---------------------------------------------------------------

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
  function tz() { return (base && base.timezone) || undefined; }
  function time(iso) { return iso ? new Date(iso).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit", timeZone: tz() }) : ""; }
  function day(iso) { return iso ? new Date(iso).toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric", timeZone: tz() }) : ""; }
  function when(iso) {
    if (!iso) return "";
    const d = new Date(iso), now = new Date();
    return d.toDateString() === now.toDateString() ? time(iso) : day(iso) + ", " + time(iso);
  }
  function mean(n) { return n === null || n === undefined ? "–" : n.toFixed(1); }

  async function api(path, body, more) {
    const opts = { credentials: "same-origin", headers: {}, insightsQuiet: !!(more && more.quiet) };
    if (body !== undefined) {
      opts.method = "POST";
      opts.headers["Content-Type"] = "application/json";
      opts.headers["X-CSRF-Token"] = csrf;
      opts.body = JSON.stringify(body);
    }
    let resp, out = {};
    try { resp = await fetch(path, opts); } catch (e) { throw new Error("Couldn't reach Insights. Check your connection and try again."); }
    try { out = await resp.json(); } catch (e) { /* not JSON */ }
    if (resp.status === 401 && out.reauth_url) { window.Insights.reauth(out.reauth_url); throw new Error("Signing you in to Canvas…"); }
    if (!resp.ok) throw new Error(out.message || "Something went wrong (HTTP " + resp.status + ").");
    if (opts.method === "POST" && window.Insights) window.Insights.clearCache();
    return out;
  }

  function setHead(title, kicker, actions) {
    $("title").textContent = title;
    $("kicker").textContent = kicker || SCHOOL;
    $("actions").replaceChildren(...(actions || []));
  }

  // --- The scale, drawn as a diverging bar ----------------------------------------
  // Disagree to the left of the middle, agree to the right; neutral sits
  // across the middle. Colours run from red to the app's ink blue.

  function tone(i, n) {
    const mid = (n - 1) / 2;
    if (i === mid) return "neutral";
    return (i < mid ? "neg" : "pos") + Math.min(2, Math.ceil(Math.abs(i - mid)));
  }

  function bar(counts, scale, label) {
    const n = counts.reduce((a, b) => a + b, 0);
    const box = el("span", { class: "dbar", role: "img", "aria-label": label + ": " + scale.map((s, i) => s + " " + counts[i]).join(", ") });
    if (!n) { box.append(el("span", { class: "dbar-empty", text: "No answers" })); return box; }
    const mid = (scale.length - 1) / 2;
    // Width of the left half: everything below the middle plus half of neutral.
    let left = 0;
    counts.forEach((c, i) => { if (i < mid) left += c; else if (i === mid) left += c / 2; });
    const track = el("span", { class: "dbar-track" });
    // Each half of the bar is half the width, so neither side is cut off.
    track.style.setProperty("left", (50 - left / n * 50) + "%");
    counts.forEach((c, i) => {
      if (!c) return;
      const seg = el("span", { class: "seg " + tone(i, scale.length), title: scale[i] + ": " + c });
      seg.style.setProperty("width", (c / n * 50) + "%");
      track.append(seg);
    });
    box.append(el("span", { class: "dbar-mid", "aria-hidden": "true" }), track);
    return box;
  }

  function scaleKey(scale) {
    return el("ul", { class: "scale-key", "aria-hidden": "true" }, scale.map((s, i) => el("li", {}, [el("span", { class: "sw " + tone(i, scale.length) }), s])));
  }

  // --- Results (a teacher's, or a reviewer's view of them) ------------------------------

  function resultsView(r, opts) {
    const reviewer = !!opts.reviewer;
    const parts = [];
    if (r.note && !reviewer) parts.push(el("section", { class: "note-from" }, [el("h2", { text: "A note from your reviewer" }), el("p", { text: r.note })]));
    // Overview: one line per section.
    parts.push(el("section", { class: "sheet pad overview" }, [
      el("div", { class: "sheet-h-row" }, [el("h2", { class: "sheet-h", text: "At a glance" }), scaleKey(r.scale)]),
      el("p", { class: "muted", text: plural(r.n, "response") + (r.enrolled ? " from " + plural(r.enrolled, "student") : "") + ". Averages are out of " + r.scale.length + "." }),
      el("ol", { class: "glance" }, r.sections.map((s) => {
        const counts = r.scale.map((_, i) => s.questions.reduce((a, q) => a + q.counts[i], 0));
        return el("li", {}, [el("a", { href: "#sec-" + s.key, class: "glance-name", text: s.title, on: { click: (e) => { e.preventDefault(); const t = document.getElementById("sec-" + s.key); if (t) t.scrollIntoView({ behavior: "smooth" }); } } }),
          bar(counts, r.scale, s.title), el("span", { class: "glance-mean", text: mean(s.mean) })]);
      })),
    ]));
    if (r.history && r.history.length) parts.push(historyBlock(r, reviewer));
    for (const s of r.sections) {
      parts.push(el("section", { class: "sheet pad sec", id: "sec-" + s.key }, [
        el("div", { class: "sheet-h-row" }, [el("h2", { class: "sheet-h", text: s.title }), el("span", { class: "sec-mean", text: "Average " + mean(s.mean) })]),
        el("ul", { class: "qs" }, s.questions.map((q) => el("li", {}, [
          el("span", { class: "q-text", text: q.text }), bar(q.counts, r.scale, q.text),
          el("span", { class: "q-mean", text: mean(q.mean) }),
        ]))),
        s.comment_key ? commentsBlock(s.comment_label, s.comments, s.comment_key, opts) : null,
      ]));
    }
    if (r.open && r.open.length) {
      parts.push(el("section", { class: "sheet pad sec" }, [el("h2", { class: "sheet-h", text: "In their words" }),
        ...r.open.map((o) => commentsBlock(o.label, o.comments, o.key, opts))]));
    }
    return parts;
  }

  function commentsBlock(label, comments, key, opts) {
    const box = el("div", { class: "comments-block" }, [el("h3", { text: label })]);
    if (!comments.length) { box.append(el("p", { class: "muted", text: "No comments." })); return box; }
    box.append(el("ul", { class: "quotes" }, comments.map((c) => {
      const li = el("li", { class: c.hidden ? "hidden-c" : "" }, [el("p", { text: c.text })]);
      if (opts.reviewer) {
        const btn = el("button", { type: "button", class: "control quiet", text: c.hidden ? "Show to the teacher" : "Hide from the teacher" });
        btn.addEventListener("click", async () => {
          btn.disabled = true;
          try {
            if (opts.history) await api("/api/evals/review/history/" + opts.history + "/hide", { id: c.id, hidden: !c.hidden });
            else await api("/api/evals/review/windows/" + opts.window + "/hide", { response: c.response, key, hidden: !c.hidden });
            const y = window.scrollY; await route(); window.scrollTo(0, y);
          }
          catch (e) { btn.disabled = false; btn.textContent = e.message; }
        });
        li.append(el("p", { class: "q-meta" }, [c.response ? el("a", { href: "#resp-" + c.response, text: "Response " + c.response.slice(1, 5) }) : null, c.hidden ? el("span", { class: "pill gap", text: "Hidden from the teacher" }) : null, btn]));
      }
      return li;
    })));
    return box;
  }

  function historyBlock(r, reviewer) {
    const secs = r.sections.map((s) => s);
    const rows = r.history;
    return el("section", { class: "sheet pad history-t" }, [
      el("h2", { class: "sheet-h", text: reviewer ? "Compared with this teacher's earlier terms" : "Compared with your earlier terms" }),
      el("p", { class: "muted", text: "Averages out of " + r.scale.length + " for each term, in every course" + (reviewer ? " they" : " you") + " taught." }),
      el("div", { class: "table-wrap" }, el("table", { class: "hist" }, [
        el("thead", {}, el("tr", {}, [el("th", { scope: "col", text: "Term" }), el("th", { scope: "col", text: "Course" }), el("th", { scope: "col", class: "num", text: "Responses" }),
          ...secs.map((s) => el("th", { scope: "col", class: "num", text: s.title }))])),
        el("tbody", {}, [
          ...rows.map((h) => el("tr", {}, [el("td", { text: h.school_year + " " + h.semester }), el("td", { text: h.course }), el("td", { class: "num", text: h.n }),
            ...secs.map((s) => el("td", { class: "num", text: mean(h.sections[s.key]) }))])),
          el("tr", { class: "this" }, [el("td", { text: "This term" }), el("td", { text: r.course || "" }), el("td", { class: "num", text: r.n }),
            ...secs.map((s) => el("td", { class: "num", text: mean(s.mean) }))]),
        ]),
      ])),
    ]);
  }

  // --- Students ------------------------------------------------------------------------

  // A make-up period ends at midnight; say the last day.
  function lastDay(iso) {
    return new Date(Date.parse(iso) - 60000).toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" });
  }

  function drawStudentHome(container) {
    const inClass = base.to_answer.filter((w) => !w.makeup), makeup = base.to_answer.filter((w) => w.makeup);
    if (makeup.length) {
      container.append(el("section", { class: "sheet pad" }, [
        el("h2", { class: "sheet-h", text: "Missed in class: finish these" }),
        el("p", { class: "muted", text: "These closed before you answered. You can still answer each one once, by the end of " + lastDay(makeup[0].closes_at) + "." }),
        el("ul", { class: "evals-open" }, makeup.map((w) => el("li", {}, [
          el("div", {}, [el("strong", { text: w.course }), el("span", { class: "muted", text: " " + w.teacher })]),
          el("span", { class: "muted", text: "By " + lastDay(w.closes_at) }),
          el("a", { class: "control primary", href: "#answer/" + w.window, text: "Evaluate" }),
        ]))),
      ]));
    }
    if (inClass.length) {
      container.append(el("section", { class: "sheet pad" }, [
        el("h2", { class: "sheet-h", text: "Open for you now" }),
        el("ul", { class: "evals-open" }, inClass.map((w) => el("li", {}, [
          el("div", {}, [el("strong", { text: w.course }), el("span", { class: "muted", text: " " + w.teacher })]),
          el("span", { class: "muted", text: "Open until " + when(w.closes_at) }),
          el("a", { class: "control primary", href: "#answer/" + w.window, text: "Evaluate" }),
        ]))),
      ]));
    }
    if (base.answered.length) {
      container.append(el("section", { class: "sheet pad" }, [el("h2", { class: "sheet-h", text: "Done" }),
        el("ul", { class: "plain" }, base.answered.map((w) => el("li", { text: "✓ " + w.course + ", " + w.teacher })))]));
    }
    if (!base.to_answer.length && !base.answered.length && !base.teaching.length && !base.me.reviewer) {
      container.append(status("", "No course evaluations are open for you right now. Your teacher will tell you when to open one."));
    }
  }

  async function drawAnswer(wid, mine) {
    setHead("Course evaluation", SCHOOL);
    view.replaceChildren(status("", "Loading…"));
    let f;
    try { f = await api("/api/evals/windows/" + encodeURIComponent(wid) + "/form"); }
    catch (e) { if (mine === routeSeq) view.replaceChildren(el("p", { class: "back" }, el("a", { href: "#", text: "Back" })), status("error", e.message)); return; }
    if (mine !== routeSeq) return;
    setHead(f.course, "Course evaluation, " + f.teacher);
    const form = f.form, scale = form.scale, floor = form.comment_required_at_or_below || 0;
    const answers = {}, comments = {};
    const err = el("p", { class: "status error", role: "alert", hidden: true });
    const sections = form.sections.map((s, si) => {
      const note = el("p", { class: "hint need", hidden: true, text: "You disagreed with something here, so please say a little about why." });
      const box = el("textarea", { rows: "3", maxlength: "4000", id: "c-" + s.key, on: { input: (e) => { comments[s.comment_key] = e.target.value; } } });
      const check = () => {
        const low = s.questions.some((q) => answers[q.key] && scale.indexOf(answers[q.key]) + 1 <= floor);
        note.hidden = !low;
        box.required = low;
      };
      return el("fieldset", { class: "sheet pad esec", id: "s-" + s.key }, [
        el("legend", { class: "sheet-h" }, [el("span", { class: "step", text: (si + 1) + " of " + form.sections.length }), s.title]),
        el("div", { class: "likert" }, [
          el("div", { class: "likert-head", "aria-hidden": "true" }, [el("span"), ...scale.map((x) => el("span", { text: x }))]),
          ...s.questions.map((q) => el("div", { class: "likert-row", role: "radiogroup", "aria-label": q.text }, [
            el("span", { class: "likert-q", text: q.text }),
            ...scale.map((x, i) => {
              const id = q.key + "-" + i;
              return el("label", { class: "likert-opt", for: id }, [
                el("input", { type: "radio", name: q.key, id, value: x, on: { change: () => { answers[q.key] = x; check(); } } }),
                el("span", { class: "likert-l", text: x }),
              ]);
            }),
          ])),
        ]),
        s.comment_key ? el("div", { class: "field" }, [el("label", { for: "c-" + s.key, text: s.comment_label }), note, box]) : null,
      ]);
    });
    const opens = (form.open || []).map((o) => el("div", { class: "field" }, [
      el("label", { for: "o-" + o.key, text: o.label + (o.required ? "" : " (optional)") }),
      el("textarea", { rows: "4", maxlength: "4000", id: "o-" + o.key, on: { input: (e) => { comments[o.key] = e.target.value; } } }),
    ]));
    const submit = el("button", { type: "button", class: "control primary big", text: "Send my evaluation" });
    submit.addEventListener("click", async () => {
      // Point at the first thing left to do.
      for (const s of form.sections) {
        const miss = s.questions.find((q) => !answers[q.key]);
        if (miss) { err.textContent = "Answer every statement in " + s.title + "."; err.hidden = false; $("s-" + s.key).scrollIntoView({ behavior: "smooth" }); return; }
        const low = s.questions.some((q) => scale.indexOf(answers[q.key]) + 1 <= floor);
        if (s.comment_key && low && !(comments[s.comment_key] || "").trim()) { err.textContent = s.title + ": you disagreed with something here, so say a little about why."; err.hidden = false; $("c-" + s.key).focus(); return; }
      }
      for (const o of form.open || []) if (o.required && !(comments[o.key] || "").trim()) { err.textContent = "Answer “" + o.label.slice(0, 80) + "”."; err.hidden = false; $("o-" + o.key).focus(); return; }
      submit.disabled = true; submit.textContent = "Sending…";
      try {
        await api("/api/evals/windows/" + encodeURIComponent(wid) + "/responses", { answers, comments });
        base = await api("/api/evals");
        view.replaceChildren(el("section", { class: "sheet pad thanks" }, [
          el("h2", { text: "Thank you" }),
          el("p", { text: "Your evaluation of " + f.course + " is in. Your teacher won't see your name." }),
          base.to_answer.length ? el("p", {}, el("a", { class: "control primary", href: "#", text: plural(base.to_answer.length, "more course") + " to evaluate" })) : el("p", {}, el("a", { href: "#", text: "Done" })),
        ]));
        window.scrollTo(0, 0);
      } catch (e) { err.textContent = e.message; err.hidden = false; submit.disabled = false; submit.textContent = "Send my evaluation"; }
    });
    view.replaceChildren(...[
      el("p", { class: "back" }, el("a", { href: "#", text: "Back" })),
      el("section", { class: "intro" }, [el("p", { text: form.intro }), el("p", { class: "muted", text: "Open until " + when(f.closes_at) + "." })]),
      ...sections,
      opens.length ? el("fieldset", { class: "sheet pad esec" }, [el("legend", { class: "sheet-h", text: "In your own words" }), ...opens]) : null,
      err,
      el("div", { class: "send" }, submit),
    ].filter(Boolean));
  }

  // --- Teachers ------------------------------------------------------------------------

  // Canvas sections per course, read once: a course with more than one can be
  // opened one section at a time.
  const sectionsBy = {};
  function loadSections(list, then) {
    const need = list.filter((c) => !(c.course_id in sectionsBy));
    if (!need.length) return;
    need.forEach((c) => { sectionsBy[c.course_id] = []; });
    Promise.all(need.map((c) => api("/api/evals/courses/" + c.course_id + "/sections")
      .then((d) => { sectionsBy[c.course_id] = d.sections || []; }).catch(() => {})))
      .then(() => { if (need.some((c) => sectionsBy[c.course_id].length > 1)) then(); });
  }

  function drawTeaching(container) {
    if (!base.teaching.length) return;
    const t = base.term;
    if (t) loadSections(base.teaching, route);
    const rows = base.teaching.map((c) => courseRow(c));
    container.append(el("section", { class: "sheet pad" }, [
      el("h2", { class: "sheet-h", text: t ? "Your courses, " + t.label : "Your courses" }),
      el("p", { class: "muted", text: t ? "Open an evaluation in class: students answer in Insights while it's open, once each. You'll see how many have answered, never who or what. Results come to you after a reviewer reads them." : "Course evaluations haven't started this term. They'll appear here when they do." }),
      t ? el("ul", { class: "course-evals" }, rows) : null,
    ]));
  }

  function courseRow(c) {
    const w = c.window;
    const msg = el("p", { class: "status", role: "status" });
    const minutes = el("select", { "aria-label": "How long it stays open" }, [10, 15, 20, 30, 45, 60, 90].map((m) => el("option", { value: String(m), text: m + " minutes" })));
    minutes.value = "20";
    const secs = sectionsBy[c.course_id] || [];
    const picker = secs.length > 1 ? el("select", { "aria-label": "Which section" }, [
      el("option", { value: "", text: "All sections" }),
      ...secs.map((x) => el("option", { value: String(x.id), text: x.name })),
    ]) : null;
    const go = async (body) => {
      if (picker && picker.value) body = { ...body, section_ids: [Number(picker.value)] };
      msg.textContent = "Saving…"; msg.className = "status";
      try { await api("/api/evals/courses/" + c.course_id + "/open", body); base = await api("/api/evals"); route(); }
      catch (e) { msg.textContent = e.message; msg.className = "status error"; }
    };
    const openNow = el("button", { type: "button", class: "control primary", text: "Open now", on: { click: () => go({ minutes: minutes.value }) } });
    const schedule = el("details", { class: "schedule" }, [el("summary", { text: "Schedule" }), (() => {
      const at = el("input", { type: "datetime-local", "aria-label": "When it opens" });
      const mins = el("select", { "aria-label": "How long it stays open" }, [20, 45, 70, 90, 120].map((m) => el("option", { value: String(m), text: m + " minutes" })));
      mins.value = "70";
      return el("div", { class: "row wrap" }, [at, mins, el("button", { type: "button", class: "control", text: "Schedule it", on: { click: () => { if (at.value) go({ start: at.value, minutes: mins.value }); } } })]);
    })()]);
    const close = el("button", { type: "button", class: "control", text: "Close now", on: { click: async () => {
      try { await api("/api/evals/windows/" + w.id + "/close", {}); base = await api("/api/evals"); route(); } catch (e) { msg.textContent = e.message; msg.className = "status error"; }
    } } });
    let state, actions;
    const bySection = w && w.sections && w.sections.length;
    if (bySection) {
      // Opened section by section: a line for each, and the course can still be opened for another.
      state = el("span", {}, [el("strong", { text: w.responses + (w.enrolled ? " of " + w.enrolled : "") }), " answered, by section:"]);
      actions = w.approved ? [el("a", { class: "control primary", href: "#results/" + w.id, text: "See results" })] : [picker, minutes, openNow, schedule];
    } else if (!w || w.state === "not_opened") {
      state = el("span", { class: "muted", text: "Not opened yet" });
      actions = [picker, minutes, openNow, schedule];
    } else if (w.state === "scheduled") {
      state = el("span", {}, ["Opens ", el("strong", { text: when(w.opens_at) }), " until " + time(w.closes_at)]);
      close.textContent = "Cancel";
      actions = [close];
    } else if (w.state === "open") {
      state = el("span", { class: "live" }, [el("span", { class: "dot", "aria-hidden": "true" }), "Open until " + time(w.closes_at) + ". ", el("strong", { text: w.responses + (w.enrolled ? " of " + w.enrolled : "") }), " answered"]);
      actions = [close];
    } else {
      state = el("span", {}, ["Closed. " + plural(w.responses, "response") + (w.enrolled ? " from " + w.enrolled + " students" : "") + ". ",
        w.approved ? el("strong", { text: "Results shared" }) : el("span", { class: "muted", text: "Waiting for a reviewer" })]);
      actions = w.approved ? [el("a", { class: "control primary", href: "#results/" + w.id, text: "See results" })] : [picker, minutes, el("button", { type: "button", class: "control", text: "Open again", on: { click: () => go({ minutes: minutes.value }) } })];
    }
    const closeOne = (sid, label) => el("button", { type: "button", class: "control quiet", text: label, on: { click: async () => {
      try { await api("/api/evals/windows/" + w.id + "/close", { section_id: sid }); base = await api("/api/evals"); route(); } catch (e) { msg.textContent = e.message; msg.className = "status error"; }
    } } });
    const sectionLines = bySection ? el("ul", { class: "ce-sections" }, w.sections.map((x) => el("li", { class: x.state === "open" ? "is-open" : "" }, [
      el("strong", { text: x.name }), " ",
      x.state === "open" ? el("span", { class: "live" }, [el("span", { class: "dot", "aria-hidden": "true" }), "open until " + time(x.closes_at) + ", "])
        : x.state === "scheduled" ? el("span", { text: "opens " + when(x.opens_at) + ", " }) : el("span", { class: "muted", text: "closed, " }),
      x.responses + (x.enrolled ? " of " + x.enrolled : "") + " answered",
      x.state === "open" ? closeOne(x.id, "Close") : x.state === "scheduled" ? closeOne(x.id, "Cancel") : null,
    ])).concat((() => {
      const whole = w.responses - w.sections.reduce((n, x) => n + x.responses, 0);
      return whole > 0 ? [el("li", { class: "muted", text: plural(whole, "student") + " answered while it was open to all sections" })] : [];
    })())) : null;
    if (w && w.state !== "not_opened" && !w.responses && !w.approved) {
      // Opened by mistake and nobody answered: take it back completely.
      actions.push(el("button", { type: "button", class: "control danger-quiet", text: "Remove", title: "Opened by mistake? Remove it; nobody has answered.", on: { click: async () => {
        if (!confirm("Remove this evaluation? Nobody has answered it yet.")) return;
        try { await api("/api/evals/windows/" + w.id + "/cancel", {}); base = await api("/api/evals"); route(); } catch (e) { msg.textContent = e.message; msg.className = "status error"; }
      } } }));
    }
    return el("li", { class: w && w.state === "open" ? "is-open" : "" }, [
      el("div", { class: "ce-name" }, [el("strong", { text: c.course }), state, sectionLines]),
      el("div", { class: "ce-actions" }, actions), msg,
    ]);
  }

  function drawMyResults(container) {
    if (!base.results.length) return;
    container.append(el("section", { class: "sheet pad" }, [el("h2", { class: "sheet-h", text: "Your results" }),
      el("ul", { class: "plain" }, base.results.map((r) => el("li", {}, [
        el("a", { href: r.history ? "#past/" + r.history : "#results/" + r.window, text: r.course }), el("span", { class: "muted", text: r.term }),
        r.earlier ? el("span", { class: "muted", text: "(earlier form)" }) : null])))]));
  }

  async function drawPast(hid, mine) {
    view.replaceChildren(status("", "Loading your results…"));
    let r;
    try { r = await api("/api/evals/results/history/" + encodeURIComponent(hid)); } catch (e) { if (mine === routeSeq) view.replaceChildren(status("error", e.message)); return; }
    if (mine !== routeSeq) return;
    setHead(r.course, r.term + ", your results");
    view.replaceChildren(el("p", { class: "back" }, el("a", { href: "#", text: "All your courses" })),
      el("p", { class: "lede-quiet", text: "From the course evaluation form the school used before Insights. Without names; comments are in no particular order." }),
      ...resultsView(r, {}));
  }

  // --- Reviewers: one teacher at a time -------------------------------------------------

  const SVG = "http://www.w3.org/2000/svg";
  function svg(tag, attrs, children) {
    const n = document.createElementNS(SVG, tag);
    for (const [k, v] of Object.entries(attrs || {})) n.setAttribute(k, v);
    for (const c of children || []) n.append(c);
    return n;
  }

  // Overall average by term, labelled: each point shows its value and term,
  // with the scale's own words (Neutral, Agree, Strongly agree) on the side.
  function trendChart(points, label) {
    const pts = points.filter((p) => p.avg !== null && p.avg !== undefined);
    const W = 720, H = 200, L = 112, R = 56, T = 26, B = 48;
    const lo = Math.min(3, Math.floor((Math.min(...pts.map((p) => p.avg)) - 0.1) * 2) / 2), hi = 5;
    const x = (i) => pts.length === 1 ? L + (W - L - R) / 2 : L + i * (W - L - R) / (pts.length - 1);
    const y = (v) => T + (hi - v) / (hi - lo) * (H - T - B);
    const chart = svg("svg", { viewBox: "0 0 " + W + " " + H, class: "trend", role: "img",
      "aria-label": label + ": " + pts.map((p) => p.term + " " + p.avg.toFixed(1)).join(", ") });
    const words = { 1: "Strongly disagree", 2: "Disagree", 3: "Neutral", 4: "Agree", 5: "Strongly agree" };
    for (let v = Math.ceil(lo); v <= hi; v++) {
      chart.append(svg("line", { x1: L, x2: W - R, y1: y(v), y2: y(v), class: "grid" }));
      const t = svg("text", { x: L - 10, y: y(v) + 4, class: "axis", "text-anchor": "end" }); t.textContent = v + " " + words[v]; chart.append(t);
    }
    if (pts.length > 1) chart.append(svg("polyline", { points: pts.map((p, i) => x(i) + "," + y(p.avg)).join(" "), class: "trend-line" }));
    pts.forEach((p, i) => {
      const last = i === pts.length - 1;
      chart.append(svg("circle", { cx: x(i), cy: y(p.avg), r: last ? 5 : 4, class: last ? "trend-dot last" : "trend-dot" }));
      const v = svg("text", { x: x(i), y: y(p.avg) - 11, class: "val" + (last ? " last" : ""), "text-anchor": "middle" }); v.textContent = p.avg.toFixed(1); chart.append(v);
      const parts = p.term.split(" ");
      const t = svg("text", { x: x(i), y: H - 24, class: "axis", "text-anchor": "middle" }); t.textContent = parts[1] || ""; chart.append(t);
      const t2 = svg("text", { x: x(i), y: H - 7, class: "axis faint", "text-anchor": "middle" }); t2.textContent = parts[0] || ""; chart.append(t2);
    });
    return el("div", { class: "trend-wrap" }, chart);
  }

  // A card's history as words, earliest to latest.
  function termRun(points) {
    const pts = points.filter((p) => p.avg !== null && p.avg !== undefined).slice(-4);
    return el("span", { class: "run", "aria-label": "Averages by term: " + pts.map((p) => p.term + " " + p.avg.toFixed(1)).join(", ") },
      pts.map((p, i) => el("span", { class: "run-step" + (i === pts.length - 1 ? " last" : ""), title: p.term }, [
        el("span", { class: "run-v", text: p.avg.toFixed(1) }), el("span", { class: "run-t", text: shortTerm(p.term) })])));
  }
  function shortTerm(term) {
    const [yr, sem] = term.split(" ");
    return (sem || "").slice(0, 2) + " ’" + (sem === "Fall" ? yr.slice(2, 4) : yr.slice(7, 9));
  }

  function heat(v) {
    if (v === null || v === undefined) return "h-none";
    v = Math.round(v * 10) / 10;  // shade what's shown, so equal numbers match
    // Most results sit between Agree and Strongly agree, so the shades are
    // finest there.
    return v < 3.5 ? "h1" : v < 3.8 ? "h2" : v < 4.1 ? "h3" : v < 4.4 ? "h4" : "h5";
  }

  async function drawTeachers(mine) {
    setHead("Teachers", "Course evaluations");
    view.replaceChildren(status("", "Loading…"));
    let d;
    try { d = await api("/api/evals/review/teachers"); } catch (e) { if (mine === routeSeq) view.replaceChildren(status("error", e.message)); return; }
    if (mine !== routeSeq) return;
    if (!d.teachers.length) { view.replaceChildren(status("", "No evaluations yet.")); return; }
    view.replaceChildren(
      el("p", { class: "lede-quiet", text: "Each teacher's average across every statement in their latest term, the change from the term before, and their last few terms (earliest first). Earlier terms come from BigQuery." }),
      el("ul", { class: "teacher-cards" }, d.teachers.map((t) => {
        const delta = t.latest_avg !== null && t.previous_avg !== null ? t.latest_avg - t.previous_avg : null;
        return el("li", {}, el("a", { href: "#teacher/" + encodeURIComponent(t.label), class: "tcard" }, [
          el("span", { class: "tcard-name", text: t.name || t.label }),
          el("span", { class: "tcard-sub", text: t.latest + (t.courses.length ? ": " + t.courses.join(", ") : "") }),
          el("span", { class: "tcard-row" }, [
            el("span", { class: "tcard-avg", text: t.latest_avg !== null ? t.latest_avg.toFixed(1) : "–" }),
            delta !== null ? el("span", { class: "delta " + (delta >= 0.05 ? "up" : delta <= -0.05 ? "down" : "same"), text: (delta >= 0.05 ? "▲ " : delta <= -0.05 ? "▼ " : "") + (Math.abs(delta) < 0.05 ? "same as " : Math.abs(delta).toFixed(1) + " from ") + t.previous }) : el("span", { class: "muted", text: "first term" }),
          ]),
          t.trend.length > 1 ? termRun(t.trend) : null,
          el("span", { class: "tcard-foot muted", text: plural(t.latest_n, "response") + " in " + t.latest + (t.waiting ? ". " + plural(t.waiting, "course") + " waiting for review" : "") }),
        ]));
      })),
    );
  }

  // Terms (or courses) as groups: a summary row for each, then its courses
  // (or terms). Averages in a summary row are weighted by responses.
  let heatGroup = "term";

  function heatTable(d) {
    const wrap = el("div", { class: "heat-block" });
    const draw = () => {
      const groups = new Map();
      for (const r of d.rows) {
        const key = heatGroup === "term" ? r.school_year + " " + r.semester : r.course;
        if (!groups.has(key)) groups.set(key, []);
        groups.get(key).push(r);
      }
      const weighted = (rs, pick) => {
        let sum = 0, n = 0;
        rs.forEach((r) => { const v = pick(r); if (v !== null && v !== undefined && r.n) { sum += v * r.n; n += r.n; } });
        return n ? sum / n : null;
      };
      const cell = (v, extra) => el("td", { class: "num cell " + heat(v) + (extra || ""), text: v !== null && v !== undefined ? v.toFixed(1) : "–" });
      const body = [];
      for (const [key, rs] of groups) {
        const earlier = rs.every((r) => r.source === "earlier");
        const n = rs.reduce((a, r) => a + r.n, 0);
        body.push(el("tr", { class: "group" }, [
          el("th", { scope: "rowgroup", colspan: "1" }, [key, earlier && heatGroup === "term" ? el("span", { class: "tag", text: "earlier form" }) : null]),
          el("td", { class: "num", text: rs.length > 1 ? n + " in " + rs.length + " " + (heatGroup === "term" ? "courses" : "terms") : String(n) }),
          ...d.sections.map((s) => cell(weighted(rs, (r) => r.sections[s.key]))),
          cell(weighted(rs, (r) => r.overall), " overall"),
        ]));
        if (rs.length > 1 || heatGroup === "course") {
          for (const r of rs) {
            body.push(el("tr", { class: "sub " + r.source }, [
              el("th", { scope: "row" }, el("a", { href: r.source === "insights" ? "#review/" + r.id : "#earlier/" + r.id,
                text: heatGroup === "term" ? r.course : r.school_year + " " + r.semester + (r.source === "earlier" ? " (earlier form)" : "") })),
              el("td", { class: "num", text: r.n + (r.enrolled ? " of " + r.enrolled : "") }),
              ...d.sections.map((s) => cell(r.sections[s.key])),
              cell(r.overall, " overall"),
            ]));
          }
        } else {
          // One course that term: the summary row is that course; link it.
          const r = rs[0];
          body[body.length - 1].firstChild.append(" ", el("a", { href: r.source === "insights" ? "#review/" + r.id : "#earlier/" + r.id, class: "solo", text: r.course }));
        }
      }
      const toggle = el("div", { class: "segctl", role: "group", "aria-label": "Group by" }, [["term", "By term"], ["course", "By course"]].map(([k, t]) =>
        el("button", { type: "button", class: "seg-b", "aria-pressed": String(heatGroup === k), text: t, on: { click: () => { heatGroup = k; draw(); } } })));
      wrap.replaceChildren(toggle, el("div", { class: "table-wrap" }, el("table", { class: "heat grouped" }, [
        el("thead", {}, el("tr", {}, [el("th", { scope: "col", text: heatGroup === "term" ? "Term and course" : "Course and term" }),
          el("th", { scope: "col", class: "num", text: "Responses" }),
          ...d.sections.map((s) => el("th", { scope: "col", class: "num", text: s.title })), el("th", { scope: "col", class: "num", text: "Overall" })])),
        el("tbody", {}, body),
      ])));
    };
    draw();
    return wrap;
  }

  async function drawTeacher(label, mine) {
    view.replaceChildren(status("", "Loading…"));
    let d;
    try { d = await api("/api/evals/review/teachers/" + encodeURIComponent(label)); } catch (e) { if (mine === routeSeq) view.replaceChildren(status("error", e.message)); return; }
    if (mine !== routeSeq) return;
    setHead(d.name || d.label, "Course evaluations, every course and term");
    const parts = [el("p", { class: "back" }, el("a", { href: "#teachers", text: "All teachers" }))];
    // Term by term: one row per course, a shaded cell per section.
    const byTerm = {};
    d.rows.forEach((r) => { (byTerm[r.school_year + " " + r.semester] = byTerm[r.school_year + " " + r.semester] || []).push(r); });
    const trend = Object.entries(byTerm).map(([term, rs]) => {
      const n = rs.reduce((a, r) => a + (r.overall !== null ? r.n : 0), 0);
      return { term, avg: n ? rs.reduce((a, r) => a + (r.overall !== null ? r.overall * r.n : 0), 0) / n : null };
    });
    parts.push(el("section", { class: "sheet pad" }, [
      el("h2", { class: "sheet-h", text: "Over time" }),
      el("p", { class: "muted", text: "Average across every statement, each term (all courses that term together)." }),
      trendChart(trend, "Average by term"),
      el("p", { class: "muted", text: "By section, out of 5. Shading: amber below 3.8, then lighter to darker blue up to 4.4 and above. Click a course to see its responses." }),
      heatTable(d),
    ]));
    if (d.latest) {
      const L = d.latest;
      parts.push(el("h2", { class: "band-h", text: L.term + ", all courses together" }),
        el("p", { class: "lede-quiet" }, ["What " + (d.name || d.label) + " would see if every course were shared, combined: ",
          ...L.courses.flatMap((c, i) => [i ? ", " : "", el("a", { href: "#review/" + c.id, text: c.name }), " (" + c.n + (c.shared ? ", shared" : c.state === "closed" ? ", not shared yet" : ", " + c.state.replace("_", " ")) + ")"]), "."]),
        ...resultsView(L, {}));
    }
    view.replaceChildren(...parts);
  }

  // --- Reviewers: who hasn't answered ----------------------------------------------------

  const miss = { by: "student", openOnly: false };

  async function drawMissing(mine) {
    setHead("Not done yet", "Course evaluations");
    if (!reviewTerm && base.terms.length) reviewTerm = base.terms[0].id;
    if (!reviewTerm) { view.replaceChildren(status("", "No term has started yet.")); return; }
    view.replaceChildren(status("", "Loading…"));
    let d;
    try { d = await api("/api/evals/review/missing?term=" + encodeURIComponent(reviewTerm)); } catch (e) { if (mine === routeSeq) view.replaceChildren(status("error", e.message)); return; }
    if (mine !== routeSeq) return;
    const termSel = el("select", { "aria-label": "Term", "data-filter": "", on: { change: (e) => { reviewTerm = e.target.value; route(); } } }, base.terms.map((t) => el("option", { value: t.id, text: t.label })));
    termSel.value = reviewTerm;
    $("actions").replaceChildren(termSel);
    const holder = el("div");
    const makeupBox = () => {
      const msg = el("span", { class: "status", role: "status" });
      const fail = (e) => { msg.textContent = e.message; msg.className = "status error"; };
      const reload = () => route();
      const day = el("input", { type: "date", "aria-label": "Last day" });
      const owed = new Set();
      d.courses.forEach((c) => c.missing.forEach((p) => { if (p.makeup) owed.add(p.id); }));
      const told = new Set(d.reminded_ids || []);
      const fresh = [...owed].filter((id) => !told.has(id));
      if (!d.term_open) return null;
      if (!d.catchup_until) {
        const soon = new Date(Date.now() + 7 * 864e5);
        day.value = soon.getFullYear() + "-" + String(soon.getMonth() + 1).padStart(2, "0") + "-" + String(soon.getDate()).padStart(2, "0");
        return el("section", { class: "sheet pad makeup" }, [
          el("h2", { class: "sheet-h", text: "Make-up period" }),
          el("p", { class: "muted", text: "Missed it in class? Let students answer closed courses on their own, from Insights, until a day you choose. Only students who were on the class list when it was opened, and haven't answered, can. Teachers don't have to do anything. Answers made up after you've shared a course's results join them; the teacher can't tell who answered late or when." }),
          el("div", { class: "row wrap" }, [el("label", { text: "Until the end of " }), day,
            el("button", { type: "button", class: "control primary", text: "Start make-up", on: { click: () => {
              api("/api/evals/terms/" + reviewTerm + "/catchup", { until: day.value }).then(reload, fail);
            } } }), msg]),
        ]);
      }
      const last = new Date(Date.parse(d.catchup_until) - 60000);
      day.value = last.getFullYear() + "-" + String(last.getMonth() + 1).padStart(2, "0") + "-" + String(last.getDate()).padStart(2, "0");
      const remind = (onlyNew, btn) => async () => {
        btn.disabled = true;
        try {
          const r = await api("/api/evals/terms/" + reviewTerm + "/remind", { only_new: onlyNew });
          d.reminded_at = r.reminded_at; d.reminded_ids = r.reminded_ids;
          draw(); setTimeout(() => { const m = holder.querySelector(".makeup .status"); if (m) m.textContent = "Sent to " + plural(r.sent, "student") + "."; });
        } catch (e) { fail(e); btn.disabled = false; }
      };
      // First time: everyone. After that: the students not messaged yet, or everyone still owing again.
      const remindBtn = el("button", { type: "button", class: "control primary", text: told.size ? "Message " + plural(fresh.length, "new student") : "Message " + plural(owed.size, "student"), disabled: !(told.size ? fresh.length : owed.size) || !d.messages_on });
      remindBtn.addEventListener("click", remind(told.size > 0, remindBtn));
      const againBtn = told.size ? el("button", { type: "button", class: "control", text: "Message all " + owed.size + " again", disabled: !owed.size || !d.messages_on }) : null;
      if (againBtn) againBtn.addEventListener("click", remind(false, againBtn));
      return el("section", { class: "sheet pad makeup is-on" }, [
        el("h2", { class: "sheet-h", text: "Make-up open until the end of " + lastDay(d.catchup_until) }),
        el("p", { class: "muted", text: plural(owed.size, "student") + " can make up at least one course now: it's on their Home page and under Course evaluations. Each course that closes before the last day joins in by itself, for the students who missed it." + (told.size ? " " + plural(fresh.length, "of them hasn't", "of them haven't") + " been messaged yet." : "") }),
        el("div", { class: "row wrap" }, [remindBtn, againBtn,
          d.reminded_at ? el("span", { class: "muted", text: "Last messaged " + when(d.reminded_at) }) : null,
          el("label", { text: "Change the last day " }), day,
          el("button", { type: "button", class: "control", text: "Save", on: { click: () => { if (day.value) api("/api/evals/terms/" + reviewTerm + "/catchup", { until: day.value }).then(reload, fail); } } }),
          el("button", { type: "button", class: "control quiet", text: "End make-up now", on: { click: () => api("/api/evals/terms/" + reviewTerm + "/catchup", { until: "" }).then(reload, fail) } }),
          msg]),
        d.messages_on ? el("p", { class: "muted", text: "The message comes from your Canvas account, one to each student, and says to open Insights → Course evaluations by the last day. It doesn't name the courses." })
          : el("p", { class: "muted", text: "Messages to students are turned off (Settings → Insights admins), so copy their email addresses below instead." }),
      ]);
    };
    const draw = () => {
      const courses = d.courses.filter((c) => !miss.openOnly || c.state === "open");
      const students = new Map();
      courses.forEach((c) => c.missing.forEach((p) => {
        if (!students.has(p.id)) students.set(p.id, { ...p, courses: [] });
        students.get(p.id).courses.push(c);
      }));
      const list = [...students.values()].sort((a, b) => (a.sortable || a.name).localeCompare(b.sortable || b.name));
      const emails = list.map((p) => p.email).filter(Boolean);
      const copyMsg = el("span", { class: "status", role: "status" });
      const copy = el("button", { type: "button", class: "control", text: "Copy " + plural(emails.length, "email address", "email addresses"), disabled: !emails.length, on: { click: async () => {
        try { await navigator.clipboard.writeText(emails.join(", ")); copyMsg.textContent = "Copied."; }
        catch (e) { copyMsg.textContent = "Couldn't copy; select them below."; box.hidden = false; }
      } } });
      const box = el("textarea", { rows: "3", readonly: true, hidden: true, "aria-label": "Email addresses", value: emails.join(", ") });
      const total = courses.reduce((a, c) => a + c.enrolled, 0), answered = courses.reduce((a, c) => a + c.answered, 0);
      const seg = el("div", { class: "segctl", role: "group", "aria-label": "Show" }, [["student", "By student"], ["course", "By course"]].map(([k, t]) =>
        el("button", { type: "button", class: "seg-b", "aria-pressed": String(miss.by === k), text: t, on: { click: () => { miss.by = k; draw(); } } })));
      const openOnly = el("label", { class: "check" }, [el("input", { type: "checkbox", checked: miss.openOnly, on: { change: (e) => { miss.openOnly = e.target.checked; draw(); } } }), " Only courses open right now"]);
      const stateChip = (c) => el("span", { class: "pill " + (c.state === "open" ? "ok" : c.state === "scheduled" ? "waiting" : "none"),
        text: c.state === "open" ? "open until " + time(c.closes_at) : c.state === "scheduled" ? "opens " + when(c.opens_at)
          : d.catchup_until && c.missing.some((p) => p.makeup) ? "closed, make-up open" + (c.shared ? " (results shared)" : "") : c.shared ? "closed, results shared" : "closed" });
      let body;
      if (!courses.length) body = status("", miss.openOnly ? "No course is open right now." : "No course has been opened yet this term.");
      else if (miss.by === "student") {
        body = list.length ? el("div", { class: "sheet table-wrap" }, el("table", { class: "review-t", "data-sort": "evals-missing", "data-find": "Find a student or course" }, [
          el("thead", {}, el("tr", {}, ["Student", "Email", "Not done"].map((h) => el("th", { scope: "col", text: h })))),
          el("tbody", {}, list.map((p) => el("tr", {}, [el("th", { scope: "row", text: p.name }), el("td", { class: "mono-ish", text: p.email }),
            el("td", {}, el("ul", { class: "miss-courses" }, p.courses.map((c) => el("li", {}, [c.course + ", " + c.teacher + " ", stateChip(c)]))))]))),
        ])) : status("", "Everyone has answered.");
      } else {
        body = el("div", {}, courses.map((c) => el("section", { class: "sheet pad" }, [
          el("div", { class: "sheet-h-row" }, [el("h2", { class: "sheet-h", text: c.course + ", " + c.teacher }), stateChip(c)]),
          el("p", { class: "muted", text: c.answered + " of " + c.enrolled + " answered" }),
          c.missing.length ? el("ul", { class: "miss-names" }, c.missing.map((p) => el("li", { title: p.email, text: p.name }))) : el("p", { text: "Everyone has answered." }),
        ])));
      }
      holder.replaceChildren(...[
        el("p", { class: "lede-quiet" }, [el("strong", { text: answered + " of " + total }), " responses in " + plural(courses.length, "course") + " opened so far. ",
          plural(list.length, "student") + " still to answer at least one. Students who missed it in class can finish during a make-up period, without teachers reopening anything."]),
        makeupBox(),
        el("div", { class: "filters" }, [seg, openOnly, copy, copyMsg]), box, body,
        d.no_roster.length ? el("p", { class: "muted", text: "No class list for: " + d.no_roster.join(", ") + ". Canvas didn't list its students for whoever opened it; opening it again (by its teacher) fixes that." }) : null,
        el("p", { class: "muted", text: "Who hasn't answered says nothing about what anyone answered. Teachers don't see this list." }),
      ].filter(Boolean));
    };
    draw();
    view.replaceChildren(holder);
  }

  // --- Reviewers: the whole faculty --------------------------------------------------------
  // Every teacher, course and term together, to slice by year, semester,
  // department, teacher and course. Counts only; drill in by clicking a row.

  const fac = { data: null, f: { school_year: "", semester: "", department: "", teacher: "", course: "" }, group: "department", sort: "low" };
  const DIMS = [["school_year", "School year"], ["semester", "Semester"], ["department", "Department"], ["teacher", "Teacher"], ["course", "Course"]];
  const GROUPS = [["department", "Department"], ["teacher", "Teacher"], ["course", "Course"], ["term", "Term"]];
  const termOf = (r) => r.school_year + " " + r.semester;
  const SEM = { Fall: 0, Spring: 1 };
  const termKey = (t) => { const [y, s] = t.split(" "); return y + (SEM[s] ?? 2); };

  function sumCounts(rows, keys, size) {
    const out = Array(size).fill(0);
    rows.forEach((r) => keys.forEach((k) => (r.counts[k] || []).forEach((c, i) => { out[i] += c; })));
    return out;
  }
  function meanOf(c) { const n = c.reduce((a, b) => a + b, 0); return n ? c.reduce((a, x, i) => a + x * (i + 1), 0) / n : null; }
  function agreeOf(c) { const n = c.reduce((a, b) => a + b, 0); return n ? (c[c.length - 1] + c[c.length - 2]) / n : null; }
  function pct(v) { return v === null ? "–" : Math.round(v * 100) + "%"; }

  async function drawFaculty(mine) {
    setHead("Faculty", "Course evaluations");
    if (!fac.data) {
      view.replaceChildren(status("", "Loading…"));
      try { fac.data = await api("/api/evals/review/faculty"); } catch (e) { if (mine === routeSeq) view.replaceChildren(status("error", e.message)); return; }
      if (mine !== routeSeq) return;
    }
    const d = fac.data, size = d.scale.length;
    if (!d.rows.length) { view.replaceChildren(status("", "No results yet. Earlier terms appear once the nightly job has copied them from BigQuery.")); return; }
    const allKeys = d.sections.flatMap((s) => s.questions.map((q) => q.key));
    const rows = d.rows.filter((r) => DIMS.every(([k]) => !fac.f[k] || r[k] === fac.f[k]));
    const redraw = () => drawFaculty(mine);

    // Filters: one menu per factor, plus the active ones as removable chips.
    const values = (k) => [...new Set(d.rows.filter((r) => DIMS.every(([o]) => o === k || !fac.f[o] || r[o] === fac.f[o])).map((r) => r[k]))]
      .sort((a, b) => k === "school_year" ? b.localeCompare(a) : a.localeCompare(b));
    const menus = DIMS.map(([k, label]) => {
      const sel = el("select", { "aria-label": label }, [el("option", { value: "", text: "Every " + label.toLowerCase() }), ...values(k).map((v) => el("option", { value: v, text: v }))]);
      sel.value = fac.f[k];
      sel.addEventListener("change", () => { fac.f[k] = sel.value; redraw(); });
      return sel;
    });
    const active = DIMS.filter(([k]) => fac.f[k]);
    const chips = active.length ? el("div", { class: "chips" }, [
      ...active.map(([k, label]) => el("button", { type: "button", class: "fchip", "aria-label": "Remove " + label + ": " + fac.f[k], on: { click: () => { fac.f[k] = ""; redraw(); } } }, [label + ": ", el("strong", { text: fac.f[k] }), " ×"])),
      el("button", { type: "button", class: "control quiet", text: "Clear all", on: { click: () => { DIMS.forEach(([k]) => { fac.f[k] = ""; }); redraw(); } } }),
    ]) : null;

    if (!rows.length) { view.replaceChildren(el("div", { class: "filters" }, menus), chips, status("", "Nothing matches these filters.")); return; }

    // Headline numbers for the selection.
    const all = sumCounts(rows, allKeys, size);
    const responses = rows.reduce((a, r) => a + r.n, 0);
    const teachers = new Set(rows.map((r) => r.teacher)).size, courses = new Set(rows.map((r) => r.course + "|" + termOf(r))).size;
    const scope = active.length ? active.map(([k]) => fac.f[k]).join(", ") : "Every teacher, course and term";
    const headline = el("section", { class: "sheet pad fac-head" }, [
      el("p", { class: "fac-scope", text: scope }),
      el("div", { class: "fac-stats" }, [
        el("div", {}, [el("span", { class: "big", text: meanOf(all).toFixed(2) }), el("span", { class: "lbl", text: "average out of " + size })]),
        el("div", {}, [el("span", { class: "big", text: pct(agreeOf(all)) }), el("span", { class: "lbl", text: "of answers Agree or Strongly agree" })]),
        el("div", {}, [el("span", { class: "big", text: responses.toLocaleString() }), el("span", { class: "lbl", text: "responses" })]),
        el("div", {}, [el("span", { class: "big", text: teachers }), el("span", { class: "lbl", text: plural(teachers, "teacher").replace(/^\d+ /, "") + ", " + plural(courses, "course-term") })]),
      ]),
    ]);

    // Over time, for the selection.
    const terms = [...new Set(rows.map(termOf))].sort((a, b) => termKey(a).localeCompare(termKey(b)));
    const trend = terms.map((t) => ({ term: t, avg: meanOf(sumCounts(rows.filter((r) => termOf(r) === t), allKeys, size)) }));
    const over = terms.length > 1 ? el("section", { class: "sheet pad" }, [el("h2", { class: "sheet-h", text: "Over time" }),
      el("p", { class: "muted", text: "Average across every statement, each term, for this selection." }), trendChart(trend, "Faculty average by term")]) : null;

    // Each section, as the bars teachers see.
    const secs = el("section", { class: "sheet pad" }, [
      el("div", { class: "sheet-h-row" }, [el("h2", { class: "sheet-h", text: "By section" }), scaleKey(d.scale)]),
      el("ol", { class: "glance" }, d.sections.map((s) => {
        const c = sumCounts(rows, s.questions.map((q) => q.key), size);
        return el("li", {}, [el("span", { class: "glance-name", text: s.title }), bar(c, d.scale, s.title),
          el("span", { class: "glance-mean", title: pct(agreeOf(c)) + " agree", text: meanOf(c) !== null ? meanOf(c).toFixed(2) : "–" })]);
      })),
    ]);

    // Breakdown: one row per department, teacher, course or term; click to drill in.
    const groupKey = (r) => fac.group === "term" ? termOf(r) : r[fac.group];
    const groups = new Map();
    rows.forEach((r) => { const k = groupKey(r); if (!groups.has(k)) groups.set(k, []); groups.get(k).push(r); });
    let list = [...groups.entries()].map(([k, rs]) => ({ k, rs, n: rs.reduce((a, r) => a + r.n, 0), overall: meanOf(sumCounts(rs, allKeys, size)) }));
    if (fac.group === "term") list.sort((a, b) => termKey(b.k).localeCompare(termKey(a.k)));
    else if (fac.sort === "low") list.sort((a, b) => (a.overall ?? 9) - (b.overall ?? 9));
    else if (fac.sort === "high") list.sort((a, b) => (b.overall ?? 0) - (a.overall ?? 0));
    else list.sort((a, b) => String(a.k).localeCompare(String(b.k)));
    const drill = (k) => {
      if (fac.group === "term") { const [y, sem] = k.split(" "); fac.f.school_year = y; fac.f.semester = sem; }
      else fac.f[fac.group] = k;
      const next = { department: "teacher", teacher: "course", course: "term", term: "teacher" }[fac.group];
      fac.group = next; redraw(); window.scrollTo(0, 0);
    };
    const segGroup = el("div", { class: "segctl", role: "group", "aria-label": "Break down by" }, GROUPS.map(([k, t]) =>
      el("button", { type: "button", class: "seg-b", "aria-pressed": String(fac.group === k), text: t, on: { click: () => { fac.group = k; redraw(); } } })));
    const sortSel = el("select", { "aria-label": "Sort", disabled: fac.group === "term" }, [["low", "Lowest first"], ["high", "Highest first"], ["name", "A to Z"]].map(([v, t]) => el("option", { value: v, text: t })));
    sortSel.value = fac.sort;
    sortSel.addEventListener("change", () => { fac.sort = sortSel.value; redraw(); });
    const breakdown = el("section", { class: "sheet pad" }, [
      el("h2", { class: "sheet-h", text: "Breakdown" }),
      el("div", { class: "row wrap fac-tools" }, [segGroup, sortSel]),
      el("p", { class: "muted", text: "Click a row to look inside it." + (fac.group === "department" ? " Departments come from course codes (Settings → Scope & sequence), or from Course departments below for courses without a code, like earlier terms from the form used before Insights." : "") }),
      el("div", { class: "table-wrap" }, el("table", { class: "heat grouped fac" }, [
        el("thead", {}, el("tr", {}, [el("th", { scope: "col", text: GROUPS.find((g) => g[0] === fac.group)[1] }), el("th", { scope: "col", class: "num", text: "Responses" }),
          ...d.sections.map((s) => el("th", { scope: "col", class: "num", text: s.title })), el("th", { scope: "col", class: "num", text: "Overall" })])),
        el("tbody", {}, list.map((g) => el("tr", { class: "click", tabindex: "0", on: { click: () => drill(g.k), keydown: (e) => { if (e.key === "Enter") drill(g.k); } } }, [
          el("th", { scope: "row" }, el("span", { class: "drill", text: g.k || "Not set" })),
          el("td", { class: "num", text: g.n }),
          ...d.sections.map((s) => { const v = meanOf(sumCounts(g.rs, s.questions.map((q) => q.key), size)); return el("td", { class: "num cell " + heat(v), text: v !== null ? v.toFixed(1) : "–" }); }),
          el("td", { class: "num cell overall " + heat(g.overall), text: g.overall !== null ? g.overall.toFixed(1) : "–" }),
        ]))),
      ])),
    ]);

    // Statements where the faculty is strongest and has the most room to grow.
    const stmts = d.sections.flatMap((s) => s.questions.map((q) => { const c = sumCounts(rows, [q.key], size); return { s: s.title, q: q.text, c, agree: agreeOf(c), mean: meanOf(c) }; }))
      .filter((x) => x.agree !== null).sort((a, b) => a.mean - b.mean);
    const stmtList = (items) => el("ul", { class: "qs" }, items.map((x) => el("li", {}, [
      el("span", { class: "q-text" }, [x.q, el("span", { class: "q-sec", text: " " + x.s })]), bar(x.c, d.scale, x.q),
      el("span", { class: "q-mean", title: pct(x.agree) + " agree", text: x.mean.toFixed(1) })])));
    const statements = el("section", { class: "sheet pad two-up" }, [
      el("div", {}, [el("h2", { class: "sheet-h", text: "Most room to grow" }), el("p", { class: "muted", text: "The statements with the lowest averages in this selection." }), stmtList(stmts.slice(0, 5))]),
      el("div", {}, [el("h2", { class: "sheet-h", text: "Strongest" }), el("p", { class: "muted", text: "The highest averages." }), stmtList(stmts.slice(-5).reverse())]),
    ]);

    view.replaceChildren(...[
      el("p", { class: "lede-quiet", text: "How the faculty does, all together. Narrow it with the menus, or click a row in the breakdown to look inside it. Earlier terms come from BigQuery; this year's from Insights. Comparisons by student groups (grade, learning support and so on) stay in BigQuery, which has the names." }),
      el("div", { class: "filters" }, menus), chips, headline, over, secs, breakdown, statements, courseDepts(),
    ].filter(Boolean));
  }

  // Earlier terms imported from BigQuery may have only course names, so
  // reviewers put each name in a department once (several at a time).
  let deptOpen = false;
  function courseDepts() {
    const box = el("details", { class: "sheet pad names course-depts", open: deptOpen }, [el("summary", { class: "sheet-h", text: "Course departments" })]);
    box.addEventListener("toggle", () => { deptOpen = box.open; });
    const body = el("div", {}, status("", "Loading…"));
    box.append(body);
    (async () => {
      let d;
      try { d = await api("/api/evals/review/course-departments"); } catch (e) { body.replaceChildren(status("error", e.message)); return; }
      const unset = d.courses.filter((c) => !c.department).length;
      box.querySelector("summary").textContent = "Course departments" + (unset ? " (" + unset + " not set)" : " (all set)");
      const listId = "deptNames";
      const names = el("datalist", { id: listId }, d.departments.map((n) => el("option", { value: n })));
      const picked = new Set();
      const msg = el("span", { class: "status", role: "status" });
      const save = async (courses, department) => {
        msg.textContent = "Saving…"; msg.className = "status";
        try {
          await api("/api/evals/review/course-departments", { courses, department });
          fac.data = null; deptOpen = true;
          window.Insights.keepScroll(() => route());
        } catch (e) { msg.textContent = e.message; msg.className = "status error"; }
      };
      const bulkIn = el("input", { type: "text", list: listId, placeholder: "Department", "aria-label": "Department for the ticked courses" });
      const bulkBtn = el("button", { type: "button", class: "control", text: "Put ticked courses in it", disabled: true, on: { click: () => {
        if (bulkIn.value.trim()) save([...picked], bulkIn.value.trim());
      } } });
      const sync = () => { bulkBtn.disabled = !picked.size; bulkBtn.textContent = picked.size ? "Put " + plural(picked.size, "course") + " in it" : "Put ticked courses in it"; };
      const rows = d.courses.map((c) => {
        const input = el("input", { type: "text", list: listId, value: c.chosen, placeholder: c.from_code || "Not set", "aria-label": "Department for " + c.course });
        input.addEventListener("change", () => { if (input.value.trim() !== c.chosen) save([c.course], input.value.trim()); });
        return el("tr", {}, [
          el("td", { class: "pick-cell" }, el("input", { type: "checkbox", "aria-label": "Tick " + c.course, on: { change: (e) => { if (e.target.checked) picked.add(c.course); else picked.delete(c.course); sync(); } } })),
          el("th", { scope: "row", text: c.course }),
          el("td", { class: "muted", text: [c.earlier ? "earlier terms" : "", c.now ? "this year" : ""].filter(Boolean).join(", ") + " · " + plural(c.responses, "response") }),
          el("td", {}, [input, c.from_code && !c.chosen ? el("span", { class: "muted small", text: " from its code" }) : null]),
        ]);
      });
      body.replaceChildren(...[
        el("p", { class: "muted", text: "Results from the form used before Insights may have only the course's name, so their department can't come from a course code. Type or pick a department for each course name (it's remembered for every term), or tick several and set them together. A department chosen here also overrides the code's. Clear the box to go back to the code's department." }),
        names,
        el("div", { class: "row wrap bulk-dept" }, [bulkIn, bulkBtn, msg]),
        el("div", { class: "table-wrap" }, el("table", { class: "review-t names-t" }, [
          el("thead", {}, el("tr", {}, ["", "Course name", "Where", "Department"].map((h) => el("th", { scope: "col", class: h ? null : "pick-cell", text: h })))),
          el("tbody", {}, rows)])),
      ]);
    })();
    return box;
  }

  // --- Reviewers: earlier terms -----------------------------------------------------

  // Match each teacher name in BigQuery to a Canvas teacher, ahead of time.
  function namesSection(onChange) {
    const box = el("details", { class: "sheet pad names" }, [el("summary", { class: "sheet-h", text: "Match teacher names to Canvas" })]);
    const body = el("div", {}, status("", "Loading…"));
    box.append(body);
    (async () => {
      let d;
      try { d = await api("/api/evals/review/teacher-names"); } catch (e) { body.replaceChildren(status("error", e.message)); return; }
      const unmatched = d.names.filter((n) => !n.teacher).length;
      box.querySelector("summary").textContent = "Match teacher names to Canvas" + (unmatched ? " (" + unmatched + " not matched)" : " (all matched)");
      if (unmatched) box.open = true;
      const byId = Object.fromEntries(d.choices.map((c) => [c.id, c.name]));
      const rows = d.names.map((n) => {
        const sel = el("select", { "aria-label": "Canvas teacher for " + n.label }, [
          el("option", { value: "", text: "Not matched" }),
          ...n.suggested.map((id) => el("option", { value: String(id), text: byId[id] + " (suggested)" })),
          ...d.choices.filter((c) => !n.suggested.includes(c.id)).map((c) => el("option", { value: String(c.id), text: c.name })),
        ]);
        sel.value = n.teacher ? String(n.teacher.id) : "";
        const msg = el("span", { class: "status", role: "status" });
        sel.addEventListener("change", async () => {
          msg.textContent = "Saving…"; msg.className = "status";
          try {
            await api("/api/evals/review/teacher-names", { label: n.label, teacher_id: sel.value ? Number(sel.value) : null });
            msg.textContent = sel.value ? "Matched" : "Cleared"; msg.className = "status ok-inline";
            if (onChange) onChange();
          } catch (e) { msg.textContent = e.message; msg.className = "status error"; }
        });
        const share = n.teacher && n.earlier > n.shared ? el("button", { type: "button", class: "control quiet", text: "Share " + plural(n.earlier - n.shared, "earlier term") + " with " + n.teacher.name.split(" ")[0], on: { click: async (e) => {
          const btn = e.target; btn.disabled = true;
          try {
            const hist = (await api("/api/evals/review/history")).history.filter((h) => h.teacher === n.label && !h.shared_with_name);
            for (const h of hist) await api("/api/evals/review/history/" + h.id + "/share", { teacher_id: n.teacher.id });
            route();
          } catch (err) { msg.textContent = err.message; msg.className = "status error"; btn.disabled = false; }
        } } }) : null;
        return el("tr", {}, [
          el("th", { scope: "row", text: n.label }),
          el("td", { class: "muted", text: [n.courses.join(", "), n.terms.length ? plural(n.terms.length, "earlier term") : "this year only"].filter(Boolean).join(". ") }),
          el("td", {}, [sel, " ", msg, !n.teacher && n.suggested.length ? el("span", { class: "suggest", text: "Suggested: " + n.suggested.map((id) => byId[id]).join(" or ") }) : null]),
          el("td", {}, share),
        ]);
      });
      const easy = d.names.filter((n) => !n.teacher && n.suggested.length === 1);
      const matchAll = easy.length ? el("button", { type: "button", class: "control", text: "Match " + plural(easy.length, "suggested teacher"), on: { click: async (e) => {
        e.target.disabled = true;
        try { for (const n of easy) await api("/api/evals/review/teacher-names", { label: n.label, teacher_id: n.suggested[0] }); route(); }
        catch (err) { e.target.disabled = false; e.target.textContent = err.message; }
      } } }) : null;
      body.replaceChildren(...[
        el("p", { class: "muted", text: "BigQuery names teachers by first name. Match each name to the teacher's Canvas account once: their evaluations from now on use that name, their earlier terms show up with their new results, and sharing earlier comments goes to the right person. A Canvas teacher who isn't matched gets their first name, or first name and last initial if that name is taken." }),
        el("div", { class: "table-wrap" }, el("table", { class: "review-t names-t" }, [
          el("thead", {}, el("tr", {}, ["Name in BigQuery", "Courses", "Canvas teacher", ""].map((h) => el("th", { scope: "col", text: h })))),
          el("tbody", {}, rows)])),
        matchAll ? el("p", { class: "match-all" }, [matchAll, el("span", { class: "muted", text: " Matches each name to its suggestion above." })]) : null,
        d.choices.length ? null : status("", "No Canvas teachers to choose from yet. Teachers appear once they've opened Insights; Canvas admins see everyone."),
      ].filter(Boolean));
    })();
    return box;
  }

  async function drawEarlier(mine) {
    setHead("Earlier terms", "Course evaluations");
    view.replaceChildren(status("", "Loading…"));
    let d;
    try { d = await api("/api/evals/review/history"); } catch (e) { if (mine === routeSeq) view.replaceChildren(status("error", e.message)); return; }
    if (mine !== routeSeq) return;
    if (!d.history.length) {
      view.replaceChildren(namesSection(), status("", "No earlier terms yet. The nightly job copies them from BigQuery once it can read the evaluations table (see the setup guide)."));
      return;
    }
    const teachers = [...new Set(d.history.map((h) => h.teacher))];
    const sel = el("select", { "aria-label": "Teacher" }, [el("option", { value: "", text: "Every teacher" }), ...teachers.map((t) => el("option", { value: t, text: t }))]);
    const tbody = el("tbody");
    const draw = () => tbody.replaceChildren(...d.history.filter((h) => !sel.value || h.teacher === sel.value).map((h) => el("tr", {}, [
      el("td", { text: h.teacher }),
      el("th", { scope: "row" }, el("a", { href: "#earlier/" + h.id, text: h.course })),
      el("td", { text: h.school_year + " " + h.semester }),
      el("td", { class: "num", text: h.n }),
      el("td", { class: "num", text: h.comments }),
      el("td", {}, h.shared_with_name ? el("span", { class: "pill ok", text: "Shared with " + h.shared_with_name }) : el("span", { class: "muted", text: "Not shared" })),
    ])));
    // Share every term for one teacher at once.
    const bulk = el("div", { class: "row wrap bulk", hidden: true });
    const showBulk = async () => {
      bulk.hidden = !sel.value;
      if (!sel.value) return;
      const theirs = d.history.filter((h) => h.teacher === sel.value);
      bulk.replaceChildren(status("", "Loading teachers…"));
      let one;
      try { one = await api("/api/evals/review/history/" + theirs[0].id); } catch (e) { bulk.replaceChildren(status("error", e.message)); return; }
      const who = el("select", { "aria-label": "Canvas teacher" }, one.choices.map((c) => el("option", { value: String(c.id), text: c.name + (c.label ? " (" + c.label + ")" : "") })));
      const msg = el("span", { class: "status", role: "status" });
      const btn = el("button", { type: "button", class: "control primary", text: "Share all " + theirs.length + " terms", on: { click: async () => {
        btn.disabled = true;
        let done = 0;
        for (const h of theirs) {
          try { await api("/api/evals/review/history/" + h.id + "/share", { teacher_id: Number(who.value) }); done++; msg.textContent = "Shared " + done + " of " + theirs.length + "…"; }
          catch (e) { msg.textContent = e.message; break; }
        }
        route();
      } } });
      bulk.replaceChildren(el("span", { text: "Share every " + sel.value + " term with" }), who, btn, msg);
    };
    sel.addEventListener("change", () => { draw(); showBulk(); });
    draw();
    view.replaceChildren(
      namesSection(),
      el("p", { class: "lede-quiet", text: "Results from the form used before Insights, copied each night from BigQuery without names. Teachers already see these terms' averages next to their new results. Share a term to let its teacher read the full results and comments too." }),
      el("div", { class: "filters" }, [sel, bulk]),
      el("div", { class: "sheet table-wrap" }, el("table", { class: "review-t", "data-sort": "evals-earlier", "data-find": "Find a teacher or course" }, [
        el("thead", {}, el("tr", {}, ["Teacher", "Course", "Term", "Responses", "Comments", "Teacher sees it"].map((h) => el("th", { scope: "col", text: h })))),
        tbody])));
  }

  async function drawEarlierOne(hid, mine) {
    view.replaceChildren(status("", "Loading…"));
    let r;
    try { r = await api("/api/evals/review/history/" + encodeURIComponent(hid)); } catch (e) { if (mine === routeSeq) view.replaceChildren(status("error", e.message)); return; }
    if (mine !== routeSeq) return;
    setHead(r.course, r.teacher + ", " + r.term + " (earlier form)");
    const who = el("select", { id: "h-who" }, r.choices.map((c) => el("option", { value: String(c.id), text: c.name + (c.label ? " (" + c.label + ")" : "") })));
    if (r.shared_with) who.value = String(r.shared_with);
    const note = el("textarea", { rows: "2", maxlength: "2000", id: "h-note", value: r.note || "", placeholder: "Optional: a note the teacher sees with the results" });
    const msg = el("p", { class: "status", role: "status" });
    const share = el("button", { type: "button", class: "control primary", text: r.shared_with ? "Update" : "Share", on: { click: async () => {
      try { await api("/api/evals/review/history/" + hid + "/share", { teacher_id: Number(who.value), note: note.value }); route(); }
      catch (e) { msg.textContent = e.message; msg.className = "status error"; }
    } } });
    const stop = r.shared_with ? el("button", { type: "button", class: "control quiet", text: "Stop sharing", on: { click: async () => {
      await api("/api/evals/review/history/" + hid + "/share", { teacher_id: null }); route();
    } } }) : null;
    const box = el("section", { class: "sheet pad decision" + (r.shared_with ? " shared" : "") }, [
      el("h2", { class: "sheet-h", text: r.shared_with ? "Shared with " + r.shared_with_name + " by " + r.shared_by + ", " + when(r.shared_at) : "Not shared with the teacher" }),
      el("p", { class: "muted", text: "Choose the teacher in Canvas these results belong to: BigQuery only has a first name (" + r.teacher + "). They'll see the numbers and the comments you don't hide, without names." }),
      el("div", { class: "row wrap" }, [el("div", { class: "field" }, [el("label", { for: "h-who", text: "Teacher" }), who])]),
      el("div", { class: "field" }, [el("label", { for: "h-note", text: "Note to the teacher" }), note]),
      el("div", { class: "row wrap" }, [share, stop, msg].filter(Boolean)),
    ]);
    view.replaceChildren(el("p", { class: "back" }, el("a", { href: "#earlier", text: "Earlier terms" })), box,
      ...resultsView(r, { reviewer: true, history: hid }));
  }

  async function drawResults(wid, mine) {
    view.replaceChildren(status("", "Loading your results…"));
    let r;
    try { r = await api("/api/evals/results/" + encodeURIComponent(wid)); } catch (e) { if (mine === routeSeq) view.replaceChildren(status("error", e.message)); return; }
    if (mine !== routeSeq) return;
    setHead(r.course, r.term + ", your results");
    view.replaceChildren(el("p", { class: "back" }, el("a", { href: "#", text: "All your courses" })),
      el("p", { class: "lede-quiet", text: "What your students said, without names. Comments are in no particular order, and each question's are shuffled separately." }),
      ...resultsView(r, {}));
  }

  // --- Reviewers ------------------------------------------------------------------------

  let reviewTerm = "";

  async function drawReview(mine) {
    setHead("Course evaluations", "Review");
    view.replaceChildren(status("", "Loading…"));
    let d;
    try { d = await api("/api/evals/review" + (reviewTerm ? "?term=" + encodeURIComponent(reviewTerm) : "")); } catch (e) { if (mine === routeSeq) view.replaceChildren(status("error", e.message)); return; }
    if (mine !== routeSeq) return;
    reviewTerm = d.term;
    const parts = [];
    const termSel = el("select", { "aria-label": "Term", "data-filter": "", on: { change: (e) => { reviewTerm = e.target.value; route(); } } }, d.terms.map((t) => el("option", { value: t.id, text: t.label + (t.status === "open" ? "" : " (closed)") })));
    termSel.value = d.term;
    const term = d.terms.find((t) => t.id === d.term);
    if (d.terms.length) $("actions").replaceChildren(termSel);
    if (!d.terms.length) { view.replaceChildren(startTermForm(d)); return; }
    const total = d.windows.reduce((a, w) => a + w.responses, 0);
    const toReview = d.windows.filter((w) => w.state === "closed" && !w.approved);
    // Courses to read and share, first.
    if (toReview.length) {
      parts.push(window.Insights.asked({ lede: "Read each closed course's results, then share them with the teacher. Every course this term is below.",
        items: toReview.map((w) => ({ title: w.course_name, sub: w.teacher_name + " · " + plural(w.responses, "response"),
          body: el("p", {}, el("a", { href: "#review/" + w.id, text: "Review and share" })) })) }));
      parts.push(window.Insights.fullHeading("Every course this term"));
    }
    parts.push(el("p", { class: "lede-quiet" }, plural(d.windows.length, "course") + " opened, " + plural(total, "response") + ". " + (toReview.length ? "" : "None waiting for review.")));
    parts.push(el("div", { class: "sheet table-wrap" }, el("table", { class: "review-t" }, [
      el("thead", {}, el("tr", {}, ["Teacher", "Course", "Status", "Responses", "Results"].map((h) => el("th", { scope: "col", text: h })))),
      el("tbody", {}, d.windows.length ? d.windows.map((w) => el("tr", {}, [
        el("td", {}, w.teacher_label ? el("a", { href: "#teacher/" + encodeURIComponent(w.teacher_label), class: "quiet-link", text: w.teacher_name }) : w.teacher_name),
        el("th", { scope: "row" }, el("a", { href: "#review/" + w.id, text: w.course_name })),
        el("td", {}, stateText(w)),
        el("td", { class: "num" }, [w.responses + (w.enrolled ? " of " + w.enrolled : ""), w.responses && w.responses < d.small_class ? el("span", { class: "pill gap", title: "Comments from very few students are easier to trace back", text: "few" }) : null]),
        el("td", {}, w.approved ? el("span", { class: "pill ok", text: "Shared" }) : w.state === "closed" ? el("span", { class: "pill waiting", text: "Ready to review" }) : el("span", { class: "muted", text: "Not yet" })),
      ])) : el("tr", {}, el("td", { colspan: "5", class: "empty", text: "No course has been opened yet. Teachers open their own from this page; you can open one for a teacher below." }))),
    ])));
    parts.push(openForTeacher(), termBox(term), startTermForm(d));
    view.replaceChildren(...parts);
  }

  // Closing a term stops all evaluations in it; ask first, on the page.
  function termBox(term) {
    if (!term) return null;
    const closing = term.status === "open";
    const msg = el("p", { class: "status", role: "status" });
    const confirmRow = el("div", { class: "row wrap", hidden: true }, [
      el("span", { text: closing ? "Close " + term.label + "? Open evaluations stop and teachers can't open new ones." : "" }),
      el("button", { type: "button", class: "control primary", text: closing ? "Close it" : "Reopen", on: { click: async () => {
        try { await api("/api/evals/terms/" + term.id + "/status", { status: closing ? "closed" : "open" }); base = await api("/api/evals"); route(); }
        catch (e) { msg.textContent = e.message; msg.className = "status error"; }
      } } }),
      el("button", { type: "button", class: "control quiet", text: "Keep it open", on: { click: () => { confirmRow.hidden = true; ask.hidden = false; } } }),
    ]);
    const ask = el("button", { type: "button", class: "control", text: closing ? "Close " + term.label : "Reopen " + term.label, on: { click: () => {
      if (!closing) return confirmRow.querySelector(".primary").click();
      ask.hidden = true; confirmRow.hidden = false;
    } } });
    const del = el("button", { type: "button", class: "control danger-quiet", text: "Delete " + term.label + " entirely", on: { click: async () => {
      const typed = prompt("This deletes every course and every response in " + term.label + ", here and (overnight) in BigQuery. It can't be undone. Type DELETE to go ahead.");
      if (typed !== "DELETE") return;
      try { await api("/api/evals/terms/" + term.id + "/delete", {}); reviewTerm = ""; base = await api("/api/evals"); route(); }
      catch (e) { msg.textContent = e.message; msg.className = "status error"; }
    } } });
    return el("details", { class: "sheet pad" }, [el("summary", { class: "sheet-h", text: closing ? "Close or delete this term" : "This term is closed" }),
      el("p", { class: "muted", text: closing ? "When the term's evaluations are done. Results stay; you can still share them, and reopen the term later." : "Teachers can't open evaluations in it. Reopen it to let them." }),
      ask, confirmRow, msg,
      el("p", { class: "muted term-delete", text: "Started a term by mistake, or only for practice? Deleting it removes its courses and responses for good." }), del]);
  }

  function stateText(w) {
    if (w.state === "open") return el("span", { class: "live" }, [el("span", { class: "dot", "aria-hidden": "true" }), "Open until " + time(w.closes_at)]);
    if (w.state === "scheduled") return el("span", { text: "Opens " + when(w.opens_at) });
    if (w.state === "closed") return el("span", { class: "muted", text: "Closed " + when(w.closes_at) });
    return el("span", { class: "muted", text: "Not opened" });
  }

  function startTermForm(d) {
    const now = new Date();
    const first = now.getMonth() >= 6 ? now.getFullYear() : now.getFullYear() - 1;
    const year = el("input", { type: "text", id: "t-year", value: first + "-" + (first + 1), maxlength: "9" });
    const sem = el("select", { id: "t-sem" }, ["Fall", "Spring"].map((s) => el("option", { value: s, text: s })));
    sem.value = now.getMonth() >= 6 ? "Fall" : "Spring";
    const msg = el("p", { class: "status", role: "status" });
    const btn = el("button", { type: "button", class: "control primary", text: "Start", on: { click: async () => {
      try { const out = await api("/api/evals/terms", { school_year: year.value, semester: sem.value }); reviewTerm = out.id; base = await api("/api/evals"); route(); }
      catch (e) { msg.textContent = e.message; msg.className = "status error"; }
    } } });
    const box = el("details", { class: "sheet pad start-term" }, [el("summary", { class: "sheet-h", text: "Start a term" }),
      el("p", { class: "muted", text: "Starting a term lets teachers open evaluations for their courses. It uses the questions as they are now (see Questions); later changes apply to the next term." }),
      el("div", { class: "row wrap" }, [el("div", { class: "field" }, [el("label", { for: "t-year", text: "School year" }), year]),
        el("div", { class: "field" }, [el("label", { for: "t-sem", text: "Semester" }), sem]), btn]), msg]);
    if (!d.terms.length) box.open = true;
    return box;
  }

  function openForTeacher() {
    const box = el("details", { class: "sheet pad" }, [el("summary", { class: "sheet-h", text: "Open a course for a teacher" })]);
    let loaded = false;
    box.addEventListener("toggle", async () => {
      if (!box.open || loaded) return;
      loaded = true;
      const holder = el("div", {}, status("", "Reading courses from Canvas…"));
      box.append(holder);
      try {
        const d = await api("/api/evals/review/courses");
        const course = el("select", { "aria-label": "Course" }, d.courses.flatMap((c) => c.teachers.map((t) => el("option", { value: c.id + ":" + t.id, text: c.name + ", " + t.name }))));
        const mins = el("select", { "aria-label": "How long" }, [20, 45, 70, 90].map((m) => el("option", { value: String(m), text: m + " minutes" })));
        const at = el("input", { type: "datetime-local", "aria-label": "When (empty: now)" });
        const msg = el("p", { class: "status", role: "status" });
        // A course with more than one Canvas section can be opened for one of them.
        const section = el("select", { "aria-label": "Which section", hidden: true });
        const showSections = async () => {
          const cid = Number(course.value.split(":")[0]);
          section.hidden = true;
          if (!(cid in sectionsBy)) {
            sectionsBy[cid] = [];
            try { sectionsBy[cid] = (await api("/api/evals/courses/" + cid + "/sections")).sections || []; } catch (e) { /* whole course only */ }
          }
          if (Number(course.value.split(":")[0]) !== cid) return;
          const secs = sectionsBy[cid];
          section.replaceChildren(el("option", { value: "", text: "All sections" }), ...secs.map((x) => el("option", { value: String(x.id), text: x.name })));
          section.hidden = secs.length < 2;
        };
        course.addEventListener("change", showSections);
        showSections();
        holder.replaceChildren(el("p", { class: "muted", text: "For a teacher who's away or asked you to. Leave the time empty to open it now. A course with more than one section can be opened for one section at a time." }),
          el("div", { class: "row wrap" }, [course, section, at, mins, el("button", { type: "button", class: "control", text: "Open", on: { click: async () => {
            const [cid, tid] = course.value.split(":").map(Number);
            const c = d.courses.find((x) => x.id === cid), t = c.teachers.find((x) => x.id === tid);
            const body = { teacher_id: tid, teacher_name: t.name, course_name: c.name, minutes: mins.value, start: at.value || undefined };
            if (!section.hidden && section.value) body.section_ids = [Number(section.value)];
            try { await api("/api/evals/courses/" + cid + "/open", body); route(); }
            catch (e) { msg.textContent = e.message; msg.className = "status error"; }
          } } })]), msg);
      } catch (e) { holder.replaceChildren(status("error", e.message + " Reading every course needs a Canvas admin role; teachers can always open their own.")); }
    });
    return box;
  }

  async function drawReviewWindow(wid, mine) {
    view.replaceChildren(status("", "Loading…"));
    let r;
    try { r = await api("/api/evals/review/windows/" + encodeURIComponent(wid)); } catch (e) { if (mine === routeSeq) view.replaceChildren(status("error", e.message)); return; }
    if (mine !== routeSeq) return;
    const w = r.window;
    r.enrolled = w.enrolled;
    r.course = w.course_label;
    setHead(w.course_name, w.teacher_name + ", " + r.term);
    const opts = { reviewer: true, window: wid };

    // Share with the teacher, or take it back.
    const note = el("textarea", { rows: "2", maxlength: "2000", id: "r-note", value: r.review.note || "", placeholder: "Optional: a note the teacher sees with the results" });
    const msg = el("p", { class: "status", role: "status" });
    const share = el("button", { type: "button", class: "control primary", text: w.approved ? "Update note" : "Share results with " + w.teacher_name, on: { click: async () => {
      try { await api("/api/evals/review/windows/" + wid + "/decision", { approve: true, note: note.value }); route(); } catch (e) { msg.textContent = e.message; msg.className = "status error"; }
    } } });
    const unshare = w.approved ? el("button", { type: "button", class: "control quiet", text: "Stop sharing", on: { click: async () => {
      await api("/api/evals/review/windows/" + wid + "/decision", { approve: false }); route();
    } } }) : null;
    const decision = el("section", { class: "sheet pad decision" + (w.approved ? " shared" : "") }, [
      el("h2", { class: "sheet-h", text: w.approved ? "Shared with " + w.teacher_name + " by " + w.approved_by + ", " + when(w.approved_at) : "Not shared with the teacher yet" }),
      el("p", { class: "muted", text: w.state === "open" || w.state === "scheduled" ? "It's still open; close it before sharing." : "The teacher sees the numbers and the comments you don't hide, without names, shuffled per question." + (w.responses < 5 ? " With so few responses, comments may be easy to trace to a student." : "") + (r.catchup_until ? " A make-up period is open until the end of " + lastDay(r.catchup_until) + "; answers made up after you share join these results." : "") }),
      el("div", { class: "field" }, [el("label", { for: "r-note", text: "Note to the teacher" }), note]),
      el("div", { class: "row wrap" }, [share, unshare, msg]),
    ]);

    // How it's named in BigQuery.
    const tl = el("input", { type: "text", value: w.teacher_label, "aria-label": "Teacher, as named in BigQuery" });
    const cl = el("input", { type: "text", value: w.course_label, "aria-label": "Course, as named in BigQuery" });
    const lmsg = el("span", { class: "status", role: "status" });
    const labels = el("details", { class: "sheet pad" }, [el("summary", { class: "sheet-h", text: "In BigQuery as: " + w.teacher_label + ", " + w.course_label }),
      el("p", { class: "muted", text: "The teacher and course columns, so these responses line up with earlier years. Remembered for this teacher and course next time." }),
      el("div", { class: "row wrap" }, [tl, cl, el("button", { type: "button", class: "control", text: "Save", on: { click: async () => {
        try { await api("/api/evals/review/windows/" + wid + "/labels", { teacher_label: tl.value, course_label: cl.value }); lmsg.textContent = "Saved."; } catch (e) { lmsg.textContent = e.message; }
      } } }), lmsg])]);

    const dmsg = el("p", { class: "status", role: "status" });
    const danger = el("details", { class: "sheet pad danger-zone" }, [el("summary", { class: "sheet-h", text: "Delete this course's evaluation" }),
      el("p", { class: "muted", text: "For a test run or a course opened by mistake. Deletes every response (" + w.responses + ") here and, overnight, from BigQuery. The teacher can open it again. This can't be undone." }),
      el("button", { type: "button", class: "control danger", text: "Delete " + plural(w.responses, "response") + " and this evaluation", on: { click: async (e) => {
        if (!confirm("Delete " + w.course_name + "'s evaluation and " + plural(w.responses, "response") + " for good?")) return;
        e.target.disabled = true;
        try { await api("/api/evals/review/windows/" + wid + "/delete", {}); location.hash = "#review"; }
        catch (err) { e.target.disabled = false; dmsg.textContent = err.message; dmsg.className = "status error"; }
      } } }), dmsg]);
    view.replaceChildren(...[el("p", { class: "back" }, el("a", { href: "#review", text: "All courses" })), decision, labels,
      ...resultsView(r, opts), responsesBlock(r, wid), revealLog(r), danger].filter(Boolean));
  }

  function responsesBlock(r, wid) {
    const scale = r.form.scale;
    const qtext = {};
    r.form.sections.forEach((s) => s.questions.forEach((q) => { qtext[q.key] = { q: q.text, s: s.title }; }));
    const ctext = {};
    r.form.sections.forEach((s) => { if (s.comment_key) ctext[s.comment_key] = s.comment_label; });
    (r.form.open || []).forEach((o) => { ctext[o.key] = o.label; });
    return el("section", { class: "sheet pad" }, [
      el("h2", { class: "sheet-h", text: "Each response" }),
      el("p", { class: "muted", text: "Without names. Reveal one only when you need to follow up with a student; it's logged with your reason." }),
      el("ol", { class: "resp-list" }, r.responses.map((x) => {
        const who = el("span", { class: "who" });
        const reason = el("input", { type: "text", maxlength: "300", placeholder: "Why you need the name", "aria-label": "Why you need the name" });
        const rev = el("details", { class: "reveal" }, [el("summary", { text: "Reveal name" }), el("div", { class: "row wrap" }, [reason,
          el("button", { type: "button", class: "control", text: "Reveal", on: { click: async () => {
            try { const out = await api("/api/evals/review/windows/" + wid + "/reveal", { response: x.response, reason: reason.value }); who.textContent = out.name + " (" + out.email + ")"; rev.open = false; }
            catch (e) { who.textContent = e.message; }
          } } })])]);
        return el("li", { id: "resp-" + x.response }, [
          el("div", { class: "resp-h" }, [el("strong", { text: "Response " + x.response.slice(1, 5) }), el("span", { class: "muted", text: when(x.submitted_at) }), who, rev]),
          el("div", { class: "dots", "aria-label": "Answers" }, Object.entries(x.answers).map(([k, v]) => el("span", { class: "sw " + tone(scale.indexOf(v), scale.length), title: (qtext[k] ? qtext[k].s + ": " + qtext[k].q : k) + " — " + v }))),
          ...Object.entries(x.comments).map(([k, c]) => el("p", { class: "resp-c" + (c.hidden ? " hidden-c" : "") }, [el("span", { class: "muted", text: (ctext[k] || k) + " " }), c.text])),
        ]);
      })),
    ]);
  }

  function revealLog(r) {
    if (!r.reveals.length) return null;
    return el("details", { class: "sheet pad" }, [el("summary", { class: "sheet-h", text: "Names revealed (" + r.reveals.length + ")" }),
      el("ul", { class: "plain" }, r.reveals.map((x) => el("li", { text: when(x.at) + ": " + x.by + " revealed response " + x.response.slice(1, 5) + ". " + x.reason })))]);
  }

  async function drawComments(mine) {
    setHead("Every comment", "Course evaluations");
    if (!reviewTerm && base.terms.length) reviewTerm = base.terms[0].id;
    if (!reviewTerm) { view.replaceChildren(status("", "No term has started yet.")); return; }
    view.replaceChildren(status("", "Loading…"));
    let d;
    try { d = await api("/api/evals/review/comments?term=" + encodeURIComponent(reviewTerm)); } catch (e) { if (mine === routeSeq) view.replaceChildren(status("error", e.message)); return; }
    if (mine !== routeSeq) return;
    const termSel = el("select", { "aria-label": "Term", "data-filter": "", on: { change: (e) => { reviewTerm = e.target.value; route(); } } }, base.terms.map((t) => el("option", { value: t.id, text: t.label })));
    termSel.value = reviewTerm;
    $("actions").replaceChildren(termSel);
    const teachers = [...new Set(d.comments.map((c) => c.teacher))].sort();
    const qs = Object.entries(d.questions);
    const f = { teacher: "", key: "", q: "" };
    const tSel = el("select", { "aria-label": "Teacher" }, [el("option", { value: "", text: "Every teacher" }), ...teachers.map((t) => el("option", { value: t, text: t }))]);
    const qSel = el("select", { "aria-label": "Question" }, [el("option", { value: "", text: "Every question" }), ...qs.map(([k, l]) => el("option", { value: k, text: l.length > 60 ? l.slice(0, 57) + "…" : l }))]);
    const search = el("input", { type: "search", placeholder: "Search comments", "aria-label": "Search comments" });
    const list = el("ul", { class: "feed" });
    const count = el("p", { class: "muted", role: "status" });
    const draw = () => {
      const rows = d.comments.filter((c) => (!f.teacher || c.teacher === f.teacher) && (!f.key || c.key === f.key) && (!f.q || c.text.toLowerCase().includes(f.q.toLowerCase())));
      count.textContent = plural(rows.length, "comment");
      list.replaceChildren(...rows.slice(0, 400).map((c) => el("li", { class: c.hidden ? "hidden-c" : "" }, [
        el("p", { class: "feed-meta" }, [el("a", { href: "#review/" + c.window, text: c.teacher + ", " + c.course }), el("span", { class: "muted", text: " " + (d.questions[c.key] || c.question) })]),
        el("p", { text: c.text }),
      ])));
    };
    tSel.addEventListener("change", () => { f.teacher = tSel.value; draw(); });
    qSel.addEventListener("change", () => { f.key = qSel.value; draw(); });
    search.addEventListener("input", () => { f.q = search.value; draw(); });
    draw();
    view.replaceChildren(el("div", { class: "filters" }, [tSel, qSel, search]), count, el("div", { class: "sheet pad" }, list));
  }

  async function drawQuestions(mine) {
    setHead("Questions", "Course evaluations");
    view.replaceChildren(status("", "Loading…"));
    let d;
    try { d = await api("/api/evals/form"); } catch (e) { if (mine === routeSeq) view.replaceChildren(status("error", e.message)); return; }
    if (mine !== routeSeq) return;
    const form = JSON.parse(JSON.stringify(d.form));
    const msg = el("p", { class: "status", role: "status" });
    const holder = el("div");
    const draw = () => {
      holder.replaceChildren(
        el("section", { class: "sheet pad" }, [el("h2", { class: "sheet-h", text: "Introduction" }),
          el("textarea", { rows: "5", maxlength: "3000", "aria-label": "Introduction", value: form.intro, on: { input: (e) => { form.intro = e.target.value; } } })]),
        el("section", { class: "sheet pad" }, [el("h2", { class: "sheet-h", text: "Scale" }),
          el("p", { class: "muted", text: "Lowest first. Changing the scale makes new answers hard to compare with earlier years." }),
          el("div", { class: "row wrap" }, form.scale.map((s, i) => el("input", { type: "text", value: s, "aria-label": "Scale point " + (i + 1), class: "scale-in", on: { input: (e) => { form.scale[i] = e.target.value; } } }))),
          el("p", { class: "muted" }, ["A section's comment is required when any answer is in the lowest ",
            (() => { const s = el("select", { "aria-label": "How many of the lowest answers require a comment", on: { change: (e) => { form.comment_required_at_or_below = Number(e.target.value); } } }, [0, 1, 2, 3].map((n) => el("option", { value: String(n), text: String(n) }))); s.value = String(form.comment_required_at_or_below || 0); return s; })(),
            " points of the scale."])]),
        ...form.sections.map((s, si) => el("section", { class: "sheet pad qsec" }, [
          el("div", { class: "row" }, [el("input", { type: "text", class: "sec-title", value: s.title, "aria-label": "Section title", on: { input: (e) => { s.title = e.target.value; } } }),
            el("button", { type: "button", class: "control quiet", text: "Up", disabled: si === 0, on: { click: () => { form.sections.splice(si - 1, 0, form.sections.splice(si, 1)[0]); draw(); } } }),
            el("button", { type: "button", class: "control quiet danger-t", text: "Remove section", on: { click: () => { form.sections.splice(si, 1); draw(); } } })]),
          el("ol", { class: "q-edit" }, s.questions.map((q, qi) => el("li", {}, [
            el("input", { type: "text", value: q.text, "aria-label": "Statement", on: { input: (e) => { q.text = e.target.value; } } }),
            el("span", { class: "key", title: "BigQuery column", text: q.key || "new" }),
            el("button", { type: "button", class: "control quiet", text: "Remove", on: { click: () => { s.questions.splice(qi, 1); draw(); } } }),
          ]))),
          el("p", {}, el("button", { type: "button", class: "control", text: "Add a statement", on: { click: () => { s.questions.push({ key: "", text: "" }); draw(); } } })),
          el("div", { class: "field" }, [el("label", { text: "Comment question (empty: none)" }),
            el("input", { type: "text", value: s.comment_label || "", "aria-label": "Comment question for " + (s.title || "this section"), on: { input: (e) => { s.comment_label = e.target.value; } } })]),
        ])),
        el("p", {}, el("button", { type: "button", class: "control", text: "Add a section", on: { click: () => { form.sections.push({ title: "", questions: [{ key: "", text: "" }], comment_label: "" }); draw(); } } })),
        el("section", { class: "sheet pad" }, [el("h2", { class: "sheet-h", text: "Open questions" }),
          el("ol", { class: "q-edit" }, (form.open || []).map((o, oi) => el("li", {}, [
            el("input", { type: "text", value: o.label, "aria-label": "Question", on: { input: (e) => { o.label = e.target.value; } } }),
            el("label", { class: "check" }, [el("input", { type: "checkbox", checked: o.required, on: { change: (e) => { o.required = e.target.checked; } } }), " Required"]),
            el("span", { class: "key", text: o.key || "new" }),
            el("button", { type: "button", class: "control quiet", text: "Remove", on: { click: () => { form.open.splice(oi, 1); draw(); } } }),
          ]))),
          el("p", {}, el("button", { type: "button", class: "control", text: "Add a question", on: { click: () => { form.open = form.open || []; form.open.push({ key: "", label: "", required: false }); draw(); } } }))]),
      );
    };
    draw();
    const save = el("button", { type: "button", class: "control primary", text: "Save questions", on: { click: async () => {
      msg.textContent = "Saving…"; msg.className = "status";
      try { const out = await api("/api/evals/form", { form }); Object.assign(form, out.form); draw(); msg.textContent = "Saved. Terms you start from now on use these."; msg.className = "status ok"; }
      catch (e) { msg.textContent = e.message; msg.className = "status error"; }
    } } });
    view.replaceChildren(
      el("p", { class: "lede-quiet", text: "These are the questions for the next term you start. A term that has started keeps its own questions, so results stay comparable. Rewording a statement keeps its BigQuery column (and its history); a new statement gets a new column." }),
      holder, el("div", { class: "save-bar" }, [save, msg]));
  }

  // --- Page --------------------------------------------------------------------------

  async function route() {
    const mine = ++routeSeq;
    clearInterval(poll);
    const h = location.hash.slice(1);
    const tabs = [];
    if (base.to_answer.length || base.answered.length || base.teaching.length || base.results.length || !base.me.reviewer) tabs.push(["", base.teaching.length ? "My courses" : "Evaluate"]);
    if (base.me.reviewer) tabs.push(["review", "Review"], ["missing", "Not done yet"], ["faculty", "Faculty"], ["teachers", "Teachers"], ["comments", "Comments"], ["earlier", "Earlier terms"], ["questions", "Questions"]);
    const cur = h.startsWith("review") ? "review" : h.startsWith("earlier") ? "earlier" : h.startsWith("teacher") ? "teachers" : h.startsWith("answer") || h.startsWith("results") || h.startsWith("past") ? "" : (tabs.find((t) => t[0] === h) || tabs[0])[0];
    nav.replaceChildren(...tabs.map(([k, t]) => el("a", { href: "#" + k, "aria-current": k === cur ? "page" : null, text: t })));
    nav.hidden = tabs.length < 2;
    $("loading").hidden = true;
    view.hidden = false;
    if (h.startsWith("answer/")) return drawAnswer(h.slice(7), mine);
    if (h.startsWith("results/")) return drawResults(h.slice(8), mine);
    if (h.startsWith("past/")) return drawPast(h.slice(5), mine);
    if (h.startsWith("earlier/") && base.me.reviewer) return drawEarlierOne(h.slice(8), mine);
    if (cur === "earlier" && base.me.reviewer) return drawEarlier(mine);
    if (h.startsWith("teacher/") && base.me.reviewer) return drawTeacher(decodeURIComponent(h.slice(8)), mine);
    if (cur === "teachers" && base.me.reviewer) return drawTeachers(mine);
    if (cur === "faculty" && base.me.reviewer) return drawFaculty(mine);
    if (cur === "missing" && base.me.reviewer) return drawMissing(mine);
    if (h.startsWith("review/") && base.me.reviewer) return drawReviewWindow(h.slice(7), mine);
    if (cur === "review" && base.me.reviewer) return drawReview(mine);
    if (cur === "comments" && base.me.reviewer) return drawComments(mine);
    if (cur === "questions" && base.me.reviewer) return drawQuestions(mine);
    setHead("Course evaluations", SCHOOL);
    const box = el("div");
    drawStudentHome(box);
    drawTeaching(box);
    drawMyResults(box);
    if (!box.childNodes.length) box.append(status("", base.me.reviewer ? "Nothing of your own here. See Review." : "Nothing here right now."));
    view.replaceChildren(box);
    // Keep the "answered" counts fresh while one of your courses is open.
    if (base.teaching.some((c) => c.window && c.window.state === "open")) {
      poll = setInterval(async () => { try { base = await api("/api/evals", undefined, { quiet: true }); if (location.hash.slice(1) === "") route(); } catch (e) { /* try again next time */ } }, 20000);
    }
  }

  window.addEventListener("hashchange", () => { if (base) route(); });
  // While the page is open, the list keeps itself current (common.js live).
  window.Insights.liveData("/api/evals", () => base, (d) => { if (!base) return; base = d; return route(); });
  window.Insights.cached("/api/evals", 30000, (d) => { base = d; if (location.hash.slice(1) === "") route(); }).then((out) => { base = out; route(); })
    .catch((e) => { $("status").textContent = e.message; $("status").className = "status error"; });
})();
