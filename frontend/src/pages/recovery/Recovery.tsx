// Work recovery: a plan for a student after a long absence or a mid-year
// start. Coordinators start plans; teachers sort their class's missed work
// from what Canvas lists; students tick off what's done. A plan opens
// beside the list, or on its own page. As the classic page (recovery.js).

import { Who } from "../../ui/mark";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import { Link, Navigate, useLocation, useNavigate, useParams } from "react-router";
import { api, queryClient } from "../../lib/api";
import { useStored, useUnsavedGuard } from "../../lib/state";
import { shortDate } from "../../lib/time";
import { remember } from "../../shell/Find";
import { Asked, FullHeading } from "../../ui/asked";
import { Button, ButtonLink, Check, Labelled, Loading, Notice, NumberInput, PageHead, Progress, Select, Sheet, Tag, TextArea, TextInput, cx, plural } from "../../ui/basics";
import { useConfirm } from "../../ui/overlay";
import { PanelSection, SidePanel, usePanel, WithPanel } from "../../ui/panel";
import { PersonSearch, Segmented, type Person } from "../../ui/pick";
import { GuideMenu, PageGuides, StudentGuide, type Guide } from "../../shell/guides";
import { RECOVERY_GUIDE as STUDENT_RECOVERY_GUIDE } from "../../shell/studentGuides";

// For coordinators starting a plan: the first time they open Work recovery.
const RECOVERY_GUIDES: Guide[] = [{ id: "recovery-start", title: "Start a work recovery plan", auto: true, steps: [
  { title: "Choose the student", text: "Choose why (back from a long absence, or joining mid-year), then the student: their classes appear below. Set the days away and when teachers should fill in their part.", go: "/recovery/new", goText: "Open Start a plan", target: "input[placeholder=\"Type a student's name\"]" },
  { title: "A note for teachers", text: "What teachers should keep in mind while they decide what's essential. Keep medical details out: every teacher on the plan reads this.", target: "textarea" },
  { title: "Start it", text: "Start the plan asks each teacher to sort their missed work into required, modified and excused.", target: "Start the plan", done: () => location.pathname.startsWith("/recovery/plan/") },
  { title: "Follow it through", text: "All plans shows who each plan is waiting on. Message a teacher who hasn't filled in their part, or fill it in for them.", go: "/recovery/all", target: "All plans" },
  { title: "Review, then share", text: "Once every class is in, mark the plan reviewed and share it with the student, who then sees what to do and by when.", target: /^Share with / },
] }];
import { DataTable, Hl } from "../../ui/table";
import { toast } from "../../ui/toast";
import { CanvasChanges } from "../requests/Panels";
import { Kind, addDays, clock, day, safeUrl } from "../requests/util";
import "./recovery.css";
import { appName } from "../../lib/boot";

const LIST = "/api/recovery";
const DECISIONS = [["required", "Required"], ["modified", "Modified"], ["excused", "Excused"], ["done", "Already done"]] as const;
type Decision = (typeof DECISIONS)[number][0];
const STATUS: Record<string, string> = { waiting: "Waiting for the teacher", done: "Filled in", not_needed: "Nothing to make up" };
const TONE: Record<string, "amber" | "green" | undefined> = { waiting: "amber", done: "green", not_needed: undefined };

const when = (p: any) => (p.kind === "transfer" ? `Joined ${day(p.start)}` : p.end && p.end !== p.start ? `${day(p.start)} to ${day(p.end)}` : day(p.start));
const KindTag = ({ k }: { k: string }) => <Tag tone={k === "transfer" ? "ink" : undefined}>{k === "transfer" ? "New student" : "Absence"}</Tag>;
const todayIso = () => new Date().toLocaleDateString("en-CA");
const first = (name: string) => name.split(" ")[0] || "the student";

export default function Recovery() {
  const q = useQuery<any>({ queryKey: [LIST], refetchInterval: 90_000 });
  const { tab, id } = useParams();
  const loc = useLocation();
  const nav = useNavigate();
  const [panel, , close] = usePanel();
  useEffect(() => { document.title = `Work recovery · ${appName()}`; remember("Work recovery"); }, []);
  // Links from before: #plan/abc, #all, #new.
  useEffect(() => { const h = loc.hash.slice(1); if (h) nav(`/recovery/${h}`, { replace: true }); }, [loc.hash, nav]);
  if (q.isPending) return <><PageHead kicker="Work recovery" title="Work recovery" /><Loading /></>;
  if (q.error) return <><PageHead kicker="Work recovery" title="Work recovery" /><Notice tone="error">{(q.error as Error).message}</Notice></>;
  const base = q.data;
  const me = base.me;
  const tabs: [string, string][] = [];
  if (base.mine.length) tabs.push(["mine", "My plan"]);
  if (base.teaching.length || (!me.student && !me.coordinator)) tabs.push(["teaching", "My students"]);
  if (me.coordinator) tabs.push(["all", "All plans"], ["new", "Start a plan"]);
  if (tab === "plan" && id) return <PlanPage id={id} tabs={tabs} />;
  const cur = (tabs.find((t) => t[0] === tab) || tabs[0] || [""])[0];
  const pid = panel?.startsWith("plan:") ? panel.slice(5) : null;
  return (
    <WithPanel panel={pid ? <PlanPanel key={pid} id={pid} onClose={close} /> : null}>
      {me.coordinator ? <PageGuides guides={RECOVERY_GUIDES} /> : null}
      <PageHead kicker={cur === "all" ? "Every plan" : "Work recovery"} title={cur === "new" ? "Start a work recovery plan" : "Work recovery"}
        actions={me.coordinator ? <><GuideMenu />{cur !== "new" ? <ButtonLink variant="primary" href="/recovery/new" onClick={(e) => { e.preventDefault(); nav("/recovery/new"); }}>Start a plan</ButtonLink> : null}</> : null} />
      {tabs.length > 1 ? (
        <nav className="u-tabs" aria-label="Work recovery">
          {tabs.map(([k, t]) => <Link key={k} to={`/recovery/${k}`} aria-current={k === cur ? "page" : undefined}>{t}</Link>)}
        </nav>
      ) : null}
      {cur === "new" && me.coordinator ? <NewPlan />
        : cur === "all" && me.coordinator ? <All rows={base.all} />
        : cur === "teaching" ? <Teaching rows={base.teaching} />
        : cur === "mine" ? <Mine rows={base.mine} />
        : <p className="u-muted">Nothing here for you. A coordinator starts a plan when a student comes back from a long absence or joins mid-year.</p>}
    </WithPanel>
  );
}

