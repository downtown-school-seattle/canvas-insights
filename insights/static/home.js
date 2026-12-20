// Home: what's waiting for this person, then the parts of Insights they use.
(function () {
  "use strict";

  const I = window.Insights;
  const { el, status, day } = I;
  const $ = (id) => document.getElementById(id);
  const view = $("view");

  const AREA = { setup_course: "Course setup", rollover: "Course rollover", attendance: "Class attendance", setup: "Setup", canvas: "Canvas tools", transitions: "Arrivals & exits", requests: "Requests", recovery: "Work recovery", counseling: "College counseling", eap: "Academic support", evals: "Course evaluations", planner: "4-year plan" };

  const fresh = () => { I.clearCache && I.clearCache(); return I.api("/api/home").then((d) => draw(keepNew(d))); };

  // Put a card away: done, snoozed, or not mine. It comes back when it
  // changes. The card goes at once; if Insights refuses, it comes back.
  function putAway(i, why, extra, li) {
    const words = { done: "Marked done", snooze: extra && extra.for === "week" ? "Snoozed for a week" : "Snoozed until tomorrow", not_mine: "Marked not yours" }[why];
    const menu = li.querySelector("details"); if (menu) menu.open = false;
    const card = [...li.childNodes];
    const gone = el("div", { class: "todo-gone", "data-hold-live": "" }, [el("span", { text: words + ": " + i.title + ". " }),
      el("button", { type: "button", class: "control quiet small", text: "Undo", on: { click: () => I.instant({
        apply: () => li.replaceChildren(...card), revert: () => li.replaceChildren(gone),
        send: () => I.api("/api/home/triage", { restore: i.key }) }) } })]);
    I.instant({ apply: () => li.replaceChildren(gone), revert: () => li.replaceChildren(...card),
      send: () => I.api("/api/home/triage", Object.assign({ key: i.key, sig: i.sig, why }, extra || {})) });
    setTimeout(() => { if (li.isConnected && li.contains(gone)) li.remove(); }, 8000);
  }

  function card(i) {
    const li = el("li", { class: "todo-item" });
    const more = el("details", { class: "todo-more" }, [el("summary", { "aria-label": "Put away: " + i.title, title: "Done, snooze, or not yours", text: "⋯" }),
      el("div", { class: "todo-more-list" }, [
        ["Done", "done"], ["Snooze until tomorrow", "snooze", { for: "day" }], ["Snooze for a week", "snooze", { for: "week" }], ["Not mine", "not_mine"],
      ].map(([t, why, extra]) => el("button", { type: "button", text: t, on: { click: () => putAway(i, why, extra, li) } })))]);
    li.append(el("a", { class: "todo-card" + (i.urgent ? " urgent" : ""), href: i.href || "#" }, [
      el("span", { class: "todo-area area-" + i.area }, [AREA[i.area] || "", i.new ? el("span", { class: "fresh-tag", text: "New" }) : null]),
      el("strong", { class: "todo-title", text: i.title }),
      i.detail ? el("span", { class: "todo-detail", text: i.detail }) : null,
      i.due ? el("span", { class: "todo-due", text: "Due " + day(i.due) }) : null,
    ]), more);
    return li;
  }

  function today(d) {
    const date = new Date(d.today + "T12:00:00").toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" });
    const dueToday = d.items.filter((i) => i.due && i.due <= d.today).length;
    const urgent = d.items.filter((i) => i.urgent).length;
    const bits = [];
    if (dueToday) bits.push(el("span", { class: "today-chip is-due", text: dueToday + " due today" + (d.items.some((i) => i.due && i.due < d.today) ? " or before" : "") }));
    if (urgent) bits.push(el("span", { class: "today-chip is-urgent", text: urgent + " need you soon" }));
    if (!bits.length) bits.push(el("span", { class: "today-chip", text: d.items.length ? d.items.length + " waiting, nothing due today" : "Nothing waiting" }));
    return el("div", { class: "today-strip" }, [el("span", { class: "today-date", text: date }), ...bits]);
  }

  function pins(d) {
    if (!(d.pins || []).length) return null;
    return el("nav", { class: "home-pins", "aria-label": "Pinned" }, [el("span", { class: "fine muted", text: "Pinned" }),
      ...d.pins.map((p) => el("a", { class: "pin", href: p.href, text: p.text }))]);
  }

  function news(d) {
    if (!d.news || (d.guide && !guideGone)) return null;   // first visit: the guide says enough
    const box = el("section", { class: "home-news", "aria-labelledby": "newsH" }, [
      el("div", { class: "news-head" }, [el("h2", { id: "newsH", class: "home-h", text: "New in Insights" }),
        el("button", { type: "button", class: "control quiet small", text: "Got it", on: { click: () => { box.remove(); I.api("/api/home/news", { sig: d.news.sig }).catch(() => {}); } } })]),
      el("ul", { class: "plain news-list" }, d.news.entries.map((e) => el("li", {}, [el("strong", { text: e.title }), e.text ? " · " + e.text : ""]))),
    ]);
    return box;
  }

  function putAwayList(d) {
    if (!(d.put_away || []).length) return null;
    const why = { done: "done", snooze: "snoozed", not_mine: "not yours" };
    return el("details", { class: "home-away" }, [el("summary", { text: d.put_away.length + " put away" }),
      el("ul", { class: "plain" }, d.put_away.map((i) => el("li", {}, [el("a", { href: i.href, text: i.title }),
        el("span", { class: "muted", text: " · " + (why[i.away.why] || "") + (i.away.until ? " until " + day(i.away.until) : "") + " " }),
        el("button", { type: "button", class: "control quiet small", text: "Bring back", on: { click: (e) => { const row = e.target.closest("li"), at = row.nextSibling, list = row.parentNode;
          I.instant({ apply: () => row.remove(), revert: () => list.insertBefore(row, at), send: () => I.api("/api/home/triage", { restore: i.key }), after: fresh }); } } })])))]);
  }

  let shown = null;
  // A card marked New stays New for this visit, even after a quiet refresh
  // has recorded it as seen.
  function keepNew(d) {
    const was = new Set(shown ? shown.items.filter((i) => i.new).map((i) => i.sig) : []);
    d.items.forEach((i) => { if (was.has(i.sig)) i.new = true; });
    return d;
  }

  function draw(d) {
    shown = d;
    const items = d.items;
    const waiting = el("section", { class: "home-waiting", "aria-labelledby": "waitingH" }, [
      el("h2", { id: "waitingH", class: "home-h", text: items.length ? "Waiting for you" : "All clear" }),
      items.length ? el("ul", { class: "plain todo-cards" }, items.map(card)) : el("div", { class: "empty-state" }, [
        el("span", { class: "empty-mark", "aria-hidden": "true", text: "✓" }),
        el("p", { text: d.me.student ? "When a teacher, an advisor or a counselor needs something from you, it shows up here." : "Nothing needs you right now. Requests to approve, plans to fill in and letters to write show up here as they come in." }),
      ]),
      putAwayList(d),
    ]);
    const tools = el("section", { class: "home-tools", "aria-labelledby": "toolsH" }, [
      el("h2", { id: "toolsH", class: "home-h", text: "Open" }),
      el("ul", { class: "plain tool-grid" }, d.tools.map((t) => el("li", {}, el("a", { class: "tool tool-" + t.key, href: t.href }, [
        el("strong", { text: t.title }), el("span", { text: t.text }),
      ])))),
    ]);
    const settings = el("p", { class: "home-settings fine" }, ["Email, guides, colours and text size: ", el("a", { href: "/me", text: "Your settings" }),
      ". Press ", el("kbd", { text: /Mac|iPhone|iPad/.test(navigator.platform || "") ? "⌘K" : "Ctrl K" }), " to jump anywhere."]);
    view.replaceChildren(...[today(d), pins(d), news(d), d.guide && !guideGone ? guide(d) : null, waiting, tools, settings].filter(Boolean));
    $("loading").hidden = true;
    view.hidden = false;
  }

  // A first-visit guide: three lines on how Insights works for this person.
  let guideGone = false;
  function guide(d) {
    const lines = d.me.student ? [
      ["Anything a teacher, advisor or counselor needs from you", " shows up under Waiting for you."],
      ["Requests", ": plan an absence ahead of time, or book a time for a test with accommodations."],
      ["Your 4-year plan", ": see your credits, plan next year, and send it to your advisor to approve."],
    ] : [
      ["Waiting for you", " lists what needs you now: absences to approve, test times, work recovery, letters. Each one links straight to it."],
      ["You hear about something new once", ", as a Canvas message, and in a summary email when something's new or due soon. Choose how often in Your settings (your initials, top right)."],
      ["Find a student or page", " with the box at the top (or Ctrl+K): it goes anywhere you can."],
    ];
    const box = el("section", { class: "home-guide", "aria-labelledby": "guideH" }, [
      el("h2", { id: "guideH", class: "home-h", text: "New to Insights?" }),
      el("ul", {}, lines.map(([b, rest]) => el("li", {}, [el("strong", { text: b }), rest]))),
      el("button", { type: "button", class: "control", text: "Got it", on: { click: () => {
        guideGone = true; box.remove();
        I.api("/api/home/guide", {}).catch(() => {});
      } } }),
    ]);
    return box;
  }

  // Then, quietly, check what teachers approved against Canvas (watch.py); if
  // anything changed, Home is redrawn with it.
  function watch(d) {
    if (!d || d.me.student) return;
    I.api("/api/watch/check", {}).then((o) => { if (o && o.flagged) I.api("/api/home").then((d) => draw(keepNew(d))).catch(() => {}); }).catch(() => {});
    // And for advisors and whoever watches attendance, a fresh read of
    // Blackbaud's attendance list when the last one is a few hours old.
    if (d.workload) I.api("/api/workload/read", { if_stale: true }).catch(() => {});
    if (d.attendance) {
      I.api("/api/class-attendance/refresh", {}).then((o) => { if (o && o.read && o.new) I.api("/api/home").then((d) => draw(keepNew(d))).catch(() => {}); }).catch(() => {});
    }
    // And, for the people who run Courses & rosters, whether Blackbaud's
    // class rosters changed since the last compare (rosters.py).
    if ((d.tools || []).some((t) => t.key === "blackbaud")) {
      I.api("/api/rosters/check", {}).then((o) => { if (o && o.flagged) I.api("/api/home").then((d) => draw(keepNew(d))).catch(() => {}); }).catch(() => {});
    }
  }

  // While Home is open, what's waiting keeps itself current.
  I.live(async () => {
    const d = keepNew(await I.api("/api/home", undefined, { quiet: true }));
    if (JSON.stringify(d.items) !== JSON.stringify(shown && shown.items) || JSON.stringify(d.put_away) !== JSON.stringify(shown && shown.put_away)) I.keepScroll(() => draw(d));
  });

  I.cached("/api/home", 20000, (d) => draw(keepNew(d))).then((d) => { draw(d); watch(d); })
    .catch((e) => { $("status").textContent = e.message; $("status").className = "status error"; });
})();
