// Scope & sequence for curriculum leads: progress and documents for the
// self-study, the review record, and the shared lists.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate } from "react-router";
import { api } from "../../lib/api";
import { useUnsavedGuard } from "../../lib/state";
import { Button, Loading, Notice, plural } from "../../ui/basics";
import { useConfirm } from "../../ui/overlay";
import { PersonSearch } from "../../ui/pick";
import { toast } from "../../ui/toast";
import { ago, checksOf, courseHref, editable, fullDate, itemById, kinds, pageState, unitWritten, useCur } from "./shared";

const enc = encodeURIComponent;

function useReload() {
  const qc = useQueryClient();
  const { key } = useCur();
  return () => qc.invalidateQueries({ queryKey: [key] });
}

// --- Progress and documents -------------------------------------------------------

export function Progress() {
  const { data } = useCur();
  const reload = useReload();
  const [busy, setBusy] = useState("");
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const waiting = data.courses.filter((c: any) => pageState(data, c).key === "ready");
  const docs: [string, string, string][] = [
    ["guide", "Course guide and pathways", "Every course with its description, in order for each department."],
    ["sequence", "Unit plans", "Each course's units: what we cover, when and why."],
    ["themes", "Skills and themes across courses", "Every item on the shared lists, and the units that check it."],
    ["reviews", "Course review record", "Every course page's reviews by school year: who reviewed it, when, and what was sent back."],
  ];
  const lastRead = data.courses.map((c: any) => c.fetched_at).filter(Boolean).sort().pop();
  const skipped = (out: any) => (out.skipped.length ? ` Canvas wouldn't show ${out.skipped.join(", ")}.` : "");
  const run = async (which: string, path: string, done: (out: any) => string) => {
    setBusy(which); setMsg(null);
    try { const out = await api<any>(path, {}); await reload(); setMsg({ ok: true, text: done(out) }); }
    catch (e) { setMsg({ ok: false, text: (e as Error).message }); } finally { setBusy(""); }
  };
  // Fetched rather than linked: inside Canvas a plain download link can fail silently.
  const download = async (k: string) => {
    setBusy(`doc:${k}`);
    try {
      const resp = await fetch(`/api/curriculum/export/${k}?year=${enc(data.year)}`, { credentials: "same-origin" });
      if (!resp.ok) {
        let why = "";
        try { why = (await resp.json()).message || ""; } catch { /* not JSON */ }
        throw new Error(why || `Couldn't build the document (error ${resp.status}). Try again, or reload the page.`);
      }
      const name = ((resp.headers.get("Content-Disposition") || "").match(/filename="([^"]+)"/) || [])[1] || `${k}.html`;
      const url = URL.createObjectURL(await resp.blob());
      const a = document.createElement("a");
      a.href = url; a.download = name;
      document.body.append(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 60000);
      toast(`Downloaded ${name}. Open it from your downloads.`);
    } catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setBusy(""); }
  };
  return (
    <>
      {editable(data) ? <section className="sheet pad">
        <h3 className="sheet-h">{waiting.length ? `${plural(waiting.length, "course page")} to review` : "Nothing to review"}</h3>
        {waiting.length ? <ul className="plain review-list">{waiting.map((c: any) => <li key={c.key}><Link to={courseHref(c.key)}>{c.name}</Link>
          <span className="u-muted"> {[c.department, c.page.updated_by ? `marked ready by ${c.page.updated_by}` : "", c.page.updated_at ? ago(c.page.updated_at) : ""].filter(Boolean).join(", ")}</span></li>)}</ul>
          : <p className="u-muted">When a teacher marks their course page ready, it's listed here. Open it to mark it reviewed or send it back.</p>}
      </section> : null}
      <section className="sheet">
        <h3 className="sheet-h">Unit plans, {data.year}</h3>
        <div className="table-wrap"><table className="progress">
          <thead><tr>{["Department", "Courses", "Started", "Units written", "Ready for review", "Reviewed", "On department lists"].map((h, i) => <th key={h} scope="col" className={i ? "num" : undefined}>{h}</th>)}</tr></thead>
          <tbody>{data.departments.map((dept: string) => {
            const dc = data.courses.filter((c: any) => c.department === dept);
            const units = dc.flatMap((c: any) => c.page.units);
            const st = (k: string) => dc.filter((c: any) => pageState(data, c).key === k).length;
            return <tr key={dept}>
              <th scope="row"><Link to={`/curriculum/align/${enc(dept)}`}>{dept}</Link></th>
              <td className="num">{dc.length}</td>
              <td className="num">{dc.length - st("none")}</td>
              <td className="num">{units.length ? `${units.filter((u: any) => unitWritten(data, u)).length} of ${units.length}` : "–"}</td>
              <td className="num">{st("ready")}</td>
              <td className="num">{st("reviewed")}</td>
              <td className="num">{(data.lists.items || []).filter((i: any) => i.department === dept && !i.retired).length}</td>
            </tr>;
          })}</tbody>
        </table></div>
        <p className="pad fine">A unit counts as written when it has a title, a description and at least one item checked.</p>
      </section>
      <div className="split">
        <section className="sheet pad">
          <h3 className="sheet-h">Documents for the self-study</h3>
          <p className="u-muted">Built from Scope &amp; sequence as it is now. Each downloads as a web page you can open, print to PDF, or upload to Google Drive as a Doc.</p>
          <ul className="doc-list">{docs.map(([k, name, about]) => <li key={k}><div><strong>{name}</strong><span className="block muted">{about}</span></div>
            <Button busy={busy === `doc:${k}` && "Building…"} disabled={!!busy} onClick={() => download(k)}>Download</Button></li>)}</ul>
        </section>
        <section className="sheet pad">
          <h3 className="sheet-h">Canvas</h3>
          <p className="u-muted">{lastRead ? `Summatives last read ${ago(lastRead)}. They're read again automatically when teachers open Scope & sequence.` : "Not read yet."}</p>
          {editable(data) ? <>
            <div className="form-foot left">
              <Button busy={busy === "refresh" && "Reading Canvas…"} disabled={!!busy} onClick={() => run("refresh", "/api/curriculum/refresh", (out) => `Read ${plural(out.courses, "course")} from Canvas.${skipped(out)}`)}>
                {data.me.admin ? "Read every course from Canvas again" : "Read my courses from Canvas again"}</Button>
              <Button busy={busy === "older" && "Reading earlier years…"} disabled={!!busy} onClick={() => run("older", "/api/curriculum/earlier-years", (out) => `Read ${plural(out.courses, "earlier course")} with the same codes as this year's.${skipped(out)}`)}>Read earlier years of every course</Button>
            </div>
            {busy === "older" ? <p className="u-muted" role="status">This can take a minute.</p> : null}
            {msg ? <p className={msg.ok ? "status ok" : "status error"} role="status">{msg.text}</p> : null}
            <p className="u-muted">Earlier years: Canvas courses with the same codes from the last eight years, whoever taught them, so course pages can use their summatives as examples.</p>
          </> : null}
        </section>
      </div>
      <ReviewRecord />
    </>
  );
}

