// Settings' areas: Requests, Student support, Scope & sequence, the
// planner, academic support, college counseling, AI disclosures, and the
// areas that are only a link and a list of people.

import { useId, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Button, plural } from "../../ui/basics";
import { Advisees } from "./Advisees";
import { AutoSave, NumberField, PeopleBlock, Section, Text, TextRows, Tick, copy } from "./kit";

const Open = ({ href, children }: { href: string; children: React.ReactNode }) => <p><a className="u-btn" href={href}>{children}</a></p>;

export function RoleArea({ title, hint, href, text }: { title: string; hint: string; href: string; text: string }) {
  return <Section title={title} hint={hint}><Open href={href}>{text}</Open></Section>;
}

export function EvalsArea() {
  return <Section title="Course evaluations" hint="Questions, terms and results are on the Course evaluations page. Reviewers are the only people who see responses: being a Canvas admin isn't enough, so add yourself below if you review.">
    <Open href="/evals/review">Open course evaluations</Open></Section>;
}

// --- Requests ---------------------------------------------------------------------

export function RequestsArea({ area }: { area: any }) {
  const f = area.fields;
  const [d, setD] = useState(() => ({
    test_minutes: f.test_minutes.value, min_gap_minutes: f.min_gap_minutes.value, booking_notice_hours: f.booking_notice_hours.value,
    absence_lookahead_days: f.absence_lookahead_days.value, requests_keep_days: f.requests_keep_days.value,
    test_time_note: f.test_time_note ? f.test_time_note.value : "", absence_reasons: copy(f.absence_reasons.value) as string[],
    test_start_times: copy(f.test_start_times.value) as { time: string; label: string }[],
  }));
  const set = (patch: any) => setD({ ...d, ...patch });
  // One row per accommodation: its note and sittings travel with it, so renaming keeps them.
  const [accs, setAccs] = useState(() => f.accommodations.value.map((name: string, i: number) => ({
    k: i, name, note: f.accommodation_notes.value[name] || "", blocks: (f.test_blocks.value[name] || []).join(", "),
  })));
  const catalog = area.tag_catalog || { tags: [] };
  // Each chosen tag points at an accommodation row (by its key, so renaming keeps it), or "new".
  const [chosen, setChosen] = useState<Map<string, { key: string; label: string; as: number | "new" }>>(() => new Map((f.accommodation_tags.value || []).map((t: any) => {
    const row = accs.find((a: any) => a.name === t.as);
    return [t.key, { key: t.key, label: t.label, as: row ? row.k : "new" }];
  })));
  const [tagQ, setTagQ] = useState("");
  const known = new Map(catalog.tags.map((t: any) => [t.key, t]));
  const tagRows = [...catalog.tags, ...[...chosen.values()].filter((t) => !known.has(t.key)).map((t) => ({ key: t.key, label: t.label, gone: true }))];
  const named = accs.filter((a: any) => a.name.trim());
  const bestMatch = (label: string) => {
    const l = label.toLowerCase();
    const a = named.find((x: any) => l.includes(x.name.trim().toLowerCase()) || x.name.trim().toLowerCase().includes(l.split(": ").pop()!));
    return a ? a.k : "new";
  };
  const values = useMemo(() => {
    const notes: Record<string, string> = {}, blocks: Record<string, number[]> = {};
    for (const a of accs) {
      const name = a.name.trim();
      if (!name) continue;
      if (a.note.trim()) notes[name] = a.note.trim();
      const mins = a.blocks.split(/[,\s]+/).filter(Boolean).map(Number);
      if (mins.length) blocks[name] = mins;
    }
    const names = accs.map((a: any) => a.name.trim()).filter(Boolean);
    const tagMap = [...chosen.values()].map((t) => {
      const row = t.as === "new" ? null : accs.find((a: any) => a.k === t.as);
      const as = row && row.name.trim() ? row.name.trim() : t.label;
      if (!names.includes(as)) names.push(as);
      return { key: t.key, label: t.label, as };
    });
    return { ...d, accommodations: names, accommodation_tags: tagMap, accommodation_notes: notes, test_blocks: blocks, absence_reasons: d.absence_reasons.map((s) => s.trim()).filter(Boolean) };
  }, [d, accs, chosen]);
  const setAcc = (k: number, patch: any) => setAccs(accs.map((a: any) => (a.k === k ? { ...a, ...patch } : a)));
  const shownTags = tagRows.filter((t: any) => !tagQ || t.label.toLowerCase().includes(tagQ.toLowerCase()))
    .sort((a: any, b: any) => (Number(chosen.has(b.key)) - Number(chosen.has(a.key))) || a.label.localeCompare(b.label));
  const nextK = () => Math.max(-1, ...accs.map((a: any) => a.k)) + 1;
  const ttn = useId();
  return (
    <>
      <Section title="Test accommodations" hint="What students can ask for on an in-class summative. Leave sittings empty for the standard length; one number is one longer sitting, two numbers (like 70, 70) are two sittings on the same day.">
        <div className="list-rows">
          <div className="acc-row head" aria-hidden="true"><span>Accommodation</span><span>Shown to students when they choose it</span><span>Sittings (minutes)</span><span /></div>
          {accs.map((a: any) => <div key={a.k} className="acc-row">
            <input type="text" value={a.name} aria-label="Accommodation" maxLength={200} onChange={(e) => setAcc(a.k, { name: e.target.value })} />
            <input type="text" value={a.note} aria-label="Note shown to students" placeholder="Optional" maxLength={600} onChange={(e) => setAcc(a.k, { note: e.target.value })} />
            <input type="text" value={a.blocks} aria-label="Sittings in minutes" placeholder="Standard" onChange={(e) => setAcc(a.k, { blocks: e.target.value })} />
            <Button variant="quiet" onClick={() => {
              // A tag that counted as it becomes its own accommodation instead.
              setChosen(new Map([...chosen].map(([key, t]) => [key, t.as === a.k ? { ...t, as: "new" } : t])));
              setAccs(accs.filter((x: any) => x.k !== a.k));
            }}>Remove</Button>
          </div>)}
        </div>
        <p><Button onClick={() => setAccs([...accs, { k: nextK(), name: "", note: "", blocks: "" }])}>Add an accommodation</Button></p>
      </Section>
      <Section title="Accommodations from differentiation tags" hint="Choose the differentiation tags that mean a test accommodation, and which accommodation each counts as. A student then sees only the accommodations their tags give them (from any of their courses), already ticked. Choose none to keep the whole list. Tags you leave out never appear.">
        {catalog.read_at ? <p className="hint">Tags as Canvas had them when {catalog.read_by || "someone"} last opened Student support, {new Date(catalog.read_at * 1000).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })}. Canvas hides tags from students, so that's when Insights reads them: open Student support to read them again.</p>
          : <p>Insights hasn't read differentiation tags yet. They're read whenever someone opens <a href="/support">Student support</a>; open it, then come back here.</p>}
        {catalog.tags.length || chosen.size ? <div className="filters">
          <input type="search" placeholder="Find a tag" aria-label="Find a tag" data-filter="" value={tagQ} onChange={(e) => setTagQ(e.target.value)} />
          <p className="muted small" role="status">{chosen.size ? `${chosen.size} of ${plural(tagRows.length, "tag")} offered to students.` : "No tags chosen: students choose from the whole list above."}</p>
        </div> : null}
        <div className="tag-pick">{shownTags.length ? shownTags.map((t: any) => {
          const pick = chosen.get(t.key);
          return <div key={t.key} className={pick ? "tag-row on" : "tag-row"}>
            <label className="check"><input type="checkbox" checked={!!pick} aria-label={`Offer ${t.label}`} onChange={(e) => {
              const m = new Map(chosen); if (e.target.checked) m.set(t.key, { key: t.key, label: t.label, as: bestMatch(t.label) }); else m.delete(t.key); setChosen(m);
            }} /> {t.label}</label>
            <span className="muted small">{t.gone ? "Not found in Canvas at the last read" : `${plural(t.students, "student")}, ${plural(t.courses, "course")}`}</span>
            {pick ? <span className="tag-as"><span className="muted small">counts as</span>
              <select aria-label="Counts as" value={String(pick.as)} onChange={(e) => { const m = new Map(chosen); m.set(t.key, { ...pick, as: e.target.value === "new" ? "new" : Number(e.target.value) }); setChosen(m); }}>
                {named.map((a: any) => <option key={a.k} value={String(a.k)}>{a.name.trim()}</option>)}
                <option value="new">New: “{t.label}”</option>
              </select></span> : <span />}
          </div>;
        }) : tagRows.length ? <p className="empty">No tags match.</p> : null}</div>
      </Section>
      <Section title="Test times">
        <fieldset className="field"><legend>Start times</legend><p className="hint">When students can start an accommodated test, and how each is shown.</p>
          <div className="list-rows">{d.test_start_times.map((row, i) => <div key={i} className="time-row">
            <input type="time" value={row.time} aria-label="Start time" onChange={(e) => set({ test_start_times: d.test_start_times.map((r, j) => (j === i ? { ...r, time: e.target.value } : r)) })} />
            <input type="text" value={row.label} aria-label="How it's shown" placeholder="e.g. 8:25 AM (blocks 1 / 4)" maxLength={80} onChange={(e) => set({ test_start_times: d.test_start_times.map((r, j) => (j === i ? { ...r, label: e.target.value } : r)) })} />
            <Button variant="quiet" onClick={() => set({ test_start_times: d.test_start_times.filter((_r, j) => j !== i) })}>Remove</Button>
          </div>)}</div>
          <p><Button onClick={() => set({ test_start_times: [...d.test_start_times, { time: "", label: "" }] })}>Add a time</Button></p>
        </fieldset>
        <div className="num-grid">
          <NumberField f={f.test_minutes} value={d.test_minutes} onChange={(v) => set({ test_minutes: v })} unit="minutes" hint="Without extended time." />
          <NumberField f={f.min_gap_minutes} value={d.min_gap_minutes} onChange={(v) => set({ min_gap_minutes: v })} unit="minutes" />
          <NumberField f={f.booking_notice_hours} value={d.booking_notice_hours} onChange={(v) => set({ booking_notice_hours: v })} unit="hours" />
        </div>
        <div className="field"><label htmlFor={ttn}>Note under the start times</label><p className="hint">Optional. Shown to students when they book, e.g. “There's no testing during lunch.”</p>
          <input type="text" id={ttn} value={d.test_time_note} maxLength={300} onChange={(e) => set({ test_time_note: e.target.value })} /></div>
      </Section>
      <Section title="Planned absences">
        <TextRows label="Reasons" hint="What students choose from when they plan an absence." list={d.absence_reasons} onChange={(l) => set({ absence_reasons: l })} placeholder="Reason" />
        <div className="num-grid"><NumberField f={f.absence_lookahead_days} value={d.absence_lookahead_days} onChange={(v) => set({ absence_lookahead_days: v })} unit="days" hint="Work due this soon after a student returns is listed too." /></div>
      </Section>
      <Section title="Records">
        <div className="num-grid"><NumberField f={f.requests_keep_days} value={d.requests_keep_days} onChange={(v) => set({ requests_keep_days: v })} unit="days" hint="Absences and test bookings are deleted this long after they're over. 0 keeps them." /></div>
      </Section>
      <AutoSave area={area.key} values={values} />
      <PeopleBlock k="absence_viewers" title="Can see every planned absence" hint="For attendance or learning support: they see every student's planned absences and the work plans, read-only. Teachers always see absences in their own classes." current={area.absence_viewers || []} />
      <PeopleBlock k="booking_viewers" title="Can see every accommodation booking" hint="For learning support: they see every student's accommodated test bookings, read-only. Teachers always see bookings in their own classes." current={area.booking_viewers || []} />
    </>
  );
}

