// Hand over someone's work: pick who it's from and who it goes to, see
// everything Insights has the first person down for, tick what to move.
// Every handover is kept and can be undone.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api } from "../../lib/api";
import { remember } from "../../shell/Find";
import { Button, Check, Empty, Loading, Notice, PageHead, Sheet, plural } from "../../ui/basics";
import { AddToDocket, DocketTasks, useDocketTasks } from "../../ui/docket";
import { useConfirm } from "../../ui/overlay";
import { PersonSearch } from "../../ui/pick";
import { toast } from "../../ui/toast";
import "./handover.css";
import { appName } from "../../lib/boot";
import { undone } from "../../lib/surprise";

type Item = { key: string; group: string; text: string; detail: string; ticked: boolean };
type P = { id: number; name: string } | null;
const when = (s: string) => new Date(s).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" });

export default function Handover() {
  const qc = useQueryClient();
  const confirm = useConfirm();
  const q = useQuery<any>({ queryKey: ["/api/handover"] });
  // A link can name who's handing over (/handover?from=9&name=Riley%20Advisor).
  const [from, setFrom] = useState<P>(() => {
    const u = new URLSearchParams(location.search);
    return /^\d+$/.test(u.get("from") || "") ? { id: Number(u.get("from")), name: u.get("name") || "" } : null;
  });
  const [to, setTo] = useState<P>(null);
  const [items, setItems] = useState<Item[] | null>(null);
  const [docketNote, setDocketNote] = useState("");
  const [ticked, setTicked] = useState<Set<string>>(new Set());
  const [inactivate, setInactivate] = useState(false);
  const [busy, setBusy] = useState("");
  const [result, setResult] = useState<any>(null);
  const inDocket = useDocketTasks("handover")[String(from?.id || "")];
  useEffect(() => { document.title = `Hand over work · ${appName()}`; remember("Hand over work"); }, []);
  useEffect(() => {
    setItems(null); setResult(null);
    if (!from) return;
    let live = true;
    api<any>(`/api/handover/preview?from=${from.id}`).then((o) => {
      if (!live) return;
      setDocketNote(o.docket_note || ""); setItems(o.items); setTicked(new Set(o.items.filter((i: Item) => i.ticked && (i.group !== "courses" || q.data?.canvas_admin)).map((i: Item) => i.key)));
    }).catch((e) => toast((e as Error).message, { kind: "error" }));
    return () => { live = false; };
  }, [from, q.data?.canvas_admin]);
  if (q.isPending) return <><PageHead kicker="Admin" title="Hand over work" /><Loading /></>;
  if (q.error) return <><PageHead kicker="Admin" title="Hand over work" /><Notice tone="error">{(q.error as Error).message}</Notice></>;
  const d = q.data;
  const toggle = (k: string, on: boolean) => { const n = new Set(ticked); if (on) n.add(k); else n.delete(k); setTicked(n); };
  const apply = async () => {
    if (!from || !to) return;
    const courses = [...ticked].filter((k) => k.startsWith("courses:")).length;
    const ok = await confirm({ title: `Move ${plural(ticked.size, "thing")} to ${to.name}?`,
      body: `From ${from.name}.${courses ? ` ${to.name} is added as a teacher in ${plural(courses, "Canvas course")}${inactivate ? `, and ${from.name}'s enrollment made inactive (it can be switched back)` : ""}.` : ""} You can undo the whole handover afterwards.`,
      yes: "Move them" });
    if (!ok) return;
    setBusy("apply");
    try {
      const out = await api<any>("/api/handover/apply", { from, to, keys: [...ticked], inactivate });
      setResult(out); setItems(null); setFrom(null);
      toast(`Moved ${plural(out.done.length, "thing")}${out.failed.length ? `; ${out.failed.length} couldn't be` : ""}.`);
      qc.invalidateQueries({ queryKey: ["/api/handover"] });
    } catch (e) { toast((e as Error).message, { kind: "error" }); }
    finally { setBusy(""); }
  };
  return (
    <div className="ho-page">
      <PageHead kicker="Admin" title="Hand over work" actions={from ? <><DocketTasks tasks={inDocket} /><AddToDocket of={`handover:${from.id}`} /></> : null} />
      <div className="u-stack">
        <Sheet title="Who's handing over, and to whom" hint="When a colleague leaves or changes roles. Insights lists everything it has them down for; tick what to move. Letter requests start unticked: a letter is personal, so move one only if the student agrees.">
          <div className="ho-people">
            <PersonSearch endpoint="/api/people" listKey="people" label="From" placeholder="Type a colleague's name" value={from} onChange={(p) => setFrom(p ? { id: Number(p.id), name: p.name } : null)} />
            <span className="ho-arrow" aria-hidden="true">to</span>
            <PersonSearch endpoint="/api/people" listKey="people" label="To" placeholder="Type a colleague's name" value={to} onChange={(p) => setTo(p ? { id: Number(p.id), name: p.name } : null)} />
          </div>
        </Sheet>
        {result ? <Sheet title="Done" tone="plain">
          <p>Moved {plural(result.done.length, "thing")}.</p>
          {result.failed.length ? <Notice tone="warn">{result.failed.length} couldn't be moved: {result.failed.map((f: any) => f.message).join("; ")}</Notice> : null}
        </Sheet> : null}
        {from && items === null ? <Loading /> : null}
        {from && items && docketNote ? <Notice tone="warn">{docketNote}</Notice> : null}
        {from && items ? (items.length ? <>
          {d.groups.map((g: any) => {
            const mine = items.filter((i) => i.group === g.key);
            if (!mine.length) return null;
            const all = mine.every((i) => ticked.has(i.key));
            const locked = g.key === "courses" && !d.canvas_admin;
            return (
              <Sheet key={g.key} title={`${g.label} (${mine.length})`}>
                {locked ? <Notice tone="warn">Moving Canvas courses needs a Canvas admin role; open Insights with one to move these.</Notice> : null}
                {!locked && mine.length > 1 ? <p className="ho-all"><Check checked={all} onChange={(on) => { const n = new Set(ticked); mine.forEach((i) => on ? n.add(i.key) : n.delete(i.key)); setTicked(n); }}>Tick all {mine.length}</Check></p> : null}
                <ul className="ho-items">{mine.map((i) => <li key={i.key}><Check checked={ticked.has(i.key)} disabled={locked} onChange={(on) => toggle(i.key, on)}>
                  {i.text}{i.detail ? <span className="u-fine"> {i.detail}</span> : null}</Check></li>)}</ul>
                {g.key === "courses" && !locked ? <p className="ho-inactive"><Check checked={inactivate} onChange={setInactivate}>Also make {from.name}'s enrollment inactive in these courses</Check>
                  <span className="u-fine"> Keeps everything and can be switched back. Leave it off if they're co-teaching for a while.</span></p> : null}
              </Sheet>
            );
          })}
          <div className="ho-go">
            <span className="u-fine">{ticked.size ? `${plural(ticked.size, "thing")} ticked` : "Nothing ticked"}{to ? `, to ${to.name}` : ". Choose who it goes to."}</span>
            <Button variant="primary" disabled={!to || !ticked.size || to.id === from.id} busy={busy === "apply"} onClick={apply}>Move to {to ? to.name : "…"}</Button>
          </div>
        </> : <Empty title="Nothing to move">Insights has nothing for {from.name}.</Empty>) : null}
        {d.past.length ? <Sheet title="Earlier handovers" tone="plain">
          <ul className="ho-past">{d.past.map((p: any) => <Past key={p.id} p={p} />)}</ul>
        </Sheet> : null}
      </div>
    </div>
  );
}

function Past({ p }: { p: any }) {
  const qc = useQueryClient();
  const confirm = useConfirm();
  const [busy, setBusy] = useState(false);
  return (
    <li>
      <span>{p.from} to {p.to}: {plural(p.moved, "thing")}</span>
      <span className="u-fine"> {when(p.at)}, by {p.by}{p.undone ? ". Undone" : ""}{p.problems?.length ? ` (${p.problems.join("; ")})` : ""}</span>
      {!p.undone ? <Button size="small" variant="quiet" busy={busy} onClick={async () => {
        if (!(await confirm({ title: "Undo this handover?", body: `Everything moved from ${p.from} to ${p.to} goes back, except anything changed since.`, yes: "Undo it" }))) return;
        setBusy(true);
        try { const o = await api<any>(`/api/handover/${p.id}/undo`, {}); toast(o.problems.length ? `Undone, except: ${o.problems.join("; ")}` : undone()); qc.invalidateQueries({ queryKey: ["/api/handover"] }); }
        catch (e) { toast((e as Error).message, { kind: "error" }); }
        finally { setBusy(false); }
      }}>Undo</Button> : null}
    </li>
  );
}
