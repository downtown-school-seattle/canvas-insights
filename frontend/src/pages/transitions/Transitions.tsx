// Arrivals & exits: a checklist for each student joining or leaving
// mid-year, and for new staff. A checklist opens beside the list, or on its
// own page. As the classic page (transitions.js).

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router";
import { api } from "../../lib/api";
import { useUnsavedGuard } from "../../lib/state";
import { remember } from "../../shell/Find";
import { Button, Check, Labelled, Loading, Notice, PageHead, Progress, Select, Sheet, Tag, TextArea, TextInput, cx, plural, Help } from "../../ui/basics";
import { Dialog, useConfirm } from "../../ui/overlay";
import { Steps } from "../../ui/steps";
import { SidePanel, usePanel, WithPanel } from "../../ui/panel";
import { PersonSearch, type Person } from "../../ui/pick";
import { DataTable, Hl } from "../../ui/table";
import { toast } from "../../ui/toast";
import { day } from "../requests/util";
import { Years } from "./Years";
import "./transitions.css";
import { appName } from "../../lib/boot";

const LIST = "/api/transitions";
const KIND: Record<string, [string, "green" | "amber" | "ink"]> = { arrival: ["Arriving", "green"], exit: ["Leaving", "amber"], staff: ["New staff", "ink"] };
const d10 = (iso?: string) => (iso ? day(iso.slice(0, 10)) : "");

export default function Transitions() {
  const q = useQuery<any>({ queryKey: [LIST], refetchInterval: 90_000 });
  const { tab, id } = useParams();
  const loc = useLocation();
  const nav = useNavigate();
  const [panel, open, close] = usePanel();
  useEffect(() => { document.title = `Arrivals & exits · ${appName()}`; remember("Arrivals & exits"); }, []);
  useEffect(() => { const h = loc.hash.slice(1); if (h) nav(`/transitions/${h}`, { replace: true }); }, [loc.hash, nav]);
  const cur = tab === "case" ? "" : tab === "new" ? "new" : tab === "closed" ? "closed" : tab === "years" ? "years" : "open";
  const cid = panel?.startsWith("case:") ? panel.slice(5) : null;
  if (tab === "case" && id) {
    return (
      <>
        <CaseHead id={id} />
        <p className="tr-back"><Link to="/transitions">← Every checklist</Link></p>
        <Checklist id={id} />
      </>
    );
  }
  const rows = (q.data?.cases || []).filter((c: any) => (cur === "closed") === (c.status === "closed"));
  return (
    <WithPanel panel={cid ? <CasePanel key={cid} id={cid} onClose={close} /> : null}>
      <PageHead kicker="Arrivals & exits" title={cur === "new" ? "Start a checklist" : cur === "years" ? "Over the years" : "Arrivals & exits"}
        actions={cur !== "new" ? <div className="tr-head-actions"><Graduates /><Button variant="primary" onClick={() => nav("/transitions/new")}>Start a checklist</Button></div> : null} />
      <nav className="u-tabs" aria-label="Arrivals & exits">
        {[["open", "Open"], ["new", "Start a checklist"], ["closed", "Closed"], ["years", "Over the years"]].map(([k, t]) => <Link key={k} to={k === "open" ? "/transitions" : `/transitions/${k}`} aria-current={k === cur ? "page" : undefined}>{t}</Link>)}
      </nav>
      {q.isPending ? <Loading /> : q.error ? <Notice tone="error">{(q.error as Error).message}</Notice> : cur === "new" ? <NewChecklist reasons={q.data.reasons || {}} /> : cur === "years" ? <Years /> : (
        <>
          <p className="tr-lede"><Help text={`A checklist for each student who joins or leaves partway through the year: Canvas classes, their advisor, plans and requests, and who needs to know. Steps tick themselves off as they're done in Insights.`} /></p>
          <Sheet flush>
            <DataTable id={`tr-${cur}`} rows={rows} rowKey={(c: any) => c.id} selected={cid} onOpen={(c: any) => open(`case:${c.id}`)} noun={["checklist", "checklists"]}
              findText={(c: any) => c.student_name} findLabel="Find a person"
              empty={cur === "closed" ? "No closed checklists yet." : "No open checklists. Start one when a student is about to join or leave."}
              columns={[
                { key: "n", label: "Who", rowHeader: true, sort: (c: any) => c.student_name, render: (c: any) => <Hl>{c.student_name}</Hl> },
                { key: "k", label: "Kind", sort: (c: any) => c.kind, render: (c: any) => <Tag tone={KIND[c.kind]?.[1]}>{KIND[c.kind]?.[0] || c.kind}</Tag> },
                { key: "d", label: "Day", sort: (c: any) => c.date || "", render: (c: any) => <span className="u-small">{c.kind === "exit" ? "Last day" : "First day"} {day(c.date)}</span> },
                { key: "p", label: "Done", sort: (c: any) => (c.of ? c.done / c.of : 0), render: (c: any) => c.of ? <Progress value={c.done} max={c.of} label={`${plural(c.done, "step")} of ${c.of} done`} /> : null },
              ]} />
          </Sheet>
        </>
      )}
    </WithPanel>
  );
}

