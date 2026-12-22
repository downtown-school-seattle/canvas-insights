// Students: find a student, and see them at a glance across Insights. The
// profile opens beside the list (Open full page for more room), as the
// classic page's (students.js), with the term at a glance.

import { api, queryClient } from "../../lib/api";
import { Mark, Who } from "../../ui/mark";
import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router";
import { useStored } from "../../lib/state";
import { remember } from "../../shell/Find";
import { AppLink } from "../../shell/Shell";
import { Button, Check, Loading, Notice, PageHead, Select, Sheet, Tag, TextInput, plural } from "../../ui/basics";
import { toast } from "../../ui/toast";
import { SidePanel, WithPanel, usePanel } from "../../ui/panel";
import { DataTable, Hl } from "../../ui/table";
import { TermStrip, useNotes } from "./TermStrip";
import { NoteList } from "../../ui/notes";
import "./students.css";
import { appName } from "../../lib/boot";

type ListData = { all: boolean; advising: boolean; students: { id: number; name: string; email?: string; class_of?: number; mine?: boolean }[] };

const day = (iso: string) => {
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, d)).toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric", timeZone: "UTC" });
};

export default function Students() {
  const { id } = useParams();
  useEffect(() => { document.title = `Students · ${appName()}`; remember("Students"); }, []);
  return id ? <Full id={id} /> : <List />;
}

function List() {
  const q = useQuery<ListData>({ queryKey: ["/api/students"], staleTime: 60_000 });
  const [year, setYear] = useStored("st-year", "");
  const [mineOnly, setMine] = useStored<boolean | null>("st-mine", null);
  const [panel, open, close] = usePanel();
  const nav = useNavigate();
  const loc = useLocation();
  // Links from before (/students#123) open that student.
  useEffect(() => { const h = loc.hash.slice(1); if (/^\d+$/.test(h)) nav(`/students?panel=student:${h}`, { replace: true }); }, [loc.hash, nav]);
  if (q.isPending) return <><PageHead title="Students" /><Loading /></>;
  if (q.error) return <><PageHead title="Students" /><Notice tone="error">{(q.error as Error).message}</Notice></>;
  const list = q.data!;
  const mine = mineOnly === null ? list.advising && !list.all ? false : list.advising : mineOnly;
  const years = [...new Set(list.students.map((s) => s.class_of).filter(Boolean))].sort() as number[];
  const rows = list.students.filter((s) => (!year || String(s.class_of) === year) && (!mine || s.mine));
  const sid = panel?.startsWith("student:") ? panel.slice(8) : null;
  const at = sid ? rows.findIndex((s) => String(s.id) === sid) : -1;
  return (
    <WithPanel panel={sid ? <ProfilePanel key={sid} id={sid} onClose={close} onFull={() => nav(`/students/${sid}`)}
      onPrev={at > 0 ? () => open(`student:${rows[at - 1].id}`) : undefined} onNext={at >= 0 && at < rows.length - 1 ? () => open(`student:${rows[at + 1].id}`) : undefined} /> : null}>
      <PageHead kicker={list.all ? "Every current student" : "Students you work with in Insights"} title="Students" />
      <Sheet flush>
        <DataTable id="st-list" rows={rows} rowKey={(s) => String(s.id)} selected={sid} onOpen={(s) => open(`student:${s.id}`)} prefetch={(r: any) => queryClient.prefetchQuery({ queryKey: [`/api/students/${encodeURIComponent(String(r.id))}`], staleTime: 60_000 })} noun={["student", "students"]}
          findText={(s) => `${s.name} ${s.email || ""}`} findLabel="Find a student" limit={300}
          empty={list.students.length ? "Nobody matches." : "No students yet. Students you work with through Insights show up here."}
          tools={<>
            {years.length > 1 ? <Select auto value={year} onChange={setYear} aria-label="Class of" options={[["", "All classes"], ...years.map((y) => [String(y), `Class of ${y}`] as [string, string])]} /> : null}
            {list.advising ? <Check checked={mine} onChange={setMine}>My advisees</Check> : null}
          </>}
          columns={[
            { key: "name", label: "Student", rowHeader: true, sort: (s) => s.name, render: (s) => <Who name={s.name || ""} tone={undefined}><Hl>{s.name || `Student ${s.id}`}</Hl>{s.mine ? <> <Tag tone="ink">Advisee</Tag></> : null}</Who> },
            { key: "year", label: "Class of", num: true, sort: (s) => s.class_of || 0, render: (s) => s.class_of || "" },
            { key: "email", label: "Email", render: (s) => <span className="u-small u-muted"><Hl>{s.email || ""}</Hl></span> },
          ]} />
      </Sheet>
      <p className="u-fine">Everything here comes from what Insights keeps, so it opens at once; each part shows only what you'd see in that part of Insights. Term at a glance reads grades and missing work from Canvas as you, each time, and keeps none of it.</p>
    </WithPanel>
  );
}

