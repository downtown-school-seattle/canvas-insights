// Work recovery: a plan for a student after a long absence or a mid-year
// start. Coordinators start plans, teachers fill in their class's part from
// the work Canvas lists, students tick off what's done.
(function () {
  "use strict";

  const I = window.Insights;
  const { el, status, plural, api, busy, day, shortDate, field } = I;
  const $ = (id) => document.getElementById(id);
  const view = $("view");
  const nav = $("views");
  let base = null;   // /api/recovery
  let routeSeq = 0;
  let flash = "";

  const DECISIONS = [["required", "Required"], ["modified", "Modified"], ["excused", "Excused"], ["done", "Already done"]];
  const STATUS = { waiting: "Waiting for the teacher", done: "Filled in", not_needed: "Nothing to make up" };

  function setHead(title, kicker) {
    $("title").textContent = title;
    $("kicker").textContent = kicker || ($("kicker").dataset.school || $("kicker").textContent);
  }
  function todayIso() { return new Date().toLocaleDateString("en-CA"); }
  function addDays(iso, n) {
    const [y, m, d] = iso.split("-").map(Number);
    return new Date(Date.UTC(y, m - 1, d + n)).toISOString().slice(0, 10);
  }
  function clock(hhmm) {  // "09:00" -> "9:00 AM", in the reader's style
    const [h, m] = hhmm.split(":").map(Number);
    return new Date(Date.UTC(2000, 0, 1, h, m)).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit", timeZone: "UTC" });
  }
  function dueText(iso) {
    return new Date(iso).toLocaleString(undefined, { weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
  }
  function when(p) {
    if (p.kind === "transfer") return "Joined " + day(p.start);
    return p.end && p.end !== p.start ? day(p.start) + " to " + day(p.end) : day(p.start);
  }
  function kindTag(k) { return el("span", { class: "kind-tag kind-" + k, text: k === "transfer" ? "New student" : "Absence" }); }
  function progress(done, total, label) {
    const bar = el("span", { class: "meter", role: "img", "aria-label": label || (done + " of " + total) });
    const fill = el("span", { class: "meter-fill" });
    fill.style.setProperty("--pct", total ? Math.round(done / total * 100) + "%" : "0%");
    bar.append(fill);
    return bar;
  }
  function flashNode() { if (!flash) return null; const n = status("ok", flash); flash = ""; return n; }

  // --- Lists ---------------------------------------------------------------------------

  function planRow(p, extra) {
    const left = p.items_to_do - p.items_done;
    return el("li", {}, el("a", { class: "plan-row", href: "#plan/" + p.id }, [
      el("span", { class: "plan-main" }, [
        el("strong", { text: p.student_name }),
        el("span", { class: "muted" }, [kindTag(p.kind), " " + when(p) + (p.class_of ? " · Class of " + p.class_of : "")]),
        extra || null,
      ]),
      el("span", { class: "plan-progress" }, [
        el("span", { class: "muted", text: p.filled + " of " + plural(p.courses, "class", "classes") + " filled in" }),
        progress(p.filled, p.courses),
      ]),
      el("span", { class: "plan-progress" }, p.items_to_do ? [
        el("span", { class: "muted", text: p.items_done + " of " + p.items_to_do + " done by the student" }),
        progress(p.items_done, p.items_to_do),
      ] : el("span", { class: "muted", text: p.status === "closed" ? "Closed" : "" })),
    ]));
  }

  function drawMine() {
    setHead("Work recovery");
    const plans = base.mine.filter((p) => p.status !== "closed");
    if (plans.length === 1) { location.replace("#plan/" + plans[0].id); return; }
    view.replaceChildren(...[flashNode(), el("section", { class: "sheet" }, [el("h2", { class: "sheet-h", text: "Your plans" }),
      base.mine.length ? el("ul", { class: "plain plan-list" }, base.mine.map((p) => planRow(p))) : el("p", { class: "empty", text: "You don't have a work recovery plan." })])].filter(Boolean));
  }

  function drawTeaching() {
    setHead("Work recovery");
    const rows = base.teaching;
    const waiting = rows.filter((p) => p.my_waiting && p.status !== "closed");
    view.replaceChildren(...[flashNode(),
      waiting.length ? I.asked({ lede: "Plans waiting for your part. The work from their time away is already listed from Canvas.",
        items: waiting.map((p) => ({ title: p.student_name, sub: p.my_courses.join(", ") + (p.respond_by ? " · due " + day(p.respond_by) : ""),
          body: el("p", {}, el("a", { href: "#plan/" + p.id, text: "Fill in your part" })) })) }) : el("p", { class: "lede", text: "Nothing waiting for you." }),
      waiting.length ? I.fullHeading("Every plan") : null,
      el("section", { class: "sheet" }, [el("h2", { class: "sheet-h", text: "Students in your classes" }),
        rows.length ? el("ul", { class: "plain plan-list" }, rows.map((p) => planRow(p, p.my_waiting ? el("span", { class: "pill waiting", text: "Your part: " + p.my_courses.join(", ") }) : p.advisee ? el("span", { class: "pill", text: "Your advisee" }) : null)))
          : el("p", { class: "empty", text: "No work recovery plans for students in your classes." })]),
    ].filter(Boolean));
  }

  const allFilters = { q: "", show: "open" };
  function drawAll() {
    setHead("Work recovery", "Every plan");
    const q = el("input", { type: "search", placeholder: "Search students or teachers", "aria-label": "Search", value: allFilters.q });
    const show = el("select", { "aria-label": "Show" }, [["open", "Open plans"], ["waiting", "Waiting on a teacher"], ["closed", "Closed"], ["all", "All plans"]].map(([v, t]) => el("option", { value: v, text: t })));
    show.value = allFilters.show;
    const list = el("ul", { class: "plain plan-list" });
    const count = el("p", { class: "req-count", role: "status" });
    const draw = () => {
      allFilters.q = q.value; allFilters.show = show.value;
      const term = q.value.trim().toLowerCase();
      const rows = base.all.filter((p) => {
        if (allFilters.show === "open" && p.status === "closed") return false;
        if (allFilters.show === "closed" && p.status !== "closed") return false;
        if (allFilters.show === "waiting" && (p.status === "closed" || !p.waiting_on.length)) return false;
        return !term || (p.student_name + " " + p.waiting_on.join(" ")).toLowerCase().includes(term);
      });
      count.textContent = plural(rows.length, "plan");
      list.replaceChildren(...(rows.length ? rows.map((p) => planRow(p, p.waiting_on.length && p.status !== "closed" ? el("span", { class: "muted small", text: "Waiting on " + p.waiting_on.join(", ") }) : null))
        : [el("li", { class: "empty", text: base.all.length ? "Nothing matches." : "No plans yet. Start one when a student comes back from a long absence or joins mid-year." })]));
    };
    q.addEventListener("input", draw);
    show.addEventListener("change", draw);
    view.replaceChildren(...[flashNode(),
      el("div", { class: "actions-bar" }, el("a", { class: "control primary", href: "#new", text: "Start a plan" })),
      el("section", { class: "sheet" }, [el("div", { class: "tools req-tools" }, [el("div", { class: "search" }, q), show]), count, list]),
    ].filter(Boolean));
    draw();
  }

  // --- Starting a plan -----------------------------------------------------------------

  function drawNew() {
    setHead("Start a work recovery plan");
    let student = null;
    let courses = [];
    const kindName = "k" + Math.random().toString(36).slice(2);
    const kinds = [["absence", "Coming back from a long absence", "A hospital stay, a family crisis: more than a few days out."], ["transfer", "Joining mid-year", "A new student starting partway through a term."]]
      .map(([v, t, h]) => ({ v, input: el("input", { type: "radio", name: kindName, value: v, checked: v === "absence" }), t, h }));
    const search = el("input", { type: "search", placeholder: "Type a student's name", autocomplete: "off" });
    const results = el("ul", { class: "people-results", role: "listbox", "aria-label": "Matching students" });
    const chosen = el("div", { class: "chosen-student" });
    const courseBox = el("div", { class: "course-picks" }, el("p", { class: "muted", text: "Choose the student to see their classes." }));
    const start = el("input", { type: "date", required: true });
    const end = el("input", { type: "date" });
    const respond = el("input", { type: "date", value: addDays(todayIso(), 4) });
    const note = el("textarea", { rows: "3", maxlength: "2000", placeholder: "What teachers should keep in mind, e.g. the student may still be recovering; focus on what's essential. Keep medical details out." });
    const notify = el("input", { type: "checkbox", checked: true });
    const requestId = "r" + Date.now().toString(36) + Math.random().toString(36).slice(2, 10);
    const msg = el("div", { "aria-live": "polite" });
    const go = el("button", { type: "submit", class: "control primary", text: "Start the plan" });
    const endField = field("Last day away", end, "Actual or expected.");
    const startField = field("First day away", start);

    const kindNow = () => (kinds.find((k) => k.input.checked) || kinds[0]).v;
    const syncKind = () => {
      const t = kindNow() === "transfer";
      endField.hidden = t;
      startField.querySelector("label").textContent = t ? "First day at school" : "First day away";
    };
    kinds.forEach((k) => k.input.addEventListener("change", syncKind));

    let seq = 0, timer = null;
    search.addEventListener("input", () => {
      clearTimeout(timer);
      timer = setTimeout(async () => {
        const mine = ++seq;
        const qv = search.value.trim();
        if (qv.length < 2) { results.replaceChildren(); return; }
        try {
          const out = await api("/api/recovery/students?q=" + encodeURIComponent(qv));
          if (mine !== seq) return;
          results.replaceChildren(...(out.students.length ? out.students.map((s) => el("li", {}, el("button", { type: "button", class: "person", on: { click: () => pick(s) } }, [s.name, el("span", { class: "muted", text: " " + (s.email || "") })])))
            : [el("li", { class: "muted", text: "No student found. They need to have opened Insights, or be on the 4-year planner's list." })]));
        } catch (e) { results.replaceChildren(el("li", { class: "error", text: e.message })); }
      }, 250);
    });

    async function pick(s) {
      student = s;
      results.replaceChildren();
      search.value = "";
      search.hidden = true;
      chosen.replaceChildren(el("strong", { text: s.name }), el("span", { class: "muted", text: " " + (s.email || "") }),
        el("button", { type: "button", class: "control quiet", text: "Change", on: { click: () => { student = null; search.hidden = false; chosen.replaceChildren(); courseBox.replaceChildren(el("p", { class: "muted", text: "Choose the student to see their classes." })); search.focus(); } } }));
      courseBox.replaceChildren(status("", "Reading their classes from Canvas…"));
      try {
        courses = (await api("/api/recovery/students/" + s.id + "/courses")).courses.map((c) => ({ ...c, box: el("input", { type: "checkbox", checked: true }) }));
      } catch (e) { courseBox.replaceChildren(status("error", e.message)); return; }
      courseBox.replaceChildren(...(courses.length ? [el("div", { class: "checks" }, courses.map((c) => el("label", { class: "check course-pick" }, [c.box, " ", el("span", { text: c.name }),
        el("span", { class: "muted", text: c.teachers.length ? " · " + c.teachers.map((t) => t.name).join(", ") : " · teacher not listed: they'll find it from their class" })])))]
        : [el("p", { class: "muted", text: "Canvas didn't list any current classes for this student." })]));
    }

    const form = el("form", { class: "sheet pad req-form", novalidate: true }, [
      el("fieldset", { class: "field" }, [el("legend", { text: "Why" }), el("div", { class: "checks stacked" }, kinds.map((k) => el("label", { class: "check" }, [k.input, " ", el("span", {}, [el("strong", { text: k.t }), el("span", { class: "muted block", text: k.h })])])))]),
      el("div", { class: "field" }, [el("label", { text: "Student" }), chosen, search, results]),
      el("div", { class: "form-grid" }, [startField, endField, field("Teachers fill in their part by", respond)]),
      el("fieldset", { class: "field" }, [el("legend", { text: "Classes" }), courseBox]),
      field("Note for teachers", note, "Shown to every teacher with the plan."),
      el("label", { class: "check" }, [notify, " Send each teacher a Canvas message with a link to their part"]),
      el("div", { class: "form-foot" }, [el("a", { href: "#all", class: "control quiet", text: "Back" }), go]), msg,
    ]);
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const problems = [];
      if (!student) problems.push("Choose a student.");
      if (!start.value) problems.push(kindNow() === "transfer" ? "Give their first day." : "Give the first day away.");
      const ids = courses.filter((c) => c.box.checked).map((c) => c.id);
      if (student && !ids.length) problems.push("Choose at least one class.");
      if (problems.length) return msg.replaceChildren(status("error", problems.join(" ")));
      const done = busy(go, "Starting…");
      let out;
      try {
        // The same request id on a retry gives back the same plan, never a second one.
        out = await api("/api/recovery/plans", { kind: kindNow(), student_id: student.id, student_name: student.name, student_email: student.email || "",
          start: start.value, end: kindNow() === "absence" ? (end.value || start.value) : "", respond_by: respond.value, course_ids: ids, note: note.value, request_id: requestId });
      } catch (err) {
        done();
        msg.replaceChildren(status("error", err.message + " If you try again, you won't get a second plan."));
        return;
      }
      const notes = [out.existing ? "This plan was already started." : "Plan started."];
      if (out.no_teachers && out.no_teachers.length) notes.push("Canvas didn't list a teacher for " + out.no_teachers.join(", ") + ", so nobody there was messaged; fill in that part yourself or add the teacher in Canvas.");
      if (notify.checked && !out.existing) {
        go.textContent = "Messaging teachers…";
        try {
          const m = await api("/api/recovery/plans/" + out.id + "/notify", {});
          notes.push(m.later ? "Teachers will see it in their next summary email (Settings → Messages and emails)." : m.sent ? plural(m.sent, "teacher") + " sent a Canvas message." : "");
        } catch (err) { notes.push("Messaging teachers didn't work (" + err.message + "). Use Message teachers on the plan to try again."); }
      }
      flash = notes.filter(Boolean).join(" ");
      try { base = await api("/api/recovery"); } catch (e) { /* the plan page loads it */ }
      location.hash = "#plan/" + out.id;
    });
    syncKind();
    view.replaceChildren(form);
    search.focus();
  }

  // --- One plan --------------------------------------------------------------------------

  async function drawPlan(id, mine, given) {
    let p = given;
    if (!p) {
      view.replaceChildren(status("", "Loading the plan…"));
      try { p = await api("/api/recovery/plans/" + encodeURIComponent(id)); } catch (e) { if (mine === routeSeq) view.replaceChildren(status("error", e.message)); return; }
      if (mine !== routeSeq) return;
    }
    const redraw = (next) => I.keepScroll(() => drawPlan(id, routeSeq, next));
    const isStudent = p.relation === "student";
    setHead(isStudent ? "Your work recovery plan" : p.student_name, (p.kind === "transfer" ? "Joining mid-year · " : "Extended absence · ") + when(p));
    const parts = [];
    const back = p.relation === "coordinator" ? "#all" : p.relation === "teacher" || p.relation === "advisor" ? "#teaching" : null;
    if (back) parts.push(el("p", { class: "back" }, [el("a", { href: back, text: "← All plans" }), el("span", { class: "sep", "aria-hidden": "true", text: " · " }), el("a", { href: "/students#" + p.student_id, text: "Profile" })]));
    const f = flashNode(); if (f) parts.push(f);
    if (p.status === "closed") parts.push(status("", "This plan is closed."));
    if (p.note && !isStudent) parts.push(el("blockquote", { class: "note-in-margin" }, [el("p", { text: p.note }), el("cite", { text: p.created_by })]));
    if (isStudent) parts.push(...studentView(p, redraw));
    else {
      // A teacher's own classes first, apart from the rest of the plan.
      const coord = p.relation === "coordinator";
      const minec = coord ? [] : p.courses.filter((c) => c.mine);
      if (minec.length) {
        parts.push(I.asked({ lede: "Sort the work from " + p.student_name + "'s time away for your " + (minec.length > 1 ? "classes" : "class") + ". The whole plan is below.",
          items: minec.map((c) => ({ node: teacherCard(p, c, redraw), done: c.status !== "waiting" })) }));
        parts.push(I.fullHeading("The full plan", "Every class, to read."));
      }
      parts.push(courseStrip(p));
      for (const c of p.courses) {
        if (c.mine && coord) parts.push(teacherCard(p, c, redraw));
        else if (c.mine) parts.push(readCard(p, c));
        else if (coord) {
          const card = readCard(p, c);
          card.append(el("div", { class: "form-foot" }, el("button", { type: "button", class: "control quiet", text: "Fill in for the teacher", on: { click: () => card.replaceWith(teacherCard(p, c, redraw)) } })));
          parts.push(card);
        } else parts.push(readCard(p, c));
      }
      if (p.relation === "coordinator") parts.push(coordinatorTools(p, redraw));
    }
    view.replaceChildren(...parts);
  }

  function courseStrip(p) {
    return el("section", { class: "sheet strip" }, [
      el("div", { class: "strip-head" }, [
        el("p", { class: "lede" }, [el("strong", { text: p.filled + " of " + plural(p.courses.length, "class", "classes") }), " filled in" + (p.respond_by && p.filled < p.courses.length ? ", due " + day(p.respond_by) : "") + ".",
          p.items_to_do ? " The student has done " + p.items_done + " of " + plural(p.items_to_do, "item") + "." : ""]),
      ]),
      el("ul", { class: "plain strip-list" }, p.courses.map((c) => el("li", { class: "strip-item st-" + c.status }, [
        el("a", { href: "#plan/" + p.id + "/c" + c.course_id, text: c.name, on: { click: (e) => { e.preventDefault(); const t = document.getElementById("c" + c.course_id); if (t) t.scrollIntoView({ behavior: "smooth", block: "start" }); } } }),
        el("span", { class: "strip-teachers muted" }, c.teachers && p.relation === "coordinator"
          ? (c.teachers.length ? c.teachers.map((t) => el("span", { class: "strip-teacher", title: t.messaged_at ? "Messaged " + shortDate(t.messaged_at) : "Not messaged yet" }, [t.name,
            c.status === "waiting" && p.messaged_tracked ? el("span", { class: t.messaged_at ? "msg-yes" : "msg-no", text: t.messaged_at ? " · messaged" : " · not messaged" }) : null])) : [el("span", { class: "msg-no", text: "No teacher in Canvas" })])
          : (c.teacher_names || []).join(", ") || "Teacher not listed"),
        el("span", { class: "state st-" + c.status, text: STATUS[c.status] || c.status }),
      ]))),
    ]);
  }

  function itemSummary(i) {
    return el("li", { class: "ri dec-" + (i.decision || "none") }, [
      el("span", { class: "ri-dec", text: (DECISIONS.find((d) => d[0] === i.decision) || ["", "Not sorted"])[1] }),
      el("span", { class: "ri-name" }, [i.kind ? el("span", { class: "kind kind-" + i.kind, text: i.kind }) : null, i.url ? el("a", { href: i.url, target: "_blank", rel: "noopener", text: i.name }) : el("span", { text: i.name })]),
      el("span", { class: "muted", text: i.due ? "by " + day(i.due) : "" }),
      i.note ? el("span", { class: "ri-note", text: i.note }) : null,
      i.student_done ? el("span", { class: "pill ok", text: "Done" }) : null,
    ]);
  }

  function readCard(p, c) {
    return el("section", { class: "sheet pad rcard", id: "c" + c.course_id }, [
      el("div", { class: "sheet-h-row" }, [el("h2", { class: "sheet-h", text: c.name }), el("span", { class: "state st-" + c.status, text: STATUS[c.status] })]),
      el("p", { class: "muted", text: (c.teacher_names || []).join(", ") + (c.submitted_at ? " · " + shortDate(c.submitted_at) : "") }),
      canvasChanges(c.canvas_changes, "recovery", p.id, c.course_id, false, null),
      c.items.length ? el("ul", { class: "plain ri-list" }, c.items.map(itemSummary)) : null,
      c.notes ? el("p", { class: "teacher-note", text: c.notes }) : null,
    ]);
  }


  // Canvas changed since the teacher approved or filled this in (watch.py).
  function canvasChanges(ch, kind, docId, courseId, canReview, after) {
    if (!ch) return null;
    const lines = [];
    (ch.new || []).forEach((x) => lines.push("New: " + x.name + (x.due_at ? " (due " + new Date(x.due_at).toLocaleDateString(undefined, { month: "short", day: "numeric" }) + ")" : "")));
    (ch.moved || []).forEach((x) => lines.push("Due date moved: " + x.name + (x.now ? " (now " + new Date(x.now).toLocaleDateString(undefined, { month: "short", day: "numeric" }) + ")" : " (no due date now)")));
    (ch.gone || []).forEach((x) => lines.push("No longer in Canvas for these dates: " + x.name));
    const msg = el("span", { class: "status", role: "status" });
    const btn = canReview ? el("button", { type: "button", class: "control", text: "Mark as reviewed", on: { click: async () => {
      btn.disabled = true;
      try { await window.Insights.api("/api/watch/reviewed", { kind, id: docId, course_id: courseId }); after(); }
      catch (e) { btn.disabled = false; msg.textContent = e.message; msg.className = "status error"; }
    } } }) : null;
    return el("div", { class: "note-bar canvas-changed", role: "note" }, [
      el("strong", { text: "Canvas changed since this was set." }),
      el("ul", { class: "plain" }, lines.map((t) => el("li", { text: t }))),
      el("p", { class: "muted small", text: canReview ? "Update your part if it should change, or mark it reviewed if it's fine as it is." : "This class's teachers have been told." }),
      btn, msg]);
  }

  // The teacher's part: the work Canvas lists, sorted one by one.
  function teacherCard(p, c, redraw) {
    const card = el("section", { class: "sheet pad tcard", id: "c" + c.course_id });
    const head = el("div", { class: "sheet-h-row" }, [el("h2", { class: "sheet-h", text: c.name }), el("span", { class: "state st-" + c.status, text: STATUS[c.status] })]);
    const body = el("div", {}, status("", "Reading the work from Canvas…"));
    card.append(head, body);
    if (c.status !== "waiting" && c.items) {
      // Already filled in: a summary, with a way back into editing.
      const edit = el("button", { type: "button", class: "control", text: "Change", on: { click: () => load() } });
      body.replaceChildren(
        canvasChanges(c.canvas_changes, "recovery", p.id, c.course_id, true, () => location.reload()),
        el("p", { class: "muted", text: "Filled in by " + (c.submitted_by || "a teacher") + (c.submitted_at ? ", " + shortDate(c.submitted_at) : "") + (c.canvas_applied ? ". Canvas updated: " + plural((c.canvas_applied.excused || []).length, "item") + " excused, " + plural((c.canvas_applied.dates || []).length, "new due date") + "." : ".") }),
        c.items.length ? el("ul", { class: "plain ri-list" }, c.items.map(itemSummary)) : el("p", { class: "muted", text: "Nothing to make up." }),
        c.notes ? el("p", { class: "teacher-note", text: c.notes }) : null, el("div", { class: "form-foot" }, edit));
      return card;
    }
    load();
    return card;

    async function load() {
      body.replaceChildren(status("", "Reading the work from Canvas…"));
      let work;
      let dueTime = "";
      try { const w = await api("/api/recovery/plans/" + p.id + "/courses/" + c.course_id + "/work"); work = w.items; dueTime = w.due_time || ""; } catch (e) { body.replaceChildren(status("error", e.message)); return; }
      // Items already saved but no longer in the window (extra ones) stay.
      const fromCanvas = new Set(work.map((w) => w.assignment_id));
      const rows = work.concat((c.items || []).filter((i) => !i.assignment_id || !fromCanvas.has(i.assignment_id)));
      const back = p.kind === "transfer" ? p.start : (p.end || p.start);
      const daysOut = p.kind === "transfer" ? 10 : Math.max(1, Math.round((Date.parse(p.end || p.start) - Date.parse(p.start)) / 864e5) + 1);
      const defaultDue = addDays(back, Math.min(14, daysOut + 1));
      const list = el("div", { class: "work-rows" });
      const state = rows.map((r) => ({ ...r, decision: r.decision || (r.turned_in ? "done" : ""), due: r.due || "" }));

      function row(r, i) {
        const name = "d" + c.course_id + "-" + i;
        const radios = DECISIONS.map(([v, t]) => {
          const input = el("input", { type: "radio", name, value: v, checked: r.decision === v });
          input.addEventListener("change", () => { r.decision = v; if ((v === "required" || v === "modified") && !r.due) r.due = defaultDue; drawRows(); });
          return el("label", { class: "seg-opt" }, [input, el("span", { text: t })]);
        });
        const due = el("input", { type: "date", value: r.due, "aria-label": "New due date for " + r.name });
        due.addEventListener("change", () => { r.due = due.value; });
        const note = el("input", { type: "text", value: r.note || "", maxlength: "1000", placeholder: r.decision === "modified" ? "What's different, e.g. answer questions 1–6 only" : "Note for the student (optional)", "aria-label": "Note for " + r.name });
        note.addEventListener("input", () => { r.note = note.value; });
        const st = r.assignment_id ? (r.excused ? el("span", { class: "pill", text: "Excused in Canvas" }) : r.turned_in ? el("span", { class: "pill ok", text: "Turned in" }) : r.missing ? el("span", { class: "pill gap", text: "Missing" }) : el("span", { class: "pill", text: "Not turned in" })) : el("span", { class: "pill", text: "Not in Canvas" });
        return el("div", { class: "work-row dec-" + (r.decision || "none") }, [
          el("div", { class: "wr-name" }, [r.kind ? el("span", { class: "kind kind-" + r.kind, text: r.kind }) : null,
            r.url ? el("a", { href: r.url, target: "_blank", rel: "noopener", text: r.name }) : el("span", { class: "wr-title", text: r.name }),
            r.due_at ? el("span", { class: "muted", text: "due " + dueText(r.due_at) }) : null, st,
            !r.assignment_id ? el("button", { type: "button", class: "control danger-quiet small wr-remove", text: "Remove", on: { click: () => { state.splice(i, 1); drawRows(); } } }) : null]),
          el("div", { class: "seg-group", role: "radiogroup", "aria-label": "What to do with " + r.name }, radios),
          r.decision === "required" || r.decision === "modified" ? el("label", { class: "wr-due" }, ["By ", due,
            dueTime ? el("span", { class: "muted small", title: "This course's default due time in Canvas", text: "at " + clock(dueTime) }) : null]) : null,
          r.decision && r.decision !== "done" ? note : null,
        ]);
      }
      function drawRows() {
        list.replaceChildren(...(state.length ? state.map(row) : [el("p", { class: "muted", text: p.kind === "transfer" ? "Nothing was due in Canvas before they joined." : "Nothing was due in Canvas while they were out or just after." })]));
        sortedNote.textContent = state.length ? state.filter((r) => r.decision).length + " of " + plural(state.length, "item") + " sorted" : "";
      }
      const sortedNote = el("span", { class: "muted", role: "status" });
      const addName = el("input", { type: "text", maxlength: "300", placeholder: "e.g. Lab 4 makeup, or a presentation", "aria-label": "Something Canvas doesn't list" });
      const add = el("button", { type: "button", class: "control", text: "Add", on: { click: () => { if (!addName.value.trim()) return addName.focus(); state.push({ name: addName.value.trim(), decision: "required", due: defaultDue, note: "" }); addName.value = ""; drawRows(); } } });
      const sessions = el("input", { type: "number", min: "0", max: "200", value: c.sessions_missed === null || c.sessions_missed === undefined ? "" : String(c.sessions_missed), class: "narrow" });
      const notes = el("textarea", { rows: "3", maxlength: "4000", placeholder: "How to approach it: what to focus on, office hours, labs or presentations to make up." });
      notes.value = c.notes || "";
      const canvasBox = el("input", { type: "checkbox" });
      const msg = el("div", { "aria-live": "polite" });
      const saveDraft = el("button", { type: "button", class: "control", text: "Save draft" });
      const share = el("button", { type: "button", class: "control primary", text: "Share with " + (p.student_name.split(" ")[0] || "the student") });
      const nothing = el("button", { type: "button", class: "control quiet", text: "Nothing to make up" });
      async function send(kind, btn) {
        const done = busy(btn, kind === "draft" ? "Saving…" : "Sharing…");
        try {
          const out = await api("/api/recovery/plans/" + p.id + "/courses/" + c.course_id, {
            items: kind === "none" ? [] : state.map((r) => ({ ...r })), notes: notes.value, sessions_missed: sessions.value,
            share: kind !== "draft", not_needed: kind === "none", canvas: canvasBox.checked });
          const a = out.applied || {};
          flash = kind === "draft" ? "Draft saved." : "Shared with the student." + ((a.excused || []).length || (a.dates || []).length ? " Canvas: " + plural((a.excused || []).length, "item") + " excused, " + plural((a.dates || []).length, "new due date") + " set." : "") + ((a.failed || []).length ? " Canvas didn't take: " + a.failed.join(", ") + "." : "");
          redraw(out);
        } catch (e) { done(); msg.replaceChildren(status("error", e.message)); }
      }
      saveDraft.addEventListener("click", () => send("draft", saveDraft));
      share.addEventListener("click", () => send("share", share));
      nothing.addEventListener("click", () => { if (confirm("Tell the student there's nothing to make up in " + c.name + "?")) send("none", nothing); });
      body.replaceChildren(
        el("p", { class: "muted", text: (p.kind === "transfer" ? "Work due in Canvas before they joined" : "Work due while they were out and in the " + p.lookahead_days + " days after") + ". For each: is it required, modified, excused, or already done?" }),
        el("div", { class: "sorted-row" }, sortedNote), list,
        el("div", { class: "row wrap add-row" }, [addName, add]),
        el("div", { class: "form-grid" }, [field("Class sessions missed", sessions)]),
        field("Notes for the student", notes),
        el("label", { class: "check" }, [canvasBox, " Also update Canvas for " + (p.student_name.split(" ")[0] || "the student") + ": excuse excused items in the gradebook, and give them the new due dates"]),
        el("div", { class: "form-foot" }, [nothing, saveDraft, share]), msg);
      drawRows();
    }
  }

  function studentView(p, redraw) {
    const all = [];
    for (const c of p.courses) for (const i of c.items) all.push({ ...i, course: c.name });
    const todo = all.filter((i) => i.decision === "required" || i.decision === "modified").sort((a, b) => (a.due || "9").localeCompare(b.due || "9"));
    const excused = all.filter((i) => i.decision === "excused");
    const waiting = p.courses.filter((c) => c.status === "waiting");
    const left = todo.filter((i) => !i.student_done).length;
    const out = [];
    out.push(el("p", { class: "lede" }, todo.length ? [el("strong", { text: left ? plural(left, "thing") + " left to do" : "All done" }), left ? ", soonest first. Tick each one off when you've turned it in." : ". Nice work."] : "Your teachers are filling in your plan."));
    if (waiting.length) out.push(el("p", { class: "muted", text: "Still to come from " + waiting.map((c) => c.name).join(", ") + "." }));
    if (todo.length) {
      out.push(el("section", { class: "sheet" }, [el("h2", { class: "sheet-h", text: "To do" }), el("ul", { class: "plain todo-list" }, todo.map((i) => {
        const box = window.Insights.tickBox(el("input", { type: "checkbox", checked: i.student_done, "aria-label": "Done: " + i.name }),
          (done) => api("/api/recovery/plans/" + p.id + "/items/" + encodeURIComponent(i.id) + "/done", { done }), redraw);
        return el("li", { class: i.student_done ? "is-done" : "" }, [box, el("div", { class: "todo-main" }, [
          el("span", { class: "todo-name" }, [i.kind ? el("span", { class: "kind kind-" + i.kind, text: i.kind }) : null, i.url ? el("a", { href: i.url, target: "_blank", rel: "noopener", text: i.name }) : el("span", { text: i.name }), i.decision === "modified" ? el("span", { class: "pill", text: "Modified" }) : null]),
          el("span", { class: "muted", text: i.course + (i.due ? " · by " + day(i.due) : "") }),
          i.note ? el("span", { class: "todo-note", text: i.note }) : null,
        ])]);
      }))]));
    }
    if (excused.length) out.push(el("details", { class: "sheet pad" }, [el("summary", { class: "sheet-h", text: plural(excused.length, "thing") + " you don't need to turn in" }),
      el("p", { class: "muted", text: "Excused: good to look over, but they won't count against you." }),
      el("ul", { class: "plain ri-list" }, excused.map((i) => el("li", {}, [el("span", { text: i.name }), el("span", { class: "muted", text: " · " + i.course }), i.note ? el("span", { class: "ri-note", text: i.note }) : null])))]));
    const notes = p.courses.filter((c) => c.notes);
    if (notes.length) out.push(el("section", { class: "sheet pad" }, [el("h2", { class: "sheet-h", text: "From your teachers" }),
      ...notes.map((c) => el("div", { class: "teacher-note-block" }, [el("strong", { text: c.name }), el("p", { class: "teacher-note", text: c.notes }), el("span", { class: "muted", text: (c.teacher_names || []).join(", ") })]))]));
    return out;
  }

  function coordinatorTools(p, redraw) {
    const msg = el("p", { class: "status", role: "status" });
    const remind = el("button", { type: "button", class: "control", text: "Remind teachers who haven't filled in", disabled: !p.courses.some((c) => c.status === "waiting") });
    remind.addEventListener("click", async () => {
      const done = busy(remind, "Sending…");
      try { const out = await api("/api/recovery/plans/" + p.id + "/remind", {}); flash = "Sent " + plural(out.sent, "reminder") + "."; redraw(out); return; }
      catch (e) { msg.textContent = e.message; msg.className = "status error"; }
      done();
    });
    const unsent = p.status !== "closed" && p.messaged_tracked ? p.courses.filter((c) => c.status === "waiting").flatMap((c) => (c.teachers || []).filter((t) => !t.messaged_at)) : [];
    const first = unsent.length ? el("button", { type: "button", class: "control primary", text: "Message " + plural(new Set(unsent.map((t) => t.id)).size, "teacher") + " not messaged yet" }) : null;
    if (first) first.addEventListener("click", async () => {
      const done = busy(first, "Sending…");
      try { const out = await api("/api/recovery/plans/" + p.id + "/notify", {}); flash = out.later ? "Teachers will see it in their next summary email." : "Sent " + plural(out.sent, "message") + "."; redraw(out); }
      catch (e) { done(); msg.textContent = e.message; msg.className = "status error"; }
    });
    const toggle = el("button", { type: "button", class: "control", text: p.status === "closed" ? "Reopen the plan" : "Close the plan (the student is caught up)" });
    toggle.addEventListener("click", async () => {
      try { redraw(await api("/api/recovery/plans/" + p.id + "/status", { status: p.status === "closed" ? "open" : "closed" })); } catch (e) { msg.textContent = e.message; msg.className = "status error"; }
    });
    const del = el("button", { type: "button", class: "control danger-quiet", text: "Delete this plan" });
    del.addEventListener("click", async () => {
      if (!confirm("Delete " + p.student_name + "'s plan for good? Teachers' parts go too. Changes already made in Canvas stay.")) return;
      try { await api("/api/recovery/plans/" + p.id + "/delete", {}); base = await api("/api/recovery"); flash = "Plan deleted."; location.hash = "#all"; } catch (e) { msg.textContent = e.message; msg.className = "status error"; }
    });
    const addId = el("input", { type: "text", inputmode: "numeric", placeholder: "Canvas course ID", "aria-label": "Canvas course ID", class: "narrow" });
    const addName = el("input", { type: "text", placeholder: "Name, e.g. Robotics (leadership)", "aria-label": "Course name" });
    const add = el("button", { type: "button", class: "control", text: "Add a class", on: { click: async () => {
      if (!/^\d+$/.test(addId.value.trim())) return addId.focus();
      try { redraw(await api("/api/recovery/plans/" + p.id + "/courses", { add: { id: addId.value.trim(), name: addName.value } })); } catch (e) { msg.textContent = e.message; msg.className = "status error"; }
    } } });
    const removeSel = el("select", { "aria-label": "Class to take out" }, [el("option", { value: "", text: "Take out a class…" }), ...p.courses.map((c) => el("option", { value: String(c.course_id), text: c.name }))]);
    removeSel.addEventListener("change", async () => {
      if (!removeSel.value || !confirm("Take this class out of the plan?")) { removeSel.value = ""; return; }
      try { redraw(await api("/api/recovery/plans/" + p.id + "/courses", { remove: removeSel.value })); } catch (e) { msg.textContent = e.message; msg.className = "status error"; }
    });
    return el("section", { class: "sheet pad" }, [el("h2", { class: "sheet-h", text: "Coordinator" }),
      el("div", { class: "row wrap" }, [first, remind, toggle]),
      el("details", {}, [el("summary", { text: "Change the classes" }), el("div", { class: "row wrap" }, [addId, addName, add, removeSel])]),
      p.log.length ? el("details", {}, [el("summary", { text: "History" }), el("ul", { class: "plain small" }, p.log.map((h) => el("li", { text: shortDate(h.at) + " · " + h.by + ": " + h.what })))]) : null,
      el("div", { class: "form-foot" }, del), msg]);
  }

  // --- Page ------------------------------------------------------------------------------

  async function route() {
    const mine = ++routeSeq;
    const h = location.hash.slice(1);
    const me = base.me;
    const tabs = [];
    if (base.mine.length) tabs.push(["mine", "My plan"]);
    if (base.teaching.length || (!me.student && !me.coordinator)) tabs.push(["teaching", "My students"]);
    if (me.coordinator) tabs.push(["all", "All plans"], ["new", "Start a plan"]);
    const cur = h.startsWith("plan/") ? "" : (tabs.find((t) => t[0] === h) || tabs[0] || [""])[0];
    nav.replaceChildren(...tabs.map(([k, t]) => el("a", { href: "#" + k, "aria-current": k === cur ? "page" : null, text: t })));
    nav.hidden = tabs.length < 2;
    $("loading").hidden = true;
    view.hidden = false;
    $("actions").replaceChildren();
    if (h.startsWith("plan/")) return drawPlan(h.slice(5).split("/")[0], mine);
    if (cur === "new" && me.coordinator) return drawNew();
    if (cur === "all" && me.coordinator) return drawAll();
    if (cur === "teaching") return drawTeaching();
    if (cur === "mine") return drawMine();
    setHead("Work recovery");
    view.replaceChildren(status("", "Nothing here for you. A coordinator starts a plan when a student comes back from a long absence or joins mid-year."));
  }

  $("kicker").dataset.school = $("kicker").textContent;
  window.addEventListener("hashchange", () => { if (base) route(); });
  // While the page is open, the list keeps itself current (common.js live).
  window.Insights.liveData("/api/recovery", () => base, (d) => { if (!base) return; base = d; return route(); });
  I.cached("/api/recovery", 30000).then((out) => { base = out; route(); guides(); })
    .catch((e) => { $("status").textContent = e.message; $("status").className = "status error"; });

  // Step-by-step guide (guides.js) for coordinators starting a plan.
  function guides() {
    if (!I.guides || !(base.me && base.me.coordinator)) return;
    I.guides("recovery", [{ id: "recovery-start", title: "Start a work recovery plan", auto: true, steps: [
      { title: "Choose the student", text: "Choose why (back from a long absence, or joining mid-year), then the student: their classes appear below. Set the days away and when teachers should fill in their part.", go: "#new", goText: "Open Start a plan", target: "input[placeholder=\"Type a student's name\"]" },
      { title: "A note for teachers", text: "What teachers should keep in mind while they decide what's essential. Keep medical details out: every teacher on the plan reads this.", target: "textarea" },
      { title: "Start it", text: "Start the plan asks each teacher to sort their missed work into required, modified and excused.", target: "Start the plan", done: () => /^#plan\//.test(location.hash) },
      { title: "Follow it through", text: "Open plans shows who each plan is waiting on. Message a teacher who hasn't filled in their part, or fill it in for them.", go: "#open", target: "Open plans" },
      { title: "Review, then share", text: "Once every class is in, mark the plan reviewed and share it with the student, who then sees what to do and by when.", target: /^Share with / },
    ] }]);
  }
})();