// --- Lists ---------------------------------------------------------------------------

function columns(extra?: (p: any) => React.ReactNode) {
  return [
    { key: "student", label: "Student", rowHeader: true, sort: (p: any) => p.student_name, render: (p: any) => <Who name={p.student_name} tone={p.filled < p.courses ? "amber" : "green"}><Hl>{p.student_name}</Hl>
      <span className="u-fine rc-sub"><KindTag k={p.kind} /> {when(p)}{p.class_of ? `, class of ${p.class_of}` : ""}</span>{extra ? extra(p) : null}</Who> },
    { key: "classes", label: "Classes filled in", sort: (p: any) => (p.courses ? p.filled / p.courses : 0), render: (p: any) => <Progress value={p.filled} max={p.courses} label={`${p.filled} of ${plural(p.courses, "class", "classes")} filled in`} /> },
    { key: "student_done", label: "Done by the student", sort: (p: any) => (p.items_to_do ? p.items_done / p.items_to_do : -1),
      render: (p: any) => p.items_to_do ? <Progress value={p.items_done} max={p.items_to_do} label={`${p.items_done} of ${p.items_to_do} done`} /> : <span className="u-muted u-small">{p.status === "closed" ? "Closed" : "Nothing yet"}</span> },
  ];
}

function PlanTable({ id, rows, extra, empty }: { id: string; rows: any[]; extra?: (p: any) => React.ReactNode; empty: string }) {
  const [panel, open] = usePanel();
  return (
    <DataTable id={id} rows={rows} rowKey={(p) => p.id} selected={panel?.startsWith("plan:") ? panel.slice(5) : null} onOpen={(p) => open(`plan:${p.id}`)} prefetch={(r: any) => queryClient.prefetchQuery({ queryKey: [`/api/recovery/plans/${encodeURIComponent(r.id)}`], staleTime: 60_000 })}
      findText={(p) => `${p.student_name} ${(p.waiting_on || []).join(" ")}`} findLabel="Search students or teachers" noun={["plan", "plans"]} empty={empty} columns={columns(extra)} />
  );
}

function Mine({ rows }: { rows: any[] }) {
  const open = rows.filter((p) => p.status !== "closed");
  if (open.length === 1) return <Navigate replace to={`/recovery/plan/${open[0].id}`} />;
  return <Sheet flush title="Your plans"><PlanTable id="rc-mine" rows={rows} empty="You don't have a work recovery plan." /></Sheet>;
}

function Teaching({ rows }: { rows: any[] }) {
  const nav = useNavigate();
  const waiting = rows.filter((p) => p.my_waiting && p.status !== "closed");
  return (
    <>
      {waiting.length ? <Asked lede="Plans waiting for your part. The work from their time away is already listed from Canvas."
        items={waiting.map((p) => ({ key: p.id, title: p.student_name, sub: `${p.my_courses.join(", ")}${p.respond_by ? `, due ${day(p.respond_by)}` : ""}`,
          body: <Button variant="primary" size="small" onClick={() => nav(`/recovery/plan/${p.id}`)}>Fill in your part</Button> }))} />
        : <p className="rc-lede">Nothing waiting for you.</p>}
      {waiting.length ? <FullHeading>Every plan</FullHeading> : null}
      <Sheet flush title="Students in your classes">
        <PlanTable id="rc-teaching" rows={rows} empty="No work recovery plans for students in your classes."
          extra={(p) => p.my_waiting ? <Tag tone="amber">Your part: {p.my_courses.join(", ")}</Tag> : p.advisee ? <Tag>Your advisee</Tag> : null} />
      </Sheet>
    </>
  );
}

function All({ rows }: { rows: any[] }) {
  const [show, setShow] = useStored<"open" | "waiting" | "closed" | "all">("rc-show", "open");
  const list = rows.filter((p) => show === "all" ? true : show === "closed" ? p.status === "closed" : p.status !== "closed" && (show !== "waiting" || p.waiting_on.length));
  const waiting = rows.filter((p) => p.status !== "closed" && p.waiting_on.length).length;
  return (
    <>
      <p className="rc-lede">{plural(rows.filter((p) => p.status !== "closed").length, "open plan")}{waiting ? <>, <strong>{waiting} waiting on a teacher</strong></> : ""}.</p>
      <Sheet flush>
        <div className="u-table-tools rc-tools">
          <Segmented label="Show" value={show} onChange={setShow} options={[["open", "Open"], ["waiting", "Waiting on a teacher"], ["closed", "Closed"], ["all", "All"]]} />
        </div>
        <PlanTable id="rc-all" rows={list} empty={rows.length ? "Nothing matches." : "No plans yet. Start one when a student comes back from a long absence or joins mid-year."}
          extra={(p) => p.waiting_on.length && p.status !== "closed" ? <span className="u-fine rc-sub">Waiting on {p.waiting_on.join(", ")}</span> : null} />
      </Sheet>
    </>
  );
}

