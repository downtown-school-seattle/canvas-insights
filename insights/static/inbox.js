// Notifications: the bell in the menu bar opens what Insights told you lately.
(function () {
  "use strict";

  const I = window.Insights;
  const bell = document.getElementById("navBell");
  if (!I || !bell) return;
  const { el } = I;
  let panel = null;

  function close() { if (panel) { panel.remove(); panel = null; bell.setAttribute("aria-expanded", "false"); } }

  async function open() {
    if (panel) return close();
    panel = el("div", { class: "bell-panel", role: "dialog", "aria-label": "Notifications" }, [el("p", { class: "muted pad", text: "Loading…" })]);
    bell.after(panel);
    bell.setAttribute("aria-expanded", "true");
    let data;
    try { data = await I.api("/api/inbox"); } catch (e) { panel.replaceChildren(el("p", { class: "status error pad", text: e.message })); return; }
    const items = data.items || [];
    panel.replaceChildren(
      el("div", { class: "bell-head" }, [el("strong", { text: "Notifications" }),
        el("a", { href: "/me", class: "fine", text: "Email settings" })]),
      items.length ? el("ul", { class: "plain bell-list" }, items.map((n) => el("li", { class: n.read ? "" : "is-unread" }, [
        el(n.link ? "a" : "div", n.link ? { class: "bell-item", href: n.link, target: "_top" } : { class: "bell-item" }, [
          el("span", { class: "bell-subject", text: n.subject }),
          el("span", { class: "bell-body", text: n.body }),
          el("span", { class: "fine muted", text: I.ago(n.at) + (n.from ? " · from " + n.from : "") }),
        ])]))) : el("div", { class: "empty-state pad" }, [el("span", { class: "empty-mark", "aria-hidden": "true", text: "✓" }),
          el("p", { text: "Nothing yet. When Insights tells you about something (a request, a plan, a reminder), a copy shows here." })]));
    // Opened: they're read now.
    if (data.unread) I.api("/api/inbox", {}).then(() => setCount(0)).catch(() => {});
  }

  // The count keeps itself current while the page is open.
  function setCount(n) {
    let c = bell.querySelector(".bell-count");
    if (!n) { if (c) c.remove(); bell.setAttribute("aria-label", "Notifications"); return; }
    if (!c) { c = el("span", { class: "bell-count", "aria-hidden": "true" }); bell.append(c); }
    const text = n < 10 ? String(n) : "9+";
    if (c.textContent !== text) { c.textContent = text; c.classList.remove("is-new"); void c.offsetWidth; c.classList.add("is-new"); }
    bell.setAttribute("aria-label", "Notifications: " + n + " unread");
  }
  I.live(async () => { if (!panel) setCount((await I.api("/api/inbox?count=1", undefined, { quiet: true })).unread); }, 180000);

  bell.setAttribute("aria-expanded", "false");
  bell.addEventListener("click", (e) => { e.stopPropagation(); open(); });
  document.addEventListener("click", (e) => { if (panel && !panel.contains(e.target)) close(); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && panel) { close(); bell.focus(); } });
})();
