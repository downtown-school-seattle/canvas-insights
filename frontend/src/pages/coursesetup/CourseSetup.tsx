// Course setup (admins): the school's checklist for getting a course ready,
// and every course's progress. As the classic page (course_setup.js).

import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link, useParams } from "react-router";
import { api } from "../../lib/api";
import { useStored, useUnsavedGuard } from "../../lib/state";
import { ago } from "../../lib/time";
import { remember } from "../../shell/Find";
import { Button, Check, Labelled, Loading, Notice, PageHead, Select, Sheet, Tag, TextArea, TextInput, cx, plural, Help } from "../../ui/basics";
import { Down, Up } from "../../ui/icons";
import { AddToDocket, DocketTasks, useDocketTasks } from "../../ui/docket";
import { Dialog } from "../../ui/overlay";
import { DataTable, Hl } from "../../ui/table";
import { toast } from "../../ui/toast";
import { safeUrl } from "../requests/util";
import "./coursesetup.css";
import { appName } from "../../lib/boot";

export default function CourseSetup() {
  const { tab } = useParams();
  const [year, setYear] = useStored("cs-year", "");
  const key = `/api/course-setup${year ? `?year=${encodeURIComponent(year)}` : ""}`;
  const q = useQuery<any>({ queryKey: [key], placeholderData: keepPreviousData });
  useEffect(() => { document.title = `Course setup · ${appName()}`; remember("Course setup"); }, []);
  const list = tab === "list";
  const d = q.data;
  const inDocket = useDocketTasks("course_setup")[d?.year || ""];
  return (
    <>
      <PageHead kicker="Course setup" title={list ? "The checklist" : "Every course"}
        actions={list ? null : <>
          {(d?.years || []).length > 1 ? <label className="u-row u-small">School year <Select auto value={d.year} onChange={setYear} options={d.years.map((y: string) => [y, y] as [string, string])} /></label> : null}
          {d?.year ? <><DocketTasks tasks={inDocket} /><AddToDocket of={`course_setup:${d.year}`} /></> : null}
        </>} />
      <nav className="u-tabs" aria-label="Course setup">
        <Link to="/course-setup" aria-current={!list ? "page" : undefined}>Every course</Link>
        <Link to="/course-setup/list" aria-current={list ? "page" : undefined}>The checklist</Link>
      </nav>
      {q.isPending ? <Loading label="Reading the year's courses…" /> : q.error && !d ? <Notice tone="error">{(q.error as Error).message}</Notice>
        : list ? <Checklist key={d.config.at || "x"} d={d} queryKey={key} /> : <Progress d={d} queryKey={key} />}
    </>
  );
}

