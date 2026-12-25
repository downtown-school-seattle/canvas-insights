// Accommodations at the start of term: teachers read their students'
// accommodations class by class and tick each class as read; the people
// who keep Student support choose which tags count, start a round, and see
// who has read what.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link } from "react-router";
import { api } from "../../lib/api";
import { remember } from "../../shell/Find";
import { Button, Empty, Loading, Notice, PageHead, Sheet, Tag, TextInput, plural } from "../../ui/basics";
import { Who } from "../../ui/mark";
import { toast } from "../../ui/toast";
import { useConfirm } from "../../ui/overlay";
import "./accommodations.css";
import { appName } from "../../lib/boot";

const KEY = ["/api/accommodations"];
const shortDate = (d: string) => d ? new Date(d.length === 10 ? d + "T12:00:00" : d).toLocaleDateString(undefined, { month: "short", day: "numeric" }) : "";

export default function Accommodations() {
  const q = useQuery<any>({ queryKey: KEY });
  useEffect(() => { document.title = `Accommodations · ${appName()}`; remember("Accommodations"); }, []);
  if (q.isPending) return <><PageHead kicker="Student support" title="Accommodations" /><Loading /></>;
  if (q.error) return <><PageHead kicker="Student support" title="Accommodations" /><Notice tone="error">{(q.error as Error).message}</Notice></>;
  const d = q.data;
  const left = d.classes.filter((c: any) => c.state === "unread" || c.state === "changed");
  const withStudents = d.classes.filter((c: any) => c.students.length);
  return (
    <div className="ac-page">
      <PageHead kicker="Student support" title="Accommodations" />
      <div className="u-stack">
        {d.round && withStudents.length ? <Sheet tone={left.length ? "ask" : undefined} title={left.length ? `Read your students' accommodations (${left.length})` : "Your classes"}
          hint={`${d.round.name}${d.round.due ? `, by ${shortDate(d.round.due)}` : ""}. Read each class's accommodations and tick it as read. If they change later, the class asks again.`}>
          <div className="ac-classes">{withStudents.map((c: any) => <ClassCard key={c.course_id} c={c} />)}</div>
          {d.classes.length > withStudents.length ? <p className="u-fine">No one in {d.classes.filter((c: any) => !c.students.length).map((c: any) => c.name).join(", ")} has an accommodation.</p> : null}
          {d.tags_read_at ? <p className="u-fine">Accommodations as of {shortDate(d.tags_read_at)}, from the last read of Student support.</p> : null}
        </Sheet> : null}
        {d.manager ? <Manage d={d} /> : null}
      </div>
    </div>
  );
}