// The graduating class: an exit checklist for each of them (reason Graduated), from the last day.
function Graduates() {
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const [last, setLast] = useState("");
  const [found, setFound] = useState<{ year: number; students: { id: number; name: string }[] } | null>(null);
  const [busy, setBusy] = useState("");
  const look = async (v: string) => {
    setLast(v); setFound(null);
    if (!/^\d{4}-\d{2}-\d{2}$/.test(v)) return;
    setBusy("look");
    try { setFound(await api<any>(`/api/transitions/graduates?date=${v}`)); } catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setBusy(""); }
  };
  const start = async () => {
    setBusy("start");
    try {
      const r = await api<any>("/api/transitions/graduates", { date: last, confirm: true });
      toast(`Started ${plural(r.made, "exit checklist")} for the class of ${r.year}.`);
      qc.invalidateQueries({ predicate: (x) => String(x.queryKey[0]).startsWith("/api/transitions") });
      setOpen(false); setFound(null); setLast("");
    } catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setBusy(""); }
  };
  const n = found?.students.length || 0;
  return <>
    <Button onClick={() => setOpen(true)}>Graduating class</Button>
    <Dialog open={open} onOpenChange={setOpen} title="Exit checklists for the graduating class"
      description="One each, with their reason as Graduated: Canvas enrollments, open plans and requests, their accounts and their final transcript."
      foot={<><Button onClick={() => setOpen(false)}>Not now</Button><Button variant="primary" disabled={!n} busy={busy === "start"} onClick={start}>{n ? `Start ${plural(n, "checklist")}` : "Start checklists"}</Button></>}>
      <Labelled label="Their last day">{(id) => <TextInput id={id} type="date" value={last} onChange={look} />}</Labelled>
      {busy === "look" ? <Loading /> : found ? (n
        ? <p className="u-small">The class of {found.year}: {found.students.slice(0, 12).map((s) => s.name).join(", ")}{n > 12 ? `, and ${n - 12} more` : ""}.</p>
        : <p className="u-small u-muted">No one in the class of {found.year} without an exit checklist already.</p>) : null}
    </Dialog>
  </>;
}

function useCase(id: string) { return useQuery<any>({ queryKey: [`/api/transitions/${encodeURIComponent(id)}`] }); }

function CaseHead({ id }: { id: string }) {
  const q = useCase(id);
  const c = q.data;
  useEffect(() => { if (c) document.title = `${c.student_name} · ${appName()}`; }, [c]);
  return <PageHead kicker={c ? KIND[c.kind]?.[0] : "Arrivals & exits"} title={c?.student_name || "Loading…"} />;
}

function CasePanel({ id, onClose }: { id: string; onClose: () => void }) {
  const q = useCase(id);
  const nav = useNavigate();
  const c = q.data;
  return (
    <SidePanel wide kicker={c ? KIND[c.kind]?.[0] : "Arrivals & exits"} title={c?.student_name || "Loading…"} onClose={onClose}
      foot={<Button onClick={() => nav(`/transitions/case/${id}`)}>Open on its own page</Button>}>
      <Checklist id={id} />
    </SidePanel>
  );
}

function useSet(id: string) {
  const qc = useQueryClient();
  return (c: any) => { qc.setQueryData([`/api/transitions/${encodeURIComponent(id)}`], c); qc.invalidateQueries({ queryKey: [LIST] }); };
}

