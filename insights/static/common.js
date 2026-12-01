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
    const init = { credentials: "same-origin", headers: {} };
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
        api(path, undefined, { cache: true }).then((d) => {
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
    const menus = [...document.querySelectorAll(".app-nav .nav-menu")];
    menus.forEach((m) => m.addEventListener("toggle", () => { if (m.open) menus.forEach((o) => { if (o !== m) o.open = false; }); }));
    document.addEventListener("click", (e) => { menus.forEach((m) => { if (m.open && !m.contains(e.target)) m.open = false; }); });
    document.addEventListener("keydown", (e) => {
      if (e.key !== "Escape") return;
      menus.forEach((m) => { if (m.open) { m.open = false; m.querySelector("summary").focus(); } });
    });
    // A menu whose links are all hidden stays hidden until one is revealed.
    const sync = () => menus.forEach((m) => {
      const hide = ![...m.querySelectorAll("a")].some((a) => !a.hidden);
      if (m.hidden !== hide) m.hidden = hide;
    });
    sync();
    new MutationObserver(sync).observe(document.querySelector(".app-nav") || document.body, { subtree: true, attributes: true, attributeFilter: ["hidden"] });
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
      btn.disabled = true; btn.textContent = "Refreshing…";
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
        api(path, undefined, { cache: true }).catch(() => {});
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
    const done = () => { const old = button.textContent; button.textContent = "Copied"; setTimeout(() => { button.textContent = old; }, 1500); };
    if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(text).then(done, () => window.prompt("Copy:", text));
    else window.prompt("Copy:", text);
  }

  window.Insights = { el, status, plural, api, cached, clearCache, reauth, busy, keepScroll, day, shortDate, field, copyText, csrf, user };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", prefetchNav);
  else prefetchNav();
})();
