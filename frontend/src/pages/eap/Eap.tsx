// Academic support: Extra Accountability Procedures plans, started by the
// academic support team and tracked with check-ins until the student is
// back on track. A plan opens beside the list or on its own page. As the
// classic page (eap.js).

import { Who } from "../../ui/mark";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link, Navigate, useLocation, useNavigate, useParams } from "react-router";
import { api, queryClient } from "../../lib/api";
import { useStored, useUnsavedGuard } from "../../lib/state";
import { remember } from "../../shell/Find";
import { Asked, FullHeading } from "../../ui/asked";
import { Button, Check, Figure, Figures, Labelled, Loading, Notice, PageHead, Sheet, TextArea, TextInput, cx } from "../../ui/basics";
import { SidePanel, usePanel, WithPanel } from "../../ui/panel";
import { PersonSearch, Segmented, type Person } from "../../ui/pick";
import { GuideMenu, PageGuides, StudentGuide, type Guide } from "../../shell/guides";
import { EAP_GUIDE as EAP_STUDENT_GUIDE } from "../../shell/studentGuides";

// For the academic support team, starting a plan: the first time they open Academic support.
const EAP_GUIDES: Guide[] = [{ id: "eap-start", title: "Start an academic support plan", auto: true, steps: [
  { title: "Start a plan", text: "Plans are for the academic support team. Choose the student, then the kind of plan: Extra Accountability Procedures, an Academic Warning, or Delayed Course Advancement.", go: "/eap/new", goText: "Open Start a plan", target: "input[placeholder=\"Type a student's name\"]" },
  { title: "Say why", text: "Tick why, from the handbook, and set the meeting and first check-in. Notes say what prompted it; the team and the student's advisor see them.", target: "textarea" },
  { title: "Start it", text: "Start the plan opens it. Nothing is shared with the student yet.", target: "Start the plan", done: () => location.pathname.startsWith("/eap/case/") },
  { title: "Ask teachers for input", text: "Ask teachers for input sends each chosen teacher a request; their answers gather on the plan. Advisors can add theirs any time.", target: "Ask teachers for input" },
  { title: "The meeting and the plan", text: "Write up the meeting, then the plan: immediate steps, longer-term steps and check-ins. Save the plan as you go.", target: "Save the plan" },
  { title: "Share it when it's ready", text: "Share with the student once you've met; they see their steps and check-ins, never the team's notes.", target: "Share with the student" },
] }];
import { DataTable, Hl } from "../../ui/table";
import { toast } from "../../ui/toast";
import { addDays, day } from "../requests/util";
import { Case, KindTag, StatusTag, Trend } from "./Case";
import { LIST, todayIso } from "./util";
import "./eap.css";
import { appName } from "../../lib/boot";


