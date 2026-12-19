// Academic support: Extra Accountability Procedures plans, started by the
// academic support team and tracked with check-ins until the student is
// back on track.
(function () {
  "use strict";

  const I = window.Insights;
  const { el, status, plural, api, busy, day, shortDate, field, asked, fullHeading } = I;
  const $ = (id) => document.getElementById(id);
  const view = $("view");
  const nav = $("views");
  const SCHOOL = $("kicker").textContent;
  let base = null;
  let routeSeq = 0;
  let flash = "";

  const OWNERS = { student: "Student", teacher: "Teachers", advisor: "Advisor", team: "Support team" };
  function setHead(t, k) { $("title").textContent = t; $("kicker").textContent = k || SCHOOL; }
  function flashNode() { if (!flash) return null; const n = status("ok", flash); flash = ""; return n; }
  function todayIso() { return new Date().toLocaleDateString("en-CA"); }
  function addDays(iso, n) { const [y, m, d] = iso.split("-").map(Number); return new Date(Date.UTC(y, m - 1, d + n)).toISOString().slice(0, 10); }
  function statusPill(s) { return el("span", { class: "state eap-" + s, text: base.statuses[s] || s }); }
  function kindTag(k) { return el("span", { class: "kind-tag eapk-" + k, text: k === "warning" ? "Academic Warning" : k === "dca" ? "DCA" : "EAP" }); }

  // A small line of the last check-ins: missing work and low scores.
  function trend(points) {
    const pts = (points || []).filter(Boolean);
    if (!pts.length) return el("span", { class: "muted small", text: "No check-ins yet" });
    return el("span", { class: "eap-trend" }, pts.map((p, i) => el("span", { class: "eap-trend-pt", title: shortDate(p.at) + ": " + p.missing + " missing, " + p.late + " late, " + p.low + " low" }, [
      el("strong", { text: String(p.missing + p.late) }), i < pts.length - 1 ? el("span", { class: "muted", text: " → " }) : null])));
  }

  function caseRow(c, extra) {
    const late = c.next_checkin && c.next_checkin <= todayIso() && c.status !== "closed";
    return el("tr", {}, [
      el("th", { scope: "row" }, [el("a", { href: "#case/" + c.id, text: c.student_name }), c.class_of ? el("span", { class: "muted", text: "Class of " + c.class_of }) : null]),
      el("td", {}, [kindTag(c.kind), " ", statusPill(c.status)]),
      el("td", { class: "small", text: c.reasons.join("; ") }),
      el("td", { class: "small" }, [c.actions ? c.actions_done + " of " + c.actions + " done" : "No actions yet", c.confirmed ? null : el("span", { class: "muted", text: " · not confirmed" })]),
      el("td", {}, trend(c.trend)),
      el("td", { class: "when" + (late ? " hot" : ""), "data-sort-value": c.next_checkin || "", text: c.next_checkin ? day(c.next_checkin) : "" }),
      extra || null,
    ]);
  }
  function caseTable(rows, empty) {
    if (!rows.length) return el("p", { class: "empty", text: empty });
    return el("div", { class: "table-wrap" }, el("table", { class: "eap-t", "data-sort": "eap-plans" }, [
      el("thead", {}, el("tr", {}, ["Student", "Plan", "Why", "Actions", "Late + missing at check\u2011ins", "Next check\u2011in"].map((t, i) => el("th", { scope: "col", text: t, "data-nosort": i === 4 ? "" : null })))),
      el("tbody", {}, rows.map((c) => caseRow(c)))]));
  }

  const listState = { show: "active", q: "" };
  function drawAll() {
    setHead("Academic support", "Extra Accountability Procedures");
    const q = el("input", { type: "search", placeholder: "Find a student", "aria-label": "Find a student", value: listState.q });
    const show = el("select", { "aria-label": "Show" }, [["active", "Open and monitoring"], ["due", "Check-in due"], ["closed", "Closed"], ["all", "All plans"]].map(([v, t]) => el("option", { value: v, text: t })));
    show.value = listState.show;
    const box = el("div");
    const draw = () => {
      listState.q = q.value; listState.show = show.value;
      const t = q.value.trim().toLowerCase();
      const rows = base.all.filter((c) => (listState.show === "all" || (listState.show === "closed" ? c.status === "closed" : c.status !== "closed"))
        && (listState.show !== "due" || (c.next_checkin && c.next_checkin <= todayIso()))
        && (!t || c.student_name.toLowerCase().includes(t)));
      box.replaceChildren(el("p", { class: "req-count", text: plural(rows.length, "plan") }), caseTable(rows, base.all.length ? "Nothing matches." : "No plans yet. Start one after the EAP meeting is set."));
    };
    q.addEventListener("input", draw); show.addEventListener("change", draw);
    const open = base.all.filter((c) => c.status !== "closed");
    const due = open.filter((c) => c.next_checkin && c.next_checkin <= todayIso());
    view.replaceChildren(...[flashNode(),
      el("div", { class: "figures" }, [fig(String(open.filter((c) => c.status === "open").length), "open"), fig(String(open.filter((c) => c.status === "monitoring").length), "monitoring"),
        fig(String(open.filter((c) => c.kind === "warning").length), "on Academic Warning"), fig(String(due.length), "check-ins due")]),
      el("div", { class: "actions-bar" }, el("a", { class: "control primary", href: "#new", text: "Start a plan" })),
      el("section", { class: "sheet" }, [el("div", { class: "tools req-tools" }, [el("div", { class: "search" }, q), show]), box]),
    ].filter(Boolean));
    draw();
  }
  function fig(v, l) { return el("div", { class: "figure" }, [el("span", { class: "value", text: v }), el("span", { class: "label", text: l })]); }

  function drawNew() {
    setHead("Start a support plan", "Extra Accountability Procedures");
    let student = null;
    const kindName = "k" + Math.random().toString(36).slice(2);
    const kinds = Object.entries(base.kinds).map(([v, t]) => ({ v, input: el("input", { type: "radio", name: kindName, value: v, checked: v === "eap" }), t }));
    const reasons = Object.entries(base.reasons).map(([v, t]) => ({ v, input: el("input", { type: "checkbox", value: v }), t }));
    const note = el("textarea", { rows: "3", maxlength: "2000", placeholder: "What prompted it, e.g. absences in the last three weeks, or which grades." });
    const period = el("input", { type: "text", maxlength: "80", placeholder: "e.g. Fall quarter" });
    const course = el("input", { type: "text", maxlength: "200", placeholder: "e.g. Geometry, D+" });
    const meeting = el("input", { type: "date" });
    const next = el("input", { type: "date", value: addDays(todayIso(), 14) });
    const snap = el("input", { type: "checkbox", checked: true });
    const search = el("input", { type: "search", placeholder: "Type a student's name", autocomplete: "off" });
    const results = el("ul", { class: "people-results", role: "listbox", "aria-label": "Matching students" });
    const chosen = el("div", { class: "chosen-student" });
    const msg = el("div", { "aria-live": "polite" });
    const go = el("button", { type: "submit", class: "control primary", text: "Start the plan" });
    const periodField = field("Grading period", period), courseField = field("Course and grade", course);
    const sync = () => { const k = (kinds.find((x) => x.input.checked) || kinds[0]).v; periodField.hidden = k !== "warning"; courseField.hidden = k !== "dca"; };
    kinds.forEach((k) => k.input.addEventListener("change", sync));
    let seq = 0, timer = null;
    search.addEventListener("input", () => {
      clearTimeout(timer);
      timer = setTimeout(async () => {
        const mine = ++seq; const qv = search.value.trim();
        if (qv.length < 2) return results.replaceChildren();
        try {
          const out = await api("/api/eap/students?q=" + encodeURIComponent(qv));
          if (mine !== seq) return;
          results.replaceChildren(...(out.students.length ? out.students.map((s) => el("li", {}, el("button", { type: "button", class: "person", on: { click: () => {
            student = s; results.replaceChildren(); search.value = ""; search.hidden = true;
            chosen.replaceChildren(el("strong", { text: s.name }), el("span", { class: "muted", text: " " + (s.email || "") }),
              el("button", { type: "button", class: "control quiet", text: "Change", on: { click: () => { student = null; chosen.replaceChildren(); search.hidden = false; search.focus(); } } }));
          } } }, [s.name, el("span", { class: "muted", text: " " + (s.email || "") })]))) : [el("li", { class: "muted", text: "No current student by that name." })]));
        } catch (e) { results.replaceChildren(el("li", { class: "error", text: e.message })); }
      }, 250);
    });
    const form = el("form", { class: "sheet pad req-form", novalidate: true }, [
      el("div", { class: "field" }, [el("label", { text: "Student" }), chosen, search, results]),
      el("fieldset", { class: "field" }, [el("legend", { text: "Kind of plan" }), el("div", { class: "checks stacked" }, kinds.map((k) => el("label", { class: "check" }, [k.input, " " + k.t])))]),
      el("fieldset", { class: "field" }, [el("legend", { text: "Why (from the handbook)" }), el("div", { class: "checks stacked" }, reasons.map((r) => el("label", { class: "check" }, [r.input, " " + r.t])))]),
      el("div", { class: "form-grid" }, [periodField, courseField, field("Meeting", meeting), field("First check-in", next)]),
      field("Notes", note, "The team and the student's advisor see this."),
      el("label", { class: "check" }, [snap, " Read the student's grades and late, missing and low work from Canvas now, as a starting point"]),
      el("div", { class: "form-foot" }, [el("a", { href: "#all", class: "control quiet", text: "Back" }), go]), msg,
    ]);
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const why = reasons.filter((r) => r.input.checked).map((r) => r.v);
      if (!student || !why.length) return msg.replaceChildren(status("error", (!student ? "Choose a student. " : "") + (!why.length ? "Choose at least one reason." : "")));
      const done = busy(go, snap.checked ? "Reading Canvas…" : "Starting…");
      try {
        const out = await api("/api/eap/cases", { student_id: student.id, student_name: student.name, student_email: student.email || "",
          kind: (kinds.find((x) => x.input.checked) || kinds[0]).v, reasons: why, reason_note: note.value, period: period.value, course: course.value,
          meeting_date: meeting.value, next_checkin: next.value, snapshot: snap.checked });
        base = await api("/api/eap");
        flash = "Plan started. Add the meeting notes and the actions next.";
        location.hash = "#case/" + out.id;
      } catch (err) { done(); msg.replaceChildren(status("error", err.message)); }
    });
    sync();
    view.replaceChildren(form);
    search.focus();
  }

  // --- One plan -----------------------------------------------------------------------

  async function drawCase(id, mine, given) {
    let c = given;
    if (!c) {
      view.replaceChildren(status("", "Loading the plan…"));
      try { c = await api("/api/eap/cases/" + encodeURIComponent(id)); } catch (e) { if (mine === routeSeq) view.replaceChildren(status("error", e.message)); return; }
      if (mine !== routeSeq) return;
    }
    const redraw = (next) => I.keepScroll(() => drawCase(id, routeSeq, next));
    const t = c.relation === "team", stu = c.relation === "student";
    setHead(stu ? "Your support plan" : c.student_name, c.kind_label + " · started " + shortDate(c.opened_at) + (c.advisor && !stu ? " · Advisor: " + c.advisor : ""));
    const parts = [];
    const back = { team: "#all", advisor: "#advising", teacher: (base.input || []).some((x) => x.id === c.id) ? "#input" : "#teaching" }[c.relation];
    if (back) parts.push(el("p", { class: "back" }, [el("a", { href: back, text: "← Academic support" }), el("span", { class: "sep", "aria-hidden": "true", text: " · " }), el("a", { href: "/students#" + c.student_id, text: "Profile" })]));
    const f = flashNode(); if (f) parts.push(f);
    parts.push(el("div", { class: "eap-head" }, [kindTag(c.kind), statusPill(c.status), c.confirmed_by ? el("span", { class: "muted small", text: "Confirmed by " + c.confirmed_by + ", " + shortDate(c.confirmed_at) }) : el("span", { class: "muted small", text: "Not confirmed yet" })]));
    parts.push(el("section", { class: "sheet pad" }, [el("h2", { class: "sheet-h", text: "Why" }), el("ul", {}, c.reasons.map((r) => el("li", { text: r }))),
      c.reason_note ? el("p", { class: "answer-text", text: c.reason_note }) : null,
      c.period ? el("p", { class: "muted", text: "Grading period: " + c.period }) : null, c.course ? el("p", { class: "muted", text: "Course: " + c.course }) : null]));
    const seesAll = !!c.checkins && !stu;  // the team, the advisor, and (unless the school says otherwise) teachers
    // What this person is asked to do comes first, apart from the plan itself.
    if (!t) parts.splice(f ? 2 : 1, 0, askedCard(c, redraw));
    if (c.relation === "teacher" && !seesAll) { view.replaceChildren(...parts.filter(Boolean)); return; }
    const intro = { teacher: "You teach " + c.student_name + ", so you can read their whole plan. Add a quick note in Notes when something happens: they came to office hours, caught up on work, or you're worried.",
      advisor: "You advise " + c.student_name + ". Here's their whole plan, to read.",
      student: "This is your plan for getting back on track, worked out with your advisor and the academic support team. It has your steps, where to get help, and when you'll check in." }[c.relation];
    if (!t) parts.push(fullHeading(stu ? "Your whole plan" : "The full plan", intro));
    if (t && !c.shared_with_student) parts.splice(1, 0, el("p", { class: "note-bar", text: c.student_name + " can't see this plan yet. Share it from Team, at the bottom, once you've met with them." }));
    // The head (kind, status, why) belongs with the plan, below the asks.
    if (!t) { const head = parts.splice(parts.findIndex((x) => x && x.classList && x.classList.contains("eap-head")), 2); parts.push(...head); }
    parts.push(actionsCard(c, redraw));
    parts.push(timesCard(c, redraw));
    if (!stu) parts.push(reflectionCard(c, redraw));
    if (stu) parts.push(studentCheckins(c));
    if (!stu) {
      parts.push(notesCard(c, redraw));
      parts.push(meetingCard(c, redraw));
      parts.push(checkinCard(c, redraw));
      parts.push(inputCard(c, redraw));
    }
    if (t) parts.push(familyCard(c, redraw), teamCard(c, redraw));
    view.replaceChildren(...parts.filter(Boolean));
  }

  function saveCase(c, body, redraw, msg) {
    if (msg) { msg.textContent = "Saving…"; msg.className = "status"; }
    return api("/api/eap/cases/" + c.id, body).then((out) => { redraw(out); }).catch((e) => { if (msg) { msg.textContent = e.message; msg.className = "status error"; } });
  }

  function actionsCard(c, redraw) {
    const t = c.relation === "team";
    const msg = el("p", { class: "status", role: "status" });
    const list = c.actions.map((a) => Object.assign({}, a));
    const procs = new Set(c.procedures);
    const box = el("div");
    function draw() {
      box.replaceChildren(...[
        list.length ? el("ul", { class: "plain eap-actions" }, list.map((a, i) => {
          const mine = t;  // others tick their own steps under Asked of you
          const tick = el("input", { type: "checkbox", checked: a.done, disabled: !mine, "aria-label": "Done: " + a.text });
          tick.addEventListener("change", () => api("/api/eap/cases/" + c.id + "/actions/" + a.id, { done: tick.checked }).then(redraw).catch((e) => { tick.checked = !tick.checked; tick.closest("li").append(status("error", e.message)); }));
          const row = [tick, el("div", { class: "todo-main" }, [el("span", { class: a.done ? "is-done-text" : "", text: a.text }),
            el("span", { class: "muted small", text: OWNERS[a.owner] + (a.due ? " · by " + day(a.due) : "") + (a.done && a.done_at ? " · done " + shortDate(a.done_at) : "") })])];
          if (t) row.push(el("button", { type: "button", class: "control danger-quiet small", text: "Remove", on: { click: () => { list.splice(i, 1); draw(); dirty(); } } }));
          return el("li", { class: a.done ? "is-done" : "" }, row);
        })) : el("p", { class: "muted", text: t ? "No actions yet. Add the immediate corrective steps agreed at the meeting." : "Your team is putting the steps together." }),
      ]);
      if (t) {
        const text = el("input", { type: "text", maxlength: "500", placeholder: "e.g. Turn in the two missing labs", "aria-label": "New action" });
        const owner = el("select", { "aria-label": "Who" }, Object.entries(OWNERS).map(([v, l]) => el("option", { value: v, text: l })));
        const due = el("input", { type: "date", "aria-label": "By" });
        box.append(el("div", { class: "row wrap add-row" }, [text, owner, due, el("button", { type: "button", class: "control", text: "Add", on: { click: () => {
          if (!text.value.trim()) return text.focus();
          list.push({ text: text.value.trim(), owner: owner.value, due: due.value, done: false }); draw(); dirty();
        } } })]));
      }
    }
    const details = Object.assign({}, c.procedure_details || {});
    if (c.other_procedure && details[c.other_procedure]) details.__other = details[c.other_procedure];
    const detailBox = (p) => {
      const inp = el("input", { type: "text", maxlength: "500", class: "proc-detail", value: details[p] || "", placeholder: "When and where, e.g. Ms. Rivera: Tue & Thu 3:15–3:45, Room 204", "aria-label": "When and where: " + p });
      inp.addEventListener("input", () => { details[p] = inp.value; dirty(); });
      return inp;
    };
    const save = el("button", { type: "button", class: "control primary", text: "Save the plan", hidden: true, on: { click: () => {
      const keep = {};
      [...procs].forEach((p) => { if ((details[p] || "").trim()) keep[p] = details[p].trim(); });
      if (other.value.trim() && (details.__other || "").trim()) keep[other.value.trim()] = details.__other.trim();
      saveCase(c, { actions: list, procedures: [...procs], other_procedure: other.value, procedure_details: keep, long_term: longTerm.value }, redraw, msg);
    } } });
    const dirty = () => { save.hidden = false; msg.textContent = "Not saved yet."; msg.className = "status"; };
    const other = el("input", { type: "text", maxlength: "500", value: c.other_procedure, placeholder: "Other, recommended by the Director of Student Support", disabled: !t });
    other.addEventListener("input", dirty);
    const longTerm = el("textarea", { rows: "3", maxlength: "4000", disabled: !t, placeholder: "The longer-term plan for the causes" });
    longTerm.value = c.long_term;
    longTerm.addEventListener("input", dirty);
    draw();
    return el("section", { class: "sheet pad" }, [el("h2", { class: "sheet-h", text: "The plan" }),
      el("h3", { class: "sub-h", text: "Immediate steps" }), box,
      el("h3", { class: "sub-h", text: "Procedures" }),
      t ? el("div", { class: "checks stacked" }, base.procedures.map((p) => el("div", { class: "proc-row" }, [
        el("label", { class: "check" }, [el("input", { type: "checkbox", checked: procs.has(p), on: { change: (e) => { e.target.checked ? procs.add(p) : procs.delete(p); dirty(); } } }), " " + p]),
        detailBox(p)])))
        : (c.procedures.length || c.other_procedure ? el("ul", { class: "procs" }, [...c.procedures, c.other_procedure].filter(Boolean).map((p) => el("li", {}, [
          el("span", { text: p }), (c.procedure_details || {})[p] ? el("span", { class: "block muted", text: c.procedure_details[p] }) : null]))) : el("p", { class: "muted", text: "None set." })),
      t ? el("div", { class: "proc-row" }, [other, detailBox("__other")]) : null,
      el("h3", { class: "sub-h", text: "Longer term" }), t ? longTerm : el("p", { class: "answer-text", text: c.long_term || "Not written yet." }),
      t ? el("div", { class: "form-foot" }, save) : null, msg]);
  }

  function clock(hhmm) {
    const [h, m] = hhmm.split(":").map(Number);
    return new Date(2000, 0, 1, h, m).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
  }

  // Check-ins, office hours and tutoring at set times, on the student's calendars.
  function timesCard(c, redraw) {
    const t = c.relation === "team", stu = c.relation === "student";
    const times = (c.times || []).slice().sort((a, b) => (a.date + a.start).localeCompare(b.date + b.start));
    const today = todayIso();
    const upcoming = times.filter((x) => (x.weekly_until || x.date) >= today);
    if (!t && !upcoming.length) return null;
    const msg = el("p", { class: "status", role: "status" });
    const label = (x) => (x.kind === "other" ? x.title : base.time_kinds[x.kind]) + (x.with_name ? " with " + x.with_name : "");
    const rows = upcoming.map((x) => el("li", {}, [
      el("div", { class: "todo-main" }, [el("strong", { text: label(x) }),
        el("span", { class: "muted small", text: (x.weekly_until ? "Every " + new Date(x.date + "T12:00").toLocaleDateString(undefined, { weekday: "long" }) + " from " + day(x.date) + " to " + day(x.weekly_until) : day(x.date)) + ", " + clock(x.start) + " (" + x.minutes + " min)" + (x.where ? " · " + x.where : "") }),
        !stu ? el("span", { class: "muted small", text: [x.in_canvas ? "On their Canvas Calendar" : c.shared_with_student ? "Goes on their Canvas Calendar next time they open Insights" : "Goes on their Canvas Calendar when you share the plan",
          x.invited && x.invited.length ? "Google Calendar invite sent" : ""].filter(Boolean).join(" · ") })
          : el("span", { class: "muted small", text: x.in_canvas ? "In your Canvas Calendar" : "" })]),
      t ? el("button", { type: "button", class: "control danger-quiet small", text: "Cancel", on: { click: () => api("/api/eap/cases/" + c.id + "/times/" + x.id + "/cancel", {}).then(redraw).catch((e) => { msg.textContent = e.message; msg.className = "status error"; }) } }) : null,
    ]));
    const box = el("section", { class: "sheet pad" }, [el("h2", { class: "sheet-h", text: stu ? "Your times" : "Times" }),
      stu ? el("p", { class: "muted", text: "Where you need to be, and when. They're in your Canvas Calendar too." }) : null,
      rows.length ? el("ul", { class: "plain eap-actions" }, rows) : el("p", { class: "muted", text: "No times set. Add check-ins, office hours or tutoring the student should come to." })]);
    if (t) {
      const kind = el("select", { "aria-label": "What" }, Object.entries(base.time_kinds).map(([v, l]) => el("option", { value: v, text: l })));
      const title = el("input", { type: "text", maxlength: "120", placeholder: "What", "aria-label": "What it's for", hidden: true });
      const who = el("select", { "aria-label": "With" }, [el("option", { value: "me", text: "Me" }), el("option", { value: "other", text: "Someone else…" })]);
      const whoName = el("input", { type: "text", maxlength: "200", placeholder: "Their name", "aria-label": "With whom", hidden: true });
      const date = el("input", { type: "date", "aria-label": "Day", min: today });
      const start = el("input", { type: "time", "aria-label": "Start", step: "300" });
      const mins = el("select", { "aria-label": "How long" }, [15, 20, 30, 45, 60, 90].map((n) => el("option", { value: String(n), text: n + " min", selected: n === 30 })));
      const where = el("input", { type: "text", maxlength: "200", placeholder: "Where, e.g. Room 204", "aria-label": "Where" });
      const weekly = el("input", { type: "checkbox", "aria-label": "Every week" });
      const until = el("input", { type: "date", "aria-label": "Until", hidden: true });
      weekly.addEventListener("change", () => { until.hidden = !weekly.checked; });
      kind.addEventListener("change", () => { title.hidden = kind.value !== "other"; });
      who.addEventListener("change", () => { whoName.hidden = who.value !== "other"; });
      // The student's teachers, for office hours with one of them.
      api("/api/eap/cases/" + c.id + "/courses").then((d) => {
        const seen = new Set();
        d.courses.forEach((co) => co.teacher_ids.forEach((id, i) => {
          if (seen.has(id)) return; seen.add(id);
          who.insertBefore(el("option", { value: "t" + id, "data-name": co.teachers[i], text: co.teachers[i] + " (" + co.name + ")" }), who.lastChild);
        }));
      }).catch(() => {});
      const add = el("button", { type: "button", class: "control primary", text: "Add", on: { click: async () => {
        const body = { kind: kind.value, title: title.value, date: date.value, start: start.value, minutes: mins.value, where: where.value, weekly_until: weekly.checked ? until.value : "" };
        if (who.value === "me") body.with_me = true;
        else if (who.value === "other") body.with_name = whoName.value;
        else { body.with_id = who.value.slice(1); body.with_name = who.selectedOptions[0].dataset.name; }
        const done = busy(add, "Adding…");
        try { const out = await api("/api/eap/cases/" + c.id + "/times", body); flash = out.calendar ? "Added, and sent calendar invites." : "Added."; redraw(out); }
        catch (e) { done(); msg.textContent = e.message; msg.className = "status error"; }
      } } });
      box.append(el("h3", { class: "sub-h", text: "Add a time" }),
        el("div", { class: "row wrap add-row" }, [kind, title, el("label", { class: "wr-due" }, ["With ", who]), whoName]),
        el("div", { class: "row wrap add-row" }, [date, start, mins, where]),
        el("div", { class: "row wrap add-row" }, [el("label", { class: "check" }, [weekly, " Every week until"]), until, add]),
        el("p", { class: "muted small", text: "It goes on the student's Canvas Calendar once the plan is shared." + (base.google_calendar ? " Google Calendar invites go to you, the teacher it's with" + (base.students_hear ? " and the student" : " (and the student, once messages to students are on in Settings)") + "." : "") + " The event just says what and where, never that it's a support plan." }),
        msg);
    }
    return box;
  }

  function studentCheckins(c) {
    const cis = (c.checkins || []).filter((x) => x.snapshot || x.student_note);
    if (!cis.length && !c.next_checkin) return null;
    return el("section", { class: "sheet pad" }, [el("h2", { class: "sheet-h", text: "Check-ins" }),
      c.next_checkin ? el("p", { text: "Next check-in: " + day(c.next_checkin) }) : null,
      cis.filter((x) => x.snapshot).length > 1 ? el("p", {}, ["Late and missing work at each check-in: ", trend(cis.slice().reverse().map((x) => x.snapshot).filter(Boolean).slice(-8))]) : null,
      el("ol", { class: "plain checkins" }, cis.map((x) => el("li", {}, [
        el("p", { class: "muted small", text: shortDate(x.at) + (x.snapshot ? " · " + x.snapshot.missing + " missing, " + x.snapshot.late + " late, " + x.snapshot.low + " at C- or lower" : "") }),
        x.student_note ? el("p", { class: "answer-text", text: x.student_note }) : null])))]);
  }

  function reflectionCard(c, redraw) {
    const r = c.reflection || {};
    const canWrite = c.relation === "team";
    const ta = el("textarea", { rows: "5", maxlength: "4000", placeholder: "What's been getting in the way? What will you do differently, and what would help?" });
    ta.value = r.text || "";
    const msg = el("p", { class: "status", role: "status" });
    return el("section", { class: "sheet pad" }, [el("h2", { class: "sheet-h", text: c.relation === "student" ? "Your reflection" : "Student reflection" }),
      r.text && !canWrite ? el("p", { class: "answer-text", text: r.text }) : null,
      r.at ? el("p", { class: "muted small", text: "Written " + shortDate(r.at) + (r.by ? " by " + r.by : "") }) : (!canWrite ? el("p", { class: "muted", text: "Not written yet." }) : null),
      canWrite ? ta : null,
      canWrite ? el("div", { class: "form-foot" }, el("button", { type: "button", class: "control primary", text: r.text ? "Save changes" : "Save my reflection", on: { click: () => api("/api/eap/cases/" + c.id + "/reflection", { text: ta.value }).then(redraw).catch((e) => { msg.textContent = e.message; msg.className = "status error"; }) } })) : null, msg]);
  }

  function meetingCard(c, redraw) {
    const t = c.relation === "team";
    const m = c.meeting || {};
    if (!t) {
      // Read-only: plain text, not greyed-out form fields.
      const causeNames = (c.causes || []).map((k) => base.causes[k] || k);
      const bits = [m.date ? day(m.date) : "", m.attendees || ""].filter(Boolean).join(" · ");
      return el("section", { class: "sheet pad" }, [el("h2", { class: "sheet-h", text: "The meeting" }),
        bits ? el("p", { class: "muted small", text: bits }) : null,
        m.notes ? el("p", { class: "prose", text: m.notes }) : el("p", { class: "muted", text: "No notes from the meeting yet." }),
        causeNames.length ? el("p", {}, [el("strong", { text: "Possible causes: " }), causeNames.join(", ")]) : null]);
    }
    const date = el("input", { type: "date", value: m.date || "", disabled: !t });
    const who = el("input", { type: "text", maxlength: "500", value: m.attendees || "", placeholder: "Student, advisor, Academic Dean, Director of Student Support", disabled: !t });
    const notes = el("textarea", { rows: "4", maxlength: "4000", disabled: !t, placeholder: "What was discussed: behaviors and outcomes tracked, what's going on." });
    notes.value = m.notes || "";
    const causes = new Set(c.causes || []);
    const causeNote = el("textarea", { rows: "2", maxlength: "4000", placeholder: "Team only: anything about causes worth keeping. Keep health details out." });
    causeNote.value = c.causes_note || "";
    const msg = el("p", { class: "status", role: "status" });
    return el("section", { class: "sheet pad" }, [el("h2", { class: "sheet-h", text: "The meeting" }),
      el("div", { class: "form-grid" }, [field("Date", date), field("Who was there", who)]), field("Notes", notes),
      el("fieldset", { class: "field" }, [el("legend", { text: "Possible causes (not shown to the student)" }),
        el("div", { class: "checks" }, Object.entries(base.causes).map(([k, l]) => el("label", { class: "check" }, [el("input", { type: "checkbox", checked: causes.has(k), disabled: !t, on: { change: (e) => { e.target.checked ? causes.add(k) : causes.delete(k); } } }), " " + l])))]),
      t ? causeNote : null,
      t ? el("div", { class: "form-foot" }, el("button", { type: "button", class: "control", text: "Save the meeting", on: { click: () => saveCase(c, { meeting: { date: date.value, attendees: who.value, notes: notes.value }, causes: [...causes], causes_note: causeNote.value }, redraw, msg) } })) : null, msg]);
  }

  function snapTable(s) {
    if (!s || !s.courses) return null;
    return el("div", { class: "table-wrap" }, el("table", { class: "snap-t" }, [
      el("thead", {}, el("tr", {}, ["Course", "Grade", "Missing", "Late", "C- or lower"].map((h, i) => el("th", { scope: "col", class: i ? "num" : null, text: h })))),
      el("tbody", {}, s.courses.map((r) => el("tr", {}, [el("th", { scope: "row", text: r.name }),
        el("td", { class: "num" + (r.score !== null && r.score < base.cutoff ? " hot" : ""), text: r.score === null || r.score === undefined ? "–" : Math.round(r.score) + "%" }),
        ...["missing", "late", "low"].map((k) => el("td", { class: "num" + (r[k] ? "" : " zero"), text: r.unreadable ? "?" : String(r[k]) }))]))),
    ]));
  }

  function checkinCard(c, redraw) {
    const note = el("textarea", { rows: "2", maxlength: "4000", placeholder: "How it's going: what changed, what's next. Not shown to the student." });
    const forStudent = el("input", { type: "text", maxlength: "1000", placeholder: "Optional note the student sees, e.g. Great week: both labs in.", "aria-label": "Note for the student" });
    const next = el("input", { type: "date", value: c.next_checkin || "" });
    const snap = el("input", { type: "checkbox", checked: true });
    const msg = el("p", { class: "status", role: "status" });
    const add = el("button", { type: "button", class: "control primary", text: "Add check-in" });
    add.addEventListener("click", async () => {
      const done = busy(add, snap.checked ? "Reading Canvas…" : "Saving…");
      try { redraw(await api("/api/eap/cases/" + c.id + "/checkins", { note: note.value, student_note: forStudent.value, snapshot: snap.checked, next_checkin: next.value })); }
      catch (e) { done(); msg.textContent = e.message; msg.className = "status error"; }
    });
    const cis = c.checkins || [];
    const canAdd = c.relation === "team" || c.relation === "advisor";
    return el("section", { class: "sheet pad" }, [el("h2", { class: "sheet-h", text: "Check-ins" }),
      cis.length > 1 ? el("p", {}, ["Late and missing work at each check-in: ", trend(cis.slice().reverse().map((x) => x.snapshot).filter(Boolean).slice(-8).map((s) => s))]) : null,
      canAdd ? note : null, canAdd ? forStudent : null, canAdd ? el("div", { class: "row wrap" }, [el("label", { class: "check" }, [snap, " Read grades and missing work from Canvas"]),
        c.relation === "team" ? el("label", { class: "wr-due" }, ["Next check-in ", next]) : null, add]) : null, msg,
      !cis.length ? el("p", { class: "muted", text: "No check-ins yet." }) : null,
      el("ol", { class: "plain checkins" }, cis.map((x) => el("li", {}, [el("p", { class: "muted small", text: shortDate(x.at) + " · " + x.by + (x.snapshot ? " · " + x.snapshot.missing + " missing, " + x.snapshot.late + " late, " + x.snapshot.low + " at C- or lower" : "") }),
        x.note ? el("p", { class: "answer-text", text: x.note }) : null,
        x.student_note ? el("p", { class: "muted small", text: "For the student: " + x.student_note }) : null, x.snapshot ? el("details", {}, [el("summary", { text: "By course" }), snapTable(x.snapshot)]) : null])))]);
  }

  // --- Asked of you: each person's own part, first ---------------------------------------
  function writeBox({ value, placeholder, label, url, save, redraw }) {
    const ta = el("textarea", { rows: "4", maxlength: "4000", placeholder, "aria-label": label });
    ta.value = value || "";
    const msg = el("p", { class: "status", role: "status" });
    const btn = el("button", { type: "button", class: "control primary", text: value ? "Save changes" : save });
    btn.addEventListener("click", async () => {
      const done = busy(btn, "Saving…");
      try { flash = "Saved."; redraw(await api(url, { text: ta.value })); }
      catch (e) { done(); msg.textContent = e.message; msg.className = "status error"; }
    });
    return [ta, el("div", { class: "form-foot" }, btn), msg];
  }

  function stepList(c, steps, canTick, redraw) {
    return el("ul", { class: "plain eap-actions" }, steps.map((a) => {
      const tick = el("input", { type: "checkbox", checked: a.done, disabled: !canTick, "aria-label": "Done: " + a.text });
      tick.addEventListener("change", () => api("/api/eap/cases/" + c.id + "/actions/" + a.id, { done: tick.checked }).then(redraw)
        .catch((e) => { tick.checked = !tick.checked; tick.closest("li").append(status("error", e.message)); }));
      return el("li", { class: a.done ? "is-done" : "" }, [tick, el("div", { class: "todo-main" }, [el("span", { class: a.done ? "is-done-text" : "", text: a.text }),
        el("span", { class: "muted small", text: (a.due ? "by " + day(a.due) : "") + (a.done && a.done_at ? (a.due ? " · " : "") + "done " + shortDate(a.done_at) : "") })])]);
    }));
  }

  function askedCard(c, redraw) {
    const rel = c.relation, items = [], name = c.student_name;
    const steps = (c.actions || []).filter((a) => a.owner === rel);
    if (rel === "advisor") {
      const a = c.advisor_input || {};
      items.push({ title: "Your input as " + name + "'s advisor", sub: a.at ? "saved " + shortDate(a.at) : "what you see across their classes and in advisory", done: !!a.text,
        body: writeBox({ value: a.text, label: "Advisor input", save: "Save my input", redraw, url: "/api/eap/cases/" + c.id + "/advisor-input",
          placeholder: "What you're seeing across their classes and in advisory, and what would help." }) });
    }
    for (const r of (c.input || []).filter((x) => (c.my_input || []).includes(x.course_id))) {
      items.push({ title: "Your input on " + r.name, sub: r.at ? "saved " + shortDate(r.at) : "asked " + shortDate(r.asked_at), done: !!r.text,
        body: writeBox({ value: r.text, label: "Input on " + r.name, save: "Save my input", redraw, url: "/api/eap/cases/" + c.id + "/input/" + r.course_id,
          placeholder: "What you're seeing in " + r.name + ", and what would help." }) });
    }
    if (rel === "student") {
      const r = c.reflection || {};
      items.push({ title: "Write your reflection", sub: r.at ? "saved " + shortDate(r.at) : "", done: !!r.text,
        body: writeBox({ value: r.text, label: "Your reflection", save: "Save my reflection", redraw, url: "/api/eap/cases/" + c.id + "/reflection",
          placeholder: "What's been getting in the way? What will you do differently, and what would help?" }) });
    }
    if (steps.length) {
      // Teachers' steps are ticked by the team; students and advisors tick their own.
      const canTick = rel === "student" || rel === "advisor";
      const open = steps.filter((a) => !a.done).length;
      items.push({ title: rel === "student" ? "Your steps" : rel === "advisor" ? "Your steps as advisor" : "Steps for " + name + "'s teachers",
        sub: open ? plural(open, "step") + " to do" : "all done", done: !open, body: stepList(c, steps, canTick, redraw) });
    }
    const lede = { advisor: "What " + name + "'s plan needs from you. The whole plan is below.",
      teacher: c.checkins ? "What " + name + "'s plan needs from you. The whole plan is below." : "The academic support team asked for your part of " + name + "'s plan. You see only that part.",
      student: "Your part of your plan. The whole plan is below." }[rel];
    return asked({ lede, items, none: rel === "teacher" ? "Nothing is asked of you on this plan. You can still add a quick note below." : "Nothing is asked of you on this plan right now." });
  }

  function inputCard(c, redraw) {
    const t = c.relation === "team";
    const rows = c.input || [];
    const out = el("section", { class: "sheet pad" }, [el("h2", { class: "sheet-h", text: "Input" })]);
    // The advisor's own input, written whenever they like (no asking needed).
    const adv = c.advisor_input || {};
    const advWrite = t;  // the advisor writes theirs under Asked of you
    if (advWrite || adv.text) {
      const ta = el("textarea", { rows: "3", maxlength: "4000", placeholder: "What you're seeing across their classes and in advisory, and what would help.", "aria-label": "Advisor input" });
      ta.value = adv.text || "";
      const msg = el("p", { class: "status", role: "status" });
      out.append(el("div", { class: "input-block" }, [el("strong", { text: "Advisor" }),
        el("span", { class: "muted small", text: " · " + (adv.by || c.advisor || "") + (adv.at ? " · " + shortDate(adv.at) : "") }),
        advWrite ? ta : el("p", { class: "answer-text", text: adv.text }),
        advWrite ? el("div", { class: "form-foot" }, el("button", { type: "button", class: "control", text: "Save input", on: { click: (e) => {
          const done = busy(e.target, "Saving…");
          api("/api/eap/cases/" + c.id + "/advisor-input", { text: ta.value }).then(redraw).catch((err) => { done(); msg.textContent = err.message; msg.className = "status error"; });
        } } })) : null, msg]));
    }
    out.append(el("h3", { class: "input-h", text: "From teachers" }));
    if (!rows.length && !t) { out.append(el("p", { class: "muted", text: "No teacher input asked for." })); return out; }
    for (const r of rows) {
      const ta = el("textarea", { rows: "3", maxlength: "4000", placeholder: "What you're seeing, and what would help." });
      ta.value = r.text || "";
      const msg = el("p", { class: "status", role: "status" });
      const canWrite = t;  // a teacher writes theirs under Asked of you
      out.append(el("div", { class: "input-block" }, [el("strong", { text: r.name }), el("span", { class: "muted small", text: " · " + (r.teacher_names || []).join(", ") + (r.at ? " · " + shortDate(r.at) : " · asked " + shortDate(r.asked_at)) }),
        canWrite ? ta : el("p", { class: "answer-text", text: r.text || "Not given yet." }),
        canWrite ? el("div", { class: "form-foot" }, el("button", { type: "button", class: "control", text: "Save input", on: { click: () => api("/api/eap/cases/" + c.id + "/input/" + r.course_id, { text: ta.value }).then(redraw).catch((e) => { msg.textContent = e.message; msg.className = "status error"; }) } })) : null, msg]));
    }
    if (t) {
      const ask = el("button", { type: "button", class: "control", text: "Ask teachers for input" });
      const pick = el("div", { class: "checks" });
      const msg = el("p", { class: "status", role: "status" });
      ask.addEventListener("click", async () => {
        if (pick.childNodes.length) {
          const ids = [...pick.querySelectorAll("input:checked")].map((x) => x.value);
          const done = busy(ask, "Sending…");
          try { const o = await api("/api/eap/cases/" + c.id + "/input", { course_ids: ids }); flash = "Asked " + plural(o.messaged, "class", "classes") + "' teachers."; redraw(o); }
          catch (e) { done(); msg.textContent = e.message; msg.className = "status error"; }
          return;
        }
        const done = busy(ask, "Reading classes…");
        try {
          const courses = (await api("/api/eap/cases/" + c.id + "/courses")).courses;
          const have = new Set(rows.map((r) => r.course_id));
          pick.replaceChildren(...courses.filter((x) => !have.has(x.id)).map((x) => el("label", { class: "check" }, [el("input", { type: "checkbox", value: String(x.id), checked: true }), " " + x.name, x.teachers.length ? el("span", { class: "muted", text: " · " + x.teachers.join(", ") }) : null])));
          done(); ask.textContent = "Send to the ticked classes' teachers";
          if (!pick.childNodes.length) pick.append(el("span", { class: "muted", text: "No other classes to ask." }));
        } catch (e) { done(); msg.textContent = e.message; msg.className = "status error"; }
      });
      out.append(pick, el("div", { class: "form-foot" }, ask), msg);
    }
    return out;
  }

  // Quick notes from teachers, the advisor and the team: "came to office hours".
  function notesCard(c, redraw) {
    const kinds = c.note_kinds || {};
    const text = el("input", { type: "text", maxlength: "2000", placeholder: "Optional detail, added to the button you pick, e.g. Worked on factoring", "aria-label": "Detail for the note" });
    const msg = el("p", { class: "status", role: "status" });
    const send = (kind) => async (e) => {
      const done = busy(e.target, "Saving…");
      try { redraw(await api("/api/eap/cases/" + c.id + "/notes", { kind, text: text.value })); }
      catch (err) { done(); msg.textContent = err.message; msg.className = "status error"; }
    };
    const quick = Object.entries(kinds).filter(([k]) => k !== "note").map(([k, l]) => el("button", { type: "button", class: "control", text: l, on: { click: send(k) } }));
    const notes = c.notes || [];
    return el("section", { class: "sheet pad" }, [el("h2", { class: "sheet-h", text: "Notes from teachers and staff" }),
      el("p", { class: "muted small", text: "Seen by the student's teachers, advisor and the academic support team. Not by the student." }),
      text, el("div", { class: "row wrap quick-notes" }, [...quick, el("button", { type: "button", class: "control primary", text: "Add note", on: { click: send("note") } })]), msg,
      notes.length ? el("ul", { class: "plain notes-list" }, notes.map((n) => el("li", {}, [
        el("span", { class: "muted small", text: shortDate(n.at) + " · " + n.by }),
        el("p", {}, [n.kind !== "note" ? el("strong", { text: kinds[n.kind] || n.kind }) : null, n.kind !== "note" && n.text ? ": " : "", n.text || ""]),
        (c.relation === "team" || n.by_id === base.me.id) ? el("button", { type: "button", class: "control quiet small", text: "Remove", on: { click: () => api("/api/eap/cases/" + c.id + "/notes/" + n.id + "/delete", {}).then(redraw).catch((err) => { msg.textContent = err.message; msg.className = "status error"; }) } }) : null,
      ]))) : el("p", { class: "muted", text: "No notes yet." })]);
  }

  function familyCard(c, redraw) {
    const note = el("input", { type: "text", maxlength: "2000", placeholder: "e.g. Emailed parents about Academic Warning" });
    const msg = el("p", { class: "status", role: "status" });
    return el("section", { class: "sheet pad" }, [el("h2", { class: "sheet-h", text: "Contact with the family" }), el("p", { class: "muted small", text: "Team only. Families don't see Insights." }),
      el("div", { class: "row wrap add-row" }, [note, el("button", { type: "button", class: "control", text: "Log it", on: { click: () => api("/api/eap/cases/" + c.id + "/family", { note: note.value }).then(redraw).catch((e) => { msg.textContent = e.message; msg.className = "status error"; }) } })]), msg,
      (c.family || []).length ? el("ul", { class: "plain notes-list" }, c.family.map((f) => el("li", {}, [el("span", { class: "muted small", text: shortDate(f.at) + " · " + f.by }), el("p", { text: f.note })]))) : null]);
  }

  function teamCard(c, redraw) {
    const msg = el("p", { class: "status", role: "status" });
    const statusSel = el("select", { "aria-label": "Status" }, Object.entries(base.statuses).map(([v, l]) => el("option", { value: v, text: l })));
    statusSel.value = c.status;
    statusSel.addEventListener("change", () => saveCase(c, { status: statusSel.value }, redraw, msg));
    const share = c.shared_with_student
      ? el("div", { class: "row wrap" }, [el("span", { text: c.student_name + " can see this plan: their steps, procedures, times, reflection and check-in counts; never the team's notes." }),
        el("button", { type: "button", class: "control quiet", text: "Hide from the student", on: { click: () => saveCase(c, { shared_with_student: false }, redraw, msg) } })])
      : el("div", { class: "row wrap" }, [el("span", { text: "Not shared with " + c.student_name + " yet. Share it once you've met, so they hear about it from a person first. Their times go on their calendar when you share." }),
        el("button", { type: "button", class: "control primary", text: "Share with the student", on: { click: () => saveCase(c, { shared_with_student: true }, redraw, msg) } })]);
    return el("section", { class: "sheet pad" }, [el("h2", { class: "sheet-h", text: "Team" }),
      el("div", { class: "row wrap" }, [el("label", { class: "wr-due" }, ["Status ", statusSel]),
        c.confirmed_by ? null : el("button", { type: "button", class: "control primary", text: "Confirm the plan", title: "The Director of Student Support confirms the corrective action plan", on: { click: () => saveCase(c, { confirm: true }, redraw, msg) } })]),
      share,
      (c.log || []).length ? el("details", {}, [el("summary", { text: "History" }), el("ul", { class: "plain small" }, c.log.map((h) => el("li", { text: shortDate(h.at) + " · " + h.by + ": " + h.what })))]) : null,
      el("div", { class: "form-foot" }, el("button", { type: "button", class: "control danger-quiet", text: "Delete this plan", on: { click: async () => {
        if (!confirm("Delete " + c.student_name + "'s plan for good?")) return;
        try { await api("/api/eap/cases/" + c.id + "/delete", {}); base = await api("/api/eap"); flash = "Deleted."; location.hash = "#all"; } catch (e) { msg.textContent = e.message; msg.className = "status error"; }
      } } })), msg]);
  }

  // Plans that still need something from you, first, across your advisees and the input asked of you.
  function askedPlans() {
    const seen = new Set(), items = [];
    for (const r of [...base.input, ...base.advising]) {
      if (seen.has(r.id) || !(r.for_me || []).length) continue;
      seen.add(r.id);
      items.push({ title: r.student_name, sub: r.kind_label, body: el("p", {}, [r.for_me.join(" · ") + " ", el("a", { href: "#case/" + r.id, text: "Open the plan" })]) });
    }
    return items.length ? asked({ lede: "Plans that need something from you. Every plan is listed below.", items }) : null;
  }

  function drawList(title, rows, empty) {
    setHead(title, "Academic support");
    const a = askedPlans();
    view.replaceChildren(...[flashNode(), a, a ? fullHeading(title) : null, el("section", { class: "sheet" }, caseTable(rows, empty))].filter(Boolean));
  }

  async function route() {
    const mine = ++routeSeq;
    const h = location.hash.slice(1);
    const me = base.me;
    const tabs = [];
    if (me.team) tabs.push(["all", "Plans"], ["new", "Start a plan"]);
    if (base.advising.length) tabs.push(["advising", "My advisees"]);
    if (base.input.length) tabs.push(["input", "Input requested"]);
    if ((base.teaching || []).length) tabs.push(["teaching", "Your students"]);
    const cur = h.startsWith("case/") ? "" : (tabs.find((x) => x[0] === h) || tabs[0] || [""])[0];
    nav.replaceChildren(...tabs.map(([k, t]) => el("a", { href: "#" + k, "aria-current": k === cur ? "page" : null, text: t })));
    nav.hidden = tabs.length < 2;
    $("loading").hidden = true; view.hidden = false;
    if (h.startsWith("case/")) return drawCase(h.slice(5), mine);
    if (cur === "new" && me.team) return drawNew();
    if (cur === "all" && me.team) return drawAll();
    if (cur === "advising") return drawList("My advisees' plans", base.advising, "None of your advisees has a plan.");
    if (cur === "input") return drawList("Your input requested", base.input, "Nothing asked of you.");
    if (cur === "teaching") return drawList("Your students' plans", base.teaching, "None of your students has a plan.");
    if (base.mine.length) { location.replace("#case/" + base.mine[0].id); return; }
    setHead("Academic support");
    view.replaceChildren(status("", "Nothing here for you."));
  }

  window.addEventListener("hashchange", () => { if (base) route(); });
  I.cached("/api/eap", 30000).then((out) => { base = out; route(); guides(); })
    .catch((e) => { $("status").textContent = e.message; $("status").className = "status error"; });

  // Step-by-step guide (guides.js) for the team, starting a plan.
  function guides() {
    if (!I.guides || !(base.me && base.me.team)) return;
    I.guides("eap", [{ id: "eap-start", title: "Start an academic support plan", auto: true, steps: [
      { title: "Start a plan", text: "Plans are for the academic support team. Choose the student, then the kind of plan: Extra Accountability Procedures, an Academic Warning, or Delayed Course Advancement.", go: "#new", goText: "Open Start a plan", target: "input[placeholder=\"Type a student's name\"]" },
      { title: "Say why", text: "Tick why, from the handbook, and set the meeting and first check-in. Notes say what prompted it; the team and the student's advisor see them. Leave Read the student's grades ticked to start from what Canvas shows.", target: "textarea" },
      { title: "Start it", text: "Start the plan opens it. Nothing is shared with the student yet.", target: "Start the plan", done: () => /^#case\//.test(location.hash) },
      { title: "Ask teachers for input", text: "Ask teachers for input sends each chosen teacher a request; their answers gather under From teachers. Advisors can add theirs any time.", target: "Ask teachers for input" },
      { title: "The meeting and the plan", text: "Write up the meeting, then the plan: immediate steps, longer-term steps and check-ins. Save the plan as you go.", target: "Save the plan" },
      { title: "Share it when it's ready", text: "Share with the student when the plan is ready for them; they see their steps and check-ins, never the team's notes. Confirm the plan once the student has agreed to it.", target: "Share with the student" },
    ] }]);
  }
})();
