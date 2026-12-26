// One student's 4-year plan (or a sample plan): the wall of courses, the
// requirements, and everything recorded outside Canvas. The planner's own
// look (planner-classic.css) inside the new page.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { GuideMenu, StudentGuide } from "../../shell/guides";
import { PLAN_GUIDE } from "../../shell/studentGuides";
import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router";
import { api } from "../../lib/api";
import { useStored } from "../../lib/state";
import { Asked, FullHeading } from "../../ui/asked";
import { Button, Loading, Notice, PageHead, Sheet, cx, plural } from "../../ui/basics";
import { useConfirm } from "../../ui/overlay";
import { toast } from "../../ui/toast";
import { NextYear } from "./NextYear";
import { LIST, OTHER_LABEL, coreIds, credits, flowPlan, fmt, isGoa, nameOf, planCourse, reqName, subjClass, summerLabel, when } from "./util";
import { appName } from "../../lib/boot";

export const planKey = (id: string | number) => `/api/planner/students/${encodeURIComponent(String(id))}`;

/** Save a change, fill in a sample's suggestions, and show the plan that comes back. */
export function usePlanAct(id: string | number) {
  const qc = useQueryClient();
  return async (fn: () => Promise<any>, done?: string) => {
    try {
      let out = await fn();
      if (out?.columns && out.can?.sample) {
        const base = qc.getQueryData<any>([LIST]);
        for (let n = 0; n < 4 && base; n++) {
          const changes = flowPlan(base, out);
          if (!changes.length) break;
          for (const ch of changes) out = await api(`/api/planner/students/${out.student.id}/plan`, ch);
        }
      }
      if (out?.columns) {
        qc.setQueryData([planKey(id)], out);
        qc.setQueryData([LIST], (b: any) => (b?.plan && String(b.plan.student.id) === String(id) ? { ...b, plan: out } : b));
        qc.invalidateQueries({ queryKey: ["/api/planner/students"] });
      }
      if (done) toast(done);
      return out;
    } catch (e) { toast((e as Error).message, { kind: "error" }); return null; }
  };
}

export function PlanView({ base, id, tabs }: { base: any; id: string; tabs?: React.ReactNode }) {
  const initial = base.plan && String(base.plan.student.id) === String(id) ? base.plan : undefined;
  const q = useQuery<any>({ queryKey: [planKey(id)], initialData: initial, staleTime: 30_000 });
  const p = q.data;
  useEffect(() => { if (p) document.title = `${p.can.plan && !p.can.sample ? "Your 4-year plan" : p.student.name} · ${appName()}`; }, [p]);
  if (q.isPending) return <><PageHead kicker="4-year plan" title="Loading…" />{tabs}<Loading label="Loading the plan…" /></>;
  if (q.error) return <><PageHead kicker="4-year plan" title="4-year plan" />{tabs}<Notice tone="error">{(q.error as Error).message}</Notice></>;
  return <Plan base={base} p={p} tabs={tabs} />;
}

