// Drafts, versions, compare and merge: the same as the classic page's
// Versions tab, with the timeline to pick two things to compare.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { api } from "../../lib/api";
import { when } from "../../lib/time";
import { Button, Check, Labelled, Loading, Notice, Select, Sheet, Tag, TextInput, plural } from "../../ui/basics";
import { useConfirm } from "../../ui/overlay";
import { toast } from "../../ui/toast";
import { useSched, type Draft } from "./data";

type Version = { id: string; key: string; at: string; by: string; what: string[]; counts: Record<string, number>; kept?: boolean };
type Timeline = { year: string; versions: Version[]; drafts: Draft[]; builds: { id: string; name: string; at: string; version: string; space: string; chosen: boolean }[]; heads: Record<string, string> };
const STATUS: Record<string, string> = { open: "Open", merged: "Merged", set_aside: "Set aside" };

function useWorkOn() {
  const { year } = useSched();
  const nav = useNavigate();
  return (draft: string, view = "") => nav(`/scheduler${view ? "/" + view : ""}?year=${encodeURIComponent(year)}${draft ? `&draft=${encodeURIComponent(draft)}` : ""}`);
}

function TimelineSvg({ T, onPick, picked }: { T: Timeline; onPick: (ref: string, label: string) => void; picked: string }) {
  const lanes = [{ key: T.year, label: "Main schedule", draft: null as Draft | null }, ...T.drafts.map((d) => ({ key: `${T.year}~${d.id}`, label: d.name, draft: d }))];
  const laneOf = Object.fromEntries(lanes.map((l, i) => [l.key, i]));
  const vs = T.versions.filter((v) => v.key in laneOf);
  const col = Object.fromEntries(vs.map((v, i) => [v.id, i]));
  const X0 = 150, DX = 34, Y0 = 26, DY = 44;
  const x = (i: number) => X0 + i * DX, y = (lane: number) => Y0 + lane * DY;
  const width = X0 + Math.max(vs.length, 1) * DX + 30, height = Y0 + lanes.length * DY + 24;
  const key = (e: React.KeyboardEvent, fn: () => void) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); fn(); } };
  return (
    <svg viewBox={`0 0 ${width} ${height}`} width={width} height={height} className="timeline" role="group" aria-label="Versions, drafts and builds over time">
      {lanes.map((l, i) => {
        const mine = vs.filter((v) => v.key === l.key);
        const parts = [<text key="t" x={8} y={y(i) + 4} className={"tl-lane" + (l.draft && l.draft.status !== "open" ? " tl-closed" : "")}>{l.label.length > 18 ? l.label.slice(0, 17) + "…" : l.label}</text>];
        if (mine.length) parts.push(<line key="l" x1={x(col[mine[0].id])} y1={y(i)} x2={x(col[mine[mine.length - 1].id])} y2={y(i)} className={"tl-line" + (l.draft ? " tl-draft" : "")} />);
        if (l.draft && mine.length) {
          const base = l.draft.base && l.draft.base in col ? col[l.draft.base] : null;
          if (base !== null) parts.push(<path key="b" d={`M${x(base)},${y(0)} C${x(base) + 14},${y(0)} ${x(col[mine[0].id]) - 14},${y(i)} ${x(col[mine[0].id])},${y(i)}`} className="tl-branch" />);
          if (l.draft.status === "merged") {
            const m = vs.find((v) => v.key === T.year && (v.what || []).some((w) => w.indexOf(`Merged draft “${l.draft!.name}”`) === 0));
            const last = mine[mine.length - 1];
            if (m) parts.push(<path key="m" d={`M${x(col[last.id])},${y(i)} C${x(col[last.id]) + 14},${y(i)} ${x(col[m.id]) - 14},${y(0)} ${x(col[m.id])},${y(0)}`} className="tl-merge" />);
          }
        }
        return <g key={l.key}>{parts}</g>;
      })}
      {vs.map((v) => {
        const head = T.heads[v.key] === v.id;
        const ref = "version:" + v.id;
        const pick = () => onPick(ref, `version of ${when(v.at)}`);
        return (
          <circle key={v.id} cx={x(col[v.id])} cy={y(laneOf[v.key])} r={head ? 7 : 5.5} tabIndex={0} role="button"
            className={"tl-dot" + (head ? " tl-head" : "") + (v.kept ? " tl-kept" : "") + (picked === ref ? " tl-picked" : "")}
            aria-label={`Version of ${when(v.at)} by ${v.by}`} onClick={pick} onKeyDown={(e) => key(e, pick)}>
            <title>{`${when(v.at)} · ${v.by}\n${(v.what || []).join("; ")}${head ? "\n(now)" : ""}`}</title>
          </circle>
        );
      })}
      {T.builds.map((b) => {
        if (!(b.version in col)) return null;
        const lane = laneOf[b.space] !== undefined ? laneOf[b.space] : 0;
        const stack = T.builds.filter((o) => o.version === b.version && o.at < b.at).length;
        const ref = "build:" + b.id;
        const pick = () => onPick(ref, `build “${b.name}”`);
        return (
          <rect key={b.id} x={x(col[b.version]) - 5} y={y(lane) + 11 + stack * 9} width={10} height={7} rx={1.5} tabIndex={0} role="button"
            className={"tl-build" + (b.chosen ? " tl-chosen" : "") + (picked === ref ? " tl-picked" : "")} aria-label={`Build ${b.name}`} onClick={pick} onKeyDown={(e) => key(e, pick)}>
            <title>{`Build “${b.name}” · ${when(b.at)}${b.chosen ? " (chosen)" : ""}`}</title>
          </rect>
        );
      })}
    </svg>
  );
}

