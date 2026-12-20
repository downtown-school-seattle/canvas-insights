// Course setup: the school's checklist for getting this course ready, as
// the first tab of Insights in the course. Insights checks what it can in
// Canvas; the teacher ticks the rest.
(function () {
  "use strict";

  const I = window.Insights;
  const { el, api } = I;
  const tab = document.getElementById("tab-setup");
  const panel = document.getElementById("panel-setup");
  const cid = document.getElementById("app").dataset.courseId;
  let first = true, wasDone = null;

  function label(p) {
    tab.textContent = "Setup" + (p.done < p.total ? " (" + (p.total - p.done) + " left)" : " ✓");
  }

  function draw(p) {
    label(p);
    const doneNow = p.done >= p.total;
    const cheer = wasDone === false && doneNow;   // just finished, while watching
    wasDone = doneNow;
    const pct = p.total ? Math.round((100 * p.done) / p.total) : 100;
    const bar = el("div", { class: "cs-bar", role: "progressbar", "aria-label": "Setup progress", "aria-valuemin": "0", "aria-valuemax": String(p.total), "aria-valuenow": String(p.done) }, el("span"));
    bar.firstChild.style.width = pct + "%";
    const again = el("button", { type: "button", class: "control", text: "Check again", on: { click: () => load(true) } });
    const due = p.due ? new Date(p.due + "T12:00:00").toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" }) : "";
    panel.replaceChildren(
      el("div", { class: "cs-head" }, [
        el("div", { class: cheer ? "cs-cheer" : null }, [el("h2", { text: p.done >= p.total ? (cheer ? "Done: this course is set up 🎉" : "This course is set up") : "Getting this course ready" }),
          el("p", { class: "muted", text: p.done + " of " + p.total + " done" + (due ? " · the school asks for these by " + due : "") + ". Insights checks the marked ones in Canvas itself; tick the rest when they're done." })]),
        again]),
      bar,
      el("ol", { class: "cs-list" }, p.items.map((it) => {
        const box = it.auto ? el("span", { class: "cs-mark " + (it.done ? "is-done" : ""), "aria-hidden": "true", text: it.done ? "✓" : "" })
          : el("input", { type: "checkbox", class: "cs-tick", checked: it.done, "aria-label": it.title + " done", on: { change: async (e) => {
              e.target.disabled = true;
              try { draw(Object.assign(p, await api("/api/course-setup/" + cid + "/tick", { item: it.id, done: e.target.checked }))); }
              catch (err) { e.target.checked = !e.target.checked; e.target.disabled = false; I.toast && I.toast(err.message); }
            } } });
        return el("li", { class: "cs-item" + (it.done ? " done" : "") }, [box,
          el("div", {}, [
            el("p", { class: "cs-title" }, [it.title, it.required === false ? el("span", { class: "kind-tag", text: "Optional" }) : null]),
            it.help ? el("p", { class: "fine", text: it.help }) : null,
            el("p", { class: "fine muted" }, [
              it.auto ? (it.done ? "Found in Canvas: " : "Insights checks: ") + it.check.toLowerCase() : (it.ticked ? "Ticked by " + it.ticked.by : "You tick this one"),
              it.link && !it.done ? " · " : null,
              it.link && !it.done ? el("a", { href: it.link, target: "_top", text: /^https?:/.test(it.link) && !it.link.includes("/courses/" + cid) ? "Read more" : "Do it in Canvas" }) : null,
            ]),
          ])]);
      })));
  }

  async function load(again) {
    try {
      const p = await api("/api/course-setup/" + cid);
      if (!p.on) return;
      tab.hidden = false;
      draw(p);
      if (first && p.focus) tab.click();
      first = false;
      if (again) I.toast && I.toast("Checked Canvas again.");
    } catch (e) {
      if (!first) panel.replaceChildren(el("p", { class: "status error", text: e.message }));
    }
  }
  load(false);
})();