function Plan({ base, p, tabs }: { base: any; p: any; tabs?: React.ReactNode }) {
  const act = usePlanAct(p.student.id);
  const confirm = useConfirm();
  const nav = useNavigate();
  const [view, setView] = useStored<"years" | "next">("pl-view", "years");
  const [refreshing, setRefreshing] = useState(false);
  const sample = !!p.can.sample;
  const mine = p.can.plan && !sample;
  const url = `/api/planner/students/${p.student.id}`;
  const next = p.columns.find((c: any) => c.when === "future" && !c.before_entry);
  const shown = next ? view : "years";
  const kicker = sample
    ? `Sample plan, class of ${p.student.class_of}, joins in grade ${p.student.entered_grade}${p.sample?.by ? `, made by ${p.sample.by}` : ""}`
    : `${p.student.class_of ? `Class of ${p.student.class_of}` : "Class year not known"}${p.advisor?.name ? `${(p.advisor.ids || []).length > 1 ? ", advisors: " : ", advisor "}${p.advisor.name}` : ""}`;
  const actions = <>
    {p.student.fetched_at ? <span className="u-muted u-small">{refreshing ? "Reading the courses…" : `From Canvas ${when(p.student.fetched_at)}`}</span> : null}
    {p.can.refresh ? <Button busy={refreshing && "Reading…"} onClick={async () => { setRefreshing(true); await act(() => api(`${url}/refresh`, {}), "Read from Canvas."); setRefreshing(false); }}>Check Canvas again</Button> : null}
    {sample ? <Button variant="quiet" onClick={async () => {
      if (!(await confirm({ title: `Delete the sample plan “${p.student.name}”?`, body: "This can't be undone.", yes: "Delete it", no: "Keep it", danger: true }))) return;
      try { await api(`/api/planner/samples/${p.student.id}/delete`, {}); toast("Sample deleted."); nav("/planner/samples"); } catch (e) { toast((e as Error).message, { kind: "error" }); }
    }}>Delete sample</Button> : null}
  </>;
  const waiting = p.can.approve ? p.columns.filter((c: any) => p.awaiting.includes(c.year) && c.plan.status === "submitted") : [];
  const w = p.requests_window;
  const wcol = w && p.columns.find((c: any) => c.year === w.year);
  const sent = wcol && ["submitted", "approved"].includes(wcol.plan?.status);
  return (
    <>
      {mine && next ? <StudentGuide guide={PLAN_GUIDE(next.year)} /> : null}
      <PageHead kicker={kicker} title={sample ? p.student.name : mine ? "Your 4-year plan" : p.student.name} actions={<>{actions}<GuideMenu /></>} />
      {tabs}
      {sample ? <p className="back"><Link to="/planner/samples">All sample plans</Link></p>
        : !mine && base.me.advisor ? <p className="back"><Link to="/planner/students">All students</Link> <span aria-hidden="true">·</span> <a href={`/students/${p.student.id}`}>Profile</a></p> : null}
      {w && mine ? <div className={cx("note-bar requests-bar", sent && "sent")}>
        <strong>{sent ? `Your ${w.year} plan is sent. ` : `Course requests for ${w.year} are due ${new Date(w.closes + "T12:00:00").toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" })}. `}</strong>
        {sent ? "Your advisor approves it; you can still change it until requests close." : "Plan next year's courses, then send the year to your advisor."}
        {w.note ? <span className="block">{w.note}</span> : null}
      </div> : null}
      {waiting.length ? <>
        <Asked lede={`${p.student.name} sent a plan for you to approve. The whole 4-year plan is below.`}
          items={waiting.map((c: any) => {
            const names = c.items.filter((i: any) => i.source === "plan").map(nameOf);
            return { key: c.year, title: `Approve or ask for changes: ${c.year}`, sub: plural(names.length, "planned course"),
              body: <>{names.length ? <p>{names.join(", ")}</p> : null}{c.plan.note ? <p className="plan-note">{c.plan.note}</p> : null}<Decide p={p} col={c} /></> };
          })} />
        <FullHeading>The whole plan</FullHeading>
      </> : null}
      <Summary p={p} />
      {sample ? <p className="hint first-time">A sample plan isn't anyone's: use it to show a family what the years could look like. Record what they've taken elsewhere (choose “Same as our course” where one matches), or add their first year's courses: the later years fill in with the usual next course in each subject, marked Suggested. Add or remove courses to change it; a removed suggestion stays removed. Nothing here is sent to anyone, and every advisor can see and change it.</p>
        : mine && !p.notes.length && !p.columns.some((c: any) => c.items.some((i: any) => i.source === "plan")) ? <p className="hint first-time">Your courses so far come from Canvas. Plan the years ahead with “Add a course”, then send each year to your advisor.</p> : null}
      {next ? <div className="view-toggle" role="group" aria-label="How to show the plan">
        {([["years", "Four years"], ["next", `Plan ${next.year}`]] as const).map(([k, t]) => <button key={k} type="button" className={cx("control", shown === k && "on")} aria-pressed={shown === k} onClick={() => setView(k)}>{t}</button>)}
      </div> : null}
      {shown === "next" && next ? <NextYear base={base} p={p} col={next} /> : <Wall base={base} p={p} />}
      <Fit p={p} />
      <div className="below"><Requirements base={base} p={p} /><Service base={base} p={p} /></div>
      <Records base={base} p={p} />
      <Profile p={p} />
      <Notes p={p} />
      {p.log?.length ? <details className="u-sheet history pl-details"><summary className="u-sheet-h">History</summary>
        <ul className="u-sheet-body pl-plain">{p.log.map((h: any, i: number) => <li key={i}><span className="when">{when(h.at)}</span> {h.by}: {h.what}</li>)}</ul></details> : null}
    </>
  );
}

function Summary({ p }: { p: any }) {
  const t = p.totals;
  if (!t.required && !p.gaps.length) return null;
  return (
    <div className="plan-summary">
      <p className="plan-lede"><strong className="big">{fmt(t.earned)}</strong> of {fmt(t.required)} credits earned{t.current ? `, ${fmt(t.current)} in progress` : ""}{t.planned ? `, ${fmt(t.planned)} planned` : ""}.</p>
      {p.on_track ? <p className="verdict ok">{t.planned || t.current ? "Every requirement is covered once this year and the plan are done." : "Every requirement is met."}</p>
        : <p className="verdict gap">Not covered yet: {p.gaps.map((g: any) => (g.missing ? `${g.name} (${credits(g.missing)})` : g.name)).join("; ")}.</p>}
    </div>
  );
}

// --- The wall: four grade columns of course blocks -------------------------------------