export default function Eap() {
  const q = useQuery<any>({ queryKey: [LIST], refetchInterval: 90_000 });
  const { tab, id } = useParams();
  const loc = useLocation();
  const nav = useNavigate();
  const [panel, , close] = usePanel();
  useEffect(() => { document.title = `Academic support · ${appName()}`; remember("Academic support"); }, []);
  useEffect(() => { const h = loc.hash.slice(1); if (h) nav(`/eap/${h}`, { replace: true }); }, [loc.hash, nav]);
  if (q.isPending) return <><PageHead kicker="Academic support" title="Academic support" /><Loading /></>;
  if (q.error) return <><PageHead kicker="Academic support" title="Academic support" /><Notice tone="error">{(q.error as Error).message}</Notice></>;
  const base = q.data;
  const me = base.me;
  if (tab === "case" && id) return <CasePage base={base} id={id} />;
  const tabs: [string, string][] = [];
  if (me.team) tabs.push(["all", "Plans"], ["new", "Start a plan"]);
  if (base.advising.length) tabs.push(["advising", "My advisees"]);
  if (base.input.length) tabs.push(["input", "Input requested"]);
  if ((base.teaching || []).length) tabs.push(["teaching", "Your students"]);
  const cur = (tabs.find((x) => x[0] === tab) || tabs[0] || [""])[0];
  if (!cur && base.mine.length) return <Navigate replace to={`/eap/case/${base.mine[0].id}`} />;
  const pid = panel?.startsWith("case:") ? panel.slice(5) : null;
  const titles: Record<string, string> = { all: "Academic support", new: "Start a support plan", advising: "My advisees' plans", input: "Your input requested", teaching: "Your students' plans" };
  return (
    <WithPanel panel={pid ? <CasePanel key={pid} base={base} id={pid} onClose={close} /> : null}>
      {me.team ? <PageGuides guides={EAP_GUIDES} /> : null}
      <PageHead kicker={cur === "all" || cur === "new" ? "Extra Accountability Procedures" : "Academic support"} title={titles[cur] || "Academic support"}
        actions={me.team ? <><GuideMenu />{cur !== "new" ? <Button variant="primary" onClick={() => nav("/eap/new")}>Start a plan</Button> : null}</> : null} />
      {tabs.length > 1 ? <nav className="u-tabs" aria-label="Academic support">{tabs.map(([k, t]) => <Link key={k} to={`/eap/${k}`} aria-current={k === cur ? "page" : undefined}>{t}</Link>)}</nav> : null}
      {cur === "new" && me.team ? <NewPlan base={base} />
        : cur === "all" && me.team ? <All base={base} />
        : cur === "advising" ? <Others base={base} rows={base.advising} title="My advisees' plans" empty="None of your advisees has a plan." />
        : cur === "input" ? <Others base={base} rows={base.input} title="Your input requested" empty="Nothing asked of you." />
        : cur === "teaching" ? <Others base={base} rows={base.teaching} title="Your students' plans" empty="None of your students has a plan." />
        : <p className="u-muted">Nothing here for you.</p>}
    </WithPanel>
  );
}

function CaseTable({ base, id, rows, empty }: { base: any; id: string; rows: any[]; empty: string }) {
  const [panel, open] = usePanel();
  const today = todayIso();
  return (
    <DataTable id={id} rows={rows} rowKey={(c: any) => c.id} selected={panel?.startsWith("case:") ? panel.slice(5) : null} onOpen={(c: any) => open(`case:${c.id}`)} prefetch={(r: any) => queryClient.prefetchQuery({ queryKey: [`/api/eap/cases/${encodeURIComponent(r.id)}`], staleTime: 60_000 })}
      findText={(c: any) => c.student_name} findLabel="Find a student" noun={["plan", "plans"]} empty={empty}
      columns={[
        { key: "s", label: "Student", rowHeader: true, sort: (c: any) => c.student_name, render: (c: any) => <Who name={c.student_name} tone={c.status === "closed" ? undefined : c.kind === "warning" ? "red" : "amber"} toneLabel={c.kind === "warning" ? "on Academic Warning" : "on a plan"}><Hl>{c.student_name}</Hl>{c.class_of ? <span className="u-fine u-line">Class of {c.class_of}</span> : null}</Who> },
        { key: "k", label: "Plan", sort: (c: any) => c.kind + c.status, render: (c: any) => <span className="u-chips"><KindTag k={c.kind} /><StatusTag base={base} s={c.status} /></span> },
        { key: "w", label: "Why", render: (c: any) => <span className="u-small">{c.reasons.join("; ")}</span> },
        { key: "a", label: "Actions", sort: (c: any) => (c.actions ? c.actions_done / c.actions : -1), render: (c: any) => <span className="u-small">{c.actions ? `${c.actions_done} of ${c.actions} done` : "No actions yet"}{c.confirmed ? null : <span className="u-muted">, not confirmed</span>}</span> },
        { key: "t", label: "Late + missing at check‑ins", render: (c: any) => <Trend points={c.trend} /> },
        { key: "n", label: "Next check‑in", sort: (c: any) => c.next_checkin || "9", render: (c: any) => c.next_checkin ? <span className={c.next_checkin <= today && c.status !== "closed" ? "ea-hot" : ""}>{day(c.next_checkin)}</span> : "" },
      ]} />
  );
}