// Every course's reviews, year by year: how the program is looked at and refined over time.
function ReviewRecord() {
  const { data } = useCur();
  const q = useQuery<any>({ queryKey: ["/api/curriculum/reviews"] });
  const [only, setOnly] = useState(false);
  const head = <h3 className="sheet-h pad">Review record</h3>;
  if (q.isPending) return <section className="sheet">{head}<Loading /></section>;
  if (q.error) return <section className="sheet">{head}<Notice tone="error">{(q.error as Error).message}</Notice></section>;
  const d = q.data;
  const years: string[] = d.years.slice(0, 4);
  const recent = [data.year, years.find((y) => y < data.year) || ""];
  const rows = d.courses.filter((c: any) => !only || !c.last || !recent.includes(c.last.year));
  const cell = (yr: any, k: string) => {
    if (!yr) return <td key={k} className="muted">–</td>;
    const done = yr.reviews.filter((r: any) => r.outcome === "reviewed").pop();
    const back = yr.reviews.filter((r: any) => r.outcome === "sent_back").length;
    return <td key={k}>
      {done ? <span>Reviewed {fullDate(done.at)}{done.by ? `, ${done.by}` : ""}</span> : null}
      {back ? <span className="block muted">Sent back {back > 1 ? `${back} times` : "once"}</span> : null}
      {!done && !back ? <span className="muted">{({ draft: "Draft", ready: "Ready, not reviewed", reviewed: "Reviewed" } as any)[yr.status] || ""}</span> : null}
    </td>;
  };
  return (
    <section className="sheet">
      {head}
      <p className="pad u-muted">Who reviewed each course page and when, school year by school year, kept for good: a record of how the program is looked at and refined over time. Download it above as the course review record.</p>
      <label className="pad check" htmlFor="rrStale"><input type="checkbox" id="rrStale" checked={only} onChange={(e) => setOnly(e.target.checked)} /> Only courses not reviewed this year or last</label>
      <div className="table-wrap"><table className="progress review-record">
        <thead><tr>{["Department", "Course", "Last reviewed", ...years].map((h) => <th key={h} scope="col">{h}</th>)}</tr></thead>
        <tbody>{rows.length ? rows.map((c: any) => <tr key={c.key}>
          <td className="muted">{c.department}</td>
          <th scope="row"><Link to={courseHref(c.key)}>{c.name}</Link></th>
          <td>{c.last ? `${fullDate(c.last.at)}${c.last.by ? `, ${c.last.by}` : ""}` : "Never"}</td>
          {years.map((y) => cell(c.years[y], y))}
        </tr>) : <tr><td colSpan={3 + years.length} className="muted">Every course has been reviewed this year or last.</td></tr>}</tbody>
      </table></div>
    </section>
  );
}

