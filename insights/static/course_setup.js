// Course setup (admins): the school's checklist for getting a course ready,
// and every course's progress.
(function () {
  "use strict";

  const I = window.Insights;
  const { el, api, plural } = I;
  const $ = (id) => document.getElementById(id);
  const view = $("view"), nav = $("views");
  let data = null, year = "", tabName = "progress";

  function sheet(title, hint, children) {
    return el("section", { class: "sheet pad" }, [el("h2", { class: "sheet-h", text: title }), hint ? el("p", { class: "muted", text: hint }) : null, ...[].concat(children)]);
  }
  function when(iso) { return iso ? new Date(iso).toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }) : ""; }

  async function load() {
    $("loading").hidden = false; $("status").textContent = "Reading the year's courses…";
    try {
      data = await api("/api/course-setup" + (year ? "?year=" + encodeURIComponent(year) : ""));
      year = data.year;
      $("loading").hidden = true; view.hidden = false;
      draw();
    } catch (e) { $("status").textContent = e.message; $("status").className = "status error"; }
  }

  function draw() {
    nav.replaceChildren(...[["progress", "Every course"], ["list", "The checklist"]].map(([k, t]) =>
      el("a", { href: "#" + k, "aria-current": tabName === k ? "page" : null, text: t, on: { click: (e) => { e.preventDefault(); tabName = k; draw(); } } })));
    nav.hidden = false;
    return tabName === "list" ? drawList() : drawProgress();
  }

  // --- The checklist ---------------------------------------------------------------

  function drawList() {
    const cfg = JSON.parse(JSON.stringify(data.config));
    const box = el("div", { class: "cs-edit" });
    const redraw = () => box.replaceChildren(...cfg.items.map((it, i) => {
      const id = (f) => "cs-" + f + "-" + i;
      const kind = el("select", { id: id("auto"), on: { change: (e) => { it.auto = e.target.value; } } },
        [el("option", { value: "", text: "The teacher ticks it" })].concat(Object.entries(data.checks).map(([k, t]) => el("option", { value: k, text: "Insights checks: " + t.toLowerCase(), selected: it.auto === k }))));
      const move = (d) => { const j = i + d; if (j < 0 || j >= cfg.items.length) return; [cfg.items[i], cfg.items[j]] = [cfg.items[j], cfg.items[i]]; redraw(); };
      return el("div", { class: "cs-row sheet pad" }, [
        el("div", { class: "form-grid two" }, [
          el("div", { class: "field" }, [el("label", { for: id("t"), text: (i + 1) + ". Item" }), el("input", { id: id("t"), type: "text", value: it.title, maxlength: "140", on: { input: (e) => { it.title = e.target.value; } } })]),
          el("div", { class: "field" }, [el("label", { for: id("auto"), text: "Done when" }), kind]),
          el("div", { class: "field" }, [el("label", { for: id("h"), text: "Help for teachers" }), el("textarea", { id: id("h"), rows: "2", maxlength: "400", on: { input: (e) => { it.help = e.target.value; } } }, it.help || "")]),
          el("div", { class: "field" }, [el("label", { for: id("l"), text: "Where to do it (optional)" }), el("input", { id: id("l"), type: "text", value: it.link || "", placeholder: "/settings, or https://…", on: { input: (e) => { it.link = e.target.value; } } }),
            el("p", { class: "hint", text: "A path in the course (like /settings) or a web address, such as your handbook's page." })]),
        ]),
        el("div", { class: "inline-row" }, [
          el("label", { class: "check" }, [el("input", { type: "checkbox", checked: it.required !== false, on: { change: (e) => { it.required = e.target.checked; } } }), " Counts toward done"]),
          el("button", { type: "button", class: "control quiet small", text: "↑", "aria-label": "Move up", on: { click: () => move(-1) } }),
          el("button", { type: "button", class: "control quiet small", text: "↓", "aria-label": "Move down", on: { click: () => move(1) } }),
          el("button", { type: "button", class: "control quiet small", text: "Remove", on: { click: () => { cfg.items.splice(i, 1); redraw(); } } }),
        ]),
      ]);
    }));
    redraw();
    const add = el("button", { type: "button", class: "control", text: "Add an item", on: { click: () => { cfg.items.push({ id: "", title: "", help: "", auto: "", link: "", required: true }); redraw(); } } });
    const due = el("input", { type: "date", id: "csDue", value: cfg.due || "" });
    const on = el("input", { type: "checkbox", id: "csOn", checked: cfg.on !== false });
    const msg = el("span", { class: "status", role: "status" });
    const save = el("button", { type: "button", class: "control primary", text: "Save the checklist", on: { click: async () => {
      msg.textContent = "Saving…"; msg.className = "status";
      try {
        const out = await api("/api/course-setup/config", { items: cfg.items, due: due.value, on: on.checked });
        data.config = out.config; msg.textContent = "Saved. Teachers see it the next time they open Insights in a course."; msg.className = "status ok";
      } catch (e) { msg.textContent = e.message; msg.className = "status error"; }
    } } });
    view.replaceChildren(
      el("p", { class: "lede", text: "What every course should have before students arrive. Teachers see it as Setup, the first tab of Insights in each course, with your help and a link to where in Canvas to do each one." }),
      sheet("When", null, [
        el("p", {}, el("label", { class: "check" }, [on, " Show the checklist in courses"])),
        el("div", { class: "field" }, [el("label", { for: "csDue", text: "Courses should be set up by" }), due,
          el("p", { class: "hint", text: "From three weeks before, the Setup tab opens first in courses with items left, and teachers see them on Home." })]),
      ]),
      el("h2", { class: "sheet-h", text: "Items" }), box,
      el("div", { class: "save-bar" }, [add, save, msg]),
    );
  }

  // --- Every course -----------------------------------------------------------------

  function drawProgress() {
    if (!(data.years || []).length) {
      view.replaceChildren(el("div", { class: "note-bar" }, ["Courses & rosters hasn't been given a school year's Canvas terms yet (", el("a", { href: "/blackbaud#setup", text: "Blackbaud → Setup" }), "). Course setup shows progress for the courses in those terms; teachers still see the checklist in every course."]));
      return;
    }
    const picked = new Set(data.courses.map((c) => c.id));
    const msg = el("span", { class: "status", role: "status" });
    const checkBtn = el("button", { type: "button", class: "control", text: "Check these courses in Canvas", on: { click: async () => {
      checkBtn.disabled = true; msg.textContent = "Reading " + plural(picked.size, "course") + " from Canvas…"; msg.className = "status";
      try { const out = await api("/api/course-setup/check", { course_ids: [...picked] }); await load(); if (out.failed) window.alert(plural(out.failed, "course") + " couldn't be read."); }
      catch (e) { msg.textContent = e.message; msg.className = "status error"; checkBtn.disabled = false; }
    } } });
    const preview = el("div");
    const remindBtn = el("button", { type: "button", class: "control", text: "Remind their teachers", on: { click: async () => {
      msg.textContent = "Writing the messages…"; msg.className = "status";
      try {
        const out = await api("/api/course-setup/remind", { course_ids: [...picked] });
        msg.textContent = "";
        if (!out.messages.length) { msg.textContent = "Nobody to remind: those courses are done, or haven't been checked yet."; return; }
        const send = el("button", { type: "button", class: "control primary", text: "Send " + plural(out.messages.length, "message"), on: { click: async () => {
          send.disabled = true;
          try { const r = await api("/api/course-setup/remind", { course_ids: [...picked], confirm: true }); preview.replaceChildren(el("p", { class: "status ok", text: "Sent " + r.sent + " of " + r.of + " in Canvas Inbox." })); }
          catch (e) { preview.replaceChildren(el("p", { class: "status error", text: e.message })); }
        } } });
        preview.replaceChildren(sheet("Messages to send", "One Canvas message to each teacher, from you, listing what's left in each of their courses.", [
          ...out.messages.map((m) => el("details", { class: "cs-msg" }, [el("summary", { text: m.name + " · " + plural(m.course_ids.length, "course") }), el("pre", { class: "fine", text: m.body })])),
          el("div", { class: "form-foot" }, [send, el("button", { type: "button", class: "control quiet", text: "Cancel", on: { click: () => preview.replaceChildren() } })])]));
      } catch (e) { msg.textContent = e.message; msg.className = "status error"; }
    } } });
    const checked = data.courses.filter((c) => c.done != null);
    const done = checked.filter((c) => c.done >= c.total).length;
    const rows = data.courses.map((c) => el("tr", {}, [
      el("td", {}, el("input", { type: "checkbox", checked: true, "aria-label": c.name, on: { change: (e) => { e.target.checked ? picked.add(c.id) : picked.delete(c.id); } } })),
      el("th", { scope: "row" }, [el("a", { href: data.canvas + "/courses/" + c.id, target: "_top", text: c.name }), el("span", { class: "block fine", text: [c.code, c.term].filter(Boolean).join(" · ") })]),
      el("td", { text: c.teachers.join(", ") || "—" }),
      el("td", {}, c.done == null ? el("span", { class: "muted", text: "Not checked yet" }) : [
        el("span", { class: "state " + (c.done >= c.total ? "st-done" : "st-waiting"), text: c.done + " of " + c.total }),
        c.checked_at ? el("span", { class: "block fine", text: "checked " + I.ago(c.checked_at) }) : null]),
      el("td", { class: "fine", text: c.left.join(", ") + (c.reminded_at ? " · reminded " + when(c.reminded_at) : "") }),
    ]));
    const due = data.config.due ? " · due " + new Date(data.config.due + "T12:00:00").toLocaleDateString(undefined, { month: "long", day: "numeric" }) : "";
    view.replaceChildren(
      el("div", { class: "view-head" }, [
        data.years.length > 1 ? el("label", { class: "inline-pick" }, ["School year ", el("select", { on: { change: (e) => { year = e.target.value; load(); } } }, data.years.map((y) => el("option", { value: y, text: y, selected: y === year })))]) : null,
        el("span", { class: "muted", text: plural(data.courses.length, "course") + " in " + year + "'s Canvas terms · " + done + " set up, " + (checked.length - done) + " with items left, " + (data.courses.length - checked.length) + " not checked yet" + due })]),
      el("section", { class: "sheet" }, [
        el("div", { class: "table-wrap" }, el("table", { class: "sums rv-table" }, [
          el("thead", {}, el("tr", {}, ["", "Course", "Teachers", "Done", "Left"].map((h) => el("th", { scope: "col", text: h })))),
          el("tbody", {}, rows)])),
        el("div", { class: "form-foot pad" }, [checkBtn, remindBtn, msg]),
        el("p", { class: "fine pad", text: "A course is checked when its teacher opens Insights in it, or here. Teachers' own ticks count as soon as they make them." })]),
      preview);
  }

  load().then(() => {
    if (!I.guides) return;
    I.guides("course_setup", [{ id: "course-setup-admin", title: "Set up the course checklist", auto: !data.config.at, steps: [
      { title: "Write the checklist", text: "On The checklist: what every course needs. Insights can check some in Canvas itself (syllabus, home page, modules, grading scheme, published); teachers tick the rest.", target: "The checklist" },
      { title: "Choose a date", text: "From three weeks before, the Setup tab opens first in courses with items left, and teachers see them on Home." },
      { title: "Follow along", text: "Every course shows each course's progress. Check them in Canvas, then remind the teachers of courses with items left (a preview first)." },
    ] }]);
  });
})();