function All({ base }: { base: any }) {
  const [show, setShow] = useStored<"active" | "due" | "closed" | "all">("ea-show", "active");
  const today = todayIso();
  const open = base.all.filter((c: any) => c.status !== "closed");
  const due = open.filter((c: any) => c.next_checkin && c.next_checkin <= today);
  const rows = base.all.filter((c: any) => (show === "all" || (show === "closed" ? c.status === "closed" : c.status !== "closed")) && (show !== "due" || (c.next_checkin && c.next_checkin <= today)));
  return (
    <div className="u-stack">
      <Figures>
        <Figure value={open.filter((c: any) => c.status === "open").length} label="open" />
        <Figure value={open.filter((c: any) => c.status === "monitoring").length} label="monitoring" />
        <Figure value={open.filter((c: any) => c.kind === "warning").length} label="on Academic Warning" />
        <Figure value={due.length} label="check-ins due" hot={due.length > 0} />
      </Figures>
      <Sheet flush>
        <div className="u-table-tools ea-tools"><Segmented label="Show" value={show} onChange={setShow} options={[["active", "Open and monitoring"], ["due", "Check-in due"], ["closed", "Closed"], ["all", "All"]]} /></div>
        <CaseTable base={base} id="ea-all" rows={rows} empty={base.all.length ? "Nothing matches." : "No plans yet. Start one after the EAP meeting is set."} />
      </Sheet>
    </div>
  );
}

function Others({ base, rows, title, empty }: { base: any; rows: any[]; title: string; empty: string }) {
  const nav = useNavigate();
  // Plans that still need something from you, first.
  const seen = new Set<string>();
  const items = [...base.input, ...base.advising].filter((r: any) => (r.for_me || []).length && !seen.has(r.id) && seen.add(r.id))
    .map((r: any) => ({ key: r.id, title: r.student_name, sub: r.kind_label, body: <div className="u-row"><span className="u-small">{r.for_me.join(", ")}</span><Button size="small" variant="primary" onClick={() => nav(`/eap/case/${r.id}`)}>Open the plan</Button></div> }));
  return (
    <>
      {items.length ? <><Asked lede="Plans that need something from you. Every plan is listed below." items={items} /><FullHeading>{title}</FullHeading></> : null}
      <Sheet flush><CaseTable base={base} id={`ea-${title}`} rows={rows} empty={empty} /></Sheet>
    </>
  );
}

function useCase(id: string) { return useQuery<any>({ queryKey: [`/api/eap/cases/${encodeURIComponent(id)}`] }); }

function CasePanel({ base, id, onClose }: { base: any; id: string; onClose: () => void }) {
  const q = useCase(id);
  const nav = useNavigate();
  const c = q.data;
  return (
    <SidePanel wide kicker={c ? `${c.kind_label}, started ${new Date(c.opened_at).toLocaleDateString(undefined, { month: "short", day: "numeric" })}` : "Academic support"} title={c?.student_name || "Loading…"} onClose={onClose}
      foot={c ? <Button onClick={() => nav(`/eap/case/${id}`)}>Open the whole plan</Button> : null}>
      {q.isPending ? <Loading /> : q.error ? <Notice tone="error">{(q.error as Error).message}</Notice> : <Case base={base} c={c} compact />}
    </SidePanel>
  );
}

function CasePage({ base, id }: { base: any; id: string }) {
  const q = useCase(id);
  const c = q.data;
  const stu = c?.relation === "student";
  useEffect(() => { if (c) document.title = `${stu ? "Your support plan" : c.student_name} · ${appName()}`; }, [c, stu]);
  const back = c ? { team: "/eap/all", advisor: "/eap/advising", teacher: (base.input || []).some((x: any) => x.id === c.id) ? "/eap/input" : "/eap/teaching" }[c.relation as string] : null;
  return (
    <>
      <PageHead kicker={c ? `${c.kind_label}, started ${new Date(c.opened_at).toLocaleDateString(undefined, { month: "short", day: "numeric" })}${c.advisor && !stu ? `, advisor ${c.advisor}` : ""}` : "Academic support"}
        title={c ? (stu ? "Your support plan" : c.student_name) : "Academic support"} actions={<GuideMenu />} />
      {stu ? <StudentGuide guide={EAP_STUDENT_GUIDE} /> : null}
      {back ? <p className="ea-back"><Link to={back}>← Academic support</Link> <span aria-hidden="true">·</span> <a href={`/students/${c.student_id}`}>Profile</a></p> : null}
      {q.isPending ? <Loading label="Loading the plan…" /> : q.error ? <Notice tone="error">{(q.error as Error).message}</Notice> : <Case base={base} c={c} />}
    </>
  );
}

