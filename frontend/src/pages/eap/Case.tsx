// One academic support plan: what's asked of the person reading it first,
// then the whole plan. The team edits; advisors, teachers and the student
// read and do their own part.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate } from "react-router";
import { api } from "../../lib/api";
import { useUnsavedGuard } from "../../lib/state";
import { shortDate } from "../../lib/time";
import { Asked, FullHeading } from "../../ui/asked";
import { Button, Check, Labelled, Notice, Select, Sheet, Tag, TextArea, TextInput, cx, plural } from "../../ui/basics";
import { useConfirm } from "../../ui/overlay";
import { toast } from "../../ui/toast";
import { clock, day } from "../requests/util";
import { LIST, todayIso } from "./util";

const OWNERS: Record<string, string> = { student: "Student", teacher: "Teachers", advisor: "Advisor", team: "Support team" };
const STATUS_TONE: Record<string, "amber" | "green" | "ink" | undefined> = { open: "amber", monitoring: "ink", closed: "green" };

export function KindTag({ k }: { k: string }) { return <Tag tone={k === "warning" ? "red" : k === "dca" ? "amber" : "ink"}>{k === "warning" ? "Academic Warning" : k === "dca" ? "DCA" : "EAP"}</Tag>; }
export function StatusTag({ base, s }: { base: any; s: string }) { return <Tag tone={STATUS_TONE[s]}>{base.statuses[s] || s}</Tag>; }

/** Late plus missing work at each of the last check-ins. */
export function Trend({ points }: { points: any[] }) {
  const pts = (points || []).filter(Boolean);
  if (!pts.length) return <span className="u-muted u-small">No check-ins yet</span>;
  return (
    <span className="ea-trend">{pts.map((p, i) => (
      <span key={i} title={`${shortDate(p.at)}: ${p.missing} missing, ${p.late} late, ${p.low} low`}>
        <strong className={i && p.missing + p.late < pts[i - 1].missing + pts[i - 1].late ? "down" : i && p.missing + p.late > pts[i - 1].missing + pts[i - 1].late ? "up" : undefined}>{p.missing + p.late}</strong>
        {i < pts.length - 1 ? <span className="u-muted" aria-hidden="true"> → </span> : null}
      </span>
    ))}</span>
  );
}

function useSave(c: any) {
  const qc = useQueryClient();
  const set = (out: any) => { qc.setQueryData([`/api/eap/cases/${encodeURIComponent(c.id)}`], out); qc.invalidateQueries({ queryKey: [LIST] }); };
  const call = async (path: string, body: unknown, done?: string) => {
    try { const out = await api<any>(`/api/eap/cases/${c.id}${path}`, body); set(out); if (done) toast(done); return out; }
    catch (e) { toast((e as Error).message, { kind: "error" }); return null; }
  };
  return { set, call };
}

export function Case({ base, c, compact }: { base: any; c: any; compact?: boolean }) {
  const t = c.relation === "team", stu = c.relation === "student";
  const seesAll = !!c.checkins && !stu;
  const intro: Record<string, string> = {
    teacher: `You teach ${c.student_name}, so you can read their whole plan. Add a quick note in Notes when something happens: they came to office hours, caught up on work, or you're worried.`,
    advisor: `You advise ${c.student_name}. Here's their whole plan, to read.`,
    student: "This is your plan for getting back on track, worked out with your advisor and the academic support team. It has your steps, where to get help, and when you'll check in.",
  };
  const head = (
    <>
      <div className="u-row ea-head"><KindTag k={c.kind} /><StatusTag base={base} s={c.status} />
        <span className="u-muted u-small">{c.confirmed_by ? `Confirmed by ${c.confirmed_by}, ${shortDate(c.confirmed_at)}` : "Not confirmed yet"}</span></div>
      <Sheet title="Why">
        <ul className="ea-why">{c.reasons.map((r: string) => <li key={r}>{r}</li>)}</ul>
        {c.reason_note ? <p className="ea-text">{c.reason_note}</p> : null}
        {c.period ? <p className="u-muted u-small">Grading period: {c.period}</p> : null}
        {c.course ? <p className="u-muted u-small">Course: {c.course}</p> : null}
      </Sheet>
    </>
  );
  return (
    <div className="u-stack ea-case">
      {t && !c.shared_with_student ? <Notice tone="warn">{c.student_name} can't see this plan yet. Share it from Team, at the bottom, once you've met with them.</Notice> : null}
      {t ? head : <AskedOfYou base={base} c={c} />}
      {!t && c.relation === "teacher" && !seesAll ? null : <>
        {!t ? <><FullHeading hint={intro[c.relation]}>{stu ? "Your whole plan" : "The full plan"}</FullHeading>{head}</> : null}
        <PlanCard base={base} c={c} />
        <Times base={base} c={c} />
        {!stu ? <Reflection c={c} /> : null}
        {stu ? <StudentCheckins c={c} /> : null}
        {!stu ? <>
          <Notes c={c} me={base.me} />
          <Meeting base={base} c={c} />
          <Checkins base={base} c={c} />
          <InputCard c={c} />
        </> : null}
        {t ? <><Family c={c} />{compact ? null : <Team base={base} c={c} />}</> : null}
      </>}
    </div>
  );
}