// --- One plan --------------------------------------------------------------------------

function usePlan(id: string) {
  return useQuery<any>({ queryKey: [`/api/recovery/plans/${encodeURIComponent(id)}`] });
}
function useSetPlan(id: string) {
  const qc = useQueryClient();
  return (p: any) => { qc.setQueryData([`/api/recovery/plans/${encodeURIComponent(id)}`], p); qc.invalidateQueries({ queryKey: [LIST] }); };
}

function PlanPanel({ id, onClose }: { id: string; onClose: () => void }) {
  const q = usePlan(id);
  const nav = useNavigate();
  const p = q.data;
  return (
    <SidePanel wide kicker={p ? <>{p.kind === "transfer" ? "Joining mid-year" : "Extended absence"}, {when(p)}</> : "Work recovery"} title={p?.student_name || "Loading…"} onClose={onClose}
      foot={p ? <Button onClick={() => nav(`/recovery/plan/${id}`)}>Open the whole plan</Button> : null}>
      {q.isPending ? <Loading /> : q.error ? <Notice tone="error">{(q.error as Error).message}</Notice> : <Plan p={p} compact />}
    </SidePanel>
  );
}

function PlanPage({ id, tabs }: { id: string; tabs: [string, string][] }) {
  const q = usePlan(id);
  const p = q.data;
  useEffect(() => { if (p) document.title = `${p.relation === "student" ? "Your work recovery plan" : p.student_name} · ${appName()}`; }, [p]);
  const back = p?.relation === "coordinator" ? "/recovery/all" : p?.relation === "teacher" || p?.relation === "advisor" ? "/recovery/teaching" : null;
  return (
    <>
      <PageHead kicker={p ? <>{p.kind === "transfer" ? "Joining mid-year" : "Extended absence"}, {when(p)}</> : "Work recovery"}
        title={p ? (p.relation === "student" ? "Your work recovery plan" : p.student_name) : "Work recovery"} actions={<GuideMenu />} />
      {back && tabs.length ? <p className="rc-back"><Link to={back}>← All plans</Link> <span aria-hidden="true">·</span> <a href={`/students/${p.student_id}`}>Profile</a></p> : null}
      {q.isPending ? <Loading label="Loading the plan…" /> : q.error ? <Notice tone="error">{(q.error as Error).message}</Notice> : <Plan p={p} />}
    </>
  );
}

function Plan({ p, compact }: { p: any; compact?: boolean }) {
  const set = useSetPlan(p.id);
  const [filling, setFilling] = useState<Set<number>>(new Set());
  if (p.relation === "student") return <>{compact ? null : <StudentGuide guide={STUDENT_RECOVERY_GUIDE} />}<StudentView p={p} set={set} /></>;
  const coord = p.relation === "coordinator";
  const mine = coord ? [] : p.courses.filter((c: any) => c.mine);
  return (
    <div className="u-stack rc-plan">
      {p.status === "closed" ? <Notice>This plan is closed.</Notice> : null}
      {p.note ? <blockquote className="note-in-margin"><p>{p.note}</p><cite>{p.created_by}</cite></blockquote> : null}
      {mine.length ? <>
        <Asked lede={`Sort the work from ${p.student_name}'s time away for your ${mine.length > 1 ? "classes" : "class"}. The whole plan is below.`}
          items={mine.map((c: any) => ({ key: String(c.course_id), node: <TeacherPart p={p} c={c} set={set} />, done: c.status !== "waiting" }))} />
        <FullHeading hint="Every class, to read.">The full plan</FullHeading>
      </> : null}
      <Strip p={p} />
      {p.courses.map((c: any) => (c.mine && coord) || filling.has(c.course_id) ? <TeacherPart key={c.course_id} p={p} c={c} set={set} />
        : <ReadPart key={c.course_id} p={p} c={c} onFill={coord && !c.mine ? () => setFilling(new Set([...filling, c.course_id])) : undefined} />)}
      {coord && !compact ? <Coordinator p={p} set={set} /> : coord ? <CoordinatorQuick p={p} set={set} /> : null}
    </div>
  );
}

function Strip({ p }: { p: any }) {
  return (
    <section className="u-sheet rc-strip">
      <p className="rc-strip-head"><strong>{p.filled} of {plural(p.courses.length, "class", "classes")}</strong> filled in{p.respond_by && p.filled < p.courses.length ? `, due ${day(p.respond_by)}` : ""}.
        {p.items_to_do ? ` The student has done ${p.items_done} of ${plural(p.items_to_do, "item")}.` : ""}</p>
      <ul className="rc-strip-list">
        {p.courses.map((c: any) => (
          <li key={c.course_id}>
            <a href={`#c${c.course_id}`} onClick={(e) => { e.preventDefault(); document.getElementById(`c${c.course_id}`)?.scrollIntoView({ behavior: "smooth", block: "start" }); }}>{c.name}</a>
            <span className="u-muted u-small">{c.teachers && p.relation === "coordinator"
              ? (c.teachers.length ? c.teachers.map((t: any, i: number) => <span key={t.id ?? i} title={t.messaged_at ? `Messaged ${shortDate(t.messaged_at)}` : "Not messaged yet"}>{i ? ", " : ""}{t.name}
                {c.status === "waiting" && p.messaged_tracked ? <span className={t.messaged_at ? "rc-msg yes" : "rc-msg no"}>{t.messaged_at ? " (messaged)" : " (not messaged)"}</span> : null}</span>)
                : <span className="rc-msg no">No teacher in Canvas</span>)
              : (c.teacher_names || []).join(", ") || "Teacher not listed"}</span>
            <Tag tone={TONE[c.status]}>{STATUS[c.status] || c.status}</Tag>
          </li>
        ))}
      </ul>
    </section>
  );
}