// --- Student support ---------------------------------------------------------------------

export function SupportArea({ area }: { area: any }) {
  const f = area.fields;
  const [d, setD] = useState<any>(() => Object.fromEntries(Object.keys(f).map((k) => [k, f[k].value])));
  const [title, setTitle] = useState("");
  const set = (k: string) => (v: any) => setD({ ...d, [k]: v });
  let tryOut = "";
  if (title) {
    try {
      const s = d.summative_pattern && new RegExp(d.summative_pattern, "i").test(title);
      const fm = d.formative_pattern && new RegExp(d.formative_pattern, "i").test(title);
      tryOut = s ? "Counts as summative." : fm ? "Counts as formative." : "Neither (its assignment group's name is checked next).";
    } catch { tryOut = "One of the patterns isn't valid."; }
  }
  const num = (k: string, unit: string, hint: string) => <NumberField f={f[k]} value={d[k]} onChange={set(k)} unit={unit} hint={hint} />;
  return (
    <>
      <Section title="Flags in Student support and course views" hint="A student is flagged when any of these is true. Lower numbers flag more students.">
        <div className="num-grid">
          {num("low_grade_threshold", "%", "Current grade below this.")}
          {num("low_summative_threshold", "%", "Summative average below this.")}
          {num("missing_flag_threshold", "assignments", "Missing this many in the recent window.")}
          {num("late_threshold", "assignments", "Late this many in the recent window.")}
          {num("recent_window_days", "days", "What counts as recent.")}
          {num("decline_points", "points", "Recent scores this far below earlier ones.")}
          {num("decline_window", "scores", "How many scores count as recent.")}
        </div>
      </Section>
      <Section title="Differentiation tags" hint="Student support shows a tag as missing when a student has it in some of their courses but not others. These say which courses count.">
        <div className="field"><Tick checked={!!d.diff_tags_active_only} onChange={set("diff_tags_active_only")}>Tags are only needed in active courses</Tick>
          <p className="hint">Leaves out courses whose own dates in Canvas say they've ended or haven't started, like a fall semester course in a year-long term once it's over. New tags made from Student support go only to courses that need them.</p></div>
        <Text label={f.diff_tags_skip_pattern.label} hint="Optional. A pattern tried on the course name and code, e.g. Advisory|Study hall. Empty: every course counts." mono value={d.diff_tags_skip_pattern} onChange={set("diff_tags_skip_pattern")} />
      </Section>
      <details className="sheet pad advanced" id="sec-advanced-how-insights-reads-assignment-titles">
        <summary className="sheet-h">Advanced: how Insights reads assignment titles</summary>
        <p className="muted">Patterns are regular expressions, matched without regard to capitals. The title is checked first, then its assignment group's name.</p>
        <Text label={f.summative_pattern.label} hint="Default: \(S\)|summative" mono value={d.summative_pattern} onChange={set("summative_pattern")} />
        <Text label={f.formative_pattern.label} hint="Default: \(F\)|formative" mono value={d.formative_pattern} onChange={set("formative_pattern")} />
        <div className="field"><label htmlFor="tryTitle">Try a title</label>
          <input type="text" id="tryTitle" data-filter="" placeholder="Type an assignment title, e.g. (S) Unit 2 test" value={title} onChange={(e) => setTitle(e.target.value)} />
          <p className="hint" role="status">{tryOut}</p></div>
        <Text label={f.section_label_pattern.label} hint="Optional. One part in brackets becomes the block label, e.g. (Block ?\d+). Empty uses section names as they are." mono value={d.section_label_pattern} onChange={set("section_label_pattern")} />
      </details>
      <AutoSave area={area.key} values={d} />
    </>
  );
}