function Checklist({ id }: { id: string }) {
  const q = useCase(id);
  const set = useSet(id);
  const qc = useQueryClient();
  if (q.isPending) return <Loading />;
  if (q.error) return <Notice tone="error">{(q.error as Error).message}</Notice>;
  const c = q.data;
  const done = c.steps.filter((s: any) => s.state === "done").length;
  const closed = c.status === "closed";
  const post = async (body: unknown, msg?: string) => {
    try { set(await api(`/api/transitions/${c.id}`, body)); if (msg) toast(msg); } catch (e) { toast((e as Error).message, { kind: "error" }); }
  };
  // Show the step done (or not) straight away; put it back if Insights refuses.
  const tick = async (s: any, on: boolean) => {
    const key = [`/api/transitions/${encodeURIComponent(id)}`];
    const before = qc.getQueryData(key);
    qc.setQueryData(key, { ...c, steps: c.steps.map((x: any) => (x.key === s.key ? { ...x, state: on ? "done" : "todo", ticked_by: on ? "you" : "" } : x)) });
    try { set(await api(`/api/transitions/${c.id}`, { tick: s.key, done: on })); } catch (e) { qc.setQueryData(key, before); toast((e as Error).message, { kind: "error" }); }
  };
  const allDone = !closed && c.steps.every((s: any) => s.state === "done" || s.optional || s.state === "later");
  return (
    <div className="u-stack tr-case">
      <div className="tr-sum">
        <p className="tr-lede">{c.kind === "exit" ? "Last day" : "First day"} {day(c.date)}.</p>
        <Progress value={done} max={c.steps.length} label={`${done} of ${c.steps.length} steps done`} />
        {allDone ? <Notice tone="ok">Everything that needs doing is done. Close the checklist when you're ready.</Notice> : null}
        {c.note ? <p className="tr-note">{c.note}</p> : null}
        {c.reasons?.length ? <label className="u-row u-small tr-reason">Why
          <Select auto value={c.reason || ""} disabled={closed} onChange={(v) => post({ reason: v }, "Saved")}
            options={[["", "Not given"], ...c.reasons.map((r: string) => [r, r] as const)] as const} /></label> : null}
      </div>
      <ol className="tr-steps">
        {c.steps.map((s: any, i: number) => {
          const canTick = !closed && !s.mentor && (s.manual || s.state !== "done" || s.ticked_by);
          return (
            <li key={s.key} className={cx("tr-step", s.state === "done" && "done", (s.optional || s.state === "later") && "optional")}>
              <span className="tr-tick" aria-hidden="true">{s.state === "done" ? "✓" : i + 1}</span>
              <div className="u-stack tr-step-body">
                <h3 className="tr-title">{s.title}{s.optional ? <Tag>If it applies</Tag> : null}{s.state === "later" ? <Tag>Later</Tag> : null}
                  <span className="u-hide">{s.state === "done" ? " (done)" : " (not done yet)"}</span></h3>
                <p className="u-hint">{s.detail}</p>
                {s.ticked_by ? <p className="u-fine">Ticked by {s.ticked_by} {d10(s.ticked_at)}</p> : null}
                {(s.links || []).length ? <p className="u-small">{s.links.map((l: any, j: number) => <span key={j}>{j ? ", " : ""}<a href={l.href}>{l.text}</a></span>)}</p> : null}
                {s.rosters ? <Rosters c={c} r={s.rosters} /> : null}
                {s.canvas ? <Enrollments c={c} set={set} /> : null}
                {s.mentor && !closed && s.state !== "done" ? <Mentor onPick={(p) => post({ mentor: { id: p.id, name: p.name } }, `${p.name} is the mentor.`)} /> : null}
                <div className="u-row">
                  {s.href ? <a className="u-btn small quiet" href={s.href}>Open</a> : null}
                  {s.mentor && s.state === "done" && !closed ? <Button variant="quiet" size="small" onClick={() => post({ mentor: null })}>Change mentor</Button> : null}
                  {canTick ? <Button variant="quiet" size="small" onClick={() => tick(s, !s.ticked_by)}>{s.ticked_by ? "Untick" : "Mark done"}</Button> : null}
                </div>
              </div>
            </li>
          );
        })}
      </ol>
      <div className="u-row end">
        <Button onClick={() => post({ status: closed ? "open" : "closed" }, closed ? "Reopened." : "Checklist closed.")}>{closed ? "Reopen" : "Close the checklist"}</Button>
      </div>
      {c.history.length ? (
        <details className="tr-history"><summary>History ({c.history.length})</summary>
          <ul>{c.history.map((h: any, i: number) => <li key={i}><span className="u-fine">{d10(h.at)}</span> {h.by}: {h.what}</li>)}</ul></details>
      ) : null}
    </div>
  );
}

function Mentor({ onPick }: { onPick: (p: Person) => void }) {
  const [p, setP] = useState<Person | null>(null);
  return <PersonSearch endpoint="/api/people" listKey="people" label="Mentor" placeholder="Type a colleague's name" value={p} onChange={(x) => { setP(x); if (x) onPick(x); }} />;
}

// Arrivals: this student's changes in the newest Courses & rosters compare.
function Rosters({ c, r }: { c: any; r: any }) {
  const qc = useQueryClient();
  const confirm = useConfirm();
  const [busy, setBusy] = useState(false);
  if (!r.run_id) return <div className="tr-part"><p className="u-muted u-small">No compare yet.</p><a className="u-btn small" href="/blackbaud#rosters">Compare in Courses & rosters</a></div>;
  const todo = r.rows.filter((x: any) => !(x.result && x.result.ok));
  return (
    <div className="tr-part u-stack">
      <p className="u-fine">From the compare of {d10(r.at)}{r.by ? ` by ${r.by}` : ""}. Changes they need first (a new section, say) are included.</p>
      {r.rows.length ? <ul className="tr-rows">{r.rows.map((x: any) => (
        <li key={x.id} className={x.result ? (x.result.ok ? "ok" : "bad") : undefined}>
          <span>{x.label}</span>{x.group ? <span className="u-muted u-small">{x.group}</span> : null}
          {x.result ? <Tag tone={x.result.ok ? "green" : "red"}>{x.result.ok ? "Made" : `Didn't work: ${x.result.message || ""}`}</Tag> : null}
        </li>
      ))}</ul> : null}
      <div className="u-row">
        {todo.length && !r.undone ? <Button variant="primary" size="small" busy={busy && "Making changes…"} onClick={async () => {
          if (!(await confirm({ title: `Make ${plural(todo.length, "change")} in Canvas, as you?`, body: <ul>{todo.map((x: any) => <li key={x.id}>{x.label}</li>)}</ul>, yes: "Make them", no: "Not yet" }))) return;
          setBusy(true);
          try { let left = 1; while (left) { const out = await api<any>(`/api/rosters/runs/${r.run_id}/apply`, { rows: todo.map((x: any) => x.id) }); left = out.left; }
            await qc.invalidateQueries({ queryKey: [`/api/transitions/${encodeURIComponent(c.id)}`] }); toast("Made in Canvas."); }
          catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setBusy(false); }
        }}>Make {plural(todo.length, "change")} in Canvas</Button> : null}
        <a className="u-btn small quiet" href="/blackbaud#rosters">Compare again</a>
      </div>
    </div>
  );
}