export function PlanState({ p, col }: { p: any; col: any }) {
  const s = col.plan.status;
  if (col.when === "past") return null;
  const map: Record<string, [string, string]> = { draft: ["draft", "Draft"], submitted: ["waiting", "Waiting for an advisor"], approved: ["approved", "Approved"], changes: ["changes", "Changes asked for"] };
  const [cls, text] = map[s] || map.draft;
  const hasPlan = col.items.some((i: any) => i.source === "plan");
  if (s === "draft" && (!hasPlan || p.can.sample)) return null;
  return (
    <div className={`plan-state ${cls}`}>
      <span className="state-dot" aria-hidden="true" /><strong>{text}</strong>
      {s === "approved" && col.plan.decided_by ? <span className="u-muted"> by {col.plan.decided_by}, {when(col.plan.decided_at)}</span> : null}
      {col.plan.note ? <p className="plan-note">{col.plan.note}</p> : null}
    </div>
  );
}

export function ColumnActions({ base, p, col }: { base: any; p: any; col: any }) {
  const act = usePlanAct(p.student.id);
  const [busy, setBusy] = useState(false);
  if (col.when === "past" || col.before_entry) return null;
  const hasPlan = col.items.some((i: any) => i.source === "plan");
  const send = p.can.plan && hasPlan && !p.can.sample && col.plan.status !== "submitted" && col.plan.status !== "approved";
  if (!p.can.plan && !(p.can.approve && col.plan.status === "submitted")) return null;
  return (
    <div className="col-actions">
      {p.can.plan ? <AddCourse base={base} p={p} col={col} /> : null}
      {send ? <Button variant="primary" className="send" busy={busy && "Sending…"} onClick={async () => { setBusy(true); await act(() => api(`/api/planner/students/${p.student.id}/plan/submit`, { year: col.year }), "Sent. Your advisor will look at it."); setBusy(false); }}>Send to my advisor</Button> : null}
      {p.can.approve && col.plan.status === "submitted" ? <p className="u-muted u-small">Approve it or ask for changes at the top of the page.</p> : null}
    </div>
  );
}

function Decide({ p, col }: { p: any; col: any }) {
  const act = usePlanAct(p.student.id);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState("");
  const send = async (decision: string) => {
    if (decision === "changes" && !note.trim()) { toast("Write a note for the student first: it's needed to ask for changes.", { kind: "error" }); return; }
    setBusy(decision);
    await act(() => api(`/api/planner/students/${p.student.id}/plan/decision`, { year: col.year, decision, note }), decision === "approve" ? "Plan approved." : "Changes asked for.");
    setBusy("");
  };
  return (
    <div className="decide">
      <textarea className="u-input" rows={3} maxLength={1000} aria-label="Note for the student" placeholder="Note for the student (needed to ask for changes)" value={note} onChange={(e) => setNote(e.target.value)} />
      <div className="u-row">
        <Button variant="primary" busy={busy === "approve" && "Approving…"} onClick={() => send("approve")}>Approve {col.year}</Button>
        <Button busy={busy === "changes" && "Sending…"} onClick={() => send("changes")}>Ask for changes</Button>
      </div>
    </div>
  );
}

function Wall({ base, p }: { base: any; p: any }) {
  return (
    <div className="wall">
      {p.columns.map((col: any) => {
        const anyCore = col.items.some((i: any) => i.core && !i.summer);
        let divided = false;
        return (
          <section key={col.year} className={cx("col", `when-${col.when}`, col.before_entry && "before")} aria-label={`Grade ${col.grade}, ${col.year}`}>
            <div className="col-head">
              <h2 className="grade">Grade {col.grade}</h2>
              <p className="col-year">{col.year}{col.when === "now" ? <span className="now">Now</span> : null}</p>
              <p className="col-credits">{credits(col.credits)}</p>
              {col.before_entry ? <p className="col-before">Before joining</p> : null}
            </div>
            <PlanState p={p} col={col} />
            <ul className="blks" aria-label={`Grade ${col.grade} courses`}>
              {col.items.map((i: any, n: number) => {
                const line = anyCore && !divided && !i.summer && !i.core ? (divided = true) : false;
                return [line ? <li key={`d${n}`} className="blk-divide">{OTHER_LABEL}</li> : null, <Block key={`${i.id || i.course_id || i.code}-${n}`} base={base} p={p} item={i} col={col} />];
              })}
              {!col.items.length ? <li className="blk-empty">{col.before_entry ? "Before joining. Transfer credit shows here." : col.when === "future" || p.can.sample ? "Nothing planned yet." : "No courses in Canvas."}</li> : null}
            </ul>
            <ColumnActions base={base} p={p} col={col} />
          </section>
        );
      })}
      {p.other?.length ? <section className="col other"><div className="col-head"><h2 className="grade">Outside these years</h2></div>
        <ul className="blks">{p.other.map((i: any, n: number) => <Block key={n} base={base} p={p} item={i} col={{ when: "past", items: [] }} />)}</ul></section> : null}
    </div>
  );
}