// --- Asked of you ----------------------------------------------------------------------

function WriteBox({ value, placeholder, label, save, url, c }: { value: string; placeholder: string; label: string; save: string; url: string; c: any }) {
  const { call } = useSave(c);
  const [text, setText] = useState(value || "");
  const [busy, setBusy] = useState(false);
  useUnsavedGuard(text !== (value || ""));
  return (
    <div className="u-stack">
      <TextArea rows={4} maxLength={4000} aria-label={label} placeholder={placeholder} value={text} onChange={setText} keep={`eap:${url}`} />
      <div className="u-row end"><Button variant="primary" disabled={text === (value || "")} busy={busy && "Saving…"} onClick={async () => { setBusy(true); await call(url, { text }, "Saved."); setBusy(false); }}>{value ? "Save changes" : save}</Button></div>
    </div>
  );
}

function Steps({ c, steps, canTick }: { c: any; steps: any[]; canTick: boolean }) {
  const qc = useQueryClient();
  const { set } = useSave(c);
  const tick = async (a: any, done: boolean) => {
    const key = [`/api/eap/cases/${encodeURIComponent(c.id)}`];
    const before = qc.getQueryData(key);
    qc.setQueryData(key, { ...c, actions: c.actions.map((x: any) => (x.id === a.id ? { ...x, done } : x)) });
    try { set(await api(`/api/eap/cases/${c.id}/actions/${a.id}`, { done })); } catch (e) { qc.setQueryData(key, before); toast((e as Error).message, { kind: "error" }); }
  };
  return (
    <ul className="ea-steps">{steps.map((a) => (
      <li key={a.id} className={a.done ? "done" : undefined}>
        <input type="checkbox" checked={!!a.done} disabled={!canTick} aria-label={`Done: ${a.text}`} onChange={(e) => tick(a, e.target.checked)} />
        <div><span className="ea-step-text">{a.text}</span>
          <span className="u-muted u-small" style={{ display: "block" }}>{[OWNERS[a.owner] && !canTick ? OWNERS[a.owner] : "", a.due ? `by ${day(a.due)}` : "", a.done && a.done_at ? `done ${shortDate(a.done_at)}` : ""].filter(Boolean).join(", ")}</span></div>
      </li>
    ))}</ul>
  );
}

function AskedOfYou({ c }: { base: any; c: any }) {
  const rel = c.relation, name = c.student_name;
  const items: { key: string; title: string; sub?: string; done: boolean; body: React.ReactNode }[] = [];
  if (rel === "advisor") {
    const a = c.advisor_input || {};
    items.push({ key: "adv", title: `Your input as ${name}'s advisor`, sub: a.at ? `saved ${shortDate(a.at)}` : "what you see across their classes and in advisory", done: !!a.text,
      body: <WriteBox c={c} value={a.text} label="Advisor input" save="Save my input" url="/advisor-input" placeholder="What you're seeing across their classes and in advisory, and what would help." /> });
  }
  for (const r of (c.input || []).filter((x: any) => (c.my_input || []).includes(x.course_id))) {
    items.push({ key: `in${r.course_id}`, title: `Your input on ${r.name}`, sub: r.at ? `saved ${shortDate(r.at)}` : `asked ${shortDate(r.asked_at)}`, done: !!r.text,
      body: <WriteBox c={c} value={r.text} label={`Input on ${r.name}`} save="Save my input" url={`/input/${r.course_id}`} placeholder={`What you're seeing in ${r.name}, and what would help.`} /> });
  }
  if (rel === "student") {
    const r = c.reflection || {};
    items.push({ key: "refl", title: "Write your reflection", sub: r.at ? `saved ${shortDate(r.at)}` : "", done: !!r.text,
      body: <WriteBox c={c} value={r.text} label="Your reflection" save="Save my reflection" url="/reflection" placeholder="What's been getting in the way? What will you do differently, and what would help?" /> });
  }
  const steps = (c.actions || []).filter((a: any) => a.owner === rel);
  if (steps.length) {
    const open = steps.filter((a: any) => !a.done).length;
    items.push({ key: "steps", title: rel === "student" ? "Your steps" : rel === "advisor" ? "Your steps as advisor" : `Steps for ${name}'s teachers`, sub: open ? `${plural(open, "step")} to do` : "all done", done: !open,
      body: <Steps c={c} steps={steps} canTick={rel === "student" || rel === "advisor"} /> });
  }
  const lede = { advisor: `What ${name}'s plan needs from you. The whole plan is below.`,
    teacher: c.checkins ? `What ${name}'s plan needs from you. The whole plan is below.` : `The academic support team asked for your part of ${name}'s plan. You see only that part.`,
    student: "Your part of your plan. The whole plan is below." }[rel as string];
  return <Asked lede={lede} items={items} none={rel === "teacher" ? "Nothing is asked of you on this plan. You can still add a quick note below." : "Nothing is asked of you on this plan right now."} />;
}

