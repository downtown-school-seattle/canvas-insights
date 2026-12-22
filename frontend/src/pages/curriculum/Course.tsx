// A course's page in Scope & sequence: description, units, summatives,
// earlier years, comments and review; and the editor for writing it.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useReducer, useRef, useState } from "react";
import { Link } from "react-router";
import { api } from "../../lib/api";
import { useUnsavedGuard } from "../../lib/state";
import { Button, Loading, Notice, plural } from "../../ui/basics";
import { useConfirm } from "../../ui/overlay";
import { toast } from "../../ui/toast";
import { appName } from "../../lib/boot";
import {
  CLink, DocKind, DocLink, Pill, accessNote, ago, anyChecks, byKey, checkCount, checksOf, courseHref, editable, fullDate,
  gradeLabel, groupsFor, itemName, kinds, pageState, placeText, shortDate, uid, unitDoc, unitWritten, useCur,
} from "./shared";

export const OUTCOME: Record<string, string> = { reviewed: "Reviewed", sent_back: "Sent back", changed: "Changed after review" };
const enc = encodeURIComponent;
const courseApi = (key: string, rest = "") => `/api/curriculum/courses/${enc(key)}${rest}`;
const Back = () => <p className="back"><Link to="/curriculum">← Scope &amp; sequence</Link></p>;

export function CoursePage({ courseKey }: { courseKey: string }) {
  const { data } = useCur();
  const c = byKey(data, courseKey);
  const q = useQuery<any>({ queryKey: [courseApi(courseKey, `?year=${enc(data.year)}`)], enabled: !!c });
  const [editing, setEditing] = useState(false);
  useEffect(() => { if (c) document.title = `${c.name} · Scope & sequence · ${appName()}`; }, [c]);
  if (!c) return <><Back /><Notice tone="error">That course isn't in {data.year}'s scope &amp; sequence.</Notice></>;
  if (q.isPending) return <><Back /><Loading label={`Loading ${c.name}…`} /></>;
  if (q.error) return <><Back /><Notice tone="error">{(q.error as Error).message}</Notice></>;
  const detail = q.data;
  const earlierSums = (detail.earlier_years || []).flatMap((e: any) => e.summatives.map((s: any) => ({ ...s, from: e.year, by: e.teachers.join(", ") })));
  const cc = { ...c, earlierSums };
  return editing ? <Editor c={cc} detail={detail} done={() => setEditing(false)} /> : <CourseView c={cc} detail={detail} edit={() => setEditing(true)} />;
}

const allSums = (c: any): any[] => c.summatives.concat(c.earlierSums || []);

function CourseHead({ c, actions }: { c: any; actions?: React.ReactNode }) {
  const { data } = useCur();
  const meta = [c.code, c.department, gradeLabel(c.grades), c.teachers.join(", "), c.terms.join(", ")].filter(Boolean).join(", ");
  return (
    <header className="course-top">
      <div><Back /><h2 className="course-title">{c.name}</h2><p className="u-muted">{meta}</p></div>
      <div className="course-actions"><Pill state={pageState(data, c)} />{actions}</div>
    </header>
  );
}

function useRefresh() {
  const qc = useQueryClient();
  const { key } = useCur();
  return (courseKey?: string) => Promise.all([
    qc.invalidateQueries({ queryKey: [key] }),
    courseKey ? qc.invalidateQueries({ predicate: (x) => String(x.queryKey[0]).startsWith(courseApi(courseKey)) }) : null,
  ]);
}

function CourseView({ c, detail, edit }: { c: any; detail: any; edit: () => void }) {
  const { data } = useCur();
  const refresh = useRefresh();
  const [copying, setCopying] = useState(false);
  const actions = detail.can_edit ? <>
    {!c.page.units.length && detail.last_year?.units ? <Button busy={copying && "Copying…"} onClick={async () => {
      setCopying(true);
      try { await api(courseApi(c.key, "/copy"), {}); await refresh(c.key); toast(`Started from ${detail.last_year.year}.`); }
      catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setCopying(false); }
    }}>Start from {detail.last_year.year}</Button> : null}
    <Button variant="primary" onClick={edit}>{c.page.exists && c.page.units.length ? "Edit" : "Write this course's page"}</Button>
  </> : null;
  const shared = !c.page.private && (c.page.status === "ready" || c.page.status === "reviewed");
  return (
    <>
      <CourseHead c={c} actions={actions} />
      {!editable(data) ? <p className="note-bar">This is the {data.year} record. It can't be changed.</p> : null}
      {shared && data.me.lead && editable(data) ? <ReviewBox c={c} />
        : shared && c.page.status === "reviewed" && c.page.reviewed_by ? <p className="note-bar">Reviewed by {c.page.reviewed_by} {ago(c.page.reviewed_at)}.</p> : null}
      {c.page.private ? <>
        <div className="sheet pad empty-state"><p>This page is a draft. {c.department} teachers and curriculum leads can read it now; everyone else will see it once its teacher marks it ready for review.</p></div>
        {c.source !== "manual" ? <Summatives c={c} /> : null}
      </> : <>
        <div className="u-split cu-split"><div className="cu-main">
        <section className="sheet pad">
          <h3 className="sheet-h">Course description</h3>
          {c.page.description ? <p className="prose">{c.page.description}</p>
            : c.catalog ? <div><p className="prose">{c.catalog}</p><p className="fine u-muted">From the course catalog, until the course page has its own.</p></div>
              : <p className="u-muted">No description yet.</p>}
        </section>
        <section className="units">
          <h3 className="section-h">Units</h3>
          {!c.page.units.length ? <div className="sheet pad empty-state"><p>{detail.can_edit ? `No units yet. Write the page to add them: each unit gets a description, about how many class sessions, ${data.lists.big_idea_label.toLowerCase()}, example summatives, materials, and checks against the shared lists.` : "No units written yet."}</p></div> : null}
          {c.page.units.map((u: any, i: number) => <UnitCard key={u.id || i} c={c} u={u} i={i} />)}
        </section>
        {c.source !== "manual" ? <Summatives c={c} /> : null}
        </div><aside className="u-split-aside cu-aside">
        {c.code ? <EarlierYears c={c} detail={detail} /> : null}
        {detail.comments ? <Comments c={c} detail={detail} /> : null}
        {detail.review_record?.length ? (
          <details className="sheet pad history"><summary>Review history ({detail.review_record.length})</summary>
            <ul className="plain">{detail.review_record.map((r: any, i: number) => <li key={i}><span className="when">{fullDate(r.at)} ({r.year})</span> {OUTCOME[r.outcome]}{r.by ? ` by ${r.by}` : ""}{r.note ? <span className="u-muted">: “{r.note}”</span> : null}</li>)}</ul>
          </details>) : null}
        {detail.history.length ? (
          <details className="sheet pad history"><summary>Changes ({detail.history.length})</summary>
            <ul className="plain">{detail.history.map((h: any, i: number) => <li key={i}><span className="when">{ago(h.at)}</span> {h.by}: {h.what}</li>)}</ul>
          </details>) : null}
        </aside></div>
      </>}
    </>
  );
}