function Block({ base, p, item, col }: { base: any; p: any; item: any; col: any }) {
  const act = usePlanAct(p.student.id);
  const sub = [isGoa(item) ? "GOA" : item.code, credits(item.credits), item.status === "current" ? "this year" : "", item.status === "planned" ? "planned" : "", item.status === "none" ? "no credit" : ""].filter(Boolean);
  const tags = [
    item.counts_as === "electives" ? "Counts as an elective" : item.subject !== "electives" ? reqName(base, item.subject) : "",
    item.lab && item.subject === "science" ? "Lab" : "", item.kind === "transfer" ? `Transfer${item.school ? `: ${item.school}` : ""}` : "",
    isGoa(item) ? "Global Online Academy" : "", item.auto ? "Suggested" : "", item.summer ? `Over the summer${item.where ? `: ${item.where}` : ""}` : "",
    item.kind === "summer" ? `Summer${item.school ? `: ${item.school}` : ""}` : "", item.source === "record" && item.hours ? `${fmt(item.hours)} hours` : "",
  ].filter(Boolean);
  const remove = () => {
    const body: any = { year: col.year, courses: col.items.filter((i: any) => i.source === "plan" && i.id !== item.id).map(planCourse) };
    // A suggestion removed stays removed: nothing's suggested in that subject that year.
    if (item.auto) body.no_flow = [...new Set((col.plan.no_flow || []).concat([item.subject]))];
    act(() => api(`/api/planner/students/${p.student.id}/plan`, body), `${nameOf(item)} removed.`);
  };
  return (
    <li className={`blk ${subjClass(item.subject)} st-${item.status}`} style={{ ["--cr" as string]: String(Math.max(0.5, Math.min(2, item.credits || 0.5))) }}>
      <span className="blk-name">{nameOf(item)}</span>
      <span className="blk-sub">{sub.join(", ")}</span>
      {tags.length ? <span className="blk-tag">{tags.join(". ")}</span> : null}
      {item.note ? <span className="blk-note">{item.note}</span> : null}
      {item.source === "plan" && p.can.plan && col.when !== "past" ? <button className="blk-x" type="button" aria-label={`Remove ${nameOf(item)} from the plan`} onClick={remove}>×</button> : null}
      {item.source === "canvas" && p.can.record ? <Override base={base} p={p} item={item} /> : null}
    </li>
  );
}

/** How one Canvas course counts, for the people named for the planner. */
function Override({ base, p, item }: { base: any; p: any; item: any }) {
  const act = usePlanAct(p.student.id);
  const [subject, setSubject] = useState(item.subject);
  const [cr, setCr] = useState(String(item.credits));
  const [lab, setLab] = useState(!!item.lab);
  const [none, setNone] = useState(!!item.no_credit);
  const [note, setNote] = useState(item.note || "");
  const save = (body: object) => act(() => api(`/api/planner/students/${p.student.id}/courses/${item.course_id}`, body), "Saved.");
  return (
    <details className="blk-edit">
      <summary>How it counts</summary>
      <div className="blk-form">
        <label>Counts toward <select value={subject} onChange={(e) => setSubject(e.target.value)}>{base.requirements.map((r: any) => <option key={r.id} value={r.id}>{r.name}</option>)}</select></label>
        <label>Credits <input type="number" step="0.25" min="0" max="4" value={cr} onChange={(e) => setCr(e.target.value)} /></label>
        <label className="check"><input type="checkbox" checked={lab} onChange={(e) => setLab(e.target.checked)} /> Lab science</label>
        <label className="check"><input type="checkbox" checked={none} onChange={(e) => setNone(e.target.checked)} /> No credit</label>
        <input type="text" value={note} maxLength={300} placeholder="Why (optional)" aria-label="Why" onChange={(e) => setNote(e.target.value)} />
        <div className="u-row">
          <Button variant="primary" size="small" onClick={() => save({ subject, credits: cr, lab, no_credit: none, note })}>Save</Button>
          <Button variant="quiet" size="small" onClick={() => save({})}>Reset</Button>
        </div>
      </div>
    </details>
  );
}

