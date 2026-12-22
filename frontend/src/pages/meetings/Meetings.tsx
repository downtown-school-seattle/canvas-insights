// Support meetings: the student support team's agenda, gathered from what
// Insights keeps; decisions and asks during the meeting; asks on the Home of
// whoever is asked. People who are only asked see just their asks.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link } from "react-router";
import { api } from "../../lib/api";
import { remember } from "../../shell/Find";
import { Button, Check, Empty, Loading, Notice, PageHead, Sheet, Tag, TextArea, TextInput, forgetKept, plural } from "../../ui/basics";
import { Who } from "../../ui/mark";
import { SidePanel, WithPanel } from "../../ui/panel";
import { PersonSearch } from "../../ui/pick";
import { toast } from "../../ui/toast";
import { useConfirm } from "../../ui/overlay";
import { NoteList, type Note } from "../../ui/notes";
import "./meetings.css";
import { appName } from "../../lib/boot";
import { playful } from "../../lib/surprise";

const KEY = ["/api/meetings"];
type Reason = { source: string; text: string; ref: string };
type Ask = { id: string; sid: number; student: string; to: string; to_id: number; text: string; due: string; status: string; done_note: string; by: string; meeting_date: string; mine: boolean };
type Item = { sid: number; name: string; reasons: Reason[]; decision: string; discussed: boolean; asks: Ask[]; people: { id: number; name: string; role: string }[] };
type Meeting = { id: string; date: string; status: string; items: Item[]; started_by: string; closed_by: string; since?: string };


const SOURCE: Record<string, string> = { notes: "Official notes", attendance: "Attendance", eap: "Academic support", recovery: "Work recovery", tags: "Accommodations", added: "Added", carried: "From last time" };
const longDate = (d: string) => d ? new Date(d + "T12:00:00").toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" }) : "";
const shortDate = (d: string) => d ? new Date(d + "T12:00:00").toLocaleDateString(undefined, { month: "short", day: "numeric" }) : "";

export default function Meetings() {
  const q = useQuery<any>({ queryKey: KEY, refetchInterval: 60_000 });
  const [pastId, setPastId] = useState<string | null>(null);
  useEffect(() => { document.title = `Support meetings · ${appName()}`; remember("Support meetings"); }, []);
  if (q.isPending) return <><PageHead kicker="Student support" title="Support meetings" /><Loading /></>;
  if (q.error) return <><PageHead kicker="Student support" title="Support meetings" /><Notice tone="error">{(q.error as Error).message}</Notice></>;
  const d = q.data;
  return (
    <WithPanel panel={pastId ? <Past id={pastId} onClose={() => setPastId(null)} /> : null}>
      <PageHead kicker="Student support" title="Support meetings" />
      <div className="u-stack">
        <Mine asks={d.mine} />
        {d.team ? <>
          {d.meeting ? <Open m={d.meeting} /> : <Next preview={d.preview} today={d.today} />}
          <OpenAsks asks={d.asks} />
          <NotesSetup />
          {d.past.length ? <Sheet title="Earlier meetings" tone="plain">
            <ul className="mt-past">{d.past.map((p: any) => <li key={p.id}><button type="button" className="u-link" onClick={() => setPastId(p.id)}>{longDate(p.date)}</button>
              <span className="u-fine"> {plural(p.students, "student")}, {p.discussed} discussed</span></li>)}</ul>
          </Sheet> : null}
        </> : null}
      </div>
    </WithPanel>
  );
}

/** Asks for the person looking: first, as the thing asked of them. */
function Mine({ asks }: { asks: Ask[] }) {
  const open = asks.filter((a) => a.status === "open");
  const done = asks.filter((a) => a.status !== "open");
  if (!asks.length) return null;
  return (
    <>
      {open.length ? <Sheet tone="ask" title={`Asked of you (${open.length})`} hint="From the student support meeting. Mark each one done when it is; whoever asked hears.">
        <ul className="mt-asks">{open.map((a) => <AskRow key={a.id} a={a} />)}</ul>
      </Sheet> : null}
      {done.length ? <details className="mt-done"><summary>Done ({done.length})</summary>
        <ul className="mt-asks">{done.map((a) => <AskRow key={a.id} a={a} />)}</ul></details> : null}
    </>
  );
}

