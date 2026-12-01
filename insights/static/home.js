// Home: what's waiting for this person, then the parts of Insights they use.
(function () {
  "use strict";

  const I = window.Insights;
  const { el, status, day } = I;
  const $ = (id) => document.getElementById(id);
  const view = $("view");

  const AREA = { requests: "Requests", recovery: "Work recovery", counseling: "College counseling", eap: "Academic support", evals: "Course evaluations", planner: "4-year plan" };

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
    view.replaceChildren(waiting, tools);
    $("loading").hidden = true;
    view.hidden = false;
  }

  I.cached("/api/home", 20000, draw).then(draw)
    .catch((e) => { $("status").textContent = e.message; $("status").className = "status error"; });
})();
