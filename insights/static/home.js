// Home: what's waiting for this person, then the parts of Insights they use.
(function () {
  "use strict";

  const I = window.Insights;
  const { el, status, day } = I;
  const $ = (id) => document.getElementById(id);
  const view = $("view");

  const AREA = { setup_course: "Course setup", rollover: "Course rollover", attendance: "Class attendance", setup: "Setup", canvas: "Canvas tools", transitions: "Arrivals & exits", requests: "Requests", recovery: "Work recovery", counseling: "College counseling", eap: "Academic support", evals: "Course evaluations", planner: "4-year plan" };

  function draw(d) {
    const items = d.items;
    const waiting = el("section", { class: "home-waiting", "aria-labelledby": "waitingH" }, [
      el("h2", { id: "waitingH", class: "home-h", text: items.length ? "Waiting for you" : "Nothing waiting for you" }),
      items.length ? el("ul", { class: "plain todo-cards" }, items.map((i) => el("li", {}, el("a", { class: "todo-card" + (i.urgent ? " urgent" : ""), href: i.href }, [
        el("span", { class: "todo-area area-" + i.area, text: AREA[i.area] || "" }),
        el("strong", { class: "todo-title", text: i.title }),
        i.detail ? el("span", { class: "todo-detail", text: i.detail }) : null,
        i.due ? el("span", { class: "todo-due", text: "Due " + day(i.due) }) : null,
      ])))) : el("p", { class: "muted", text: d.me.student ? "When a teacher, an advisor or a counselor needs something from you, it shows up here." : "Requests to approve, plans to fill in and letters to write show up here as they come in." }),
    ]);
    const tools = el("section", { class: "home-tools", "aria-labelledby": "toolsH" }, [
      el("h2", { id: "toolsH", class: "home-h", text: "Open" }),
      el("ul", { class: "plain tool-grid" }, d.tools.map((t) => el("li", {}, el("a", { class: "tool tool-" + t.key, href: t.href }, [
        el("strong", { text: t.title }), el("span", { text: t.text }),
      ])))),
    ]);
    view.replaceChildren(...[d.guide && !guideGone ? guide(d) : null, waiting, tools, d.summary ? summaryChoice(d.summary) : null, guidesChoice()].filter(Boolean));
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
      ["You hear about something new once", ", as a Canvas message, and in a summary email when something's new or due soon. Choose how often at the bottom of this page."],
      ["Find a student", " with the search box at the top to see what Insights has about them that involves you."],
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

  // Step-by-step guides on involved pages (guides.js): on or off, for this person.
  function guidesChoice() {
    const box = el("input", { type: "checkbox", id: "guidesPick" });
    const msg = el("span", { class: "status", role: "status" });
    I.api("/api/guides").then((p) => { box.checked = p.on; }).catch(() => {});
    box.addEventListener("change", async () => {
      msg.textContent = "Saving…"; msg.className = "status";
      try { await I.api("/api/guides", { on: box.checked }); msg.textContent = "Saved."; msg.className = "status ok"; }
      catch (e) { msg.textContent = e.message; msg.className = "status error"; }
    });
    const again = el("button", { type: "button", class: "control quiet small", text: "Show every guide again", on: { click: async () => {
      try { await I.api("/api/guides", { on: true, again: true }); box.checked = true; msg.textContent = "Guides will start again on each page."; msg.className = "status ok"; }
      catch (e) { msg.textContent = e.message; msg.className = "status error"; }
    } } });
    return el("section", { class: "home-summary" }, [el("label", { class: "check", for: "guidesPick" }, [box,
      " Step-by-step guides the first time you open an involved page (scheduling, rosters, plans…)"]), " ", again, " ", msg]);
  }

  function summaryChoice(current) {
    const sel = el("select", { id: "summaryPick" }, [["daily", "When something's new or due soon, and Mondays"], ["weekly", "Mondays only"], ["off", "Never"]]
      .map(([v, t]) => el("option", { value: v, text: t })));
    sel.value = current;
    const msg = el("span", { class: "status", role: "status" });
    sel.addEventListener("change", async () => {
      msg.textContent = "Saving…"; msg.className = "status";
      try { await I.api("/api/home/summary", { digest: sel.value }); msg.textContent = "Saved."; msg.className = "status ok"; }
      catch (e) { msg.textContent = e.message; msg.className = "status error"; }
    });
    return el("section", { class: "home-summary" }, [el("label", { for: "summaryPick", text: "Summary email of what's waiting for you: " }), sel, " ", msg]);
  }

  // Then, quietly, check what teachers approved against Canvas (watch.py); if
  // anything changed, Home is redrawn with it.
  function watch(d) {
    if (!d || d.me.student) return;
    I.api("/api/watch/check", {}).then((o) => { if (o && o.flagged) I.api("/api/home").then(draw).catch(() => {}); }).catch(() => {});
    // And for advisors and whoever watches attendance, a fresh read of
    // Blackbaud's attendance list when the last one is a few hours old.
    if (d.workload) I.api("/api/workload/read", { if_stale: true }).catch(() => {});
    if (d.attendance) {
      I.api("/api/class-attendance/refresh", {}).then((o) => { if (o && o.read && o.new) I.api("/api/home").then(draw).catch(() => {}); }).catch(() => {});
    }
    // And, for the people who run Courses & rosters, whether Blackbaud's
    // class rosters changed since the last compare (rosters.py).
    if ((d.tools || []).some((t) => t.key === "blackbaud")) {
      I.api("/api/rosters/check", {}).then((o) => { if (o && o.flagged) I.api("/api/home").then(draw).catch(() => {}); }).catch(() => {});
    }
  }

  I.cached("/api/home", 20000, draw).then((d) => { draw(d); watch(d); })
    .catch((e) => { $("status").textContent = e.message; $("status").className = "status error"; });
})();
