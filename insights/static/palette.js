// Quick jump: Ctrl+K (⌘K on a Mac) opens a box to go to any page, student or
// action you can use, your pinned pages, or a page you opened lately.
(function () {
  "use strict";

  const I = window.Insights;
  if (!I || !document.querySelector(".app-nav")) return;
  const { el } = I;
  const user = (document.querySelector('meta[name="insights-user"]') || {}).content || "";
  const RECENT = "insights-recent:" + user;
  const MAC = /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent);
  // Things to do, each shown only to people who can open the page it's on.
  const ACTIONS = [
    ["Start an arrival, exit or new staff checklist", "/transitions#new"],
    ["Start a work recovery plan", "/recovery#new"],
    ["Plan an absence or book a test", "/requests#new"],
    ["Compare Canvas with Blackbaud", "/blackbaud#rosters"],
    ["Run the Canvas check-up", "/canvas#checkup"],
    ["Give a teacher an earlier course", "/canvas#access"],
    ["See who reached an attendance line", "/attendance"],
    ["Try a due date", "/calendar"],
    ["Write the course setup checklist", "/course-setup#list"],
    ["Open the course catalog", "/catalog/view"],
    ["Change how Insights looks", "/me"],
  ];
  const PRINT = { group: "This page", text: "Print this page (or save it as a PDF)", run: () => { close(); setTimeout(() => window.print(), 50); } };

  function readRecent() { try { return JSON.parse(localStorage.getItem(RECENT) || "[]"); } catch (e) { return []; } }
  function title() { return (document.title || "").split(" · ")[0].trim(); }
  // This page joins the recent list.
  try {
    const here = location.pathname + location.hash;
    if (!/^\/(demo|lti|oauth)/.test(location.pathname)) {
      const list = readRecent().filter((r) => r.href !== here);
      list.unshift({ href: here, text: title() || here });
      localStorage.setItem(RECENT, JSON.stringify(list.slice(0, 8)));
    }
  } catch (e) { /* storage blocked: no recents */ }

  function pages() {
    const seen = new Set();
    return [...document.querySelectorAll(".app-nav a[href]")].filter((a) => !a.hidden && !a.classList.contains("nav-me")).map((a) => ({ text: a.textContent.trim() || a.title, href: a.getAttribute("href") }))
      .filter((p) => p.text && p.href.startsWith("/") && !seen.has(p.href) && seen.add(p.href));
  }

  let box = null, input, list, items = [], active = 0, students = null, prefs = null;
  const allowed = (href) => href === "/me" || pages().some((p) => href.split("#")[0].startsWith(p.href.split("#")[0]) && p.href !== "/");

  function open() {
    if (box) { box.hidden = false; input.value = ""; draw(); input.focus(); return; }
    input = el("input", { type: "search", class: "pal-input", placeholder: "Go to a page, student or action…", "aria-label": "Jump to", autocomplete: "off",
      "aria-controls": "palList", "aria-expanded": "true", role: "combobox" });
    list = el("ul", { id: "palList", class: "pal-list", role: "listbox" });
    box = el("div", { class: "pal-backdrop", on: { mousedown: (e) => { if (e.target === box) close(); } } },
      el("div", { class: "pal", role: "dialog", "aria-modal": "true", "aria-label": "Jump to" }, [input, list,
        el("p", { class: "pal-foot fine" }, ["↑↓ to choose · Enter to go · Esc to close · ", el("kbd", { text: MAC ? "⌘K" : "Ctrl+K" }), " any time"])]));
    document.body.append(box);
    input.addEventListener("input", () => { active = 0; draw(); });
    input.addEventListener("keydown", (e) => {
      if (e.key === "ArrowDown") { e.preventDefault(); active = Math.min(active + 1, items.length - 1); paint(); }
      else if (e.key === "ArrowUp") { e.preventDefault(); active = Math.max(active - 1, 0); paint(); }
      else if (e.key === "Enter") { e.preventDefault(); if (items[active]) choose(items[active]); }
      else if (e.key === "Escape") { e.preventDefault(); close(); }
    });
    const jb = document.getElementById("navJump");
    if (jb && jb.dataset.students) I.cached("/api/students", 120000).then((d) => { students = d.students || []; draw(); }).catch(() => { students = []; });
    I.api("/api/prefs").then((p) => { prefs = p; draw(); }).catch(() => {});
    draw(); input.focus();
  }
  function close() { if (box) box.hidden = true; }

  async function choose(it) {
    if (it.run) { await it.run(); return; }
    close(); location.href = it.href;
  }

  function pinToggle() {
    const here = location.pathname + location.hash;
    const pins = (prefs && prefs.pins) || [];
    const on = pins.some((p) => p.href === here);
    return { group: "This page", text: on ? "Unpin this page" : "Pin this page to Home", hint: title(), run: async () => {
      const next = on ? pins.filter((p) => p.href !== here) : pins.concat([{ href: here, text: title() }]);
      try { prefs = await I.api("/api/prefs", { pins: next }); I.toast && I.toast(on ? "Unpinned." : "Pinned to Home."); } catch (e) { I.toast && I.toast(e.message); }
      close();
    } };
  }

  function draw() {
    const q = input.value.trim().toLowerCase();
    const match = (t) => !q || t.toLowerCase().includes(q) || q.split(/\s+/).every((w) => t.toLowerCase().includes(w));
    const out = [];
    if (!q && prefs) out.push(pinToggle());
    if (!q || match("print pdf")) out.push(PRINT);
    ((prefs && prefs.pins) || []).filter((p) => match(p.text)).forEach((p) => out.push({ group: "Pinned", text: p.text, href: p.href }));
    pages().filter((p) => match(p.text)).forEach((p) => out.push({ group: "Pages", text: p.text, href: p.href }));
    if (q.length >= 2 && students) students.filter((s) => match(s.name || "") || (s.email || "").toLowerCase().includes(q)).slice(0, 6)
      .forEach((s) => out.push({ group: "Students", text: s.name, hint: s.class_of ? "Class of " + s.class_of : "", href: "/students#" + s.id }));
    ACTIONS.filter(([t, h]) => match(t) && allowed(h)).forEach(([t, h]) => out.push({ group: "Do", text: t, href: h }));
    if (!q) readRecent().slice(1, 6).forEach((r) => out.push({ group: "Lately", text: r.text, href: r.href }));
    items = out.slice(0, 30);
    paint();
  }

  function paint() {
    let last = "";
    const nodes = [];
    items.forEach((it, i) => {
      if (it.group !== last) { nodes.push(el("li", { class: "pal-group", role: "presentation", text: it.group })); last = it.group; }
      nodes.push(el("li", { role: "option", id: "pal" + i, class: "pal-item" + (i === active ? " active" : ""), "aria-selected": String(i === active),
        on: { mousedown: (e) => { e.preventDefault(); choose(it); }, mousemove: () => { if (active !== i) { active = i; paint(); } } } },
        [el("span", { text: it.text }), it.hint ? el("span", { class: "muted", text: it.hint }) : null]));
    });
    if (!items.length) nodes.push(el("li", { class: "pal-empty muted", text: "Nothing by that name." }));
    list.replaceChildren(...nodes);
    if (items[active]) { input.setAttribute("aria-activedescendant", "pal" + active); const a = document.getElementById("pal" + active); if (a) a.scrollIntoView({ block: "nearest" }); }
  }

  document.addEventListener("keydown", (e) => {
    if ((e.metaKey || e.ctrlKey) && (e.key === "k" || e.key === "K")) { e.preventDefault(); box && !box.hidden ? close() : open(); }
  });
  const btn = document.getElementById("navJump");
  if (btn) {
    btn.title = "Go to a student, page or action (" + (MAC ? "⌘K" : "Ctrl+K") + ")";
    const k = btn.querySelector(".nav-kbd"); if (k) k.textContent = MAC ? "⌘K" : "Ctrl K";
    btn.addEventListener("click", open);
  }
  const tab = document.getElementById("tabJump");
  if (tab) tab.addEventListener("click", open);
  I.jump = open;
})();