// --- The plan ----------------------------------------------------------------------------

function PlanCard({ base, c }: { base: any; c: any }) {
  const t = c.relation === "team";
  const { call } = useSave(c);
  const [list, setList] = useState<any[]>(() => c.actions.map((a: any) => ({ ...a })));
  const [procs, setProcs] = useState<Set<string>>(() => new Set(c.procedures));
  const [details, setDetails] = useState<Record<string, string>>(() => { const d = { ...(c.procedure_details || {}) }; if (c.other_procedure && d[c.other_procedure]) d.__other = d[c.other_procedure]; return d; });
  const [other, setOther] = useState(c.other_procedure || "");
  const [longTerm, setLongTerm] = useState(c.long_term || "");
  const [text, setText] = useState("");
  const [owner, setOwner] = useState("student");
  const [due, setDue] = useState("");
  const [dirty, setDirty] = useState(false);
  const [busy, setBusy] = useState(false);
  useUnsavedGuard(dirty);
  const mark = () => setDirty(true);
  if (!t) {
    const all = [...c.procedures, c.other_procedure].filter(Boolean);
    return (
      <Sheet title="The plan">
        <div className="u-stack">
          <h3 className="ea-sub">Immediate steps</h3>
          {c.actions.length ? <Steps c={c} steps={c.actions} canTick={false} /> : <p className="u-muted">Your team is putting the steps together.</p>}
          <h3 className="ea-sub">Procedures</h3>
          {all.length ? <ul className="ea-procs">{all.map((p: string) => <li key={p}>{p}{c.procedure_details?.[p] ? <span className="u-muted u-small" style={{ display: "block" }}>{c.procedure_details[p]}</span> : null}</li>)}</ul> : <p className="u-muted">None set.</p>}
          <h3 className="ea-sub">Longer term</h3>
          <p className={c.long_term ? "ea-text" : "u-muted"}>{c.long_term || "Not written yet."}</p>
        </div>
      </Sheet>
    );
  }
  const save = async () => {
    setBusy(true);
    const keep: Record<string, string> = {};
    [...procs].forEach((p) => { if ((details[p] || "").trim()) keep[p] = details[p].trim(); });
    if (other.trim() && (details.__other || "").trim()) keep[other.trim()] = details.__other.trim();
    const out = await call("", { actions: list, procedures: [...procs], other_procedure: other, procedure_details: keep, long_term: longTerm }, "Plan saved.");
    if (out) { setDirty(false); setList(out.actions.map((a: any) => ({ ...a }))); }
    setBusy(false);
  };
  const add = () => { if (!text.trim()) return; setList([...list, { text: text.trim(), owner, due, done: false }]); setText(""); setDue(""); mark(); };
  return (
    <Sheet title="The plan">
      <div className="u-stack">
        <h3 className="ea-sub">Immediate steps</h3>
        {list.length ? <ul className="ea-steps edit">{list.map((a, i) => (
          <li key={a.id || `n${i}`} className={a.done ? "done" : undefined}>
            <input type="checkbox" checked={!!a.done} aria-label={`Done: ${a.text}`} onChange={(e) => { setList(list.map((x, n) => (n === i ? { ...x, done: e.target.checked } : x))); mark(); }} />
            <div><span className="ea-step-text">{a.text}</span><span className="u-muted u-small" style={{ display: "block" }}>{OWNERS[a.owner]}{a.due ? `, by ${day(a.due)}` : ""}{a.done && a.done_at ? `, done ${shortDate(a.done_at)}` : ""}</span></div>
            <Button variant="quiet" size="small" onClick={() => { setList(list.filter((_, n) => n !== i)); mark(); }}>Remove</Button>
          </li>
        ))}</ul> : <p className="u-muted">No actions yet. Add the immediate corrective steps agreed at the meeting.</p>}
        <div className="u-row ea-add">
          <TextInput value={text} onChange={setText} maxLength={500} placeholder="e.g. Turn in the two missing labs" aria-label="New action" onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); add(); } }} />
          <Select auto aria-label="Who" value={owner} onChange={setOwner} options={Object.entries(OWNERS)} />
          <TextInput type="date" aria-label="By" value={due} onChange={setDue} style={{ width: 150 }} />
          <Button disabled={!text.trim()} onClick={add}>Add</Button>
        </div>
        <h3 className="ea-sub">Procedures</h3>
        <div className="ea-procs-edit">
          {base.procedures.map((p: string) => (
            <div key={p} className="ea-proc">
              <Check checked={procs.has(p)} onChange={(v) => { const n = new Set(procs); if (v) n.add(p); else n.delete(p); setProcs(n); mark(); }}>{p}</Check>
              {procs.has(p) ? <TextInput maxLength={500} value={details[p] || ""} aria-label={`When and where: ${p}`} placeholder="When and where, e.g. Ms. Rivera: Tue & Thu 3:15–3:45, Room 204" onChange={(v) => { setDetails({ ...details, [p]: v }); mark(); }} /> : null}
            </div>
          ))}
          <div className="ea-proc">
            <TextInput maxLength={500} value={other} aria-label="Other procedure" placeholder="Other, recommended by the Director of Student Support" onChange={(v) => { setOther(v); mark(); }} />
            {other.trim() ? <TextInput maxLength={500} value={details.__other || ""} aria-label="When and where: other" placeholder="When and where" onChange={(v) => { setDetails({ ...details, __other: v }); mark(); }} /> : null}
          </div>
        </div>
        <h3 className="ea-sub">Longer term</h3>
        <TextArea rows={3} maxLength={4000} value={longTerm} aria-label="Longer term" placeholder="The longer-term plan for the causes" onChange={(v) => { setLongTerm(v); mark(); }} />
        <div className="u-row end">{dirty ? <span className="u-muted u-small" role="status">Not saved yet.</span> : null}<Button variant="primary" disabled={!dirty} busy={busy && "Saving…"} onClick={save}>Save the plan</Button></div>
      </div>
    </Sheet>
  );
}