function NewPlan({ base }: { base: any }) {
  const nav = useNavigate();
  const qc = useQueryClient();
  const [student, setStudent] = useState<Person | null>(null);
  const [kind, setKind] = useState("eap");
  const [why, setWhy] = useState<string[]>([]);
  const [note, setNote] = useState("");
  const [period, setPeriod] = useState("");
  const [course, setCourse] = useState("");
  const [meeting, setMeeting] = useState("");
  const [next, setNext] = useState(addDays(todayIso(), 14));
  const [snap, setSnap] = useState(true);
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState("");
  useUnsavedGuard((!!student || !!note) && !busy);
  const submit = async () => {
    if (!student || !why.length) { setProblem(`${!student ? "Choose a student. " : ""}${!why.length ? "Choose at least one reason." : ""}`); return; }
    setBusy(snap ? "Reading Canvas…" : "Starting…");
    try {
      const out = await api<any>("/api/eap/cases", { student_id: student.id, student_name: student.name, student_email: student.email || "", kind, reasons: why, reason_note: note,
        period, course, meeting_date: meeting, next_checkin: next, snapshot: snap });
      await qc.invalidateQueries({ queryKey: [LIST] });
      setBusy("");
      toast("Plan started. Add the meeting notes and the actions next.");
      nav(`/eap/case/${out.id}`);
    } catch (e) { setBusy(""); setProblem((e as Error).message); }
  };
  return (
    <Sheet>
      <div className="u-stack ea-new">
        <div><span className="u-label">Student</span><PersonSearch endpoint="/api/eap/students" value={student} onChange={setStudent} autoFocus none="No current student by that name." /></div>
        <fieldset className="ea-fieldset"><legend className="u-label">Kind of plan</legend>
          <Segmented label="Kind of plan" value={kind} onChange={setKind} options={Object.entries(base.kinds as Record<string, string>).map(([v, t]) => [v, t] as [string, string])} /></fieldset>
        <fieldset className="ea-fieldset"><legend className="u-label">Why (from the handbook)</legend>
          {Object.entries(base.reasons as Record<string, string>).map(([v, t]) => <Check key={v} checked={why.includes(v)} onChange={(on) => setWhy(on ? [...why, v] : why.filter((x) => x !== v))}>{t}</Check>)}</fieldset>
        <div className="u-form-grid">
          {kind === "warning" ? <Labelled label="Grading period">{(i) => <TextInput id={i} value={period} onChange={setPeriod} maxLength={80} placeholder="e.g. Fall quarter" />}</Labelled> : null}
          {kind === "dca" ? <Labelled label="Course and grade">{(i) => <TextInput id={i} value={course} onChange={setCourse} maxLength={200} placeholder="e.g. Geometry, D+" />}</Labelled> : null}
          <Labelled label="Meeting">{(i) => <TextInput id={i} type="date" value={meeting} onChange={setMeeting} />}</Labelled>
          <Labelled label="First check-in">{(i) => <TextInput id={i} type="date" value={next} onChange={setNext} />}</Labelled>
        </div>
        <Labelled label="Notes" hint="The team and the student's advisor see this." wide>{(i) => <TextArea id={i} rows={3} maxLength={2000} value={note} onChange={setNote} placeholder="What prompted it, e.g. absences in the last three weeks, or which grades." />}</Labelled>
        <Check checked={snap} onChange={setSnap}>Read the student's grades and late, missing and low work from Canvas now, as a starting point</Check>
        {problem ? <Notice tone="error">{problem}</Notice> : null}
        <div className={cx("u-row end")}><Button variant="primary" busy={busy || false} onClick={submit}>Start the plan</Button></div>
      </div>
    </Sheet>
  );
}