// --- Scope & sequence ------------------------------------------------------------------------

export function CurriculumArea({ area }: { area: any }) {
  const [rows, setRows] = useState<{ name: string; pattern: string }[]>(() => copy(area.fields.departments.value));
  const codes: string[] = area.course_codes || [];
  const taken = new Set<string>();
  const matches = rows.map((r) => {
    let rx: RegExp;
    try { rx = new RegExp(r.pattern, "i"); } catch { return null; }
    const mine = codes.filter((c) => rx.test(c) && !taken.has(c));
    mine.forEach((c) => taken.add(c));
    return mine;
  });
  const left = codes.filter((c) => !taken.has(c));
  const set = (i: number, patch: any) => setRows(rows.map((r, j) => (j === i ? { ...r, ...patch } : r)));
  return (
    <>
      <Section title="Departments from course codes" hint="Each course goes to the first department whose pattern matches its Canvas course code. Patterns are regular expressions: ^E\d means “starts with E and a digit”. Curriculum leads can still move a single course under Scope & sequence, Shared lists.">
        <div className="list-rows">
          <div className="dept-row head" aria-hidden="true"><span>Department</span><span>Course codes that match</span><span>Courses</span><span /></div>
          {rows.map((r, i) => <div key={i} className="dept-row">
            <input type="text" value={r.name} aria-label="Department" maxLength={80} onChange={(e) => set(i, { name: e.target.value })} />
            <input type="text" className="mono" value={r.pattern} aria-label="Course code pattern" placeholder="e.g. ^E\d" onChange={(e) => set(i, { pattern: e.target.value })} />
            <span className={matches[i] === null ? "matches bad" : "matches"}>{matches[i] === null ? "Not a valid pattern" : matches[i]!.length ? matches[i]!.join(", ") : codes.length ? "No courses match" : ""}</span>
            <Button variant="quiet" onClick={() => setRows(rows.filter((_r, j) => j !== i))}>Remove</Button>
          </div>)}
        </div>
        <p className="hint" role="status">{codes.length ? (left.length ? `Not matched (shown under Other): ${left.join(", ")}` : "Every course matches a department.") : "Course codes appear here once Scope & sequence has read courses from Canvas."}</p>
        <p><Button onClick={() => setRows([...rows, { name: "", pattern: "" }])}>Add a department</Button></p>
      </Section>
      <p className="fine">Skills, themes and other shared lists are kept on Scope &amp; sequence: <a href="/curriculum/lists">Shared lists</a>.</p>
      <AutoSave area={area.key} values={{ departments: rows.filter((r) => r.name.trim() || r.pattern.trim()) }} />
    </>
  );
}

