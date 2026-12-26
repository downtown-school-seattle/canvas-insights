// Add to Docket: turns something in Insights into a task in Docket (team
// tasks for staff), and shows when it already is one. `of` names the thing
// ("runbook:abc"); the server (docket/links.py) looks it up and decides what
// to suggest and who may. Shows nothing for people without Docket.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import { api, queryClient } from "../lib/api";
import { boot } from "../lib/boot";
import { shortDate } from "../lib/time";
import { Button, Labelled, Loading, Notice, Select, Tag, TextArea, TextInput } from "./basics";
import { Dialog } from "./overlay";
import { toast } from "./toast";
import "./docket.css";

export type DocketTask = { key: string; title: string; status: "todo" | "doing" | "waiting" | "done"; status_label: string; due: string; href: string; project: string };
type Place = { key: string; name: string; open: boolean };
type Start = { title: string; due: string; note: string; from: string; private: boolean; places: Place[]; likely: string[]; me: string };

const OWN = "TASK";

/** Whether this person can use Docket (from Canvas's menu, Insights' menu, Find or Home). */
export const hasDocket = () => !!boot().nav.docket;

const madeKey = (kind: string) => `/api/docket/from/${kind}`;

/** The Docket tasks made from one kind of thing, by the thing's id. */
export function useDocketTasks(kind: string): Record<string, DocketTask[]> {
  const q = useQuery<{ made: Record<string, DocketTask[]> }>({ queryKey: [madeKey(kind)], enabled: hasDocket() });
  return q.data?.made || {};
}

/** "In Docket: SYS-14, In progress" for each task made from this. */
export function DocketTasks({ tasks }: { tasks: DocketTask[] | undefined }) {
  if (!tasks?.length) return null;
  return <span className="dk-made">{tasks.map((t) => (
    <a key={t.key} href={t.href} title={t.title}><span className="dk-made-in">In Docket:</span> {t.key} <Tag tone={t.status === "done" ? "green" : undefined}>{t.status_label}</Tag></a>
  ))}</span>;
}

export function AddToDocket({ of, id, size, variant }: { of: string; /** What the server files it under, when it isn't what follows the colon. */ id?: string; size?: "small"; variant?: "quiet" }) {
  const [open, setOpen] = useState(false);
  const [kind, rest] = [of.slice(0, of.indexOf(":")), of.slice(of.indexOf(":") + 1)];
  const already = useDocketTasks(kind)[id ?? rest];
  if (!hasDocket()) return null;
  return <>
    <Button size={size} variant={variant} onClick={() => setOpen(true)}>Add to Docket</Button>
    {open ? <Form of={of} already={already} onClose={() => setOpen(false)} /> : null}
  </>;
}

/** Find's "New Docket task": the same form, from nothing in particular. */
export function NewDocketTask({ title, onClose }: { title: string; onClose: () => void }) {
  return <Form of="new" title={title} onClose={onClose} />;
}

function Form({ of, title, already, onClose }: { of: string; title?: string; already?: DocketTask[]; onClose: () => void }) {
  const qc = useQueryClient();
  const q = useQuery<Start>({ queryKey: [`/api/docket/item?ref=${encodeURIComponent(of)}`], staleTime: 0, gcTime: 0 });
  const [v, setV] = useState({ title: "", due: "", note: "", steps: "", project: OWN, who: "" });
  const [ready, setReady] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const s = q.data;
  useEffect(() => {
    if (!s || ready) return;
    setV((x) => ({ ...x, title: title || s.title, due: s.due, note: s.note, who: s.likely[0] || s.me }));
    setReady(true);
  }, [s, ready, title]);
  const people = useQuery<{ people: { email: string; name: string }[] }>({ queryKey: [`/api/docket/people?project=${v.project}`], enabled: ready });
  const list = people.data?.people;
  // Someone who can't be given tasks in this project (or has never opened Docket) isn't offered.
  useEffect(() => {
    if (list && v.who && !list.some((p) => p.email === v.who)) setV((x) => ({ ...x, who: list.some((p) => p.email === s?.me) ? s!.me : "" }));
  }, [list, v.who, s]);
  const set = (patch: Partial<typeof v>) => setV({ ...v, ...patch });
  const place = s?.places.find((p) => p.key === v.project);

  const add = async () => {
    setBusy(true); setError("");
    try {
      const out = await api<{ task: DocketTask }>("/api/docket/add", { ref: of, title: v.title, due: v.due, note: v.note, steps: v.steps, project: v.project, for: v.who });
      await qc.invalidateQueries({ predicate: (x) => String(x.queryKey[0]).startsWith("/api/docket/") });
      toast(`Added to Docket as ${out.task.key}.`);
      onClose();
    } catch (e) { setError((e as Error).message); setBusy(false); }
  };

  return (
    <Dialog open onOpenChange={(o) => { if (!o) onClose(); }} title={of === "new" ? "New Docket task" : "Add to Docket"}
      description={!s ? undefined : s.from ? `A task from ${s.from}. It links back here.` : "Leave students' names out: projects can be open to all faculty and staff."}
      foot={<><Button variant="quiet" onClick={onClose}>Cancel</Button><Button variant="primary" disabled={!ready || !v.title.trim()} busy={busy && "Adding…"} onClick={add}>Add the task</Button></>}>
      {q.error ? <Notice tone="error">{(q.error as Error).message}</Notice> : !ready || !s ? <Loading /> : (
        <div className="u-stack dk-form">
          {already?.length ? <Notice tone="warn">This is already in Docket: {already.map((t, i) => <span key={t.key}>{i ? ", " : ""}<a href={t.href}>{t.key}</a> ({t.status_label.toLowerCase()})</span>)}. Adding it again makes another task.</Notice> : null}
          <Labelled label="Task">{(i) => <TextInput id={i} value={v.title} maxLength={200} onChange={(title) => set({ title })} />}</Labelled>
          <Labelled label="Where it goes" hint={v.project === OWN ? "Private: only you and the person it's for can see it." : place?.open ? "All faculty and staff can see tasks in this project." : "Only the people on this project can see it."}>
            {(i) => <Select id={i} value={v.project} onChange={(project) => set({ project })} options={s.places.map((p) => [p.key, p.key === OWN ? "A task on its own" : p.name] as [string, string])} />}</Labelled>
          <div className="u-form-grid">
            <Labelled label="Who it's for">{(i) => <Select id={i} value={v.who} onChange={(who) => set({ who })} disabled={!list}
              options={[["", "Nobody yet"], ...(list || []).map((p) => [p.email, p.email === s.me ? `${p.name} (you)` : p.name] as [string, string])]} />}</Labelled>
            <Labelled label="Due">{(i) => <TextInput id={i} type="date" value={v.due} onChange={(due) => set({ due })} />}</Labelled>
          </div>
          <Labelled label="Steps (optional)" hint="One on each line. Each becomes a subtask.">{(i) => <TextArea id={i} rows={2} value={v.steps} onChange={(steps) => set({ steps })} />}</Labelled>
          <Labelled label="Note (optional)" hint={s.private ? "Leave names out if this isn't common knowledge yet." : undefined}>{(i) => <TextArea id={i} rows={2} maxLength={2000} value={v.note} onChange={(note) => set({ note })} />}</Labelled>
          {error ? <Notice tone="error">{error}</Notice> : null}
        </div>
      )}
    </Dialog>
  );
}