// The course picker: the school's course list, searchable, grouped by requirement.
function AddCourse({ base, p, col }: { base: any; p: any; col: any }) {
  const act = usePlanAct(p.student.id);
  const [open, setOpen] = useState(false);
  const [term, setTerm] = useState("");
  const [summer, setSummer] = useState(false);
  const [where, setWhere] = useState("");
  const [name, setName] = useState("");
  const [subj, setSubj] = useState("electives");
  const [from, setFrom] = useState(base.goa ? "goa" : "");
  const [cr, setCr] = useState(base.goa ? "0.5" : "1");
  const planned = () => col.items.filter((i: any) => i.source === "plan").map(planCourse);
  const add = (c: any) => {
    const course = summer ? { ...c, summer: true, where: where.trim() } : c;
    return act(() => api(`/api/planner/students/${p.student.id}/plan`, { year: col.year, courses: planned().concat([course]) }), `${c.name || c.code}${summer ? " added for the summer before " : " added to "}${col.year}.`);
  };
  const taken = useMemo(() => new Set<string>(p.columns.flatMap((c: any) => c.items).map((i: any) => (i.code || "").toLowerCase()).filter(Boolean)), [p]);
  const groups = useMemo(() => {
    if (!open) return [];
    const t = term.trim().toLowerCase();
    const rows = (base.catalog || []).filter((c: any) => !taken.has(c.code.toLowerCase()) && (!t || `${c.name} ${c.code} ${reqName(base, c.subject)}`.toLowerCase().includes(t)));
    const g: Record<string, any[]> = {};
    rows.forEach((c: any) => { const k = isGoa(c) ? "goa" : c.subject; (g[k] ||= []).push(c); });
    const core = coreIds(base);
    const keys = Object.keys(g).filter((k) => k !== "goa");
    return keys.filter((k) => core.has(k)).concat(keys.filter((k) => !core.has(k)), g.goa ? ["goa"] : []).map((k) => [k, g[k]] as [string, any[]]);
  }, [open, term, base, taken]);
  return (
    <details className="add-course" open={open} onToggle={(e) => setOpen((e.target as HTMLDetailsElement).open)}>
      <summary className="control add-btn">Add a course</summary>
      {open ? <div className="pick">
        {col.when === "future" ? <div className="summer-pick">
          <label className="check"><input type="checkbox" checked={summer} onChange={(e) => setSummer(e.target.checked)} /> {summerLabel(col)}, for credit</label>
          {summer ? <input type="text" maxLength={120} placeholder="Where, e.g. a summer program" aria-label="Where over the summer" value={where} onChange={(e) => setWhere(e.target.value)} autoFocus /> : null}
        </div> : null}
        <input type="search" placeholder="Search courses" aria-label={`Search courses for ${col.year}`} autoComplete="off" value={term} onChange={(e) => setTerm(e.target.value)} autoFocus />
        <ul className="pick-list">
          {groups.map(([k, cs]) => (
            <li key={k} className={cx("pick-group", k === "goa" && "pick-goa")}>
              <p className={cx("pick-h", k === "goa" ? "goa-h" : subjClass(k))}>{k === "goa" ? "Global Online Academy" : reqName(base, k)}</p>
              <ul>{cs.slice(0, 40).map((c) => <li key={c.code}><button type="button" className={`pick ${subjClass(c.subject)}`} onClick={() => add(c)}>
                <span className="pick-name">{c.name}</span>
                <span className="u-muted"> {isGoa(c) ? `counts toward ${reqName(base, c.subject)}` : c.code}, {credits(c.credits)}{c.lab ? ", lab" : ""}</span>
                {c.note && !(isGoa(c) && c.note === "Global Online Academy") ? <span className="pick-note">{c.note}</span> : null}
              </button></li>)}</ul>
            </li>
          ))}
          {!groups.length ? <li className="u-muted">{(base.catalog || []).length ? "Nothing matches. Add it below if it's not on the list." : "The course list is empty. Add your course below."}</li> : null}
        </ul>
        <details className="other-course">
          <summary>{base.goa ? "A GOA course, or one not on the list?" : "Not on the list?"}</summary>
          <div className="row wrap">
            {base.goa ? <select aria-label="Where" value={from} onChange={(e) => { setFrom(e.target.value); setCr(e.target.value === "goa" ? "0.5" : "1"); }}>
              <option value="goa">Global Online Academy</option><option value="">Somewhere else (a summer course…)</option></select> : null}
            <input type="text" maxLength={160} placeholder="Course name" aria-label="Course name" value={name} onChange={(e) => setName(e.target.value)} />
            <select aria-label="Counts toward" value={subj} onChange={(e) => setSubj(e.target.value)}>{base.requirements.map((r: any) => <option key={r.id} value={r.id}>{r.name}</option>)}</select>
            <select aria-label="Credits" value={cr} onChange={(e) => setCr(e.target.value)}><option value="0.5">½ credit</option><option value="1">1 credit</option></select>
            <Button disabled={!name.trim()} onClick={async () => { if (await add({ name: name.trim(), subject: subj, credits: cr, code: "", provider: from })) setName(""); }}>Add</Button>
          </div>
        </details>
      </div> : null}
    </details>
  );
}

// --- Below the wall --------------------------------------------------------------------

function Bricks({ r, label }: { r: any; label: string }) {
  const n = (x: number) => Array.from({ length: Math.round(x * 2) });
  return (
    <span className={`bricks ${subjClass(r.id)}`} aria-hidden="true" title={label}>
      {n(r.earned).map((_, i) => <span key={`e${i}`} className="brick earned" />)}{n(r.current).map((_, i) => <span key={`c${i}`} className="brick current" />)}
      {n(r.planned).map((_, i) => <span key={`p${i}`} className="brick planned" />)}{n(r.missing).map((_, i) => <span key={`m${i}`} className="brick missing" />)}
    </span>
  );
}
function reqSentence(r: any) {
  if (!r.credits) return r.waived ? "Waived" : "Not required";
  return [`${fmt(r.earned)} of ${fmt(r.credits)} earned`, r.current ? `${fmt(r.current)} this year` : "", r.planned ? `${fmt(r.planned)} planned` : "", r.missing ? `${fmt(r.missing)} still needed` : ""].filter(Boolean).join(", ");
}
const Meter = ({ value, max }: { value: number; max: number }) => <span className="meter" aria-hidden="true"><span className={cx("fill", value >= max && "done")} style={{ width: `${max ? Math.min(100, (value / max) * 100) : 100}%` }} /></span>;