// --- 4-year planner ---------------------------------------------------------------------------

export function PlannerArea({ area }: { area: any }) {
  const [seeAll, setSeeAll] = useState(area.fields.advisors_see_all ? area.fields.advisors_see_all.value : true);
  return (
    <>
      <Section title="4-year planner" hint="Graduation requirements, the course list, and the hours for service learning and PE are set on the planner itself, by the people below."><Open href="/planner/setup">Open planner setup</Open></Section>
      <PeopleBlock k="advisors" title="Advisors" hint="Advisors approve plans and write notes. Add someone here first, then give them their advisees below. Students see only their own plan." current={area.advisors || []} />
      <Advisees />
      <Section title="What advisors see">
        <Tick checked={seeAll} onChange={setSeeAll}>Advisors can open every student's plan, not only their advisees'</Tick>
        <p className="hint">Either way, advisors' student list starts with their own advisees, and a student's plan goes to their own advisor.</p>
        <AutoSave area={area.key} values={{ advisors_see_all: seeAll }} />
      </Section>
    </>
  );
}

// --- Academic support, College counseling, AI disclosures -------------------------------------

export function EapArea({ area }: { area: any }) {
  const [d, setD] = useState({ eap_low_cutoff: area.fields.eap_low_cutoff.value, eap_teachers_see: area.fields.eap_teachers_see ? area.fields.eap_teachers_see.value : true });
  return <Section title="Academic support (EAP)" hint="The team starts Extra Accountability Procedures plans by hand, records the meeting and plan, asks teachers for input and checks in until the student is back on track. Nothing is started automatically.">
    <Open href="/eap">Open academic support</Open>
    <div className="num-grid"><NumberField f={area.fields.eap_low_cutoff} value={d.eap_low_cutoff} onChange={(v) => setD({ ...d, eap_low_cutoff: v })} unit="%" hint="In the Canvas snapshots on a plan, a score below this counts as a C- or lower." /></div>
    <Tick checked={d.eap_teachers_see} onChange={(v) => setD({ ...d, eap_teachers_see: v })} hint="The student's current teachers read the whole plan (never the family log or the team's notes on causes) and add quick notes like “came to office hours”. Off: a teacher sees a plan only to give input when asked.">Teachers see their students' plans</Tick>
    <AutoSave area={area.key} values={d} />
  </Section>;
}

