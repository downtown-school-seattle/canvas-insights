// Guides: step-by-step help for Insights' more involved pages.
//
// A page registers its guides with Insights.guides(page, [...]). Each guide
// is a list of steps; a step can open a view (go: "#build"), point at
// something on the page (target: a selector, some words on a button or
// link, or a regular expression), and move on by itself once it's done
// (done: () => true). A Guide button in the page's header starts one; a
// guide marked `auto` starts by itself the first time someone opens the
// page, unless they've turned guides off (here, or on Home). Where someone
// is in a guide is kept for the tab, so moving between views keeps it.
(function () {
  "use strict";

  const I = window.Insights;
  if (!I) return;
  const { el, api } = I;
  const KEY = "insights:" + (I.user || "") + ":guide";
  let prefs = null;          // {on, done: {id: when}}
  let current = null;        // {guide, step}
  let panel = null;
  let ticker = null;
  let lit = null;

  function save() {
    try {
      if (current) sessionStorage.setItem(KEY, JSON.stringify({ id: current.guide.id, step: current.step }));
      else sessionStorage.removeItem(KEY);
    } catch (e) { /* storage blocked */ }
  }
  function saved() {
    try { return JSON.parse(sessionStorage.getItem(KEY) || "null"); } catch (e) { return null; }
  }
  async function loadPrefs() {
    if (prefs) return prefs;
    try { prefs = await api("/api/guides"); } catch (e) { prefs = { on: false, done: {} }; }
    return prefs;
  }
  async function setPrefs(body) {
    try { prefs = await api("/api/guides", body); } catch (e) { /* the guide still works for now */ }
  }

  // --- Finding what a step points at ---------------------------------------

  function visible(node) {
    if (!node || !node.isConnected) return false;
    const r = node.getBoundingClientRect();
    return r.width > 0 && r.height > 0 && getComputedStyle(node).visibility !== "hidden";
  }
  function find(target) {
    if (!target) return null;
    if (typeof target === "function") { try { return target(); } catch (e) { return null; } }
    if (typeof target === "string" && /^[#.\[]/.test(target)) {
      try { return [...document.querySelectorAll(target)].find(visible) || null; } catch (e) { return null; }
    }
    const match = target instanceof RegExp ? (t) => target.test(t) : (t) => t.indexOf(target) === 0;
    const pool = document.querySelectorAll("#view button, #view a, #view summary, #view label, #view h2, #view h3, main button, main a, main summary, main h2, main h3, nav a");
    for (const node of pool) if (visible(node) && match((node.textContent || "").trim())) return node;
    return null;
  }
  function light(node) {
    if (lit === node) return;
    if (lit) lit.classList.remove("guide-target");
    lit = node;
    if (node) {
      node.classList.add("guide-target");
      const r = node.getBoundingClientRect();
      const hidden = r.top < 70 || r.bottom > window.innerHeight - (panel ? panel.offsetHeight + 20 : 200);
      if (hidden) node.scrollIntoView({ block: "center", behavior: "smooth" });
    }
  }

  // --- The panel --------------------------------------------------------------

  function stop(finished) {
    const g = current && current.guide;
    current = null;
    save();
    clearInterval(ticker);
    light(null);
    if (panel) { panel.remove(); panel = null; }
    if (g && finished) {
      setPrefs({ done: g.id });
      I.toast && I.toast("Guide finished. Start it again any time from Guide at the top of the page.");
    } else if (g && finished === false) {
      setPrefs({ done: g.id });  // stopped on purpose: don't start it again by itself
    }
  }

  function draw() {
    if (!current) return;
    const { guide, step } = current;
    const s = guide.steps[step];
    const last = step === guide.steps.length - 1;
    const there = !s.go || location.hash === s.go || location.hash.indexOf(s.go + "/") === 0 || (s.here && s.here());
    if (!panel) {
      panel = el("aside", { class: "guide-panel", role: "dialog", "aria-label": "Guide: " + guide.title, "aria-live": "polite" });
      document.body.append(panel);
    }
    const back = el("button", { type: "button", class: "control quiet", text: "Back", disabled: step === 0, on: { click: () => go(step - 1) } });
    const next = el("button", { type: "button", class: "control primary", text: last ? "Finish" : "Next", on: { click: () => (last ? stop(true) : go(step + 1)) } });
    panel.classList.toggle("small", !!current.small);
    panel.replaceChildren(
      el("div", { class: "guide-top" }, [
        el("span", { class: "guide-kicker", text: "Guide · " + guide.title }),
        el("span", {}, [
          el("button", { type: "button", class: "guide-close", "aria-label": current.small ? "Show the guide" : "Make the guide smaller", "aria-expanded": current.small ? "false" : "true",
            text: current.small ? "▴" : "▾", on: { click: () => { current.small = !current.small; draw(); } } }),
          el("button", { type: "button", class: "guide-close", "aria-label": "Stop the guide", text: "×", on: { click: () => stop(false) } })]),
      ]),
      el("div", { class: "guide-dots", "aria-hidden": "true" }, guide.steps.map((_, i) => el("span", { class: i === step ? "on" : i < step ? "past" : "" }))),
      el("p", { class: "guide-step", text: "Step " + (step + 1) + " of " + guide.steps.length }),
      el("h2", { class: "guide-title", text: s.title }),
      el("p", { class: "guide-text", text: s.text }),
      s.go && !there ? el("p", {}, el("a", { class: "control", href: s.go, text: s.goText || "Take me there" })) : null,
      s.done ? el("p", { class: "guide-hint", text: "This moves on by itself once it's done." }) : null,
      el("div", { class: "guide-foot" }, [back, next]),
      el("p", { class: "guide-off" }, el("button", { type: "button", class: "control quiet small", text: "Turn guides off", on: { click: async () => {
        stop(false); await setPrefs({ on: false });
        I.toast && I.toast("Guides are off. Turn them back on from Guide at the top of any page, or on Home.");
        drawButtons();
      } } })),
    );
    light(find(s.target));
  }

  function go(step) {
    if (!current) return;
    const g = current.guide;
    current.step = Math.max(0, Math.min(g.steps.length - 1, step));
    save();
    const s = g.steps[current.step];
    light(null);
    draw();
  }

  function start(guide, step) {
    stop(null);
    current = { guide, step: 0 };
    go(step || 0);
    clearInterval(ticker);
    // Pages redraw as people work, so keep pointing at the step's target,
    // and move on when the step says it's done.
    ticker = setInterval(() => {
      if (!current) return;
      const s = current.guide.steps[current.step];
      if (!lit || !lit.isConnected) { lit = null; light(find(s.target)); }
      if (buttonBox && !buttonBox.isConnected) { buttonBox = null; drawButtons(); }
      if (s.done) {
        let ok = false;
        try { ok = !!s.done(); } catch (e) { ok = false; }
        if (ok && current.step < current.guide.steps.length - 1) go(current.step + 1);
      }
    }, 700);
  }

  // --- The Guide button --------------------------------------------------------

  let registered = [];
  let buttonBox = null;
  function drawButtons() {
    if (!registered.length) return;
    const head = document.querySelector("header.top");
    if (!head) return;
    let actions = head.querySelector(".top-actions");
    if (!actions) { actions = el("div", { class: "top-actions" }); head.append(actions); }
    if (!buttonBox) { buttonBox = el("details", { class: "guide-menu" }); actions.prepend(buttonBox); }
    const on = !prefs || prefs.on;
    buttonBox.replaceChildren(
      el("summary", { class: "control quiet", text: "Guide" }),
      el("div", { class: "guide-menu-list" }, [
        ...registered.map((g) => el("button", { type: "button", text: g.title + ((prefs && prefs.done[g.id]) ? "" : " ·  new"), on: { click: () => { buttonBox.open = false; start(g); } } })),
        el("label", { class: "check guide-switch" }, [
          el("input", { type: "checkbox", checked: on, on: { change: async (e) => { await setPrefs({ on: e.target.checked }); drawButtons(); } } }),
          " Start guides by themselves on new pages"]),
      ]),
    );
  }

  async function register(page, guides) {
    registered = guides.map((g) => Object.assign({ page }, g));
    await loadPrefs();
    drawButtons();
    const was = saved();
    const resume = was && registered.find((g) => g.id === was.id);
    if (resume) return start(resume, was.step);
    if (!prefs.on) return;
    const first = registered.find((g) => g.auto && !prefs.done[g.id] && (!g.when || g.when()));
    if (first) start(first);
  }

  I.guides = register;
  I.startGuide = (id) => { const g = registered.find((x) => x.id === id); if (g) start(g); };
  window.addEventListener("hashchange", () => { if (current) draw(); });
})();