/** Home: this person's Docket tasks that are overdue or due in the next week. */
export function DocketWeek() {
  const q = useQuery<{ tasks: DocketTask[]; soon: number; open: number; today: string }>({ queryKey: ["/api/docket/week"], enabled: hasDocket() });
  const d = q.data;
  if (!d) return null;   // no Docket, or it couldn't be read: Home carries on without it
  return (
    <section aria-labelledby="hmDocket" className="dk-week">
      <div className="dk-week-h"><h2 id="hmDocket" className="u-section-h">Your Docket tasks</h2><a href="/docket/my-tasks">All {d.open ? `${d.open} open` : "tasks"}</a></div>
      {d.tasks.length ? <ul>{d.tasks.map((t) => (
        <li key={t.key}><a href={t.href}><strong>{t.title}</strong><span className="dk-week-p">{t.project || "On its own"}</span>
          <span className={"dk-week-d" + (t.due < d.today ? " late" : "")}>{t.due < d.today ? "Overdue: " : t.due === d.today ? "Today" : ""}{t.due === d.today ? "" : shortDate(t.due + "T12:00:00")}</span></a></li>
      ))}</ul> : <p className="u-muted u-small">Nothing due in the next week.</p>}
      {d.soon > d.tasks.length ? <p className="u-fine">And {d.soon - d.tasks.length} more due this week.</p> : null}
    </section>
  );
}

export type DocketNotice = { id: string; subject: string; body: string; link: string; at: string; read: boolean };
const COUNT = ["/api/docket/bell?count=1"];

/** Docket's notices for the bell. Read in Docket's own Inbox or here, they're read in both. */
export function useDocketBell(open: boolean) {
  const count = useQuery<{ unread: number }>({ queryKey: COUNT, enabled: hasDocket(), refetchInterval: 180_000, staleTime: 60_000, retry: false });
  const list = useQuery<{ items: DocketNotice[]; unread: number }>({ queryKey: ["/api/docket/bell"], enabled: hasDocket() && open, staleTime: 0, retry: false });
  const items = list.data?.items;
  useEffect(() => {
    const ids = open ? (items || []).filter((n) => !n.read).map((n) => n.id) : [];
    if (ids.length) api("/api/docket/bell", { ids }).then(() => queryClient.invalidateQueries({ queryKey: COUNT })).catch(() => {});
  }, [open, items]);
  return { unread: count.data?.unread || 0, items: items || [], loading: hasDocket() && open && list.isPending, failed: !!list.error };
}

export type DocketFound = { tasks: DocketTask[]; projects: { key: string; name: string; href: string }[] };

/** Docket's tasks and projects matching what's typed in Find, once typing pauses. */
export function useDocketFind(q: string, open: boolean): DocketFound | undefined {
  const [settled, setSettled] = useState("");
  useEffect(() => { const t = setTimeout(() => setSettled(q.trim()), 200); return () => clearTimeout(t); }, [q]);
  const wanted = open && hasDocket() && settled.length >= 2;
  const got = useQuery<DocketFound>({ queryKey: [`/api/docket/find?q=${encodeURIComponent(settled)}`], enabled: wanted, staleTime: 30_000, retry: false });
  return useMemo(() => (wanted && settled === q.trim() ? got.data : undefined), [wanted, settled, q, got.data]);
}