const PARTS: [string, string, string][] = [
  ["questionnaires", "Questionnaires", "Build forms for a class year (activities, post-conference, senior checklist…), see who hasn't answered, every answer and a CSV."],
  ["lists", "College lists, deadlines and results", "Each student keeps their list, plan and where each application stands; counselors see deadlines and results by college. Leave off if Scoir or Naviance does this."],
  ["letters", "Letter requests to teachers", "Students ask teachers they've had, answer the teacher's questions, and teachers accept or decline. Leave off if letters go through Scoir or Naviance."],
  ["notes", "Counselor notes", "Private notes on each student, seen only by counselors."]];

export function CounselingArea({ area }: { area: any }) {
  const f = area.fields;
  const [grades, setGrades] = useState<number[]>(f.counseling_grades ? f.counseling_grades.value : [11, 12]);
  const [parts, setParts] = useState<string[]>(f.counseling_parts ? f.counseling_parts.value : ["questionnaires", "lists", "letters", "notes"]);
  const [feedback, setFeedback] = useState(f.counseling_feedback ? f.counseling_feedback.value || "" : "");
  const flip = <T,>(list: T[], v: T, on: boolean) => (on ? [...list, v] : list.filter((x) => x !== v));
  return <Section title="College counseling" hint="Counselors build questionnaires for each class year, follow every student's college list and recommendation letters, and see each student's answers in one place.">
    <Open href="/counseling">Open college counseling</Open>
    <fieldset className="field"><legend>Parts in use</legend><div className="checks stacked">{PARTS.map(([k, label, hint]) => <label key={k} className="check part-check">
      <input type="checkbox" checked={parts.includes(k)} onChange={(e) => setParts(flip(parts, k, e.target.checked))} />
      <span><strong>{label}</strong><span className="hint"> {hint}</span></span></label>)}</div>
      <p className="hint">Anything switched off leaves College counseling for students, teachers and counselors. What was saved stays put if it's switched back on.</p></fieldset>
    <div className="field"><label htmlFor="cFeedback">Notes for the Insights admins</label>
      <textarea id="cFeedback" rows={4} maxLength={4000} placeholder="What's useful, what could go, what's missing, what Scoir already does better…" value={feedback} onChange={(e) => setFeedback(e.target.value)} />
      <p className="hint">Tell whoever runs Insights what to keep, change or remove. Saved here with your name in the history below.</p></div>
    <fieldset className="field"><legend>Students who see College counseling</legend><div className="checks">{[9, 10, 11, 12].map((g) => <label key={g} className="check">
      <input type="checkbox" checked={grades.includes(g)} onChange={(e) => setGrades(flip(grades, g, e.target.checked))} /> Grade {g}</label>)}</div>
      <p className="hint">These grades see it in the menu and keep a college list. Any other class sees it only while a questionnaire is open for them, and then only the questionnaire. Which classes can ask for letters is set on the Letters page in College counseling.</p></fieldset>
    <AutoSave area={area.key} values={{ counseling_grades: [...grades].sort((a, b) => a - b), counseling_parts: parts, counseling_feedback: feedback }} />
  </Section>;
}

