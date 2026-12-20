// AI use disclosure, inside Canvas's assignment page (disclosures.py).
//
// Students: the school's form ("No AI tools", or a row per tool: the tool,
// what they used it for, a link), signed by typing their name. Teachers, on
// the edit page or the assignment page: the switch that asks for it, and how
// many have filled it in. The frame sizes itself to what it shows, and to
// nothing on an assignment that doesn't ask for one.
(function () {
  "use strict";

  const I = window.Insights;
  const { el, api } = I;
  const root = document.getElementById("aid");
  const cid = root.dataset.cid, aid = root.dataset.aid;
  const path = "/api/ai-disclosure/" + cid + "/" + aid;

  // Canvas listens for this to size the frame around its content.
  let lastH = -1;
  function resize() {
    const h = root.childElementCount ? Math.ceil(root.getBoundingClientRect().height) + 24 : 0;
    if (h === lastH || window.parent === window) return;
    lastH = h;
    window.parent.postMessage(JSON.stringify({ subject: "lti.frameResize", height: h }), "*");
  }
  if (window.ResizeObserver) new ResizeObserver(resize).observe(root);

  if (root.dataset.off || (root.dataset.unsaved && !(root.dataset.role === "teacher" && root.dataset.edit))) { root.replaceChildren(); resize(); return; }
  if (root.dataset.unsaved) { resize(); return; }

  const msg = el("p", { class: "status", role: "status" });

  // --- Teachers --------------------------------------------------------------------------
  function teacher(d) {
    const on = el("input", { type: "checkbox", id: "aidOn", checked: d.required });
    const auto = el("input", { type: "checkbox", id: "aidAuto", checked: d.auto_remind !== false, disabled: !d.required });
    const save = (body) => api(path + "/require", body).then((out) => {
      on.checked = out.required; auto.checked = out.auto_remind; auto.disabled = !out.required;
      msg.textContent = out.required ? "Saved: students are asked for a disclosure." : "Saved: not asked on this assignment.";
      msg.className = "status ok";
    }).catch((e) => { msg.textContent = e.message; msg.className = "status error"; });
    on.addEventListener("change", () => save({ required: on.checked }));
    auto.addEventListener("change", () => save({ required: on.checked, auto_remind: auto.checked }));
    const s = d.summary;
    root.replaceChildren(el("section", { class: "aid-card aid-teacher" }, [
      el("label", { class: "check aid-switch", for: "aidOn" }, [on, el("span", {}, [el("strong", { text: "Ask students for an AI use disclosure" }),
        el("span", { class: "hint", text: " They fill in the school's form at the bottom of this assignment; a copy goes into SpeedGrader as a comment from them." })])]),
      el("label", { class: "check aid-switch", for: "aidAuto" }, [auto, el("span", {}, [el("strong", { text: "Remind them automatically" }),
        el("span", { class: "hint", text: " Anyone who submits without one gets an email the next morning, once (if the school allows messages to students)." })])]),
      s ? el("p", { class: "aid-sum", text: I.plural(s.disclosed, "student") + " filled it in so far" + (s.disclosed ? ", " + s.used_ai + " used AI" : "") + ". Who hasn't: Insights in this course → AI disclosures." }) : null,
      msg]));
    resize();
  }

  // --- Students --------------------------------------------------------------------------
  function student(d) {
    if (!d.required && !d.mine) { root.replaceChildren(); resize(); return; }
    const f = d.form, mine = d.mine;
    const done = !!mine;
    root.replaceChildren(el("section", { class: "aid-card" + (d.submitted && !done ? " is-due" : "") }, [
      el("h2", { class: "aid-h", text: f.title }),
      d.submitted && !done ? el("p", { class: "aid-due", text: "You've submitted this. Fill in your disclosure now, so your teacher has it with your work." }) : null,
      done ? summary(d) : form(d)]));
    resize();
  }

  function summary(d) {
    const m = d.mine, f = d.form;
    return el("div", { class: "aid-done" }, [
      el("p", { class: "aid-ok", text: "Filled in " + m.signed_on + (m.versions > 1 ? " (changed " + (m.versions - 1) + (m.versions > 2 ? " times)" : " time)") : "") + "." }),
      m.no_ai ? el("p", { text: f.none_label }) : el("div", {}, [el("p", { text: f.used_label }),
        el("ul", { class: "plain aid-tools" }, m.tools.map((t) => el("li", {}, [el("strong", { text: t.tool }), " — " + t.use,
          t.link ? el("span", {}, [" · ", el("a", { href: t.link, target: "_blank", rel: "noopener noreferrer", text: "link" })]) : null])))]),
      el("p", { class: "fine", text: "Signed: " + m.signature + "." + (m.comment_at ? " A copy is in your submission's comments." : m.comment_error ? " " + m.comment_error + "; your teacher still sees it in Insights." : "") }),
      d.locked ? el("p", { class: "fine", text: "Your teacher has graded this, so it can't change now." })
        : el("button", { type: "button", class: "control", text: "Change it", on: { click: () => { root.querySelector(".aid-done").replaceWith(form(d)); resize(); } } }),
    ]);
  }

  function form(d) {
    const f = d.form, m = d.mine || {};
    let choice = m.no_ai === true ? "none" : m.tools && m.tools.length ? "used" : "";
    const rows = el("div", { class: "aid-rows" });
    const addRow = (t) => {
      t = t || {};
      const n = rows.childElementCount + 1;
      const row = el("fieldset", { class: "aid-row" }, [
        el("legend", { class: "visually-hidden", text: "AI tool " + n }),
        el("label", {}, [el("span", { text: f.tool_label }), el("input", { type: "text", name: "tool", maxlength: "80", placeholder: f.tool_example, value: t.tool || "" })]),
        el("label", { class: "aid-use" }, [el("span", { text: f.use_label }), el("textarea", { name: "use", rows: "2", maxlength: "1000", placeholder: f.use_example }, t.use || "")]),
        el("label", {}, [el("span", { text: f.link_label }), el("input", { type: "url", name: "link", maxlength: "500", placeholder: f.link_example, value: t.link || "" })]),
        el("button", { type: "button", class: "icon-btn aid-x", "aria-label": "Remove AI tool " + n, text: "×", on: { click: () => { row.remove(); if (!rows.childElementCount) addRow(); resize(); } } }),
      ]);
      rows.append(row);
      resize();
      return row;
    };
    (m.tools && m.tools.length ? m.tools : [null]).forEach(addRow);
    const used = el("div", { class: "aid-used", hidden: choice !== "used" }, [rows,
      el("button", { type: "button", class: "control quiet small", text: "Add another tool", on: { click: () => addRow().querySelector("input").focus() } })]);
    const pick = (v) => { choice = v; used.hidden = v !== "used"; resize(); };
    const radio = (v, label) => el("label", { class: "check aid-choice" }, [
      el("input", { type: "radio", name: "aidChoice", value: v, checked: choice === v, on: { change: () => pick(v) } }), el("span", { text: label })]);
    const sig = el("input", { type: "text", id: "aidSig", maxlength: "120", autocomplete: "name", value: m.signature || "" });
    const status = el("p", { class: "status", role: "status" });
    const submit = el("button", { type: "submit", class: "control primary", text: d.mine ? "Save changes" : "Submit disclosure" });
    const formEl = el("form", { class: "aid-form", novalidate: "" }, [
      f.intro ? el("p", { class: "aid-intro", text: f.intro }) : null,
      el("fieldset", { class: "aid-pick" }, [el("legend", { class: "visually-hidden", text: "Did you use AI tools?" }), radio("none", f.none_label), radio("used", f.used_label)]),
      used,
      el("p", { class: "aid-cover", text: f.coverage }),
      el("div", { class: "aid-sign" }, [el("label", { for: "aidSig", text: "Your name (signature)" }), sig,
        el("p", { class: "hint", text: f.signature_note + (f.group_note ? " " + f.group_note : "") })]),
      el("div", { class: "aid-actions" }, [submit, d.mine ? el("button", { type: "button", class: "control quiet", text: "Cancel", on: { click: () => { student(d); } } }) : null, status]),
    ]);
    formEl.addEventListener("submit", async (e) => {
      e.preventDefault();
      if (!choice) { status.textContent = "Choose whether you used AI tools."; status.className = "status error"; return; }
      const tools = choice === "used" ? [...rows.children].map((r) => ({ tool: r.querySelector("[name=tool]").value, use: r.querySelector("[name=use]").value, link: r.querySelector("[name=link]").value })) : [];
      submit.disabled = true; status.textContent = "Saving…"; status.className = "status";
      try { student(await api(path, { no_ai: choice === "none", tools, signature: sig.value })); }
      catch (err) { status.textContent = err.message; status.className = "status error"; submit.disabled = false; resize(); }
    });
    return formEl;
  }

  api(path).then((d) => (d.role === "teacher" ? teacher(d) : student(d)))
    .catch((e) => { root.replaceChildren(el("p", { class: "status error", text: e.message })); resize(); });
})();