function Requirements({ p }: { base: any; p: any }) {
  const row = (r: any) => (
    <li key={r.id} className={cx("req", r.missing && "short")}>
      <span className="req-name">{r.name}</span>
      <Bricks r={r} label={reqSentence(r)} />
      <span className="req-text">{reqSentence(r)}</span>
      {r.waived ? <span className="req-check">{fmt(r.waived)} waived</span> : null}
      {r.checks.map((c: any, i: number) => <span key={i} className={cx("req-check", c.met ? "met" : "unmet")}><span aria-hidden="true">{c.met ? "✓ " : "○ "}</span>{c.label}{c.met ? (c.state === "earned" ? "" : c.state === "current" ? " (this year)" : " (planned)") : ": not yet"}</span>)}
    </li>
  );
  const core = p.requirements.filter((r: any) => r.core), other = p.requirements.filter((r: any) => !r.core);
  const s = p.service;
  const key = <ul className="brick-key" aria-label="Key">{[["earned", "Earned"], ["current", "This year"], ["planned", "Planned"], ["missing", "Still needed"]].map(([c, t]) => <li key={c}><span className={`brick ${c}`} aria-hidden="true" />{t}</li>)}</ul>;
  return (
    <Sheet className="reqs" title={<span className="pl-h-row"><span>Graduation requirements</span>{key}</span>}>
      {!core.length ? <ul className="req-list">{p.requirements.map(row)}</ul> : <>
        <h3 className="req-group">Academic core</h3>
        <ul className="req-list">{core.map(row)}</ul>
        {other.length || s.needed ? <>
          <h3 className="req-group other">{OTHER_LABEL}</h3>
          <ul className="req-list req-other">{other.map(row)}
            {s.needed ? <li className={cx("req req-service", s.done < s.needed && "short")}><span className="req-name">Service learning</span><Meter value={s.done} max={s.needed} /><span className="req-text">{fmt(s.done)} of {fmt(s.needed)} hours</span></li> : null}
          </ul>
        </> : null}
      </>}
    </Sheet>
  );
}

function Service({ base, p }: { base: any; p: any }) {
  const s = p.service;
  const pe = p.requirements.find((r: any) => r.id === "pe");
  return (
    <Sheet className="side" title="Service learning">
      <p className="u-muted">{fmt(base.rules.service_hours_per_year)} hours each year you're here. {fmt(s.done)} of {fmt(s.needed)} so far.</p>
      {s.years.length ? <ul className="svc">{s.years.map((y: any) => <li key={y.grade} className={cx(y.current && "cur")}>
        <span className="svc-year">Grade {y.grade}</span><Meter value={y.hours} max={y.needed} />
        <span className="svc-hours">{fmt(y.hours)} of {fmt(y.needed)} hours{y.past && y.hours < y.needed ? ", short" : ""}</span></li>)}</ul> : <p className="u-muted">Set the class year to see this.</p>}
      <h2 className="u-sheet-h pl-sub-h">PE</h2>
      <p className="u-muted">{fmt(p.pe_hours)} hours recorded{pe ? `, ${fmt(pe.earned)} of ${fmt(pe.credits)} credits. ` : ". "}{fmt(base.rules.pe_hours_per_half_credit)} hours of a class or sport is half a credit.</p>
    </Sheet>
  );
}

function Records({ base, p }: { base: any; p: any }) {
  const act = usePlanAct(p.student.id);
  if (!p.can.record && !p.records.length) return null;
  const kinds = base.record_kinds;
  return (
    <Sheet title="Credit and hours from outside Canvas">
      {p.records.length ? <ul className="pl-plain records">{p.records.map((r: any) => (
        <li key={r.id}>
          <span className="rec-kind">{kinds[r.kind] || r.kind}</span>
          <span>{r.title || reqName(base, r.subject)}{r.hours ? `, ${fmt(r.hours)} hours` : ""}{r.credits ? `, ${credits(r.credits)}${r.kind === "waiver" ? " waived" : ` toward ${reqName(base, r.subject)}`}` : ""}{r.year ? `, ${r.year}-${String(r.year + 1).slice(2)}` : ""}</span>
          {r.note ? <span className="u-muted">{r.note}</span> : null}
          <span className="u-muted">{r.by ? `${r.by}, ` : ""}{when(r.at)}</span>
          {p.can.record ? <Button variant="quiet" size="small" aria-label={`Remove ${r.title || kinds[r.kind]}`} onClick={() => act(() => api(`/api/planner/students/${p.student.id}/records/${r.id}/delete`, {}), "Removed.")}>Remove</Button> : null}
        </li>
      ))}</ul> : <p className="u-muted">Nothing recorded yet.</p>}
      {p.can.record ? <RecordForm base={base} p={p} /> : null}
    </Sheet>
  );
}