const AI_PARTS: [string, string, number, boolean?][] = [
  ["title", "Title", 80], ["intro", "Under the title", 400, true], ["none_label", "The “no AI” choice", 160], ["used_label", "The “I used AI” choice", 160],
  ["tool_label", "Column: the tool", 40], ["use_label", "Column: what it was used for", 60], ["link_label", "Column: a link", 60],
  ["tool_example", "Example in the tool box", 80], ["use_example", "Example in the “used it for” box", 160], ["link_example", "Example in the link box", 80],
  ["coverage", "What the disclosure covers", 600, true], ["signature_note", "Under the signature", 300, true], ["group_note", "For group work", 300, true]];

export function DisclosuresArea({ area }: { area: any }) {
  const [form, setForm] = useState<Record<string, string>>(() => ({ ...(area.fields.ai_form ? area.fields.ai_form.value || {} : {}) }));
  const [remind, setRemind] = useState(area.fields.ai_reminders ? area.fields.ai_reminders.value !== false : true);
  return <Section title="AI use disclosures" hint="Teachers ask for the school's AI use disclosure on an assignment from the bottom of its Edit page in Canvas, or from Insights in the course. Students fill it in at the bottom of the assignment, and a copy goes into SpeedGrader as their comment. Here is the form's wording: leave a box empty for the default.">
    <Tick checked={remind} onChange={setRemind} hint="Once, by email, for assignments whose teacher leaves automatic reminders on. Needs “Messages and calendar invites to students” on (Settings, Messages and links), and the sending account. Insights reminds only about submissions it has seen: on the assignment page, or when the teacher opens the course in Insights.">Remind students the morning after they submit without one</Tick>
    <fieldset className="field"><legend>The form</legend>{AI_PARTS.map(([k, label, max, long]) => <div key={k} className="field"><label htmlFor={`aiF-${k}`}>{label}</label>
      {long ? <textarea id={`aiF-${k}`} rows={2} maxLength={max} value={form[k] || ""} onChange={(e) => setForm({ ...form, [k]: e.target.value })} />
        : <input type="text" id={`aiF-${k}`} maxLength={max} value={form[k] || ""} onChange={(e) => setForm({ ...form, [k]: e.target.value })} />}</div>)}</fieldset>
    <AutoSave area={area.key} values={{ ai_form: form, ai_reminders: remind }} />
  </Section>;
}