function Checklist({ d, queryKey }: { d: any; queryKey: string }) {
  const qc = useQueryClient();
  const [items, setItems] = useState<any[]>(() => JSON.parse(JSON.stringify(d.config.items)));
  const [due, setDue] = useState(d.config.due || "");
  const [on, setOn] = useState(d.config.on !== false);
  const [dirty, setDirty] = useState(false);
  const [busy, setBusy] = useState(false);
  useUnsavedGuard(dirty);
  const set = (i: number, patch: object) => { setItems(items.map((it, n) => (n === i ? { ...it, ...patch } : it))); setDirty(true); };
  const move = (i: number, by: number) => { const j = i + by; if (j < 0 || j >= items.length) return; const n = items.slice(); [n[i], n[j]] = [n[j], n[i]]; setItems(n); setDirty(true); };
  const checks = Object.entries(d.checks as Record<string, string>);
  return (
    <div className="u-stack">
      <p className="cs-lede"><Help text={`What every course should have before students arrive. Teachers see it as Setup, the first tab of Insights in each course, with your help and a link to where in Canvas to do each one.`} /></p>
      <Sheet title="When">
        <div className="u-stack">
          <Check checked={on} onChange={(v) => { setOn(v); setDirty(true); }}>Show the checklist in courses</Check>
          <Labelled label="Courses should be set up by" hint="From three weeks before, the Setup tab opens first in courses with items left, and teachers see them on Home.">{(i) => <TextInput id={i} type="date" value={due} onChange={(v) => { setDue(v); setDirty(true); }} style={{ width: 170 }} />}</Labelled>
        </div>
      </Sheet>
      <Sheet title="Items">
        <ol className="cs-edit-list">{items.map((it, i) => (
          <li key={it.id || `n${i}`} className="cs-edit">
            <div className="cs-edit-head">
              <span className="cs-n">{i + 1}</span>
              <TextInput value={it.title} maxLength={140} aria-label={`Item ${i + 1}`} placeholder="What the course needs" onChange={(v) => set(i, { title: v })} />
              <Button variant="quiet" size="small" aria-label="Move up" disabled={!i} onClick={() => move(i, -1)}><Up /></Button>
              <Button variant="quiet" size="small" aria-label="Move down" disabled={i === items.length - 1} onClick={() => move(i, 1)}><Down /></Button>
              <Button variant="quiet" size="small" onClick={() => { setItems(items.filter((_, n) => n !== i)); setDirty(true); }}>Remove</Button>
            </div>
            <div className="u-form-grid">
              <Labelled label="Done when">{(id) => <Select id={id} value={it.auto || ""} onChange={(v) => set(i, { auto: v })} options={[["", "The teacher ticks it"], ...checks.map(([k, t]) => [k, `Insights checks: ${t.toLowerCase()}`] as [string, string])]} />}</Labelled>
              <Labelled label="Where to do it (optional)" hint="A path in the course (like /settings) or a web address, such as your handbook's page.">{(id) => <TextInput id={id} value={it.link || ""} placeholder="/settings, or https://…" onChange={(v) => set(i, { link: v })} />}</Labelled>
            </div>
            <Labelled label="Help for teachers" hint="Shown under the item in each course.">{(id) => <TextArea id={id} rows={3} maxLength={400} value={it.help || ""} onChange={(v) => set(i, { help: v })} />}</Labelled>
            <Check checked={it.required !== false} onChange={(v) => set(i, { required: v })}>Counts toward done</Check>
          </li>
        ))}</ol>
        <Button onClick={() => { setItems([...items, { id: "", title: "", help: "", auto: "", link: "", required: true }]); setDirty(true); }}>Add an item</Button>
      </Sheet>
      <div className="cs-save">{dirty ? <span className="u-muted u-small" role="status">Not saved yet.</span> : null}<Button variant="primary" disabled={!dirty} busy={busy && "Saving…"} onClick={async () => {
        setBusy(true);
        try { const out = await api<any>("/api/course-setup/config", { items, due, on }); qc.setQueryData([queryKey], { ...d, config: out.config }); setDirty(false); toast("Saved. Teachers see it the next time they open Insights in a course."); }
        catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setBusy(false); }
      }}>Save the checklist</Button></div>
    </div>
  );
}