// For curriculum leads: mark a ready page reviewed, or send it back with what to change.
function ReviewBox({ c }: { c: any }) {
  const refresh = useRefresh();
  const reviewed = c.page.status === "reviewed";
  const [back, setBack] = useState(false);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState("");
  const noteRef = useRef<HTMLTextAreaElement>(null);
  useEffect(() => { if (back) noteRef.current?.focus(); }, [back]);
  const act = async (action: string) => {
    if (action === "send_back" && !note.trim()) { toast("Say what to change, so the teacher knows.", { kind: "error" }); noteRef.current?.focus(); return; }
    setBusy(action);
    try { await api(courseApi(c.key, "/review"), { action, comment: note }); await refresh(c.key); toast(action === "reviewed" ? "Marked reviewed." : "Sent back to the teacher."); }
    catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setBusy(""); }
  };
  return (
    <section className="sheet pad review-box">
      <h3 className="sheet-h">{reviewed ? "Reviewed" : "Ready for your review"}</h3>
      <p className="u-muted">{reviewed
        ? `Reviewed by ${c.page.reviewed_by} ${ago(c.page.reviewed_at)}. If its teacher changes the page, it comes back here for review.`
        : `Its teacher marked this page ready. Read it through, then mark it reviewed, or send it back with what to change. Sending it back makes it a draft again, seen only by ${c.department} and curriculum leads.`}</p>
      <div className="form-foot">
        {!reviewed ? <Button variant="primary" busy={busy === "reviewed" && "Saving…"} disabled={!!busy} onClick={() => act("reviewed")}>Mark reviewed</Button> : null}
        <Button disabled={!!busy} onClick={() => setBack(true)}>Send back to the teacher</Button>
      </div>
      {back ? <div className="send-back">
        <label htmlFor="sendBack">What to change</label>
        <textarea ref={noteRef} id="sendBack" rows={3} value={note} onChange={(e) => setNote(e.target.value)} placeholder="What should the teacher change? They'll see this as a comment on the page." />
        <div className="form-foot">
          <Button busy={busy === "send_back" && "Sending…"} disabled={!!busy} onClick={() => act("send_back")}>Send back</Button>
          <Button variant="quiet" onClick={() => setBack(false)}>Cancel</Button>
        </div>
      </div> : null}
    </section>
  );
}

// The same course code in earlier years, with whichever teacher.
function EarlierYears({ c, detail, open }: { c: any; detail: any; open?: boolean }) {
  const { data } = useCur();
  const refresh = useRefresh();
  const years = detail.earlier_years || [];
  const can = editable(data) && (detail.can_edit || data.me.lead);
  const [busy, setBusy] = useState(false);
  const [asked, setAsked] = useState<string>("");
  const [asking, setAsking] = useState(false);
  return (
    <details className="sheet pad earlier-wrap" open={open || undefined}>
      <summary className="sheet-h">Earlier years of {c.code || "this course"}{years.length ? ` (${years.length})` : ""}</summary>
      <p className="u-muted">Canvas courses with the same code from earlier years, whoever taught them. Their summatives can be a unit's examples.{data.me.lead ? "" : " You'll find the ones you taught; curriculum leads find every teacher's."}</p>
      {years.length ? (
        <ul className="plain earlier-years">{years.map((e: any) => (
          <li key={e.canvas_id || e.year}><details>
            <summary><strong>{e.year}</strong><span className="u-muted"> {[e.term, e.teachers.join(", "), plural(e.summatives.length, "summative")].filter(Boolean).join(", ")}</span></summary>
            <ul className="plain sums-mini">{e.summatives.map((s: any) => <li key={s.id}><CLink href={s.url}>{s.name}</CLink><span className="u-muted"> {data.types[s.type]}, {shortDate(s.due_at)}</span></li>)}</ul>
          </details></li>
        ))}</ul>
      ) : <p className="u-muted">{detail.earlier_read_at ? `No earlier Canvas courses with ${c.code || "this code"} were found.` : "Not looked for yet."}</p>}
      {can ? <div className="form-foot"><Button busy={busy && "Reading Canvas…"} onClick={async () => {
        setBusy(true);
        try { const out = await api<any>(courseApi(c.key, "/earlier-years"), {}); await refresh(c.key); toast(`Found ${plural(out.courses, "earlier course")}.`); }
        catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setBusy(false); }
      }}>{years.length ? "Look again in Canvas" : "Look for earlier years in Canvas"}</Button></div> : null}
      {years.length && editable(data) && detail.can_edit ? <div className="form-foot">
        <Button variant="quiet" busy={asking && "Asking…"} disabled={!!asked} onClick={async () => {
          setAsking(true);
          try {
            const out = await api<any>("/api/canvas/access/requests", { courses: years.map((e: any) => e.canvas_id), names: years.map((e: any) => e.year + (e.term ? `, ${e.term}` : "") + (e.teachers.length ? ` (${e.teachers.join(", ")})` : "")) });
            setAsked(out.already ? "Already asked. You'll find them in Canvas once someone gives access." : "Asked. Whoever looks after Canvas will give you access; the courses then show in Canvas, where you can look and copy from them.");
          } catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setAsking(false); }
        }}>Ask for access to these courses in Canvas</Button>
        {asked ? <span className="status ok" role="status">{asked}</span> : null}
      </div> : null}
    </details>
  );
}