// --- Times ---------------------------------------------------------------------------------

function Times({ base, c }: { base: any; c: any }) {
  const t = c.relation === "team", stu = c.relation === "student";
  const { call } = useSave(c);
  const today = todayIso();
  const upcoming = (c.times || []).slice().sort((a: any, b: any) => (a.date + a.start).localeCompare(b.date + b.start)).filter((x: any) => (x.weekly_until || x.date) >= today);
  if (!t && !upcoming.length) return null;
  const label = (x: any) => `${x.kind === "other" ? x.title : base.time_kinds[x.kind]}${x.with_name ? ` with ${x.with_name}` : ""}`;
  return (
    <Sheet title={stu ? "Your times" : "Times"} hint={stu ? "Where you need to be, and when. They're in your Canvas Calendar too." : undefined}>
      <div className="u-stack">
        {upcoming.length ? <ul className="ea-times">{upcoming.map((x: any) => (
          <li key={x.id}>
            <div>
              <strong>{label(x)}</strong>
              <span className="u-small" style={{ display: "block" }}>{x.weekly_until ? `Every ${new Date(x.date + "T12:00").toLocaleDateString(undefined, { weekday: "long" })} from ${day(x.date)} to ${day(x.weekly_until)}` : day(x.date)}, {clock(x.start)} ({x.minutes} min){x.where ? `, ${x.where}` : ""}</span>
              <span className="u-muted u-small" style={{ display: "block" }}>{stu ? (x.in_canvas ? "In your Canvas Calendar" : "")
                : [x.in_canvas ? "On their Canvas Calendar" : c.shared_with_student ? "Goes on their Canvas Calendar next time they open Insights" : "Goes on their Canvas Calendar when you share the plan", x.invited?.length ? "Google Calendar invite sent" : ""].filter(Boolean).join(". ")}</span>
            </div>
            {t ? <Button variant="quiet" size="small" onClick={() => call(`/times/${x.id}/cancel`, {}, "Cancelled.")}>Cancel</Button> : null}
          </li>
        ))}</ul> : <p className="u-muted">No times set. Add check-ins, office hours or tutoring the student should come to.</p>}
        {t ? <AddTime base={base} c={c} /> : null}
      </div>
    </Sheet>
  );
}