// --- Shared lists (curriculum leads) -----------------------------------------------

function useSaveLists() {
  const reload = useReload();
  const [busy, setBusy] = useState(false);
  const save = async (body: any, ok = "Saved.") => {
    setBusy(true);
    try { await api("/api/curriculum/lists", body); await reload(); toast(ok); return true; }
    catch (e) { toast((e as Error).message, { kind: "error" }); return false; } finally { setBusy(false); }
  };
  return { save, busy };
}

export function Lists({ arg }: { arg: string }) {
  const { data } = useCur();
  const nav = useNavigate();
  const sub: [string, string][] = kinds(data).map((k): [string, string] => [k.id, k.name]).concat([["courses", "Courses"], ["setup", "Lists and labels"]]);
  const [a, b] = arg.split("/");
  const sec = sub.some(([k]) => k === a) ? a : sub[0][0];
  const kind = kinds(data).find((k) => k.id === sec);
  const depts = [""].concat(data.departments.filter((x: string) => x !== "Other"));
  const dept = kind?.per_department && depts.includes(b || "") ? b || "" : "";
  // Editors start again from what's saved whenever it changes (after a save, say).
  const ver = useMemo(() => hash(JSON.stringify([data.year, data.lists, data.allCourses.map((c: any) => [c.key, c.department, c.grades, c.order, c.hidden])])), [data]);
  return (
    <>
      <p className="lede">The lists everyone picks from, for {data.year}. Earlier years keep the lists they had.</p>
      <div className="chips">{sub.map(([k, label]) => <Link key={k} className="chip" to={`/curriculum/lists/${enc(k)}`} aria-current={k === sec ? "true" : undefined}>{label}</Link>)}</div>
      {kind ? <>
        {kind.per_department ? <label className="inline-pick" htmlFor="listdept">Whose list <select id="listdept" value={dept} onChange={(e) => nav(`/curriculum/lists/${enc(kind.id)}/${enc(e.target.value)}`)}>
          {depts.map((x) => <option key={x} value={x}>{x || "School-wide"}</option>)}</select></label> : null}
        <ItemsEditor key={`${kind.id}:${dept}:${ver}`} kind={kind} dept={kind.per_department ? dept : ""} />
        <Merge key={`m:${kind.id}:${ver}`} kind={kind} />
      </> : null}
      {sec === "courses" ? <><CourseSettings key={ver} /><Catalog /><Manual key={`man:${ver}`} /></> : null}
      {sec === "setup" ? <><Kinds key={`k:${ver}`} /><Labels key={`l:${ver}`} />
        <p className="fine">Who counts as a curriculum lead is set on the <a href="/settings#curriculum">Settings page</a>.</p></> : null}
    </>
  );
}

function hash(s: string) { let h = 0; for (let i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) | 0; return String(h); }

/** How many units check an item, and in which courses. */
function usageDetail(data: any, id: string) {
  let units = 0;
  const courses: string[] = [];
  for (const c of data.allCourses) {
    let here = 0;
    for (const u of c.page.units) for (const k of kinds(data)) if (checksOf(u, k.id).some((x) => x.id === id)) here += 1;
    if (here) { units += here; courses.push(c.name); }
  }
  return { units, courses };
}