function useProfile(id: string) {
  return useQuery<any>({ queryKey: [`/api/students/${encodeURIComponent(id)}`], staleTime: 30_000 });
}

function ProfilePanel({ id, onClose, onFull, onPrev, onNext }: { id: string; onClose: () => void; onFull: () => void; onPrev?: () => void; onNext?: () => void }) {
  const q = useProfile(id);
  const s = q.data?.student;
  return (
    <SidePanel wide lead={s ? <Mark name={s.name || ""} size="lg" /> : null} kicker={s ? kicker(q.data) : "Student"} title={s ? s.name || `Student ${s.id}` : "Loading…"} onClose={onClose} onPrev={onPrev} onNext={onNext}
      foot={<button type="button" className="u-btn quiet" onClick={onFull}>Open the full profile</button>}>
      {q.isPending ? <Loading /> : q.error ? <Notice tone="error">{(q.error as Error).message}</Notice> : <Profile id={id} d={q.data} />}
    </SidePanel>
  );
}

function Full({ id }: { id: string }) {
  const q = useProfile(id);
  const s = q.data?.student;
  return (
    <>
      <p><Link className="u-btn quiet" to="/students">← Students</Link></p>
      <PageHead kicker={s ? kicker(q.data) : ""} title={s ? s.name || `Student ${s.id}` : "Student"} />
      {q.isPending ? <Loading /> : q.error ? <Notice tone="error">{(q.error as Error).message}</Notice> : <Profile id={id} d={q.data} />}
    </>
  );
}

/** For the student support team: put this student on the support meeting's agenda, with a reason. */
function ToMeeting({ sid, name }: { sid: number; name: string }) {
  const [note, setNote] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  if (note === null) return <button type="button" className="u-btn" onClick={() => setNote("")}>Add to the support meeting</button>;
  const add = async () => {
    setBusy(true);
    try { const o = await api<any>("/api/meetings/add", { sid, name, note }); toast(o.added === "meeting" ? "Added to the open meeting's agenda." : "Added to the next support meeting."); setNote(null); }
    catch (e) { toast((e as Error).message, { kind: "error" }); }
    finally { setBusy(false); }
  };
  return <span className="pr-meeting"><TextInput aria-label={`Why add ${name} (optional)`} placeholder="Why (optional)" value={note} onChange={setNote} maxLength={500} autoFocus
    onKeyDown={(e) => { if (e.key === "Enter") add(); if (e.key === "Escape") setNote(null); }} />
    <Button busy={busy} onClick={add}>Add</Button><Button variant="quiet" onClick={() => setNote(null)}>Cancel</Button></span>;
}

/** The student's official notes from Blackbaud that this person may see, newest first. */
function OfficialNotes({ sid }: { sid: string }) {
  const q = useNotes(sid);
  const notes = q.data?.notes || [];
  if (!notes.length) return null;
  return (
    <Sheet title={`Official notes (${notes.length})`} hint="From Blackbaud, read just now and not kept. Write notes and send kudos in Blackbaud.">
      <NoteList notes={notes.slice(0, 12)} />
      {notes.length > 12 ? <p className="u-fine">The latest 12 of {notes.length}; the rest are in Blackbaud.</p> : null}
    </Sheet>
  );
}

