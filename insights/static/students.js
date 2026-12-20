// Students: find a student, then see them at a glance across Insights.
(function () {
  "use strict";

  const I = window.Insights;
  const { el, status, plural, day } = I;
  const $ = (id) => document.getElementById(id);
  const view = $("view");
  const SCHOOL = $("kicker").textContent;
  const state = { q: "", year: "", mine: null };
  let list = null;
  let seq = 0;

  function setHead(t, k) { $("title").textContent = t; $("kicker").textContent = k || SCHOOL; }

  function drawList() {
    setHead("Students", list.all ? "Every current student" : "Students you work with in Insights");
    if (state.mine === null) state.mine = list.advising && !list.all ? false : list.advising;
    const q = el("input", { type: "search", placeholder: "Find a student", "aria-label": "Find a student", value: state.q });
    const years = [...new Set(list.students.map((s) => s.class_of).filter(Boolean))].sort();
    const year = el("select", { "aria-label": "Class of" }, [el("option", { value: "", text: "All classes" }), ...years.map((y) => el("option", { value: String(y), text: "Class of " + y }))]);
    year.value = state.year;
    const mine = list.advising ? el("label", { class: "check" }, [el("input", { type: "checkbox", checked: state.mine, on: { change: (e) => { state.mine = e.target.checked; draw(); } } }), " My advisees"]) : null;
    const box = el("div");
    const draw = () => {
      state.q = q.value; state.year = year.value;
      const t = state.q.trim().toLowerCase();
      const rows = list.students.filter((s) => (!t || (s.name || "").toLowerCase().includes(t) || (s.email || "").toLowerCase().includes(t))
        && (!state.year || String(s.class_of) === state.year) && (!state.mine || s.mine));
      box.replaceChildren(el("p", { class: "req-count", text: plural(rows.length, "student") }),
        rows.length ? el("ul", { class: "plain student-list" }, rows.slice(0, 300).map((s) => el("li", {}, el("a", { href: "#" + s.id }, [
          el("strong", { text: s.name || "Student " + s.id }), s.class_of ? el("span", { class: "muted", text: " · " + s.class_of }) : null,
          s.mine ? el("span", { class: "kind-tag", text: "Advisee" }) : null])))) : el("p", { class: "empty", text: list.students.length ? "Nobody matches." : "No students yet. Students you work with through Insights show up here." }));
    };
    q.addEventListener("input", draw); year.addEventListener("change", draw);
    view.replaceChildren(el("section", { class: "sheet" }, [el("div", { class: "tools req-tools" }, [el("div", { class: "search" }, q), years.length > 1 ? year : null, mine]), box]));
    draw();
    q.focus();
  }

  function row(r) {
    const main = [el("span", {}, [r.href ? el("a", { href: r.href, class: "pr-text", text: r.text }) : el("span", { class: "pr-text", text: r.text }),
      r.new ? el("span", { class: "fresh-tag", text: "New" }) : null]), r.detail ? el("span", { class: "muted small", text: r.detail }) : null];
    if (r.answers && r.answers.length) {
      main.push(el("details", { class: "pr-answers" }, [el("summary", { text: "Read the answers" }),
        el("dl", { class: "answers" }, r.answers.flatMap((a) => [el("dt", { text: a.label }), el("dd", {}, a.value ? el("p", { class: "answer-text", text: a.value }) : el("p", { class: "muted", text: "No answer" }))]))]));
    }
    return el("li", { class: "pr-row" }, [el("div", { class: "todo-main" }, main),
      el("div", { class: "pr-side" }, [r.state ? el("span", { class: "state" + (r.hot ? " st-waiting" : ""), text: r.state.charAt(0).toUpperCase() + r.state.slice(1) }) : null,
        r.when ? el("span", { class: "muted small", text: day(r.when) }) : null])]);
  }

  async function drawProfile(id, mine) {
    view.replaceChildren(status("", "Loading…"));
    let d;
    try { d = await I.cached("/api/students/" + encodeURIComponent(id), 30000); } catch (e) { if (mine === seq) view.replaceChildren(status("error", e.message)); return; }
    if (mine !== seq) return;
    const s = d.student;
    setHead(s.name || "Student " + s.id, [s.class_of ? "Class of " + s.class_of : "", s.advisor ? (s.advisors > 1 ? "Advisors: " : "Advisor: ") + s.advisor : "", d.you === "advisor" ? "Your advisee" : ""].filter(Boolean).join(" · ") || SCHOOL);
    const parts = [el("p", { class: "back" }, el("a", { href: "#", text: "← Students" }))];
    if (d.classes.length) parts.push(el("div", { class: "pr-classes" }, [el("span", { class: "muted small", text: "Now taking" }), ...d.classes.map((c) => el("span", { class: "chip", text: c.name }))]));
    const fresh = d.sections.reduce((n, sec) => n + sec.rows.filter((r) => r.new).length, 0);
    if (d.last_seen && fresh) parts.push(el("p", { class: "since-note" }, [el("span", { class: "fresh-tag", text: "New" }),
      " " + I.plural(fresh, "thing") + " since you last looked, " + day(d.last_seen) + "."]));
    if (d.links.length) parts.push(el("p", { class: "pr-links" }, d.links.map((l) => el("a", { class: "control", href: l.href, text: l.text }))));
    if (window.TermStrip) parts.push(window.TermStrip.section(id));
    parts.push(el("div", { class: "pr-grid" }, d.sections.map((sec) => el("section", { class: "sheet pad pr-sec pr-" + sec.key }, [
      el("h2", { class: "sheet-h" }, sec.href ? el("a", { href: sec.href, text: sec.title }) : sec.title),
      sec.note ? el("p", { class: "fine", text: sec.note }) : null,
      sec.rows.length ? el("ul", { class: "plain pr-rows" }, sec.rows.map(row)) : el("p", { class: "muted", text: sec.empty })]))));
    if (!d.sections.length) parts.push(el("p", { class: "muted", text: "Nothing in Insights about this student yet." }));
    view.replaceChildren(...parts);
  }

  async function route() {
    const mine = ++seq;
    const h = location.hash.slice(1);
    $("loading").hidden = true; view.hidden = false;
    if (/^\d+$/.test(h)) return drawProfile(h, mine);
    if (!list) {
      try { list = await I.cached("/api/students", 60000); } catch (e) { view.replaceChildren(status("error", e.message)); return; }
      if (mine !== seq) return;
    }
    drawList();
  }

  window.addEventListener("hashchange", route);
  route();
})();