// One list: rename, describe, add, retire or restore, remove when unused.
// Find and sort change only the view, until "Use this order" puts the sort on the list.
function ItemsEditor({ kind, dept }: { kind: any; dept: string }) {
  const { data } = useCur();
  const { save, busy } = useSaveLists();
  const mine = (i: any) => i.kind === kind.id && (!kind.per_department || (i.department || "") === dept);
  const [initial] = useState(() => (data.lists.items || []).filter(mine).map((x: any) => ({ ...x, _k: x.id || Math.random() })));
  const [rows, setRows] = useState<any[]>(initial);
  const [find, setFind] = useState("");
  const [sort, setSort] = useState("list");
  const [paste, setPaste] = useState<string | null>(null);
  const focusNew = useRef(false);
  const box = useRef<HTMLDivElement>(null);
  const strip = (rs: any[]) => JSON.stringify(rs.map(({ _k, ...r }) => r));
  const dirty = strip(rows) !== strip(initial);
  useUnsavedGuard(dirty);
  useEffect(() => {
    if (!focusNew.current) return;
    focusNew.current = false;
    const inputs = box.current?.querySelectorAll<HTMLInputElement>(".list-row:not(.retired) input[type=text]");
    if (inputs?.length) inputs[inputs.length - 2].focus();
  });
  const uses = useMemo(() => new Map(initial.filter((r: any) => r.id).map((r: any) => [r.id, usageDetail(data, r.id)])), [initial, data]);
  const usedBy = (r: any) => (r.id && uses.get(r.id)) || { units: 0, courses: [] as string[] };
  const byName = (x: any, y: any) => x.name.localeCompare(y.name, undefined, { sensitivity: "base", numeric: true });
  const sorted = (list: any[]) => {
    const s = list.slice();
    if (sort === "az") s.sort(byName);
    if (sort === "most") s.sort((x, y) => usedBy(y).units - usedBy(x).units || byName(x, y));
    if (sort === "unused") s.sort((x, y) => (usedBy(x).units ? 1 : 0) - (usedBy(y).units ? 1 : 0) || byName(x, y));
    return s;
  };
  const q = find.trim().toLowerCase();
  const shown = (r: any) => !q || !r.name.trim() || `${r.name} ${r.description || ""}`.toLowerCase().includes(q);
  const live = sorted(rows.filter((r) => !r.retired && shown(r))), retired = sorted(rows.filter((r) => r.retired && shown(r)));
  const all = rows.filter((r) => !r.retired);
  const unused = all.filter((r) => r.id && !usedBy(r).units).length;
  const change = (r: any, patch: any) => setRows(rows.map((x) => (x === r ? { ...x, ...patch } : x)));
  const blank = () => ({ id: "", kind: kind.id, department: kind.per_department ? dept : "", name: "", description: "", retired: false, _k: Math.random() });
  const rowEl = (r: any) => {
    const { units: used, courses } = usedBy(r);
    return (
      <div key={r._k} className={r.retired ? "list-row retired" : "list-row"}>
        <input type="text" value={r.name} title={r.name || undefined} aria-label="Name" placeholder="Name" maxLength={120} disabled={r.retired} onChange={(e) => change(r, { name: e.target.value })} />
        <input type="text" value={r.description || ""} aria-label="What it means" placeholder="What it means (optional)" maxLength={600} disabled={r.retired} onChange={(e) => change(r, { description: e.target.value })} />
        <span className="muted nowrap" title={courses.length ? courses.join(", ") : undefined}>{used ? `In ${plural(used, "unit")}` : r.id ? "Not used" : ""}</span>
        {r.retired ? <Button variant="quiet" onClick={() => change(r, { retired: false })}>Restore</Button>
          : used ? <Button variant="quiet" title="Keeps it on the units that use it; it can't be newly checked" onClick={() => change(r, { retired: true })}>Retire</Button>
            : <Button variant="quiet" onClick={() => setRows(rows.filter((x) => x !== r))}>Remove</Button>}
      </div>
    );
  };
  const label = kind.per_department ? `${dept ? `${dept} ` : "School-wide "}${kind.name.toLowerCase()}` : kind.name;
  return (
    <section className="sheet pad">
      <h3 className="sheet-h">{label}</h3>
      <p className="u-muted">Renaming keeps every unit that checked an item connected. Items in use can't be removed; retire them or merge them instead. Teachers see the list in list order.</p>
      {rows.length > 1 ? <div className="list-tools">
        <div className="search"><input type="search" placeholder="Find an item" aria-label="Find an item" value={find} onChange={(e) => setFind(e.target.value)} /></div>
        <select aria-label="Sort" value={sort} onChange={(e) => setSort(e.target.value)}>{[["list", "List order"], ["az", "A to Z"], ["most", "Most used first"], ["unused", "Not used first"]].map(([v, t]) => <option key={v} value={v}>{t}</option>)}</select>
        {sort !== "list" && !q ? <Button variant="quiet" title="Teachers see the list in this order. Save to keep it." onClick={() => {
          setRows(sorted(rows.filter((r) => !r.retired)).concat(rows.filter((r) => r.retired))); setSort("list"); toast("Order changed. Save to keep it.");
        }}>Use this order</Button> : null}
        <span className="muted">{[plural(all.length, "item"), unused ? `${unused} not used yet` : "", rows.length - all.length ? `${rows.length - all.length} retired` : ""].filter(Boolean).join(", ")}</span>
      </div> : null}
      <div className="list-rows" ref={box}>
        {live.map(rowEl)}
        {!live.length ? <p className="u-muted">{q ? "Nothing matches." : "Nothing on this list yet."}</p> : null}
        {retired.length ? <><p className="pick-group">Retired: still shown on units that checked them, but can't be newly checked</p>{retired.map(rowEl)}</> : null}
      </div>
      {paste !== null ? <div className="field paste">
        <label htmlFor={`paste-${kind.id}`}>Paste items, one per line</label>
        <p className="hint">Add what each means after a colon if you like. Items already on the list are skipped. Nothing is saved until you press Save.</p>
        <textarea id={`paste-${kind.id}`} rows={6} autoFocus value={paste} onChange={(e) => setPaste(e.target.value)} placeholder={"Close reading: Annotating a text for meaning and craft\nWriting an argument\n…"} />
        <p><Button onClick={() => {
          const have = new Set(rows.map((r) => r.name.trim().toLowerCase()));
          const add: any[] = [];
          for (const line of paste.split("\n")) {
            const clean = line.replace(/^\s*([-*•\u2022]|\d+[.)])\s*/, "").trim();
            if (!clean) continue;
            const at = clean.indexOf(":");
            const name = (at > 0 ? clean.slice(0, at) : clean).trim().slice(0, 120);
            if (!name || have.has(name.toLowerCase())) continue;
            have.add(name.toLowerCase());
            add.push({ ...blank(), name, description: at > 0 ? clean.slice(at + 1).trim().slice(0, 600) : "" });
          }
          setRows(rows.concat(add)); setPaste(null);
          toast(add.length ? `${plural(add.length, "item")} added. Save to keep them.` : "Nothing new to add.");
        }}>Add these to the list</Button></p>
      </div> : null}
      <div className="form-foot">
        <Button onClick={() => setPaste(paste === null ? "" : null)}>Paste a list</Button>
        <Button onClick={() => { setRows(rows.concat(blank())); setFind(""); setSort("list"); focusNew.current = true; }}>Add</Button>
        <Button variant="primary" busy={busy && "Saving…"} onClick={() => {
          const others = (data.lists.items || []).filter((i: any) => !mine(i));
          save({ items: others.concat(rows.filter((r) => r.name.trim()).map(({ _k, ...r }) => r)) });
        }}>Save</Button>
        {dirty ? <span className="u-muted u-small">Not saved yet</span> : null}
      </div>
    </section>
  );
}