const hm = (t: string) => { const [h, m] = t.split(":").map(Number); return new Date(2000, 0, 1, h, m).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" }); };

/** Where the student is right now, from today's class times in Blackbaud. */
function Now({ n }: { n: any }) {
  const where = (x: any) => [x.block ? (/^block/i.test(x.block) ? x.block : `Block ${x.block}`) : "", x.room ? `Room ${x.room}` : ""].filter(Boolean).join(", ");
  let text: React.ReactNode;
  if (n.state === "in") text = <><strong>In {n.course}</strong> until {hm(n.until)}{where(n) ? <span className="u-muted">. {where(n)}{n.teachers?.length ? `, with ${n.teachers.join(" and ")}` : ""}</span> : null}</>;
  else if (n.state === "free") text = <>{n.first ? "Classes haven't started." : <strong>Between classes.</strong>} {n.first ? "First" : "Next"}: {n.course} at {hm(n.until)}{where(n) ? <span className="u-muted">, {where(n)}</span> : null}</>;
  else if (n.state === "done") text = <>Done with classes for today.</>;
  else text = <>No classes today.</>;
  return <p className="pr-now"><span className="pr-now-k">Now</span> {text}</p>;
}

function kicker(d: any) {
  const s = d.student;
  return [s.class_of ? `Class of ${s.class_of}` : "", s.advisor ? `${s.advisors > 1 ? "Advisors" : "Advisor"}: ${s.advisor}` : "", d.you === "advisor" ? "Your advisee" : ""].filter(Boolean).join(". ");
}

function Profile({ id, d }: { id: string; d: any }) {
  const fresh = d.sections.reduce((n: number, sec: any) => n + sec.rows.filter((r: any) => r.new).length, 0);
  return (
    <div className="u-stack">
      {d.classes.length ? <div className="pr-classes"><span className="u-fine">Now taking</span>{d.classes.map((c: any) => <span key={c.name} className="u-chip">{c.name}</span>)}</div> : null}
      {d.now ? <Now n={d.now} /> : null}
      {d.last_seen && fresh ? <p className="u-small"><Tag tone="mark">New</Tag> {plural(fresh, "thing")} since you last looked, {day(d.last_seen)}.</p> : null}
      {d.links.length || d.meeting ? <p className="pr-links">{d.links.map((l: any) => <AppLink key={l.href} className="u-btn" href={l.href}>{l.text}</AppLink>)}
        {d.meeting ? <ToMeeting sid={d.student.id} name={d.student.name} /> : null}</p> : null}
      <TermStrip sid={id} />
      <OfficialNotes sid={id} />
      <div className="pr-grid">
        {d.sections.map((sec: any) => (
          <section key={sec.key} className={`u-sheet pr-sec pr-${sec.key}`} style={{ margin: 0 }}>
            <h2 className="u-sheet-h">{sec.href ? <AppLink href={sec.href}>{sec.title}</AppLink> : sec.title}</h2>
            {sec.note ? <p className="u-sheet-hint u-small">{sec.note}</p> : null}
            <div className="u-sheet-body">
              {sec.rows.length ? (
                <ul className="pr-rows" style={{ listStyle: "none", margin: 0, padding: 0 }}>
                  {sec.rows.map((r: any, i: number) => (
                    <li key={i} className="pr-row">
                      <div className="u-stack" style={{ gap: 2 }}>
                        <span>{r.href ? <AppLink href={r.href} className="pr-text">{r.text}</AppLink> : <span className="pr-text">{r.text}</span>}{r.new ? <> <Tag tone="mark">New</Tag></> : null}</span>
                        {r.detail ? <span className="u-fine">{r.detail}</span> : null}
                        {r.answers?.length ? <details className="pr-answers"><summary>Read the answers</summary>
                          <dl className="answers">{r.answers.flatMap((a: any, k: number) => [<dt key={"t" + k}>{a.label}</dt>, <dd key={"d" + k}>{a.value ? <p className="answer-text">{a.value}</p> : <p className="u-muted">No answer</p>}</dd>])}</dl></details> : null}
                      </div>
                      <div className="pr-side">
                        {r.state ? <span className={"state" + (r.hot ? " st-waiting" : "")}>{r.state.charAt(0).toUpperCase() + r.state.slice(1)}</span> : null}
                        {r.when ? <span className="u-fine">{day(r.when)}</span> : null}
                      </div>
                    </li>
                  ))}
                </ul>
              ) : <p className="u-muted u-small">{sec.empty}</p>}
            </div>
          </section>
        ))}
      </div>
      {!d.sections.length ? <p className="u-muted">Nothing in Insights about this student yet.</p> : null}
    </div>
  );
}