// Exits: the student's active enrollments, made inactive after a look.
function Enrollments({ c, set }: { c: any; set: (c: any) => void }) {
  const confirm = useConfirm();
  const [show, setShow] = useState(false);
  const q = useQuery<any>({ queryKey: [`/api/transitions/${c.id}/enrollments`], enabled: show });
  const [off, setOff] = useState<Set<number>>(new Set());
  const [busy, setBusy] = useState(false);
  if (!show) return <div className="tr-part"><Button size="small" onClick={() => setShow(true)}>Show their Canvas enrollments</Button></div>;
  if (q.isPending) return <div className="tr-part"><Loading label="Reading Canvas…" /></div>;
  if (q.error) return <div className="tr-part"><Notice tone="error">{(q.error as Error).message}</Notice></div>;
  const list = q.data.enrollments;
  if (!list.length) return <div className="tr-part"><p className="u-muted u-small">No active student enrollments in Canvas.</p></div>;
  const picked = list.filter((e: any) => !off.has(e.enrollment_id)).map((e: any) => e.enrollment_id);
  return (
    <div className="tr-part u-stack">
      <p className="u-fine">Active enrollments as a student. Making them inactive removes the student from the class lists without deleting anything.</p>
      {list.map((e: any) => <Check key={e.enrollment_id} checked={!off.has(e.enrollment_id)} onChange={(v) => { const n = new Set(off); if (v) n.delete(e.enrollment_id); else n.add(e.enrollment_id); setOff(n); }}>
        {e.course}{e.term ? <span className="u-muted"> {e.term}</span> : null}</Check>)}
      <div className="u-row"><Button variant="primary" size="small" disabled={!picked.length} busy={busy && "Making them inactive…"} onClick={async () => {
        if (!(await confirm({ title: `Make ${plural(picked.length, "enrollment")} inactive in Canvas, as you?`, body: "They can be switched back on in Canvas.", yes: "Make them inactive", no: "Not yet" }))) return;
        setBusy(true);
        try {
          const res = await api<any>(`/api/transitions/${c.id}/enrollments/inactivate`, { enrollments: picked });
          const bad = res.results.filter((x: any) => !x.ok);
          set(res.case);
          setShow(false);
          toast(bad.length ? `Canvas didn't allow ${bad.map((x: any) => x.course || x.enrollment_id).join(", ")}: ${bad[0].message || ""}` : "Made inactive in Canvas.", { kind: bad.length ? "error" : undefined });
        } catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setBusy(false); }
      }}>Make the ticked ones inactive</Button></div>
    </div>
  );
}