export function Versions() {
  const { D, draft, qs, send, locked } = useSched();
  const qc = useQueryClient();
  const nav = useNavigate();
  const workOn = useWorkOn();
  const confirm = useConfirm();
  const q = useQuery<Timeline>({ queryKey: [`/api/scheduler/versions?year=${encodeURIComponent(D.year)}`] });
  const [picked, setPicked] = useState<{ ref: string; label: string } | null>(null);
  const [name, setName] = useState("");
  const [from, setFrom] = useState("");
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");
  if (q.isPending) return <Loading label="Loading versions…" />;
  if (q.error) return <Notice tone="error">{(q.error as Error).message}</Notice>;
  const T = q.data!;
  const reload = () => qc.invalidateQueries({ predicate: (x) => String(x.queryKey[0]).startsWith("/api/scheduler") });
  const onPick = (ref: string, label: string) => {
    if (!picked) { setPicked({ ref, label }); return; }
    nav(`/scheduler/compare/${encodeURIComponent(picked.ref)}/${encodeURIComponent(ref)}${qs}`);
  };
  const make = async () => {
    setBusy("make"); setErr("");
    try {
      const out = await api<{ message: string; draft: Draft }>("/api/scheduler/drafts", { year: D.year, name, from });
      toast(out.message);
      await reload();
      workOn(out.draft.id);
    } catch (e) { setErr((e as Error).message); } finally { setBusy(""); }
  };
  const setStatus = async (d: Draft, status: string) => {
    setBusy(d.id);
    try { await api("/api/scheduler/drafts/" + encodeURIComponent(d.id), { status }); await reload(); }
    catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setBusy(""); }
  };
  const here = draft ? `${T.year}~${draft}` : T.year;
  const mine = T.versions.filter((v) => v.key === here).slice().reverse();

  return (
    <>
      <Sheet title="Timeline">
        {!T.versions.length ? <p className="u-muted">Nothing saved yet. Every save from now on keeps a version here, along with drafts and builds, so you can compare any two or go back.</p> : (
          <div className="u-stack">
            <div className="timeline-wrap"><TimelineSvg T={T} onPick={onPick} picked={picked?.ref || ""} /></div>
            <p className="legend u-fine"><span className="lg lg-dot" /> a saved version <span className="lg lg-head" /> where it is now <span className="lg lg-build" /> a build <span className="lg lg-chosen" /> the chosen build <span className="lg lg-branch" /> a draft, and its merge back</p>
            <p className="u-small u-muted">{picked ? <>Comparing {picked.label} with… pick another. <Button variant="quiet" size="small" onClick={() => setPicked(null)}>Start again</Button></> : "Pick a dot (a saved version) or a square (a build), then another, to compare them."}</p>
          </div>
        )}
      </Sheet>

      <Sheet flush title="Drafts" hint="A draft is a copy of the year to try something in: change anything, build, compare, then merge what works back into the main schedule. A few people can each keep one.">
        {T.drafts.length ? (
          <div className="u-table-wrap"><table className="u-table">
            <thead><tr><th scope="col">Draft</th><th scope="col">Status</th><th scope="col">Made</th><th scope="col"><span className="u-hide">Actions</span></th></tr></thead>
            <tbody>{T.drafts.map((d) => (
              <tr key={d.id} aria-selected={d.id === draft}>
                <th scope="row">{d.name} {d.id === draft ? <Tag tone="ink">Working on it</Tag> : null}</th>
                <td>{STATUS[d.status]}{d.merged_at ? ` ${when(d.merged_at)}` : ""}</td>
                <td className="u-small">{when(d.at)}, {d.by}</td>
                <td><div className="u-row" style={{ gap: 4 }}>
                  {d.id !== draft ? <Button size="small" onClick={() => workOn(d.id)}>{d.status === "open" ? "Work on it" : "Look at it"}</Button> : null}
                  <Link className="u-btn quiet small" to={`/scheduler/compare/main/${encodeURIComponent("draft:" + d.id)}${qs}`}>Compare with main</Link>
                  {d.status === "open" ? <Link className="u-btn quiet small" to={`/scheduler/merge/${encodeURIComponent(d.id)}${qs}`}>Merge…</Link> : null}
                  {d.status === "open" ? <Button variant="quiet" size="small" busy={busy === d.id} onClick={() => setStatus(d, "set_aside")}>Set aside</Button>
                    : <Button variant="quiet" size="small" busy={busy === d.id} onClick={() => setStatus(d, "open")}>Reopen</Button>}
                </div></td>
              </tr>
            ))}</tbody>
          </table></div>
        ) : <p className="u-empty">No drafts yet.</p>}
        <div className="u-sheet-foot" style={{ alignItems: "flex-end" }}>
          <Labelled label="New draft">{(i) => <TextInput id={i} value={name} onChange={setName} maxLength={80} placeholder="e.g. Chem in Block 3" />}</Labelled>
          <Labelled label="Start from">{(i) => (
            <Select id={i} value={from} onChange={setFrom} options={[["", "The main schedule as it is now"], ...T.versions.filter((v) => v.key === T.year).slice().reverse().slice(1, 30).map((v) => [v.id, `The version of ${when(v.at)} (${v.by})`] as [string, string])]} />
          )}</Labelled>
          <Button variant="primary" busy={busy === "make" && "Making…"} onClick={make}>Make a draft</Button>
          {err ? <span className="u-error">{err}</span> : null}
        </div>
      </Sheet>

      <Sheet flush title={`History of ${D.draft ? `“${D.draft.name}”` : "the main schedule"}`} hint="Every save keeps a version (a few minutes of one person's changes are one version). Restoring one keeps what's there now as a version too.">
        {mine.length ? (
          <div className="u-table-wrap"><table className="u-table">
            <thead><tr><th scope="col">When</th><th scope="col">Who</th><th scope="col">What changed</th><th scope="col">Then</th><th scope="col"><span className="u-hide">Actions</span></th></tr></thead>
            <tbody>{mine.map((v, i) => (
              <tr key={v.id}>
                <td className="u-small u-nowrap">{when(v.at)}</td><td>{v.by}</td><td className="u-small">{(v.what || []).join("; ")}</td>
                <td className="u-fine">{v.counts.courses || 0} courses, {v.counts.sections || 0} sections, {v.counts.students || 0} students</td>
                <td>{i === 0 ? <Tag tone="green">Now</Tag> : (
                  <div className="u-row" style={{ gap: 4 }}>
                    <Link className="u-btn quiet small" to={`/scheduler/compare/${encodeURIComponent("version:" + v.id)}/${encodeURIComponent(draft ? "draft:" + draft : "main")}${qs}`}>Compare with now</Link>
                    {!locked ? <Button variant="quiet" size="small" onClick={async () => {
                      if (!(await confirm({ title: "Restore this version?", body: "It becomes the current one. What's there now is kept as a version too, so this can be undone.", yes: "Restore" }))) return;
                      try { const out = await send<{ message: string }>("/api/scheduler/versions/" + encodeURIComponent(v.id) + "/restore", {}); toast(out.message); await reload(); nav("/scheduler" + qs); }
                      catch (e) { toast((e as Error).message, { kind: "error" }); }
                    }}>Restore</Button> : null}
                  </div>
                )}</td>
              </tr>
            ))}</tbody>
          </table></div>
        ) : <p className="u-empty">Nothing saved yet.</p>}
      </Sheet>
    </>
  );
}