function UnitCard({ c, u, i }: { c: any; u: any; i: number }) {
  const { data } = useCur();
  const title = u.title || `Unit ${i + 1}`;
  const blank = !u.description && !u.big_ideas && !anyChecks(data, u) && !(u.examples || []).length && !u.materials && !(u.documents || []).length;
  if (blank) return <article className="sheet unit"><div className="unit-head blank"><h4>{title}</h4><span className="u-muted">Not written yet</span></div></article>;
  const missing = (t: string) => <span className="u-muted">{t}</span>;
  const rows: [string, React.ReactNode][] = [];
  rows.push(["Description", u.description ? <p className="prose">{u.description}</p> : missing("Not written")]);
  rows.push([data.lists.big_idea_label, u.big_ideas ? <p className="prose">{u.big_ideas}</p> : missing("Not written")]);
  kinds(data).forEach((k, ki) => {
    const checked = checksOf(u, k.id).filter((s) => itemName(data, s.id));
    if (!checked.length && !k.per_department) return;
    rows.push([k.name, checked.length ? <ul className="noted">{checked.map((s) => <li key={s.id}><span className={ki === 0 ? "skill-chip" : "theme-chip"}>{itemName(data, s.id)}</span>{s.note ? ` ${s.note}` : <span className="u-muted"> No sentence yet</span>}</li>)}</ul> : missing("None checked")]);
  });
  const examples = (u.examples || []).map((id: any) => allSums(c).find((s) => s.id === id)).filter(Boolean);
  rows.push(["Example summatives", examples.length ? <ul className="plain">{examples.map((s: any) => <li key={s.id}><CLink href={s.url}>{s.name}</CLink><span className="u-muted"> {data.types[s.type]}, {s.from ? s.from + (s.by ? ` (${s.by})` : "") : shortDate(s.due_at)}</span></li>)}</ul> : missing("None chosen")]);
  rows.push(["Materials and texts", u.materials ? <p className="prose">{u.materials}</p> : missing("Not listed")]);
  if ((u.documents || []).length) rows.push(["Documents", <ul className="plain doc-list">{u.documents.map((d: any) => <li key={d.key}><DocLink d={d} /></li>)}</ul>]);
  const links = (u.links || []).map((k: string) => byKey(data, k)).filter(Boolean);
  if (links.length) rows.push(["Connects to", <p>{links.map((l: any, j: number) => <span key={l.key}>{j ? ", " : ""}<Link to={courseHref(l.key)}>{l.name}</Link></span>)}</p>]);
  return (
    <article className="sheet unit">
      <div className="unit-head"><h4>{title}</h4><span className="u-muted">{u.sessions ? `About ${plural(u.sessions, "class session")}` : ""}</span></div>
      <div className="u-rows">{rows.map(([label, v]) => <div key={label} className="u-row cu-urow"><div className="u-label">{label}</div><div className="u-val">{v}</div></div>)}</div>
    </article>
  );
}

function Summatives({ c, draft, startUnit, bump }: { c: any; draft?: any; startUnit?: (ids: any[]) => void; bump?: () => void }) {
  const { data } = useCur();
  const [picked, setPicked] = useState<Set<any>>(new Set());
  const exampleOf: Record<string, string[]> = {};
  for (const u of draft ? draft.units : c.page.units) for (const id of u.examples || []) (exampleOf[id] = exampleOf[id] || []).push(u.title || "untitled unit");
  return (
    <details className="sheet sums-wrap" open={draft ? true : undefined}>
      <summary className="sheet-h-row">
        <h3 className="sheet-h">{c.summatives.length ? `${plural(c.summatives.length, "summative")} in Canvas this year` : "Summatives in Canvas"}</h3>
        <span className="u-muted">{c.fetched_at ? `Read from Canvas ${ago(c.fetched_at)}` : ""}</span>
      </summary>
      {!c.summatives.length ? <p className="pad u-muted">No summatives in Canvas yet. Assignments count when their title has (S) or they're in a summative assignment group.</p> : <>
        {startUnit ? <p className="pad u-muted">A quick way to start: check the summatives that belong together, then start a unit with them as its examples.</p> : null}
        <div className="table-wrap"><table className="sums">
          <thead><tr>{startUnit ? <th scope="col"><span className="visually-hidden">Choose</span></th> : null}{["Summative", "Due", "Type", "Example in"].map((h) => <th key={h} scope="col">{h}</th>)}</tr></thead>
          <tbody>{c.summatives.map((s: any) => (
            <tr key={s.id}>
              {startUnit ? <td className="pick-cell"><input type="checkbox" aria-label={`Choose ${s.name}`} checked={picked.has(s.id)} onChange={(e) => { const n = new Set(picked); e.target.checked ? n.add(s.id) : n.delete(s.id); setPicked(n); }} /></td> : null}
              <td><CLink href={s.url}>{s.name}</CLink></td>
              <td className="when">{shortDate(s.due_at)}</td>
              <td>{draft ? <select aria-label={`Type of ${s.name}`} value={draft.types[String(s.id)] || s.type} onChange={(e) => { draft.types[String(s.id)] = e.target.value; bump?.(); }}>
                {Object.entries(data.types).map(([k, v]) => <option key={k} value={k}>{v as string}</option>)}</select> : data.types[s.type]}</td>
              <td className="u-muted">{(exampleOf[s.id] || []).join(", ")}</td>
            </tr>
          ))}</tbody>
        </table></div>
        {startUnit ? <div className="pad form-foot start-unit"><Button disabled={!picked.size} onClick={() => { startUnit([...picked]); setPicked(new Set()); }}>Start a unit with the checked summatives</Button></div> : null}
      </>}
    </details>
  );
}