function NewChecklist({ reasons }: { reasons: Record<string, string[]> }) {
  const nav = useNavigate();
  const qc = useQueryClient();
  const [kind, setKind] = useState("arrival");
  const [who, setWho] = useState<Person | null>(null);
  const [date, setDate] = useState("");
  const [note, setNote] = useState("");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  useUnsavedGuard((!!who || !!note) && !busy);
  const KINDS = [["arrival", "A student joining mid-year", "A new student starting partway through a term."], ["exit", "A student leaving", "Withdrawing or transferring out before the end of the year."],
    ["staff", "New staff", "A teacher or staff member joining: accounts, courses, a mentor, sign-offs and 30/60/90-day check-ins."]];
  const start = async () => {
    if (!who) { setProblem(kind === "staff" ? "Choose the person first." : "Choose the student first."); return; }
    setBusy(true);
    try {
      const out = await api<any>(LIST, { kind, student_id: who.id, student_name: who.name, date, note, reason: kind === "staff" ? "" : reason });
      await qc.invalidateQueries({ queryKey: [LIST] });
      setBusy(false);
      nav(`/transitions/case/${out.id}`);
    } catch (e) { setProblem((e as Error).message); setBusy(false); }
  };
  return (
    <Steps id="new" label="Start a checklist" leave={{ text: "Leave without starting", onLeave: () => nav("/transitions") }}
      steps={[
        { key: "who", title: "Who it's for", ready: who ? true : kind === "staff" ? "Choose the person." : "Choose the student.", body: <div className="u-stack tr-new">
          <fieldset className="tr-kinds"><legend className="u-label">Who</legend>
            {KINDS.map(([v, t, h]) => (
              <label key={v} className={cx("tr-kind", kind === v && "on")}><input type="radio" name="tr-kind" checked={kind === v} onChange={() => { setKind(v); setWho(null); setReason(""); }} />
                <span><strong>{t}</strong><span className="u-muted u-small u-line">{h}</span></span></label>
            ))}
          </fieldset>
          <div><span className="u-label">{kind === "staff" ? "Person" : "Student"}</span>
            <PersonSearch key={kind} endpoint={kind === "staff" ? "/api/people" : "/api/transitions/students"} listKey={kind === "staff" ? "people" : "students"} label={kind === "staff" ? "Person" : "Student"}
              placeholder={kind === "staff" ? "Type their name" : "Type a student's name"} value={who} onChange={setWho}
              freeText={kind !== "exit" ? (t) => `Not in Canvas yet: use “${t}”` : undefined} /></div>
        </div> },
        { key: "when", title: "When, and anything to know", body: <div className="u-stack tr-new">
          <p className="u-muted">{KINDS.find(([v]) => v === kind)?.[1]}: <strong>{who?.name}</strong>.</p>
          <div className="u-form-grid">
            <Labelled label={kind === "exit" ? "Last day" : "First day"}>{(i) => <TextInput id={i} type="date" value={date} onChange={setDate} />}</Labelled>
            {reasons[kind] ? <Labelled label="Why" hint="Optional. Counted in Over the years.">{(i) => <Select id={i} value={reason} onChange={setReason}
              options={[["", "Not given"], ...reasons[kind].map((r: string) => [r, r] as const)] as const} />}</Labelled> : null}
          </div>
          <Labelled label="Notes" hint="Seen by the people who handle arrivals and exits." wide>{(i) => <TextArea id={i} rows={3} value={note} onChange={setNote} placeholder="Anything the others handling this should know: their last school, a family contact, records requested…" />}</Labelled>
          {problem ? <Notice tone="error">{problem}</Notice> : null}
        </div> },
      ]}
      finish={<Button variant="primary" busy={busy && "Starting…"} onClick={start}>Start the checklist</Button>} />
  );
}