export function Compare() {
  const { D, draft, qs } = useSched();
  const params = useParams();
  const nav = useNavigate();
  const T = useQuery<Timeline>({ queryKey: [`/api/scheduler/versions?year=${encodeURIComponent(D.year)}`] });
  const a = decodeURIComponent(params.a || "main");
  const defaultB = draft ? "draft:" + draft : T.data?.drafts.find((d) => d.status === "open") ? "draft:" + T.data!.drafts.find((d) => d.status === "open")!.id : "main";
  const b = params.b ? decodeURIComponent(params.b) : defaultB;
  const C = useQuery<any>({ queryKey: [`/api/scheduler/compare?year=${encodeURIComponent(D.year)}&a=${encodeURIComponent(a)}&b=${encodeURIComponent(b)}`], enabled: !!T.data });
  if (T.isPending || C.isPending) return <Loading label="Comparing…" />;
  if (T.error || C.error) return <Notice tone="error">{((T.error || C.error) as Error).message}</Notice>;
  const t = T.data!;
  const c = C.data!;
  const opts: [string, string][] = [["main", "Main schedule (now)"], ...t.drafts.map((d) => [`draft:${d.id}`, `Draft “${d.name}” (now)`] as [string, string]),
    ...t.builds.slice().reverse().map((x) => [`build:${x.id}`, `Build “${x.name}”${x.space !== t.year ? " (draft)" : ""}, ${when(x.at)}`] as [string, string]),
    ...t.versions.slice().reverse().slice(0, 40).map((v) => [`version:${v.id}`, `${v.key === t.year ? "Main" : "Draft"} version, ${when(v.at)}, ${v.by}`] as [string, string])];
  const withCur = (cur: string) => (opts.some(([v]) => v === cur) ? opts : [[cur, cur] as [string, string], ...opts]);
  const go = (na: string, nb: string) => nav(`/scheduler/compare/${encodeURIComponent(na)}/${encodeURIComponent(nb)}${qs}`);
  const groups: Record<string, any[]> = {};
  (c.changes || []).forEach((r: any) => { (groups[r.part_label] ||= []).push(r); });
  const B = c.builds;
  const show = (x: any) => (x ? [x.block, x.teacher, x.room, `${x.size} students`].filter(Boolean).join(", ") : "–");
  return (
    <>
      <Sheet title="Compare">
        <div className="u-row" style={{ alignItems: "flex-end" }}>
          <Labelled label="From">{(i) => <Select id={i} value={a} onChange={(v) => go(v, b)} options={withCur(a)} />}</Labelled>
          <Button variant="quiet" title="Swap" aria-label="Swap" onClick={() => go(b, a)}>⇄</Button>
          <Labelled label="To">{(i) => <Select id={i} value={b} onChange={(v) => go(a, v)} options={withCur(b)} />}</Labelled>
        </div>
      </Sheet>
      {c.changes === null ? <Sheet title="Setup" hint="One of these builds was made before versions were kept, so its setup can't be shown." /> : (
        <Sheet title={`What's different: ${plural(c.changes.length, "change")}`} hint={c.changes.length ? `From ${c.a.label} to ${c.b.label}.` : "The setup and students are the same."}>
          {Object.keys(groups).length ? <div className="u-cards">{Object.entries(groups).map(([g, rows]) => (
            <details key={g} className="u-card" open={rows.length <= 12}>
              <summary><strong>{g}</strong><span className="u-fine">{plural(rows.length, "change")}</span></summary>
              <div className="u-table-wrap"><table className="u-table sc-diff">
                <thead><tr><th scope="col"><span className="u-hide">What</span></th><th scope="col"><span className="u-hide">Field</span></th><th scope="col">From</th><th scope="col">To</th></tr></thead>
                <tbody>{rows.flatMap((r: any, n: number) => r.kind === "changed"
                  ? r.fields.map((f: any, i: number) => <tr key={`${n}-${i}`} className="k-changed"><th scope="row">{i === 0 ? r.label : ""}</th><td className="u-fine">{f.label}</td><td className="was">{f.a}</td><td className="now">{f.b}</td></tr>)
                  : [<tr key={n} className={"k-" + r.kind}><th scope="row">{r.label}</th><td className="u-fine">{r.kind === "added" ? "Added" : "Removed"}</td><td className="was">{r.kind === "removed" ? "✓" : "–"}</td><td className="now">{r.kind === "added" ? "✓" : "–"}</td></tr>])}</tbody>
              </table></div>
            </details>
          ))}</div> : null}
        </Sheet>
      )}
      {B ? (
        <>
          <Sheet flush title="The two builds"><div className="u-table-wrap"><table className="u-table">
            <thead><tr><th scope="col"><span className="u-hide">Figure</span></th><th scope="col" className="num">{c.a.label}</th><th scope="col" className="num">{c.b.label}</th><th scope="col" className="num">Change</th></tr></thead>
            <tbody>{B.stats.map((s: any) => {
              const d = typeof s.a === "number" && typeof s.b === "number" ? Math.round((s.b - s.a) * 10) / 10 : null;
              return <tr key={s.label}><th scope="row">{s.label}</th><td className="num">{s.a ?? "–"}</td><td className="num">{s.b ?? "–"}</td><td className="num u-muted">{d ? (d > 0 ? "+" : "") + d : ""}</td></tr>;
            })}</tbody>
          </table></div></Sheet>
          <Sheet flush title="Master grid" hint={B.sections.length ? "Sections that moved, changed teacher or room, or appear in only one build are marked." : "No section moved."}><div className="u-table-wrap"><table className="u-table sc-gridcmp">
            <thead><tr><th scope="col">Block</th><th scope="col">{c.a.label}</th><th scope="col">{c.b.label}</th></tr></thead>
            <tbody>{B.grid.map((g: any) => <tr key={g.block}><th scope="row">{g.block}</th>{[g.a, g.b].map((cells: any[], i: number) => <td key={i}><ul className="sc-plain">{cells.map((x, j) => <li key={j} className={x.moved ? "moved" : undefined}>{x.label}</li>)}</ul></td>)}</tr>)}</tbody>
          </table></div></Sheet>
          {B.sections.length ? <Sheet flush title={`Sections that changed (${B.sections.length})`}><div className="u-table-wrap"><table className="u-table">
            <thead><tr><th scope="col">Section</th><th scope="col">What</th><th scope="col">{c.a.label}</th><th scope="col">{c.b.label}</th></tr></thead>
            <tbody>{B.sections.map((s: any) => <tr key={s.label}><th scope="row">{s.label}</th><td className="u-small">{s.changed.join(", ")}</td><td className="was">{show(s.a)}</td><td className="now">{show(s.b)}</td></tr>)}</tbody>
          </table></div></Sheet> : null}
          <Sheet title={`Students whose schedule changed: ${B.students_changed}`}>
            {B.students.length ? <details><summary>Show them</summary><div className="u-table-wrap"><table className="u-table">
              <thead><tr><th scope="col">Student</th><th scope="col">Out</th><th scope="col">In</th><th scope="col" className="num">Not met</th></tr></thead>
              <tbody>{B.students.map((s: any) => <tr key={s.name}><th scope="row">{s.name}</th><td className="was">{s.lost.join(", ") || "–"}</td><td className="now">{s.gained.join(", ") || "–"}</td><td className="num">{s.unmet_a} → {s.unmet_b}</td></tr>)}</tbody>
            </table></div></details> : null}
          </Sheet>
        </>
      ) : a.startsWith("build:") || b.startsWith("build:") ? <Sheet title="Builds" hint="Choose a build on both sides to compare the schedules themselves." /> : null}
    </>
  );
}