// Merge: fold several items into one, across every unit this year.
function Merge({ kind }: { kind: any }) {
  const { data } = useCur();
  const reload = useReload();
  const confirm = useConfirm();
  const items = (data.lists.items || []).filter((i: any) => i.kind === kind.id);
  const [keep, setKeep] = useState<string>(items[0]?.id || "");
  const [chosen, setChosen] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState(false);
  if (items.length < 2) return null;
  const label = (i: any) => i.name + (i.department ? ` (${i.department})` : kind.per_department ? " (school-wide)" : "") + (i.retired ? " (retired)" : "");
  const keepItem = itemById(data, keep) || items[0];
  return (
    <details className="sheet pad merge">
      <summary className="sheet-h">Merge items</summary>
      <p className="u-muted">For when two items mean the same thing, like a department skill that's become a school-wide one. Units keep their sentences.</p>
      <div className="field"><label htmlFor="keep">Keep</label>
        <select id="keep" value={keepItem.id} onChange={(e) => { setKeep(e.target.value); const s = new Set(chosen); s.delete(e.target.value); setChosen(s); }}>{items.map((i: any) => <option key={i.id} value={i.id}>{label(i)}</option>)}</select></div>
      <p className="pick-group">Merge into it</p>
      <div className="link-grid">{items.filter((i: any) => i.id !== keepItem.id).map((i: any) => {
        const n = usageDetail(data, i.id).units;
        return <label key={i.id} className="check" htmlFor={`mg-${i.id}`}><input type="checkbox" id={`mg-${i.id}`} checked={chosen.has(i.id)} onChange={(e) => { const s = new Set(chosen); e.target.checked ? s.add(i.id) : s.delete(i.id); setChosen(s); }} /> {label(i)}{n ? `, ${plural(n, "unit")}` : ""}</label>;
      })}</div>
      <div className="form-foot"><Button variant="primary" busy={busy && "Merging…"} disabled={!chosen.size} onClick={async () => {
        const merge = [...chosen].filter((x) => x !== keepItem.id);
        const names = merge.map((x) => itemById(data, x).name).join(", ");
        if (!(await confirm({ title: `Merge into ${keepItem.name}?`, body: `Every unit this year that checked ${names} will check ${keepItem.name} instead, with their sentences combined. Earlier years aren't changed.`, yes: "Merge", no: "Cancel" }))) return;
        setBusy(true);
        try { const out = await api<any>("/api/curriculum/lists/merge", { keep: keepItem.id, merge }); await reload(); setChosen(new Set()); toast(`${out.message} ${plural(out.units, "unit")} updated.`); }
        catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setBusy(false); }
      }}>Merge</Button></div>
    </details>
  );
}

