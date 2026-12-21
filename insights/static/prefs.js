// Your settings: appearance, the summary email and guides, in one place.
(function () {
  "use strict";

  const I = window.Insights;
  const { el, api } = I;
  const $ = (id) => document.getElementById(id);
  const view = $("view");
  const root = document.documentElement;

  function sheet(title, hint, children) {
    return el("section", { class: "sheet pad" }, [el("h2", { class: "sheet-h", text: title }), hint ? el("p", { class: "muted", text: hint }) : null, ...[].concat(children)]);
  }

  function choice(name, label, options, current, onPick) {
    return el("fieldset", { class: "field pref-set" }, [el("legend", { text: label }),
      el("div", { class: "pref-options" }, options.map(([v, t, hint, swatch]) => el("label", { class: "pref-option" + (v === current ? " is-on" : "") }, [
        el("input", { type: "radio", name, value: v, checked: v === current, on: { change: () => onPick(v) } }),
        swatch ? el("span", { class: "pref-swatch pref-" + swatch, "aria-hidden": "true" }, [el("span"), el("span"), el("span")]) : null,
        el("span", { class: "pref-text" }, [el("strong", { text: t }), hint ? el("span", { class: "block fine", text: hint }) : null]),
      ])))]);
  }

  async function save(change, msg) {
    msg.textContent = "Saving…"; msg.className = "status";
    try {
      const out = await api("/api/prefs", change);
      root.dataset.theme = out.theme; root.dataset.text = out.text; root.dataset.density = out.density;
      msg.textContent = "Saved."; msg.className = "status ok";
      return out;
    } catch (e) { msg.textContent = e.message; msg.className = "status error"; return null; }
  }

  function draw(p) {
    const msg = el("span", { class: "status", role: "status" });
    const redraw = (out) => { if (out) draw(out); };
    const look = sheet("How Insights looks", "Inside Canvas, light matches the page around it.", [
      choice("theme", "Colours", [["light", "Light", "Like Canvas", "light"], ["dark", "Dark", "Easier on the eyes at night", "dark"],
        ["system", "Same as my device", "Light or dark, following your computer or phone", "system"]], p.theme, (v) => save({ theme: v }, msg).then(redraw)),
      choice("text", "Text size", [["normal", "Normal"], ["large", "Large", "About an eighth bigger"], ["larger", "Larger", "A quarter bigger"]],
        p.text, (v) => save({ text: v }, msg).then(redraw)),
      choice("density", "Lists and tables", [["comfortable", "Comfortable", "More room around each row"], ["compact", "Compact", "More rows on the screen at once"]],
        p.density, (v) => save({ density: v }, msg).then(redraw)),
      choice("look", "Pages", [["school", "The school's choice"], ["new", "The new look", "Details open beside the list; pages keep themselves current"], ["classic", "The classic look", "How Insights looked before"]],
        p.look, (v) => save({ look: v }, msg).then(redraw)),
      msg,
    ]);
    const pagesHere = [...document.querySelectorAll(".app-nav a[href]")].filter((a) => !a.hidden && !a.classList.contains("nav-me") && a.getAttribute("href").startsWith("/"))
      .map((a) => [a.getAttribute("href"), a.textContent.trim()]).filter(([h, t], i, all) => t && all.findIndex((x) => x[0] === h) === i);
    const sMsg = el("span", { class: "status", role: "status" });
    const start = el("select", { id: "prStart", on: { change: () => save({ start: start.value }, sMsg) } },
      pagesHere.map(([h, t]) => el("option", { value: h, text: t, selected: h === p.start })));
    const parts = [look, sheet("Where Insights opens", "When you open Insights from Canvas (unless you were somewhere else in the last half hour, which it takes you back to).",
      [el("div", { class: "field" }, [el("label", { for: "prStart", text: "Start on" }), start, sMsg])])];
    if (!p.student) {
      const dMsg = el("span", { class: "status", role: "status" });
      const digest = el("select", { id: "prDigest", on: { change: async () => {
        dMsg.textContent = "Saving…";
        try { await api("/api/home/summary", { digest: digest.value }); dMsg.textContent = "Saved."; dMsg.className = "status ok"; }
        catch (e) { dMsg.textContent = e.message; dMsg.className = "status error"; }
      } } }, [["daily", "When something's new or due soon, and Mondays"], ["weekly", "Mondays only"], ["off", "Never"]]
        .map(([v, t]) => el("option", { value: v, text: t, selected: v === p.digest })));
      parts.push(sheet("Email", null, [el("div", { class: "field" }, [el("label", { for: "prDigest", text: "Summary email of what's waiting for you" }), digest, dMsg])]));
    }
    const gMsg = el("span", { class: "status", role: "status" });
    const gBox = el("input", { type: "checkbox", id: "prGuides", checked: !p.guides_off, on: { change: async () => {
      try { await api("/api/guides", { on: gBox.checked }); gMsg.textContent = "Saved."; gMsg.className = "status ok"; }
      catch (e) { gMsg.textContent = e.message; gMsg.className = "status error"; }
    } } });
    parts.push(sheet("Guides", null, [
      el("p", {}, el("label", { class: "check" }, [gBox, " Start step-by-step guides the first time I open an involved page"])),
      el("button", { type: "button", class: "control quiet", text: "Show every guide again", on: { click: async () => {
        try { await api("/api/guides", { again: true }); gMsg.textContent = "Every guide will start again."; gMsg.className = "status ok"; } catch (e) { gMsg.textContent = e.message; }
      } } }), gMsg]));
    view.replaceChildren(...parts);
  }

  api("/api/prefs").then((p) => { $("loading").hidden = true; view.hidden = false; draw(p); })
    .catch((e) => { $("status").textContent = e.message; $("status").className = "status error"; });
})();