// --- What's expected --------------------------------------------------------------------------

type WxWord = { word: string; also: string; meaning: string };

export function ExpectedArea({ area }: { area: any }) {
  const f = area.fields;
  const [teachers, setTeachers] = useState<boolean>(!!f.expected_teachers.value);
  const [students, setStudents] = useState<boolean>(!!f.expected_students.value);
  const [words, setWords] = useState<WxWord[]>(() => (copy(f.expected_words.value) as any[]).map((w) => ({ word: w.word, also: (w.also || []).join(", "), meaning: w.meaning })));
  const [checks, setChecks] = useState<string[]>(() => copy(f.expected_checks.value));
  const [tags, setTags] = useState<string[]>(() => copy(f.expected_tags.value));
  const use = useQuery<any>({ queryKey: ["/api/expected/words"], staleTime: 60_000 });
  const counts: Record<string, number> = use.data?.counts || {};
  const changed: any[] = use.data?.changed || [];
  const catalog: any[] = use.data?.tags || [];
  const set = (i: number, patch: Partial<WxWord>) => setWords(words.map((w, j) => (j === i ? { ...w, ...patch } : w)));
  const values = {
    expected_teachers: teachers, expected_students: students,
    expected_words: words.filter((w) => w.word.trim()).map((w) => ({ word: w.word.trim(), also: w.also.split(",").map((x) => x.trim()).filter(Boolean), meaning: w.meaning.trim() })),
    expected_checks: checks.map((c) => c.trim()).filter(Boolean), expected_tags: tags,
  };
  const missing = values.expected_words.find((w) => !w.meaning);
  return (
    <>
      <Section title="What's expected" hint="A short card under an assignment, in Canvas, that says what's often left unsaid: about how long it should take, how much is enough, what done looks like, what to skip. Teachers write it at the bottom of the assignment's Edit page; students can ask their teacher privately how much is enough. Nothing is generated: every word comes from a teacher or from this page.">
        <Tick checked={teachers} onChange={setTeachers} hint="The card's boxes and a second look at words like “everything” on the assignment's Edit page, the questions students ask on Home, and a list of what's coming up in the course.">Teachers can say what's expected on their assignments</Tick>
        <Tick checked={students} onChange={setStudents} hint="The card under the assignment, the school's meaning of its instruction words, and the private “how much is enough?” question. Leave this off while teachers try the card out; their cards wait until it's on.">Students see What's expected</Tick>
      </Section>

      <Section title="Instruction words" hint="What the words teachers use in assignments mean at the school, said plainly, with a quantity where one helps. When an assignment's description uses one, or one of its other forms, students see its meaning on the card. Teachers can change a word's meaning for their own course; those changes are listed below.">
        <div className="list-rows">{words.map((w, i) => {
          const n = counts[w.word.trim().toLowerCase()] || 0;
          return <div key={i} className="wx-word-row">
            <input type="text" value={w.word} maxLength={40} aria-label={`Word ${i + 1}`} placeholder="e.g. Annotate" onChange={(e) => set(i, { word: e.target.value })} />
            <input type="text" value={w.also} maxLength={300} aria-label={`Other forms of ${w.word || `word ${i + 1}`}`} placeholder="Other forms, e.g. annotating, annotations" onChange={(e) => set(i, { also: e.target.value })} />
            <Button variant="quiet" onClick={() => setWords(words.filter((_w, j) => j !== i))}>Remove</Button>
            <textarea rows={2} maxLength={300} value={w.meaning} aria-label={`What ${w.word || `word ${i + 1}`} means`} placeholder="What it means here, e.g. Short notes as you read: usually 1–2 a page" onChange={(e) => set(i, { meaning: e.target.value })} />
            <p className="hint">{n ? `On ${plural(n, "assignment card")}.` : "Not on any card yet."}{changed.filter((c) => c.word.toLowerCase() === w.word.trim().toLowerCase()).length ? ` Changed in ${plural(changed.filter((c) => c.word.toLowerCase() === w.word.trim().toLowerCase()).length, "course")}.` : ""}</p>
          </div>;
        })}</div>
        {missing ? <p className="status error" role="status">Say what “{missing.word}” means; it won't save until every word has a meaning.</p> : null}
        <p><Button onClick={() => setWords([...words, { word: "", also: "", meaning: "" }])}>Add a word</Button></p>
        {changed.length ? <fieldset className="field"><legend>Changed for a course</legend>
          <ul className="plain wx-changed">{changed.map((c, i) => <li key={i}><strong>{c.word}</strong> in {c.course || `course ${c.course_id}`}{c.by ? `, by ${c.by}` : ""}: {c.meaning}</li>)}</ul></fieldset> : null}
      </Section>

      <Section title="Words that get a second look" hint="When a teacher's saved assignment uses one of these, the Edit page asks only them whether they meant it literally, and can add what they meant to the card. Nothing is counted or shown to anyone else. Phrases work too.">
        <TextRows label="Words and phrases" list={checks} onChange={setChecks} placeholder="e.g. everything" />
      </Section>

      <Section title="Tags that mean clear, explicit directions" hint="On the Edit page, teachers see how many of their class have one of these differentiation tags (a number only), so they know the card matters. Tags come from the last time Student support read them.">
        {catalog.length ? <div className="checks wx-tags">{catalog.map((t) => <label key={t.key} className="check">
          <input type="checkbox" checked={tags.includes(t.key)} onChange={(e) => setTags(e.target.checked ? [...tags, t.key] : tags.filter((k) => k !== t.key))} /> {t.label} <span className="hint">({plural(t.students, "student")})</span></label>)}</div>
          : <p className="hint">{use.isPending ? "Reading tags…" : "No tags read yet. Open Student support once and they appear here."}</p>}
      </Section>
      {missing ? null : <AutoSave area={area.key} values={values} />}
    </>
  );
}