function AddTime({ base, c }: { base: any; c: any }) {
  const { call } = useSave(c);
  const courses = useQuery<any>({ queryKey: [`/api/eap/cases/${c.id}/courses`], staleTime: 10 * 60_000 });
  const [kind, setKind] = useState(Object.keys(base.time_kinds)[0]);
  const [title, setTitle] = useState("");
  const [who, setWho] = useState("me");
  const [whoName, setWhoName] = useState("");
  const [date, setDate] = useState("");
  const [start, setStart] = useState("");
  const [mins, setMins] = useState("30");
  const [where, setWhere] = useState("");
  const [weekly, setWeekly] = useState(false);
  const [until, setUntil] = useState("");
  const [busy, setBusy] = useState(false);
  const teachers: [string, string, string][] = [];
  const seen = new Set();
  (courses.data?.courses || []).forEach((co: any) => co.teacher_ids.forEach((id: any, i: number) => { if (!seen.has(id)) { seen.add(id); teachers.push([`t${id}`, `${co.teachers[i]} (${co.name})`, co.teachers[i]]); } }));
  const add = async () => {
    const body: any = { kind, title, date, start, minutes: mins, where, weekly_until: weekly ? until : "" };
    if (who === "me") body.with_me = true;
    else if (who === "other") body.with_name = whoName;
    else { body.with_id = who.slice(1); body.with_name = teachers.find((x) => x[0] === who)?.[2]; }
    setBusy(true);
    const out = await call("/times", body);
    if (out) { toast(out.calendar ? "Added, and sent calendar invites." : "Added."); setDate(""); setStart(""); setWhere(""); setTitle(""); }
    setBusy(false);
  };
  return (
    <details className="ea-addtime">
      <summary>Add a time</summary>
      <div className="u-stack" style={{ marginTop: 10 }}>
        <div className="u-row">
          <Select auto aria-label="What" value={kind} onChange={setKind} options={Object.entries(base.time_kinds as Record<string, string>)} />
          {kind === "other" ? <TextInput maxLength={120} placeholder="What" aria-label="What it's for" value={title} onChange={setTitle} style={{ width: 180 }} /> : null}
          <label className="u-row u-small">With <Select auto aria-label="With" value={who} onChange={setWho} options={[["me", "Me"], ...teachers.map(([v, l]) => [v, l] as [string, string]), ["other", "Someone else…"]]} /></label>
          {who === "other" ? <TextInput maxLength={200} placeholder="Their name" aria-label="With whom" value={whoName} onChange={setWhoName} style={{ width: 180 }} /> : null}
        </div>
        <div className="u-row">
          <TextInput type="date" aria-label="Day" min={todayIso()} value={date} onChange={setDate} style={{ width: 160 }} />
          <TextInput type="time" aria-label="Start" step={300} value={start} onChange={setStart} style={{ width: 130 }} />
          <Select auto aria-label="How long" value={mins} onChange={setMins} options={[15, 20, 30, 45, 60, 90].map((n) => [String(n), `${n} min`] as [string, string])} />
          <TextInput maxLength={200} placeholder="Where, e.g. Room 204" aria-label="Where" value={where} onChange={setWhere} style={{ width: 200 }} />
        </div>
        <div className="u-row">
          <Check checked={weekly} onChange={setWeekly}>Every week until</Check>
          {weekly ? <TextInput type="date" aria-label="Until" value={until} onChange={setUntil} style={{ width: 160 }} /> : null}
          <span className="u-grow" />
          <Button variant="primary" disabled={!date || !start} busy={busy && "Adding…"} onClick={add}>Add</Button>
        </div>
        <p className="u-fine">It goes on the student's Canvas Calendar once the plan is shared.{base.google_calendar ? ` Google Calendar invites go to you, the teacher it's with${base.students_hear ? " and the student" : " (and the student, once messages to students are on in Settings)"}.` : ""} The event just says what and where, never that it's a support plan.</p>
      </div>
    </details>
  );
}

// --- Reflection, check-ins, notes, meeting, input --------------------------------------------

function Reflection({ c }: { c: any }) {
  const r = c.reflection || {};
  return (
    <Sheet title="Student reflection">
      {c.relation === "team" ? <WriteBox c={c} value={r.text} label="Student reflection" save="Save the reflection" url="/reflection" placeholder="What's been getting in the way? What will you do differently, and what would help?" />
        : <p className={r.text ? "ea-text" : "u-muted"}>{r.text || "Not written yet."}</p>}
      {r.at ? <p className="u-fine">Written {shortDate(r.at)}{r.by ? ` by ${r.by}` : ""}</p> : null}
    </Sheet>
  );
}

const snapLine = (s: any) => `${s.missing} missing, ${s.late} late, ${s.low} at C- or lower`;

function StudentCheckins({ c }: { c: any }) {
  const cis = (c.checkins || []).filter((x: any) => x.snapshot || x.student_note);
  if (!cis.length && !c.next_checkin) return null;
  return (
    <Sheet title="Check-ins">
      <div className="u-stack">
        {c.next_checkin ? <p>Next check-in: <strong>{day(c.next_checkin)}</strong></p> : null}
        {cis.filter((x: any) => x.snapshot).length > 1 ? <p className="u-small">Late and missing work at each check-in: <Trend points={cis.slice().reverse().map((x: any) => x.snapshot).filter(Boolean).slice(-8)} /></p> : null}
        <ol className="ea-checkins">{cis.map((x: any, i: number) => <li key={i}><span className="u-fine">{shortDate(x.at)}{x.snapshot ? `, ${snapLine(x.snapshot)}` : ""}</span>{x.student_note ? <p className="ea-text">{x.student_note}</p> : null}</li>)}</ol>
      </div>
    </Sheet>
  );
}

function Snap({ base, s }: { base: any; s: any }) {
  if (!s?.courses) return null;
  return (
    <div className="u-table-wrap"><table className="u-table ea-snap">
      <thead><tr><th scope="col">Course</th><th scope="col" className="num">Grade</th><th scope="col" className="num">Missing</th><th scope="col" className="num">Late</th><th scope="col" className="num">C- or lower</th></tr></thead>
      <tbody>{s.courses.map((r: any) => <tr key={r.name}><th scope="row">{r.name}</th>
        <td className={cx("num", r.score !== null && r.score !== undefined && r.score < base.cutoff && "ea-hot")}>{r.score === null || r.score === undefined ? "–" : `${Math.round(r.score)}%`}</td>
        {["missing", "late", "low"].map((k) => <td key={k} className={cx("num", !r[k] && "u-muted")}>{r.unreadable ? "?" : r[k]}</td>)}</tr>)}</tbody>
    </table></div>
  );
}

function Checkins({ base, c }: { base: any; c: any }) {
  const { call } = useSave(c);
  const [note, setNote] = useState("");
  const [forStudent, setForStudent] = useState("");
  const [next, setNext] = useState(c.next_checkin || "");
  const [snap, setSnap] = useState(true);
  const [busy, setBusy] = useState(false);
  const cis = c.checkins || [];
  const canAdd = c.relation === "team" || c.relation === "advisor";
  return (
    <Sheet title="Check-ins">
      <div className="u-stack">
        {cis.length > 1 ? <p className="u-small">Late and missing work at each check-in: <Trend points={cis.slice().reverse().map((x: any) => x.snapshot).filter(Boolean).slice(-8)} /></p> : null}
        {canAdd ? <>
          <TextArea rows={2} maxLength={4000} value={note} onChange={setNote} keep={`eap-checkin:${c.id}`} aria-label="Check-in note" placeholder="How it's going: what changed, what's next. Not shown to the student." />
          <TextInput maxLength={1000} value={forStudent} onChange={setForStudent} aria-label="Note for the student" placeholder="Optional note the student sees, e.g. Great week: both labs in." />
          <div className="u-row">
            <Check checked={snap} onChange={setSnap}>Read grades and missing work from Canvas</Check>
            {c.relation === "team" ? <label className="u-row u-small">Next check-in <TextInput type="date" value={next} onChange={setNext} style={{ width: 160 }} /></label> : null}
            <span className="u-grow" />
            <Button variant="primary" busy={busy && (snap ? "Reading Canvas…" : "Saving…")} onClick={async () => {
              setBusy(true);
              if (await call("/checkins", { note, student_note: forStudent, snapshot: snap, next_checkin: next }, "Check-in added.")) { setNote(""); setForStudent(""); }
              setBusy(false);
            }}>Add check-in</Button>
          </div>
        </> : null}
        {!cis.length ? <p className="u-muted">No check-ins yet.</p> : (
          <ol className="ea-checkins">{cis.map((x: any, i: number) => (
            <li key={i}>
              <span className="u-fine">{shortDate(x.at)}, {x.by}{x.snapshot ? `. ${snapLine(x.snapshot)}` : ""}</span>
              {x.note ? <p className="ea-text">{x.note}</p> : null}
              {x.student_note ? <p className="u-muted u-small">For the student: {x.student_note}</p> : null}
              {x.snapshot ? <details><summary className="u-small">By course</summary><Snap base={base} s={x.snapshot} /></details> : null}
            </li>
          ))}</ol>
        )}
      </div>
    </Sheet>
  );
}

function Notes({ c, me }: { c: any; me: any }) {
  const { call } = useSave(c);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState("");
  const kinds = (c.note_kinds || {}) as Record<string, string>;
  const send = async (kind: string) => { setBusy(kind); if (await call("/notes", { kind, text }, "Note added.")) setText(""); setBusy(""); };
  const notes = c.notes || [];
  return (
    <Sheet title="Notes from teachers and staff" hint="Seen by the student's teachers, advisor and the academic support team. Not by the student.">
      <div className="u-stack">
        <TextInput maxLength={2000} value={text} onChange={setText} aria-label="Detail for the note" placeholder="Optional detail, added to the button you pick, e.g. Worked on factoring" />
        <div className="u-row">
          {Object.entries(kinds).filter(([k]) => k !== "note").map(([k, l]) => <Button key={k} size="small" busy={busy === k && "Saving…"} onClick={() => send(k)}>{l}</Button>)}
          <Button variant="primary" size="small" disabled={!text.trim()} busy={busy === "note" && "Saving…"} onClick={() => send("note")}>Add note</Button>
        </div>
        {notes.length ? <ul className="ea-notes">{notes.map((n: any) => (
          <li key={n.id}>
            <div><span className="u-fine">{shortDate(n.at)}, {n.by}</span>
              <p>{n.kind !== "note" ? <strong>{kinds[n.kind] || n.kind}</strong> : null}{n.kind !== "note" && n.text ? ": " : ""}{n.text || ""}</p></div>
            {c.relation === "team" || n.by_id === me.id ? <Button variant="quiet" size="small" onClick={() => call(`/notes/${n.id}/delete`, {}, "Note removed.")}>Remove</Button> : null}
          </li>
        ))}</ul> : <p className="u-muted">No notes yet.</p>}
      </div>
    </Sheet>
  );
}

function Meeting({ base, c }: { base: any; c: any }) {
  const m = c.meeting || {};
  const { call } = useSave(c);
  const [date, setDate] = useState(m.date || "");
  const [who, setWho] = useState(m.attendees || "");
  const [notes, setNotes] = useState(m.notes || "");
  const [causes, setCauses] = useState<string[]>(c.causes || []);
  const [causeNote, setCauseNote] = useState(c.causes_note || "");
  const [dirty, setDirty] = useState(false);
  const [busy, setBusy] = useState(false);
  useUnsavedGuard(dirty);
  if (c.relation !== "team") {
    const names = (c.causes || []).map((k: string) => base.causes[k] || k);
    return (
      <Sheet title="The meeting">
        {[m.date ? day(m.date) : "", m.attendees || ""].filter(Boolean).length ? <p className="u-muted u-small">{[m.date ? day(m.date) : "", m.attendees || ""].filter(Boolean).join(". ")}</p> : null}
        <p className={m.notes ? "ea-text" : "u-muted"}>{m.notes || "No notes from the meeting yet."}</p>
        {names.length ? <p><strong>Possible causes:</strong> {names.join(", ")}</p> : null}
      </Sheet>
    );
  }
  const d = (fn: () => void) => { fn(); setDirty(true); };
  return (
    <Sheet title="The meeting">
      <div className="u-stack">
        <div className="u-form-grid">
          <Labelled label="Date">{(i) => <TextInput id={i} type="date" value={date} onChange={(v) => d(() => setDate(v))} />}</Labelled>
          <Labelled label="Who was there">{(i) => <TextInput id={i} maxLength={500} value={who} onChange={(v) => d(() => setWho(v))} placeholder="Student, advisor, Academic Dean, Director of Student Support" />}</Labelled>
        </div>
        <Labelled label="Notes" wide>{(i) => <TextArea id={i} rows={4} maxLength={4000} value={notes} onChange={(v) => d(() => setNotes(v))} placeholder="What was discussed: behaviors and outcomes tracked, what's going on." />}</Labelled>
        <fieldset className="ea-fieldset"><legend className="u-label">Possible causes (not shown to the student)</legend>
          <div className="u-row">{Object.entries(base.causes as Record<string, string>).map(([k, l]) => <Check key={k} checked={causes.includes(k)} onChange={(v) => d(() => setCauses(v ? [...causes, k] : causes.filter((x) => x !== k)))}>{l}</Check>)}</div></fieldset>
        <TextArea rows={2} maxLength={4000} value={causeNote} onChange={(v) => d(() => setCauseNote(v))} aria-label="Team note about causes" placeholder="Team only: anything about causes worth keeping. Keep health details out." />
        <div className="u-row end"><Button disabled={!dirty} busy={busy && "Saving…"} onClick={async () => {
          setBusy(true);
          if (await call("", { meeting: { date, attendees: who, notes }, causes, causes_note: causeNote }, "Meeting saved.")) setDirty(false);
          setBusy(false);
        }}>Save the meeting</Button></div>
      </div>
    </Sheet>
  );
}

function InputCard({ c }: { c: any }) {
  const t = c.relation === "team";
  const { call } = useSave(c);
  const rows = c.input || [];
  const adv = c.advisor_input || {};
  const [picking, setPicking] = useState(false);
  const courses = useQuery<any>({ queryKey: [`/api/eap/cases/${c.id}/courses`], enabled: picking, staleTime: 10 * 60_000 });
  const have = new Set(rows.map((r: any) => r.course_id));
  const choices = (courses.data?.courses || []).filter((x: any) => !have.has(x.id));
  const [ticked, setTicked] = useState<Set<number> | null>(null);
  const chosen = ticked || new Set<number>(choices.map((x: any) => x.id));
  const [busy, setBusy] = useState(false);
  return (
    <Sheet title="Input">
      <div className="u-stack">
        {t || adv.text ? (
          <div className="ea-input">
            <p className="ea-input-h"><strong>Advisor</strong> <span className="u-fine">{adv.by || c.advisor || ""}{adv.at ? `, ${shortDate(adv.at)}` : ""}</span></p>
            {t ? <WriteBox c={c} value={adv.text} label="Advisor input" save="Save input" url="/advisor-input" placeholder="What you're seeing across their classes and in advisory, and what would help." /> : <p className="ea-text">{adv.text}</p>}
          </div>
        ) : null}
        <h3 className="ea-sub">From teachers</h3>
        {!rows.length ? <p className="u-muted">No teacher input asked for.</p> : rows.map((r: any) => (
          <div key={r.course_id} className="ea-input">
            <p className="ea-input-h"><strong>{r.name}</strong> <span className="u-fine">{(r.teacher_names || []).join(", ")}{r.at ? `, ${shortDate(r.at)}` : `, asked ${shortDate(r.asked_at)}`}</span></p>
            {t ? <WriteBox c={c} value={r.text} label={`Input on ${r.name}`} save="Save input" url={`/input/${r.course_id}`} placeholder="What you're seeing, and what would help." /> : <p className={r.text ? "ea-text" : "u-muted"}>{r.text || "Not given yet."}</p>}
          </div>
        ))}
        {t ? (!picking ? <div><Button onClick={() => setPicking(true)}>Ask teachers for input</Button></div> : (
          <div className="ea-ask">
            {courses.isPending ? <p className="u-muted u-small">Reading classes…</p> : courses.error ? <Notice tone="error">{(courses.error as Error).message}</Notice>
              : choices.length ? choices.map((x: any) => <Check key={x.id} checked={chosen.has(x.id)} onChange={(v) => { const n = new Set(chosen); if (v) n.add(x.id); else n.delete(x.id); setTicked(n); }}>{x.name}{x.teachers.length ? <span className="u-muted"> {x.teachers.join(", ")}</span> : null}</Check>)
              : <p className="u-muted u-small">No other classes to ask.</p>}
            <div className="u-row end"><Button variant="quiet" onClick={() => { setPicking(false); setTicked(null); }}>Cancel</Button>
              <Button variant="primary" disabled={!chosen.size} busy={busy && "Sending…"} onClick={async () => {
                setBusy(true);
                const o = await call("/input", { course_ids: [...chosen].map(String) });
                if (o) { toast(`Asked ${plural(o.messaged, "class", "classes")}' teachers.`); setPicking(false); setTicked(null); }
                setBusy(false);
              }}>Send to the ticked classes' teachers</Button></div>
          </div>
        )) : null}
      </div>
    </Sheet>
  );
}

