// AI disclosures: the course view's tab (disclosures.py). Which assignments
// ask for the school's AI use disclosure; for each, who filled it in, who
// submitted without one and who hasn't submitted, what each student wrote;
// and a reminder to those missing, as a Canvas message from the teacher
// (shown before it's sent).
(function () {
  "use strict";

  const I = window.Insights;
  const { el, api, plural } = I;
  const tab = document.getElementById("tab-disclosures");
  const panel = document.getElementById("panel-disclosures");
  const cid = document.getElementById("app").dataset.courseId;
  const base = "/api/courses/" + cid + "/ai-disclosures";
  const STATE = { disclosed: "Filled in", missing: "Submitted without one", not_submitted: "Not submitted yet" };
  let loaded = false;

  const when = (iso) => iso ? new Date(iso).toLocaleDateString(undefined, { month: "short", day: "numeric" }) : "";

  function picker(d) {
    // Which assignments ask for one: tick to ask, untick to stop.
    const rows = d.assignments.map((a) => {
      const box = el("input", { type: "checkbox", checked: a.required, "aria-label": "Ask for a disclosure on " + a.name });
      box.addEventListener("change", () => I.instant({
        send: () => api(base + "/require", { assignment_ids: [a.id], required: box.checked, names: { [a.id]: a.name } }),
        revert: () => { box.checked = !box.checked; },
        after: () => { I.toast((box.checked ? "Asking for a disclosure on " : "No longer asking on ") + a.name + "."); load(); },
      }));
      return el("li", {}, el("label", { class: "check" }, [box, el("span", { text: a.name }),
        a.due_at ? el("span", { class: "muted small", text: " due " + when(a.due_at) }) : null]));
    });
    const n = d.assignments.filter((a) => a.required).length;
    return el("details", { class: "aidt-pick", open: !n }, [
      el("summary", { text: n ? "Assignments that ask for one (" + n + ")" : "Choose assignments that ask for one" }),
      el("p", { class: "hint", text: "You can also switch it on at the bottom of an assignment's Edit page in Canvas. Students then see the school's form at the bottom of the assignment." }),
      rows.length ? el("ul", { class: "plain aidt-list" }, rows) : el("p", { class: "muted", text: "No published assignments yet." })]);
  }

  function disclosureText(r) {
    const x = r.disclosure;
    if (!x) return el("span", { class: "muted", text: r.state === "missing" ? "–" : "" });
    if (x.no_ai) return el("span", { text: "No AI used" });
    return el("details", { class: "aidt-tools" }, [el("summary", { text: x.tools.map((t) => t.tool).join(", ") }),
      el("ul", { class: "plain" }, x.tools.map((t) => el("li", {}, [el("strong", { text: t.tool + ": " }), t.use,
        t.link ? el("span", {}, [" · ", el("a", { href: t.link, target: "_blank", rel: "noopener noreferrer", text: "link" })]) : null])))]);
  }

  function card(a, d) {
    const c = a.counts;
    const chosen = new Set(a.rows.filter((r) => r.state === "missing").map((r) => r.id));
    const remindBtn = el("button", { type: "button", class: "control", text: "" });
    const preview = el("div", { class: "aidt-preview", hidden: true });
    const sync = () => { remindBtn.textContent = chosen.size ? "Remind " + plural(chosen.size, "student") : "Remind"; remindBtn.disabled = !chosen.size; };
    sync();
    remindBtn.addEventListener("click", async () => {
      remindBtn.disabled = true;
      try {
        const p = await api(base + "/remind", { assignment_id: a.id, student_ids: [...chosen] });
        const send = el("button", { type: "button", class: "control primary", text: "Send to " + plural(p.count, "student") });
        send.addEventListener("click", async () => {
          send.disabled = true;
          try {
            const out = await api(base + "/remind", { assignment_id: a.id, student_ids: [...chosen], confirm: true });
            I.toast("Sent to " + plural(out.sent, "student") + ".");
            load();
          } catch (e) { send.disabled = false; preview.append(el("p", { class: "status error", text: e.message })); }
        });
        preview.replaceChildren(el("p", { class: "small muted", text: "A Canvas message from you to each student (one each, so replies are private):" }),
          el("div", { class: "aidt-msg" }, [el("strong", { text: p.subject }), el("p", { text: p.body })]),
          el("div", { class: "aidt-actions" }, [send, el("button", { type: "button", class: "control quiet", text: "Cancel", on: { click: () => { preview.hidden = true; sync(); } } })]));
        preview.hidden = false;
      } catch (e) { I.toast(e.message, { kind: "error" }); }
      sync();
    });
    const auto = el("input", { type: "checkbox", checked: a.auto_remind });
    auto.addEventListener("change", () => I.instant({
      send: () => api(base + "/require", { assignment_ids: [a.id], required: true, auto_remind: auto.checked }),
      revert: () => { auto.checked = !auto.checked; } }));
    const rows = a.rows.map((r) => {
      const box = r.state === "disclosed" ? null : el("input", { type: "checkbox", checked: chosen.has(r.id), "aria-label": "Remind " + r.name,
        on: { change: (e) => { if (e.target.checked) chosen.add(r.id); else chosen.delete(r.id); sync(); } } });
      return el("tr", { class: "aidt-" + r.state }, [
        el("td", {}, box), el("th", { scope: "row", text: r.name }),
        el("td", {}, el("span", { class: "aidt-state aidt-state-" + r.state, text: STATE[r.state] })),
        el("td", {}, disclosureText(r)),
        el("td", { class: "small muted", text: r.disclosure ? when(r.disclosure.at) + (r.disclosure.versions > 1 ? " (changed)" : "") : r.reminded_at ? "Reminded " + when(r.reminded_at) : "" }),
      ]);
    });
    return el("section", { class: "sheet pad aidt-card" }, [
      el("div", { class: "sheet-h-row" }, [el("h3", { class: "sheet-h" }, el("a", { href: a.link, target: "_top", text: a.name })),
        el("span", { class: "aidt-counts" }, [
          el("span", { class: "aidt-c ok", text: c.disclosed + " filled in" }), c.disclosed ? el("span", { class: "aidt-c", text: c.used_ai + " used AI" }) : null,
          c.missing ? el("span", { class: "aidt-c due", text: c.missing + " submitted without" }) : null,
          c.not_submitted ? el("span", { class: "aidt-c", text: c.not_submitted + " not submitted" }) : null])]),
      el("div", { class: "table-wrap" }, el("table", { class: "sums aidt-table" }, [
        el("thead", {}, el("tr", {}, [el("th", { scope: "col", class: "pick-col", "data-nosort": "", "data-named": "1" }, el("span", { class: "visually-hidden", text: "Choose" })), el("th", { scope: "col", text: "Student" }),
          el("th", { scope: "col", text: "Disclosure" }), el("th", { scope: "col", text: "What they wrote" }), el("th", { scope: "col", text: "When" })])),
        el("tbody", {}, rows)])),
      el("div", { class: "aidt-actions" }, [remindBtn,
        el("label", { class: "check small" }, [auto, " Remind automatically the morning after someone submits without one" + (d.auto_reminders ? "" : " (switched off for the school)")])]),
      preview]);
  }

  async function load() {
    try {
      const d = await api(base);
      loaded = true;
      panel.replaceChildren(
        el("div", { class: "aidt-head" }, [el("h2", { text: "AI use disclosures" }),
          el("p", { class: "muted", text: "Students fill in the school's form at the bottom of the assignment in Canvas, and a copy goes into SpeedGrader as their comment. Choose who to remind; anyone who submits without one is ticked already." })]),
        picker(d),
        ...(d.required.length ? d.required.map((a) => card(a, d)) : [el("p", { class: "muted", text: "No assignments ask for one yet." })]));
    } catch (e) {
      panel.replaceChildren(el("p", { class: "status error", text: e.message }));
    }
  }

  tab.addEventListener("click", () => { if (!loaded) load(); });
  if (location.hash === "#disclosures") setTimeout(() => tab.click(), 0);
})();