function ClassCard({ c }: { c: any }) {
  const qc = useQueryClient();
  const [busy, setBusy] = useState(false);
  const read = async () => {
    setBusy(true);
    try { await api("/api/accommodations/read", { course_id: c.course_id, sig: c.sig }); toast(`${c.name}: read.`); qc.invalidateQueries({ queryKey: KEY }); qc.invalidateQueries({ queryKey: ["/api/home"] }); }
    catch (e) { toast((e as Error).message, { kind: "error" }); qc.invalidateQueries({ queryKey: KEY }); }
    finally { setBusy(false); }
  };
  return (
    <section className={`ac-class s-${c.state}`} aria-label={c.name}>
      <div className="ac-class-head">
        <h3 className="ac-course">{c.name}</h3>
        {c.state === "read" ? <Tag tone="green">Read {shortDate(c.read_at)}</Tag> : c.state === "changed" ? <Tag tone="amber">Changed since you read it</Tag> : <Tag tone="ink">To read</Tag>}
      </div>
      <ul className="ac-students">{c.students.map((s: any) => <li key={s.sid}>
        <Who name={s.name}><Link to={`/students/${s.sid}`}>{s.name}</Link></Who>
        <span className="ac-tags">{s.tags.join(", ")}</span></li>)}</ul>
      {c.state !== "read" ? <Button variant={c.state === "changed" ? "primary" : "default"} busy={busy} onClick={read}>I've read these</Button> : null}
    </section>
  );
}

function Manage({ d }: { d: any }) {
  const qc = useQueryClient();
  const confirm = useConfirm();
  const [chosen, setChosen] = useState<string[]>(d.tags.filter((t: any) => t.chosen).map((t: any) => t.key));
  const [find, setFind] = useState("");
  const [name, setName] = useState("");
  const [due, setDue] = useState("");
  const [busy, setBusy] = useState("");
  const send = async (body: any, doing: string, said: (o: any) => string) => {
    setBusy(doing);
    try { const o = await api<any>("/api/accommodations/setup", body); toast(said(o)); qc.invalidateQueries({ queryKey: KEY }); }
    catch (e) { toast((e as Error).message, { kind: "error" }); }
    finally { setBusy(""); }
  };
  const shown = d.tags.filter((t: any) => t.label.toLowerCase().includes(find.toLowerCase()));
  const progress: any[] = d.progress || [];
  const waiting = progress.filter((p) => p.left).length;
  return (
    <>
      {d.round ? <Sheet title={`${d.round.name}: who has read their classes`} hint={`Started by ${d.round.by}, ${shortDate(d.round.started_at)}${d.round.due ? `, to read by ${shortDate(d.round.due)}` : ""}. Teachers see only their own classes.`}
        foot={<div className="ac-foot">
          <span className="u-fine">{waiting ? `${plural(waiting, "teacher")} still to read` : "Everyone has read theirs."}</span>
          {waiting ? <Button busy={busy === "remind"} onClick={async () => {
            setBusy("remind");
            try { const o = await api<any>("/api/accommodations/remind", {}); toast(`Reminded ${plural(o.told, "teacher")}.`); } catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setBusy(""); }
          }}>Remind them</Button> : null}
          <Button variant="quiet" busy={busy === "end"} onClick={async () => {
            if (await confirm({ title: `End ${d.round.name}?`, body: "Teachers stop being asked. What they read is kept.", yes: "End it" })) send({ end: true }, "end", () => "Round ended.");
          }}>End this round</Button></div>}>
          {progress.length ? <table className="u-table ac-progress"><thead><tr><th scope="col">Teacher</th><th scope="col">Classes</th></tr></thead>
            <tbody>{progress.map((p) => <tr key={p.id}><th scope="row">{p.name}</th>
              <td>{p.classes.map((c: any, i: number) => <span key={i} className={`ac-pill s-${c.state}`}>{c.name}: {c.state === "read" ? "read" : c.state === "changed" ? "changed" : "to read"}</span>)}</td></tr>)}</tbody></table>
            : <Empty title="No classes to read">No current class has a student with one of the chosen accommodations.</Empty>}
        </Sheet> : null}
      <Sheet tone="setup" title="Which tags are accommodations" hint="Canvas differentiation tags from the last read of Student support. Choose the ones teachers should read at the start of term; the rest stay out of it.">
        {d.tags.length ? <>
          {d.tags.length > 12 ? <TextInput aria-label="Find a tag" placeholder="Find a tag" value={find} onChange={setFind} className="ac-find" /> : null}
          <div className="ac-tags-pick">{shown.map((t: any) => <label key={t.key} className="check"><input type="checkbox" checked={chosen.includes(t.key)}
            onChange={(e) => setChosen(e.target.checked ? [...chosen, t.key] : chosen.filter((k) => k !== t.key))} /> {t.label}</label>)}</div>
          <p><Button busy={busy === "tags"} onClick={() => send({ tags: chosen }, "tags", () => "Saved.")}>Save the tags</Button></p>
        </> : <Empty title="No tags read yet">Open Student support once, so Insights can read the school's differentiation tags.</Empty>}
      </Sheet>
      {!d.round ? <Sheet title="Start a round" hint="Each teacher with a student holding one of the chosen tags is told, and asked on Home to read their classes.">
        <div className="ac-start">
          <label className="u-label" htmlFor="acName">Name</label><TextInput id="acName" placeholder="e.g. Fall 2026" value={name} onChange={setName} maxLength={80} />
          <label className="u-label" htmlFor="acDue">Read by (optional)</label><input id="acDue" className="u-input ac-date" type="date" value={due} onChange={(e) => setDue(e.target.value)} />
          <Button variant="primary" disabled={!name.trim() || !chosen.length} busy={busy === "start"}
            onClick={() => send({ tags: chosen, start: true, name, due }, "start", (o) => `Started. ${plural(o.told, "teacher")} told.`)}>Start and tell teachers</Button>
        </div>
      </Sheet> : null}
    </>
  );
}