function Progress({ d, queryKey }: { d: any; queryKey: string }) {
  const qc = useQueryClient();
  const [picked, setPicked] = useState<Set<number>>(() => new Set(d.courses.map((c: any) => c.id)));
  const [busy, setBusy] = useState("");
  const [messages, setMessages] = useState<any[] | null>(null);
  if (!(d.years || []).length) return <Notice tone="warn">Courses & rosters hasn't been given a school year's Canvas terms yet (<a href="/blackbaud#setup">Blackbaud, Setup</a>). Course setup shows progress for the courses in those terms; teachers still see the checklist in every course.</Notice>;
  const checked = d.courses.filter((c: any) => c.done != null);
  const done = checked.filter((c: any) => c.done >= c.total).length;
  const ids = [...picked];
  return (
    <div className="u-stack">
      <p className="u-muted u-small">{plural(d.courses.length, "course")} in {d.year}'s Canvas terms: {done} set up, {checked.length - done} with items left, {d.courses.length - checked.length} not checked yet{d.config.due ? `. Due ${new Date(d.config.due + "T12:00:00").toLocaleDateString(undefined, { month: "long", day: "numeric" })}.` : "."}</p>
      <Sheet flush>
        <DataTable id="cs-courses" rows={d.courses} rowKey={(c: any) => String(c.id)} noun={["course", "courses"]} findText={(c: any) => `${c.name} ${c.code || ""} ${c.teachers.join(" ")} ${c.left.join(" ")}`} findLabel="Find a course, teacher or item"
          tools={<div className="u-row">
            <Button disabled={!ids.length} busy={busy === "check" && `Reading ${plural(ids.length, "course")} from Canvas…`} onClick={async () => {
              setBusy("check");
              try { const out = await api<any>("/api/course-setup/check", { course_ids: ids }); await qc.invalidateQueries({ queryKey: [queryKey] }); toast(out.failed ? `${plural(out.failed, "course")} couldn't be read.` : "Checked in Canvas.", { kind: out.failed ? "error" : undefined }); }
              catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setBusy(""); }
            }}>Check the ticked courses in Canvas</Button>
            <Button disabled={!ids.length} busy={busy === "remind" && "Writing the messages…"} onClick={async () => {
              setBusy("remind");
              try { const out = await api<any>("/api/course-setup/remind", { course_ids: ids }); if (!out.messages.length) toast("Nobody to remind: those courses are done, or haven't been checked yet."); else setMessages(out.messages); }
              catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setBusy(""); }
            }}>Remind their teachers…</Button>
          </div>}
          pick={{ has: (c: any) => picked.has(c.id), label: (c: any) => c.name,
            set: (rows: any[], on: boolean) => { const n = new Set(picked); rows.forEach((c) => (on ? n.add(c.id) : n.delete(c.id))); setPicked(n); } }}
          columns={[
            { key: "n", label: "Course", rowHeader: true, sort: (c: any) => c.name, render: (c: any) => <>{safeUrl(d.canvas) ? <a href={`${d.canvas}/courses/${c.id}`} target="_top"><Hl>{c.name}</Hl></a> : <Hl>{c.name}</Hl>}<span className="u-fine" style={{ display: "block" }}>{[c.code, c.term].filter(Boolean).join(", ")}</span></> },
            { key: "t", label: "Teachers", className: "u-w-m", sort: (c: any) => c.teachers.join(", "), render: (c: any) => <Hl>{c.teachers.join(", ") || "—"}</Hl> },
            { key: "d", label: "Done", className: "u-w-m", sort: (c: any) => (c.done == null ? -1 : c.done / (c.total || 1)), render: (c: any) => c.done == null ? <span className="u-muted u-small">Not checked yet</span>
              : <><Tag tone={c.done >= c.total ? "green" : "amber"}>{c.done} of {c.total}</Tag>{c.checked_at ? <span className="u-fine" style={{ display: "block" }}>checked {ago(c.checked_at)}</span> : null}</> },
            { key: "l", label: "Left", render: (c: any) => <span className={cx("u-small", !c.left.length && "u-muted")}><Hl>{c.left.join(", ")}</Hl>{c.reminded_at ? <span className="u-fine" style={{ display: "block" }}>reminded {ago(c.reminded_at)}</span> : null}</span> },
          ]} />
      </Sheet>
      <p className="u-fine">A course is checked when its teacher opens Insights in it, or here. Teachers' own ticks count as soon as they make them.</p>
      {messages ? <Remind messages={messages} ids={ids} onClose={() => setMessages(null)} after={() => qc.invalidateQueries({ queryKey: [queryKey] })} /> : null}
    </div>
  );
}

function Remind({ messages, ids, onClose, after }: { messages: any[]; ids: number[]; onClose: () => void; after: () => void }) {
  const [busy, setBusy] = useState(false);
  return (
    <Dialog open onOpenChange={(o) => { if (!o) onClose(); }} title={`Send ${plural(messages.length, "message")}?`} description="One Canvas message to each teacher, from you, listing what's left in each of their courses."
      foot={<><Button variant="quiet" onClick={onClose}>Cancel</Button><Button variant="primary" busy={busy && "Sending…"} onClick={async () => {
        setBusy(true);
        try { const r = await api<any>("/api/course-setup/remind", { course_ids: ids, confirm: true }); toast(`Sent ${r.sent} of ${r.of} in Canvas Inbox.`); after(); onClose(); }
        catch (e) { toast((e as Error).message, { kind: "error" }); setBusy(false); }
      }}>Send {plural(messages.length, "message")}</Button></>}>
      <div className="cs-msgs">{messages.map((m, i) => <details key={i} className="cs-msg"><summary>{m.name} <span className="u-muted u-small">{plural(m.course_ids.length, "course")}</span></summary><pre>{m.body}</pre></details>)}</div>
    </Dialog>
  );
}