function CourseSettings() {
  const { data } = useCur();
  const { save, busy } = useSaveLists();
  const deptOptions = data.departments.filter((d: string) => d !== "Other");
  const rank = (d: string) => { const i = data.departments.indexOf(d); return i < 0 ? 99 : i; };
  const rows = data.allCourses.filter((c: any) => c.source !== "manual").slice().sort((x: any, y: any) => rank(x.department) - rank(y.department));
  const [initial] = useState(() => Object.fromEntries(rows.map((c: any) => [c.key, { department: c.department === "Other" ? "" : c.department, grades: c.grades, order: c.order, hidden: c.hidden }])));
  const [meta, setMeta] = useState<Record<string, any>>(initial);
  const dirty = JSON.stringify(meta) !== JSON.stringify(initial);
  useUnsavedGuard(dirty);
  const set = (k: string, patch: any) => setMeta({ ...meta, [k]: { ...meta[k], ...patch } });
  return (
    <section className="sheet">
      <h3 className="sheet-h">Courses from Canvas</h3>
      <p className="pad u-muted">Departments come from course codes; change one here if it's wrong. Order sets the sequence within a department (lower comes first). Hide test or duplicate courses.</p>
      <div className="table-wrap"><table className="course-settings">
        <thead><tr>{["Course", "Department", "Grades", "Order", "Hide"].map((h) => <th key={h} scope="col">{h}</th>)}</tr></thead>
        <tbody>{rows.map((c: any) => { const m = meta[c.key]; return (
          <tr key={c.key}>
            <th scope="row">{c.name}<span className="muted block">{c.code}</span></th>
            <td><select aria-label={`Department for ${c.name}`} value={m.department} onChange={(e) => set(c.key, { department: e.target.value })}><option value="">Other</option>{deptOptions.map((d: string) => <option key={d} value={d}>{d}</option>)}</select></td>
            <td><input type="text" className="short" value={m.grades || ""} placeholder="e.g. 9 or 11–12" aria-label={`Grades for ${c.name}`} onChange={(e) => set(c.key, { grades: e.target.value })} /></td>
            <td><input type="number" className="tiny" value={m.order == null ? "" : String(m.order)} aria-label={`Order of ${c.name}`} onChange={(e) => set(c.key, { order: e.target.value === "" ? null : Number(e.target.value) })} /></td>
            <td><input type="checkbox" checked={!!m.hidden} aria-label={`Hide ${c.name}`} onChange={(e) => set(c.key, { hidden: e.target.checked })} /></td>
          </tr>
        ); })}</tbody>
      </table></div>
      <div className="pad form-foot"><Button variant="primary" busy={busy && "Saving…"} onClick={() => save({ courses: meta })}>Save</Button>{dirty ? <span className="u-muted u-small">Not saved yet</span> : null}</div>
    </section>
  );
}

