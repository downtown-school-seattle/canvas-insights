// What's expected, inside Canvas's assignment page (expected.py).
//
// Students: the card (about how long, how much is enough, what done looks
// like, what to skip, an example, what the assignment's instruction words
// mean) and a private "how much is enough?" question for the teacher.
// Teachers, on the Edit page: the card's fields, a second look at words like
// "everything", the school's meanings with a way to change them for the
// course, and what's coming up in the course. On the assignment page itself,
// teachers see the card as students do.
//
// Also sizes the frame for the whole page (the AI use disclosure is below).
(function () {
  "use strict";

  const I = window.Insights;
  const { el, api } = I;
  const wrap = document.getElementById("placement");
  const root = document.getElementById("wx");
  const aidRoot = document.getElementById("aid");

  // Canvas listens for this to size the frame around its content.
  let lastH = -1;
  function resize() {
    const any = [root, aidRoot].some((r) => r && r.childElementCount);
    const h = any ? Math.ceil(wrap.getBoundingClientRect().height) + 24 : 0;
    if (h === lastH || window.parent === window) return;
    lastH = h;
    window.parent.postMessage(JSON.stringify({ subject: "lti.frameResize", height: h }), "*");
  }
  I.placementResize = resize;
  if (window.ResizeObserver) new ResizeObserver(resize).observe(wrap);

  if (!root.dataset.on || (root.dataset.unsaved && !(root.dataset.role === "teacher" && root.dataset.edit))) { root.replaceChildren(); resize(); return; }
  if (root.dataset.unsaved) { resize(); return; }

  const cid = root.dataset.cid, aid = root.dataset.aid;
  const path = "/api/expected/" + cid + "/" + aid;

  const duration = (n) => {
    if (!n) return "";
    const h = Math.floor(n / 60), m = n % 60;
    return (h ? h + (h === 1 ? " hour" : " hours") : "") + (h && m ? " " : "") + (m ? m + (m === 1 ? " minute" : " minutes") : "");
  };
  const isLink = (s) => /^https?:\/\/\S+$/i.test(s || "");

  // --- The card, as students see it ---------------------------------------------------------
  function card(d, opts) {
    const c = d.card || {};
    const figs = [];
    if (c.minutes) figs.push(el("div", { class: "wx-fig" }, [el("span", { class: "wx-l", text: "About how long" }),
      el("span", { class: "wx-v", text: duration(c.minutes) }),
      c.stop_after ? el("span", { class: "wx-s", text: "If you pass " + duration(c.stop_after) + ", stop and bring what you have." }) : null]));
    if (c.enough) figs.push(el("div", { class: "wx-fig" }, [el("span", { class: "wx-l", text: "How much is enough" }), el("span", { class: "wx-v", text: c.enough })]));
    const rows = [["Done looks like", c.done], ["You can skip", c.skip]].filter(([, v]) => v);
    const example = c.example ? (isLink(c.example) ? el("a", { href: c.example, target: "_blank", rel: "noopener noreferrer", text: "Open the example" }) : el("span", { text: c.example })) : null;
    const words = (d.words || []).map((w) => el("p", {}, [el("strong", { text: w.word }), ": " + w.meaning]));
    Object.entries(c.notes || {}).forEach(([w, m]) => words.push(el("p", {}, [el("strong", { text: w.charAt(0).toUpperCase() + w.slice(1) }), ": here it means " + m + "."])));
    const answers = c.answers || [];
    if (!figs.length && !rows.length && !example && !words.length && !answers.length) return null;
    return el("section", { class: "wx-card" }, [
      el("div", { class: "wx-head" }, [el("h2", { class: "wx-h", text: "What's expected" }), c.by ? el("span", { class: "wx-by", text: "From " + c.by }) : null]),
      figs.length ? el("div", { class: "wx-figs" }, figs) : null,
      rows.length || example ? el("dl", { class: "wx-rows" }, [...rows.flatMap(([k, v]) => [el("dt", { text: k }), el("dd", { text: v })]),
        ...(example ? [el("dt", { text: "An example" }), el("dd", {}, [example])] : [])]) : null,
      words.length ? el("div", { class: "wx-words" }, [el("p", { class: "wx-l", text: "Words in this assignment" }), ...words]) : null,
      answers.length ? el("div", { class: "wx-answers" }, [el("p", { class: "wx-l", text: "Answered for everyone (" + answers.length + ")" }),
        ...answers.map((x) => el("p", {}, [el("strong", { text: x.q }), " " + x.a]))]) : null,
      opts && opts.foot ? opts.foot : null,
    ]);
  }

  // --- Students ------------------------------------------------------------------------------
  function student(d) {
    const mine = d.mine || [];
    const askBox = el("div", { class: "wx-ask" });
    const openAsk = () => { askBox.replaceChildren(askForm(d, (q, to) => { d.mine = [...mine, q]; d.sent = to; student(d); })); askBox.querySelector("input").focus(); resize(); };
    const askBtn = el("button", { type: "button", class: "control", text: "Ask: how much is enough?", on: { click: openAsk } });
    const foot = el("div", { class: "wx-foot" }, [askBtn, el("span", { class: "hint", text: "Only your teacher sees your question." })]);
    const yours = mine.length ? el("div", { class: "wx-mine" }, [el("p", { class: "wx-l", text: "Your questions" }),
      ...mine.map((q) => el("div", { class: "wx-q" }, [
        el("p", {}, [el("strong", { text: q.label }), q.note ? " “" + q.note + "”" : ""]),
        q.answer ? el("p", { class: "wx-a" }, [el("span", { class: "wx-l", text: q.answered_by + " answered: " }), q.answer])
          : el("p", { class: "hint", text: "Waiting for an answer." })]))]) : null;
    const sent = d.sent ? el("p", { class: "status ok", role: "status", text: "Sent to " + d.sent + "." }) : null;
    if (d.empty) {
      root.replaceChildren(el("div", { class: "wx-quiet" }, [el("span", { class: "hint", text: "Not sure how much is enough? " }),
        el("button", { type: "button", class: "control quiet small", text: "Ask your teacher privately", on: { click: openAsk } })]), askBox, yours, sent);
    } else {
      root.replaceChildren(card(d, { foot }) || el("div", { class: "wx-quiet" }, [foot]), askBox, yours, sent);
    }
    resize();
  }

  function askForm(d, done) {
    let kind = "";
    const status = el("p", { class: "status", role: "status" });
    const note = el("textarea", { id: "wxNote", rows: "2", maxlength: "500" });
    const send = el("button", { type: "submit", class: "control primary", text: "Send" });
    const f = el("form", { class: "wx-form", novalidate: "" }, [
      el("fieldset", { class: "wx-kinds" }, [el("legend", { text: "What would help?" }),
        ...Object.entries(d.kinds || {}).map(([k, label]) => el("label", { class: "check wx-kind" }, [
          el("input", { type: "radio", name: "wxKind", value: k, on: { change: () => { kind = k; } } }), el("span", { text: label })]))]),
      el("div", { class: "field" }, [el("label", { for: "wxNote", text: "Anything else? (optional)" }), note]),
      el("div", { class: "aid-actions" }, [send, el("button", { type: "button", class: "control quiet", text: "Cancel", on: { click: () => { f.remove(); resize(); } } }), status]),
    ]);
    f.addEventListener("submit", async (e) => {
      e.preventDefault();
      if (!kind) { status.textContent = "Choose what would help."; status.className = "status error"; return; }
      send.disabled = true; status.textContent = "Sending…"; status.className = "status";
      try { const out = await api(path + "/ask", { kind, note: note.value }); done(out.question, out.to); }
      catch (err) { status.textContent = err.message; status.className = "status error"; send.disabled = false; resize(); }
    });
    return f;
  }

  // --- Teachers ------------------------------------------------------------------------------
  function teacherView(d) {
    const c = card(d, { foot: el("p", { class: "hint wx-foot", text: "This is what students see. Change it at the bottom of this assignment's Edit page." }) });
    root.replaceChildren(c || el("p", { class: "hint wx-quiet", text: "No What's expected card on this assignment yet. Add one at the bottom of its Edit page." }));
    if (!d.students_on && c) root.append(el("p", { class: "hint", text: "Students don't see it yet: the school hasn't switched it on for students." }));
    resize();
  }

  function teacherEdit(d) {
    const c = d.card || {};
    const status = el("p", { class: "status", role: "status" });
    const num = (id, v) => el("input", { type: "number", id, min: "0", max: "600", step: "5", value: v || "", class: "wx-num" });
    const text = (id, v, max, ph) => el("input", { type: "text", id, maxlength: String(max), value: v || "", placeholder: ph || "" });
    const minutes = num("wxMin", c.minutes), stop = num("wxStop", c.stop_after);
    const enough = text("wxEnough", c.enough, 160, "e.g. 1–2 notes a page");
    const doneBox = el("textarea", { id: "wxDone", rows: "2", maxlength: "600", placeholder: "e.g. A note in the margin for each page with something that stood out" }, c.done || "");
    const skip = text("wxSkip", c.skip, 300, "e.g. The title pages");
    const example = text("wxEx", c.example, 300, "A link, or where to find one");
    const field = (id, label, input, hint) => el("div", { class: "field" }, [el("label", { for: id, text: label }), input, hint ? el("p", { class: "hint", text: hint }) : null]);
    const save = el("button", { type: "submit", class: "control primary", text: "Save" });
    const form = el("form", { class: "wx-edit", novalidate: "" }, [
      el("div", { class: "wx-grid" }, [
        field("wxMin", "About how long (minutes)", minutes, "The one that helps most."),
        field("wxStop", "Stop after (minutes, optional)", stop, "“If you pass this, stop and bring what you have.”"),
        field("wxEnough", "How much is enough", enough),
        field("wxSkip", "You can skip", skip),
      ]),
      field("wxDone", "Done looks like", doneBox),
      field("wxEx", "An example (optional)", example),
      el("div", { class: "aid-actions" }, [save, status]),
    ]);
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      save.disabled = true; status.textContent = "Saving…"; status.className = "status";
      try {
        const out = await api(path, { minutes: minutes.value, stop_after: stop.value, enough: enough.value, done: doneBox.value,
          skip: skip.value, example: example.value, name: d.name || "" });
        d.card = out.card; status.textContent = "Saved."; status.className = "status ok";
        preview.replaceChildren(card(d) || el("p", { class: "hint", text: "Nothing to show yet." }));
      } catch (err) { status.textContent = err.message; status.className = "status error"; }
      save.disabled = false; resize();
    });

    const preview = el("div", { class: "wx-preview-body" }, [card(d) || el("p", { class: "hint", text: "Nothing to show yet." })]);

    root.replaceChildren(el("section", { class: "wx-card wx-teacher" }, [
      el("div", { class: "wx-head" }, [el("h2", { class: "wx-h", text: "What's expected" })]),
      el("p", { class: "hint", text: "A short card under the assignment that says what's often left unsaid. Every box is optional." }),
      d.students_on ? null : el("p", { class: "aid-note", text: "Students don't see this card yet: the school hasn't switched it on for students. You can fill it in now." }),
      form,
      looks(d),
      words(d),
      d.support_count ? el("p", { class: "wx-support" }, [el("strong", { text: I.plural(d.support_count, "student") }),
        (d.support_count === 1 ? " in this class has" : " in this class have") + " clear, explicit directions among their supports. This card is for them most of all. (Only you see this.)"]) : null,
      d.open_questions ? el("p", { class: "wx-support", text: I.plural(d.open_questions, "student question") + " about this assignment " + (d.open_questions === 1 ? "is" : "are") + " waiting. Answer from Home in Insights." }) : null,
      comingUp(d),
      el("details", { class: "wx-preview" }, [el("summary", { text: "What students see" }), preview]),
    ]));
    root.querySelectorAll("details").forEach((x) => x.addEventListener("toggle", resize));
    resize();
  }

  function looks(d) {
    const list = d.second_looks || [];
    if (!list.length) return null;
    return el("div", { class: "wx-looks" }, [el("h3", { class: "wx-h3", text: "Worth a look" }),
      el("p", { class: "hint", text: "From the assignment as last saved. Only you see this." }),
      ...list.map((x) => {
        const s = x.sentence, i = s.toLowerCase().indexOf(x.word);
        const quote = i < 0 ? el("q", { text: s }) : el("q", {}, [s.slice(0, i), el("mark", { text: s.slice(i, i + x.word.length) }), s.slice(i + x.word.length)]);
        const meant = el("input", { type: "text", maxlength: "200", "aria-label": "What you meant by “" + x.word + "”", placeholder: "What you meant, e.g. whatever stands out to you" });
        const row = el("div", { class: "wx-look" }, [
          el("p", {}, [quote, " Did you mean “" + x.word + "” literally?"]),
          el("div", { class: "wx-look-act" }, [meant,
            el("button", { type: "button", class: "control small", text: "Add to the card", on: { click: () => answer(x.word, { meaning: meant.value }) } }),
            el("button", { type: "button", class: "control quiet small", text: "I meant it literally", on: { click: () => answer(x.word, { literal: true }) } })]),
        ]);
        async function answer(w, body) {
          if (!body.literal && !body.meaning.trim()) { meant.focus(); return; }
          try { const out = await api(path + "/word", { word: w, ...body }); d.card = out.card; d.second_looks = list.filter((y) => y.word !== w); teacherEdit(d); }
          catch (err) { I.toast(err.message, { kind: "error" }); }
        }
        return row;
      })]);
  }

  function words(d) {
    const list = d.words || [];
    if (!list.length) return null;
    return el("div", { class: "wx-wordlist" }, [el("h3", { class: "wx-h3", text: "Words with a school meaning" }),
      el("p", { class: "hint", text: "Students see these meanings on the card. Change one for this course if you use it differently." }),
      ...list.map((w) => {
        const box = el("div", { class: "wx-word" });
        const show = () => box.replaceChildren(el("p", {}, [el("strong", { text: w.word }), ": " + w.meaning, w.course ? el("span", { class: "hint", text: " (changed for this course)" }) : null]),
          el("button", { type: "button", class: "control quiet small", text: "Change for this course", on: { click: edit } }));
        const edit = () => {
          const t = el("textarea", { rows: "2", maxlength: "300", "aria-label": "What “" + w.word + "” means in this course" }, w.meaning);
          const put = async (meaning) => {
            try { const out = await api(path + "/meaning", { word: w.word, meaning }); Object.assign(w, out.words[0] || {}); show(); resize(); }
            catch (err) { I.toast(err.message, { kind: "error" }); }
          };
          box.replaceChildren(el("p", {}, [el("strong", { text: w.word })]), t, el("div", { class: "wx-look-act" }, [
            el("button", { type: "button", class: "control small", text: "Save", on: { click: () => put(t.value) } }),
            w.course ? el("button", { type: "button", class: "control quiet small", text: "Use the school's meaning", on: { click: () => put("") } }) : null,
            el("button", { type: "button", class: "control quiet small", text: "Cancel", on: { click: () => { show(); resize(); } } })]));
          t.focus(); resize();
        };
        show();
        return box;
      })]);
  }

  function comingUp(d) {
    const list = (d.coming_up || []).filter((a) => !a.this);
    if (!list.length) return null;
    const words = { ready: "Card ready", no_time: "No time yet", none: "No card" };
    return el("div", { class: "wx-coming" }, [el("h3", { class: "wx-h3", text: "Coming up in this course" }),
      el("ul", { class: "plain" }, list.map((a) => el("li", {}, [el("span", { text: a.name }),
        el("span", { class: "wx-state " + a.state, text: words[a.state] })])))]);
  }

  api(path + (root.dataset.edit ? "?edit=1" : "")).then((d) => {
    if (!d.show) { root.replaceChildren(); resize(); return; }
    if (d.role === "teacher") (d.edit ? teacherEdit : teacherView)(d); else student(d);
  }).catch((e) => { root.replaceChildren(el("p", { class: "status error", text: e.message })); resize(); });
})();