function Comments({ c, detail }: { c: any; detail: any }) {
  const qc = useQueryClient();
  const { data } = useCur();
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  return (
    <section className="sheet pad">
      <h3 className="sheet-h">Department comments</h3>
      <p className="u-muted">Seen by {c.department} teachers and curriculum leads.</p>
      <ul className="comments">{detail.comments.length ? detail.comments.map((m: any, i: number) => <li key={i}><p className="c-meta"><strong>{m.by}</strong>, {ago(m.at)}</p><p className="prose">{m.text}</p></li>) : <li className="u-muted">No comments yet.</li>}</ul>
      {detail.can_comment ? <div className="comment-form">
        <label htmlFor="comment">Add a comment</label>
        <textarea id="comment" rows={3} value={text} onChange={(e) => setText(e.target.value)} placeholder="A question or suggestion about this course's sequence" />
        <div className="form-foot"><Button busy={busy && "Adding…"} disabled={!text.trim()} onClick={async () => {
          setBusy(true);
          try {
            const out = await api<any>(courseApi(c.key, "/comments"), { text });
            qc.setQueryData([courseApi(c.key, `?year=${enc(data.year)}`)], (old: any) => (old ? { ...old, comments: out.comments } : old));
            setText(""); toast("Comment added.");
          } catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setBusy(false); }
        }}>Add comment</Button></div>
      </div> : null}
    </section>
  );
}

// --- Editing a course page --------------------------------------------------------

function blankUnit(): any {
  return { id: uid(), title: "", sessions: "", description: "", big_ideas: "", checks: {}, examples: [], materials: "", links: [], documents: [] };
}

/** This course's documents from Canvas, read once while its page is being edited. */
function useDocs(c: any, enabled: boolean) {
  return useQuery<any>({ queryKey: [courseApi(c.key, "/documents")], enabled, staleTime: Infinity });
}

