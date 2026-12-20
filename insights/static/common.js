// Shared by every Insights page: building the DOM safely, calling the API,
// and a small per-tab cache so moving between pages doesn't wait on Canvas
// again. Builds the DOM with textContent only.
(function () {
  "use strict";

  // Pages build optional parts as `cond ? node : null`. The DOM's own
  // append/replaceChildren would print those as the text "null", so leave
  // empty parts out everywhere.
  for (const proto of [Element.prototype, DocumentFragment.prototype]) {
    for (const name of ["append", "prepend", "replaceChildren", "after", "before"]) {
      const orig = proto[name];
      if (typeof orig !== "function" || orig.__keepsNull === false) continue;
      const wrapped = function (...nodes) { return orig.apply(this, nodes.filter((n) => n !== null && n !== undefined && n !== false)); };
      wrapped.__keepsNull = false;
      proto[name] = wrapped;
    }
  }

  const csrf = (document.querySelector('meta[name="csrf-token"]') || {}).content || "";
  const user = (document.querySelector('meta[name="insights-user"]') || {}).content || "";

  function el(tag, attrs, children) {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v === null || v === undefined || v === false) continue;
      if (k === "class") node.className = v;
      else if (k === "text") node.textContent = v;
      else if (k === "on") for (const [ev, fn] of Object.entries(v)) node.addEventListener(ev, fn);
      else if (k === "value") node.value = v;
      else if (k === "checked") node.checked = !!v;
      else node.setAttribute(k, v === true ? "" : v);
    }
    for (const c of [].concat(children || [])) {
      if (c === null || c === undefined || c === false) continue;
      node.append(c instanceof Node ? c : document.createTextNode(String(c)));
    }
    return node;
  }
  function status(kind, text) { return el("p", { class: "status" + (kind ? " " + kind : ""), role: "status", text }); }
  const plural = (n, one, many) => n + " " + (n === 1 ? one : many || one + "s");

  // --- The cache: GET responses kept for this tab, keyed by person ----------
  // Pages read their first payload from here when it's fresh, so going back
  // and forth is instant. Anything that changes data clears it.

  const PREFIX = "insights:" + user + ":";
  function cacheRead(path, maxAge) {
    try {
      const raw = sessionStorage.getItem(PREFIX + path);
      if (!raw) return null;
      const hit = JSON.parse(raw);
      return Date.now() - hit.at < maxAge ? hit.data : null;
    } catch (e) { return null; }
  }
  function cacheWrite(path, data) {
    try { sessionStorage.setItem(PREFIX + path, JSON.stringify({ at: Date.now(), data })); } catch (e) { /* full or blocked */ }
  }
  function clearCache() {
    try {
      for (let i = sessionStorage.length - 1; i >= 0; i--) {
        const k = sessionStorage.key(i);
        if (k && k.startsWith("insights:")) sessionStorage.removeItem(k);
      }
    } catch (e) { /* blocked */ }
  }

  async function api(path, body, opts) {
    opts = opts || {};
    const init = { credentials: "same-origin", headers: {}, insightsQuiet: !!opts.quiet, keepalive: !!opts.keepalive };
    if (body !== undefined) {
      init.method = "POST";
      init.headers["Content-Type"] = "application/json";
      init.headers["X-CSRF-Token"] = csrf;
      init.body = JSON.stringify(body);
    }
    let resp, out = {};
    try { resp = await fetch(path, init); } catch (e) { throw new Error("Couldn't reach Insights. Check your connection and try again."); }
    try { out = await resp.json(); } catch (e) { /* not JSON */ }
    if (resp.status === 401 && out.reauth_url) { reauth(out.reauth_url); throw new Error("Signing you in to Canvas again…"); }
    if (!resp.ok) throw new Error(out.message || "Something went wrong (HTTP " + resp.status + ").");
    if (body !== undefined) clearCache();
    else if (opts.cache) cacheWrite(path, out);
    return out;
  }

  // A GET that answers from the tab's cache when it's younger than maxAge
  // (ms). With `fresh`, a cached answer is also checked in the background
  // and fresh(data) is called if it changed.
  async function cached(path, maxAge, fresh) {
    const hit = cacheRead(path, maxAge || 120000);
    if (hit) {
      if (fresh) {
        api(path, undefined, { cache: true, quiet: true }).then((d) => {
          if (JSON.stringify(d) !== JSON.stringify(hit)) fresh(d);
        }).catch(() => {});
      }
      return hit;
    }
    return api(path, undefined, { cache: true });
  }

  // What each page reads first, so the menu can fetch it ahead of a click.
  const FIRST = {
    "/home": "/api/home", "/requests": "/api/requests/me", "/planner": "/api/planner", "/evals": "/api/evals",
    "/recovery": "/api/recovery", "/counseling": "/api/counseling",
  };
  // The nav's Support and Academics menus: one open at a time; a click
  // elsewhere or Escape closes them; a link revealed later shows its menu.
  function navMenus() {
    // Live, so the More menu (made by fitNav) behaves like the others.
    const all = () => [...document.querySelectorAll(".app-nav .nav-menu")];
    document.addEventListener("toggle", (e) => {
      const m = e.target;
      if (m.classList && m.classList.contains("nav-menu") && m.open) all().forEach((o) => { if (o !== m) o.open = false; });
    }, true);
    document.addEventListener("click", (e) => { all().forEach((m) => { if (m.open && !m.contains(e.target)) m.open = false; }); });
    document.addEventListener("keydown", (e) => {
      if (e.key !== "Escape") return;
      all().forEach((m) => { if (m.open) { m.open = false; m.querySelector("summary").focus(); } });
    });
    // A menu whose links are all hidden stays hidden until one is revealed.
    const sync = () => all().forEach((m) => {
      const hide = ![...m.querySelectorAll("a")].some((a) => !a.hidden);
      if (m.hidden !== hide) m.hidden = hide;
    });
    sync();
    const nav = document.querySelector(".app-nav");
    new MutationObserver(() => { sync(); fitNav(); }).observe(nav || document.body, { subtree: true, attributes: true, attributeFilter: ["hidden"] });
    fitNav();
    let frame = 0;
    window.addEventListener("resize", () => { cancelAnimationFrame(frame); frame = requestAnimationFrame(fitNav); });
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(fitNav);
  }

  // The menu bar stays on one line: links that don't fit move, from the end,
  // into a More menu (in their usual order), and come back when there's room.
  // Phones scroll the bar sideways instead.
  function fitNav() {
    const nav = document.querySelector(".app-nav");
    if (!nav) return;
    let more = nav.querySelector(".nav-more");
    if (more) {
      [...more.querySelector(".nav-menu-list").children].forEach((a) => more.before(a));
      more.remove(); more = null;
    }
    if (window.matchMedia("(max-width: 640px)").matches) return;
    const shown = () => [...nav.children].filter((k) => !k.hidden && k.offsetParent !== null);
    const wraps = () => { const k = shown(); return k.length > 1 && k.some((x) => x.offsetTop > k[0].offsetTop + 4); };
    if (!wraps()) return;
    const list = el("div", { class: "nav-menu-list" });
    more = el("details", { class: "nav-menu nav-more" }, [el("summary", { text: "More" }), list]);
    const end = nav.querySelector(".nav-end");
    nav.insertBefore(more, end);
    while (wraps()) {
      const links = [...nav.children].filter((k) => k.tagName === "A" && !k.classList.contains("icon-btn") && !k.classList.contains("nav-me") && k.compareDocumentPosition(more) & Node.DOCUMENT_POSITION_FOLLOWING);
      const last = links.filter((a) => !a.hidden).pop();
      if (!last) break;
      list.prepend(last);
      // Hidden links between it and More go with it, to keep the order.
      let after = last;
      links.slice(links.indexOf(last) + 1).forEach((h) => { after.after(h); after = h; });
    }
    if (!list.children.length) { more.remove(); return; }
    more.classList.toggle("is-current", !!list.querySelector('[aria-current="page"]'));
  }

  // Find a student from any page: their Insights profile, a click away.
  function navFind() {
    const input = document.getElementById("navFind");
    const list = document.getElementById("navFindList");
    if (!input || !list) return;
    let students = null, active = -1, shown = [];
    const go = (s) => { input.value = ""; close(); location.href = "/students#" + s.id; };
    const close = () => { list.hidden = true; active = -1; input.setAttribute("aria-expanded", "false"); };
    const draw = () => {
      const q = input.value.trim().toLowerCase();
      if (!students || q.length < 2) return close();
      shown = students.filter((s) => (s.name || "").toLowerCase().includes(q) || (s.email || "").toLowerCase().includes(q)).slice(0, 8);
      list.replaceChildren(...(shown.length ? shown.map((s, i) => el("li", { role: "option", id: "navFind" + i, class: i === active ? "active" : "", "aria-selected": String(i === active),
        on: { mousedown: (e) => { e.preventDefault(); go(s); } } }, [el("strong", { text: s.name }), s.class_of ? el("span", { class: "muted", text: " · " + s.class_of }) : null]))
        : [el("li", { class: "muted", text: "No student by that name" })]));
      list.hidden = false;
      input.setAttribute("aria-expanded", "true");
      if (active >= 0) input.setAttribute("aria-activedescendant", "navFind" + active); else input.removeAttribute("aria-activedescendant");
    };
    input.setAttribute("aria-controls", "navFindList");
    input.addEventListener("focus", () => {
      if (students) return;
      cached("/api/students", 120000).then((d) => { students = d.students || []; draw(); }).catch(() => { students = []; });
    });
    input.addEventListener("input", () => { active = -1; draw(); });
    input.addEventListener("keydown", (e) => {
      if (e.key === "ArrowDown") { e.preventDefault(); active = Math.min(active + 1, shown.length - 1); draw(); }
      else if (e.key === "ArrowUp") { e.preventDefault(); active = Math.max(active - 1, 0); draw(); }
      else if (e.key === "Enter") { const s = shown[active >= 0 ? active : 0]; if (s && !list.hidden) { e.preventDefault(); go(s); } }
      else if (e.key === "Escape") { input.value = ""; close(); }
    });
    input.addEventListener("blur", () => setTimeout(close, 150));
  }

  // --- Staying put --------------------------------------------------------
  // Reloading Canvas opens Insights afresh, on Home. Each page remembers
  // where the person is (page, view and scroll), and a launch within half an
  // hour of that takes them back there. The Refresh button in the menu gets
  // the latest without leaving the page: it forgets this tab's copies and
  // reloads just Insights, back at the same place.

  const LAST = "insights-last:" + user;
  const SPOT = "insights-spot";
  const RESUME_MS = 30 * 60 * 1000;
  const here = () => location.pathname + location.search.replace(/[?&]launch=1\b/, "").replace(/^&/, "?") + location.hash;
  function remember() {
    try { localStorage.setItem(LAST, JSON.stringify({ url: here(), y: Math.round(window.scrollY), at: Date.now() })); } catch (e) { /* blocked */ }
  }
  function readJSON(store, key) {
    try { return JSON.parse(store.getItem(key) || "null"); } catch (e) { return null; }
  }
  // Scroll back once the page has drawn enough to scroll that far. Pages
  // draw in steps (and some start at the top), so keep putting it back for a
  // few seconds, until the reader scrolls themselves.
  function scrollBack(y) {
    if (!y) return;
    let stop = false;
    const quit = () => { stop = true; };
    ["wheel", "touchstart", "keydown", "mousedown"].forEach((ev) => window.addEventListener(ev, quit, { once: true, passive: true }));
    const until = Date.now() + 3000;
    const tick = () => {
      if (stop || Date.now() > until) return;
      if (Math.abs(window.scrollY - y) > 4 && document.documentElement.scrollHeight - window.innerHeight >= y - 4) window.scrollTo(0, y);
      setTimeout(tick, 120);
    };
    setTimeout(tick, 60);
  }
  function resume() {
    const params = new URLSearchParams(location.search);
    if (location.pathname === "/home" && params.has("launch")) {
      history.replaceState(null, "", "/home" + location.hash);
      const last = readJSON(localStorage, LAST);
      if (last && last.url && !last.url.startsWith("/home") && Date.now() - last.at < RESUME_MS) {
        try { sessionStorage.setItem(SPOT, JSON.stringify({ url: last.url, y: last.y, resumed: true, at: Date.now() })); } catch (e) { /* blocked */ }
        location.replace(last.url);
        return true;
      }
      // Otherwise the page they chose to start on (Your settings), if they can open it.
      const start = (document.querySelector('meta[name="insights-start"]') || {}).content || "/home";
      if (start !== "/home" && document.querySelector('.app-nav a[href="' + start + '"]:not([hidden])')) {
        location.replace(start);
        return true;
      }
    }
    return false;
  }
  // Canvas sometimes needs someone to sign in again; afterwards they come
  // back to the same page, but Canvas only knows the page, not the view in
  // it, so put that back too.
  function reauth(url) {
    try { sessionStorage.setItem(SPOT, JSON.stringify({ url: here(), y: Math.round(window.scrollY), reauth: true, at: Date.now() })); } catch (e) { /* blocked */ }
    location.assign(url);
  }
  function settle() {
    const back = readJSON(sessionStorage, SPOT);
    if (back && back.reauth && Date.now() - back.at < 5 * 60 * 1000 && back.url !== here()
        && back.url.split("#")[0] === location.pathname + location.search && back.url.includes("#")) {
      history.replaceState(null, "", back.url);
    }
    const spot = readJSON(sessionStorage, SPOT);
    if (spot && spot.url === here() && Date.now() - spot.at < (spot.reauth ? 300000 : 30000)) {
      try { sessionStorage.removeItem(SPOT); } catch (e) { /* blocked */ }
      scrollBack(spot.y);
      if (spot.resumed) {
        const nav = document.querySelector(".app-nav");
        const bar = el("p", { class: "resumed", role: "status" }, ["Back where you were. ", el("a", { href: "/home", text: "Go to Home" }),
          el("button", { type: "button", class: "resumed-x", "aria-label": "Dismiss", text: "×", on: { click: () => bar.remove() } })]);
        if (nav) nav.after(bar);
      }
    }
    remember();
    window.addEventListener("hashchange", remember);
    let t = null;
    window.addEventListener("scroll", () => { clearTimeout(t); t = setTimeout(remember, 400); }, { passive: true });
    window.addEventListener("pagehide", remember);
    const share = document.getElementById("navShare");
    if (share) share.addEventListener("click", () => {
      // A link that opens this page inside Canvas (see share.py).
      const url = share.dataset.canvas + encodeURIComponent(share.dataset.launch + encodeURIComponent(here()));
      copyText(url, share);
    });
    const btn = document.getElementById("navRefresh");
    if (!btn) return;
    const own = document.getElementById("refresh");  // pages that re-read Canvas have their own
    if (own) { btn.hidden = true; return; }
    btn.addEventListener("click", () => {
      clearCache();
      try { sessionStorage.setItem(SPOT, JSON.stringify({ url: here(), y: Math.round(window.scrollY), at: Date.now() })); } catch (e) { /* blocked */ }
      btn.disabled = true; btn.classList.add("is-busy");
      location.reload();
    });
  }

  function prefetchNav() {
    if (document.querySelector(".app-nav")) { if (resume()) return; settle(); navMenus(); navFind(); }
    const seen = new Set();
    for (const a of document.querySelectorAll(".app-nav a")) {
      const go = () => {
        const path = FIRST[new URL(a.href, location.href).pathname];
        if (!path || seen.has(path) || a.getAttribute("aria-current") === "page" || cacheRead(path, 60000)) return;
        seen.add(path);
        api(path, undefined, { cache: true, quiet: true }).catch(() => {});
      };
      a.addEventListener("pointerenter", go, { once: true });
      a.addEventListener("focus", go, { once: true });
    }
  }

  function busy(button, label) {
    const old = button.textContent;
    button.disabled = true;
    button.textContent = label;
    return () => { button.disabled = false; button.textContent = old; };
  }

  // Redraw without losing the reader's place.
  function keepScroll(fn) {
    const y = window.scrollY;
    const out = fn();
    const restore = () => window.scrollTo(0, y);
    if (out && out.then) return out.then((v) => { restore(); return v; });
    restore();
    return out;
  }

  function day(iso) {  // "2026-12-04" -> "Fri, Dec 4"
    if (!iso) return "";
    const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
    return new Date(Date.UTC(y, m - 1, d)).toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric", timeZone: "UTC" });
  }
  function shortDate(iso) {
    if (!iso) return "";
    return new Date(iso).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" });
  }
  function field(label, input, hint) {
    const id = input.id || ("f" + Math.random().toString(36).slice(2));
    input.id = id;
    return el("div", { class: "field" }, [el("label", { for: id, text: label }), input, hint ? el("p", { class: "hint", text: hint }) : null]);
  }
  function copyText(text, button) {
    const done = () => {
      if (button.classList.contains("icon-btn")) { toast("Link copied."); return; }
      const old = button.textContent; button.textContent = "Copied"; setTimeout(() => { button.textContent = old; }, 1500);
    };
    if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(text).then(done, () => window.prompt("Copy:", text));
    else window.prompt("Copy:", text);
  }

  // --- Waiting: a thin bar while Insights is busy with the server ---------
  // Every request to Insights goes through fetch, so this covers every page
  // without each one doing it. Background reads pass insightsQuiet.

  let inflight = 0, showT = null, slowT = null, actBar = null, slowNote = null;
  function activityEls() {
    if (actBar || !document.body) return;
    actBar = el("div", { class: "activity", hidden: true, "aria-hidden": "true" });
    slowNote = el("p", { class: "activity-slow", role: "status", hidden: true });
    document.body.append(actBar, slowNote);
  }
  function started() {
    if (++inflight > 1) return;
    activityEls();
    if (!actBar) return;
    clearTimeout(showT); clearTimeout(slowT);
    showT = setTimeout(() => { actBar.hidden = false; }, 300);
    slowT = setTimeout(() => {
      slowNote.textContent = "Still working… Canvas and Blackbaud can take a while. This page updates when it's done.";
      slowNote.hidden = false;
    }, 6000);
  }
  function finished() {
    inflight = Math.max(0, inflight - 1);
    if (inflight) return;
    clearTimeout(showT); clearTimeout(slowT);
    if (actBar) { actBar.hidden = true; slowNote.hidden = true; }
  }

  // --- Saving: what's not saved yet, and what just was -------------------
  // Many forms save with one button at the foot of a long page, and a few
  // fields save themselves. After an edit, a bar at the bottom of the
  // screen says what isn't saved and offers that section's own Save button;
  // after a save it says when. Filters (search boxes, [data-filter]) and
  // row pickers aren't edits. Leaving with unsaved changes asks first.

  const SAVE_RE = /^(save|submit|send|update|share|approve|record|post)\b/i;
  const AREA = ".sheet, section, form, fieldset, details, dialog, .card";
  const visible = (n) => !!(n && n.isConnected && n.getClientRects().length && !n.closest("[hidden]"));
  let dirty = null, lastEdit = 0, lastClick = 0, lastField = null, saving = false, saveBar = null, toastEl = null, toastT = null;

  function isFilter(t) {
    if (t.matches("input[type=search], input[type=file], [data-filter]") || t.closest("[data-filter], [data-nosave], .app-nav, .filters, .list-tools, .tools, .table-find, .plan-kinds")) return true;
    // Parts that save themselves (Settings) need no reminder to save.
    for (let n = t.parentElement; n && !n.matches("main, #view, body"); n = n.parentElement) if ([...n.children].some((c) => c.classList && c.classList.contains("autosave"))) return true;
    if (t.type === "checkbox" && (t.closest(".pick-cell, .pick-col, th, .plan-rows") || /^(select|tick) /i.test(t.getAttribute("aria-label") || ""))) return true;
    return false;
  }
  function saveButtonFor(field) {
    for (let n = field.parentElement; n && n !== document.body; n = n.parentElement) {
      if (!n.matches(AREA + ", main, #view")) continue;
      const b = [...n.querySelectorAll("button")].find((x) => !x.disabled && visible(x) && SAVE_RE.test(x.textContent.trim()));
      if (b) {
        const h = n.querySelector("h1, h2, h3, legend, summary");
        return { button: b, area: n, name: h ? (h.innerText || h.textContent).trim().replace(/\s+/g, " ").slice(0, 60) : "" };
      }
      if (n.matches("main, #view")) break;
    }
    return null;
  }
  function saveBarEl() {
    if (saveBar) return saveBar;
    saveBar = el("div", { class: "savebar", role: "region", "aria-label": "Saving", hidden: true });
    document.body.append(saveBar);
    return saveBar;
  }
  const timeNow = () => new Date().toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
  function drawSaveBar(state, text) {
    const bar = saveBarEl();
    bar.className = "savebar " + state;
    if (state === "hidden") { bar.hidden = true; return; }
    const parts = [el("span", { class: "savebar-text", role: "status", text })];
    if (state === "dirty" || state === "error") {
      parts.push(el("button", { type: "button", class: "control primary", text: dirty ? dirty.label : "Save", on: { click: pressSave } }),
        el("button", { type: "button", class: "control quiet", text: "Show me", on: { click: showSave } }),
        el("button", { type: "button", class: "savebar-x", "aria-label": "Hide this until the next change", text: "×", on: { click: () => { bar.hidden = true; } } }));
    }
    bar.replaceChildren(...parts);
    bar.hidden = false;
  }
  function liveButton() {
    if (!dirty) return null;
    if (visible(dirty.button)) return dirty.button;
    const again = lastField && lastField.isConnected ? saveButtonFor(lastField) : null;
    if (again) { Object.assign(dirty, again); return again.button; }
    return null;
  }
  function pressSave() {
    const b = liveButton();
    if (!b) { dirty = null; drawSaveBar("hidden"); return; }
    b.click();
  }
  function showSave() {
    const b = liveButton();
    if (!b) return;
    b.scrollIntoView({ block: "center", behavior: "smooth" });
    b.focus({ preventScroll: true });
  }
  function onEdit(e) {
    const t = e.target;
    if (!(t instanceof Element) || !t.matches("input, textarea, select") || isFilter(t) || !t.closest("main, #view")) return;
    lastEdit = Date.now(); lastField = t;
    const found = saveButtonFor(t);
    if (!found) return;
    // Name the part being edited, not the (often page-wide) form it saves with.
    const own = t.closest(AREA);
    const h = own && own.querySelector("h1, h2, h3, legend, summary");
    const label = found.button.textContent.trim().slice(0, 30);
    dirty = { ...found, label, name: h ? (h.innerText || h.textContent).trim().replace(/\s+/g, " ").slice(0, 60) : found.name };
    const verb = /^submit/i.test(label) ? "Not submitted yet" : /^send/i.test(label) ? "Not sent yet" : /^share/i.test(label) ? "Not shared yet" : "Not saved yet";
    dirty.text = verb + (dirty.name ? ": " + dirty.name : "") + ".";
    watchButton(dirty.button);
  }
  // The bar is for when the section's own button is out of sight; with the
  // button on screen it would only cover the page.
  let buttonSeen = null, onScreen = false;
  function watchButton(b) {
    if (!("IntersectionObserver" in window)) { drawSaveBar("dirty", dirty.text); return; }
    if (buttonSeen) buttonSeen.disconnect();
    onScreen = false;
    buttonSeen = new IntersectionObserver((es) => {
      onScreen = es[es.length - 1].isIntersecting;
      if (!dirty || saving) return;
      if (onScreen) drawSaveBar("hidden"); else drawSaveBar("dirty", dirty.text);
    });
    buttonSeen.observe(b);
  }
  // toast("Saved.") or toast("Removed.", { undo: () => … }): a note in the
  // corner, with an Undo button for a few seconds when there's something to undo.
  function toast(text, kind) {
    const opts = typeof kind === "object" && kind ? kind : { kind };
    if (!toastEl) { toastEl = el("div", { class: "toast", role: "status", hidden: true }); document.body.append(toastEl); }
    toastEl.className = "toast" + (opts.kind ? " " + opts.kind : "");
    toastEl.replaceChildren(el("span", { text }), opts.undo ? el("button", { type: "button", class: "toast-undo", text: "Undo", on: { click: () => {
      toastEl.hidden = true; clearTimeout(toastT); opts.undo();
    } } }) : null);
    toastEl.hidden = false;
    clearTimeout(toastT); toastT = setTimeout(() => { toastEl.hidden = true; }, opts.undo ? 7000 : opts.kind === "error" ? 6000 : 2500);
  }

  // --- Instant actions -----------------------------------------------------------------
  // The page changes first and Insights is told after. If it refuses, the
  // change is put back and the reason shown. While a change is on its way,
  // quiet refreshes (live) wait and leaving the page asks first.
  let inFlight = 0;
  async function instant({ apply, send, revert, after }) {
    if (apply) apply();
    inFlight++;
    try { const out = await send(); if (after) after(out); return out; }
    catch (e) { if (revert) revert(); toast(e.message, { kind: "error" }); return undefined; }
    finally { inFlight--; }
  }
  window.addEventListener("beforeunload", (e) => { if (inFlight) { e.preventDefault(); e.returnValue = ""; } });

  // A tick box that answers at once: its row shows done (or not) straight
  // away. send(done) tells Insights; redraw(out) runs once the last tick on
  // the page has landed, so quick ticks in a row don't redraw under you.
  let ticking = 0, lastOut = null;
  function tickBox(box, send, redraw, cls) {
    cls = cls || "is-done";
    box.addEventListener("change", () => {
      const on = box.checked, row = box.closest("li, tr");
      const mark = (v) => {
        box.checked = v;
        if (row) { row.classList.toggle(cls, v); row.querySelectorAll("[data-done-text], .is-done-text, .todo-text").forEach((t) => t.classList.toggle("is-done-text", v)); }
      };
      ticking++;
      instant({ apply: () => mark(on), revert: () => mark(!on), send: () => send(on), after: (out) => { lastOut = out; } })
        .finally(() => { ticking--; if (!ticking && lastOut && redraw) { const o = lastOut; lastOut = null; keepScroll(() => redraw(o)); } });
    });
    return box;
  }

  // --- Pages that keep themselves current ----------------------------------------------------
  // live(load): run load() again while the page is open and in view: every
  // minute, and when someone comes back to the tab. It waits while they're
  // typing, have a menu or picker open, have unsaved changes or a change on
  // its way, or have an Undo showing. load() redraws only what changed.
  function quietNow() {
    const a = document.activeElement;
    if (inFlight || document.hidden || dirty) return false;
    if (a && (a.matches("input:not([type=checkbox]):not([type=radio]), textarea, select, [contenteditable]"))) return false;
    if (document.querySelector("details.nav-menu[open], details.todo-more[open], .bell-panel:not([hidden]), .palette:not([hidden]), [data-hold-live], dialog[open]")) return false;
    if (toastEl && !toastEl.hidden && toastEl.querySelector(".toast-undo")) return false;
    const sel = window.getSelection && window.getSelection();
    if (sel && String(sel).trim()) return false;
    return true;
  }
  // Reads cost something, and Insights tabs stay open in Canvas all day: a
  // page nobody has touched for 20 minutes stops refreshing, and catches up
  // within seconds of someone coming back to it. (Never on the click itself,
  // which could redraw the page under it.)
  let touched = Date.now();
  ["pointerdown", "keydown", "wheel", "touchstart"].forEach((t) => window.addEventListener(t, () => { touched = Date.now(); }, { passive: true, capture: true }));
  const IDLE = 20 * 60000;
  function live(load, every) {
    every = every || 90000;
    let last = Date.now(), running = false;
    const go = async () => {
      if (running || !quietNow()) return;
      running = true; last = Date.now();
      try { await load(); } catch (e) { /* the next visit tries again */ }
      running = false;
    };
    setInterval(() => { if (Date.now() - last >= every && Date.now() - touched < IDLE) go(); }, 10000);
    const back = () => { if (Date.now() - last > 15000) go(); };
    document.addEventListener("visibilitychange", () => { if (!document.hidden) back(); });
    window.addEventListener("focus", back);
  }
  // The usual case: GET `path` again and call draw(data) if it changed.
  // `same` is the data on screen now (or a function giving it).
  function liveData(path, same, draw, every) {
    live(async () => {
      const d = await api(path, undefined, { quiet: true, cache: true });
      const now = typeof same === "function" ? same() : same;
      if (JSON.stringify(d) === JSON.stringify(now)) return;
      keepScroll(() => draw(d));
    }, every);
  }

  // "2 hours ago", "yesterday", "Mar 4": how long since a moment, in words.
  function ago(iso) {
    if (!iso) return "";
    const t = new Date(iso), s = (Date.now() - t.getTime()) / 1000;
    if (isNaN(s)) return "";
    if (s < 60) return "just now";
    if (s < 3600) return Math.round(s / 60) + " min ago";
    if (s < 86400) { const h = Math.round(s / 3600); return h + " hour" + (h === 1 ? "" : "s") + " ago"; }
    if (s < 172800) return "yesterday";
    if (s < 7 * 86400) return Math.round(s / 86400) + " days ago";
    return t.toLocaleDateString(undefined, { month: "short", day: "numeric" });
  }

  // --- Tables on phones: each cell labelled with its column -------------------
  // So narrow screens can show rows as cards (app.css). Every results table
  // (table.sums) also gets sortable headings through the opt-in above
  // (data-sort), unless it sorts itself or says data-nosort.
  function labelTable(t) {
    const heads = t.tHead && t.tHead.rows[0] ? [...t.tHead.rows[0].cells] : [];
    if (!heads.length) return;
    for (const row of t.tBodies[0] ? t.tBodies[0].rows : []) {
      [...row.cells].forEach((cell, i) => {
        const h = heads[i] && heads[i].textContent.trim();
        if (h && cell.dataset.label !== h) cell.dataset.label = h;
      });
    }
  }
  let autoSort = 0;
  function autoTables() {
    const run = () => document.querySelectorAll("table").forEach((t) => {
      // A tick-box column's heading says what it's for, for screen readers.
      if (t.tHead && t.tHead.rows[0]) for (const th of t.tHead.rows[0].cells) {
        if (!th.textContent.trim() && !th.querySelector("[aria-label], input") && !th.dataset.named) { th.dataset.named = "1"; th.setAttribute("data-nosort", ""); th.classList.add("pick-col"); th.append(el("span", { class: "visually-hidden", text: "Choose" })); }
      }
      // A table that scrolls sideways can be scrolled with the keyboard.
      const wrap = t.closest(".table-wrap");
      if (wrap && !wrap.hasAttribute("tabindex") && wrap.scrollWidth > wrap.clientWidth + 2) {
        wrap.tabIndex = 0; wrap.setAttribute("role", "region"); wrap.setAttribute("aria-label", "Table (scrolls sideways)");
      }
      if (!t.classList.contains("sums")) return;
      labelTable(t);
      if (t.dataset.sort === undefined && t.dataset.find === undefined && !t.hasAttribute("data-nosort")
          && !t.closest("[data-nosort]") && !(t.tHead && t.tHead.querySelector("[aria-sort], button, input, select"))) {
        t.dataset.sort = "auto-" + (++autoSort);
        enhanceTable(t);
      }
    });
    run();
    new MutationObserver(() => { clearTimeout(autoTables.t); autoTables.t = setTimeout(run, 80); }).observe(document.body, { childList: true, subtree: true });
  }

  // A write finished. `byButton`: someone pressed a save-like button just
  // before; otherwise it saved itself after an edit (or isn't a save at all).
  function wrote(ok, message, byButton, auto) {
    if (byButton && saving) {
      saving = false;
      const barShown = saveBar && !saveBar.hidden;
      if (ok) {
        dirty = null;
        if (buttonSeen) { buttonSeen.disconnect(); buttonSeen = null; }
        if (barShown) { drawSaveBar("saved", "Saved " + timeNow() + "."); setTimeout(() => { if (!dirty) drawSaveBar("hidden"); }, 2500); }
        else toast("Saved " + timeNow() + ".", "ok");
      } else if (dirty) drawSaveBar("error", "Didn't save: " + (message || "something went wrong") + ".");
      return;
    }
    if (!auto) return;
    if (ok) {
      if (dirty && lastField && dirty.area.contains(lastField)) { dirty = null; drawSaveBar("hidden"); }
      toast("Saved " + timeNow() + ".", "ok");
    } else toast("Didn't save: " + (message || "something went wrong") + ".", "error");
  }
  function guardLeaving() {
    document.addEventListener("input", onEdit);
    document.addEventListener("change", onEdit);
    document.addEventListener("click", (e) => {
      lastClick = Date.now();
      const b = e.target instanceof Element && e.target.closest("button");
      if (b && dirty && (b === dirty.button || (SAVE_RE.test(b.textContent.trim()) && dirty.area.contains(b)))) saving = true;
      const a = e.target instanceof Element && e.target.closest("a[href]");
      if (!a || !dirty || a.target === "_blank" || e.defaultPrevented || a.hasAttribute("download")) return;
      if (!liveButton()) { dirty = null; drawSaveBar("hidden"); return; }
      if (window.confirm("You have changes that aren't saved" + (dirty.name ? " in “" + dirty.name + "”" : "") + ". Leave without saving them?")) { dirty = null; drawSaveBar("hidden"); }
      else { e.preventDefault(); e.stopImmediatePropagation(); showSave(); }
    }, true);
    window.addEventListener("beforeunload", (e) => { if (dirty && liveButton()) { e.preventDefault(); e.returnValue = ""; } });
    // A section redrawn by its own page (after a save, say) takes its edits with it.
    setInterval(() => { if (dirty && !saving && !liveButton()) { dirty = null; drawSaveBar("hidden"); } }, 1500);
  }

  // Every request to Insights' own API passes through here.
  const rawFetch = window.fetch.bind(window);
  window.fetch = function (input, init) {
    const url = typeof input === "string" ? input : (input && input.url) || "";
    const path = url.startsWith(location.origin) ? url.slice(location.origin.length) : url;
    if (!path.startsWith("/api/") && !path.startsWith("/blackbaud/") && !path.startsWith("/demo/")) return rawFetch(input, init);
    const quiet = !!(init && init.insightsQuiet);
    const write = ((init && init.method) || "GET").toUpperCase() !== "GET";
    const byButton = write && Date.now() - lastClick < 1500;
    const auto = write && !byButton && Date.now() - lastEdit < 15000;
    if (!quiet) started();
    return rawFetch(input, init).then(async (resp) => {
      if (!quiet) finished();
      if (write) {
        let message = "";
        if (!resp.ok) { try { message = (await resp.clone().json()).message || ""; } catch (e) { /* not JSON */ } }
        wrote(resp.ok, message, byButton, auto);
      }
      return resp;
    }, (err) => {
      if (!quiet) finished();
      if (write) wrote(false, "couldn't reach Insights", byButton, auto);
      throw err;
    });
  };

  // --- Tables: sort by any column, find a row ----------------------------
  // A table opts in with data-sort="<name>" (sortable headers) and/or
  // data-find="<placeholder>" (a find box above it). The name keeps the
  // choice while the page redraws the table. Headers with data-nosort, or
  // no text, don't sort.

  const tableState = {};
  const collator = new Intl.Collator(undefined, { numeric: true, sensitivity: "base" });
  const cellText = (td) => {
    if (!td) return "";
    if (td.dataset.sortValue !== undefined) return td.dataset.sortValue;
    const f = td.querySelector("select");
    if (f && f.selectedOptions[0]) return f.selectedOptions[0].textContent.trim();
    const i = td.querySelector("input:not([type=checkbox]):not([type=radio])");
    return i ? i.value : td.textContent.trim();
  };
  function arrange(t) {
    const st = tableState[t.dataset.sort || t.dataset.find] || {};
    const body = t.tBodies[0];
    if (!body) return;
    t.__arranging = true;
    decorate(t);
    if (st.col !== undefined && t.dataset.sort !== undefined) {
      const rows = [...body.rows];
      rows.sort((a, b) => {
        const x = cellText(a.cells[st.col]), y = cellText(b.cells[st.col]);
        if (!x !== !y) return x ? -1 : 1;          // empty last, either way
        return collator.compare(x, y) * (st.dir === "desc" ? -1 : 1);
      });
      const out = rows.filter((r, i) => r !== body.rows[i]);
      if (out.length) body.append(...rows);
    }
    [...(t.tHead ? t.tHead.rows[0].cells : [])].forEach((th, i) => {
      const b = th.querySelector(".sort-btn");
      if (!b) return;
      th.setAttribute("aria-sort", st.col === i ? (st.dir === "desc" ? "descending" : "ascending") : "none");
    });
    const q = (st.q || "").trim().toLowerCase();
    let shown = 0;
    // A page's own filter marks rows data-off; the find box works within them.
    let total = 0;
    for (const r of body.rows) {
      const off = r.dataset.off === "1";
      const hit = !off && (!q || r.textContent.toLowerCase().includes(q));
      r.hidden = !hit; if (hit) shown++; if (!off) total++;
    }
    const count = t.__findCount;
    if (count) count.textContent = q || total !== body.rows.length ? shown + " of " + body.rows.length + " shown" : "";
    setTimeout(() => { t.__arranging = false; }, 0);
  }
  function decorate(t) {
    if (t.dataset.sort === undefined || !t.tHead || !t.tHead.rows[0]) return;
    const st = tableState[t.dataset.sort];
    [...t.tHead.rows[0].cells].forEach((th, i) => {
      if (th.querySelector(".sort-btn") || th.hasAttribute("data-nosort") || !th.textContent.trim() || th.querySelector("input, button, select")) return;
      const label = th.textContent.trim();
      const btn = el("button", { type: "button", class: "sort-btn", title: "Sort by " + label }, [label, el("span", { class: "sort-arrow", "aria-hidden": "true" })]);
      btn.addEventListener("click", () => {
        st.dir = st.col === i && st.dir !== "desc" ? "desc" : "asc";
        st.col = i;
        arrange(t);
      });
      th.replaceChildren(btn);
    });
  }
  function enhanceTable(t) {
    if (t.__enhanced) return;
    t.__enhanced = true;
    const key = t.dataset.sort || t.dataset.find;
    const st = tableState[key] = tableState[key] || {};
    if (t.dataset.find !== undefined) {
      const box = el("input", { type: "search", class: "table-find-in", placeholder: t.dataset.find || "Find", "aria-label": t.dataset.find || "Find in this table", value: st.q || "" });
      const count = el("span", { class: "muted small", role: "status" });
      box.addEventListener("input", () => { st.q = box.value; arrange(t); });
      t.__findCount = count;
      const anchor = t.closest(".table-wrap") || t;
      anchor.before(el("div", { class: "table-find" }, [box, count]));
    }
    // Pages redraw rows (and sometimes the header) in place: keep up.
    new MutationObserver(() => { if (!t.__arranging) arrange(t); }).observe(t, { childList: true, subtree: true });
    arrange(t);
  }

  function watchTables() {
    const scan = (root) => { if (root.querySelectorAll) root.querySelectorAll("table[data-sort], table[data-find]").forEach(enhanceTable); };
    scan(document);
    new MutationObserver((ms) => ms.forEach((m) => m.addedNodes.forEach((n) => { if (n.nodeType === 1) { if (n.matches("table[data-sort], table[data-find]")) enhanceTable(n); scan(n); } })))
      .observe(document.body, { childList: true, subtree: true });
  }

  // A determinate progress bar for work done in steps: set(done, total, text).
  function progress() {
    const bar = el("progress", { max: "1", value: "0" });
    const text = el("span", { class: "progress-text" });
    const node = el("div", { class: "progress-row", role: "status" }, [bar, text]);
    return {
      node,
      set(done, total, label) { bar.max = Math.max(1, total); bar.value = Math.min(done, total); text.textContent = label || done + " of " + total; node.hidden = false; },
      hide() { node.hidden = true; },
    };
  }

  // Printing: today's date on the letterhead, and every folded part opened
  // (then folded again afterwards).
  function printing() {
    let opened = [];
    window.addEventListener("beforeprint", () => {
      const d = document.getElementById("printDate");
      if (d) d.textContent = new Date().toLocaleDateString(undefined, { year: "numeric", month: "long", day: "numeric" });
      opened = [...document.querySelectorAll("details:not([open]):not(.nav-menu):not(.todo-more)")];
      opened.forEach((x) => { x.open = true; });
    });
    window.addEventListener("afterprint", () => { opened.forEach((x) => { x.open = false; }); opened = []; });
  }
  function boot() { guardLeaving(); watchTables(); autoTables(); printing(); }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot);
  else boot();

  // What this person is directly asked to do, kept apart from (and above) the
  // full record they can also read. Everywhere the same: a page builds
  // asked({ items }) first, then fullHeading("The full plan") and the rest.
  // items: [{ title, sub, body (node or list), done }], or { node, done } for
  // a card that already has its own heading. With nothing open it
  // says so, and still shows what they gave, to change it.
  function asked({ title = "Asked of you", lede = "", items = [], none = "Nothing is asked of you here right now." } = {}) {
    const open = items.filter((x) => !x.done).length;
    const id = "asked-" + Math.random().toString(36).slice(2, 8);
    return el("section", { class: "asked" + (open ? "" : " all-done"), "aria-labelledby": id }, [
      el("h2", { id, class: "asked-h", text: open ? title + " (" + open + ")" : title + ": all done" }),
      lede ? el("p", { class: "asked-lede", text: lede }) : null,
      items.length ? el("ol", { class: "asked-list" }, items.map((x) => x.node ? el("li", { class: "asked-node" + (x.done ? " is-done" : "") }, x.node) : el("li", { class: "asked-item" + (x.done ? " is-done" : "") }, [
        el("div", { class: "asked-title" }, [el("span", { class: "asked-mark", "aria-hidden": "true", text: x.done ? "✓" : "" }), el("strong", { text: x.title }),
          x.sub ? el("span", { class: "muted small", text: " · " + x.sub }) : null, x.done ? el("span", { class: "visually-hidden", text: " (done)" }) : null]),
        ...[].concat(x.body || [])]))) : el("p", { class: "muted", text: none })]);
  }
  function fullHeading(text, hint) {
    return el("div", { class: "full-h" }, [el("h2", { text }), hint ? el("p", { class: "muted small", text: hint }) : null]);
  }

  window.Insights = { el, status, plural, api, cached, clearCache, reauth, busy, keepScroll, day, shortDate, field, copyText, csrf, user, toast, ago, progress, refreshTable: arrange, asked, fullHeading, instant, tickBox, live, liveData };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", prefetchNav);
  else prefetchNav();
})();
