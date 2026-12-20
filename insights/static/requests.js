// Requests: test accommodation bookings and planned absences. Builds the DOM
// with textContent only; names and notes come from Canvas and from people.
(function () {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const view = $("view");
  const nav = $("views");
  const csrf = (document.querySelector('meta[name="csrf-token"]') || {}).content || "";
  let me = null;   // /api/requests/me
  let tz;

  // --- Helpers -------------------------------------------------------------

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
  const plural = (n, one, many) => n + " " + (n === 1 ? one : many || one + "s");
  function safeUrl(u) { return typeof u === "string" && /^https?:\/\//i.test(u) ? u : null; }
  function link(text, href) {
    const h = safeUrl(href);
    return h ? el("a", { href: h, target: "_blank", rel: "noopener" }, text) : document.createTextNode(text);
  }
  function day(iso) {  // "2026-12-04" -> "Fri Dec 4"
    const [y, m, d] = iso.split("-").map(Number);
    return new Date(Date.UTC(y, m - 1, d)).toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric", timeZone: "UTC" });
  }
  function when(isoTime) {
    return new Date(isoTime).toLocaleString(undefined, { weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit", timeZone: tz });
  }
  function dates(a, b) { return a === b ? day(a) : day(a) + " to " + day(b); }
  function clock(hhmm) {
    if (!hhmm) return "";
    const [h, m] = hhmm.split(":").map(Number);
    return ((h + 11) % 12 + 1) + ":" + String(m).padStart(2, "0") + (h < 12 ? " AM" : " PM");
  }
  function todayIso() { return new Date().toLocaleDateString("en-CA", { timeZone: tz }); }
  function addDays(iso, n) {
    const [y, m, d] = iso.split("-").map(Number);
    return new Date(Date.UTC(y, m - 1, d + n)).toISOString().slice(0, 10);
  }
  function localDue(isoTime) {  // ISO -> "YYYY-MM-DD" in the school's time zone
    return new Date(isoTime).toLocaleDateString("en-CA", { timeZone: tz });
  }
  function kindBadge(kind) {
    const names = { S: "Summative", F: "Formative" };
    return kind ? el("span", { class: "kind kind-" + kind, title: names[kind], "aria-label": names[kind], text: kind }) : null;
  }
  function field(label, input, hint) {
    const id = input.id || ("f" + Math.random().toString(36).slice(2));
    input.id = id;
    return el("div", { class: "field" }, [el("label", { for: id, text: label }), input, hint ? el("p", { class: "hint", text: hint }) : null]);
  }
  function status(kind, text) { return el("p", { class: "status" + (kind ? " " + kind : ""), role: "status", text }); }

  async function api(path, body) {
    const opts = { credentials: "same-origin", headers: {} };
    if (body !== undefined) {
      opts.method = "POST";
      opts.headers["Content-Type"] = "application/json";
      opts.headers["X-CSRF-Token"] = csrf;
      opts.body = JSON.stringify(body);
    }
    let resp, data = {};
    try { resp = await fetch(path, opts); } catch (e) { throw new Error("Couldn't reach Insights. Check your connection and try again."); }
    try { data = await resp.json(); } catch (e) { /* not JSON */ }
    if (resp.status === 401 && data.reauth_url) { window.Insights.reauth(data.reauth_url); throw new Error("Signing in to Canvas again…"); }
    if (!resp.ok) throw new Error(data.message || "Something went wrong (HTTP " + resp.status + ").");
    if (opts.method === "POST" && window.Insights) window.Insights.clearCache();
    return data;
  }

  function busy(button, label) {
    const old = button.textContent;
    button.disabled = true;
    button.textContent = label;
    return () => { button.disabled = false; button.textContent = old; };
  }

  // --- Status words ----------------------------------------------------------------

  const COURSE_STATUS = { pending: "Waiting for approval", approved: "Approved", changes: "Changes requested" };
  function courseBadge(c) {
    return el("span", { class: "state state-" + c.status, text: COURSE_STATUS[c.status] + (c.updated_after_decision ? " · plan updated since" : "") });
  }
  function bookingBadge(b) {
    const words = { scheduled: "Booked", needs_time: "Needs a time", cancelled: "Cancelled" };
    return el("span", { class: "state state-" + b.status, text: words[b.status] || b.status });
  }
  function bookingTime(b) {
    if (b.status === "needs_time" || !b.start) return "Time to be set";
    return clock(b.start) + (b.second_start ? " and " + clock(b.second_start) : "");
  }

  // --- Tabs ------------------------------------------------------------------------------

  function seesAll() { return me.admin || (me.sees_all && (me.sees_all.absences || me.sees_all.bookings)); }

  function tabs() {
    const items = [];
    if (me.student_courses.length) items.push(["#mine", "My requests"]);
    if (me.teacher_courses.length) items.push(["#teaching", "My classes"]);
    if (me.changes && me.changes.on && (me.changes.registrar || me.changes.advisor || me.teacher_courses.length)) items.push(["#changes", "Schedule changes"]);
    if (seesAll()) items.push(["#all", "Whole school"]);
    nav.replaceChildren(...items.map(([href, label]) => el("a", { href, text: label })));
    nav.hidden = items.length < 2;
    return items.map(([href]) => href);
  }
  function markTab(hash) {
    for (const a of nav.querySelectorAll("a")) a.setAttribute("aria-current", a.getAttribute("href") === hash ? "page" : "false");
  }

  // --- Lists ------------------------------------------------------------------------------

  function absenceRows(list, who) {
    if (!list.length) return el("p", { class: "empty", text: who === "mine" ? "No planned absences." : "No planned absences in your classes." });
    list = list.slice().sort((a, b) => (a.start < b.start ? -1 : 1));
    return el("ul", { class: "req-list" }, list.map((a) => {
      const waiting = a.courses.filter((c) => c.status !== "approved").length;
      return el("li", {}, el("a", { class: "req-row", href: "#absence/" + a.id }, [
        el("span", { class: "req-main" }, [
          el("strong", { text: who === "mine" ? dates(a.start, a.end) : a.student_name }),
          el("span", { class: "muted", text: who === "mine" ? a.reasons.join(", ") : dates(a.start, a.end) + " · " + a.reasons.join(", ") }),
        ]),
        el("span", { class: "req-courses" }, a.courses.map((c) => el("span", { class: "req-course" }, [el("span", { text: c.name }), courseBadge(c)]))),
        el("span", { class: "req-side", text: waiting ? plural(waiting, "class", "classes") + " waiting" : "All approved" }),
      ]));
    }));
  }

  function bookingRows(list, who, refresh) {
    if (!list.length) return el("p", { class: "empty", text: who === "mine" ? "No test accommodations booked." : "No accommodated tests coming up in your classes." });
    list = list.slice().sort((a, b) => (a.date + a.start < b.date + b.start ? -1 : 1));
    return el("ul", { class: "req-list" }, list.map((b) => {
      const actions = el("span", { class: "req-actions" });
      if (b.status !== "cancelled" && who !== "all") {
        const cancel = el("button", { type: "button", class: "control quiet", text: "Cancel" });
        cancel.addEventListener("click", async () => {
          if (!confirm("Cancel this booking? The calendar invite will be cancelled too.")) return;
          const done = busy(cancel, "Cancelling…");
          try { await api("/api/requests/bookings/" + b.id + "/cancel", {}); refresh(); } catch (e) { done(); alert(e.message); }
        });
        actions.append(cancel);
      }
      if (b.status === "needs_time" && who === "teaching") actions.prepend(setTime(b, refresh));
      return el("li", { class: "req-row booking" + (b.status === "cancelled" ? " is-cancelled" : "") }, [
        el("span", { class: "req-main" }, [
          el("strong", { text: day(b.date) + " · " + bookingTime(b) }),
          el("span", { class: "muted", text: (who === "mine" ? "" : b.student_name + " · ") + b.course_name + (b.assessment && b.assessment.name ? " · " + b.assessment.name : "") }),
          b.custom_request ? el("span", { class: "muted", text: "Student's note: " + b.custom_request }) : null,
          b.accommodations_from === "unread" && who !== "mine" ? el("span", { class: "muted", text: "Chosen by the student before Insights had read differentiation tags: check they're on file." }) : null,
        ]),
        el("span", { class: "req-courses" }, b.accommodations.map((a) => el("span", { class: "acc", text: a }))),
        el("span", { class: "req-side" }, [bookingBadge(b), actions]),
      ]);
    }));
  }

  function setTime(b, refresh) {
    const input = el("input", { type: "time", class: "inline-input", "aria-label": "Start time", step: "300" });
    const go = el("button", { type: "button", class: "control", text: "Set time" });
    go.addEventListener("click", async () => {
      if (!input.value) { input.focus(); return; }
      const done = busy(go, "Saving…");
      try { await api("/api/requests/bookings/" + b.id + "/schedule", { start: input.value }); refresh(); } catch (e) { done(); alert(e.message); }
    });
    return el("span", { class: "set-time" }, [input, go]);
  }

  let shownList = null;   // what the list on screen was drawn from
  async function showList(scope, given) {
    let data = given;
    if (data) shownList = data;
    if (!data) {
      if (scope === "all") return showAll();
      view.replaceChildren(status("", "Loading…"));
      const path = "/api/requests";
      const here = location.hash;
      try {
        data = await window.Insights.cached(path, 30000, (d) => { if (location.hash === here) window.Insights.keepScroll(() => showList(scope, d)); });
      } catch (e) { return view.replaceChildren(status("error", e.message)); }
      shownList = data;
    }
    const refresh = () => window.Insights.keepScroll(() => showList(scope));
    if (scope === "mine") {
      const plan = el("a", { class: "control primary", href: "#absence/new", text: "Plan an absence" });
      const bookIt = el("a", { class: "control primary", href: "#booking/new", text: "Book test accommodations" });
      const ch = data.changes || {};
      const askChange = ch.on ? el("a", { class: "control", href: "#change/new", text: "Ask for a schedule change" }) : null;
      view.replaceChildren(
        el("div", { class: "actions-bar" }, [bookIt, plan, askChange]),
        el("section", { class: "sheet" }, [el("h2", { class: "sheet-h", text: "Test accommodations" }), bookingRows(data.mine.bookings, "mine", refresh)]),
        el("section", { class: "sheet" }, [el("h2", { class: "sheet-h", text: "Planned absences" }), absenceRows(data.mine.absences, "mine")]),
        ch.on && ch.mine.length ? el("section", { class: "sheet" }, [el("h2", { class: "sheet-h", text: "Schedule changes" }), changeRows(ch.mine, "mine")]) : null,
      );
    } else if (scope === "changes") {
      const ch = data.changes || {};
      const waitingOnMe = (ch.approving || []).filter((d) => d.relation.some((r) => r.startsWith("part:") && d.approvals[r.slice(5)].status === "waiting") && d.status === "waiting");
      const reg = ch.registrar || [];
      const ready = reg.filter((d) => d.status === "ready"), open = reg.filter((d) => d.status === "waiting");
      const finished = [...reg, ...(ch.approving || [])].filter((d, i, a) => !["waiting", "ready"].includes(d.status) && a.findIndex((x) => x.id === d.id) === i);
      const askedItems = [];
      if (waitingOnMe.length) askedItems.push({ title: "Approve or decline", sub: plural(waitingOnMe.length, "schedule change"), body: changeRows(waitingOnMe, "approver") });
      if (ready.length) askedItems.push({ title: "Make in Blackbaud", sub: "every approval is in; mark each done here after, and Courses & rosters picks it up in Canvas at its next compare", body: changeRows(ready, "registrar") });
      view.replaceChildren(...[
        window.Insights.asked({ items: askedItems, none: "No schedule changes are waiting for you." }),
        window.Insights.fullHeading("Everything else"),
        ch.registrar && open.length ? el("section", { class: "sheet" }, [el("h2", { class: "sheet-h", text: "Still waiting for approvals" }), changeRows(open, "registrar")]) : null,
        finished.length ? el("section", { class: "sheet" }, [el("h2", { class: "sheet-h", text: "Finished in the last two weeks" }), changeRows(finished, "registrar")]) : null,
        !open.length && !finished.length ? el("p", { class: "muted", text: "Nothing else right now." }) : null,
      ].filter(Boolean));
    } else {
      if (scope === "all" && !data.all) return view.replaceChildren(status("", "You can't see every student's requests. An Insights admin can add you on the Settings page."));
      const block = scope === "all" ? data.all : data.teaching;
      const showAbs = !!block.absences, showBook = !!block.bookings;
      block.absences = block.absences || [];
      block.bookings = block.bookings || [];
      const waiting = block.absences.filter((a) => a.courses.some((c) => c.status === "pending" && (scope === "all" || data.teaching.course_ids.includes(c.course_id))));
      const upcoming = block.bookings.filter((b) => b.status !== "cancelled" && b.date >= data.today);
      const needsTime = upcoming.filter((b) => b.status === "needs_time");
      const askedPart = scope === "all" ? null : window.Insights.asked({
        lede: "Plans and bookings waiting for you. Everything for your classes is below.", none: "Nothing is waiting for you.",
        items: [waiting.length ? { title: "Approve absence plans", sub: plural(waiting.length, "plan"), body: absenceRows(waiting, scope) } : null,
          needsTime.length ? { title: "Set a time for accommodated tests", sub: plural(needsTime.length, "booking"), body: bookingRows(needsTime, scope, refresh) } : null].filter(Boolean) });
      view.replaceChildren(...[askedPart, askedPart ? window.Insights.fullHeading("Everything for your classes") : null,
        scope !== "all" ? null : el("p", { class: "lede" }, scope === "all"
          ? (showAbs && showBook ? [el("strong", { text: plural(upcoming.length, "accommodated test") }), " coming up and ", el("strong", { text: plural(block.absences.length, "planned absence") }), " across the school."]
            : showBook ? [el("strong", { text: plural(upcoming.length, "accommodated test") }), " coming up across the school."]
            : [el("strong", { text: plural(block.absences.length, "planned absence") }), " across the school."])
          : [waiting.length ? el("strong", { class: "attention", text: plural(waiting.length, "absence plan") + " waiting for you" }) : "No absence plans waiting for you",
             ...(needsTime.length ? [". ", el("strong", { class: "attention", text: plural(needsTime.length, "test booking") + (needsTime.length === 1 ? " needs" : " need") + " a time" })] : []), "."]),
        scope !== "all" || showBook ? el("section", { class: "sheet" }, [el("h2", { class: "sheet-h", text: "Accommodated tests" }), bookingRows(block.bookings.filter((b) => b.date >= data.today || b.status === "needs_time"), scope, refresh)]) : "",
        scope !== "all" || showAbs ? el("section", { class: "sheet" }, [el("h2", { class: "sheet-h", text: "Planned absences" }), absenceRows(block.absences, scope)]) : "",
      ].filter(Boolean));
    }
  }

  // --- Schedule changes (drop/add) ----------------------------------------------------------
  // Asked for here, approved by teachers and the advisor, made in Blackbaud by
  // the registrar (changes.py).

  const CHANGE_STATUS = { waiting: "Waiting for approvals", ready: "Approved: with the registrar", done: "Done", declined: "Declined", cancelled: "Cancelled" };
  const CHANGE_CLASS = { waiting: "pending", ready: "pending", done: "approved", declined: "changes", cancelled: "cancelled" };
  function changeWhat(d) {
    return [...d.drops.map((x) => "Drop " + x.name), ...d.adds.map((x) => "Add " + x.name)].join(" · ");
  }
  function changeRows(list, who) {
    if (!list.length) return el("p", { class: "empty", text: who === "registrar" ? "Nothing here." : "No schedule changes." });
    return el("ul", { class: "req-list" }, list.map((d) => el("li", {}, el("a", { class: "req-row", href: "#change/" + d.id }, [
      el("span", { class: "req-main" }, [
        el("strong", { text: who === "mine" ? changeWhat(d) : d.student_name }),
        el("span", { class: "muted", text: (who === "mine" ? "" : changeWhat(d) + " · ") + "asked " + day(localDue(d.created_at)) }),
      ]),
      el("span", { class: "req-side" }, el("span", { class: "state state-" + CHANGE_CLASS[d.status], text: CHANGE_STATUS[d.status] || d.status })),
    ]))));
  }

  async function showChangeForm() {
    view.replaceChildren(status("", "Loading…"));
    let o;
    try { o = await api("/api/requests/changes/options"); } catch (e) { return view.replaceChildren(status("error", e.message)); }
    const dropBoxes = o.courses.map((c) => el("input", { type: "checkbox", value: c.id }));
    const adds = [];
    const addList = el("ul", { class: "change-adds" });
    const listId = "catalog-" + Math.random().toString(36).slice(2);
    const addIn = el("input", { type: "text", list: listId, maxlength: "120", placeholder: "Start typing a course", "aria-label": "Course to add" });
    const datalist = el("datalist", { id: listId }, o.catalog.map((c) => el("option", { value: c.name })));
    const drawAdds = () => addList.replaceChildren(...adds.map((a, i) => el("li", {}, [a.name + " ",
      (() => { const b = el("button", { type: "button", class: "control quiet", text: "Remove" }); b.addEventListener("click", () => { adds.splice(i, 1); drawAdds(); }); return b; })()])));
    const addBtn = el("button", { type: "button", class: "control", text: "Add to the list" });
    const addOne = () => {
      const name = addIn.value.trim();
      if (!name || adds.some((a) => a.name.toLowerCase() === name.toLowerCase()) || adds.length >= 6) return;
      const hit = o.catalog.find((c) => c.name.toLowerCase() === name.toLowerCase());
      adds.push({ name: hit ? hit.name : name, code: hit ? hit.code : "" });
      addIn.value = ""; drawAdds();
    };
    addBtn.addEventListener("click", addOne);
    addIn.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); addOne(); } });
    const reason = el("textarea", { rows: "3", maxlength: "2000", required: true, placeholder: "e.g. Algebra 1 clashes with orchestra rehearsals" });
    const note = el("textarea", { rows: "2", maxlength: "2000", placeholder: "Anything else the registrar should know (optional)" });
    const result = el("div", { "aria-live": "polite" });
    const submit = el("button", { type: "submit", class: "control primary", text: "Send the request" });
    const who = ["the teachers of any class you'd drop", o.advisor ? "your advisor (" + o.advisor + ")" : null].filter(Boolean).join(" and ");
    const form = el("form", { class: "sheet req-form", novalidate: true }, [
      el("h2", { class: "sheet-h", text: "Ask for a schedule change" }),
      el("p", { class: "muted pad", text: "Drop a class, add a course, or both. " + who.charAt(0).toUpperCase() + who.slice(1) + " approve it; then the registrar makes the change in Blackbaud, and Canvas follows. Keep going to your current classes until it's done." }),
      el("fieldset", { class: "field" }, [el("legend", { text: "Classes to drop" }),
        o.courses.length ? el("div", { class: "checks" }, dropBoxes.map((b, i) => el("label", { class: "check" }, [b, " " + o.courses[i].name + (o.courses[i].teachers.length ? " (" + o.courses[i].teachers.join(", ") + ")" : "")])))
          : el("p", { class: "muted", text: "You're not in any classes in Canvas." })]),
      el("fieldset", { class: "field" }, [el("legend", { text: "Courses to add" }),
        el("p", { class: "hint", text: o.catalog.length ? "Choose from the school's course list, or type a course that isn't on it." : "Type the course's name." }),
        el("div", { class: "change-add-row" }, [addIn, datalist, addBtn]), addList]),
      field("Why?", reason),
      field("Note for the registrar", note),
      el("div", { class: "form-foot" }, [el("a", { href: "#mine", class: "control quiet", text: "Back" }), submit]),
      result,
    ]);
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      if (addIn.value.trim()) addOne();
      const drops = dropBoxes.filter((b) => b.checked).map((b) => Number(b.value));
      const problems = [];
      if (!drops.length && !adds.length) problems.push("Choose a class to drop or a course to add.");
      if (!reason.value.trim()) problems.push("Say why you'd like the change.");
      if (problems.length) return result.replaceChildren(status("error", problems.join(" ")));
      const done = busy(submit, "Sending…");
      try {
        await api("/api/requests/changes", { drops, adds, reason: reason.value.trim(), note: note.value.trim() });
        flash = "Sent. You'll hear as each approval comes in.";
        location.hash = "#mine";
      } catch (err) { done(); result.replaceChildren(status("error", err.message)); }
    });
    view.replaceChildren(form);
  }

  async function showChange(id) {
    view.replaceChildren(status("", "Loading…"));
    let d;
    try { d = await api("/api/requests/changes/" + encodeURIComponent(id)); } catch (e) { return view.replaceChildren(status("error", e.message)); }
    const draw = () => {
      const rel = new Set(d.relation);
      const open = d.status === "waiting" || d.status === "ready";
      const msg = el("div", { "aria-live": "polite" });
      const act = async (path, body, button, label) => {
        const done = busy(button, label);
        try { d = await api("/api/requests/changes/" + encodeURIComponent(id) + path, body); draw(); window.Insights.clearCache(); }
        catch (err) { done(); msg.replaceChildren(status("error", err.message)); }
      };
      const askedItems = [];
      const summaryLine = () => el("p", {}, [d.drops.length ? "Drop " + d.drops.map((x) => x.name).join(", ") : "", d.drops.length && d.adds.length ? "; add " : d.adds.length ? "Add " : "",
        d.adds.map((x) => x.name).join(", "), ". Why: " + d.reason]);
      const parts = Object.entries(d.approvals).map(([key, p]) => {
        const mineToGive = rel.has("part:" + key) && p.status === "waiting" && d.status === "waiting";
        const note = el("textarea", { rows: "2", maxlength: "2000", placeholder: "A note for the student (needed to decline)", "aria-label": "Note" });
        const yes = el("button", { type: "button", class: "control primary", text: "Approve" });
        const no = el("button", { type: "button", class: "control", text: "Decline" });
        yes.addEventListener("click", () => act("/decision", { part: key, decision: "approve", note: note.value.trim() }, yes, "Saving…"));
        no.addEventListener("click", () => act("/decision", { part: key, decision: "decline", note: note.value.trim() }, no, "Saving…"));
        const li = el("li", { class: "change-part" }, [
          el("span", { class: "req-main" }, [el("strong", { text: key === "advisor" ? "Advisor" : p.label }), el("span", { class: "muted", text: p.names })]),
          el("span", { class: "state state-" + (p.status === "waiting" ? "pending" : p.status === "approved" ? "approved" : "changes"), text: p.status === "waiting" ? "Waiting" : p.status === "approved" ? "Approved" : "Declined" }),
          p.by ? el("span", { class: "muted small", text: p.by + ", " + when(p.at) + (p.note ? ": " + p.note : "") }) : null,
        ]);
        if (rel.has("part:" + key)) {
          askedItems.push({ title: "Approve or decline" + (key === "advisor" ? ", as advisor" : ": " + p.label), done: !mineToGive,
            sub: mineToGive ? "" : p.status === "waiting" ? "no longer needed" : (p.status === "approved" ? "you approved" : "you declined") + (p.at ? " " + when(p.at) : ""),
            body: mineToGive ? [summaryLine(), el("div", { class: "change-act" }, [note, el("div", { class: "form-foot" }, [no, yes])])] : [] });
        }
        return li;
      });
      const regNote = el("textarea", { rows: "2", maxlength: "2000", placeholder: "e.g. Moved to Ceramics, block 4 (needed to decline)", "aria-label": "Note for the student" });
      const doneBtn = el("button", { type: "button", class: "control primary", text: d.status === "ready" ? "Mark done in Blackbaud" : "Mark done anyway" });
      const declineBtn = el("button", { type: "button", class: "control", text: "Decline" });
      doneBtn.addEventListener("click", () => {
        if (d.status !== "ready" && !window.confirm("Not every approval is in. Mark it done anyway (it was settled another way)?")) return;
        act("/finish", { outcome: "done", note: regNote.value.trim(), anyway: d.status !== "ready" }, doneBtn, "Saving…");
      });
      declineBtn.addEventListener("click", () => act("/finish", { outcome: "declined", note: regNote.value.trim() }, declineBtn, "Saving…"));
      const cancelBtn = el("button", { type: "button", class: "control quiet", text: "Cancel this request" });
      cancelBtn.addEventListener("click", () => { if (window.confirm("Cancel your schedule change request?")) act("/cancel", {}, cancelBtn, "Cancelling…"); });
      if (rel.has("registrar") && open) {
        askedItems.push({ title: d.status === "ready" ? "Make it in Blackbaud" : "Make it in Blackbaud, once every approval is in", sub: d.status === "ready" ? "every approval is in" : "still waiting for approvals",
          body: [summaryLine(), el("div", { class: "change-act" }, [regNote, el("div", { class: "form-foot" }, [declineBtn, doneBtn])])] });
      }
      const askedPart = askedItems.length ? window.Insights.asked({ lede: "What this request needs from you. The whole request is below.", items: askedItems }) : null;
      view.replaceChildren(...[askedPart ? el("p", {}, el("a", { href: "#changes", class: "back", text: "← Back" })) : null,
        askedPart ? el("h2", { class: "student-name", text: d.student_name + ": schedule change" }) : null, askedPart,
        askedPart ? window.Insights.fullHeading("The whole request") : null,
        el("section", { class: "sheet pad req-detail" }, [
        askedPart ? null : el("p", {}, el("a", { href: rel.has("student") ? "#mine" : "#changes", class: "back", text: "← Back" })),
        askedPart ? null : el("h2", { class: "sheet-h", text: (rel.has("student") ? "Your schedule change" : d.student_name + ": schedule change") }),
        el("p", {}, el("span", { class: "state state-" + CHANGE_CLASS[d.status], text: CHANGE_STATUS[d.status] || d.status })),
        d.drops.length ? el("p", {}, [el("strong", { text: "Drop: " }), d.drops.map((x) => x.name + (x.teacher_names.length ? " (" + x.teacher_names.join(", ") + ")" : "")).join(", ")]) : null,
        d.adds.length ? el("p", {}, [el("strong", { text: "Add: " }), d.adds.map((x) => x.name + (x.code ? " (" + x.code + ")" : "")).join(", ")]) : null,
        el("p", {}, [el("strong", { text: "Why: " }), d.reason]),
        d.note ? el("p", {}, [el("strong", { text: "Note: " }), d.note]) : null,
        el("p", { class: "muted small", text: "Asked " + when(d.created_at) }),
        Object.keys(d.approvals).length ? el("h3", { text: "Approvals" }) : el("p", { class: "muted", text: "No approvals needed: it went straight to the registrar." }),
        Object.keys(d.approvals).length ? el("ul", { class: "req-list" }, parts) : null,
        d.done_by ? status(d.status === "done" ? "ok" : "", (d.status === "done" ? "Made in Blackbaud by " : "Declined by ") + d.done_by + ", " + when(d.done_at) + (d.registrar_note ? ": " + d.registrar_note : "")) : null,
        rel.has("student") && open ? el("div", { class: "form-foot" }, cancelBtn) : null,
        askedPart ? null : msg,
      ])].filter(Boolean));
      if (askedPart) askedPart.append(msg);
    };
    draw();
  }

  // --- The whole school: filter, sort, clean up ------------------------------------------

  const allState = { since: "30", show: "both", q: "", status: "", cls: "", when: "upcoming", sort: "soon", limit: 100, data: null, picked: new Set() };

  function schoolYearStart() {
    const t = todayIso();
    const [y, m] = t.split("-").map(Number);
    return (m >= 7 ? y : y - 1) + "-07-01";
  }

  async function showAll(force) {
    const st = allState;
    const since = st.since === "30" ? addDays(todayIso(), -30) : st.since === "year" ? schoolYearStart() : "2000-01-01";
    if (!st.data || st.data.since !== since || force) {
      view.replaceChildren(status("", "Loading every request…"));
      try { st.data = await api("/api/requests/all?since=" + since); } catch (e) { return view.replaceChildren(status("error", e.message)); }
      st.picked.clear();
    }
    const d = st.data;
    const hasAbs = !!d.absences, hasBook = !!d.bookings;
    // One list of rows, absences and bookings alike.
    const rows = [];
    if (hasAbs) for (const a of d.absences) {
      const waiting = a.courses.filter((c) => c.status === "pending").length;
      const changes = a.courses.some((c) => c.status === "changes");
      rows.push({ type: "absence", id: a.id, date: a.start, end: a.end, student: a.student_name, cls: a.class_of, created: a.created_at,
        status: a.status === "cancelled" ? "cancelled" : changes ? "changes" : waiting ? "pending" : "approved",
        what: a.courses.map((c) => c.name).join(", "), teachers: a.courses.flatMap((c) => c.teacher_names || []).join(", "),
        detail: a.reasons.join(", "), raw: a });
    }
    if (hasBook) for (const b of d.bookings) {
      rows.push({ type: "booking", id: b.id, date: b.date, end: b.date, student: b.student_name, cls: b.class_of, created: b.created_at,
        status: b.status, what: b.course_name + (b.assessment && b.assessment.name ? " · " + b.assessment.name : ""),
        teachers: (b.teacher_names || []).join(", "), detail: b.accommodations.join(", ") + " · " + bookingTime(b), raw: b });
    }
    const years = [...new Set(rows.map((r) => r.cls).filter(Boolean))].sort();
    const today = d.today;
    function filtered() {
      const term = st.q.trim().toLowerCase();
      const shown = rows.filter((r) => {
        if (st.show === "absence" && r.type !== "absence") return false;
        if (st.show === "booking" && r.type !== "booking") return false;
        if (st.status && r.status !== st.status) return false;
        if (st.cls && String(r.cls) !== st.cls) return false;
        if (st.when === "upcoming" && r.end < today) return false;
        if (st.when === "past" && r.end >= today) return false;
        if (term && !(r.student + " " + r.what + " " + r.teachers + " " + r.detail).toLowerCase().includes(term)) return false;
        return true;
      });
      const sorters = {
        soon: (a, b) => (a.date + (a.raw.start || "")).localeCompare(b.date + (b.raw.start || "")),
        latest: (a, b) => (b.date + (b.raw.start || "")).localeCompare(a.date + (a.raw.start || "")),
        student: (a, b) => a.student.localeCompare(b.student) || a.date.localeCompare(b.date),
        created: (a, b) => (b.created || "").localeCompare(a.created || ""),
      };
      return shown.sort(sorters[st.sort] || sorters.soon);
    }

    const redraw = () => window.Insights.keepScroll(() => showAll());
    const sel = (label, value, options, set) => {
      const s = el("select", { "aria-label": label, "data-filter": "" }, options.map(([v, t]) => el("option", { value: v, text: t })));
      s.value = value;
      s.addEventListener("change", () => { set(s.value); st.limit = 100; redraw(); });
      return s;
    };
    const search = el("input", { type: "search", placeholder: "Search students, classes, teachers", "aria-label": "Search", value: st.q });
    search.addEventListener("input", () => { st.q = search.value; st.limit = 100; drawRows(); });
    const statusOpts = [["", "Any status"]];
    if (st.show !== "booking" && hasAbs) statusOpts.push(["pending", "Waiting for a teacher"], ["changes", "Changes asked for"], ["approved", "Approved"]);
    if (st.show !== "absence" && hasBook) statusOpts.push(["scheduled", "Booked"], ["needs_time", "Needs a time"]);
    statusOpts.push(["cancelled", "Cancelled"]);
    const tools = el("div", { class: "tools req-tools" }, [
      el("div", { class: "search" }, search),
      hasAbs && hasBook ? sel("Show", st.show, [["both", "Absences and tests"], ["absence", "Planned absences"], ["booking", "Accommodated tests"]], (v) => { st.show = v; st.status = ""; }) : null,
      sel("When", st.when, [["upcoming", "Now and coming up"], ["past", "Over"], ["all", "Any time"]], (v) => { st.when = v; }),
      sel("Status", st.status, statusOpts, (v) => { st.status = v; }),
      years.length ? sel("Class of", st.cls, [["", "Every class year"], ...years.map((y) => [String(y), "Class of " + y])], (v) => { st.cls = v; }) : null,
      sel("Sort", st.sort, [["soon", "Soonest first"], ["latest", "Latest first"], ["student", "Student A–Z"], ["created", "Newest requests"]], (v) => { st.sort = v; }),
      sel("Going back", st.since, [["30", "From the last 30 days"], ["year", "This school year"], ["all", "Everything kept"]], (v) => { st.since = v; }),
    ]);

    const count = el("p", { class: "req-count", role: "status" });
    const list = el("div", { class: "table-wrap" });
    const bulk = el("div", { class: "bulk-bar", hidden: true });
    function drawBulk() {
      const n = st.picked.size;
      bulk.hidden = !n;
      if (!n) return bulk.replaceChildren();
      const del = el("button", { type: "button", class: "control danger", text: "Delete " + plural(n, "request") });
      del.addEventListener("click", async () => {
        if (!confirm("Delete " + plural(n, "request") + " for good? Students and teachers won't see them any more, and booked tests' calendar invites are cancelled. This can't be undone.")) return;
        const done = busy(del, "Deleting…");
        const pick = [...st.picked].map((k) => k.split(":"));
        try {
          await api("/api/requests/delete", { absences: pick.filter((p) => p[0] === "absence").map((p) => p[1]), bookings: pick.filter((p) => p[0] === "booking").map((p) => p[1]) });
          flash = "Deleted " + plural(n, "request") + ".";
          st.data = null;
          showAll(true).then(() => { const f = flashNode(); if (f) view.prepend(f); });
        } catch (e) { done(); alert(e.message); }
      });
      bulk.replaceChildren(el("span", { text: plural(n, "request") + " selected" }), del,
        el("button", { type: "button", class: "control quiet", text: "Clear", on: { click: () => { st.picked.clear(); drawRows(); } } }));
    }
    function drawRows() {
      const vis = filtered();
      const page = vis.slice(0, st.limit);
      // Only rows shown stay selected, so a delete never reaches rows a filter hid.
      const showing = new Set(page.map((r) => r.type + ":" + r.id));
      [...st.picked].forEach((k) => { if (!showing.has(k)) st.picked.delete(k); });
      count.textContent = plural(vis.length, "request") + (vis.length > page.length ? ", showing the first " + page.length : "");
      if (!vis.length) { list.replaceChildren(el("p", { class: "empty", text: "Nothing matches. Try another filter or go back further." })); drawBulk(); return; }
      const head = el("tr", {}, [
        d.can_delete ? el("th", { class: "pick-col" }, (() => {
          const all = el("input", { type: "checkbox", "aria-label": "Select all shown" });
          all.checked = page.every((r) => st.picked.has(r.type + ":" + r.id));
          all.addEventListener("change", () => { page.forEach((r) => all.checked ? st.picked.add(r.type + ":" + r.id) : st.picked.delete(r.type + ":" + r.id)); drawRows(); });
          return all;
        })()) : null,
        el("th", { text: "When" }), el("th", { text: "Student" }), el("th", { text: "What" }), el("th", { text: "Status" }),
      ]);
      const body = page.map((r) => {
        const key = r.type + ":" + r.id;
        const box = d.can_delete ? el("input", { type: "checkbox", "aria-label": "Select " + r.student + ", " + day(r.date), checked: st.picked.has(key) }) : null;
        if (box) box.addEventListener("change", () => { box.checked ? st.picked.add(key) : st.picked.delete(key); drawBulk(); });
        const whenText = r.type === "absence" ? dates(r.date, r.end) : day(r.date);
        const statusText = r.type === "absence"
          ? ({ pending: "Waiting", changes: "Changes asked for", approved: "Approved", cancelled: "Cancelled" })[r.status]
          : ({ scheduled: "Booked", needs_time: "Needs a time", cancelled: "Cancelled" })[r.status] || r.status;
        return el("tr", { class: r.status === "cancelled" ? "is-cancelled" : null }, [
          box ? el("td", { class: "pick-col" }, box) : null,
          el("td", { class: "when" }, [el("span", { class: "type-tag type-" + r.type, text: r.type === "absence" ? "Absence" : "Test" }), " " + whenText]),
          el("td", {}, [r.type === "absence" ? el("a", { href: "#absence/" + r.id, text: r.student }) : el("span", { text: r.student }),
            r.cls ? el("span", { class: "muted", text: " · " + r.cls }) : null]),
          el("td", {}, [el("span", { text: r.what }), el("span", { class: "muted sub", text: r.detail })]),
          el("td", {}, el("span", { class: "state state-" + r.status, text: statusText })),
        ]);
      });
      const more = vis.length > page.length ? el("p", { class: "more-row" }, el("button", { type: "button", class: "control", text: "Show more", on: { click: () => { st.limit += 200; drawRows(); } } })) : null;
      list.replaceChildren(el("table", { class: "req-table" }, [el("thead", {}, head), el("tbody", {}, body)]), more || "");
      drawBulk();
    }
    view.replaceChildren(el("section", { class: "sheet" }, [tools, count, list, bulk]));
    drawRows();
    if (st.q) search.focus();
  }

  // --- Booking form ------------------------------------------------------------------------

  function showBookingForm() {
    const o = me.options;
    const course = el("select", { required: true }, [el("option", { value: "", text: "Choose a class" }), ...me.student_courses.map((c) => el("option", { value: c.id, text: c.name }))]);
    const assessment = el("select", { disabled: true }, el("option", { value: "", text: "Choose a class first" }));
    const otherName = el("input", { type: "text", placeholder: "What's the test?", hidden: true, maxlength: "255" });
    const date = el("input", { type: "date", required: true, min: todayIso() });
    // From differentiation tags, when the school uses them: only this
    // student's accommodations, already ticked.
    const mine = o.mine || { state: "off", accommodations: o.accommodations };
    const accList = mine.state === "off" ? o.accommodations : mine.accommodations;
    const accBoxes = accList.map((a) => el("input", { type: "checkbox", value: a, checked: mine.state === "tags" }));
    const accHint = mine.state === "tags" ? el("p", { class: "hint", text: "Your accommodations on file. Untick any you don't need for this test." })
      : mine.state === "unread" ? el("p", { class: "hint", text: "Choose the accommodations you have. Your teacher will check them." }) : null;
    const accNotes = el("ul", { class: "notes" });
    const startName = "start-" + Math.random().toString(36).slice(2);
    const starts = [...o.start_times.map((t) => ({ value: t.time, label: t.label })), { value: "", label: "None of these times work for me" }];
    const startRadios = starts.map((s) => el("input", { type: "radio", name: startName, value: s.value }));
    const custom = el("textarea", { rows: "2", maxlength: "2000", placeholder: "e.g. I have a doctor's appointment until 10. Your teacher will choose a time with you." });
    const customField = field("What would work?", custom);
    customField.hidden = true;
    const second = el("select");
    const secondField = field("Second sitting starts", second, " ");
    secondField.hidden = true;
    const note = el("textarea", { rows: "2", maxlength: "2000", placeholder: "Anything your teacher should know (optional)" });
    const result = el("div", { "aria-live": "polite" });
    const submit = el("button", { type: "submit", class: "control primary", text: "Book" });

    let items = [];
    course.addEventListener("change", async () => {
      assessment.replaceChildren(el("option", { value: "", text: "Loading…" }));
      assessment.disabled = true;
      if (!course.value) return;
      try {
        items = (await api("/api/requests/assessments?course=" + course.value)).items;
      } catch (e) { items = []; }
      assessment.replaceChildren(
        el("option", { value: "", text: items.length ? "Choose the test" : "No upcoming work found" }),
        ...items.map((it) => el("option", { value: it.id, text: (it.kind === "S" ? "(S) " : "") + it.name + " · due " + day(localDue(it.due_at)) })),
        el("option", { value: "other", text: "Something else" }),
      );
      assessment.disabled = false;
    });
    assessment.addEventListener("change", () => {
      otherName.hidden = assessment.value !== "other";
      const it = items.find((x) => String(x.id) === assessment.value);
      if (it && !date.value) date.value = localDue(it.due_at);
    });

    function blocks() {
      const chosen = accBoxes.filter((b) => b.checked).map((b) => b.value);
      let best = [o.test_minutes];
      for (const [name, b] of Object.entries(o.blocks)) if (chosen.includes(name) && b.reduce((x, y) => x + y) > best.reduce((x, y) => x + y)) best = b;
      return { chosen, best };
    }
    function update() {
      const { chosen, best } = blocks();
      accNotes.replaceChildren(...chosen.filter((a) => o.accommodation_notes[a]).map((a) => el("li", { text: o.accommodation_notes[a] })));
      const start = (startRadios.find((r) => r.checked) || {}).value;
      customField.hidden = start !== "";
      const split = best.length > 1 && start;
      secondField.hidden = !split;
      if (split) {
        const [h, m] = start.split(":").map(Number);
        const earliest = h * 60 + m + best[0] + o.min_gap_minutes;
        const later = o.start_times.filter((t) => { const [th, tm] = t.time.split(":").map(Number); return th * 60 + tm >= earliest; });
        const keep = second.value;
        second.replaceChildren(...(later.length ? later.map((t) => el("option", { value: t.time, text: t.label })) : [el("option", { value: "", text: "No later start time that day: choose a different first sitting" })]));
        if (later.some((t) => t.time === keep)) second.value = keep;
        secondField.querySelector(".hint").textContent = "Each sitting is " + best[0] + " minutes, at least " + o.min_gap_minutes + " minutes apart.";
      }
      const minutes = best.reduce((x, y) => x + y);
      submit.textContent = start === "" ? "Send to my teacher" : "Book" + (best.length > 1 ? " two sittings" : " (" + minutes + " minutes)");
    }
    accBoxes.forEach((b) => b.addEventListener("change", update));
    startRadios.forEach((r) => r.addEventListener("change", update));

    const form = el("form", { class: "sheet req-form", novalidate: true }, [
      el("h2", { class: "sheet-h", text: "Book test accommodations" }),
      el("p", { class: "muted pad", text: "For an in-class summative. Book at least " + o.notice_hours + " hours ahead; you'll test in your usual classroom." + (me.calendar ? (me.student_invites ? " You and your teacher get a calendar invite." : " Your teacher gets a calendar invite.") : "") }),
      el("div", { class: "form-grid" }, [
        field("Class", course),
        el("div", { class: "field" }, [el("label", { for: "assess", text: "Test" }), assessment, otherName]),
        field("Date", date),
      ]),
      el("fieldset", { class: "field" }, [el("legend", { text: "Accommodations" }), accHint, el("div", { class: "checks" }, accBoxes.map((b, i) => el("label", { class: "check" }, [b, " " + accList[i]]))), accNotes]),
      el("fieldset", { class: "field" }, [el("legend", { text: "Start time" }), el("div", { class: "checks" }, startRadios.map((r, i) => el("label", { class: "check" }, [r, " " + starts[i].label]))), el("p", { class: "hint", text: "Tests start and finish the same day." + (o.test_time_note ? " " + o.test_time_note : "") })]),
      secondField, customField,
      field("Note for your teacher", note),
      el("div", { class: "form-foot" }, [el("a", { href: "#mine", class: "control quiet", text: "Back" }), submit]),
      result,
    ]);
    assessment.id = "assess";
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const { chosen } = blocks();
      const start = (startRadios.find((r) => r.checked) || {});
      const problems = [];
      if (!course.value) problems.push("Choose a class.");
      if (!date.value) problems.push("Choose the test date.");
      if (!chosen.length) problems.push("Choose at least one accommodation.");
      if (start.value === undefined) problems.push("Choose a start time.");
      if (start.value === "" && !custom.value.trim()) problems.push("Say what time would work.");
      if (problems.length) return result.replaceChildren(status("error", problems.join(" ")));
      const it = items.find((x) => String(x.id) === assessment.value);
      const done = busy(submit, "Booking…");
      try {
        const r = await api("/api/requests/bookings", {
          course_id: Number(course.value), assessment_id: it ? it.id : null,
          assessment_name: it ? it.name : otherName.value.trim(), date: date.value,
          start: start.value, second_start: secondField.hidden ? "" : second.value,
          custom_request: start.value === "" ? custom.value.trim() : "", accommodations: chosen, note: note.value.trim(),
        });
        flash = r.status === "needs_time" ? "Sent to your teacher, who will choose a time with you." : "Booked." + (r.invited ? " Check your calendar for the invite." : "");
        location.hash = "#mine";
      } catch (err) { done(); result.replaceChildren(status("error", err.message)); }
    });
    update();
    if (mine.state === "tags" && !accList.length) {
      // Nothing on file: say so plainly instead of a form that can't be sent.
      view.replaceChildren(el("section", { class: "sheet req-form" }, [
        el("h2", { class: "sheet-h", text: "Book test accommodations" }),
        status("", "There are no test accommodations on file for you. If you think that's wrong, talk to the academic support team; once they're added in Canvas, you can book here."),
        el("div", { class: "form-foot" }, el("a", { href: "#mine", class: "control quiet", text: "Back" }))]));
      return;
    }
    view.replaceChildren(form);
  }

  // --- Planned absence: new ------------------------------------------------------------------

  function itemLine(it, extra) {
    return el("div", { class: "item-head" }, [
      kindBadge(it.kind) || el("span", { class: "kind kind-none", "aria-hidden": "true" }),
      link(it.name, it.url),
      el("span", { class: "muted", text: " due " + when(it.due_at) }),
      it.new ? el("span", { class: "new-badge", text: "New since planned" }) : null,
      extra || null,
    ]);
  }

  function planInputs(it, existing) {
    const text = el("textarea", { rows: "1", maxlength: "2000", placeholder: "Your plan, e.g. turn it in early, or ask for a new due date" });
    const by = el("input", { type: "date", "aria-label": "Done by" });
    if (existing) { text.value = existing.plan || ""; by.value = existing.by || ""; }
    return { node: el("div", { class: "plan-row" }, [text, el("label", { class: "by" }, ["Done by ", by])]), read: () => ({ plan: text.value.trim(), by: by.value }) };
  }

  function showAbsenceForm() {
    const o = me.options;
    const start = el("input", { type: "date", min: todayIso(), required: true });
    const end = el("input", { type: "date", min: todayIso(), required: true });
    const reasons = o.reasons.map((r) => el("input", { type: "checkbox", value: r }));
    const note = el("textarea", { rows: "2", maxlength: "2000", placeholder: "Anything your teachers should know (optional)" });
    const work = el("div", { class: "work" }, el("p", { class: "muted pad", text: "Choose your dates to see the work due while you're out." }));
    const result = el("div", { "aria-live": "polite" });
    const submit = el("button", { type: "submit", class: "control primary", text: "Send to my teachers" });
    let courses = [];  // [{course, miss, inputs:{aid: reader}, extra}]
    let seq = 0;

    async function loadWork() {
      if (!start.value || !end.value) return;
      if (end.value < start.value) { end.value = start.value; }
      const mine = ++seq;
      work.replaceChildren(status("", "Reading your classes from Canvas…"));
      let data;
      try { data = await api("/api/requests/absence-preview?start=" + start.value + "&end=" + end.value); } catch (e) { return work.replaceChildren(status("error", e.message)); }
      if (mine !== seq) return;
      courses = data.courses.map((c) => {
        const miss = el("input", { type: "checkbox", checked: true });
        const inputs = {};
        const extra = el("textarea", { rows: "1", maxlength: "2000", placeholder: "Anything else for this class, e.g. a lab or presentation to make up" });
        const body = el("div", { class: "course-body" }, [
          c.items.length ? el("ul", { class: "plain items" }, c.items.map((it) => {
            const p = planInputs(it);
            inputs[it.id] = p.read;
            return el("li", {}, [itemLine(it), p.node]);
          })) : el("p", { class: "muted", text: "Nothing due in Canvas while you're out or in the " + o.lookahead_days + " days after." }),
          extra,
        ]);
        miss.addEventListener("change", () => { body.hidden = !miss.checked; });
        const teachers = c.teachers.map((t) => t.name).join(", ") || "no teacher listed";
        const card = el("div", { class: "course-card plan-card" }, [
          el("label", { class: "course-head check" }, [miss, el("span", { class: "course-name", text: c.name }), el("span", { class: "muted", text: teachers })]),
          body,
        ]);
        return { course: c, miss, inputs, extra, card };
      });
      work.replaceChildren(
        el("p", { class: "muted pad", text: "Work due " + dates(start.value, data.window_end) + ". Uncheck any class you won't miss. Each teacher approves their class's part of your plan." }),
        ...courses.map((x) => x.card),
      );
    }
    start.addEventListener("change", () => { if (!end.value || end.value < start.value) end.value = start.value; end.min = start.value; loadWork(); });
    end.addEventListener("change", loadWork);

    const form = el("form", { class: "sheet req-form", novalidate: true }, [
      el("h2", { class: "sheet-h", text: "Plan an absence" }),
      el("p", { class: "muted pad", text: "Plan at least a week ahead. Summative deadlines are usually set two or more weeks out; if you'll be away while a summative is in progress, plan with your teacher to work ahead." }),
      el("div", { class: "form-grid" }, [field("First day away", start), field("Last day away", end)]),
      el("fieldset", { class: "field" }, [el("legend", { text: "Reason" }), el("div", { class: "checks" }, reasons.map((b, i) => el("label", { class: "check" }, [b, " " + o.reasons[i]])))]),
      field("Note for your teachers", note),
      work,
      el("div", { class: "form-foot" }, [el("a", { href: "#mine", class: "control quiet", text: "Back" }), submit]),
      result,
    ]);
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const chosenReasons = reasons.filter((b) => b.checked).map((b) => b.value);
      const missing = courses.filter((x) => x.miss.checked);
      const problems = [];
      if (!start.value || !end.value) problems.push("Choose your dates.");
      if (!chosenReasons.length) problems.push("Choose a reason.");
      if (start.value && !missing.length) problems.push("Choose at least one class you'll miss.");
      if (problems.length) return result.replaceChildren(status("error", problems.join(" ")));
      const payload = {};
      for (const x of missing) {
        const plans = {};
        for (const [aid, read] of Object.entries(x.inputs)) { const p = read(); if (p.plan || p.by) plans[aid] = p; }
        payload[x.course.id] = { plans, extra: x.extra.value.trim() };
      }
      const done = busy(submit, "Sending…");
      try {
        const r = await api("/api/requests/absences", { start: start.value, end: end.value, reasons: chosenReasons, note: note.value.trim(), courses: payload });
        flash = "Sent. Your teachers will see your plan in Canvas.";
        location.hash = "#absence/" + r.id;
      } catch (err) { done(); result.replaceChildren(status("error", err.message)); }
    });
    view.replaceChildren(form);
  }

  // --- Planned absence: one --------------------------------------------------------------------

  async function showAbsence(id, soft) {
    if (!soft) view.replaceChildren(status("", "Loading…"));
    let a;
    try { a = await api("/api/requests/absences/" + encodeURIComponent(id)); } catch (e) { return view.replaceChildren(status("error", e.message)); }
    const reload = () => window.Insights.keepScroll(() => showAbsence(id, true));
    const isStudent = a.relation === "student";
    const head = el("div", { class: "absence-head" }, [
      el("h2", { class: "student-name", text: isStudent ? "Your planned absence" : a.student_name }),
      el("p", { class: "lede" }, [el("strong", { text: dates(a.start, a.end) }), " · " + a.reasons.join(", ") + " · back " + day(a.returns_on)]),
      a.note ? el("blockquote", { class: "note-in-margin" }, [el("p", { text: a.note }), el("cite", { text: isStudent ? "Your note" : a.student_name })]) : null,
      a.status === "cancelled" ? status("error", "This absence was cancelled.") : null,
    ]);
    // A teacher's own classes first, apart from the rest of the plan.
    const mineC = a.relation !== "student" ? a.courses.filter((c) => c.can_decide) : [];
    const cards = a.courses.filter((c) => !mineC.includes(c)).map((c) => absenceCourse(a, c, reload));
    const askedPart = mineC.length ? window.Insights.asked({ lede: "Look over the plan for your " + (mineC.length > 1 ? "classes" : "class") + " and approve it or ask for changes. The rest of the plan is below.",
      items: mineC.map((c) => ({ node: absenceCourse(a, c, reload), done: c.status !== "pending" })) }) : null;
    const foot = [];
    if (isStudent && a.status === "active") {
      const cancel = el("button", { type: "button", class: "control quiet", text: "Cancel this absence" });
      cancel.addEventListener("click", async () => {
        if (!confirm("Cancel this planned absence? Your teachers will be told.")) return;
        const done = busy(cancel, "Cancelling…");
        try { await api("/api/requests/absences/" + id + "/cancel", {}); reload(); } catch (e) { done(); alert(e.message); }
      });
      foot.push(cancel);
    }
    if (me.admin) {
      const del = el("button", { type: "button", class: "control danger-quiet", text: "Delete for good" });
      del.addEventListener("click", async () => {
        if (!confirm("Delete this planned absence for good? The student and teachers won't see it any more. This can't be undone.")) return;
        const done = busy(del, "Deleting…");
        try { await api("/api/requests/delete", { absences: [id] }); allState.data = null; flash = "Deleted."; location.hash = isStudent ? "#mine" : "#all"; } catch (e) { done(); alert(e.message); }
      });
      foot.push(del);
    }
    view.replaceChildren(...[
      el("a", { href: isStudent ? "#mine" : a.relation === "viewer" || a.relation === "admin" ? "#all" : "#teaching", class: "back", text: "← All requests" }),
      flashNode(), head, askedPart,
      askedPart && cards.length ? window.Insights.fullHeading("The rest of the plan", "Their other classes, to read.") : null,
      el("div", { class: "course-list" }, cards), el("div", { class: "form-foot" }, foot),
    ].filter(Boolean));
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

  function absenceCourse(a, c, reload) {
    const isStudent = a.relation === "student";
    const editable = isStudent && a.status === "active";
    const deciding = c.can_decide && a.status === "active";
    const readers = {};
    const dueInputs = {};
    const items = c.items.map((it) => {
      const bits = [itemLine(it)];
      if (editable) {
        const p = planInputs(it, it.plan);
        readers[it.id] = p.read;
        bits.push(p.node);
      } else if (it.plan) {
        bits.push(el("p", { class: "plan-text" }, [el("strong", { text: "Plan: " }), it.plan.plan || "", it.plan.by ? " (done by " + day(it.plan.by) + ")" : ""]));
      } else {
        bits.push(el("p", { class: "plan-text muted", text: "No plan written for this yet." }));
      }
      if (it.new_due) {
        bits.push(el("p", { class: it.new_due.error ? "plan-text error" : "plan-text" },
          it.new_due.error ? "New due date not set in Canvas: " + it.new_due.error : "New due date " + when(it.new_due.due_at) + (it.new_due.applied ? ", set in Canvas" : "")));
      }
      if (deciding) {
        // A date, and a time that starts at the course's default due time in Canvas.
        const date = el("input", { type: "date", class: "inline-input", "aria-label": "New due date for " + it.name });
        const time = el("input", { type: "time", class: "inline-input", value: c.due_time || "23:59", "aria-label": "Due time for " + it.name });
        dueInputs[it.id] = { get value() { return date.value ? date.value + "T" + (time.value || c.due_time || "23:59") : ""; } };
        bits.push(el("label", { class: "by" }, ["New due date for this student ", date, " at ", time]));
      }
      return el("li", { class: it.new ? "is-new" : "" }, bits);
    });
    const extras = c.extra.map((x) => el("li", { class: "extra" }, [el("span", { text: x.text }), el("span", { class: "muted", text: " · " + (x.by === "teacher" ? x.by_name : "student") })]));
    const gone = (c.other_plans || []).map((p) => el("li", { class: "extra muted", text: "Plan for an assignment no longer due in this window: " + (p.plan || "") }));

    const actions = [];
    const msg = el("div", { "aria-live": "polite" });
    if (editable && c.status !== "approved" || editable && c.items.some((it) => it.new)) {
      const extra = el("textarea", { rows: "1", maxlength: "2000", placeholder: "Add something else for this class (optional)" });
      const save = el("button", { type: "button", class: "control", text: "Save my plan" });
      save.addEventListener("click", async () => {
        const plans = {};
        for (const [aid, read] of Object.entries(readers)) { const p = read(); if (p.plan || p.by) plans[aid] = p; }
        const done = busy(save, "Saving…");
        try { await api("/api/requests/absences/" + a.id + "/courses/" + c.course_id + "/plan", { plans, extra: extra.value.trim() }); flash = "Saved. Your teacher has been told."; reload(); }
        catch (e) { done(); msg.replaceChildren(status("error", e.message)); }
      });
      actions.push(extra, save);
    }
    if (deciding) {
      const note = el("textarea", { rows: "2", maxlength: "2000", placeholder: "Note to the student (required if asking for changes)" });
      const apply = el("input", { type: "checkbox", checked: true });
      const approve = el("button", { type: "button", class: "control primary", text: c.status === "approved" ? "Approve again" : "Approve" });
      const changes = el("button", { type: "button", class: "control", text: "Ask for changes" });
      const add = el("input", { type: "text", maxlength: "2000", placeholder: "Add to the list, e.g. make up the lab Tuesday", class: "grow" });
      const addBtn = el("button", { type: "button", class: "control quiet", text: "Add" });
      async function decide(decision, button) {
        const new_due = {};
        for (const [aid, input] of Object.entries(dueInputs)) if (input.value) new_due[aid] = input.value + ":00" + offsetFor(input.value);
        const done = busy(button, "Saving…");
        try {
          const r = await api("/api/requests/absences/" + a.id + "/courses/" + c.course_id + "/decision", { decision, note: note.value.trim(), new_due, apply_in_canvas: apply.checked });
          const failed = Object.values(r.new_due || {}).filter((n) => n.error);
          flash = (decision === "approve" ? "Approved." : "Sent back to the student.") + (failed.length ? " " + plural(failed.length, "due date") + " couldn't be set in Canvas." : "") + " The student has been told.";
          reload();
        } catch (e) { done(); msg.replaceChildren(status("error", e.message)); }
      }
      approve.addEventListener("click", () => decide("approve", approve));
      changes.addEventListener("click", () => decide("changes", changes));
      addBtn.addEventListener("click", async () => {
        if (!add.value.trim()) return add.focus();
        const done = busy(addBtn, "Adding…");
        try { await api("/api/requests/absences/" + a.id + "/courses/" + c.course_id + "/items", { text: add.value.trim() }); reload(); } catch (e) { done(); msg.replaceChildren(status("error", e.message)); }
      });
      actions.push(
        el("div", { class: "add-row" }, [add, addBtn]),
        note,
        el("label", { class: "check" }, [apply, " Set new due dates in Canvas for this student"]),
        el("div", { class: "decide-row" }, [changes, approve]),
      );
    }

    const decided = c.decided_by ? el("p", { class: "muted" }, [COURSE_STATUS[c.status] + " by " + c.decided_by + (c.decided_at ? ", " + when(c.decided_at) : "")]) : null;
    return el("section", { class: "course-card" + (c.status === "approved" ? " is-approved" : c.status === "changes" ? " flagged" : "") }, [
      el("div", { class: "course-head static" }, [
        el("span", { class: "course-name", text: c.name }),
        el("span", { class: "muted", text: c.teacher_names.join(", ") }),
        courseBadge(c),
      ]),
      el("div", { class: "course-body" }, [
        decided,
        canvasChanges(c.canvas_changes, "absence", a.id, c.course_id, c.can_decide, reload),
        c.teacher_note ? el("blockquote", { class: "note-in-margin" }, [el("p", { text: c.teacher_note }), el("cite", { text: c.decided_by })]) : null,
        c.items_note ? status("error", c.items_note) : null,
        items.length || extras.length || gone.length ? el("ul", { class: "plain items" }, [...items, ...extras, ...gone]) : el("p", { class: "muted", text: "Nothing due in Canvas while the student is out." }),
        actions.length ? el("div", { class: "card-actions" }, actions) : null,
        msg,
      ]),
    ]);
  }

  // "2026-12-04T23:59" in the school's zone -> "-08:00"
  function offsetFor(local) {
    const d = new Date(local + ":00Z");
    const parts = new Intl.DateTimeFormat("en-US", { timeZone: tz, timeZoneName: "longOffset" }).formatToParts(d);
    const off = (parts.find((p) => p.type === "timeZoneName") || {}).value || "GMT";
    return off === "GMT" ? "Z" : off.replace("GMT", "");
  }

  // --- Router -----------------------------------------------------------------------------------

  let flash = "";
  function flashNode() {
    if (!flash) return null;
    const n = status("ok", flash);
    flash = "";
    return n;
  }

  function route() {
    const tabsList = tabs();
    let h = location.hash || tabsList[0] || "#mine";
    markTab(h.split("/")[0]);
    window.scrollTo(0, 0);
    const f = flashNode();
    if (h === "#booking/new") return showBookingForm();
    if (h === "#absence/new") return showAbsenceForm();
    const m = h.match(/^#absence\/([\w-]+)/);
    if (m) { if (f) flash = f.textContent; return showAbsence(m[1]); }
    if (h === "#change/new") return showChangeForm();
    const mc = h.match(/^#change\/([\w-]+)/);
    if (mc) { if (f) flash = f.textContent; return showChange(mc[1]); }
    const scope = h === "#teaching" ? "teaching" : h === "#all" ? "all" : h === "#changes" ? "changes" : "mine";
    showList(scope).then(() => { if (f) view.prepend(f); });
  }

  async function start() {
    try { me = await window.Insights.cached("/api/requests/me", 120000); } catch (e) { $("status").className = "status error"; $("status").textContent = e.message; return; }
    if ($("cmapLink")) $("cmapLink").hidden = !(me.teacher_courses.length || me.admin);
    if ($("settingsLink")) $("settingsLink").hidden = !me.settings;
    tz = me.options.timezone;
    $("loading").hidden = true;
    view.hidden = false;
    const changesStaff = me.changes && me.changes.on && (me.changes.registrar || me.changes.advisor);
    if (!me.student_courses.length && !me.teacher_courses.length && !seesAll() && !changesStaff) {
      view.replaceChildren(status("", "You don't have any current classes in Canvas."));
      return;
    }
    if (!location.hash) history.replaceState(null, "", me.teacher_courses.length ? "#teaching" : me.student_courses.length ? "#mine"
      : me.changes && me.changes.on && (me.changes.registrar || me.changes.advisor) ? "#changes" : "#all");
    window.addEventListener("hashchange", route);
    route();
    // The lists keep themselves current while the page is open.
    window.Insights.live(async () => {
      const h = location.hash || "#mine";
      const scope = { "#mine": "mine", "#teaching": "teaching", "#changes": "changes" }[h];
      if (!scope) return;
      const before = JSON.stringify(shownList);
      const d = await api("/api/requests", undefined, { quiet: true, cache: true });
      if (JSON.stringify(d) !== before && location.hash === h) window.Insights.keepScroll(() => showList(scope, d));
    });
  }
  start();
})();