function Editor({ c, detail, done }: { c: any; detail: any; done: () => void }) {
  const { data } = useCur();
  const refresh = useRefresh();
  const confirm = useConfirm();
  // The draft is changed in place, as the classic page did; bump redraws.
  const [, bump] = useReducer((x: number) => x + 1, 0);
  const draft = useRef<any>(null);
  const start = useRef("");
  if (!draft.current) {
    draft.current = {
      description: c.page.description || c.catalog || "",
      status: c.page.status || "draft",
      types: { ...(detail.types || {}) },
      units: JSON.parse(JSON.stringify(c.page.units || [])).map((u: any, _i: number, all: any[]) => ({ checks: {}, examples: [], links: [], documents: [], ...u, _open: all.length === 1 || !unitWritten(data, u) })),
    };
    start.current = JSON.stringify(strip(draft.current));
  }
  const d = draft.current;
  const now = JSON.stringify(strip(d));
  const dirty = now !== start.current;
  useUnsavedGuard(dirty);
  // What's typed is kept in this browser, so a closed tab or a reloaded Canvas frame loses nothing.
  const slot = `insights:kept:cu-edit:${c.key}`;
  const [kept, setKept] = useState<{ draft: any; at: number } | null>(() => {
    try {
      const k = JSON.parse(localStorage.getItem(slot) || "null");
      return k && Date.now() - k.at < 7 * 86400000 && JSON.stringify(k.draft) !== start.current ? k : null;
    } catch { return null; }
  });
  useEffect(() => {
    if (kept) return;  // don't overwrite what's on offer until it's restored or discarded
    const t = setTimeout(() => { try { if (dirty) localStorage.setItem(slot, JSON.stringify({ draft: JSON.parse(now), at: Date.now() })); else localStorage.removeItem(slot); } catch { /* blocked */ } }, 600);
    return () => clearTimeout(t);
  }, [now, dirty, kept, slot]);
  const forget = () => { try { localStorage.removeItem(slot); } catch { /* blocked */ } };
  const [saving, setSaving] = useState(false);
  const [modules, setModules] = useState(false);
  const unitsBox = useRef<HTMLDivElement>(null);
  const focusLast = useRef(false);
  useEffect(() => {
    if (!focusLast.current) return;
    focusLast.current = false;
    const inputs = unitsBox.current?.querySelectorAll<HTMLInputElement>(".unit-title");
    const last = inputs?.[inputs.length - 1];
    if (last) { last.scrollIntoView({ block: "center" }); last.focus(); }
  });
  const addUnit = (extra: any = {}) => { d.units.push({ ...blankUnit(), _open: true, ...extra }); focusLast.current = true; bump(); };
  const save = async () => {
    setSaving(true);
    try {
      await api(courseApi(c.key), { description: d.description, status: d.status, types: d.types, units: strip(d).units });
      start.current = JSON.stringify(strip(d));
      forget();
      await refresh(c.key);
      toast("Saved.");
      done();
    } catch (e) { toast((e as Error).message, { kind: "error" }); setSaving(false); }
  };
  return (
    <>
      <CourseHead c={c} />
      {kept ? <div className="u-notice warn" role="status">
        <div>Changes to this page from {new Date(kept.at).toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" })} weren't saved. <Button size="small" variant="primary" onClick={() => {
          draft.current = { ...kept.draft, units: kept.draft.units.map((u: any) => ({ ...u, _open: true })) }; setKept(null); bump(); toast("Put back. Save to keep them.");
        }}>Put them back</Button> <Button size="small" variant="quiet" onClick={() => { forget(); setKept(null); }}>Discard them</Button></div>
      </div> : null}
      <p className="lede">Describe the course as it is taught now. Open a unit to write it; check items from the shared lists and add a sentence on how each shows up.</p>
      <section className="sheet"><div className="field desc-field">
        <label htmlFor="desc">Course description</label>
        <p className="hint">{!c.page.description && c.catalog
          ? "Filled in from the course catalog. Change it if the course is taught differently now; it's kept when you save. The course guide uses this text."
          : "What students study and why. If the course already has a description, paste it here. The course guide uses this text."}</p>
        <textarea id="desc" rows={6} value={d.description} onChange={(e) => { d.description = e.target.value; bump(); }} />
        {c.catalog && c.page.description && c.page.description.trim() !== c.catalog.trim() ? <p><Button variant="quiet" onClick={async () => {
          if (d.description.trim() && !(await confirm({ title: "Use the catalog description?", body: "This replaces the description here with the one from the course catalog. Nothing is saved until you choose Save.", yes: "Replace it", no: "Keep this one" }))) return;
          d.description = c.catalog; bump();
        }}>Use the catalog description</Button></p> : null}
      </div></section>
      <h3 className="section-h">Units</h3>
      <div className="unit-editors" ref={unitsBox}>
        {d.units.map((u: any, i: number) => <UnitEditor key={u.id} c={c} draft={d} u={u} i={i} bump={bump} />)}
        {!d.units.length ? <p className="u-muted">No units yet.</p> : null}
      </div>
      <p className="unit-adds">
        <Button onClick={() => addUnit()}>Add a unit</Button>
        {c.source !== "manual" ? <Button aria-expanded={modules} onClick={() => setModules(!modules)}>Start units from Canvas modules</Button> : null}
      </p>
      {modules ? <ModulesPanel c={c} draft={d} done={() => { setModules(false); bump(); unitsBox.current?.scrollIntoView({ block: "start" }); }} /> : null}
      {c.source !== "manual" ? <Summatives c={c} draft={d} bump={bump} startUnit={(ids) => addUnit({ examples: ids })} /> : null}
      {c.code ? <EarlierYears c={c} detail={detail} open={!(detail.earlier_years || []).length} /> : null}
      <div className="sheet ready-box">
        <label className="check" htmlFor="ready"><input type="checkbox" id="ready" checked={d.status === "ready" || d.status === "reviewed"} onChange={(e) => { d.status = e.target.checked ? "ready" : "draft"; bump(); }} /> Ready for review</label>
        <p className="hint">{c.page.status === "reviewed"
          ? "A curriculum lead has reviewed this page. If you change it, it goes back to them for review."
          : `While it's a draft, only ${c.department} teachers and curriculum leads can read this page. Mark it ready to share it with everyone and send it to the curriculum leads for review.`}</p>
      </div>
      <div className="save-bar">
        <Button variant="primary" busy={saving && "Saving…"} onClick={save}>Save</Button>
        <Button onClick={async () => { if (dirty && !(await confirm({ title: "Leave without saving?", body: "Your changes to this page aren't saved.", yes: "Leave without saving", no: "Keep editing", danger: true }))) return; start.current = JSON.stringify(strip(d)); forget(); done(); }}>Cancel</Button>
        {dirty ? <span className="u-muted u-small">Not saved yet</span> : null}
      </div>
    </>
  );
}

function strip(d: any) {
  return { ...d, units: d.units.map((u: any) => { const out = { ...u, sessions: u.sessions === "" ? null : u.sessions }; delete out._open; return out; }) };
}

