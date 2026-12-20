// College counseling: questionnaires, college lists and letters of
// recommendation. Students answer and keep their list; teachers answer
// letter requests; counselors see it all.
(function () {
  "use strict";

  const I = window.Insights;
  const { el, status, plural, api, busy, day, shortDate, field } = I;
  const $ = (id) => document.getElementById(id);
  const view = $("view");
  const nav = $("views");
  let base = null;   // /api/counseling
  let routeSeq = 0;
  let flash = "";
  const SCHOOL = $("kicker").textContent;

  function setHead(title, kicker) { $("title").textContent = title; $("kicker").textContent = kicker || SCHOOL; }
  function flashNode() { if (!flash) return null; const n = status("ok", flash); flash = ""; return n; }
  function stagePill(s) { return el("span", { class: "stage stage-" + s.toLowerCase(), text: s }); }
  function recPill(s) { return el("span", { class: "state rec-" + s, text: base.rec_states[s] || s }); }
  const on = (part) => !base.parts || base.parts.includes(part);
  function gradeYears() { const s = base.senior_class; return [s, s + 1, s + 2, s + 3]; }
  function yearLabel(y) { const g = 12 - (y - base.senior_class); return "Class of " + y + (g >= 9 && g <= 12 ? " (grade " + g + ")" : ""); }
  function download(name, rows) {
    const csv = rows.map((r) => r.map((v) => { const s = String(v === null || v === undefined ? "" : v); return /[",\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s; }).join(",")).join("\n");
    const a = el("a", { href: URL.createObjectURL(new Blob([csv], { type: "text/csv" })), download: name });
    document.body.append(a); a.click(); a.remove();
  }

  // --- Questions: one renderer for answering, requests and previews ---------------------

  function questionInput(q, value, set) {
    const id = "q-" + q.id + "-" + Math.random().toString(36).slice(2, 7);
    let input;
    if (q.type === "long") {
      input = el("textarea", { id, rows: "5", maxlength: "6000" });
      input.value = value || "";
      input.addEventListener("input", () => set(input.value));
    } else if (q.type === "choice" || q.type === "scale") {
      const opts = q.type === "scale" ? ["1", "2", "3", "4", "5"] : q.options;
      input = el("div", { class: q.type === "scale" ? "scale-row" : "checks stacked", role: "radiogroup", "aria-labelledby": id + "-l" }, opts.map((o) => {
        const r = el("input", { type: "radio", name: id, value: o, checked: value === o });
        r.addEventListener("change", () => set(o));
        return el("label", { class: q.type === "scale" ? "scale-opt" : "check" }, [r, el("span", { text: " " + o })]);
      }));
    } else if (q.type === "multi") {
      const chosen = new Set(Array.isArray(value) ? value : []);
      input = el("div", { class: "checks stacked", role: "group", "aria-labelledby": id + "-l" }, q.options.map((o) => {
        const b = el("input", { type: "checkbox", value: o, checked: chosen.has(o) });
        b.addEventListener("change", () => { b.checked ? chosen.add(o) : chosen.delete(o); set([...chosen]); });
        return el("label", { class: "check" }, [b, " " + o]);
      }));
    } else {
      input = el("input", { id, type: q.type === "date" ? "date" : q.type === "number" ? "number" : "text", maxlength: "500", value: value || "" });
      input.addEventListener("input", () => set(input.value));
    }
    const grouped = q.type === "choice" || q.type === "scale" || q.type === "multi";
    return el("div", { class: "field question" }, [
      el(grouped ? "p" : "label", { class: "q-label", id: id + "-l", for: grouped ? null : id }, [q.label, q.required ? el("span", { class: "req", "aria-label": "required", text: " *" }) : null]),
      q.help ? el("p", { class: "hint", text: q.help }) : null,
      q.type === "scale" ? el("p", { class: "hint scale-ends", text: "1 = not at all · 5 = very much" }) : null,
      input,
    ]);
  }

  function answerView(q, v) {
    if (v === undefined || v === null || v === "" || (Array.isArray(v) && !v.length)) return el("p", { class: "muted", text: "No answer" });
    return el("p", { class: "answer-text", text: Array.isArray(v) ? v.join(", ") : String(v) });
  }

  // --- Students -------------------------------------------------------------------------

  function drawStudentForms() {
    const s = base.student;
    setHead("College counseling", s.class_of ? "Class of " + s.class_of : SCHOOL);
    const open = s.forms.filter((f) => f.status === "open");
    const todo = open.filter((f) => f.mine.status !== "submitted");
    const done = s.forms.filter((f) => f.mine.status === "submitted");
    view.replaceChildren(...[flashNode(),
      el("p", { class: "lede" }, todo.length ? [el("strong", { text: plural(todo.length, "questionnaire") }), " for your counselor."] : "Nothing to fill in right now."),
      todo.length ? el("ul", { class: "plain todo-cards" }, todo.map((f) => el("li", {}, el("a", { class: "todo-card" + (f.due ? " urgent" : ""), href: "#form/" + f.id }, [
        el("strong", { class: "todo-title", text: f.title }),
        el("span", { class: "todo-detail", text: f.mine.status === "draft" ? "Started: finish and send it" : plural(f.questions.length, "question") }),
        f.due ? el("span", { class: "todo-due", text: "Due " + day(f.due) }) : null])))) : null,
      done.length ? el("section", { class: "sheet pad" }, [el("h2", { class: "sheet-h", text: "Sent" }),
        el("ul", { class: "plain" }, done.map((f) => el("li", {}, [el("a", { href: "#form/" + f.id, text: f.title }), el("span", { class: "muted", text: " · sent " + shortDate(f.mine.submitted_at) + (f.status === "open" ? " (you can still change it)" : "") })])))]) : null,
    ].filter(Boolean));
  }

  function drawAnswer(qid) {
    const s = base.student;
    const f = s.forms.find((x) => x.id === qid);
    if (!f) { view.replaceChildren(status("error", "That questionnaire isn't open for you.")); return; }
    setHead(f.title, f.due ? "Due " + day(f.due) : "College counseling");
    const values = Object.assign({}, f.mine.answers || {});
    const closed = f.status !== "open";
    const msg = el("div", { "aria-live": "polite" });
    const saveBtn = el("button", { type: "button", class: "control", text: "Save for later" });
    const sendBtn = el("button", { type: "button", class: "control primary", text: f.mine.status === "submitted" ? "Send changes" : "Send to my counselor" });
    let dirty = false, timer = null;
    const autosave = () => { dirty = true; clearTimeout(timer); timer = setTimeout(() => save(false, null), 4000); };
    async function save(submit, btn) {
      clearTimeout(timer);
      const done = btn ? busy(btn, submit ? "Sending…" : "Saving…") : () => {};
      try {
        base.student = await api("/api/counseling/answers/" + qid, { answers: values, submit });
        dirty = false;
        if (submit) { flash = "Sent. Thank you!"; location.hash = "#forms"; return; }
        msg.replaceChildren(status("ok", "Saved " + new Date().toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" }) + "."));
      } catch (e) { msg.replaceChildren(status("error", e.message)); }
      done();
    }
    saveBtn.addEventListener("click", () => save(false, saveBtn));
    sendBtn.addEventListener("click", () => save(true, sendBtn));
    window.onbeforeunload = () => (dirty ? true : undefined);
    view.replaceChildren(...[
      el("p", { class: "back" }, el("a", { href: "#forms", text: "← College counseling" })),
      f.intro ? el("div", { class: "intro sheet pad" }, f.intro.split(/\n+/).map((t) => el("p", { text: t }))) : null,
      closed ? status("", "This questionnaire is closed, so your answers can't change now.") : null,
      el("form", { class: "sheet pad answer-form", novalidate: true }, f.questions.map((q) => {
        const node = questionInput(q, values[q.id], (v) => { values[q.id] = v; autosave(); });
        if (closed) node.querySelectorAll("input,textarea").forEach((x) => { x.disabled = true; });
        return node;
      })),
      closed ? null : el("div", { class: "form-foot sticky-foot" }, [el("span", { class: "muted small", text: "Saves as you go." }), saveBtn, sendBtn]), msg,
    ].filter(Boolean));
  }

  function collegeEditor(s, url, onSaved, label) {
    const rows = (s.colleges || []).map((c) => Object.assign({}, c));
    const box = el("div", { class: "college-rows" });
    const msg = el("p", { class: "status", role: "status" });
    const saveBtn = el("button", { type: "button", class: "control primary", text: label || "Save my list" });
    const sel = (opts, value, set, label) => {
      const x = el("select", { "aria-label": label }, opts.map((o) => el("option", { value: o, text: o })));
      x.value = value; x.addEventListener("change", () => { set(x.value); mark(); });
      return x;
    };
    const mark = () => { msg.textContent = "Not saved yet."; msg.className = "status"; };
    function draw() {
      rows.sort((a, b) => (a.deadline || "9").localeCompare(b.deadline || "9"));
      box.replaceChildren(el("div", { class: "college-row head", "aria-hidden": "true" }, ["College", "Plan", "Deadline", "Where it stands", ""].map((t) => el("span", { text: t }))),
        ...rows.map((c, i) => {
          const name = el("input", { type: "text", value: c.name, maxlength: "160", "aria-label": "College", placeholder: "College or university" });
          name.addEventListener("input", () => { c.name = name.value; mark(); });
          const dl = el("input", { type: "date", value: c.deadline || "", "aria-label": "Deadline" });
          dl.addEventListener("change", () => { c.deadline = dl.value; mark(); });
          const late = c.deadline && c.deadline < base.today && (c.stage === "Considering" || c.stage === "Applying");
          return el("div", { class: "college-row stage-row-" + (c.stage || "").toLowerCase() + (late ? " late" : "") }, [name,
            sel(base.plans, c.plan || "Regular Decision", (v) => { c.plan = v; }, "Plan"), dl,
            sel(base.stages, c.stage || "Considering", (v) => { c.stage = v; draw(); }, "Where it stands"),
            el("button", { type: "button", class: "control danger-quiet small", text: "Remove", "aria-label": "Remove " + (c.name || "this college"), on: { click: () => { rows.splice(i, 1); mark(); draw(); } } })]);
        }));
      if (!rows.length) box.append(el("p", { class: "muted", text: "No colleges yet. Add the ones you're looking at: you can change it any time." }));
    }
    saveBtn.addEventListener("click", async () => {
      const done = busy(saveBtn, "Saving…");
      try { const out = await api(url, { colleges: rows.filter((c) => c.name.trim()) }); msg.textContent = "Saved."; msg.className = "status ok"; onSaved(out); }
      catch (e) { msg.textContent = e.message; msg.className = "status error"; }
      done();
    });
    draw();
    return el("div", {}, [box, el("div", { class: "form-foot" }, [
      el("button", { type: "button", class: "control", text: "Add a college", on: { click: () => { rows.push({ name: "", plan: "Regular Decision", deadline: "", stage: "Considering" }); draw(); box.querySelector(".college-row:last-child input").focus(); } } }),
      saveBtn]), msg]);
  }

  function drawStudentColleges() {
    const s = base.student;
    setHead("My colleges", s.class_of ? "Class of " + s.class_of : SCHOOL);
    const p = s.progress;
    view.replaceChildren(
      el("p", { class: "lede" }, s.colleges.length ? [el("strong", { text: plural(s.colleges.length, "college") }), p.next_deadline ? ". Next deadline " + day(p.next_deadline) + "." : "."] : "Keep your list here: your counselor sees it and can help with deadlines."),
      el("section", { class: "sheet pad" }, [collegeEditor(s, "/api/counseling/students/" + s.student_id + "/colleges", (out) => { base.student = Object.assign(base.student, out); })]),
    );
  }

  function drawStudentLetters() {
    const s = base.student;
    setHead("Letters of recommendation", s.class_of ? "Class of " + s.class_of : SCHOOL);
    const active = s.recs.filter((r) => r.status !== "withdrawn");
    const parts = [flashNode()];
    if (base.rec.note) parts.push(el("div", { class: "sheet pad intro" }, base.rec.note.split(/\n+/).map((t) => el("p", { text: t }))));
    parts.push(el("section", { class: "sheet pad" }, [el("h2", { class: "sheet-h", text: "Your requests" }),
      active.length ? el("ul", { class: "plain rec-list" }, active.map((r) => el("li", {}, [
        el("div", {}, [el("strong", { text: r.teacher_name }), el("span", { class: "muted", text: " · " + r.course })]),
        recPill(r.status),
        r.teacher_note ? el("p", { class: "teacher-note", text: r.teacher_note }) : null,
        r.status === "requested" || r.status === "accepted" ? el("button", { type: "button", class: "control danger-quiet small", text: "Withdraw", on: { click: async () => {
          if (!confirm("Withdraw your request to " + r.teacher_name + "?")) return;
          try { base.student = await api("/api/counseling/recs/" + r.id + "/withdraw", {}); route(); } catch (e) { alert(e.message); }
        } } }) : null,
      ]))) : el("p", { class: "muted", text: "You haven't asked anyone yet." })]));
    if (!s.can_request) parts.push(status("", "Letter requests open for your class year when your counselor says so."));
    else if (active.filter((r) => r.status !== "declined").length < base.rec.max) parts.push(requestForm(s));
    view.replaceChildren(...parts.filter(Boolean));
  }

  function requestForm(s) {
    const box = el("section", { class: "sheet pad" }, [el("h2", { class: "sheet-h", text: "Ask a teacher" }), status("", "Loading your teachers from Canvas…")]);
    api("/api/counseling/teachers").then((out) => {
      const asked = new Set(s.recs.filter((r) => r.status !== "withdrawn").map((r) => r.teacher_id));
      const teachers = out.teachers.filter((t) => !asked.has(t.id));
      const pick = el("select", { "aria-label": "Teacher" }, [el("option", { value: "", text: "Choose a teacher" }), ...teachers.map((t) => el("option", { value: String(t.id), text: t.name + " (" + t.courses.slice(0, 2).join(", ") + (t.courses.length > 2 ? "…" : "") + ")" }))]);
      const course = el("input", { type: "text", maxlength: "200", placeholder: "Which class or classes" });
      pick.addEventListener("change", () => { const t = teachers.find((x) => String(x.id) === pick.value); course.value = t ? t.courses.join(", ") : ""; });
      const values = {};
      const msg = el("div", { "aria-live": "polite" });
      const send = el("button", { type: "button", class: "control primary", text: "Send the request" });
      send.addEventListener("click", async () => {
        if (!pick.value) return msg.replaceChildren(status("error", "Choose a teacher."));
        const done = busy(send, "Sending…");
        try {
          base.student = await api("/api/counseling/recs", { teacher_id: pick.value, course: course.value, answers: values });
          flash = "Sent. Your teacher will see your answers and reply in Insights.";
          route();
        } catch (e) { done(); msg.replaceChildren(status("error", e.message)); }
      });
      box.replaceChildren(el("h2", { class: "sheet-h", text: "Ask a teacher" }),
        el("p", { class: "muted", text: "Ask in person first, then send this. Your answers go to that teacher only, to help them write about you." + (base.rec.due ? " Ask by " + day(base.rec.due) + "." : "") }),
        el("div", { class: "form-grid" }, [field("Teacher", pick), field("Class", course)]),
        ...base.rec.questions.map((q) => questionInput(q, "", (v) => { values[q.id] = v; })),
        el("div", { class: "form-foot" }, send), msg);
    }).catch((e) => box.replaceChildren(status("error", e.message)));
    return box;
  }

  // --- Teachers: letter requests ------------------------------------------------------------

  function drawTeacherLetters() {
    setHead("Letter requests");
    const rows = base.letters;
    // Still to do: answer a request, or send a letter you said you'd write.
    const todo = rows.filter((r) => r.status === "requested" || r.status === "accepted");
    const rest = rows.filter((r) => !todo.includes(r));
    view.replaceChildren(...[flashNode(),
      rows.length ? I.asked({ lede: "Answer each request, then mark the letter sent once it's in. Letters you've finished are below.", none: "You've answered every request.",
        items: todo.map((r) => ({ node: letterCard(r) })) }) : el("p", { class: "lede", text: "No letter requests." }),
      rest.length ? I.fullHeading("Finished", "Letters you've sent or declined.") : null,
      ...rest.map((r) => letterCard(r)),
    ].filter(Boolean));
  }

  function letterCard(r) {
    const note = el("textarea", { rows: "2", maxlength: "1000", placeholder: "Note for the student (needed if you decline)" });
    note.value = r.teacher_note || "";
    const msg = el("p", { class: "status", role: "status" });
    const act = (st) => async (e) => {
      const done = busy(e.target, "Saving…");
      try { base = await api("/api/counseling/students/" + r.student_id + "/recs/" + r.id, { status: st, note: note.value }); I.keepScroll(route); }
      catch (err) { done(); msg.textContent = err.message; msg.className = "status error"; }
    };
    const buttons = r.status === "requested" ? [el("button", { type: "button", class: "control primary", text: "I'll write it", on: { click: act("accepted") } }), el("button", { type: "button", class: "control", text: "I can't", on: { click: act("declined") } })]
      : r.status === "accepted" ? [el("button", { type: "button", class: "control primary", text: "Mark it sent", on: { click: act("submitted") } })]
      : [el("button", { type: "button", class: "control quiet", text: "Undo", on: { click: act(r.status === "submitted" ? "accepted" : "requested") } })];
    return el("details", { class: "sheet pad letter", open: r.status === "requested" || r.status === "accepted" }, [
      el("summary", { class: "letter-head" }, [el("strong", { text: r.student_name }), el("span", { class: "muted", text: (r.class_of ? " · Class of " + r.class_of : "") + " · " + r.course }), recPill(r.status),
        el("span", { class: "muted small", text: "Asked " + shortDate(r.requested_at) + (r.first_deadline ? " · first deadline " + day(r.first_deadline) : "") })]),
      el("dl", { class: "answers" }, (r.questions || []).flatMap((q) => [el("dt", { text: q.label }), el("dd", {}, answerView(q, (r.answers || {})[q.id]))])),
      ...(r.shared || []).map((f) => el("details", { class: "shared-form" }, [el("summary", { text: f.title + " (shared by the counselor)" }),
        el("dl", { class: "answers" }, f.questions.flatMap((q) => [el("dt", { text: q.label }), el("dd", {}, answerView(q, (f.answers || {})[q.id]))]))])),
      r.status === "requested" || r.status === "declined" ? note : null,
      el("div", { class: "form-foot" }, buttons), msg,
    ]);
  }

  // --- Counselors -------------------------------------------------------------------------

  const caseState = { cls: "", q: "", sort: "name" };
  async function drawCaseload(mine) {
    setHead("College counseling", "Students");
    view.replaceChildren(status("", "Loading students…"));
    let d;
    try { d = await I.cached("/api/counseling/caseload", 60000); } catch (e) { if (mine === routeSeq) view.replaceChildren(status("error", e.message)); return; }
    if (mine !== routeSeq) return;
    if (!caseState.cls) caseState.cls = String(d.years.includes(base.senior_class) ? base.senior_class : d.years[0] || "");
    const yearSel = el("select", { "aria-label": "Class year" }, [el("option", { value: "all", text: "Every class year" }), ...d.years.map((y) => el("option", { value: String(y), text: yearLabel(y) }))]);
    yearSel.value = caseState.cls;
    const q = el("input", { type: "search", placeholder: "Search students", "aria-label": "Search", value: caseState.q });
    const sort = el("select", { "aria-label": "Sort" }, [["name", "Name"], ...(on("lists") ? [["deadline", "Next deadline"]] : []), ...(on("questionnaires") ? [["forms", "Fewest questionnaires done"]] : []), ...(on("letters") ? [["recs", "Fewest letters"]] : [])].map(([v, t]) => el("option", { value: v, text: t })));
    sort.value = caseState.sort;
    const body = el("div", { class: "table-wrap" });
    const count = el("p", { class: "req-count", role: "status" });
    const draw = () => {
      caseState.cls = yearSel.value; caseState.q = q.value; caseState.sort = sort.value;
      const term = q.value.trim().toLowerCase();
      const rows = d.students.filter((s) => (caseState.cls === "all" || String(s.class_of) === caseState.cls) && (!term || s.name.toLowerCase().includes(term)));
      const by = { name: (a, b) => a.name.localeCompare(b.name), deadline: (a, b) => (a.progress.next_deadline || "9").localeCompare(b.progress.next_deadline || "9"),
        forms: (a, b) => (a.progress.forms_done - a.progress.forms_open) - (b.progress.forms_done - b.progress.forms_open), recs: (a, b) => a.progress.recs_writing - b.progress.recs_writing };
      rows.sort(by[caseState.sort]);
      count.textContent = plural(rows.length, "student");
      body.replaceChildren(rows.length ? el("table", { class: "case-t", "data-sort": "counseling-students" }, [
        el("thead", {}, el("tr", {}, ["Student", ...(on("questionnaires") ? ["Questionnaires"] : []), ...(on("letters") ? ["Letters"] : []),
          ...(on("lists") ? ["Colleges", "Next deadline", "Results"] : [])].map((t) => el("th", { scope: "col", text: t })))),
        el("tbody", {}, rows.map((s) => {
          const p = s.progress;
          return el("tr", {}, [
            el("th", { scope: "row" }, [el("a", { href: "#student/" + s.student_id, text: s.name }), caseState.cls === "all" && s.class_of ? el("span", { class: "muted", text: " · " + s.class_of }) : null]),
            on("questionnaires") ? el("td", { class: p.forms_open && p.forms_done < p.forms_open ? "hot" : "" , text: p.forms_open ? p.forms_done + " of " + p.forms_open : "–" }) : null,
            on("letters") ? el("td", { text: p.recs ? p.recs_writing + " writing" + (p.recs_sent ? ", " + p.recs_sent + " sent" : "") + (p.recs > p.recs_writing ? " (" + (p.recs - p.recs_writing) + " waiting)" : "") : "–" }) : null,
            on("lists") ? el("td", { text: p.colleges ? p.colleges + (p.submitted ? " · " + p.submitted + " sent" : "") : "–" }) : null,
            on("lists") ? el("td", { class: "when", "data-sort-value": p.next_deadline || "", text: p.next_deadline ? day(p.next_deadline) : "" }) : null,
            on("lists") ? el("td", { text: p.enrolling ? "Enrolling: " + p.enrolling : p.admitted ? p.admitted + " admitted" : "" }) : null,
          ].filter(Boolean));
        })),
      ]) : el("p", { class: "empty", text: d.students.length ? "Nothing matches." : "No students yet. They appear once the 4-year planner has read every student from Canvas, or as students open College counseling." }));
    };
    [yearSel, sort].forEach((x) => x.addEventListener("change", draw));
    q.addEventListener("input", draw);
    view.replaceChildren(el("section", { class: "sheet" }, [el("div", { class: "tools req-tools" }, [el("div", { class: "search" }, q), yearSel, sort]), count, body]));
    draw();
  }

  async function drawStudent(sid, mine) {
    view.replaceChildren(status("", "Loading…"));
    let s;
    try { s = await api("/api/counseling/students/" + encodeURIComponent(sid)); } catch (e) { if (mine === routeSeq) view.replaceChildren(status("error", e.message)); return; }
    if (mine !== routeSeq) return;
    setHead(s.name, (s.class_of ? "Class of " + s.class_of : "") + (s.email ? " · " + s.email : ""));
    const copy = el("button", { type: "button", class: "control quiet small", text: "Copy email", on: { click: (e) => I.copyText(s.email, e.target) } });
    const p = s.progress;
    const forms = s.forms.filter((f) => f.status !== "draft");
    const note = el("textarea", { rows: "3", maxlength: "4000", placeholder: "A note only counselors see: a meeting, a call with family, something to remember." });
    const kind = el("select", { "aria-label": "Kind of note" }, [["note", "Note"], ["meeting", "Meeting"], ["family", "Family contact"]].map(([v, t]) => el("option", { value: v, text: t })));
    const nmsg = el("p", { class: "status", role: "status" });
    const addNote = el("button", { type: "button", class: "control", text: "Add note", on: { click: async () => {
      if (!note.value.trim()) return note.focus();
      try { await api("/api/counseling/students/" + sid + "/notes", { text: note.value, kind: kind.value }); I.keepScroll(() => drawStudent(sid, routeSeq)); } catch (e) { nmsg.textContent = e.message; nmsg.className = "status error"; }
    } } });
    view.replaceChildren(...[
      el("p", { class: "back" }, [el("a", { href: "#students", text: "← Students" }), el("span", { class: "sep", "aria-hidden": "true", text: " · " }), el("a", { href: "/students#" + sid, text: "Profile" }), " ", copy]),
      el("div", { class: "figures" }, [
        on("questionnaires") ? figure(p.forms_open ? p.forms_done + "/" + p.forms_open : "–", "questionnaires sent") : null,
        on("letters") ? figure(String(p.recs_writing), "teachers writing") : null, on("lists") ? figure(String(p.colleges), "colleges") : null,
        on("lists") ? figure(String(p.submitted), "applications sent") : null, on("lists") ? figure(p.next_deadline ? day(p.next_deadline) : "–", "next deadline") : null,
      ].filter(Boolean)),
      on("lists") ? el("section", { class: "sheet pad" }, [el("h2", { class: "sheet-h", text: "College list" }), collegeEditor(s, "/api/counseling/students/" + sid + "/colleges", () => {}, "Save list")]) : null,
      !on("letters") ? null : el("section", { class: "sheet pad" }, [el("h2", { class: "sheet-h", text: "Letters of recommendation" }),
        s.recs.length ? el("ul", { class: "plain rec-list" }, s.recs.map((r) => el("li", {}, [el("div", {}, [el("strong", { text: r.teacher_name }), el("span", { class: "muted", text: " · " + r.course + " · asked " + shortDate(r.requested_at) })]), recPill(r.status), r.teacher_note ? el("p", { class: "teacher-note", text: r.teacher_note }) : null])))
          : el("p", { class: "muted", text: "No requests yet." })]),
      ...forms.map((f) => el("details", { class: "sheet pad" }, [el("summary", { class: "sheet-h" }, [f.title, " ", el("span", { class: "state " + (f.mine.status === "submitted" ? "state-approved" : f.mine.status === "draft" ? "state-pending" : "state-none"), text: f.mine.status === "submitted" ? "Sent " + shortDate(f.mine.submitted_at) : f.mine.status === "draft" ? "Started" : "Not started" })]),
        el("dl", { class: "answers" }, f.questions.flatMap((q) => [el("dt", { text: q.label }), el("dd", {}, answerView(q, (f.mine.answers || {})[q.id]))]))])),
      !on("notes") ? null : el("section", { class: "sheet pad" }, [el("h2", { class: "sheet-h", text: "Counselor notes" }), el("p", { class: "muted", text: "Only counselors see these." }),
        el("div", { class: "row wrap" }, [kind]), note, el("div", { class: "form-foot" }, addNote), nmsg,
        (s.notes || []).length ? el("ul", { class: "plain notes-list" }, s.notes.map((n) => el("li", {}, [el("span", { class: "muted small", text: shortDate(n.at) + " · " + n.by + (n.kind && n.kind !== "note" ? " · " + (n.kind === "meeting" ? "Meeting" : "Family contact") : "") }), el("p", { text: n.text })]))) : null]),
    ].filter(Boolean));
  }

  function figure(value, label) { return el("div", { class: "figure" }, [el("span", { class: "value", text: value }), el("span", { class: "label", text: label })]); }

  function drawForms() {
    setHead("Questionnaires", "College counseling");
    const qs = base.questionnaires || [];
    const order = { open: 0, draft: 1, closed: 2 };
    const sorted = qs.slice().sort((a, b) => order[a.status] - order[b.status] || (b.created_at || "").localeCompare(a.created_at || ""));
    view.replaceChildren(...[flashNode(),
      el("div", { class: "actions-bar" }, [el("a", { class: "control primary", href: "#form/new", text: "New questionnaire" })]),
      el("section", { class: "sheet" }, [el("h2", { class: "sheet-h", text: "Your questionnaires" }), sorted.length ? el("ul", { class: "plain form-list" }, sorted.map((q) => el("li", {}, [
        el("div", {}, [el("a", { href: "#form/" + q.id + "/responses", text: q.title }), el("span", { class: "muted", text: " · " + (q.class_of.length ? q.class_of.map((y) => "Class of " + y).join(", ") : "Every class year") + (q.due ? " · due " + day(q.due) : "") })]),
        el("span", { class: "state state-" + (q.status === "open" ? "approved" : q.status === "draft" ? "pending" : "none"), text: q.status === "open" ? "Open" : q.status === "draft" ? "Draft" : "Closed" }),
        el("a", { class: "control quiet small", href: "#form/" + q.id + "/edit", text: "Edit" }),
      ]))) : el("p", { class: "empty", text: "None yet. Start one from scratch or from one of the starting points." })]),
      el("section", { class: "sheet pad" }, [el("h2", { class: "sheet-h", text: "Starting points" }), el("p", { class: "muted", text: "From the forms the office used before. Copy one, change anything, then open it for a class year." }),
        el("ul", { class: "plain form-list" }, base.templates.map((t) => el("li", {}, [el("span", {}, [el("strong", { text: t.title }), el("span", { class: "muted", text: " · " + plural(t.questions.length, "question") })]),
          el("a", { class: "control small", href: "#form/new/" + t.key, text: "Use this" })])))]),
    ].filter(Boolean));
  }

  function drawBuilder(qid, templateKey) {
    const existing = (base.questionnaires || []).find((q) => q.id === qid);
    const t = templateKey ? base.templates.find((x) => x.key === templateKey) : null;
    const src = existing || t || { title: "", intro: "", questions: [{ id: "", type: "long", label: "", help: "", required: true }] };
    const draft = { id: existing ? existing.id : "", title: src.title, intro: src.intro || "", due: (existing && existing.due) || "",
      status: (existing && existing.status) || "draft", class_of: (existing && existing.class_of.slice()) || [base.senior_class],
      questions: JSON.parse(JSON.stringify(src.questions)),
      share_with_letters: existing ? !!existing.share_with_letters : !!(t && t.key === "activities") };
    setHead(existing ? "Edit questionnaire" : "New questionnaire", "College counseling");
    const title = el("input", { type: "text", value: draft.title, maxlength: "200" });
    title.addEventListener("input", () => { draft.title = title.value; });
    const intro = el("textarea", { rows: "4", maxlength: "4000" });
    intro.value = draft.intro;
    intro.addEventListener("input", () => { draft.intro = intro.value; });
    const due = el("input", { type: "date", value: draft.due });
    due.addEventListener("change", () => { draft.due = due.value; });
    const statusSel = el("select", {}, [["draft", "Draft: students don't see it"], ["open", "Open: students can answer"], ["closed", "Closed: answers kept, no changes"]].map(([v, x]) => el("option", { value: v, text: x })));
    statusSel.value = draft.status;
    statusSel.addEventListener("change", () => { draft.status = statusSel.value; });
    const years = el("div", { class: "checks" }, gradeYears().map((y) => {
      const b = el("input", { type: "checkbox", checked: draft.class_of.includes(y) });
      b.addEventListener("change", () => { draft.class_of = gradeYears().filter((_, i) => years.querySelectorAll("input")[i].checked); });
      return el("label", { class: "check" }, [b, " " + yearLabel(y)]);
    }));
    const qbox = el("div", { class: "builder" });
    function drawQs() {
      qbox.replaceChildren(...draft.questions.map((q, i) => {
        const type = el("select", { "aria-label": "Kind of question" }, Object.entries(base.types).map(([k, v]) => el("option", { value: k, text: v })));
        type.value = q.type;
        type.addEventListener("change", () => { q.type = type.value; if ((q.type === "choice" || q.type === "multi") && !q.options) q.options = ["", ""]; drawQs(); });
        const label = el("textarea", { rows: "2", maxlength: "500", "aria-label": "Question", placeholder: "The question" });
        label.value = q.label;
        label.addEventListener("input", () => { q.label = label.value; });
        const help = el("input", { type: "text", maxlength: "1000", value: q.help || "", placeholder: "Help text (optional)", "aria-label": "Help text" });
        help.addEventListener("input", () => { q.help = help.value; });
        const req = el("input", { type: "checkbox", checked: q.required });
        req.addEventListener("change", () => { q.required = req.checked; });
        const opts = q.type === "choice" || q.type === "multi" ? (() => {
          const ta = el("textarea", { rows: "3", "aria-label": "Choices, one per line", placeholder: "One choice per line" });
          ta.value = (q.options || []).join("\n");
          ta.addEventListener("input", () => { q.options = ta.value.split("\n").map((x) => x.trim()).filter(Boolean); });
          return field("Choices, one per line", ta);
        })() : null;
        const move = (d) => { const j = i + d; if (j < 0 || j >= draft.questions.length) return; [draft.questions[i], draft.questions[j]] = [draft.questions[j], draft.questions[i]]; drawQs(); };
        return el("div", { class: "bq" }, [
          el("div", { class: "bq-head" }, [el("span", { class: "bq-n", text: String(i + 1) }), type, el("label", { class: "check" }, [req, " Required"]),
            el("span", { class: "bq-tools" }, [
              el("button", { type: "button", class: "control quiet small", "aria-label": "Move up", text: "↑", on: { click: () => move(-1) } }),
              el("button", { type: "button", class: "control quiet small", "aria-label": "Move down", text: "↓", on: { click: () => move(1) } }),
              el("button", { type: "button", class: "control danger-quiet small", text: "Remove", on: { click: () => { draft.questions.splice(i, 1); drawQs(); } } })])]),
          label, help, opts]);
      }));
    }
    drawQs();
    const msg = el("div", { "aria-live": "polite" });
    const save = el("button", { type: "button", class: "control primary", text: "Save" });
    save.addEventListener("click", async () => {
      const done = busy(save, "Saving…");
      try {
        const out = await api("/api/counseling/questionnaires", draft);
        base.questionnaires = out.questionnaires;
        flash = "Saved." + (draft.status === "open" ? " Students in " + (draft.class_of.length ? draft.class_of.map((y) => "the class of " + y).join(" and ") : "every class year") + " can answer it now." : "");
        location.hash = "#forms";
      } catch (e) { done(); msg.replaceChildren(status("error", e.message)); }
    });
    const del = existing ? el("button", { type: "button", class: "control danger-quiet", text: "Delete questionnaire", on: { click: async () => {
      if (!confirm("Delete “" + existing.title + "” and every student's answers to it? This can't be undone.")) return;
      try { base.questionnaires = (await api("/api/counseling/questionnaires/" + existing.id + "/delete", {})).questionnaires; flash = "Deleted."; location.hash = "#forms"; } catch (e) { msg.replaceChildren(status("error", e.message)); }
    } } }) : null;
    view.replaceChildren(
      el("p", { class: "back" }, el("a", { href: "#forms", text: "← Questionnaires" })),
      el("section", { class: "sheet pad" }, [field("Title", title), field("Introduction", intro, "Shown above the questions."),
        el("div", { class: "form-grid" }, [field("Due", due), field("Status", statusSel)]),
        el("fieldset", { class: "field" }, [el("legend", { text: "Who answers" }), years, el("p", { class: "hint", text: "Leave all unticked for every class year." })]),
        on("letters") ? el("label", { class: "check" }, [el("input", { type: "checkbox", checked: draft.share_with_letters, on: { change: (e) => { draft.share_with_letters = e.target.checked; } } }),
          " Teachers a student asks for a letter see that student's answers (once sent)"]) : null]),
      el("section", { class: "sheet pad" }, [el("h2", { class: "sheet-h", text: "Questions" }), qbox,
        el("p", {}, el("button", { type: "button", class: "control", text: "Add a question", on: { click: () => { draft.questions.push({ id: "", type: "long", label: "", help: "", required: true }); drawQs(); } } }))]),
      el("div", { class: "form-foot" }, [del, save]), msg);
  }

  async function drawResponses(qid, mine) {
    view.replaceChildren(status("", "Loading answers…"));
    let d;
    try { d = await api("/api/counseling/questionnaires/" + encodeURIComponent(qid) + "/responses"); } catch (e) { if (mine === routeSeq) view.replaceChildren(status("error", e.message)); return; }
    if (mine !== routeSeq) return;
    const q = d.questionnaire;
    setHead(q.title, plural(d.responses.length, "response") + " · " + plural(d.waiting.length, "student") + " still to answer");
    const emails = d.waiting.map((w) => w.email).filter(Boolean);
    const copy = el("button", { type: "button", class: "control", text: "Copy " + plural(emails.length, "email"), disabled: !emails.length, on: { click: (e) => I.copyText(emails.join(", "), e.target) } });
    const csv = el("button", { type: "button", class: "control", text: "Download CSV", disabled: !d.responses.length, on: { click: () => {
      download(q.title.replace(/[^\w-]+/g, "_") + ".csv", [["Student", "Class of", "Sent", ...q.questions.map((x) => x.label)],
        ...d.responses.map((r) => [r.name, r.class_of, r.submitted_at, ...q.questions.map((x) => { const v = r.answers[x.id]; return Array.isArray(v) ? v.join("; ") : v || ""; })])]);
    } } });
    const summaries = q.questions.filter((x) => d.summary[x.id]).map((x) => {
      const counts = d.summary[x.id];
      const total = Object.values(counts).reduce((a, b) => a + b, 0) || 1;
      return el("div", { class: "sum-q" }, [el("p", { class: "q-label", text: x.label }), el("ul", { class: "plain sum-bars" }, Object.entries(counts).map(([k, n]) => {
        const bar = el("span", { class: "sum-fill" });
        bar.style.setProperty("--pct", Math.round(n / total * 100) + "%");
        return el("li", {}, [el("span", { class: "sum-k", text: k }), el("span", { class: "sum-bar" }, bar), el("span", { class: "sum-n", text: String(n) })]);
      }))]);
    });
    const search = el("input", { type: "search", placeholder: "Search answers", "aria-label": "Search answers" });
    const list = el("div");
    const drawList = () => {
      const t = search.value.trim().toLowerCase();
      const rows = d.responses.filter((r) => !t || (r.name + " " + JSON.stringify(r.answers)).toLowerCase().includes(t));
      list.replaceChildren(...rows.map((r) => el("details", { class: "resp" }, [el("summary", {}, [el("strong", { text: r.name }), el("span", { class: "muted", text: " · sent " + shortDate(r.submitted_at) })]),
        el("dl", { class: "answers" }, q.questions.flatMap((x) => [el("dt", { text: x.label }), el("dd", {}, answerView(x, r.answers[x.id]))]))])));
      if (!rows.length) list.append(el("p", { class: "muted", text: d.responses.length ? "Nothing matches." : "No answers yet." }));
    };
    search.addEventListener("input", drawList);
    view.replaceChildren(...[
      el("p", { class: "back" }, [el("a", { href: "#forms", text: "← Questionnaires" }), " ", el("a", { href: "#form/" + q.id + "/edit", class: "control quiet small", text: "Edit" })]),
      el("section", { class: "sheet pad" }, [el("h2", { class: "sheet-h", text: "Not done yet" }),
        d.waiting.length ? el("p", { class: "muted", text: d.waiting.map((w) => w.name + (w.started ? " (started)" : "")).join(", ") }) : el("p", { class: "muted", text: "Everyone has answered." }),
        el("div", { class: "row wrap" }, [copy, csv])]),
      summaries.length ? el("section", { class: "sheet pad" }, [el("h2", { class: "sheet-h", text: "At a glance" }), ...summaries]) : null,
      el("section", { class: "sheet pad" }, [el("h2", { class: "sheet-h", text: "Answers" }), el("div", { class: "search" }, search), list]),
    ].filter(Boolean));
    drawList();
  }

  async function drawLetters(mine) {
    setHead("Letters of recommendation", "College counseling");
    view.replaceChildren(status("", "Loading…"));
    let d;
    try { d = await api("/api/counseling/letters"); } catch (e) { if (mine === routeSeq) view.replaceChildren(status("error", e.message)); return; }
    if (mine !== routeSeq) return;
    const st = d.settings;
    const maxIn = el("input", { type: "number", min: "1", max: "6", value: String(st.rec_max), class: "narrow" });
    const dueIn = el("input", { type: "date", value: st.rec_due || "" });
    const noteIn = el("textarea", { rows: "3", maxlength: "2000", placeholder: "Shown to students above the request form, e.g. ask in person first." });
    noteIn.value = st.rec_note || "";
    const yrs = el("div", { class: "checks" }, gradeYears().map((y) => el("label", { class: "check" }, [el("input", { type: "checkbox", value: String(y), checked: st.rec_classes.includes(y) }), " " + yearLabel(y)])));
    const smsg = el("p", { class: "status", role: "status" });
    const saveSettings = el("button", { type: "button", class: "control", text: "Save", on: { click: async () => {
      try {
        await api("/api/counseling/letters/settings", { rec_max: maxIn.value, rec_due: dueIn.value, rec_note: noteIn.value,
          rec_classes: [...yrs.querySelectorAll("input:checked")].map((x) => x.value) });
        base = await api("/api/counseling"); smsg.textContent = "Saved."; smsg.className = "status ok";
      } catch (e) { smsg.textContent = e.message; smsg.className = "status error"; }
    } } });
    const shortEmails = d.short.map((s) => s.email).filter(Boolean);
    view.replaceChildren(...[
      el("div", { class: "two-col" }, [
        el("section", { class: "sheet" }, [el("h2", { class: "sheet-h", text: "Each teacher's letters" }), d.teachers.length ? el("div", { class: "table-wrap" }, el("table", {}, [
          el("thead", {}, el("tr", {}, ["Teacher", "Asked", "Writing", "Sent", "Declined"].map((t, i) => el("th", { scope: "col", class: i ? "num" : null, text: t })))),
          el("tbody", {}, d.teachers.map((t) => el("tr", {}, [el("th", { scope: "row", text: t.teacher_name }), el("td", { class: "num" + (t.requested ? " hot" : ""), text: String(t.requested) }), el("td", { class: "num", text: String(t.accepted) }), el("td", { class: "num", text: String(t.submitted) }), el("td", { class: "num", text: String(t.declined) })]))),
        ])) : el("p", { class: "empty", text: "No requests yet." })]),
        el("section", { class: "sheet pad" }, [el("h2", { class: "sheet-h", text: "Fewer than two teachers writing" }),
          d.short.length ? el("p", { class: "muted", text: d.short.map((s) => s.name + (s.asked ? " (" + s.asked + " asked)" : "")).join(", ") }) : el("p", { class: "muted", text: "Everyone has two or more." }),
          shortEmails.length ? el("button", { type: "button", class: "control", text: "Copy " + plural(shortEmails.length, "email"), on: { click: (e) => I.copyText(shortEmails.join(", "), e.target) } }) : null]),
      ]),
      el("section", { class: "sheet" }, [el("h2", { class: "sheet-h", text: "Every request" }), d.letters.length ? el("div", { class: "table-wrap" }, el("table", {}, [
        el("thead", {}, el("tr", {}, ["Student", "Teacher", "Class", "Status", "Asked"].map((t) => el("th", { scope: "col", text: t })))),
        el("tbody", {}, d.letters.map((r) => el("tr", {}, [el("th", { scope: "row" }, el("a", { href: "#student/" + r.student_id, text: r.student_name })), el("td", { text: r.teacher_name }), el("td", { text: r.course }), el("td", {}, recPill(r.status)), el("td", { class: "when", text: shortDate(r.requested_at) })]))),
      ])) : el("p", { class: "empty", text: "No requests yet." })]),
      el("details", { class: "sheet pad" }, [el("summary", { class: "sheet-h", text: "Letter request settings" }),
        el("fieldset", { class: "field" }, [el("legend", { text: "Who can ask" }), yrs]),
        el("div", { class: "form-grid" }, [field("Teachers per student, at most", maxIn), field("Ask by", dueIn)]),
        field("Note for students", noteIn),
        el("p", { class: "hint", text: "The questions students answer for each teacher are the ones teachers asked for on the old form. Ask for a change and it can be edited here later." }),
        el("div", { class: "form-foot" }, saveSettings), smsg]),
    ].filter(Boolean));
  }

  async function drawDeadlines(mine) {
    setHead("Deadlines", "College counseling");
    view.replaceChildren(status("", "Loading…"));
    let d;
    try { d = await api("/api/counseling/deadlines?days=45"); } catch (e) { if (mine === routeSeq) view.replaceChildren(status("error", e.message)); return; }
    if (mine !== routeSeq) return;
    const late = d.deadlines.filter((r) => r.late);
    view.replaceChildren(...[
      el("p", { class: "lede" }, [el("strong", { text: plural(d.deadlines.length - late.length, "application") }), " due in the next 45 days", late.length ? [", and ", el("strong", { class: "attention", text: late.length + " past due" }), " but not marked sent"] : "", "."].flat()),
      el("section", { class: "sheet" }, d.deadlines.length ? el("div", { class: "table-wrap" }, el("table", {}, [
        el("thead", {}, el("tr", {}, ["Due", "Student", "College", "Plan", "Where it stands"].map((t) => el("th", { scope: "col", text: t })))),
        el("tbody", {}, d.deadlines.map((r) => el("tr", { class: r.late ? "late" : "" }, [el("td", { class: "when", text: day(r.deadline) }), el("th", { scope: "row" }, el("a", { href: "#student/" + r.student_id, text: r.student_name })), el("td", { text: r.name }), el("td", { text: r.plan }), el("td", {}, stagePill(r.stage))]))),
      ])) : el("p", { class: "empty", text: "No deadlines in the next 45 days." })),
    ]);
  }

  async function drawResults(mine, cls) {
    setHead("Results", "College counseling");
    view.replaceChildren(status("", "Loading…"));
    let d;
    try { d = await api("/api/counseling/results" + (cls ? "?class_of=" + cls : "")); } catch (e) { if (mine === routeSeq) view.replaceChildren(status("error", e.message)); return; }
    if (mine !== routeSeq) return;
    const sel = el("select", { "aria-label": "Class year" }, [base.senior_class - 3, base.senior_class - 2, base.senior_class - 1, base.senior_class].map((y) => el("option", { value: String(y), text: "Class of " + y })));
    sel.value = String(d.class_of);
    sel.addEventListener("change", () => drawResults(routeSeq, sel.value));
    const total = d.colleges.reduce((a, c) => a + c.applied, 0), admits = d.colleges.reduce((a, c) => a + c.admitted, 0);
    const csv = el("button", { type: "button", class: "control", text: "Download CSV", disabled: !d.colleges.length, on: { click: () => download("results_" + d.class_of + ".csv",
      [["College", "Applied", "Admitted", "Waitlisted", "Deferred", "Denied", "Enrolling", "Waiting to hear"], ...d.colleges.map((c) => [c.name, c.applied, c.admitted, c.waitlisted, c.deferred, c.denied, c.enrolling, c.pending])]) } });
    $("actions").replaceChildren(sel, csv);
    view.replaceChildren(
      el("div", { class: "figures" }, [figure(String(d.students), "students applying"), figure(String(total), "applications"), figure(String(admits), "admissions"), figure(String(d.colleges.length), "colleges")]),
      el("section", { class: "sheet" }, [el("h2", { class: "sheet-h", text: "By college" }), d.colleges.length ? el("div", { class: "table-wrap" }, el("table", {}, [
        el("thead", {}, el("tr", {}, ["College", "Applied", "Admitted", "Waitlisted", "Deferred", "Denied", "Enrolling", "Waiting"].map((t, i) => el("th", { scope: "col", class: i ? "num" : null, text: t })))),
        el("tbody", {}, d.colleges.map((c) => el("tr", {}, [el("th", { scope: "row", text: c.name }), ...["applied", "admitted", "waitlisted", "deferred", "denied", "enrolling", "pending"].map((k) => el("td", { class: "num" + (c[k] ? "" : " zero"), text: String(c[k]) }))]))),
      ])) : el("p", { class: "empty", text: "No applications marked sent yet for this class." })]),
      d.plans.length ? el("section", { class: "sheet" }, [el("h2", { class: "sheet-h", text: "By plan" }), el("div", { class: "table-wrap" }, el("table", {}, [
        el("thead", {}, el("tr", {}, ["Plan", "Applied", "Admitted", "Rate"].map((t, i) => el("th", { scope: "col", class: i ? "num" : null, text: t })))),
        el("tbody", {}, d.plans.map((p) => el("tr", {}, [el("th", { scope: "row", text: p.plan }), el("td", { class: "num", text: String(p.applied) }), el("td", { class: "num", text: String(p.admitted) }), el("td", { class: "num", text: p.applied ? Math.round(p.admitted / p.applied * 100) + "%" : "" })]))),
      ]))]) : null,
    );
  }

  // --- Page ---------------------------------------------------------------------------

  async function route() {
    const mine = ++routeSeq;
    window.onbeforeunload = null;
    const h = location.hash.slice(1);
    const me = base.me;
    $("actions").replaceChildren();
    const tabs = [];
    if (me.counselor) {
      tabs.push(["students", "Students"]);
      if (on("questionnaires")) tabs.push(["forms", "Questionnaires"]);
      if (on("letters")) tabs.push(["letters", "Letters"]);
      if (on("lists")) tabs.push(["deadlines", "Deadlines"], ["results", "Results"]);
    } else if (base.student) {
      if (on("questionnaires")) tabs.push(["forms", "To do"]);
      if (on("lists") && base.student.keeps_list !== false) tabs.push(["colleges", "My colleges"]);
      if (on("letters") && (base.student.can_request || base.student.recs.length)) tabs.push(["letters", "Letters"]);
      if (!tabs.length) tabs.push(["forms", "To do"]);
    } else tabs.push(["letters", "Letter requests"]);
    const head = h.split("/")[0];
    const cur = head === "student" ? "students" : head === "form" ? "forms" : (tabs.find((t) => t[0] === head) || tabs[0])[0];
    nav.replaceChildren(...tabs.map(([k, t]) => el("a", { href: "#" + k, "aria-current": k === cur ? "page" : null, text: t })));
    nav.hidden = tabs.length < 2;
    $("loading").hidden = true;
    view.hidden = false;
    const parts = h.split("/");
    if (me.counselor) {
      if (parts[0] === "student") return drawStudent(parts[1], mine);
      if (parts[0] === "form" && parts[1] === "new") return drawBuilder("", parts[2]);
      if (parts[0] === "form" && parts[2] === "edit") return drawBuilder(parts[1]);
      if (parts[0] === "form" && parts[2] === "responses") return drawResponses(parts[1], mine);
      if (cur === "forms" && on("questionnaires")) return drawForms();
      if (cur === "letters" && on("letters")) return drawLetters(mine);
      if (cur === "deadlines" && on("lists")) return drawDeadlines(mine);
      if (cur === "results" && on("lists")) return drawResults(mine);
      return drawCaseload(mine);
    }
    if (base.student) {
      if (parts[0] === "form" && parts[1]) return drawAnswer(parts[1]);
      if (cur === "colleges") return drawStudentColleges();
      if (cur === "letters") return drawStudentLetters();
      if (!on("questionnaires")) { view.replaceChildren(status("", "Nothing from your counselor here right now.")); return; }
      return drawStudentForms();
    }
    return drawTeacherLetters();
  }

  window.addEventListener("hashchange", () => { if (base) route(); });
  // While the page is open, the list keeps itself current (common.js live).
  window.Insights.liveData("/api/counseling", () => base, (d) => { if (!base) return; base = d; return route(); });
  I.cached("/api/counseling", 30000).then((out) => { base = out; route(); })
    .catch((e) => { $("status").textContent = e.message; $("status").className = "status error"; });
})();