export function Merge() {
  const { D, qs } = useSched();
  const { id = "" } = useParams();
  const qc = useQueryClient();
  const workOn = useWorkOn();
  const confirm = useConfirm();
  const P = useQuery<any>({ queryKey: ["/api/scheduler/drafts/" + encodeURIComponent(id) + "/merge"] });
  const [ticked, setTicked] = useState<Set<string> | null>(null);
  const [keep, setKeep] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  if (P.isPending) return <Loading label="Working out what changed…" />;
  if (P.error) return <Notice tone="error">{(P.error as Error).message}</Notice>;
  const p = P.data!;
  const on = ticked ?? new Set<string>(p.rows.filter((r: any) => r.default).map((r: any) => r.id));
  const toggle = (rid: string) => { const n = new Set(on); if (n.has(rid)) n.delete(rid); else n.add(rid); setTicked(n); };
  const groups: Record<string, any[]> = {};
  p.rows.forEach((r: any) => { (groups[r.part_label] ||= []).push(r); });
  const lines = (fields: any[]) => <ul className="sc-plain u-small">{fields.map((f, i) => <li key={i}>{f.label ? <span className="u-muted">{f.label}: </span> : null}<span className="was">{f.a}</span> → <span className="now">{f.b}</span></li>)}</ul>;
  const merge = async () => {
    if (!(await confirm({ title: `Merge ${plural(on.size, "change")}?`, body: `From “${p.draft.name}” into the main schedule. The main schedule as it is now is kept as a version, so this can be undone.`, yes: "Merge" }))) return;
    setBusy(true); setErr("");
    try {
      const out = await api<{ message: string }>("/api/scheduler/drafts/" + encodeURIComponent(id) + "/merge", { year: D.year, rows: [...on], keep_open: keep });
      toast(out.message);
      await qc.invalidateQueries({ predicate: (x) => String(x.queryKey[0]).startsWith("/api/scheduler") });
      workOn(keep ? id : "", "versions");
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <Sheet title={`Merge “${p.draft.name}” into the main schedule`} hint={p.rows.length ? `Everything the draft changed since it was made. Tick what to bring over.${p.conflicts ? ` ${plural(p.conflicts, "change")} clash with the main schedule and start unticked.` : ""}` : "The draft has nothing the main schedule doesn't already have."}>
      <div className="u-stack">
        <p><Link to={`/scheduler/compare/main/${encodeURIComponent("draft:" + id)}${qs}`}>Compare the draft with the main schedule first</Link></p>
        {Object.entries(groups).map(([g, rows]) => (
          <div key={g}><h3 className="u-label">{g}</h3>
            <ul className="sc-merge">{rows.map((r) => (
              <li key={r.id} className={r.conflict ? "conflict" : undefined}>
                <label className="u-check"><input type="checkbox" checked={on.has(r.id)} onChange={() => toggle(r.id)} />
                  <span><strong>{r.label}</strong> <span className="u-fine">{({ added: "added in the draft", removed: "removed in the draft", changed: "changed in the draft" } as Record<string, string>)[r.kind]}</span>
                    {r.draft.length ? lines(r.draft) : null}
                    {r.conflict ? <span className="sc-conflict"><strong>The main schedule changed this too since the draft was made:</strong>{lines(r.main)}<span className="u-fine">Ticked, the draft's version replaces it; unticked, the main schedule's stays.</span></span> : null}
                  </span>
                </label>
              </li>
            ))}</ul>
          </div>
        ))}
        <Check checked={keep} onChange={setKeep}>Keep the draft open afterwards (to keep working in it)</Check>
        <div className="u-row">
          <Button variant="primary" disabled={!on.size || p.draft.status !== "open"} busy={busy && "Merging…"} onClick={merge}>{on.size ? `Merge ${plural(on.size, "change")} into the main schedule` : "Tick the changes to merge"}</Button>
          {err ? <span className="u-error">{err}</span> : null}
        </div>
      </div>
    </Sheet>
  );
}