function AskRow({ a, team, inStudent }: { a: Ask; team?: boolean; inStudent?: boolean }) {
  const qc = useQueryClient();
  const [note, setNote] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const finish = async (done: boolean) => {
    setBusy(true);
    try { await api(`/api/meetings/asks/${a.id}`, { done, note: note || "" }); toast(done ? "Marked done." : "Opened again."); setNote(null); qc.invalidateQueries({ queryKey: KEY }); }
    catch (e) { toast((e as Error).message, { kind: "error" }); }
    finally { setBusy(false); }
  };
  return (
    <li className={a.status === "open" ? "mt-ask" : "mt-ask done"} id={`ask-${a.id}`}>
      <div className="mt-ask-main">
        {inStudent ? null : <Who name={a.student}><Link to={`/students/${a.sid}`}>{a.student}</Link></Who>}
        <p className="mt-ask-text">{inStudent ? <span className="mt-ask-k">Asked: </span> : null}{a.text}</p>
        <p className="u-fine">{team ? `Asked of ${a.to}` : `Asked by ${a.by}`}{a.meeting_date ? `, ${shortDate(a.meeting_date)}` : ""}{a.due ? `. By ${shortDate(a.due)}` : ""}{a.status !== "open" && a.done_note ? `. ${a.done_note}` : ""}</p>
      </div>
      {a.status === "open" && (a.mine || team) ? (note === null
        ? <Button size="small" onClick={() => setNote("")}>Done</Button>
        : <div className="mt-ask-done"><TextInput aria-label="What you did (optional)" placeholder="What you did (optional)" value={note} onChange={setNote} maxLength={1000} />
          <Button size="small" busy={busy} onClick={() => finish(true)}>Mark done</Button><Button size="small" variant="quiet" onClick={() => setNote(null)}>Cancel</Button></div>)
        : a.status !== "open" && a.mine ? <Button size="small" variant="quiet" busy={busy} onClick={() => finish(false)}>Not done yet</Button> : null}
    </li>
  );
}

function Reasons({ reasons }: { reasons: Reason[] }) {
  return <ul className="mt-reasons">{reasons.map((r, i) => <li key={i}><Tag tone={r.source === "attendance" || r.source === "tags" ? "amber" : r.source === "added" || r.source === "carried" ? "ink" : undefined}>{SOURCE[r.source] || r.source}</Tag> {r.ref ? <a href={r.ref}>{r.text}</a> : r.text}</li>)}</ul>;
}

function AddStudent({ meeting }: { meeting: boolean }) {
  const qc = useQueryClient();
  const [who, setWho] = useState<any>(null);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const add = async () => {
    setBusy(true);
    try {
      const out = await api<any>("/api/meetings/add", { sid: who.id, name: who.name, note });
      toast(out.added === "meeting" ? `${who.name} added to the agenda.` : `${who.name} will be on the next agenda.`);
      setWho(null); setNote(""); qc.invalidateQueries({ queryKey: KEY });
    } catch (e) { toast((e as Error).message, { kind: "error" }); }
    finally { setBusy(false); }
  };
  return (
    <div className="mt-add">
      <PersonSearch endpoint="/api/meetings/students" value={who} onChange={setWho} none="No current student by that name." label={meeting ? "Add a student" : "Add a student to the next agenda"} />
      <TextInput aria-label="Why (optional)" placeholder="Why (optional)" value={note} onChange={setNote} maxLength={500} />
      <Button disabled={!who} busy={busy} onClick={add}>Add</Button>
    </div>
  );
}