// For teachers who organize Canvas by unit: tick the modules that are units, and each becomes one.
function ModulesPanel({ c, draft, done }: { c: any; draft: any; done: () => void }) {
  const q = useQuery<any>({ queryKey: [courseApi(c.key, "/modules")] });
  const docsQ = useDocs(c, true);
  const [srcId, setSrcId] = useState<string>("");
  const [picked, setPicked] = useState<Set<any> | null>(null);
  const known = useMemo(() => new Set(allSums(c).map((s) => s.id)), [c]);
  const head = <h3 className="sheet-h">Start units from Canvas modules</h3>;
  if (q.isPending || docsQ.isPending) return <section className="sheet pad modules-panel">{head}<Loading label="Reading modules from Canvas…" /></section>;
  if (q.error) return <section className="sheet pad modules-panel">{head}<Notice tone="error">{(q.error as Error).message}</Notice></section>;
  const out = q.data;
  const docs: any[] = docsQ.data?.documents || [];
  if (!out.sources.length) return <section className="sheet pad modules-panel">{head}<p className="u-muted">No modules found in this course's Canvas courses{out.skipped.length ? " that you can open" : ""}. Add units by hand instead.</p></section>;
  const src = out.sources.find((s: any) => String(s.canvas_id) === srcId) || out.sources[0];
  const chosen = picked || new Set(src.modules.filter((m: any) => m.unit_like).map((m: any) => m.id));
  const docsIn = (m: any) => docs.filter((d) => d.module_ids.indexOf(`${src.canvas_id}:${m.id}`) >= 0);
  return (
    <section className="sheet pad modules-panel">
      {head}
      <p className="u-muted">Tick the modules that are units. Each becomes a unit, in order, titled like the module, with the summatives inside it as examples and the Google documents linked in it as its documents. Empty modules, and ones named like weeks or resources, start unticked. Nothing changes in Canvas, and nothing is saved until you choose Save.</p>
      {out.sources.length > 1 ? <select aria-label="Which Canvas course" value={String(src.canvas_id)} onChange={(e) => { setSrcId(e.target.value); setPicked(null); }}>
        {out.sources.map((s: any) => <option key={s.canvas_id} value={String(s.canvas_id)}>{s.label}</option>)}</select> : <p className="u-muted">From {src.label}.</p>}
      <ul className="plain module-list">{src.modules.map((m: any) => {
        const n = m.summatives.filter((id: any) => known.has(id)).length, nd = docsIn(m).length;
        return <li key={m.id}><label className="check" htmlFor={`mod${m.id}`}>
          <input type="checkbox" id={`mod${m.id}`} checked={chosen.has(m.id)} onChange={(e) => { const s = new Set(chosen); e.target.checked ? s.add(m.id) : s.delete(m.id); setPicked(s); }} />
          <span>{m.name || "Untitled module"}<span className="u-muted"> {plural(m.items, "item")}{n ? `, ${plural(n, "summative")}` : ""}{nd ? `, ${plural(nd, "document")}` : ""}</span></span>
        </label></li>;
      })}</ul>
      {out.skipped.length ? <p className="u-muted small">Canvas wouldn't show you {out.skipped.join("; ")} (teachers can read only their own courses).</p> : null}
      <div className="form-foot"><Button variant="primary" disabled={!chosen.size} onClick={() => {
        const mods = src.modules.filter((m: any) => chosen.has(m.id));
        if (draft.units.length === 1 && !draft.units[0].title && !draft.units[0].description) draft.units = [];
        mods.forEach((m: any, i: number) => draft.units.push({ ...blankUnit(), title: m.name.replace(/^\s*unit\s*\d+\s*[:.\-\u2013\u2014]\s*/i, "") || m.name,
          examples: m.summatives.filter((id: any) => known.has(id)), documents: docsIn(m).map(unitDoc).slice(0, 40), _open: i === 0 }));
        toast(`Added ${plural(mods.length, "unit")}. Save to keep them.`);
        done();
      }}>{chosen.size ? `Add ${plural(chosen.size, "unit")}` : "Add units"}</Button></div>
    </section>
  );
}

function UnitEditor({ c, draft, u, i, bump }: { c: any; draft: any; u: any; i: number; bump: () => void }) {
  const { data } = useCur();
  const confirm = useConfirm();
  const id = (name: string) => `u${u.id}-${name}`;
  const set = (name: string, v: string) => { u[name] = v; bump(); };
  const field = (name: string, label: string, opts: { rows?: number; hint?: string; type?: string; className?: string; max?: string } = {}) => (
    <div className="field">
      <label htmlFor={id(name)}>{label}</label>
      {opts.hint ? <p className="hint">{opts.hint}</p> : null}
      {opts.rows ? <textarea id={id(name)} rows={opts.rows} value={u[name] ?? ""} onChange={(e) => set(name, e.target.value)} />
        : <input id={id(name)} type={opts.type || "text"} className={opts.className} value={u[name] == null ? "" : String(u[name])}
          {...(opts.type === "number" ? { min: "1", max: "200", inputMode: "numeric" as const } : { maxLength: 200 })} onChange={(e) => set(name, e.target.value)} />}
    </div>
  );
  const move = (dlt: number) => { const j = i + dlt; if (j < 0 || j >= draft.units.length) return; [draft.units[i], draft.units[j]] = [draft.units[j], draft.units[i]]; bump(); };
  const summary = [plural(checkCount(data, u), "item") + " checked", plural((u.examples || []).length, "example"),
    (u.documents || []).length ? plural(u.documents.length, "document") : "", u.sessions ? plural(Number(u.sessions), "session") : ""].filter(Boolean).join(", ");
  const toggleIn = (key: string, v: any, on: boolean) => { u[key] = on ? (u[key] || []).concat(v) : (u[key] || []).filter((x: any) => x !== v); bump(); };
  const exCheck = (s: any) => (
    <label key={s.id} className="check" htmlFor={id(`ex${s.id}`)}>
      <input type="checkbox" id={id(`ex${s.id}`)} checked={u.examples.includes(s.id)} onChange={(e) => toggleIn("examples", s.id, e.target.checked)} />
      <span>{s.name}<span className="u-muted"> {shortDate(s.due_at)}</span></span>
    </label>
  );
  const older: Record<string, any[]> = {};
  for (const s of c.earlierSums || []) { const k = s.from + (s.by ? ` (${s.by})` : ""); (older[k] = older[k] || []).push(s); }
  const olderKeys = Object.keys(older);
  const listBox = (k: any) => {
    u.checks[k.id] = u.checks[k.id] || [];
    const list = u.checks[k.id];
    const groups = groupsFor(data, k, c.department, new Set(list.map((x: any) => x.id))).filter((g) => g.items.length);
    return (
      <fieldset key={k.id} className="field picks">
        <legend>{k.name}</legend>
        <p className="hint">Check what this unit really develops, and say in one sentence how it shows up.</p>
        {groups.length ? groups.map((g) => <div key={g.label}>
          {k.per_department ? <p className="pick-group">{g.label}</p> : null}
          {g.items.map((item: any) => <NoteCheck key={item.id} list={list} item={item} bump={bump} />)}
        </div>) : <p className="u-muted">This list is empty. Curriculum leads add to it under Shared lists.</p>}
      </fieldset>
    );
  };
  const others = data.courses.filter((o: any) => o.key !== c.key);
  return (
    <details className="sheet unit-edit" open={u._open || undefined} onToggle={(e) => { u._open = (e.target as HTMLDetailsElement).open; }}>
      <summary className="unit-sum"><span className="unit-sum-title">Unit {i + 1}{u.title ? `: ${u.title}` : ""}</span><span className="u-muted">{summary}</span></summary>
      <div className="unit-body">
        <div className="form-grid two">
          {field("title", "Unit title", { className: "unit-title" })}
          {field("sessions", "About how many class sessions", { type: "number" })}
        </div>
        {field("description", "Description", { rows: 3, hint: "A few sentences: what students learn in this unit." })}
        {field("big_ideas", data.lists.big_idea_label, { rows: 2, hint: "One per line." })}
        {kinds(data).filter((k) => k.per_department).map(listBox)}
        <fieldset className="field picks">
          <legend>Example summatives</legend>
          {c.summatives.length ? <><p className="hint">Choose a few that show the unit. They don't have to be every summative.</p><div className="ex-grid">{c.summatives.map(exCheck)}</div></>
            : <p className="u-muted">{c.source === "manual" ? "This course isn't in Canvas; describe its assessments in the unit description." : "No summatives in Canvas yet."}</p>}
          {olderKeys.length ? <details className="ex-older" open={(u.examples || []).some((x: any) => (c.earlierSums || []).some((s: any) => s.id === x)) || !c.summatives.length || undefined}>
            <summary>From earlier years of this course ({olderKeys.length})</summary>
            {olderKeys.map((label) => <div key={label}><p className="hint">{label}</p><div className="ex-grid">{older[label].map(exCheck)}</div></div>)}
          </details> : null}
        </fieldset>
        {field("materials", "Materials and texts", { rows: 2 })}
        <DocsField c={c} u={u} bump={bump} />
        {kinds(data).filter((k) => !k.per_department).map(listBox)}
        <details className="field picks" open={u.links.length ? true : undefined}>
          <summary>Connections to other courses{u.links.length ? ` (${u.links.length})` : ""}</summary>
          <div className="link-grid">{others.map((o: any) => <label key={o.key} className="check" htmlFor={id(`ln-${o.key}`)}>
            <input type="checkbox" id={id(`ln-${o.key}`)} checked={u.links.includes(o.key)} onChange={(e) => toggleIn("links", o.key, e.target.checked)} /> {o.name}</label>)}</div>
        </details>
        <div className="row-actions">
          <Button variant="quiet" disabled={i === 0} onClick={() => move(-1)}>Move up</Button>
          <Button variant="quiet" disabled={i === draft.units.length - 1} onClick={() => move(1)}>Move down</Button>
          <Button variant="quiet" onClick={async () => {
            if ((u.title || u.description) && !(await confirm({ title: `Remove ${u.title || "this unit"}?`, body: "It comes off this page when you save. Until then, Cancel brings it back.", yes: "Remove unit", no: "Keep it" }))) return;
            draft.units.splice(i, 1); bump();
          }}>Remove unit</Button>
        </div>
      </div>
    </details>
  );
}

function NoteCheck({ list, item, bump }: { list: any[]; item: any; bump: () => void }) {
  const found = list.find((x) => x.id === item.id);
  const note = useRef<HTMLInputElement>(null);
  const [focus, setFocus] = useState(false);
  useEffect(() => { if (focus) { note.current?.focus(); setFocus(false); } }, [focus]);
  const cid = `pick-${item.id}-${useRef(uid()).current}`;
  return (
    <div className="pick">
      <label className="check" htmlFor={cid} title={item.description || undefined}>
        <input type="checkbox" id={cid} checked={!!found} onChange={(e) => {
          if (e.target.checked) { if (!found) list.push({ id: item.id, note: "" }); setFocus(true); }
          else { const j = list.findIndex((x) => x.id === item.id); if (j >= 0) list.splice(j, 1); }
          bump();
        }} /> {item.name}{item.retired ? " (retired)" : ""}
      </label>
      {found ? <input ref={note} type="text" className="pick-note" aria-label={`How ${item.name} shows up`} placeholder="How it shows up in this unit" maxLength={600}
        value={found.note || ""} onChange={(e) => { found.note = e.target.value; bump(); }} /> : null}
    </div>
  );
}

// A unit's documents: chosen from the Google documents linked in this course's Canvas (grouped by module), or pasted.
function DocsField({ c, u, bump }: { c: any; u: any; bump: () => void }) {
  const { data } = useCur();
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const docsQ = useDocs(c, open);
  const [url, setUrl] = useState("");
  const [name, setName] = useState("");
  const [bad, setBad] = useState("");
  const [again, setAgain] = useState(false);
  u.documents = u.documents || [];
  const has = (key: string) => u.documents.some((d: any) => d.key === key);
  const toggle = (d: any, on: boolean) => {
    if (on && !has(d.key)) u.documents.push(unitDoc(d));
    if (!on) u.documents = u.documents.filter((x: any) => x.key !== d.key);
    bump();
  };
  const tick = (d: any, extra?: React.ReactNode) => {
    const note = accessNote(d);
    const cid = `doc-${u.id}-${d.key}`;
    return (
      <div key={d.key} className="doc-pick">
        <label className="check" htmlFor={cid}><input type="checkbox" id={cid} checked={has(d.key)} onChange={(e) => toggle(d, e.target.checked)} /> <DocKind d={d} /> <span>{d.title || d.link_text || d.url}</span></label>
        <p className="doc-meta">
          {(d.places || []).slice(0, 2).map((p: any) => placeText(data.year, p)).join("; ")}
          {note ? <span className={note.warn ? "doc-warn" : ""}>{(d.places || []).length ? `, ${note.text}` : note.text}</span> : null}
          {d.also_in?.length ? `. Also in ${d.also_in.join(", ")}` : ""}
          {" "}<CLink href={d.url}>Open</CLink>
        </p>
        {extra}
      </div>
    );
  };
  const norm = (t: string) => (t || "").toLowerCase().replace(/^\s*unit\s*\d+\s*[:.\-\u2013\u2014]\s*/, "").replace(/[^a-z0-9]+/g, " ").trim();
  let picker: React.ReactNode = null;
  if (open) {
    if (docsQ.isPending) picker = <Loading label="Looking for documents linked in Canvas…" />;
    else if (docsQ.error) picker = <Notice tone="error">{(docsQ.error as Error).message}</Notice>;
    else {
      const out = docsQ.data;
      const docs: any[] = out.documents;
      const title = norm(u.title);
      const groups = new Map<string, any[]>();
      for (const d of docs) { const m = (d.places || []).find((p: any) => p.module); const nm = m ? m.module : "Not in a module"; if (!groups.has(nm)) groups.set(nm, []); groups.get(nm)!.push(d); }
      const match = (a: string) => !!(title && norm(a) && (norm(a).indexOf(title) >= 0 || title.indexOf(norm(a)) >= 0));
      const names = [...groups.keys()].sort((a, b) => (match(a) !== match(b) ? (match(a) ? -1 : 1) : (a === "Not in a module") !== (b === "Not in a module") ? (a === "Not in a module" ? 1 : -1) : 0));
      const againBtn = <div className="form-foot"><Button variant="quiet" busy={again && "Reading Canvas…"} onClick={async () => {
        setAgain(true);
        try { await api("/api/curriculum/refresh", {}); await qc.invalidateQueries({ queryKey: [courseApi(c.key, "/documents")] }); }
        catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setAgain(false); }
      }}>Look in Canvas again</Button></div>;
      picker = <>
        {out.problem ? <Notice tone="error">{out.problem}</Notice> : null}
        {out.skipped.length ? <p className="hint">Canvas wouldn't show this course's {out.skipped.join(" or ")}, so links there aren't listed. Ask an Insights admin to check the setup.</p> : null}
        {!docs.length ? <p className="u-muted">No Google Docs, Slides, Sheets, Forms or Drive folders are linked in this course's Canvas modules, assignments, pages or syllabus{out.fetched_at ? ` (read ${ago(out.fetched_at)})` : ""}. Paste a link below instead.</p> : <>
          {out.drive ? null : <p className="hint">Titles are the words of each link in Canvas.</p>}
          {names.map((nm, gi) => <details key={nm} className="doc-group" open={gi === 0 || groups.size === 1 || undefined}>
            <summary>{nm} ({groups.get(nm)!.length})</summary>
            {groups.get(nm)!.map((d) => tick(d, d.children?.length ? <details className="doc-children"><summary>In this folder ({d.children.length})</summary>{d.children.map((ch: any) => tick({ places: [], ...ch }))}</details> : null))}
          </details>)}
        </>}
        {againBtn}
      </>;
    }
  }
  const urlId = `u${u.id}-docurl`;
  return (
    <fieldset className="field picks docs-field">
      <legend>Documents</legend>
      <p className="hint">Handouts, slides, folders and other documents for this unit. Teachers and leads who read the page can open them if Drive lets them.</p>
      <ul className="plain doc-list">{u.documents.length ? u.documents.map((d: any) => <li key={d.key}><DocLink d={d} /> <Button variant="quiet" size="small" aria-label={`Remove ${d.title}`} onClick={() => toggle(d, false)}>Remove</Button></li>) : <li className="u-muted">None yet.</li>}</ul>
      <details className="doc-picker" open={open || undefined} onToggle={(e) => setOpen((e.target as HTMLDetailsElement).open)}>
        <summary>Choose from documents linked in Canvas{c.doc_count ? ` (${c.doc_count})` : ""}</summary>
        <div className="doc-picker-body">{picker}</div>
      </details>
      <div className="doc-paste">
        <label htmlFor={urlId}>Or paste a link</label>
        <div className="doc-paste-row">
          <input type="url" id={urlId} placeholder="https://…" maxLength={500} value={url} onChange={(e) => setUrl(e.target.value)} />
          <input type="text" aria-label="What it is" placeholder="What it is (optional)" maxLength={200} value={name} onChange={(e) => setName(e.target.value)} />
          <Button onClick={() => {
            const v = url.trim();
            if (!/^https:\/\/[^\s/]+\.[^\s]+$/.test(v)) { setBad("Paste a web address starting with https://"); document.getElementById(urlId)?.focus(); return; }
            if (!u.documents.some((d: any) => d.url === v)) u.documents.push({ key: `new:${v}`, url: v, title: name.trim() || v, kind: "link" });
            setUrl(""); setName(""); setBad(""); bump();
          }}>Add link</Button>
        </div>
        {bad ? <span className="status error" role="status">{bad}</span> : null}
      </div>
    </fieldset>
  );
}
