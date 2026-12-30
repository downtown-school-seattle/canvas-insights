// The school-year runbook: the jobs that come round every year, with who
// owns them and when. Admins keep the list; owners mark their duties done
// for the year, and the list carries over by itself.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api } from "../../lib/api";
import { remember } from "../../shell/Find";
import { AppLink } from "../../shell/Shell";
import { Button, Empty, Loading, Notice, PageHead, Select, Sheet, Tag, TextArea, TextInput, plural } from "../../ui/basics";
import { AddToDocket, DocketTasks, hasDocket, useDocketTasks } from "../../ui/docket";
import { PersonSearch } from "../../ui/pick";
import { toast } from "../../ui/toast";
import { Season } from "./Season";
import "./runbook.css";
import { appName } from "../../lib/boot";
import { OnceLine } from "../../ui/surprise";

const KEY = ["/api/runbook"];
type Duty = { id: string; title: string; notes: string; month: number; day: number; owners: { id: number; name: string }[]; lead_days: number; link: string;
  due: string; state: "done" | "overdue" | "soon" | "later" | "next_year"; done: { by: string; at: string; note: string } | null; mine: boolean };
const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
const day = (d: string) => new Date(d + "T12:00:00").toLocaleDateString(undefined, { month: "short", day: "numeric" });