function Family({ c }: { c: any }) {
  const { call } = useSave(c);
  const [note, setNote] = useState("");
  return (
    <Sheet title="Contact with the family" hint="Team only. Families don't see Insights.">
      <div className="u-stack">
        <div className="u-row"><TextInput maxLength={2000} value={note} onChange={setNote} aria-label="Family contact" placeholder="e.g. Emailed parents about Academic Warning" style={{ flex: "1 1 300px" }} />
          <Button disabled={!note.trim()} onClick={async () => { if (await call("/family", { note }, "Logged.")) setNote(""); }}>Log it</Button></div>
        {(c.family || []).length ? <ul className="ea-notes">{c.family.map((f: any, i: number) => <li key={i}><div><span className="u-fine">{shortDate(f.at)}, {f.by}</span><p>{f.note}</p></div></li>)}</ul> : null}
      </div>
    </Sheet>
  );
}

function Team({ base, c }: { base: any; c: any }) {
  const { call } = useSave(c);
  const confirm = useConfirm();
  const nav = useNavigate();
  const qc = useQueryClient();
  return (
    <Sheet title="Team">
      <div className="u-stack">
        <div className="u-row">
          <label className="u-row u-small">Status <Select auto aria-label="Status" value={c.status} onChange={(v) => call("", { status: v }, "Status changed.")} options={Object.entries(base.statuses as Record<string, string>)} /></label>
          {c.confirmed_by ? null : <Button variant="primary" title="The Director of Student Support confirms the corrective action plan" onClick={() => call("", { confirm: true }, "Plan confirmed.")}>Confirm the plan</Button>}
        </div>
        {c.shared_with_student
          ? <div className="u-row between"><span className="u-small">{c.student_name} can see this plan: their steps, procedures, times, reflection and check-in counts; never the team's notes.</span><Button variant="quiet" onClick={() => call("", { shared_with_student: false }, "Hidden from the student.")}>Hide from the student</Button></div>
          : <div className="u-row between"><span className="u-small">Not shared with {c.student_name} yet. Share it once you've met, so they hear about it from a person first. Their times go on their calendar when you share.</span><Button variant="primary" onClick={() => call("", { shared_with_student: true }, "Shared with the student.")}>Share with the student</Button></div>}
        {(c.log || []).length ? <details className="ea-more"><summary>History</summary><ul className="ea-log">{c.log.map((h: any, i: number) => <li key={i}><span className="u-fine">{shortDate(h.at)}</span> {h.by}: {h.what}</li>)}</ul></details> : null}
        <div className="u-row end"><Button variant="danger" onClick={async () => {
          if (!(await confirm({ title: `Delete ${c.student_name}'s plan?`, body: "For good, with its notes and check-ins.", yes: "Delete it", no: "Keep it", danger: true }))) return;
          try { await api(`/api/eap/cases/${c.id}/delete`, {}); await qc.invalidateQueries({ queryKey: [LIST] }); toast("Deleted."); nav("/eap/all"); } catch (e) { toast((e as Error).message, { kind: "error" }); }
        }}>Delete this plan…</Button></div>
      </div>
    </Sheet>
  );
}