const SHOW: Record<string, string[]> = {
  transfer: ["code", "title", "school", "subject", "credits", "year", "lab", "note"], credit: ["code", "title", "subject", "credits", "year", "lab", "note"],
  goa: ["title", "subject", "credits", "year", "lab", "note"], summer: ["code", "title", "school", "subject", "credits", "year", "lab", "note"],
  pe: ["title", "hours", "year", "note"], service: ["title", "hours", "year", "note"], waiver: ["subject", "credits", "note"],
};

function RecordForm({ base, p }: { base: any; p: any }) {
  const act = usePlanAct(p.student.id);
  const years = p.columns.map((c: any) => c.year);
  const ours = (base.before_entry || []).concat(base.catalog || []).filter((c: any) => c.code && !isGoa(c));
  const blank = { kind: Object.keys(base.record_kinds).find((k) => k !== "goa" || base.goa) || "transfer", code: "", title: "", school: "", subject: base.requirements[0]?.id || "electives", credits: "1", hours: "", year: base.this_year || "", lab: false, note: "" };
  const [f, setF] = useState<any>(blank);
  const set = (patch: object) => setF({ ...f, ...patch });
  const show = SHOW[f.kind] || SHOW.credit;
  const field = (k: string, label: string, input: React.ReactNode) => show.includes(k) ? <div className="field"><label htmlFor={`rec-${k}`}>{label}</label>{input}</div> : null;
  return (
    <details className="record-form">
      <summary className="control">Record credit or hours</summary>
      <div className="rec-grid">
        <div className="field"><label htmlFor="rec-kind">What</label>
          <select id="rec-kind" value={f.kind} onChange={(e) => { const k = e.target.value; set({ kind: k, credits: k === "goa" && f.credits === "1" ? "0.5" : f.credits, year: k === "transfer" ? years[0] : f.year }); }}>
            {Object.entries(base.record_kinds as Record<string, string>).filter(([k]) => k !== "goa" || base.goa).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select></div>
        {field("code", "Same as our course", <select id="rec-code" value={f.code} onChange={(e) => { const c = ours.find((x: any) => x.code === e.target.value); set(c ? { code: c.code, title: f.title || c.name, subject: c.subject, credits: c.credits ? String(c.credits) : f.credits, lab: !!c.lab } : { code: "" }); }}>
          <option value="">None of ours</option>{ours.map((c: any) => <option key={c.code} value={c.code}>{c.name} ({c.code})</option>)}</select>)}
        {field("title", "Course or activity", <input id="rec-title" type="text" maxLength={160} value={f.title} onChange={(e) => set({ title: e.target.value })}
          placeholder={f.kind === "pe" ? "e.g. Cross-country, fall season" : f.kind === "service" ? "e.g. Food bank" : f.kind === "goa" ? "e.g. Astronomy" : ""} />)}
        {field("school", f.kind === "summer" ? "Where" : "School", <input id="rec-school" type="text" maxLength={160} placeholder="Optional" value={f.school} onChange={(e) => set({ school: e.target.value })} />)}
        {field("subject", "Counts toward", <select id="rec-subject" value={f.subject} onChange={(e) => set({ subject: e.target.value })}>{base.requirements.map((r: any) => <option key={r.id} value={r.id}>{r.name}</option>)}</select>)}
        {field("credits", "Credits", <input id="rec-credits" type="number" step="0.25" min="0.25" max="10" value={f.credits} onChange={(e) => set({ credits: e.target.value })} />)}
        {field("hours", "Hours", <input id="rec-hours" type="number" step="0.25" min="0.25" value={f.hours} onChange={(e) => set({ hours: e.target.value })} />)}
        {field("year", "School year", <select id="rec-year" value={f.year} onChange={(e) => set({ year: e.target.value })}><option value="">Not a particular year</option>{years.map((y: string) => <option key={y} value={y}>{y}</option>)}</select>)}
        {show.includes("lab") ? <div className="field"><label className="check"><input type="checkbox" checked={f.lab} onChange={(e) => set({ lab: e.target.checked })} /> Lab science</label></div> : null}
        {field("note", f.kind === "waiver" ? "Why it's waived" : "Note", <input id="rec-note" type="text" maxLength={600} value={f.note} onChange={(e) => set({ note: e.target.value })} />)}
      </div>
      <div className="form-foot"><Button variant="primary" onClick={async () => {
        if (await act(() => api(`/api/planner/students/${p.student.id}/records`, { ...f, code: show.includes("code") ? f.code : "" }), "Recorded.")) setF({ ...blank, kind: f.kind });
      }}>Record it</Button></div>
    </details>
  );
}

function Profile({ p }: { p: any }) {
  const act = usePlanAct(p.student.id);
  const [cls, setCls] = useState(String(p.student.class_of || ""));
  const [ent, setEnt] = useState(String(p.student.entered_grade || 9));
  if (!p.can.record) return null;
  return (
    <details className="u-sheet profile pl-details">
      <summary className="u-sheet-h">Class year and transfers</summary>
      <div className="u-sheet-body u-stack">
        <p className="u-muted">{p.can.sample ? "When this sample student would graduate, and the grade they'd join in. Record what they've taken elsewhere above." : "The class year comes from the school email address unless it's set here. For a transfer student, choose the grade they joined in, then record their transfer credit above."}</p>
        <div className="row wrap">
          <div className="field"><label htmlFor="classOf">Class of</label><input id="classOf" type="number" min="2000" max="2100" value={cls} onChange={(e) => setCls(e.target.value)} /></div>
          <div className="field"><label htmlFor="entered">Joined in</label><select id="entered" value={ent} onChange={(e) => setEnt(e.target.value)}>{[9, 10, 11, 12].map((g) => <option key={g} value={g}>Grade {g}</option>)}</select></div>
        </div>
        <div><Button onClick={() => act(() => api(`/api/planner/students/${p.student.id}/profile`, { class_of: cls, entered_grade: ent }), "Saved.")}>Save</Button></div>
      </div>
    </details>
  );
}

function Notes({ p }: { p: any }) {
  const act = usePlanAct(p.student.id);
  const [text, setText] = useState("");
  return (
    <Sheet title="Notes">
      {p.notes.length ? <ol className="notes">{p.notes.map((n: any, i: number) => <li key={i} className={n.from_student ? "from-student" : "from-advisor"}>
        <p className="note-by"><strong>{n.by}</strong> <span className="u-muted">{when(n.at)}</span></p><p className="note-text">{n.text}</p></li>)}</ol>
        : <p className="u-muted">{p.can.sample ? "No notes yet. Notes here are seen by every advisor." : p.can.approve ? "No notes yet. Notes here are seen by the student and every advisor." : "Questions for your advisor? Write them here. Advisors see your notes."}</p>}
      {p.can.note ? <div className="u-stack pl-note-add">
        <label className="u-label" htmlFor="noteText">Add a note</label>
        <textarea id="noteText" className="u-input" rows={2} maxLength={1500} value={text} onChange={(e) => setText(e.target.value)} />
        <div className="u-row end"><Button disabled={!text.trim()} onClick={async () => { if (await act(() => api(`/api/planner/students/${p.student.id}/notes`, { text }), "Note added.")) setText(""); }}>Add note</Button></div>
      </div> : null}
    </Sheet>
  );
}

// Does a year's plan fit that year's schedule (built in the Scheduler)?
function Fit({ p }: { p: any }) {
  const [busy, setBusy] = useState("");
  const [f, setF] = useState<any>(null);
  const years = (p.fit_years || []).filter((y: string) => p.columns.some((c: any) => c.year === y && c.items.some((i: any) => i.source === "plan")));
  if (!years.length) return null;
  return (
    <Sheet className="fit-panel" title="Next year's schedule" hint="Checks this plan against the schedule being built for the year: a section of each course with a seat, none meeting at once.">
      <div className="fit-actions">{years.map((y: string) => <Button key={y} busy={busy === y && "Checking…"} onClick={async () => {
        setBusy(y);
        try { setF(await api(`/api/planner/students/${p.student.id}/fit?year=${encodeURIComponent(y)}`)); } catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setBusy(""); }
      }}>Does the {y} plan fit the schedule?</Button>)}</div>
      {f ? <div className="fit-result" role="status">
        {(() => { const from = `From ${f.build.chosen ? "the chosen schedule" : "the latest schedule"}, “${f.build.name}”.`;
          return f.fits ? <Notice tone="ok">It fits: every course has a section with a seat, none at the same time. {from}</Notice>
            : <Notice tone="warn">{f.unplaced.length ? `${plural(f.unplaced.length, "course")} can't fit as planned. ` : ""}{f.not_offered.length ? `Not on next year's schedule: ${f.not_offered.join(", ")}. ` : ""}{from}</Notice>; })()}
        {f.placed.length ? <div className="u-table-wrap"><table className="u-table fit-t">
          <thead><tr>{["Block", "Course", "Teacher", "Room", "Seats left"].map((t) => <th key={t} scope="col">{t}</th>)}</tr></thead>
          <tbody>{f.placed.map((x: any, i: number) => <tr key={i}><td>{x.block_name}{x.day ? `, ${x.day}` : ""}{x.term !== "Y" ? ` (${x.term})` : ""}</td><td>{x.name}, section {x.section}</td><td>{x.teacher}</td><td>{x.room}</td><td className="num">{x.seats_left}</td></tr>)}</tbody>
        </table></div> : null}
        {f.unplaced.map((u: any, i: number) => <div key={i} className="fit-miss"><p><strong>{u.name}</strong>{u.core ? <span className="u-muted"> (academic core)</span> : null} {u.reason || "can't fit."}</p>
          {u.options.length ? <p className="u-small">Fits instead: {u.options.map((o: any) => `${o.name} (${o.block_name}, ${plural(o.seats_left, "seat")})`).join("; ")}</p> : <p className="u-small u-muted">Nothing else in the subject fits the free blocks.</p>}</div>)}
        {f.free_blocks.length ? <p className="u-small u-muted">Free: {f.free_blocks.join(", ")}.</p> : null}
      </div> : null}
    </Sheet>
  );
}