function ItemLine({ i }: { i: any }) {
  const url = safeUrl(i.url);
  return (
    <li className={cx("rc-item", `dec-${i.decision || "none"}`)}>
      <span className="rc-dec">{(DECISIONS.find((d) => d[0] === i.decision) || ["", "Not sorted"])[1]}</span>
      <span className="rc-name"><Kind kind={i.kind} />{url ? <a href={url} target="_blank" rel="noopener">{i.name}</a> : i.name}</span>
      <span className="u-muted u-small">{i.due ? `by ${day(i.due)}` : ""}</span>
      {i.student_done ? <Tag tone="green">Done</Tag> : null}
      {i.note ? <span className="rc-note">{i.note}</span> : null}
    </li>
  );
}

function ReadPart({ p, c, onFill }: { p: any; c: any; onFill?: () => void }) {
  return (
    <section className="u-sheet rc-part" id={`c${c.course_id}`}>
      <div className="u-sheet-h rc-part-h"><span>{c.name}</span><Tag tone={TONE[c.status]}>{STATUS[c.status]}</Tag></div>
      <div className="u-sheet-body u-stack">
        <p className="u-muted u-small">{(c.teacher_names || []).join(", ")}{c.submitted_at ? `, ${shortDate(c.submitted_at)}` : ""}</p>
        <CanvasChanges kind="recovery" ch={c.canvas_changes} docId={p.id} courseId={c.course_id} canReview={false} after={() => {}} />
        {c.items.length ? <ul className="rc-items">{c.items.map((i: any, n: number) => <ItemLine key={i.id || n} i={i} />)}</ul> : null}
        {c.notes ? <p className="rc-teacher-note">{c.notes}</p> : null}
        {onFill ? <div className="u-row end"><Button variant="quiet" onClick={onFill}>Fill in for the teacher</Button></div> : null}
      </div>
    </section>
  );
}

// The teacher's part: the work Canvas lists, sorted one by one.
function TeacherPart({ p, c, set }: { p: any; c: any; set: (p: any) => void }) {
  const [editing, setEditing] = useState(c.status === "waiting" || !c.items);
  const qc = useQueryClient();
  if (!editing) {
    const a = c.canvas_applied;
    return (
      <section className="u-sheet rc-part" id={`c${c.course_id}`}>
        <div className="u-sheet-h rc-part-h"><span>{c.name}</span><Tag tone={TONE[c.status]}>{STATUS[c.status]}</Tag></div>
        <div className="u-sheet-body u-stack">
          <CanvasChanges kind="recovery" ch={c.canvas_changes} docId={p.id} courseId={c.course_id} canReview after={() => qc.invalidateQueries({ queryKey: [`/api/recovery/plans/${encodeURIComponent(p.id)}`] })} />
          <p className="u-muted u-small">Filled in by {c.submitted_by || "a teacher"}{c.submitted_at ? `, ${shortDate(c.submitted_at)}` : ""}{a ? `. Canvas updated: ${plural((a.excused || []).length, "item")} excused, ${plural((a.dates || []).length, "new due date")}.` : "."}</p>
          {c.items.length ? <ul className="rc-items">{c.items.map((i: any, n: number) => <ItemLine key={i.id || n} i={i} />)}</ul> : <p className="u-muted">Nothing to make up.</p>}
          {c.notes ? <p className="rc-teacher-note">{c.notes}</p> : null}
          <div className="u-row end"><Button onClick={() => setEditing(true)}>Change</Button></div>
        </div>
      </section>
    );
  }
  return <SortWork p={p} c={c} set={set} onDone={() => setEditing(false)} />;
}

type Row = { assignment_id?: number; name: string; kind?: string; url?: string; due_at?: string; turned_in?: boolean; missing?: boolean; excused?: boolean; decision: Decision | ""; due: string; note?: string };

