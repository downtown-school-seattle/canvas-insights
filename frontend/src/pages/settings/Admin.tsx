// Settings for Insights admins: what Insights does here, the setup check,
// the school's name and look, messages, links, former students, and who
// handles attendance, Canvas tools and arrivals and exits. Also Getting
// started, at the top of their area.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useId, useState } from "react";
import { api } from "../../lib/api";
import { Button, Loading, Notice, plural } from "../../ui/basics";
import { useConfirm } from "../../ui/overlay";
import { Review, Steps, useStep } from "../../ui/steps";
import { walkHref } from "../../shell/setupWalk";
import { toast } from "../../ui/toast";
import { AutoSave, PeopleBlock, Section, Text, Tick, useMerge } from "./kit";
import { StudentRecords } from "./Records";

/** The Insights admins' settings, as pages of their own: the admins and setup, the school, what Insights does,
    messages and links, and who handles what. Former students and the full history are pages of their own too. */
export type AdminPart = "admins" | "school" | "features" | "messages" | "access";
export function AdminsArea({ area, part }: { area: any; part: AdminPart }) {
  const f = area.fields;
  const [off, setOff] = useState<string[]>(f.features_off ? f.features_off.value : []);
  const [msgs, setMsgs] = useState({ student_messages: f.student_messages ? f.student_messages.value : false,
    teacher_reminders: f.teacher_reminders ? f.teacher_reminders.value : true, first_notice: f.first_notice ? f.first_notice.value : "now" });
  const [look, setLook] = useState(f.new_look ? f.new_look.value !== false : true);
  const [docket, setDocket] = useState(f.docket_on ? !!f.docket_on.value : false);
  const [docketMenu, setDocketMenu] = useState(f.docket_in_menu ? !!f.docket_in_menu.value : false);
  const [link, setLink] = useState(f.canvas_link ? f.canvas_link.value || "" : "");
  const owners = area.owners || [];
  if (part === "school") return (
    <>
      <AboutSchool area={area} />
      <YearMarks area={area} />
      <SchoolLook area={area} />
      <Section title="The new look" hint="Pages rebuilt to keep themselves current and open details in a side panel without leaving the list. Each person can still choose the classic look on Your settings; this sets what everyone else sees.">
        <Tick checked={look} onChange={setLook}>Use the new look where a page has one</Tick>
        <AutoSave area={area.key} values={{ new_look: look }} />
      </Section>
    </>
  );
  if (part === "features") return (
    <>
      <Section title="What Insights does here" hint="Switch off anything your school doesn't use: it leaves the menu, and its pages and data stay put until it's switched back on.">
        <div className="checks feature-checks">{(area.features || []).map((x: any) => <Tick key={x.key} checked={!off.includes(x.key)}
          onChange={(on) => setOff(on ? off.filter((k) => k !== x.key) : [...off, x.key])}>{x.label}</Tick>)}</div>
        <p className="muted small">Not sure what's used? <a href="/usage">See how often each part is opened</a>.</p>
        <AutoSave area={area.key} values={{ features_off: off }} />
      </Section>
      <Section title="Docket" hint="Team tasks and projects for faculty and staff, in the menu as Docket. Students and families never see it. Its tasks are kept in a database of their own, apart from student records. Insights admins are its admins.">
        <Tick checked={docket} onChange={setDocket}>Let faculty and staff use Docket</Tick>
        {docket && area.docket_ready === false && <Notice tone="warn">Docket needs its database first. In Cloud Shell, run <code>python3 scripts/setup.py docket</code> (docs/DOCKET.md).</Notice>}
        {docket && area.docket_own_key ? <Tick checked={docketMenu} onChange={setDocketMenu}
          hint="Docket has its own item in Canvas's left-hand menu. Canvas shows it only to people whose role can manage a course or course content; if some staff can't see it, list it here too. Either way, Find (Ctrl K) and Home reach it.">Also list Docket in Insights' menu</Tick> : null}
        <AutoSave area={area.key} values={{ docket_on: docket, docket_in_menu: docketMenu }} />
      </Section>
      <StudentRecords area={area} />
    </>
  );
  if (part === "messages") return (
    <>
      <Section title="Messages and emails" hint="Teachers and advisors get an email when something needs them (once the notices job is set up, and once they've opened Insights), otherwise a Canvas message. Students get Canvas messages. There's also a summary email from the nightly job.">
        <Tick checked={msgs.student_messages} onChange={(v) => setMsgs({ ...msgs, student_messages: v })}>Send messages and calendar invites to students</Tick>
        <p className="hint">Leave this off until you roll Insights out to students. Teachers' decisions still show on students' pages; students just aren't messaged or invited.</p>
        <Tick checked={msgs.teacher_reminders} onChange={(v) => setMsgs({ ...msgs, teacher_reminders: v })}>Send teachers and advisors a summary email of what's waiting for them</Tick>
        <p className="hint">Everything across Insights in one email: absences, test times, recovery plans, plan input, letters, plans to approve. Weekdays when something is new or due within two days, plus a Monday roundup. Each person can choose weekly or none on Your settings.</p>
        <fieldset className="field"><legend>When a teacher is first asked to do something</legend>
          {[["now", "Tell them right away", "(an email, or a Canvas message if Insights can't email them; one per teacher, naming all their classes)"],
            ["digest", "Leave it to the next summary email", "(fewer messages; only while the summary is on)"]].map(([v, label, hint]) => (
            <label key={v} className="check"><input type="radio" name="firstNotice" value={v} checked={msgs.first_notice === v} onChange={() => setMsgs({ ...msgs, first_notice: v })} /> {label}<span className="hint"> {hint}</span></label>))}
        </fieldset>
        <AutoSave area={area.key} values={msgs} />
      </Section>
      <SlackSection />
      <Section title="Links to pages" hint="Copy link, at the top of every page, copies a link to that page that opens inside Canvas, to send to a colleague. They see the page only if they could already open it.">
        <Text label="Insights' link in Canvas (usually found on its own)" type="url" placeholder="https://…"
          hint="Insights learns this the first time someone opens it from Canvas's left-hand menu. If Copy link doesn't appear, open Insights from that menu, copy the address from the browser's address bar, and paste it here."
          value={link} onChange={(v) => setLink(v.trim())} />
        <AutoSave area={area.key} values={{ canvas_link: link }} />
      </Section>
    </>
  );
  if (part === "access") return (
    <>
      <PeopleBlock k="attendance" title="Attendance alerts" hint="The people who watch class attendance (often the dean of students, counselors and student support): they see every student's absences and tardies in each class, set the lines on Class attendance, and hear when a student reaches one. Advisors always hear about their own advisees. Insights admins can too." current={area.attendance || []} />
      <PeopleBlock k="canvas_tools" title="Canvas tools" hint="The people who give teachers access to earlier courses and run the Canvas check-up (often whoever looks after Canvas). Their changes in Canvas need a Canvas admin role. Insights admins, and the Courses & rosters people, can too." current={area.canvas_tools || []} />
      <PeopleBlock k="transitions" title="Arrivals and exits" hint="The people who handle students joining or leaving partway through the year (often the registrar and the academic dean): they start a checklist for each student on Arrivals & exits. Making Canvas changes from it also needs a Canvas admin role. Insights admins can too." current={area.transitions || []} />
    </>
  );
  return (
    <>
      <SetupCheck />
      {owners.length ? <Section title="Always admins" hint="Set when Insights was deployed, so they can't be removed here."><ul className="plain">{owners.map((o: any) => <li key={o.id || o.name}>{o.name}</li>)}</ul></Section> : null}
    </>
  );
}

// The school's name, time zone and calendar.
function AboutSchool({ area }: { area: any }) {
  const f = area.fields;
  const [v, setV] = useState({ name: f.name ? f.name.value : "", timezone: f.timezone ? f.timezone.value : "", menu_label: f.menu_label ? f.menu_label.value : "Insights", year_start_month: f.year_start_month ? f.year_start_month.value : 7 });
  const id = useId();
  const months = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
  return (
    <Section title="About your school" hint="Used in messages, emails, documents and school-year dates.">
      <Text label="School name" value={v.name} onChange={(x) => setV({ ...v, name: x })} />
      <Text label="Time zone" hint="As a time zone name, like America/Los_Angeles or America/New_York." spellCheck={false} value={v.timezone} onChange={(x) => setV({ ...v, timezone: x })} />
      <Text label="What Insights is called" hint="Match the name of the link in Canvas's left-hand menu; messages say where to look." value={v.menu_label} onChange={(x) => setV({ ...v, menu_label: x })} />
      <div className="field"><label htmlFor={id}>School year starts in</label>
        <select id={id} value={String(v.year_start_month)} onChange={(e) => setV({ ...v, year_start_month: Number(e.target.value) })}>{months.map((m, i) => <option key={m} value={String(i + 1)}>{m}</option>)}</select></div>
      <AutoSave area={area.key} values={v} />
    </Section>
  );
}

// Breaks, exam weeks and events, marked on the year ribbon at the top of every page.
function YearMarks({ area }: { area: any }) {
  const qc = useQueryClient();
  const [rows, setRows] = useState<any[]>(() => (area.fields.year_marks?.value || []).map((r: any) => ({ ...r })));
  const set = (i: number, patch: any) => setRows(rows.map((r, j) => (j === i ? { ...r, ...patch } : r)));
  // Only finished rows are saved; the ribbon picks them up at once.
  const done = rows.filter((r) => r.name.trim() && r.start).map((r) => ({ ...r, end: r.end || r.start }));
  return (
    <Section title="Dates on the year ribbon" hint="Breaks, exam weeks and school events, marked on the strip of weeks under the menu bar. Terms come from Canvas on their own; weeks are shaded by how many summatives fall in them.">
      <div className="list-rows">{rows.map((r, i) => <div key={i} className="mark-row">
        <input type="text" aria-label="What it is" placeholder="e.g. Winter break" maxLength={80} value={r.name} onChange={(e) => set(i, { name: e.target.value })} />
        <select aria-label="Kind" value={r.kind} onChange={(e) => set(i, { kind: e.target.value })}>
          <option value="break">Break</option><option value="exams">Exams</option><option value="event">Event</option></select>
        <input type="date" aria-label="From" value={r.start} onChange={(e) => set(i, { start: e.target.value, end: !r.end || r.end < e.target.value ? e.target.value : r.end })} />
        <input type="date" aria-label="To" value={r.end} min={r.start || undefined} onChange={(e) => set(i, { end: e.target.value })} />
        <Button variant="quiet" onClick={() => setRows(rows.filter((_r, j) => j !== i))}>Remove</Button>
      </div>)}</div>
      <p><Button onClick={() => setRows([...rows, { name: "", kind: "break", start: "", end: "" }])}>Add a date</Button></p>
      <AutoSave area={area.key} values={{ year_marks: done }} onSaved={() => qc.invalidateQueries({ queryKey: ["/api/year"] })} />
    </Section>
  );
}

// The school's logo (uploaded, or copied from a web address) and main color.
function SchoolLook({ area }: { area: any }) {
  const f = area.fields;
  const merge = useMerge();
  const val = (k: string, d: any) => (f[k] && f[k].value != null ? f[k].value : d);
  const [source, setSource] = useState<string>(val("logo_source", ""));
  const [logo, setLogo] = useState<string>(source ? `/school/logo?v=${Date.now()}` : "");
  const [link, setLink] = useState<string>(val("logo_link", ""));
  const [busy, setBusy] = useState("");
  const [color, setColor] = useState<string>(val("brand_color", ""));
  const [accent, setAccent] = useState<string>(val("accent_color", ""));
  const fileId = useId(), linkId = useId(), colorId = useId(), accentId = useId();
  const send = async (body: any, doing: string) => {
    setBusy(doing);
    try {
      const out = await api<any>("/api/settings/logo", body);
      setSource(out.source); setLogo(out.logo || ""); if (out.link !== undefined) setLink(out.link || "");
      merge({ area: { key: area.key, fields: { ...f, logo_source: { ...(f.logo_source || {}), value: out.source }, logo_link: { ...(f.logo_link || {}), value: out.link } } } });
      toast(out.logo ? "Saved. Pages show it on their next open." : "Logo removed.");
    } catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setBusy(""); }
  };
  return (
    <Section title="Logo and color" hint="Your school's logo and main color, on every page, printed document and email Insights sends.">
      <div className="field"><p className="label-like">Logo</p><div className="logo-preview">{logo ? <img src={logo} alt="The school's logo as it shows on pages" /> : <p className="muted">No logo. Pages show the school's name only.</p>}</div></div>
      <div className="field"><label htmlFor={fileId}>Upload a logo</label>
        <p className="hint">A PNG, JPEG, WebP or SVG under 700 KB. A wide logo on a clear or white background works best; it shows about 40 pixels tall.</p>
        <input type="file" id={fileId} data-filter="" accept="image/png,image/jpeg,image/gif,image/webp,image/svg+xml" disabled={!!busy} onChange={(e) => {
          const picked = e.target.files?.[0];
          if (!picked) return;
          if (picked.size > 700 * 1024) { toast(`That file is ${Math.round(picked.size / 1024)} KB; keep it under 700 KB.`, { kind: "error" }); return; }
          const reader = new FileReader();
          reader.onload = () => send({ data: reader.result }, "upload");
          reader.onerror = () => toast("Couldn't read that file.", { kind: "error" });
          reader.readAsDataURL(picked);
        }} /></div>
      <div className="field"><label htmlFor={linkId}>Or use one from a web address</label>
        <p className="hint">The address of the image itself (try right-clicking the logo on your school's website, then Copy image address). Insights keeps a copy, so it works inside Canvas and in emails; choose Use this address again after the logo changes.</p>
        <div className="inline-row"><input type="url" id={linkId} data-filter="" placeholder="https://www.school.org/logo.png" value={link} onChange={(e) => setLink(e.target.value)} />
          <Button busy={busy === "link" && "Reading the logo…"} onClick={() => send({ link }, "link")}>Use this address</Button></div></div>
      {source ? <p><Button variant="quiet" busy={busy === "remove" && "Removing…"} onClick={() => send({ remove: true }, "remove")}>Remove the logo</Button></p> : null}
      <div className="field"><label htmlFor={colorId}>School color</label>
        <p className="hint">Used for links, buttons and the edge of each page. It must be dark enough for white text on it; if it's too light, Insights suggests the nearest darker shade.</p>
        <div className="inline-row">
          <input type="color" aria-label="Pick the school color" value={/^#[0-9a-f]{6}$/i.test(color) ? color : "#1f4e8c"} onChange={(e) => setColor(e.target.value)} />
          <input type="text" id={colorId} className="short" placeholder="#1f4e8c" spellCheck={false} maxLength={7} value={color} onChange={(e) => setColor(e.target.value.trim())} />
          <Button variant="quiet" onClick={() => setColor("")}>Use Insights' blue</Button>
        </div></div>
      <div className="field"><label htmlFor={accentId}>Second color (optional)</label>
        <p className="hint">Marks time and what's new: today on the year strip, this week on a student's term, the class on now, "New" tags, unread notifications and a thin band under the school color at the top. It's never used for text, so a light color such as gold works; Insights shades it where it needs to stand out.</p>
        <div className="inline-row">
          <input type="color" aria-label="Pick the second color" value={/^#[0-9a-f]{6}$/i.test(accent) ? accent : "#c99700"} onChange={(e) => setAccent(e.target.value)} />
          <input type="text" id={accentId} className="short" placeholder="none" spellCheck={false} maxLength={7} value={accent} onChange={(e) => setAccent(e.target.value.trim())} />
          {accent ? <Button variant="quiet" onClick={() => setAccent("")}>No second color</Button> : null}
          {/^#[0-9a-f]{6}$/i.test(accent) ? <span className="accent-sample" aria-hidden="true"><span style={{ background: /^#[0-9a-f]{6}$/i.test(color) ? color : "#1f4e8c" }} /><span style={{ background: accent }} /></span> : null}
        </div></div>
      <AutoSave area={area.key} values={{ brand_color: color, accent_color: accent }} />
    </Section>
  );
}

// Is this copy set up right? Each line says how to fix what isn't.
function SetupCheck() {
  const [out, setOut] = useState<any>(null);
  const [busy, setBusy] = useState("");
  const icon: Record<string, string> = { ok: "✓", warn: "!", fail: "✕", skip: "–" };
  const go = async () => { setBusy("run"); try { setOut(await api<any>("/api/setup/check")); } catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setBusy(""); } };
  return (
    <Section title="Setup check" hint="Checks Canvas, storage, the nightly job and your settings, and says how to fix anything that isn't right. It never changes Canvas.">
      <p><Button busy={busy === "run" && "Checking…"} onClick={go}>Run the setup check</Button></p>
      {out ? <ul className="plain check-lines">{out.lines.map((l: any, i: number) => <li key={i} className={`check-line st-${l.status}`}>
        <span className="check-icon" aria-hidden="true">{icon[l.status] || ""}</span>
        <div><strong>{l.label}</strong><span className="visually-hidden"> ({l.status})</span>
          {l.detail ? <p className="check-detail">{l.detail}</p> : null}
          {l.fix && l.status !== "ok" ? <p className="hint">{l.fix}</p> : null}
          {l.key === "choices" && out.pending.length ? <Button busy={busy === "keep" && "Keeping…"} onClick={async () => {
            setBusy("keep"); try { await api("/api/setup/keep", {}); await go(); } catch (e) { toast((e as Error).message, { kind: "error" }); setBusy(""); }
          }}>Keep in Insights</Button> : null}</div>
      </li>)}</ul> : null}
    </Section>
  );
}

// Getting started: the steps that set up Insights, each done or not.
export function GettingStarted() {
  const qc = useQueryClient();
  const q = useQuery<any>({ queryKey: ["/api/setup/steps"] });
  const head = <h2 className="sheet-h">Getting started</h2>;
  if (q.isPending) return <section className="sheet pad getting-started" id="start">{head}<Loading /></section>;
  if (q.error) return <section className="sheet pad getting-started" id="start">{head}<Notice tone="error">{(q.error as Error).message}</Notice></section>;
  const out = q.data;
  const mark = async (body: any) => {
    const before = out;
    if (body.key !== "hidden") qc.setQueryData(["/api/setup/steps"], { ...out, steps: out.steps.map((s: any) => (s.key === body.key ? { ...s, done: body.done } : s)) });
    try { qc.setQueryData(["/api/setup/steps"], await api<any>("/api/setup/steps", body)); }
    catch (e) { qc.setQueryData(["/api/setup/steps"], before); toast((e as Error).message, { kind: "error" }); }
  };
  return (
    <section className="sheet pad getting-started" id="start">
      <div className="gs-head">{head}<span className="muted">{out.done} of {out.of} done{out.done >= out.of ? ". Insights is set up." : ""}</span>
        {out.done < out.of ? (() => { const st = out.steps.find((x: any) => !x.done); return <a className="u-btn primary gs-go" href={walkHref(st.href, st.key)}>{out.done ? "Carry on" : "Start"}: {st.title}</a>; })() : null}</div>
      <div className="gs-bar" role="img" aria-label={`${out.done} of ${out.of} steps done`}><span style={{ width: `${Math.round((100 * out.done) / Math.max(1, out.of))}%` }} /></div>
      <ol className="gs-steps">{out.steps.map((st: any) => <li key={st.key} className={st.done ? "done" : ""}>
        <span className="gs-tick" aria-hidden="true">{st.done ? "✓" : ""}</span>
        <div><a href={walkHref(st.href, st.key)}>{st.title}</a>{st.optional ? <span className="gs-opt">Optional</span> : null}
          <span className="visually-hidden">{st.done ? " (done)" : " (not done yet)"}</span>
          <p className="hint">{st.detail}</p>
          {st.mark ? <Button variant="quiet" size="small" onClick={() => mark({ key: st.key, done: !st.done })}>{st.done ? "Not done yet" : "Mark done"}</Button> : null}</div>
      </li>)}</ol>
      {out.done < out.of ? <p className="hint">{out.hidden ? "Hidden from Home. " : "Shown on Home for Insights admins until it's done. "}
        <Button variant="quiet" size="small" onClick={() => mark({ key: "hidden", hide: !out.hidden })}>{out.hidden ? "Show it on Home" : "Hide it from Home"}</Button></p> : null}
    </section>
  );
}

// Former students: graduated or left. Download what Insights keeps, then delete it for good.
const holds = (s: any) => Object.entries<number>(s.holds).filter(([, n]) => n).map(([k, n]) => (["planner", "counseling", "attendance"].includes(k) ? HOLDS[k] : `${n} ${HOLDS[k]}`)).join(", ") || "Nothing else";
const HOLDS: Record<string, string> = { planner: "4-year plan", requests: "requests", recovery: "recovery plans", eap: "support plans", counseling: "counseling records",
  attendance: "attendance counts", transitions: "arrival or exit checklists", changes: "schedule changes", disclosures: "AI disclosures", personal: "notifications and settings" };

export function Former() {
  const qc = useQueryClient();
  const confirm = useConfirm();
  const q = useQuery<any>({ queryKey: ["/api/cleanup/former"] });
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [parts, setParts] = useState<Set<string> | null>(null);
  const [busy, setBusy] = useState("");
  const [, go] = useStep("former");
  const head = <h2 className="sheet-h">Former students</h2>;
  if (q.isPending) return <section className="sheet pad" id="former">{head}<Loading /></section>;
  if (q.error) return <section className="sheet pad" id="former">{head}<Notice tone="error">{(q.error as Error).message}</Notice></section>;
  const d = q.data;
  const chosenParts = parts || new Set(Object.keys(d.parts).filter((k) => k !== "counseling"));
  const setD = (next: any) => qc.setQueryData(["/api/cleanup/former"], next);
  const years = [...new Set<number>(d.students.map((s: any) => s.class_of).filter(Boolean))].sort();
  const download = async () => {
    setBusy("download");
    try {
      const out = await api<any>("/api/cleanup/former/export", { ids: [...picked], parts: [...chosenParts] });
      const url = URL.createObjectURL(new Blob([JSON.stringify(out, null, 2)], { type: "application/json" }));
      const a = document.createElement("a"); a.href = url; a.download = `former-students-${new Date().toISOString().slice(0, 10)}.json`;
      document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(url), 2000);
      toast(`Downloaded ${plural(picked.size, "student")}'s records.`);
    } catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setBusy(""); }
  };
  const remove = async () => {
    const what = [...chosenParts].map((k) => d.parts[k].split(" (")[0].toLowerCase()).join(", ");
    if (!(await confirm({ title: `Delete ${what} for ${plural(picked.size, "student")} for good?`, body: "This can't be undone. Download their records first if the school needs to keep them.", yes: "Delete for good", no: "Keep them", danger: true }))) return;
    setBusy("delete");
    try { const n = picked.size; const out = await api<any>("/api/cleanup/former/delete", { ids: [...picked], parts: [...chosenParts], confirm: true }); setD(out); setPicked(new Set()); toast(`Deleted ${plural(out.deleted, "record")} for ${plural(n, "student")}.`); go(null); }
    catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setBusy(""); }
  };
  const list = d.students.filter((s: any) => picked.has(s.id));
  const partNames = [...chosenParts].map((k) => d.parts[k]);
  return (
    <section className="sheet pad" id="former">
      {head}
      <p className="hint">Students who've graduated or aren't in any active course, from the 4-year planner's last read of Canvas{d.read_at ? ` (${new Date(d.read_at).toLocaleDateString()})` : ""}. Read every student from Canvas on the 4-year planner first if it's been a while. Between terms, when nobody is in a course, only graduates are listed.</p>
      <StillCurrent setD={setD} />
      {!d.students.length ? <p className="empty">No former students with records in Insights.</p> : (
        <Steps id="former" label="Clear former students' records"
          steps={[
            { key: "who", title: "Choose the students", ready: picked.size ? true : "Tick at least one student.", body: <>
              <div className="row wrap bulk-advisees">
                <span className="picked">{picked.size ? `${plural(picked.size, "student")} selected` : "Tick the students whose records to download and delete."}</span>
                {years.length > 1 ? <select aria-label="Select a class" data-filter="" value="" onChange={(e) => { if (!e.target.value) return; const x = new Set(picked); d.students.filter((s: any) => String(s.class_of) === e.target.value).forEach((s: any) => x.add(s.id)); setPicked(x); }}>
                  <option value="">Select a class…</option>{years.map((y) => <option key={y} value={String(y)}>Class of {y}</option>)}</select> : null}
              </div>
              <div className="table-wrap former-table"><table>
                <thead><tr><th className="pick-cell"><input type="checkbox" aria-label="Select every former student" data-filter="" checked={d.students.every((s: any) => picked.has(s.id))}
                  onChange={(e) => setPicked(e.target.checked ? new Set(d.students.map((s: any) => s.id)) : new Set())} /></th><th>Student</th><th>Why</th><th>Insights still keeps</th></tr></thead>
                <tbody>{d.students.map((s: any) => <tr key={s.id}>
                  <td className="pick-cell"><input type="checkbox" aria-label={`Select ${s.name}`} data-filter="" checked={picked.has(s.id)} onChange={(e) => { const x = new Set(picked); e.target.checked ? x.add(s.id) : x.delete(s.id); setPicked(x); }} /></td>
                  <th scope="row">{s.name}<span className="muted small block">{s.email || ""}</span></th>
                  <td>{s.why}{s.marked ? <Button variant="quiet" size="small" onClick={async () => {
                    try { setD(await api<any>("/api/cleanup/left", { id: s.id, undo: true })); const x = new Set(picked); x.delete(s.id); setPicked(x); toast(`${s.name} is current again.`); } catch (e) { toast((e as Error).message, { kind: "error" }); }
                  }}>Undo</Button> : null}</td>
                  <td className="small">{holds(s)}</td>
                </tr>)}</tbody>
              </table></div>
            </> },
            { key: "what", title: "Choose what to delete", ready: chosenParts.size ? true : "Tick at least one kind of record.", body:
              <fieldset className="field"><legend className="visually-hidden">What to delete</legend><div className="checks stacked">{Object.entries<string>(d.parts).map(([k, l]) => <label key={k} className="check">
                <input type="checkbox" data-filter="" checked={chosenParts.has(k)} onChange={(e) => { const x = new Set(chosenParts); e.target.checked ? x.add(k) : x.delete(k); setParts(x); }} /> {l}</label>)}</div>
                <p className="hint">College counseling is left unticked so past classes stay in Results by college. Deleting the 4-year plan also deletes class attendance, arrivals and exits, schedule changes, AI disclosures, and their notifications and settings, since the student then leaves this list. Course evaluation answers are anonymous and aren't affected.</p></fieldset> },
            { key: "delete", title: "Download, then delete", body: <div className="u-stack">
              <Review items={[["Students", list.length], ...partNames.map((n) => [`Delete: ${n}`] as [string])]}
                note="Deleting can't be undone. Download their records first if the school needs to keep them: one file, kept on your computer." />
              <p className="small">{list.map((s: any) => s.name).join(", ")}</p>
            </div>, },
          ]}
          finish={<>
            <Button busy={busy === "download" && "Getting their records…"} onClick={download}>Download their records</Button>
            <Button variant="danger" busy={busy === "delete" && "Deleting…"} onClick={remove}>Delete for good</Button>
          </>} />
      )}
    </section>
  );
}

// Someone still listed as current: a course that never ends, or one student.
function StillCurrent({ setD }: { setD: (d: any) => void }) {
  const merge = useMerge();
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const L = useQuery<any>({ queryKey: ["/api/cleanup/lingering"], enabled: open });
  const [term, setTerm] = useState("");
  const [hits, setHits] = useState<any[] | null>(null);
  const [day, setDay] = useState(new Date().toLocaleDateString("en-CA"));
  const ignoredIds = (L.data?.ignored || []).map((c: any) => c.id);
  const saveIgnored = async (ids: any[], said: string) => {
    try { merge(await api<any>("/api/settings/planner", { values: { not_current_courses: ids } })); toast(said);
      await Promise.all([qc.invalidateQueries({ queryKey: ["/api/cleanup/lingering"] }), qc.invalidateQueries({ queryKey: ["/api/cleanup/former"] })]); }
    catch (e) { toast((e as Error).message, { kind: "error" }); }
  };
  const line = (c: any) => `${c.code ? `${c.code} ` : ""}${c.name}${c.term ? ` (${c.term})` : ""}`;
  return (
    <details className="still-current" open={open || undefined} onToggle={(e) => setOpen((e.target as HTMLDetailsElement).open)}>
      <summary>Someone who's left still shows as current?</summary>
      {open ? <div className="still-body">
        <h3 className="sub-h">A course students stay in</h3>
        <p className="hint">Students are current while they're in any active course. If they stay enrolled in one that never ends (Health, an advisory) after they've left, it keeps them current. Courses that are the only one for some students:</p>
        {L.isPending ? <Loading label="Looking at courses…" /> : L.error ? <Notice tone="error">{(L.error as Error).message}</Notice> : <>
          {L.data.courses.length ? <ul className="plain still-list">{L.data.courses.map((c: any) => <li key={c.id}>
            <div className="todo-main"><strong>{line(c)}</strong><span className="muted small">{plural(c.only, "student")} in only this course{c.names.length ? `: ${c.names.join(", ")}${c.only > c.names.length ? "…" : ""}` : ""}, {c.students} in it in all</span></div>
            <Button onClick={() => saveIgnored([...ignoredIds, c.id], `${line(c)} no longer makes anyone current.`)}>Doesn't count</Button></li>)}</ul>
            : <p className="muted">No course is the only one keeping anyone current.</p>}
          {L.data.ignored.length ? <><p className="muted small">Not counted:</p><ul className="plain still-list">{L.data.ignored.map((c: any) => <li key={c.id}>
            <span className="todo-main">{line(c)}</span><Button variant="quiet" onClick={() => saveIgnored(ignoredIds.filter((i: any) => i !== c.id), `${line(c)} counts again.`)}>Count it again</Button></li>)}</ul></> : null}
        </>}
        <h3 className="sub-h">One student</h3>
        <p className="hint">Mark someone as left when Canvas still has them in a course. Insights treats them as a former student from that date; Canvas isn't changed, so remove them from the course there too.</p>
        <div className="row wrap">
          <input type="search" placeholder="Find a current student" aria-label="Find a current student" data-filter="" value={term} onChange={async (e) => {
            const v = e.target.value; setTerm(v);
            if (v.trim().length < 2) { setHits(null); return; }
            try { const r = await api<any>(`/api/cleanup/current?q=${encodeURIComponent(v.trim())}`); setHits(r.students); } catch (er) { toast((er as Error).message, { kind: "error" }); }
          }} />
          <label className="wr-due">Left on <input type="date" data-filter="" value={day} onChange={(e) => setDay(e.target.value)} /></label>
        </div>
        {hits ? <ul className="plain still-list">{hits.length ? hits.map((s: any) => <li key={s.id}>
          <span className="todo-main"><strong>{s.name}</strong><span className="muted small"> {s.email || ""}</span></span>
          <Button onClick={async () => { try { setD(await api<any>("/api/cleanup/left", { id: s.id, on: day })); setHits(null); setTerm(""); toast(`${s.name} is now listed as a former student.`); } catch (e) { toast((e as Error).message, { kind: "error" }); } }}>Mark as left</Button>
        </li>) : <li className="muted">No current student by that name.</li>}</ul> : null}
      </div> : null}
    </details>
  );
}

// Slack: connect the school's workspace with a bot token from an app made from Insights' manifest.
function SlackSection() {
  const qc = useQueryClient();
  const q = useQuery<any>({ queryKey: ["/api/slack"] });
  const [token, setToken] = useState("");
  const [busy, setBusy] = useState("");
  const confirm = useConfirm();
  const tokenId = useId();
  const send = async (body: any, doing: string, said: string) => {
    setBusy(doing);
    try { qc.setQueryData(["/api/slack"], await api<any>("/api/slack", body)); toast(said); setToken(""); }
    catch (e) { toast((e as Error).message, { kind: "error" }); }
    finally { setBusy(""); }
  };
  const copy = async (text: string) => {
    try { await navigator.clipboard.writeText(text); toast("Manifest copied."); } catch { toast("Select the text and copy it.", { kind: "error" }); }
  };
  if (q.isPending) return <Section title="Slack"><Loading /></Section>;
  if (q.error) return null;
  const s = q.data;
  return (
    <Section title="Slack" hint="Staff can get what reaches their notification bell as Slack messages too, or instead of email. Each person chooses on Your settings; students are never sent Slack messages. Insights finds people in Slack by the email Canvas has for them.">
      {s.connected ? <>
        {s.failing ? <Notice tone="error">Slack has stopped accepting messages from Insights: {s.failing} Connect it again with a new token.</Notice> : null}
        <p>Connected to <strong>{s.team}</strong>{s.by ? <> by {s.by}</> : null}{s.at ? <>, {new Date(s.at).toLocaleDateString(undefined, { month: "long", day: "numeric", year: "numeric" })}</> : null}.</p>
        <p className="slack-actions">
          <Button busy={busy === "test"} onClick={() => send({ test: true }, "test", "Sent. Look for it in Slack.")}>Send me a test message</Button>
          <Button variant="quiet" busy={busy === "off"} onClick={async () => {
            if (await confirm({ title: "Disconnect Slack?", body: "Nobody gets Slack messages from Insights until it's connected again. Email and Canvas messages carry on.", yes: "Disconnect" }))
              send({ disconnect: true }, "off", "Slack disconnected.");
          }}>Disconnect</Button>
        </p>
      </> : null}
      {!s.connected || s.failing ? <>
        <ol className="slack-steps">
          <li>In Slack, go to <a href="https://api.slack.com/apps?new_app=1" target="_blank" rel="noopener noreferrer">api.slack.com/apps</a>, choose <strong>Create New App</strong>, then <strong>From a manifest</strong>, and pick your workspace.</li>
          <li>Paste this manifest (it asks only to send messages and to find people by email), then <strong>Create</strong>.
            <pre className="slack-manifest" tabIndex={0}>{s.manifest}</pre>
            <Button size="small" onClick={() => copy(s.manifest)}>Copy the manifest</Button></li>
          <li>Choose <strong>Install to Workspace</strong> and allow it. A Slack admin may need to approve it.</li>
          <li>Under <strong>OAuth &amp; Permissions</strong>, copy the <strong>Bot User OAuth Token</strong> (it starts with xoxb-) and paste it here.</li>
        </ol>
        <div className="field"><label htmlFor={tokenId}>Bot User OAuth Token</label>
          <div className="slack-token"><input id={tokenId} type="password" autoComplete="off" spellCheck={false} placeholder="xoxb-…" value={token} onChange={(e) => setToken(e.target.value.trim())} />
            <Button busy={busy === "connect"} disabled={!token} onClick={() => send({ token }, "connect", "Slack connected.")}>Connect Slack</Button></div>
          <p className="hint">Kept encrypted. Insights only ever sends direct messages from the app.</p></div>
      </> : null}
    </Section>
  );
}