// Course descriptions pasted from the catalog. A course page with no description starts from it.
function Catalog() {
  const { data } = useCur();
  const reload = useReload();
  const confirm = useConfirm();
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [missed, setMissed] = useState<string[]>([]);
  const have = data.allCourses.filter((c: any) => c.catalog).length;
  const send = async (body: any) => {
    setBusy(true); setMissed([]);
    try {
      const out = await api<any>("/api/curriculum/catalog", body);
      if (body.clear) toast("Removed the catalog descriptions.");
      else { toast(`Matched ${plural(out.matched, "course")}. ${out.count} now have a catalog description.`); setText(""); setMissed(out.missed); }
      await reload();
    } catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setBusy(false); }
  };
  return (
    <section className="sheet pad">
      <h3 className="sheet-h">Course descriptions from the catalog</h3>
      <p className="u-muted">Paste the descriptions your school already publishes, one course per row: its code or name, then the description. Copy two columns from a spreadsheet, or paste a CSV export with Code, Name and Description columns. A course page without a description starts from this text, and the course guide shows it until the page has its own.</p>
      <label htmlFor="catalog" className="visually-hidden">Catalog descriptions</label>
      <textarea id="catalog" rows={6} value={text} onChange={(e) => setText(e.target.value)} placeholder={"Code or name [tab] Description\nMATH101\tAlgebra 1 builds…"} />
      {missed.length ? <p className="u-muted">No course matched: {missed.join("; ")}. Check the code or name against the list above.</p> : null}
      <div className="form-foot">
        <Button variant="primary" busy={busy && "Saving…"} disabled={!text.trim()} onClick={() => send({ text })}>Add descriptions</Button>
        {have ? <Button variant="quiet" disabled={busy} onClick={async () => { if (await confirm({ title: `Remove all ${have} catalog descriptions?`, body: "Course pages keep what they've saved.", yes: "Remove them", no: "Keep them", danger: true })) send({ clear: true }); }}>Remove all {have}</Button> : null}
      </div>
      {have ? <p className="fine u-muted">{have} course{have === 1 ? " has" : "s have"} a catalog description.</p> : null}
    </section>
  );
}

// Courses that aren't in Canvas.
function Manual() {
  const { data } = useCur();
  const { save, busy } = useSaveLists();
  const deptOptions = data.departments.filter((d: string) => d !== "Other");
  const [initial] = useState(() => (data.lists.manual || []).map((m: any) => ({ ...m, editors: (m.editors || []).filter((x: any) => x && x.id), _k: Math.random() })));
  const [rows, setRows] = useState<any[]>(initial);
  const strip = (rs: any[]) => rs.map(({ _k, ...r }) => r);
  const dirty = JSON.stringify(strip(rows)) !== JSON.stringify(strip(initial));
  useUnsavedGuard(dirty);
  const set = (m: any, patch: any) => setRows(rows.map((x) => (x === m ? { ...x, ...patch } : x)));
  const split = (s: string) => s.split(/[,\n]/).map((x) => x.trim()).filter(Boolean);
  return (
    <section className="sheet pad">
      <h3 className="sheet-h">Courses that aren't in Canvas</h3>
      <p className="u-muted">Intensives, art, PE, service learning, advisory: anything taught that Canvas doesn't list, so nothing is left out.</p>
      <div className="list-rows">
        {rows.map((m) => <div key={m._k} className="manual-row">
          <input type="text" value={m.name || ""} placeholder="Course name" aria-label="Course name" onChange={(e) => set(m, { name: e.target.value })} />
          <select aria-label="Department" value={m.department || ""} onChange={(e) => set(m, { department: e.target.value })}><option value="">Department…</option>{deptOptions.map((d: string) => <option key={d} value={d}>{d}</option>)}</select>
          <input type="text" className="short" value={m.grades || ""} placeholder="Grades" aria-label="Grades" onChange={(e) => set(m, { grades: e.target.value })} />
          <TeachersInput value={m.teachers || []} onChange={(t) => set(m, { teachers: t })} split={split} />
          <Button variant="quiet" onClick={() => setRows(rows.filter((x) => x !== m))}>Remove</Button>
          <details className="manual-editors">
            <summary>{m.editors.length ? `Who can edit (${m.editors.length})` : "Who can edit"}</summary>
            <ul className="people-chips">{m.editors.length ? m.editors.map((p: any) => <li key={p.id}>{p.name || `Canvas user ${p.id}`}
              <button className="chip-x" type="button" aria-label={`Remove ${p.name || p.id}`} onClick={() => set(m, { editors: m.editors.filter((x: any) => x.id !== p.id) })}>×</button></li>) : <li className="muted none">No one yet</li>}</ul>
            <PersonSearch endpoint="/api/people" listKey="people" label="Add someone" placeholder="Type a name" value={null}
              none="No one found. People who aren't Canvas admins appear here once they've opened Insights from Canvas."
              onChange={(p) => { if (p && !m.editors.some((x: any) => x.id === p.id)) set(m, { editors: m.editors.concat({ id: p.id, name: p.name }) }); }} />
          </details>
        </div>)}
        {!rows.length ? <p className="u-muted">None yet.</p> : null}
      </div>
      <div className="form-foot">
        <Button onClick={() => setRows(rows.concat({ name: "", department: "", grades: "", teachers: [], editors: [], _k: Math.random() }))}>Add a course</Button>
        <Button variant="primary" busy={busy && "Saving…"} onClick={() => save({ manual: strip(rows) })}>Save</Button>
        {dirty ? <span className="u-muted u-small">Not saved yet</span> : null}
      </div>
    </section>
  );
}