export default function Runbook() {
  const q = useQuery<any>({ queryKey: KEY });
  const [adding, setAdding] = useState(false);
  const [season, setSeason] = useState(false);
  useEffect(() => { document.title = `School-year runbook · ${appName()}`; remember("School-year runbook"); }, []);
  if (q.isPending) return <><PageHead kicker="Admin" title="School-year runbook" /><Loading /></>;
  if (q.error) return <><PageHead kicker="Admin" title="School-year runbook" /><Notice tone="error">{(q.error as Error).message}</Notice></>;
  const d = q.data;
  const duties: Duty[] = d.duties;
  const now = duties.filter((x) => x.mine && (x.state === "overdue" || x.state === "soon"));
  const months: [string, Duty[]][] = [];
  for (const x of duties) {
    const m = new Date(x.due + "T12:00:00").toLocaleDateString(undefined, { month: "long", year: "numeric" });
    const last = months[months.length - 1];
    if (last && last[0] === m) last[1].push(x); else months.push([m, [x]]);
  }
  return (
    <div className="rb-page">
      <PageHead kicker="Admin" title="School-year runbook" actions={d.editor ? <>
        {hasDocket() && duties.length ? <Button onClick={() => setSeason(true)}>Make a Docket project</Button> : null}
        <Button onClick={() => setAdding(true)}>Add a duty</Button></> : null} />
      {season ? <Season onClose={() => setSeason(false)} /> : null}
      <div className="u-stack">
        {duties.length && duties.every((x) => x.state === "done" || x.state === "next_year") && duties.some((x) => x.state === "done")
          ? <OnceLine id={`runbook-${d.year}`} text={<Notice tone="ok">Every duty for {d.year} is done. That's the whole year, ticked.</Notice>} /> : null}
        {now.length ? <Sheet tone="ask" title={`Yours, coming due (${now.length})`} hint="Mark each one done when it is: it's done for this school year, and comes round again next year.">
          <ul className="rb-list">{now.map((x) => <Row key={x.id} x={x} editor={d.editor} year={d.year} />)}</ul>
        </Sheet> : null}
        {adding ? <Sheet title="A new duty"><Form onDone={() => setAdding(false)} /></Sheet> : null}
        {d.starter.length ? <Starter starter={d.starter} newer={!!d.starter_newer} /> : null}
        {months.length ? <Sheet title={`The ${d.year} school year`} hint={d.editor ? "Every duty, in date order. Owners see theirs on Home as they come due, in their summary email, and on the year ribbon." : "Your duties this school year."}>
          {months.map(([m, rows]) => <section key={m} className="rb-month"><h3 className="rb-month-h">{m}</h3>
            <ul className="rb-list">{rows.map((x) => <Row key={x.id} x={x} editor={d.editor} year={d.year} />)}</ul></section>)}
        </Sheet> : !d.starter.length ? <Empty title="No duties yet">Add the jobs that come round every year, with who does them.</Empty> : null}
        {d.archived.length ? <details className="rb-archived"><summary>Put away ({d.archived.length})</summary>
          <ul className="rb-list">{d.archived.map((x: Duty) => <Row key={x.id} x={x} editor={d.editor} year={d.year} archived />)}</ul></details> : null}
      </div>
    </div>
  );
}

function Starter({ starter, newer }: { starter: any[]; newer: boolean }) {
  const qc = useQueryClient();
  const [busy, setBusy] = useState(false);
  return (
    <Sheet title={newer ? "Newer duties Insights can help with" : "Start with the usual ones"}
      hint={newer ? "Jobs that come round every year in parts of Insights added since this runbook was started. Add them, then give each an owner and a date that suits your school."
        : "Jobs that come round every year in Insights. Add them all, then give each an owner and change the dates to suit your school."}>
      <ul className="rb-starter">{starter.map((s, i) => <li key={i}><span className="rb-date">{MONTHS[s.month - 1].slice(0, 3)} {s.day}</span> {s.title}</li>)}</ul>
      <p><Button variant="primary" busy={busy} onClick={async () => {
        setBusy(true);
        try { const o = await api<any>("/api/runbook/duties", { starter: true }); toast(`${plural(o.added, "duty", "duties")} added.`); qc.invalidateQueries({ queryKey: KEY }); }
        catch (e) { toast((e as Error).message, { kind: "error" }); }
        finally { setBusy(false); }
      }}>Add these {starter.length}</Button></p>
    </Sheet>
  );
}

function Row({ x, editor, year, archived }: { x: Duty; editor: boolean; year: string; archived?: boolean }) {
  const qc = useQueryClient();
  // This year's tasks for it, and next year's once somebody plans ahead.
  const nextYear = `${Number(year.slice(0, 4)) + 1}-${String(Number(year.slice(0, 4)) + 2).slice(-2)}`;
  const all = useDocketTasks("runbook");
  const thisTime = all[`${x.id}@${year}`] || [];
  const inDocket = [...thisTime, ...(all[`${x.id}@${nextYear}`] || [])];
  const finished = !!thisTime.length && thisTime.every((t) => t.status === "done") && x.state !== "done";
  const [editing, setEditing] = useState(false);
  const [busy, setBusy] = useState("");
  const send = async (path: string, body: any, said: string, doing: string) => {
    setBusy(doing);
    try { await api(path, body); toast(said); qc.invalidateQueries({ queryKey: KEY }); qc.invalidateQueries({ queryKey: ["/api/home"] }); qc.invalidateQueries({ queryKey: ["/api/year"] }); }
    catch (e) { toast((e as Error).message, { kind: "error" }); }
    finally { setBusy(""); }
  };
  if (editing) return <li className="rb-row editing"><Form duty={x} onDone={() => setEditing(false)} /></li>;
  const tag = x.state === "done" ? <Tag tone="green">Done</Tag> : x.state === "overdue" ? <Tag tone="red">Overdue</Tag> : x.state === "soon" ? <Tag tone="amber">Coming due</Tag> : x.state === "next_year" ? <Tag>From next year</Tag> : null;
  return (
    <li className={`rb-row s-${x.state}`}>
      <span className="rb-date">{day(x.due)}</span>
      <div className="rb-main">
        <span className="rb-title">{x.link ? <AppLink href={x.link}>{x.title}</AppLink> : x.title} {archived ? null : tag}</span>
        <span className="u-fine">{x.owners.length ? x.owners.map((o) => o.name).join(", ") : "No owner yet"}{x.done ? `. Done by ${x.done.by}, ${day(x.done.at.slice(0, 10))}` : ""}</span>
        {x.notes ? <span className="rb-notes">{x.notes}</span> : null}
        {archived ? null : <DocketTasks tasks={inDocket} />}
        {finished && !archived && x.state !== "next_year" ? <span className="u-fine">Finished in Docket. If that's the whole duty, mark it done here too.</span> : null}
      </div>
      <div className="rb-actions">
        {archived ? <Button size="small" busy={busy === "back"} onClick={() => send("/api/runbook/duties", { id: x.id, archive: false }, "Brought back.", "back")}>Bring back</Button> : <>
          {x.state === "done" ? <Button size="small" variant="quiet" busy={busy === "undo"} onClick={() => send(`/api/runbook/${x.id}/done`, { done: false }, "Marked not done.", "undo")}>Not done yet</Button>
            : x.state === "next_year" ? null : (x.mine || editor) ? <Button size="small" busy={busy === "done"} onClick={() => send(`/api/runbook/${x.id}/done`, { done: true }, "Done for this year.", "done")}>Done</Button> : null}
          {x.state === "done" ? null : <AddToDocket of={`runbook:${x.id}`} id={`${x.id}@${x.state === "next_year" ? nextYear : year}`} size="small" variant="quiet" />}
          {editor ? <Button size="small" variant="quiet" onClick={() => setEditing(true)}>Change</Button> : null}
          {editor ? <Button size="small" variant="quiet" busy={busy === "away"} onClick={() => send("/api/runbook/duties", { id: x.id, archive: true }, "Put away. Bring it back from the list at the bottom.", "away")}>Put away</Button> : null}
        </>}
      </div>
    </li>
  );
}

function Form({ duty, onDone }: { duty?: Duty; onDone: () => void }) {
  const qc = useQueryClient();
  const [v, setV] = useState({ title: duty?.title || "", month: String(duty?.month || 9), day: String(duty?.day || 1), lead_days: String(duty?.lead_days ?? 7),
    link: duty?.link || "", notes: duty?.notes || "" });
  const [owners, setOwners] = useState<{ id: number; name: string }[]>(duty?.owners || []);
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    try {
      await api("/api/runbook/duties", { ...(duty ? { id: duty.id } : {}), ...v, month: Number(v.month), day: Number(v.day), lead_days: Number(v.lead_days), owners });
      toast("Saved."); qc.invalidateQueries({ queryKey: KEY }); qc.invalidateQueries({ queryKey: ["/api/year"] }); onDone();
    } catch (e) { toast((e as Error).message, { kind: "error" }); }
    finally { setBusy(false); }
  };
  const days = Array.from({ length: 31 }, (_, i) => String(i + 1));
  return (
    <div className="rb-form">
      <label className="u-label" htmlFor="rbTitle">What</label>
      <TextInput id="rbTitle" value={v.title} onChange={(t) => setV({ ...v, title: t })} maxLength={200} placeholder="e.g. Open the course request window" />
      <div className="rb-form-row">
        <div><label className="u-label" htmlFor="rbMonth">Due</label>
          <div className="rb-when"><Select id="rbMonth" value={v.month} onChange={(m) => setV({ ...v, month: m })} options={MONTHS.map((m, i) => [String(i + 1), m] as [string, string])} />
            <Select aria-label="Day" value={v.day} onChange={(dd) => setV({ ...v, day: dd })} options={days.map((dd) => [dd, dd] as [string, string])} /></div></div>
        <div><label className="u-label" htmlFor="rbLead">Remind from (days before)</label>
          <Select id="rbLead" value={v.lead_days} onChange={(l) => setV({ ...v, lead_days: l })} options={["3", "7", "14", "21", "30"].map((n) => [n, `${n} days`] as [string, string])} /></div>
      </div>
      <div><span className="u-label">Owners</span>
        <div className="rb-owners">{owners.map((o) => <span key={o.id} className="u-chip">{o.name}<button type="button" className="u-x" aria-label={`Remove ${o.name}`} onClick={() => setOwners(owners.filter((x) => x.id !== o.id))}>×</button></span>)}</div>
        <PersonSearch endpoint="/api/people" listKey="people" label="Add an owner" placeholder="Type a colleague's name" value={null}
          onChange={(p) => { if (p && !owners.some((o) => o.id === Number(p.id))) setOwners([...owners, { id: Number(p.id), name: p.name }]); }} /></div>
      <label className="u-label" htmlFor="rbLink">Where in Insights (optional)</label>
      <TextInput id="rbLink" value={v.link} onChange={(t) => setV({ ...v, link: t })} placeholder="/records" maxLength={300} />
      <label className="u-label" htmlFor="rbNotes">Notes (optional)</label>
      <TextArea id="rbNotes" rows={2} value={v.notes} onChange={(t) => setV({ ...v, notes: t })} maxLength={2000} />
      <p className="rb-form-actions"><Button variant="primary" busy={busy} disabled={!v.title.trim()} onClick={save}>Save</Button><Button variant="quiet" onClick={onDone}>Cancel</Button></p>
    </div>
  );
}
