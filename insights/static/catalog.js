// Course catalog editor: title, introduction, what's in it, and a public link.
(function () {
  "use strict";

  const I = window.Insights;
  const { el, api, plural } = I;
  const $ = (id) => document.getElementById(id);
  const view = $("view");
  let data = null;

  async function load() {
    try { data = await api("/api/catalog"); $("loading").hidden = true; view.hidden = false; draw(); }
    catch (e) { $("status").textContent = e.message; $("status").className = "status error"; }
  }

  function sheet(title, hint, children) {
    return el("section", { class: "sheet pad" }, [el("h2", { class: "sheet-h", text: title }), hint ? el("p", { class: "muted", text: hint }) : null, ...[].concat(children)]);
  }

  function draw() {
    const cfg = data.config;
    const hiddenS = new Set(cfg.hidden_subjects), hiddenC = new Set(cfg.hidden_courses.map((c) => c.toLowerCase()));
    const title = el("input", { id: "catTitle", type: "text", value: cfg.title, maxlength: "120" });
    const year = el("input", { id: "catYear", type: "text", value: cfg.year, placeholder: "2027-28", class: "short" });
    const intro = el("textarea", { id: "catIntro", rows: "6", maxlength: "6000", placeholder: "A welcome, how course choices work, who to ask… Leave a blank line between paragraphs." }, cfg.intro);
    const msg = el("span", { class: "status", role: "status" });
    const save = async (extra) => {
      msg.textContent = "Saving…"; msg.className = "status";
      try {
        data = await api("/api/catalog", Object.assign({ title: title.value, year: year.value, intro: intro.value,
          hidden_subjects: [...hiddenS], hidden_courses: [...hiddenC] }, extra || {}));
        draw(); const m = view.querySelector(".save-bar .status"); if (m) { m.textContent = "Saved."; m.className = "status ok"; }
      } catch (e) { msg.textContent = e.message; msg.className = "status error"; }
    };
    const missing = data.departments.flatMap((d) => d.courses.filter((c) => !c.description && !hiddenC.has(c.code.toLowerCase()) && !hiddenS.has(d.id)));
    const depts = data.departments.map((d) => el("div", { class: "cat-ed-row" }, [el("input", { type: "checkbox", class: "cat-ed-pick", checked: !hiddenS.has(d.id), "aria-label": "Include " + d.name,
        on: { change: (e) => { e.target.checked ? hiddenS.delete(d.id) : hiddenS.add(d.id); } } }), el("details", { class: "cat-ed-dept", open: data.departments.length < 4 }, [
      el("summary", {}, [d.name, el("span", { class: "muted", text: " · " + plural(d.courses.length, "course") })]),
      el("ul", { class: "plain cat-ed-list" }, d.courses.map((c) => el("li", {}, [
        el("label", { class: "check" }, [el("input", { type: "checkbox", checked: !hiddenC.has(c.code.toLowerCase()),
          on: { change: (e) => { const k = c.code.toLowerCase(); e.target.checked ? hiddenC.delete(k) : hiddenC.add(k); } } }), " " + c.name + " (" + c.code + ")"]),
        c.description ? null : el("span", { class: "kind-tag", text: "No description" })]))),
    ])]));
    const link = data.public_url;
    view.replaceChildren(
      el("p", { class: "lede", text: "The program of studies, made from the 4-year planner's course list and each course's description and units in Scope & sequence. Print it as a PDF, or share a link families can read without signing in." }),
      el("div", { class: "view-head" }, [el("a", { class: "control primary", href: "/catalog/view", target: "_blank", rel: "noopener", text: "Open the catalog" }),
        el("span", { class: "muted", text: data.departments.reduce((n, d) => n + d.courses.length, 0) + " courses in " + plural(data.departments.length, "department") }),
        cfg.updated_at ? el("span", { class: "fine", text: "Last changed by " + cfg.updated_by }) : null]),
      sheet("Cover", null, [
        el("div", { class: "form-grid two" }, [
          el("div", { class: "field" }, [el("label", { for: "catTitle", text: "Title" }), title]),
          el("div", { class: "field" }, [el("label", { for: "catYear", text: "For the school year" }), year]),
        ]),
        el("div", { class: "field" }, [el("label", { for: "catIntro", text: "Introduction" }), intro]),
      ]),
      sheet("What's in it", "Untick a department or course to leave it out. Courses not offered, or taken before students join, are already left out (4-year planner settings).", [
        missing.length ? el("div", { class: "note-bar" }, [plural(missing.length, "course") + " in the catalog " + (missing.length === 1 ? "has" : "have") + " no description yet: ",
          missing.slice(0, 6).map((c) => c.name).join(", ") + (missing.length > 6 ? "…" : "") + ". Teachers write them on their ", el("a", { href: "/curriculum", text: "Scope & sequence" }), " course page."]) : null,
        ...depts]),
      sheet("A link for families", "Anyone with the link can read the catalog (and nothing else) without signing in.", link ? [
        el("p", {}, [el("a", { href: link, target: "_blank", rel: "noopener", text: link })]),
        el("div", { class: "inline-row" }, [
          el("button", { type: "button", class: "control", text: "Copy the link", on: { click: () => I.copyText ? I.copyText(link) : navigator.clipboard.writeText(link) } }),
          el("button", { type: "button", class: "control quiet", text: "Make a new link (the old one stops working)", on: { click: () => save({ link: "new" }) } }),
          el("button", { type: "button", class: "control quiet", text: "Turn the link off", on: { click: () => save({ link: "off" }) } }),
        ])] : [el("button", { type: "button", class: "control", text: "Make a public link", on: { click: () => save({ link: "new" }) } })]),
      el("div", { class: "save-bar" }, [el("button", { type: "button", class: "control primary", text: "Save", on: { click: () => save() } }), msg]),
    );
  }
  load();
})();
