// Canvas tools: earlier courses for teachers, and a one-button Canvas check-up.
(function () {
  "use strict";

  const I = window.Insights;
  const { el, api, status, plural } = I;
  const $ = (id) => document.getElementById(id);
  const view = $("view"), nav = $("views");
  const bb = view.dataset.blackbaud === "1";

  function tabs(active) {
    nav.replaceChildren(...[["checkup", "Check-up"], ["access", "Earlier courses for teachers"]].map(([k, t]) =>
      el("a", { href: "#" + k, "aria-current": active === k ? "page" : null, text: t })));
    nav.hidden = false;
  }
  function sheet(title, hint, children) {
    return el("section", { class: "sheet pad" }, [el("h2", { class: "sheet-h", text: title }), hint ? el("p", { class: "muted", text: hint }) : null, ...[].concat(children).filter(Boolean)]);
  }
  function when(iso) { return iso ? new Date(iso).toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }) : ""; }
  function canvasLink(id, text) { return el("a", { href: (view.dataset.canvas || "") + "/courses/" + id, target: "_blank", rel: "noopener", text }); }

  // --- Check-up ------------------------------------------------------------------

  let run = null, groups = {}, picked = null, pickedFor = "";
  async function drawCheckup() {
    tabs("checkup");
    if (!run) {
      try { const out = await api("/api/canvas/checkup"); run = out.run; groups = out.groups; } catch (e) { view.replaceChildren(status("error", e.message)); return; }
    }
    const msg = el("span", { class: "status", role: "status" });
    const go = el("button", { type: "button", class: "control primary", text: run ? "Run the check-up again" : "Run the check-up", on: { click: async () => {
      go.disabled = true; msg.textContent = "Reading every course in Canvas… (a minute or two for a big account)"; msg.className = "status";
      try { const out = await api("/api/canvas/checkup", {}); run = out; groups = out.groups; drawCheckup(); }
      catch (e) { msg.textContent = e.message; msg.className = "status error"; go.disabled = false; }
    } } });
    const parts = [
      el("p", { class: "lede", text: "One look over your whole Canvas account for what usually needs tidying. Each finding says why it matters; tick the fixes you want and Insights makes them, as you. Anything here can be undone." }),
      el("div", { class: "form-foot left" }, [go, msg, run ? el("span", { class: "muted", text: "Last run " + when(run.at) + " by " + run.by }) : null]),
      bb ? el("p", { class: "fine" }, ["Closing courses at the end of a term, and getting next term's ready, is on ", el("a", { href: "/blackbaud#term", text: "Blackbaud → End of term" }), "."]) : null,
    ];
    if (run) {
      const applied = run.applied || {};
      if (pickedFor !== run.id) { picked = new Set(run.rows.filter((r) => r.fix && r.default && !(applied[r.id] || {}).ok).map((r) => r.id)); pickedFor = run.id; }
      for (const id of [...picked]) if ((applied[id] || {}).ok) picked.delete(id);
      const kinds = Object.keys(groups).filter((k) => run.rows.some((r) => r.kind === k));
      if (!kinds.length) parts.push(sheet("All tidy", "Nothing to fix across " + plural(run.courses, "course") + ".", []));
      for (const k of kinds) {
        const rows = run.rows.filter((r) => r.kind === k);
        const [title, why] = groups[k];
        const list = el("ul", { class: "plain checkup-list" }, rows.map((r) => {
          const a = applied[r.id];
          const box = r.fix && !(a && a.ok) ? el("input", { type: "checkbox", checked: picked.has(r.id), "aria-label": r.label,
            on: { change: (e) => { e.target.checked ? picked.add(r.id) : picked.delete(r.id); sync(); } } }) : null;
          return el("li", { class: a ? (a.ok ? (a.undone ? "undone" : "done") : "bad") : "" }, [
            box ? el("label", { class: "check" }, [box, " ", el("span", { text: r.label })]) : el("span", { class: "row-text", text: r.label }),
            el("span", { class: "muted", text: " · " + [r.code, r.term, r.students ? plural(r.students, "student") : "", r.teachers.join(", ")].filter(Boolean).join(" · ") + " · " }),
            canvasLink(r.course_id, "Open in Canvas"),
            a ? el("span", { class: a.ok ? "ok-tag" : "bad-tag", text: a.ok ? (a.undone ? " Undone" : " Done") : " Didn't work: " + (a.message || "") }) : null,
          ]);
        }));
        const allBox = rows.some((r) => r.fix) ? el("button", { type: "button", class: "control quiet small", text: "Tick all " + rows.filter((r) => r.fix).length, on: { click: () => {
          rows.forEach((r) => { if (r.fix && !(applied[r.id] || {}).ok) picked.add(r.id); }); drawCheckup();
        } } }) : null;
        parts.push(sheet(title + " (" + rows.length + ")", why, [list, allBox]));
      }
      const fixMsg = el("span", { class: "status", role: "status" });
      const fix = el("button", { type: "button", class: "control primary" });
      const sync = () => { fix.textContent = picked.size ? "Make " + plural(picked.size, "fix", "fixes") : "Tick the fixes to make"; fix.disabled = !picked.size; };
      sync();
      fix.addEventListener("click", async () => {
        const rows = run.rows.filter((r) => picked.has(r.id));
        if (!confirm("Make these changes in Canvas, as you?\n\n" + rows.map((r) => "• " + r.label).join("\n"))) return;
        fix.disabled = true; fixMsg.textContent = "Making changes…"; fixMsg.className = "status";
        try {
          let left = 1;
          while (left) { const out = await api("/api/canvas/checkup/" + run.id + "/apply", { ids: [...picked] }); run.applied = out.applied; left = out.left; }
          drawCheckup();
        } catch (e) { fixMsg.textContent = e.message; fixMsg.className = "status error"; fix.disabled = false; }
      });
      const anyDone = Object.values(applied).some((a) => a.ok && !a.undone);
      const undo = anyDone ? el("button", { type: "button", class: "control quiet", text: "Undo this check-up's fixes", on: { click: async () => {
        if (!confirm("Undo every fix made from this check-up?")) return;
        try { const out = await api("/api/canvas/checkup/" + run.id + "/undo", {}); run.applied = out.applied; drawCheckup(); } catch (e) { fixMsg.textContent = e.message; fixMsg.className = "status error"; }
      } } }) : null;
      if (run.rows.some((r) => r.fix)) parts.push(el("div", { class: "save-bar" }, [fix, undo, fixMsg]));
      parts.push(el("p", { class: "fine", text: plural(run.courses, "course") + " looked at" + (run.terms.length ? "; current term: " + run.terms.join(", ") : "") + "." }));
    }
    view.replaceChildren(...parts.filter(Boolean));
  }
  // --- Earlier courses for teachers ---------------------------------------------------

  async function drawAccess() {
    tabs("access");
    view.replaceChildren(status("", "Loading…"));
    let base;
    try { base = await api("/api/canvas/access"); } catch (e) { view.replaceChildren(status("error", e.message)); return; }
    const pickBox = el("div");
    const q = el("input", { type: "search", id: "teacherFind", placeholder: "Type a teacher's name", autocomplete: "off" });
    const found = el("ul", { class: "plain picks-list" });
    let t = null;
    q.addEventListener("input", () => {
      clearTimeout(t);
      t = setTimeout(async () => {
        const v = q.value.trim();
        if (v.length < 2) { found.replaceChildren(); return; }
        try {
          const out = await api("/api/people?q=" + encodeURIComponent(v));
          found.replaceChildren(...out.people.map((p) => el("li", {}, el("button", { type: "button", class: "control quiet", text: p.name + (p.detail ? " · " + p.detail : ""),
            on: { click: () => { found.replaceChildren(); q.value = p.name; choose(p.id, null, p.name); } } }))));
        } catch (e) { found.replaceChildren(el("li", {}, status("error", e.message))); }
      }, 300);
    });
    const choose = async (tid, preset, name) => {
      pickBox.replaceChildren(status("", "Finding the courses they teach, and earlier courses with the same codes…"));
      let s;
      try { s = await api("/api/canvas/access/suggest/" + tid + "?name=" + encodeURIComponent(name || "")); } catch (e) { pickBox.replaceChildren(status("error", e.message)); return; }
      const picked = new Set(preset || []);
      const role = el("select", { id: "accRole" }, Object.entries(base.roles).map(([k, v]) => el("option", { value: k, text: v })));
      const until = el("input", { type: "date", id: "accUntil", value: base.default_until });
      const msg = el("span", { class: "status", role: "status" });
      const go = el("button", { type: "button", class: "control primary", text: "Give access", on: { click: async () => {
        if (!picked.size) { msg.textContent = "Tick the courses first."; msg.className = "status error"; return; }
        go.disabled = true; msg.textContent = "Giving access in Canvas…"; msg.className = "status";
        try {
          const out = await api("/api/canvas/access", { teacher_id: tid, courses: [...picked], role: role.value, until: until.value });
          const bad = out.results.filter((r) => !r.ok);
          const reopened = out.results.filter((r) => r.ok && r.method === "reopened");
          drawAccess().then(() => {
            if (bad.length) view.prepend(status("error", "Canvas didn't allow " + plural(bad.length, "course") + ": " + bad[0].message));
            view.prepend(status("ok", s.teacher.name + " has access to " + plural(out.results.length - bad.length, "course") + "." +
              (reopened.length ? " For " + plural(reopened.length, "ended course") + ", Insights opened it for a moment to add them, then put its dates back." : "")));
          });
        } catch (e) { msg.textContent = e.message; msg.className = "status error"; go.disabled = false; }
      } } });
      const groupsByYear = {};
      s.courses.forEach((c) => { (groupsByYear[c.year || "Undated"] = groupsByYear[c.year || "Undated"] || []).push(c); });
      pickBox.replaceChildren(sheet("Earlier courses for " + s.teacher.name,
        s.teaching.length ? "They teach " + s.teaching.map((c) => c.code || c.name).join(", ") + " now. These are earlier Canvas courses with the same codes." : "They aren't teaching any courses in Canvas yet, so there's nothing to match. Add them to this year's courses first.", [
        s.courses.length ? el("div", {}, Object.entries(groupsByYear).map(([y, cs]) => el("div", { class: "field" }, [el("p", { class: "label-like", text: y }),
          ...cs.map((c) => el("label", { class: "check block" }, [
            el("input", { type: "checkbox", checked: picked.has(c.id), disabled: c.granted, on: { change: (e) => { e.target.checked ? picked.add(c.id) : picked.delete(c.id); } } }),
            " " + c.name + " ", el("span", { class: "muted", text: [c.code, c.term, c.teachers.join(", ")].filter(Boolean).join(" · ") + (c.granted ? " · already has access" : "") })]))]))) : el("p", { class: "muted", text: "No earlier courses with those codes." }),
        s.courses.length ? el("div", { class: "form-grid two" }, [el("div", { class: "field" }, [el("label", { for: "accRole", text: "As" }), role]),
          el("div", { class: "field" }, [el("label", { for: "accUntil", text: "Until" }), until, el("p", { class: "hint", text: "After this date the course is read-only for them; they can still copy from it." })])]) : null,
        s.courses.length ? el("div", { class: "form-foot" }, [go, msg]) : null,
      ]));
    };
    const asks = base.requests.length ? sheet("Asked for (" + base.requests.length + ")", "Teachers asked from Scope & sequence.", el("ul", { class: "plain checkup-list" }, base.requests.map((a) => el("li", {}, [
      el("strong", { text: a.teacher_name }), el("span", { class: "muted", text: " · " + (a.names.length ? a.names.join(", ") : plural(a.courses.length, "course")) + (a.note ? " · “" + a.note + "”" : "") + " " }),
      el("button", { type: "button", class: "control small", text: "Review and give access", on: { click: () => { q.value = a.teacher_name; choose(a.teacher_id, a.courses, a.teacher_name); pickBox.scrollIntoView({ block: "start" }); } } }),
      el("button", { type: "button", class: "control quiet small", text: "Decline", on: { click: async () => { await api("/api/canvas/access/requests/" + a.id + "/decline", {}); drawAccess(); } } }),
    ])))) : null;
    const active = base.grants.filter((g) => g.status === "active");
    const grants = sheet("Access given (" + active.length + " current)", "Each is a section of its own in the earlier course, so it ends on its date without touching anyone else's access.", active.length ? el("ul", { class: "plain checkup-list" }, active.map((g) => el("li", {}, [
      el("strong", { text: g.teacher_name }), " → ", canvasLink(g.course_id, g.course_name || "Course " + g.course_id),
      el("span", { class: "muted", text: " · " + (base.roles[g.role] || g.role).split(" (")[0] + " until " + I.day(g.until) + " · by " + g.granted_by + " " }),
      el("button", { type: "button", class: "control quiet small", text: "Remove now", on: { click: async (e) => {
        if (!confirm("Remove " + g.teacher_name + "'s access to " + g.course_name + "?")) return;
        e.target.disabled = true;
        try { await api("/api/canvas/access/" + g.id + "/remove", {}); drawAccess(); } catch (err) { e.target.disabled = false; view.prepend(status("error", err.message)); }
      } } }),
    ]))) : el("p", { class: "muted", text: "None yet." }));
    view.replaceChildren(
      el("p", { class: "lede", text: "A teacher new to the school, or new to a course, can look at and copy from earlier years' Canvas courses for it, even after those courses have ended. Find the teacher; Insights suggests earlier courses with the same codes as what they teach now." }),
      asks,
      sheet("Give a teacher access", "", [el("div", { class: "field" }, [el("label", { for: "teacherFind", text: "Teacher" }), q, found])]),
      pickBox, grants,
    );
  }

  function route() {
    $("loading").hidden = true; view.hidden = false;
    return location.hash === "#access" ? drawAccess() : drawCheckup();
  }
  window.addEventListener("hashchange", route);
  route();
  if (I.guides) I.guides("canvas", [{ id: "canvas-tools", title: "Tidy Canvas and help teachers", auto: true, steps: [
    { title: "Run the check-up", text: "One look over every course for what usually needs tidying: unpublished courses whose term has started, courses with no teacher, empty courses, and more.", go: "#checkup", goText: "Open the check-up", target: /^Run the check-up/ },
    { title: "Tick, then fix", text: "Each group says why it matters. The safest fixes start ticked; deleting empty courses never does. Make the fixes, and Undo puts everything back.", target: /^(Make \d+ fix|Tick the fixes)/ },
    { title: "Earlier courses for teachers", text: "Find a teacher and Insights suggests last years' Canvas courses for what they teach now. Tick them, choose until when, and give access. Teachers can also ask from Scope & sequence.", go: "#access", goText: "Open Earlier courses", target: "#teacherFind" },
  ] }]);
})();
