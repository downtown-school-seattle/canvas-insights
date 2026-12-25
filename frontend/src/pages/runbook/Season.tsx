// Several runbook duties as one Docket project: tick what's coming (all of
// August, say), and each becomes a task for its owner on its date.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../../lib/api";
import { Button, Check, Labelled, Loading, Notice, Select, TextInput, plural } from "../../ui/basics";
import type { DocketTask } from "../../ui/docket";
import { Dialog } from "../../ui/overlay";

type Coming = { id: string; title: string; due: string; owners: string[]; task: DocketTask | null };
type Made = { project: { key: string; name: string; href: string }; made: number; failed: string[]; not_on_docket: string[] };
const at = (d: string) => new Date(d + "T12:00:00");
const month = (d: string) => at(d).toLocaleDateString(undefined, { month: "long", year: "numeric" });

/** "August 2027 duties" and AUG27, from what's ticked. */
function suggest(rows: Coming[]) {
  if (!rows.length) return { name: "", key: "" };
  const [a, b] = [rows[0].due, rows[rows.length - 1].due];
  const short = (d: string) => at(d).toLocaleDateString("en-US", { month: "long" });
  const same = month(a) === month(b);
  return { name: same ? `${month(a)} duties` : `${short(a)} to ${month(b)} duties`, key: short(a).slice(0, 3).toUpperCase() + a.slice(2, 4) };
}

export function Season({ onClose }: { onClose: () => void }) {
  const qc = useQueryClient();
  const q = useQuery<{ duties: Coming[]; teams: { id: string; name: string }[] }>({ queryKey: ["/api/docket/season"], staleTime: 0, gcTime: 0 });
  const [ticked, setTicked] = useState<Set<string>>(new Set());
  const [own, setOwn] = useState<{ name?: string; key?: string; team?: string; access: string }>({ access: "staff" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [made, setMade] = useState<Made | null>(null);
  const d = q.data;
  const rows = d?.duties.filter((x) => ticked.has(x.id)) || [];
  const idea = suggest(rows);
  const v = { name: own.name ?? idea.name, key: own.key ?? idea.key, team: own.team ?? d?.teams[0]?.id ?? "" };
  const months: [string, Coming[]][] = [];
  for (const x of d?.duties || []) {
    const last = months[months.length - 1];
    if (last && last[0] === month(x.due)) last[1].push(x); else months.push([month(x.due), [x]]);
  }
  const tick = (list: Coming[], on: boolean) => { const n = new Set(ticked); list.forEach((x) => on ? n.add(x.id) : n.delete(x.id)); setTicked(n); };
  const make = async () => {
    setBusy(true); setError("");
    try {
      const out = await api<Made>("/api/docket/season", { duties: [...ticked], name: v.name, key: v.key, team: v.team, private: own.access === "private" });
      setMade(out);
      qc.invalidateQueries({ predicate: (x) => String(x.queryKey[0]).startsWith("/api/docket/") });
    } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  };
  const ready = !!d && !!d.teams.length && !!d.duties.length;
  return (
    <Dialog open wide onOpenChange={(o) => { if (!o) onClose(); }} title={made ? "Your Docket project is ready" : "Make a Docket project"}
      description={made ? undefined : "Tick the duties to plan together. Each becomes a task for its owner, on its next date."}
      foot={made ? <><Button variant="quiet" onClick={onClose}>Close</Button><a className="u-btn primary" href={made.project.href}>Open {made.project.name}</a></>
        : <><Button variant="quiet" onClick={onClose}>Cancel</Button><Button variant="primary" disabled={!ready || !ticked.size || !v.name.trim() || !v.key.trim()} busy={busy && "Making it…"} onClick={make}>
          Make the project{ticked.size ? ` (${plural(ticked.size, "task")})` : ""}</Button></>}>
      {q.error ? <Notice tone="error">{(q.error as Error).message}</Notice> : !d ? <Loading /> : made ? (
        <div className="u-stack">
          <p>{made.project.name} has {plural(made.made, "task")}. Owners who are on Docket get one notice, not one for each task.</p>
          {made.not_on_docket.length ? <Notice tone="warn">Not given their tasks, because they aren't on Docket yet: {made.not_on_docket.join(", ")}. They're added the first time they open Insights; then assign the tasks in Docket.</Notice> : null}
          {made.failed.length ? <Notice tone="error">Couldn't be added just now: {made.failed.join(", ")}. Add each from its Add to Docket button.</Notice> : null}
        </div>
      ) : !d.teams.length ? <Notice tone="warn">Projects belong to a team in Docket, and you aren't on one that you can start projects in. A Docket admin can make a team or add you to one.</Notice>
        : !d.duties.length ? <p className="u-muted">There are no duties in the runbook yet.</p> : (
        <div className="u-stack dk-form">
          <div className="rb-season" role="group" aria-label="Duties">{months.map(([m, list]) => {
            const all = list.every((x) => ticked.has(x.id));
            return <fieldset key={m} className="rb-season-m"><legend>{m}</legend>
              {list.length > 1 ? <Check checked={all} onChange={(on) => tick(list, on)}>All {list.length} in {m}</Check> : null}
              {list.map((x) => <Check key={x.id} checked={ticked.has(x.id)} onChange={(on) => tick([x], on)}>{x.title}
                <span className="u-fine"> {at(x.due).toLocaleDateString(undefined, { month: "short", day: "numeric" })}, {x.owners.join(", ") || "no owner yet"}{x.task ? `. Already in Docket as ${x.task.key}` : ""}</span></Check>)}
            </fieldset>;
          })}</div>
          <div className="rb-season-f">
            <Labelled label="Project name">{(i) => <TextInput id={i} value={v.name} maxLength={80} onChange={(name) => setOwn({ ...own, name })} />}</Labelled>
            <Labelled label="Short code" hint="Starts each task's number, like AUG27-1.">{(i) => <TextInput id={i} value={v.key} maxLength={6} onChange={(key) => setOwn({ ...own, key: key.toUpperCase() })} />}</Labelled>
            <Labelled label="Team">{(i) => <Select id={i} value={v.team} onChange={(team) => setOwn({ ...own, team })} options={d.teams.map((t) => [t.id, t.name] as [string, string])} />}</Labelled>
            <Labelled label="Who can see it">{(i) => <Select id={i} value={own.access} onChange={(access) => setOwn({ ...own, access })} options={[["staff", "All faculty and staff"], ["private", "Only you and the owners"]]} />}</Labelled>
          </div>
          {error ? <Notice tone="error">{error}</Notice> : null}
        </div>
      )}
    </Dialog>
  );
}