/** Teachers' names as typed, kept as written while typing. */
function TeachersInput({ value, onChange, split }: { value: string[]; onChange: (v: string[]) => void; split: (s: string) => string[] }) {
  const [text, setText] = useState(value.join(", "));
  return <input type="text" value={text} placeholder="Teachers' names" aria-label="Teachers" onChange={(e) => { setText(e.target.value); onChange(split(e.target.value)); }} />;
}

function Kinds() {
  const { data } = useCur();
  const nav = useNavigate();
  const { save, busy } = useSaveLists();
  const [rows, setRows] = useState<any[]>(() => kinds(data).map((k) => ({ ...k, _k: k.id })));
  const set = (k: any, patch: any) => setRows(rows.map((x) => (x === k ? { ...x, ...patch } : x)));
  return (
    <section className="sheet pad">
      <h3 className="sheet-h">Shared lists</h3>
      <p className="u-muted">Each list gets checkboxes on every unit, a vertical alignment grid and an across-departments view. Rename one at any time; units stay connected.</p>
      <div className="list-rows">{rows.map((k) => <div key={k._k} className="kind-row">
        <input type="text" value={k.name} aria-label="List name" placeholder="e.g. Outcomes" maxLength={60} onChange={(e) => set(k, { name: e.target.value })} />
        <label className="check"><input type="checkbox" checked={!!k.per_department} onChange={(e) => set(k, { per_department: e.target.checked })} /> Departments add their own items too</label>
        <Button variant="quiet" onClick={() => {
          if ((data.lists.items || []).some((x: any) => x.kind === k.id)) { toast(`“${k.name}” still has items. Remove or merge them first.`, { kind: "error" }); return; }
          setRows(rows.filter((x) => x !== k));
        }}>Remove</Button>
      </div>)}</div>
      <div className="form-foot">
        <Button onClick={() => setRows(rows.concat({ id: "", name: "", per_department: false, _k: Math.random() }))}>Add a list</Button>
        <Button variant="primary" busy={busy && "Saving…"} onClick={async () => { if (await save({ kinds: rows.filter((k) => k.name.trim()).map(({ _k, ...k }) => k) })) nav("/curriculum/lists/setup"); }}>Save</Button>
      </div>
    </section>
  );
}

function Labels() {
  const { data } = useCur();
  const { save, busy } = useSaveLists();
  const [label, setLabel] = useState(data.lists.big_idea_label);
  const [depts, setDepts] = useState((data.lists.extra_departments || []).join("\n"));
  return (
    <section className="sheet pad">
      <h3 className="sheet-h">Labels and departments</h3>
      <div className="field"><label htmlFor="biglabel">What units list</label>
        <p className="hint">Essential questions or enduring understandings. This renames the field everywhere and keeps what teachers wrote.</p>
        <select id="biglabel" value={label} onChange={(e) => setLabel(e.target.value)}>{data.big_idea_labels.map((l: string) => <option key={l} value={l}>{l}</option>)}</select></div>
      <div className="field"><label htmlFor="xdepts">More departments, one per line</label>
        <p className="hint">For courses outside the usual departments, such as Intensives or Arts. Departments that come from course codes are set on the Settings page.</p>
        <textarea id="xdepts" rows={3} value={depts} onChange={(e) => setDepts(e.target.value)} /></div>
      <div className="form-foot"><Button variant="primary" busy={busy && "Saving…"} onClick={() => save({ big_idea_label: label, departments: depts.split("\n").map((s: string) => s.trim()).filter(Boolean) })}>Save</Button></div>
    </section>
  );
}