function SortWork({ p, c, set, onDone }: { p: any; c: any; set: (p: any) => void; onDone: () => void }) {
  const confirm = useConfirm();
  const work = useQuery<any>({ queryKey: [`/api/recovery/plans/${p.id}/courses/${c.course_id}/work`], staleTime: 60_000 });
  const back = p.kind === "transfer" ? p.start : p.end || p.start;
  const daysOut = p.kind === "transfer" ? 10 : Math.max(1, Math.round((Date.parse(p.end || p.start) - Date.parse(p.start)) / 864e5) + 1);
  const defaultDue = addDays(back, Math.min(14, daysOut + 1));
  const [rows, setRows] = useState<Row[] | null>(null);
  const [notes, setNotes] = useState<string>(c.notes || "");
  const [sessions, setSessions] = useState<number | "">(c.sessions_missed ?? "");
  const [canvas, setCanvas] = useState(false);
  const [addName, setAddName] = useState("");
  const [busy, setBusy] = useState("");
  const [dirty, setDirty] = useState(false);
  useUnsavedGuard(dirty);
  useEffect(() => {
    if (!work.data || rows) return;
    // Items already saved but no longer in the window (extra ones) stay.
    const fromCanvas = new Set(work.data.items.map((w: any) => w.assignment_id));
    const all = [...work.data.items, ...(c.items || []).filter((i: any) => !i.assignment_id || !fromCanvas.has(i.assignment_id))];
    const saved = new Map((c.items || []).filter((i: any) => i.assignment_id).map((i: any) => [i.assignment_id, i]));
    setRows(all.map((r: any) => { const s: any = saved.get(r.assignment_id) || {}; return { ...r, decision: s.decision || r.decision || (r.turned_in ? "done" : ""), due: s.due || r.due || "", note: s.note ?? r.note ?? "" }; }));
  }, [work.data]); // eslint-disable-line react-hooks/exhaustive-deps
  const change = (i: number, patch: Partial<Row>) => { setRows(rows!.map((r, n) => (n === i ? { ...r, ...patch } : r))); setDirty(true); };
  const send = async (kind: "draft" | "share" | "none") => {
    if (kind === "none" && !(await confirm({ title: `Nothing to make up in ${c.name}?`, body: `${first(p.student_name)} will be told there's nothing to make up in this class.`, yes: "Tell them", no: "Not yet" }))) return;
    setBusy(kind);
    try {
      const out = await api<any>(`/api/recovery/plans/${p.id}/courses/${c.course_id}`, {
        items: kind === "none" ? [] : rows, notes, sessions_missed: sessions === "" ? "" : String(sessions), share: kind !== "draft", not_needed: kind === "none", canvas });
      const a = out.applied || {};
      setDirty(false);
      toast(kind === "draft" ? "Draft saved." : `Shared with ${first(p.student_name)}.${(a.excused || []).length || (a.dates || []).length ? ` Canvas: ${plural((a.excused || []).length, "item")} excused, ${plural((a.dates || []).length, "new due date")} set.` : ""}${(a.failed || []).length ? ` Canvas didn't take: ${a.failed.join(", ")}.` : ""}`,
        { kind: (a.failed || []).length ? "error" : undefined });
      set(out);
      if (kind !== "draft") onDone();
    } catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setBusy(""); }
  };
  const dueTime = work.data?.due_time || "";
  const sorted = rows ? rows.filter((r) => r.decision).length : 0;
  return (
    <section className="u-sheet rc-part rc-sorting" id={`c${c.course_id}`}>
      <div className="u-sheet-h rc-part-h"><span>{c.name}</span>{rows?.length ? <span className="u-muted u-small" role="status">{sorted} of {plural(rows.length, "item")} sorted</span> : null}</div>
      <p className="u-sheet-hint">{p.kind === "transfer" ? "Work due in Canvas before they joined" : `Work due while they were out and in the ${p.lookahead_days} days after`}. For each: is it required, modified, excused, or already done?</p>
      <div className="u-sheet-body u-stack">
        {work.isPending ? <Loading label="Reading the work from Canvas…" /> : work.error ? <Notice tone="error">{(work.error as Error).message}</Notice> : rows ? <>
          {rows.length ? <ol className="rc-work">{rows.map((r, i) => {
            const url = safeUrl(r.url);
            return (
              <li key={(r.assignment_id ?? "x") + "-" + i} className={cx("rc-row", `dec-${r.decision || "none"}`)}>
                <div className="rc-row-name">
                  <Kind kind={r.kind} />{url ? <a href={url} target="_blank" rel="noopener">{r.name}</a> : <span>{r.name}</span>}
                  {r.due_at ? <span className="u-fine">due {new Date(r.due_at).toLocaleString(undefined, { weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit" })}</span> : null}
                  {r.assignment_id ? (r.excused ? <Tag>Excused in Canvas</Tag> : r.turned_in ? <Tag tone="green">Turned in</Tag> : r.missing ? <Tag tone="red">Missing</Tag> : <Tag>Not turned in</Tag>) : <Tag>Not in Canvas</Tag>}
                  {!r.assignment_id ? <Button variant="quiet" size="small" onClick={() => { setRows(rows.filter((_, n) => n !== i)); setDirty(true); }}>Remove</Button> : null}
                </div>
                <div className="rc-row-do">
                  <Segmented small label={`What to do with ${r.name}`} value={r.decision} options={DECISIONS}
                    onChange={(v) => change(i, { decision: v, due: (v === "required" || v === "modified") && !r.due ? defaultDue : r.due })} />
                  {r.decision === "required" || r.decision === "modified" ? (
                    <label className="u-row u-small rc-due">By <input type="date" className="u-input" value={r.due} aria-label={`New due date for ${r.name}`} onChange={(e) => change(i, { due: e.target.value })} />
                      {dueTime ? <span className="u-fine" title="This course's default due time in Canvas">at {clock(dueTime)}</span> : null}</label>
                  ) : null}
                </div>
                {r.decision && r.decision !== "done" ? <TextInput value={r.note || ""} maxLength={1000} aria-label={`Note for ${r.name}`} onChange={(v) => change(i, { note: v })}
                  placeholder={r.decision === "modified" ? "What's different, e.g. answer questions 1–6 only" : "Note for the student (optional)"} /> : null}
              </li>
            );
          })}</ol> : <p className="u-muted">{p.kind === "transfer" ? "Nothing was due in Canvas before they joined." : "Nothing was due in Canvas while they were out or just after."}</p>}
          <div className="u-row">
            <TextInput value={addName} onChange={setAddName} maxLength={300} placeholder="e.g. Lab 4 makeup, or a presentation" aria-label="Something Canvas doesn't list" style={{ maxWidth: 320 }}
              onKeyDown={(e) => { if (e.key === "Enter" && addName.trim()) { e.preventDefault(); setRows([...rows, { name: addName.trim(), decision: "required", due: defaultDue, note: "" }]); setAddName(""); setDirty(true); } }} />
            <Button disabled={!addName.trim()} onClick={() => { setRows([...rows, { name: addName.trim(), decision: "required", due: defaultDue, note: "" }]); setAddName(""); setDirty(true); }}>Add</Button>
          </div>
          <Labelled label="Class sessions missed">{(id) => <NumberInput id={id} min={0} max={200} value={sessions} onChange={(v) => { setSessions(v); setDirty(true); }} style={{ width: 90 }} />}</Labelled>
          <Labelled label="Notes for the student" wide>{(id) => <TextArea id={id} rows={3} maxLength={4000} value={notes} onChange={(v) => { setNotes(v); setDirty(true); }} placeholder="How to approach it: what to focus on, office hours, labs or presentations to make up." />}</Labelled>
          <Check checked={canvas} onChange={setCanvas}>Also update Canvas for {first(p.student_name)}: excuse excused items in the gradebook, and give them the new due dates</Check>
          <div className="u-row end">
            {c.items && c.status !== "waiting" ? <Button variant="quiet" onClick={() => { setDirty(false); onDone(); }}>Cancel</Button> : null}
            <Button variant="quiet" busy={busy === "none" && "Saving…"} onClick={() => send("none")}>Nothing to make up</Button>
            <Button busy={busy === "draft" && "Saving…"} onClick={() => send("draft")}>Save draft</Button>
            <Button variant="primary" busy={busy === "share" && "Sharing…"} onClick={() => send("share")}>Share with {first(p.student_name)}</Button>
          </div>
        </> : null}
      </div>
    </section>
  );
}

function StudentView({ p, set }: { p: any; set: (p: any) => void }) {
  const qc = useQueryClient();
  const all = p.courses.flatMap((c: any) => c.items.map((i: any) => ({ ...i, course: c.name })));
  const todo = all.filter((i: any) => i.decision === "required" || i.decision === "modified").sort((a: any, b: any) => (a.due || "9").localeCompare(b.due || "9"));
  const excused = all.filter((i: any) => i.decision === "excused");
  const waiting = p.courses.filter((c: any) => c.status === "waiting");
  const left = todo.filter((i: any) => !i.student_done).length;
  const tick = async (i: any, done: boolean) => {
    const key = [`/api/recovery/plans/${encodeURIComponent(p.id)}`];
    const before = qc.getQueryData(key);
    qc.setQueryData(key, { ...p, courses: p.courses.map((c: any) => ({ ...c, items: c.items.map((x: any) => (x.id === i.id ? { ...x, student_done: done } : x)) })) });
    try { set(await api(`/api/recovery/plans/${p.id}/items/${encodeURIComponent(i.id)}/done`, { done })); }
    catch (e) { qc.setQueryData(key, before); toast((e as Error).message, { kind: "error" }); }
  };
  return (
    <div className="u-stack rc-plan">
      <p className="rc-lede">{todo.length ? <><strong>{left ? `${plural(left, "thing")} left to do` : "All done"}</strong>{left ? ", soonest first. Tick each one off when you've turned it in." : ". Nice work."}</> : "Your teachers are filling in your plan."}</p>
      {todo.length ? <Progress value={todo.length - left} max={todo.length} label={`${todo.length - left} of ${todo.length} done`} /> : null}
      {waiting.length ? <p className="u-muted">Still to come from {waiting.map((c: any) => c.name).join(", ")}.</p> : null}
      {todo.length ? (
        <Sheet flush tone="ask" title="To do">
          <ul className="rc-todo">{todo.map((i: any) => {
            const url = safeUrl(i.url);
            return (
              <li key={i.id} className={i.student_done ? "done" : undefined}>
                <input type="checkbox" checked={!!i.student_done} aria-label={`Done: ${i.name}`} onChange={(e) => tick(i, e.target.checked)} />
                <div>
                  <span className="rc-name"><Kind kind={i.kind} />{url ? <a href={url} target="_blank" rel="noopener">{i.name}</a> : i.name}{i.decision === "modified" ? <Tag>Modified</Tag> : null}</span>
                  <span className="u-muted u-small u-line">{i.course}{i.due ? `, by ${day(i.due)}` : ""}</span>
                  {i.note ? <span className="rc-note">{i.note}</span> : null}
                </div>
              </li>
            );
          })}</ul>
        </Sheet>
      ) : null}
      {excused.length ? (
        <details className="u-sheet rc-excused">
          <summary className="u-sheet-h">{plural(excused.length, "thing")} you don't need to turn in</summary>
          <div className="u-sheet-body"><p className="u-muted u-small">Excused: good to look over, but they won't count against you.</p>
            <ul className="rc-items">{excused.map((i: any) => <li key={i.id} className="rc-item"><span className="rc-name">{i.name}</span><span className="u-muted u-small">{i.course}</span>{i.note ? <span className="rc-note">{i.note}</span> : null}</li>)}</ul></div>
        </details>
      ) : null}
      {p.courses.some((c: any) => c.notes) ? (
        <Sheet title="From your teachers">
          {p.courses.filter((c: any) => c.notes).map((c: any) => <blockquote key={c.course_id} className="note-in-margin"><p>{c.notes}</p><cite>{c.name}, {(c.teacher_names || []).join(", ")}</cite></blockquote>)}
        </Sheet>
      ) : null}
    </div>
  );
}

// --- Coordinator ------------------------------------------------------------------------

function useCoordinator(p: any, set: (p: any) => void) {
  const [busy, setBusy] = useState("");
  const run = async (k: string, fn: () => Promise<any>, done?: (out: any) => string) => {
    setBusy(k);
    try { const out = await fn(); if (out && out.id) set(out); if (done) toast(done(out)); return out; }
    catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setBusy(""); }
  };
  const unsent = p.status !== "closed" && p.messaged_tracked ? p.courses.filter((c: any) => c.status === "waiting").flatMap((c: any) => (c.teachers || []).filter((t: any) => !t.messaged_at)) : [];
  const unsentN = new Set(unsent.map((t: any) => t.id)).size;
  return { busy, run, unsentN, waiting: p.courses.some((c: any) => c.status === "waiting") };
}

function CoordinatorQuick({ p, set }: { p: any; set: (p: any) => void }) {
  const { busy, run, unsentN, waiting } = useCoordinator(p, set);
  return (
    <PanelSection title="Coordinator">
      <div className="u-row">
        {unsentN ? <Button variant="primary" busy={busy === "notify" && "Sending…"} onClick={() => run("notify", () => api(`/api/recovery/plans/${p.id}/notify`, {}), (o) => o.later ? "Teachers will see it in their next summary email." : `Sent ${plural(o.sent, "message")}.`)}>Message {plural(unsentN, "teacher")} not messaged yet</Button> : null}
        {waiting ? <Button busy={busy === "remind" && "Sending…"} onClick={() => run("remind", () => api(`/api/recovery/plans/${p.id}/remind`, {}), (o) => `Sent ${plural(o.sent, "reminder")}.`)}>Remind teachers who haven't filled in</Button> : null}
      </div>
    </PanelSection>
  );
}

function Coordinator({ p, set }: { p: any; set: (p: any) => void }) {
  const { busy, run, unsentN, waiting } = useCoordinator(p, set);
  const confirm = useConfirm();
  const nav = useNavigate();
  const qc = useQueryClient();
  const [addId, setAddId] = useState("");
  const [addName, setAddName] = useState("");
  const [remove, setRemove] = useState("");
  return (
    <Sheet title="Coordinator">
      <div className="u-stack">
        <div className="u-row">
          {unsentN ? <Button variant="primary" busy={busy === "notify" && "Sending…"} onClick={() => run("notify", () => api(`/api/recovery/plans/${p.id}/notify`, {}), (o) => o.later ? "Teachers will see it in their next summary email." : `Sent ${plural(o.sent, "message")}.`)}>Message {plural(unsentN, "teacher")} not messaged yet</Button> : null}
          <Button disabled={!waiting} busy={busy === "remind" && "Sending…"} onClick={() => run("remind", () => api(`/api/recovery/plans/${p.id}/remind`, {}), (o) => `Sent ${plural(o.sent, "reminder")}.`)}>Remind teachers who haven't filled in</Button>
          <Button busy={busy === "status" && "Saving…"} onClick={() => run("status", () => api(`/api/recovery/plans/${p.id}/status`, { status: p.status === "closed" ? "open" : "closed" }), () => p.status === "closed" ? "Plan reopened." : "Plan closed.")}>
            {p.status === "closed" ? "Reopen the plan" : "Close the plan (the student is caught up)"}</Button>
        </div>
        <details className="rc-more"><summary>Change the classes</summary>
          <div className="u-row" style={{ marginTop: 8 }}>
            <TextInput inputMode="numeric" placeholder="Canvas course ID" aria-label="Canvas course ID" value={addId} onChange={setAddId} style={{ width: 150 }} />
            <TextInput placeholder="Name, e.g. Robotics (leadership)" aria-label="Course name" value={addName} onChange={setAddName} style={{ width: 260 }} />
            <Button disabled={!/^\d+$/.test(addId.trim())} busy={busy === "add" && "Adding…"} onClick={async () => { if (await run("add", () => api(`/api/recovery/plans/${p.id}/courses`, { add: { id: addId.trim(), name: addName } }), () => "Class added.")) { setAddId(""); setAddName(""); } }}>Add a class</Button>
            <Select auto aria-label="Class to take out" value={remove} onChange={async (v) => {
              setRemove(v);
              if (v && (await confirm({ title: "Take this class out of the plan?", body: "Its teacher's part goes with it.", yes: "Take it out", no: "Keep it" }))) await run("remove", () => api(`/api/recovery/plans/${p.id}/courses`, { remove: v }), () => "Class taken out.");
              setRemove("");
            }} options={[["", "Take out a class…"], ...p.courses.map((c: any) => [String(c.course_id), c.name] as [string, string])]} />
          </div>
        </details>
        {p.log.length ? <details className="rc-more"><summary>History</summary><ul className="rc-log">{p.log.map((h: any, i: number) => <li key={i}><span className="u-fine">{shortDate(h.at)}</span> {h.by}: {h.what}</li>)}</ul></details> : null}
        <div className="u-row end">
          <Button variant="danger" onClick={async () => {
            if (!(await confirm({ title: `Delete ${p.student_name}'s plan?`, body: "Teachers' parts go too. Changes already made in Canvas stay.", yes: "Delete it", no: "Keep it", danger: true }))) return;
            try { await api(`/api/recovery/plans/${p.id}/delete`, {}); await qc.invalidateQueries({ queryKey: [LIST] }); toast("Plan deleted."); nav("/recovery/all"); }
            catch (e) { toast((e as Error).message, { kind: "error" }); }
          }}>Delete this plan…</Button>
        </div>
      </div>
    </Sheet>
  );
}

// --- Starting a plan -----------------------------------------------------------------

function NewPlan() {
  const nav = useNavigate();
  const qc = useQueryClient();
  const [kind, setKind] = useState<"absence" | "transfer">("absence");
  const [student, setStudent] = useState<Person | null>(null);
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [respond, setRespond] = useState(addDays(todayIso(), 4));
  const [note, setNote] = useState("");
  const [notify, setNotify] = useState(true);
  const [picked, setPicked] = useState<Set<number>>(new Set());
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState("");
  // The same request id on a retry gives back the same plan, never a second one.
  const requestId = useMemo(() => "r" + Date.now().toString(36) + Math.random().toString(36).slice(2, 10), []);
  const courses = useQuery<any>({ queryKey: [`/api/recovery/students/${student?.id}/courses`], enabled: !!student });
  useEffect(() => { if (courses.data) setPicked(new Set(courses.data.courses.map((c: any) => c.id))); }, [courses.data]);
  const dirty = !!student || !!note;
  useUnsavedGuard(dirty && !busy);
  const submit = async () => {
    const problems: string[] = [];
    if (!student) problems.push("Choose a student.");
    if (!start) problems.push(kind === "transfer" ? "Give their first day." : "Give the first day away.");
    if (student && !picked.size) problems.push("Choose at least one class.");
    setProblem(problems.join(" "));
    if (problems.length) return;
    setBusy("Starting…");
    let out: any;
    try {
      out = await api(`/api/recovery/plans`, { kind, student_id: student!.id, student_name: student!.name, student_email: student!.email || "", start, end: kind === "absence" ? end || start : "",
        respond_by: respond, course_ids: [...picked], note, request_id: requestId });
    } catch (e) { setBusy(""); setProblem(`${(e as Error).message} If you try again, you won't get a second plan.`); return; }
    const notes = [out.existing ? "This plan was already started." : "Plan started."];
    if (out.no_teachers?.length) notes.push(`Canvas didn't list a teacher for ${out.no_teachers.join(", ")}, so nobody there was messaged.`);
    if (notify && !out.existing) {
      setBusy("Messaging teachers…");
      try {
        const m = await api<any>(`/api/recovery/plans/${out.id}/notify`, {});
        notes.push(m.later ? "Teachers will see it in their next summary email." : m.sent ? `${plural(m.sent, "teacher")} sent a Canvas message.` : "");
      } catch (e) { notes.push(`Messaging teachers didn't work (${(e as Error).message}). Use Message teachers on the plan to try again.`); }
    }
    await qc.invalidateQueries({ queryKey: [LIST] });
    setBusy("");
    toast(notes.filter(Boolean).join(" "));
    nav(`/recovery/plan/${out.id}`);
  };
  return (
    <Sheet>
      <div className="u-stack rc-new">
        <fieldset className="rc-why">
          <legend className="u-label">Why</legend>
          {([["absence", "Coming back from a long absence", "A hospital stay, a family crisis: more than a few days out."], ["transfer", "Joining mid-year", "A new student starting partway through a term."]] as const).map(([v, t, h]) => (
            <label key={v} className={cx("rc-why-opt", kind === v && "on")}><input type="radio" name="rc-kind" checked={kind === v} onChange={() => setKind(v)} />
              <span><strong>{t}</strong><span className="u-muted u-small u-line">{h}</span></span></label>
          ))}
        </fieldset>
        <div><span className="u-label">Student</span>
          <PersonSearch endpoint="/api/recovery/students" value={student} onChange={setStudent} autoFocus none="No student found. They need to have opened Insights, or be on the 4-year planner's list." /></div>
        <div className="u-form-grid">
          <Labelled label={kind === "transfer" ? "First day at school" : "First day away"}>{(id) => <TextInput id={id} type="date" value={start} onChange={setStart} />}</Labelled>
          {kind === "absence" ? <Labelled label="Last day away" hint="Actual or expected.">{(id) => <TextInput id={id} type="date" value={end} onChange={setEnd} />}</Labelled> : null}
          <Labelled label="Teachers fill in their part by">{(id) => <TextInput id={id} type="date" value={respond} onChange={setRespond} />}</Labelled>
        </div>
        <fieldset className="rc-classes"><legend className="u-label">Classes</legend>
          {!student ? <p className="u-muted u-small">Choose the student to see their classes.</p>
            : courses.isPending ? <Loading label="Reading their classes from Canvas…" />
            : courses.error ? <Notice tone="error">{(courses.error as Error).message}</Notice>
            : courses.data.courses.length ? courses.data.courses.map((c: any) => (
              <Check key={c.id} checked={picked.has(c.id)} onChange={(v) => { const n = new Set(picked); if (v) n.add(c.id); else n.delete(c.id); setPicked(n); }}>
                {c.name} <span className="u-muted u-small">{c.teachers.length ? c.teachers.map((t: any) => t.name).join(", ") : "teacher not listed: they'll find it from their class"}</span>
              </Check>
            )) : <p className="u-muted u-small">Canvas didn't list any current classes for this student.</p>}
        </fieldset>
        <Labelled label="Note for teachers" hint="Shown to every teacher with the plan." wide>{(id) => <TextArea id={id} rows={3} maxLength={2000} value={note} onChange={setNote}
          placeholder="What teachers should keep in mind, e.g. the student may still be recovering; focus on what's essential. Keep medical details out." />}</Labelled>
        <Check checked={notify} onChange={setNotify}>Send each teacher a Canvas message with a link to their part</Check>
        {problem ? <Notice tone="error">{problem}</Notice> : null}
        <div className="u-row end"><Button variant="primary" busy={busy || false} onClick={submit}>Start the plan</Button></div>
      </div>
    </Sheet>
  );
}
