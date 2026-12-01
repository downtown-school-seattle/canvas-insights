// Shared by every Insights page: building the DOM safely, calling the API,
// and a small per-tab cache so moving between pages doesn't wait on Canvas
// again. Builds the DOM with textContent only.
(function () {
  "use strict";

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
    if (resp.status === 401 && out.reauth_url) { location.assign(out.reauth_url); throw new Error("Signing you in to Canvas again…"); }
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

  function prefetchNav() {
    if (document.querySelector(".app-nav")) { navMenus(); navFind(); }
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

  window.Insights = { el, status, plural, api, cached, clearCache, busy, keepScroll, day, shortDate, field, copyText, csrf, user };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", prefetchNav);
  else prefetchNav();
})();