function Next({ preview, today }: { preview: Item[]; today: string }) {
  const qc = useQueryClient();
  const [day, setDay] = useState(today);
  const [busy, setBusy] = useState(false);
  const start = async () => {
    setBusy(true);
    try { await api("/api/meetings/start", { date: day }); qc.invalidateQueries({ queryKey: KEY }); toast("Meeting started."); }
    catch (e) { toast((e as Error).message, { kind: "error" }); }
    finally { setBusy(false); }
  };
  return (
    <Sheet title="The next agenda" hint="Gathered from what Insights keeps: attendance lines reached this week, academic support check-ins due and new plans, new work recovery plans, accommodations added since the last meeting, students added by hand, and anyone not reached last time. Start the meeting to write down decisions and ask people to do things.">
      {preview.length ? <ol className="mt-preview">{preview.map((it) => <li key={it.sid}><Who name={it.name}><Link to={`/students/${it.sid}`}>{it.name}</Link></Who><Reasons reasons={it.reasons} /></li>)}</ol>
        : <Empty title="No one yet">Nothing has come up since the last meeting. Add a student if you'd like to talk about them.</Empty>}
      <AddStudent meeting={false} />
      <div className="mt-start"><label className="u-label" htmlFor="mtDay">Meeting date</label>
        <input id="mtDay" className="u-input mt-date" type="date" value={day} onChange={(e) => setDay(e.target.value)} />
        <Button variant="primary" busy={busy} onClick={start}>Start the meeting</Button></div>
    </Sheet>
  );
}

/** Official notes from Blackbaud since the last meeting, for every student on the agenda (read, never kept). */
function useAgendaNotes(since: string) {
  return useQuery<{ notes: Record<string, Note[]>; on: boolean }>({ queryKey: [`/api/notes/agenda${since ? `?since=${since}` : ""}`], retry: false, staleTime: 5 * 60_000 });
}

function Open({ m }: { m: Meeting }) {
  const qc = useQueryClient();
  const notesQ = useAgendaNotes(m.since || "");
  const confirm = useConfirm();
  const [busy, setBusy] = useState("");
  const left = m.items.filter((it) => !it.discussed).length;
  const act = async (path: string, said: string) => {
    setBusy(path);
    try { await api(`/api/meetings/${m.id}/${path}`, {}); toast(said); qc.invalidateQueries({ queryKey: KEY }); }
    catch (e) { toast((e as Error).message, { kind: "error" }); }
    finally { setBusy(""); }
  };
  return (
    <>
      <Sheet title={`Meeting, ${longDate(m.date)}`} hint="Decisions save as you type. Tick each student once you've talked about them; anyone not ticked comes back on the next agenda."
        foot={<div className="mt-foot">
          <span className="u-fine">{m.items.length - left} of {plural(m.items.length, "student")} discussed</span>
          <Button variant="quiet" busy={busy === "gather"} onClick={() => act("gather", "Agenda brought up to date.")}>Gather again</Button>
          <Button variant="primary" busy={busy === "close"} onClick={async () => {
            if (await confirm({ title: "Close the meeting?", body: left ? `${plural(left, "student")} not discussed will be on the next agenda.` : "Everyone was discussed.", yes: "Close the meeting" }))
              act("close", playful("Meeting closed and kept.", "Meeting closed and kept. Same time next week?"));
          }}>Close the meeting</Button></div>}>
        <AddStudent meeting />
      </Sheet>
      {notesQ.error ? <Notice tone="warn">{(notesQ.error as Error).message}</Notice> : null}
      {m.items.map((it) => <Student key={it.sid} m={m} it={it} notes={notesQ.data?.on ? notesQ.data.notes[String(it.sid)] || [] : null} />)}
    </>
  );
}

function Student({ m, it, notes }: { m: Meeting; it: Item; notes: Note[] | null }) {
  const qc = useQueryClient();
  const [decision, setDecision] = useState(it.decision);
  const [asking, setAsking] = useState(false);
  useEffect(() => setDecision(it.decision), [it.decision]);
  const save = async (body: any, said?: string) => {
    try { await api(`/api/meetings/${m.id}/item`, { sid: it.sid, ...body }); if (said) toast(said); qc.invalidateQueries({ queryKey: KEY }); }
    catch (e) { toast((e as Error).message, { kind: "error" }); }
  };
  return (
    <section className={it.discussed ? "u-sheet mt-student discussed" : "u-sheet mt-student"} aria-label={it.name}>
      <div className="mt-student-head">
        <Who name={it.name}><Link to={`/students/${it.sid}`} className="mt-name">{it.name}</Link></Who>
        <Check checked={it.discussed} onChange={(v) => save({ discussed: v })}>Discussed</Check>
      </div>
      <Reasons reasons={it.reasons} />
      {notes && notes.length ? <div className="mt-notes-wrap"><span className="u-label">Official notes {m.since ? `since ${shortDate(m.since)}` : "lately"} ({notes.length})</span><NoteList notes={notes} /></div> : null}
      <label className="u-label" htmlFor={`dec-${it.sid}`}>What we decided</label>
      <TextArea id={`dec-${it.sid}`} rows={2} value={decision} onChange={setDecision} keep={`mt-${m.id}-${it.sid}`}
        onBlur={async () => { if (decision !== it.decision) { await save({ decision }, "Saved."); forgetKept(`mt-${m.id}-${it.sid}`); } }} />
      {it.asks.length ? <ul className="mt-asks mt-asks-in">{it.asks.map((a) => <AskRow key={a.id} a={a} team inStudent />)}</ul> : null}
      {asking ? <AskForm m={m} it={it} onDone={() => setAsking(false)} />
        : <p className="mt-actions"><Button size="small" onClick={() => setAsking(true)}>Ask someone to do something</Button>
          <Button size="small" variant="quiet" onClick={() => save({ remove: true }, `${it.name} taken off the agenda.`)}>Take off the agenda</Button></p>}
    </section>
  );
}

function AskForm({ m, it, onDone }: { m: Meeting; it: Item; onDone: () => void }) {
  const qc = useQueryClient();
  const [to, setTo] = useState<any>(null);
  const [text, setText] = useState("");
  const [due, setDue] = useState("");
  const [busy, setBusy] = useState(false);
  const send = async () => {
    setBusy(true);
    try { await api(`/api/meetings/${m.id}/ask`, { sid: it.sid, to, text, due }); toast(`Asked ${to.name}. It's on their Home.`); qc.invalidateQueries({ queryKey: KEY }); onDone(); }
    catch (e) { toast((e as Error).message, { kind: "error" }); }
    finally { setBusy(false); }
  };
  return (
    <div className="mt-askform">
      {it.people.length ? <div className="mt-people" role="group" aria-label="Who to ask">{it.people.map((p) =>
        <button key={p.id} type="button" className={to?.id === p.id ? "u-chip is-on" : "u-chip"} aria-pressed={to?.id === p.id} onClick={() => setTo({ id: p.id, name: p.name })}>
          {p.name}<span className="u-fine"> {p.role}</span></button>)}</div> : null}
      <PersonSearch endpoint="/api/meetings/people" listKey="people" label={it.people.length ? "Or someone else" : "Who to ask"} placeholder="Type a colleague's name"
        value={to && !it.people.some((p) => p.id === to.id) ? to : null} onChange={(p) => setTo(p ? { id: p.id, name: p.name } : null)} />
      <label className="u-label" htmlFor={`ask-${it.sid}`}>What you're asking</label>
      <TextArea id={`ask-${it.sid}`} rows={2} value={text} onChange={setText} maxLength={1000} />
      <div className="mt-askform-row"><label className="u-label" htmlFor={`due-${it.sid}`}>By (optional)</label>
        <input id={`due-${it.sid}`} className="u-input mt-date" type="date" value={due} onChange={(e) => setDue(e.target.value)} />
        <Button variant="primary" disabled={!to || !text.trim()} busy={busy} onClick={send}>Ask</Button>
        <Button variant="quiet" onClick={onDone}>Cancel</Button></div>
    </div>
  );
}

function OpenAsks({ asks }: { asks: Ask[] }) {
  if (!asks.length) return null;
  return (
    <Sheet title={`Asks still open (${asks.length})`} tone="plain">
      <ul className="mt-asks">{asks.map((a) => <AskRow key={a.id} a={a} team />)}</ul>
    </Sheet>
  );
}

function Past({ id, onClose }: { id: string; onClose: () => void }) {
  const q = useQuery<Meeting>({ queryKey: [`/api/meetings/${id}`] });
  const m = q.data;
  return (
    <SidePanel kicker="Support meeting" title={m ? longDate(m.date) : "Loading…"} onClose={onClose}>
      {q.isPending ? <Loading /> : q.error ? <Notice tone="error">{(q.error as Error).message}</Notice> : <div className="u-stack">
        {m!.items.map((it) => <section key={it.sid} className="mt-past-item">
          <Who name={it.name}><strong>{it.name}</strong>{it.discussed ? null : <> <Tag tone="ink">Not reached</Tag></>}</Who>
          <Reasons reasons={it.reasons} />
          {it.decision ? <p className="mt-decision">{it.decision}</p> : null}
          {it.asks.map((a) => <p key={a.id} className="u-small">{a.status === "open" ? "Open" : "Done"}: {a.to}, {a.text}</p>)}
        </section>)}
        {m!.closed_by ? <p className="u-fine">Closed by {m!.closed_by}.</p> : null}
      </div>}
    </SidePanel>
  );
}

const GROUP_ORDER = ["academic", "behavioral", "learning", "kudos", "medical", "ignore"];

/** The team chooses Blackbaud's official notes list and sorts its note types. */
function NotesSetup() {
  const qc = useQueryClient();
  const q = useQuery<any>({ queryKey: ["/api/notes/setup"], retry: false });
  const [open, setOpen] = useState(false);
  const [lists, setLists] = useState<any[] | null>(null);
  const [pick, setPick] = useState<string>("");
  const [cols, setCols] = useState<any>(null);
  const [groups, setGroups] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState("");
  if (q.isPending || q.error) return null;
  const d = q.data;
  const cfg = d.config;
  const load = async (id: string) => {
    setPick(id); setCols(null);
    if (!id) return;
    setBusy("cols");
    try { const o = await api<any>(`/api/notes/setup/columns/${id}`); setCols(o); setGroups(Object.fromEntries(o.types.map((t: any) => [t.value, t.group]))); }
    catch (e) { toast((e as Error).message, { kind: "error" }); }
    finally { setBusy(""); }
  };
  const start = async () => {
    setOpen(true);
    if (!lists) {
      try { const o = await api<any>("/api/notes/setup?lists=1"); setLists(o.lists); } catch (e) { toast((e as Error).message, { kind: "error" }); }
    }
    if (cfg.list_id) load(String(cfg.list_id));
  };
  const save = async () => {
    setBusy("save");
    try {
      const name = (lists || []).find((l: any) => String(l.id) === pick)?.name || cfg.name;
      await api("/api/notes/setup", { list_id: Number(pick), name, columns: cols.found, groups });
      toast("Saved. Official notes now show beside each student."); setOpen(false);
      qc.invalidateQueries({ queryKey: ["/api/notes/setup"] }); qc.invalidateQueries({ queryKey: KEY });
    } catch (e) { toast((e as Error).message, { kind: "error" }); }
    finally { setBusy(""); }
  };
  if (!d.ready) return null;
  return (
    <Sheet tone="plain" title="Official notes from Blackbaud" hint="Read from a Blackbaud advanced list each time, never kept: beside each student on the agenda and on students' profiles. A student joins the agenda when two or more teachers raise concerns within two weeks. Medical notes are always left out. Notes are still written, and kudos sent, in Blackbaud.">
      {!open ? <p>{cfg.list_id ? <>Reading <strong>{cfg.name || `list ${cfg.list_id}`}</strong>. </> : "Not set up yet. "}
        <Button size="small" onClick={start}>{cfg.list_id ? "Change" : "Choose the list"}</Button></p> : <div className="mt-notes-setup">
        {lists === null ? <Loading label="Reading Blackbaud's lists…" /> : <>
          <label className="u-label" htmlFor="ntList">The advanced list with official notes</label>
          <select id="ntList" className="u-select" value={pick} onChange={(e) => load(e.target.value)}>
            <option value="">Choose a list</option>{lists.map((l: any) => <option key={l.id} value={String(l.id)}>{l.name}{l.category ? ` (${l.category})` : ""}</option>)}</select>
        </>}
        {busy === "cols" ? <Loading label="Reading the list…" /> : null}
        {cols ? <>
          <p className="u-small">{cols.rows} notes. Found: {Object.entries(cols.found).map(([k, v]) => `${k} = ${v}`).join(", ") || "nothing"}.</p>
          {!(cols.found.email || cols.found.name || cols.found.last) ? <Notice tone="warn">The list needs a column with the student's email (or name).</Notice> : null}
          {cols.types.length ? <table className="u-table mt-types"><thead><tr><th scope="col">Note type in Blackbaud</th><th scope="col">In Insights</th></tr></thead>
            <tbody>{cols.types.map((t: any) => <tr key={t.value}><th scope="row">{t.value || "(none)"}</th><td>
              {t.locked ? <span className="u-small">{d.groups.medical}<span className="u-fine"> (always: its name reads as health information)</span></span>
                : <select className="u-select" aria-label={`What ${t.value} notes are`} value={groups[t.value] || "ignore"} onChange={(e) => setGroups({ ...groups, [t.value]: e.target.value })}>
                  {GROUP_ORDER.map((g) => <option key={g} value={g}>{d.groups[g]}</option>)}</select>}</td></tr>)}</tbody></table>
            : <Notice tone="warn">No note type column was found, so every note is left out. Add the note type to the list in Blackbaud.</Notice>}
          <p className="mt-actions"><Button variant="primary" busy={busy === "save"} disabled={!(cols.found.email || cols.found.name || cols.found.last)} onClick={save}>Save</Button>
            <Button variant="quiet" onClick={() => setOpen(false)}>Cancel</Button></p>
        </> : null}
      </div>}
    </Sheet>
  );
}
