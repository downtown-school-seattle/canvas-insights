// Reviewers looking across: teachers, the whole faculty, who hasn't
// answered, every comment, and earlier terms from BigQuery.

import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { Link, useNavigate } from "react-router";
import { api } from "../../lib/api";
import { useStored } from "../../lib/state";
import { Button, Check, Labelled, Loading, Notice, SearchBox, Select, Sheet, TextArea, TextInput, cx, plural, Help } from "../../ui/basics";
import { Segmented } from "../../ui/pick";
import { DataTable, Hl } from "../../ui/table";
import { toast } from "../../ui/toast";
import { Bar, Results, ScaleKey, TermRun, TrendChart, heat, lastDay, useTimes, Head } from "./parts";
import { TermPick, useReviewTerm } from "./Review";

const fail = (e: unknown) => toast((e as Error).message, { kind: "error" });
const evalsKeys = (qc: ReturnType<typeof useQueryClient>) => qc.invalidateQueries({ predicate: (x) => String(x.queryKey[0]).startsWith("/api/evals") });

// --- Teachers -----------------------------------------------------------------------------

export function Teachers() {
  const q = useQuery<any>({ queryKey: ["/api/evals/review/teachers"] });
  return (
    <>
      <Head kicker="Course evaluations" title="Teachers" />
      {q.isPending ? <Loading /> : q.error ? <Notice tone="error">{(q.error as Error).message}</Notice> : !q.data.teachers.length ? <p className="u-muted">No evaluations yet.</p> : <>
        <p className="lede-quiet">Each teacher's average across every statement in their latest term, the change from the term before, and their last few terms (earliest first). Earlier terms come from BigQuery.</p>
        <ul className="teacher-cards">{q.data.teachers.map((t: any) => {
          const delta = t.latest_avg !== null && t.previous_avg !== null ? t.latest_avg - t.previous_avg : null;
          return (
            <li key={t.label}><Link to={`/evals/teacher/${encodeURIComponent(t.label)}`} className="tcard">
              <span className="tcard-name">{t.name || t.label}</span>
              <span className="tcard-sub">{t.latest}{t.courses.length ? `: ${t.courses.join(", ")}` : ""}</span>
              <span className="tcard-row">
                <span className="tcard-avg">{t.latest_avg !== null ? t.latest_avg.toFixed(1) : "–"}</span>
                {delta !== null ? <span className={`delta ${delta >= 0.05 ? "up" : delta <= -0.05 ? "down" : "same"}`}>{delta >= 0.05 ? "▲ " : delta <= -0.05 ? "▼ " : ""}{Math.abs(delta) < 0.05 ? "same as " : `${Math.abs(delta).toFixed(1)} from `}{t.previous}</span> : <span className="u-muted">first term</span>}
              </span>
              {t.trend.length > 1 ? <TermRun points={t.trend} /> : null}
              <span className="tcard-foot u-muted">{plural(t.latest_n, "response")} in {t.latest}{t.waiting ? `. ${plural(t.waiting, "course")} waiting for review` : ""}</span>
            </Link></li>
          );
        })}</ul>
      </>}
    </>
  );
}

function rowLink(r: any) { return r.source === "insights" ? `/evals/review/${r.id}` : `/evals/earlier/${r.id}`; }

/** Terms (or courses) as groups: a summary row for each, then its courses (or terms). */
function HeatTable({ d }: { d: any }) {
  const [group, setGroup] = useStored<"term" | "course">("ev-heat", "term");
  const groups = new Map<string, any[]>();
  for (const r of d.rows) { const k = group === "term" ? `${r.school_year} ${r.semester}` : r.course; if (!groups.has(k)) groups.set(k, []); groups.get(k)!.push(r); }
  const weighted = (rs: any[], pick: (r: any) => number | null) => { let s = 0, n = 0; rs.forEach((r) => { const v = pick(r); if (v !== null && v !== undefined && r.n) { s += v * r.n; n += r.n; } }); return n ? s / n : null; };
  const cell = (v: number | null, k: string, extra = "") => <td key={k} className={`num cell ${heat(v)}${extra}`}>{v !== null && v !== undefined ? v.toFixed(1) : "–"}</td>;
  const body: React.ReactNode[] = [];
  for (const [k, rs] of groups) {
    const earlier = rs.every((r) => r.source === "earlier");
    const n = rs.reduce((a, r) => a + r.n, 0);
    const solo = rs.length === 1 && group === "term" ? rs[0] : null;
    body.push(<tr key={`g${k}`} className="group">
      <th scope="rowgroup">{k}{earlier && group === "term" ? <span className="tag">earlier form</span> : null}{solo ? <> <Link to={rowLink(solo)} className="solo">{solo.course}</Link></> : null}</th>
      <td className="num">{rs.length > 1 ? `${n} in ${rs.length} ${group === "term" ? "courses" : "terms"}` : String(n)}</td>
      {d.sections.map((s: any) => cell(weighted(rs, (r) => r.sections[s.key]), s.key))}{cell(weighted(rs, (r) => r.overall), "o", " overall")}
    </tr>);
    if (!solo) for (const r of rs) body.push(<tr key={`r${k}${r.id}`} className={`sub ${r.source}`}>
      <th scope="row"><Link to={rowLink(r)}>{group === "term" ? r.course : `${r.school_year} ${r.semester}${r.source === "earlier" ? " (earlier form)" : ""}`}</Link></th>
      <td className="num">{r.n}{r.enrolled ? ` of ${r.enrolled}` : ""}</td>
      {d.sections.map((s: any) => cell(r.sections[s.key], s.key))}{cell(r.overall, "o", " overall")}
    </tr>);
  }
  return (
    <div className="heat-block u-stack">
      <Segmented small label="Group by" value={group} onChange={setGroup} options={[["term", "By term"], ["course", "By course"]]} />
      <div className="u-table-wrap"><table className="heat grouped">
        <thead><tr><th scope="col">{group === "term" ? "Term and course" : "Course and term"}</th><th scope="col" className="num">Responses</th>{d.sections.map((s: any) => <th key={s.key} scope="col" className="num">{s.title}</th>)}<th scope="col" className="num">Overall</th></tr></thead>
        <tbody>{body}</tbody>
      </table></div>
    </div>
  );
}

export function Teacher({ label }: { label: string }) {
  const q = useQuery<any>({ queryKey: [`/api/evals/review/teachers/${encodeURIComponent(label)}`] });
  const d = q.data;
  const trend = useMemo(() => {
    if (!d) return [];
    const by: Record<string, any[]> = {};
    d.rows.forEach((r: any) => { (by[`${r.school_year} ${r.semester}`] ||= []).push(r); });
    return Object.entries(by).map(([term, rs]) => { const n = rs.reduce((a, r) => a + (r.overall !== null ? r.n : 0), 0); return { term, avg: n ? rs.reduce((a, r) => a + (r.overall !== null ? r.overall * r.n : 0), 0) / n : null }; });
  }, [d]);
  return (
    <>
      <Head kicker="Course evaluations, every course and term" title={d ? d.name || d.label : "Loading…"} />
      <p className="ev-back"><Link to="/evals/teachers">← All teachers</Link></p>
      {q.isPending ? <Loading /> : q.error ? <Notice tone="error">{(q.error as Error).message}</Notice> : <>
        <Sheet title="Over time" hint="Average across every statement, each term (all courses that term together).">
          <div className="u-stack">
            <TrendChart points={trend} label="Average by term" />
            <p className="u-muted u-small">By section, out of 5. Shading: amber below 3.8, then lighter to darker blue up to 4.4 and above. Choose a course to see its responses.</p>
            <HeatTable d={d} />
          </div>
        </Sheet>
        {d.latest ? <>
          <h2 className="band-h">{d.latest.term}, all courses together</h2>
          <p className="lede-quiet">What {d.name || d.label} would see if every course were shared, combined: {d.latest.courses.map((c: any, i: number) => <span key={c.id}>{i ? ", " : ""}<Link to={`/evals/review/${c.id}`}>{c.name}</Link> ({c.n}{c.shared ? ", shared" : c.state === "closed" ? ", not shared yet" : `, ${c.state.replace("_", " ")}`})</span>)}.</p>
          <Results r={d.latest} />
        </> : null}
      </>}
    </>
  );
}

// --- The whole faculty --------------------------------------------------------------------

const DIMS = [["school_year", "School year"], ["semester", "Semester"], ["department", "Department"], ["teacher", "Teacher"], ["course", "Course"]] as const;
const GROUPS = [["department", "Department"], ["teacher", "Teacher"], ["course", "Course"], ["term", "Term"]] as const;
const termOf = (r: any) => `${r.school_year} ${r.semester}`;
const termKey = (t: string) => { const [y, s] = t.split(" "); return y + (({ Fall: 0, Spring: 1 } as Record<string, number>)[s] ?? 2); };
const sumCounts = (rows: any[], keys: string[], size: number) => { const out = Array(size).fill(0); rows.forEach((r) => keys.forEach((k) => (r.counts[k] || []).forEach((c: number, i: number) => { out[i] += c; }))); return out; };
const meanOf = (c: number[]) => { const n = c.reduce((a, b) => a + b, 0); return n ? c.reduce((a, x, i) => a + x * (i + 1), 0) / n : null; };
const agreeOf = (c: number[]) => { const n = c.reduce((a, b) => a + b, 0); return n ? (c[c.length - 1] + c[c.length - 2]) / n : null; };
const pct = (v: number | null) => (v === null ? "–" : `${Math.round(v * 100)}%`);

export function Faculty() {
  const q = useQuery<any>({ queryKey: ["/api/evals/review/faculty"], staleTime: 10 * 60_000 });
  const [f, setF] = useStored<Record<string, string>>("ev-fac-f", { school_year: "", semester: "", department: "", teacher: "", course: "" });
  const [group, setGroup] = useStored<string>("ev-fac-g", "department");
  const [sort, setSort] = useStored<string>("ev-fac-s", "low");
  const d = q.data;
  const head = <Head kicker="Course evaluations" title="Faculty" />;
  if (q.isPending) return <>{head}<Loading /></>;
  if (q.error) return <>{head}<Notice tone="error">{(q.error as Error).message}</Notice></>;
  if (!d.rows.length) return <>{head}<p className="u-muted">No results yet. Earlier terms appear once the nightly job has copied them from BigQuery.</p><CourseDepts /></>;
  const size = d.scale.length;
  const allKeys = d.sections.flatMap((s: any) => s.questions.map((x: any) => x.key));
  const rows = d.rows.filter((r: any) => DIMS.every(([k]) => !f[k] || r[k] === f[k]));
  const values = (k: string) => [...new Set(d.rows.filter((r: any) => DIMS.every(([o]) => o === k || !f[o] || r[o] === f[o])).map((r: any) => r[k]))].sort((a: any, b: any) => (k === "school_year" ? b.localeCompare(a) : String(a).localeCompare(String(b)))) as string[];
  const active = DIMS.filter(([k]) => f[k]);
  const filters = (
    <div className="u-stack">
      <div className="u-row ev-filters">{DIMS.map(([k, label]) => <Select key={k} auto aria-label={label} value={f[k]} onChange={(v) => setF({ ...f, [k]: v })} options={[["", `Every ${label.toLowerCase()}`], ...values(k).map((v) => [v, v] as [string, string])]} />)}</div>
      {active.length ? <div className="u-chips">{active.map(([k, label]) => <button key={k} type="button" className="fchip" aria-label={`Remove ${label}: ${f[k]}`} onClick={() => setF({ ...f, [k]: "" })}>{label}: <strong>{f[k]}</strong> ×</button>)}
        <Button variant="quiet" size="small" onClick={() => setF({ school_year: "", semester: "", department: "", teacher: "", course: "" })}>Clear all</Button></div> : null}
    </div>
  );
  if (!rows.length) return <>{head}{filters}<p className="u-muted">Nothing matches these filters.</p></>;
  const all = sumCounts(rows, allKeys, size);
  const responses = rows.reduce((a: number, r: any) => a + r.n, 0);
  const teachers = new Set(rows.map((r: any) => r.teacher)).size, courses = new Set(rows.map((r: any) => `${r.course}|${termOf(r)}`)).size;
  const terms = [...new Set(rows.map(termOf))].sort((a: any, b: any) => termKey(a).localeCompare(termKey(b))) as string[];
  const trend = terms.map((t) => ({ term: t, avg: meanOf(sumCounts(rows.filter((r: any) => termOf(r) === t), allKeys, size)) }));
  const groupKey = (r: any) => (group === "term" ? termOf(r) : r[group]);
  const gm = new Map<string, any[]>();
  rows.forEach((r: any) => { const k = groupKey(r); if (!gm.has(k)) gm.set(k, []); gm.get(k)!.push(r); });
  const list = [...gm.entries()].map(([k, rs]) => ({ k, rs, n: rs.reduce((a, r) => a + r.n, 0), overall: meanOf(sumCounts(rs, allKeys, size)) }));
  if (group === "term") list.sort((a, b) => termKey(b.k).localeCompare(termKey(a.k)));
  else if (sort === "low") list.sort((a, b) => (a.overall ?? 9) - (b.overall ?? 9));
  else if (sort === "high") list.sort((a, b) => (b.overall ?? 0) - (a.overall ?? 0));
  else list.sort((a, b) => String(a.k).localeCompare(String(b.k)));
  const drill = (k: string) => {
    const nf = { ...f };
    if (group === "term") { const [y, sem] = k.split(" "); nf.school_year = y; nf.semester = sem; } else nf[group] = k;
    setF(nf);
    setGroup(({ department: "teacher", teacher: "course", course: "term", term: "teacher" } as Record<string, string>)[group]);
    window.scrollTo(0, 0);
  };
  const stmts = d.sections.flatMap((s: any) => s.questions.map((x: any) => { const c = sumCounts(rows, [x.key], size); return { s: s.title, q: x.text, c, agree: agreeOf(c), mean: meanOf(c) }; }))
    .filter((x: any) => x.agree !== null).sort((a: any, b: any) => a.mean - b.mean);
  const stmtList = (items: any[]) => <ul className="qs">{items.map((x, i) => <li key={i}><span className="q-text">{x.q}<span className="q-sec"> {x.s}</span></span><Bar counts={x.c} scale={d.scale} label={x.q} /><span className="q-mean" title={`${pct(x.agree)} agree`}>{x.mean.toFixed(1)}</span></li>)}</ul>;
  return (
    <>
      {head}
      <p className="lede-quiet"><Help text={`How the faculty does, all together. Narrow it with the menus, or choose a row in the breakdown to look inside it. Earlier terms come from BigQuery; this year's from Insights. Comparisons by student groups (grade, learning support and so on) stay in BigQuery, which has the names.`} /></p>
      {filters}
      <Sheet className="fac-head">
        <p className="fac-scope">{active.length ? active.map(([k]) => f[k]).join(", ") : "Every teacher, course and term"}</p>
        <div className="fac-stats">
          <div><span className="big">{meanOf(all)!.toFixed(2)}</span><span className="lbl">average out of {size}</span></div>
          <div><span className="big">{pct(agreeOf(all))}</span><span className="lbl">of answers Agree or Strongly agree</span></div>
          <div><span className="big">{responses.toLocaleString()}</span><span className="lbl">responses</span></div>
          <div><span className="big">{teachers}</span><span className="lbl">{plural(teachers, "teacher").replace(/^\d+ /, "")}, {plural(courses, "course-term")}</span></div>
        </div>
      </Sheet>
      {terms.length > 1 ? <Sheet title="Over time" hint="Average across every statement, each term, for this selection."><TrendChart points={trend} label="Faculty average by term" /></Sheet> : null}
      <Sheet title={<span className="ev-h-row"><span>By section</span><ScaleKey scale={d.scale} /></span>}>
        <ol className="glance">{d.sections.map((s: any) => { const c = sumCounts(rows, s.questions.map((x: any) => x.key), size); const m = meanOf(c);
          return <li key={s.key}><span className="glance-name">{s.title}</span><Bar counts={c} scale={d.scale} label={s.title} /><span className="glance-mean" title={`${pct(agreeOf(c))} agree`}>{m !== null ? m.toFixed(2) : "–"}</span></li>; })}</ol>
      </Sheet>
      <Sheet title="Breakdown" hint={`Choose a row to look inside it.${group === "department" ? " Departments come from course codes (Settings, Scope & sequence), or from Course departments below for courses without a code, like earlier terms from the form used before Insights." : ""}`}>
        <div className="u-stack">
          <div className="u-row">
            <Segmented small label="Break down by" value={group} onChange={setGroup} options={GROUPS} />
            <Select auto aria-label="Sort" value={sort} onChange={setSort} disabled={group === "term"} options={[["low", "Lowest first"], ["high", "Highest first"], ["name", "A to Z"]]} />
          </div>
          <div className="u-table-wrap"><table className="heat grouped fac">
            <thead><tr><th scope="col">{GROUPS.find((g) => g[0] === group)![1]}</th><th scope="col" className="num">Responses</th>{d.sections.map((s: any) => <th key={s.key} scope="col" className="num">{s.title}</th>)}<th scope="col" className="num">Overall</th></tr></thead>
            <tbody>{list.map((g) => (
              <tr key={g.k} className="click" tabIndex={0} onClick={() => drill(g.k)} onKeyDown={(e) => { if (e.key === "Enter") drill(g.k); }}>
                <th scope="row"><span className="drill">{g.k || "Not set"}</span></th>
                <td className="num">{g.n}</td>
                {d.sections.map((s: any) => { const v = meanOf(sumCounts(g.rs, s.questions.map((x: any) => x.key), size)); return <td key={s.key} className={`num cell ${heat(v)}`}>{v !== null ? v.toFixed(1) : "–"}</td>; })}
                <td className={`num cell overall ${heat(g.overall)}`}>{g.overall !== null ? g.overall.toFixed(1) : "–"}</td>
              </tr>
            ))}</tbody>
          </table></div>
        </div>
      </Sheet>
      <Sheet className="two-up">
        <div><h2 className="u-sheet-h ev-inline-h">Most room to grow</h2><p className="u-muted">The statements with the lowest averages in this selection.</p>{stmtList(stmts.slice(0, 5))}</div>
        <div><h2 className="u-sheet-h ev-inline-h">Strongest</h2><p className="u-muted">The highest averages.</p>{stmtList(stmts.slice(-5).reverse())}</div>
      </Sheet>
      <CourseDepts />
    </>
  );
}

// Earlier terms imported from BigQuery may have only course names, so reviewers put each name in a department once.
function CourseDepts() {
  const [open, setOpen] = useStored("ev-depts-open", false);
  const qc = useQueryClient();
  const q = useQuery<any>({ queryKey: ["/api/evals/review/course-departments"], enabled: open });
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [bulk, setBulk] = useState("");
  const save = async (courses: string[], department: string) => {
    try { await api("/api/evals/review/course-departments", { courses, department }); await qc.invalidateQueries({ queryKey: ["/api/evals/review/course-departments"] }); await qc.invalidateQueries({ queryKey: ["/api/evals/review/faculty"] }); toast("Saved."); setPicked(new Set()); }
    catch (e) { fail(e); }
  };
  const unset = q.data ? q.data.courses.filter((c: any) => !c.department).length : null;
  return (
    <details className="u-sheet ev-details course-depts" open={open} onToggle={(e) => setOpen((e.target as HTMLDetailsElement).open)}>
      <summary className="u-sheet-h">Course departments{unset === null ? "" : unset ? ` (${unset} not set)` : " (all set)"}</summary>
      <div className="u-sheet-body">{!open ? null : q.isPending ? <Loading /> : q.error ? <Notice tone="error">{(q.error as Error).message}</Notice> : (
        <div className="u-stack">
          <p className="u-muted">Results from the form used before Insights may have only the course's name, so their department can't come from a course code. Type or pick a department for each course name (it's remembered for every term), or tick several and set them together. A department chosen here also overrides the code's. Clear the box to go back to the code's department.</p>
          <datalist id="deptNames">{q.data.departments.map((n: string) => <option key={n} value={n} />)}</datalist>
          <div className="u-row">
            <TextInput list="deptNames" placeholder="Department" aria-label="Department for the ticked courses" value={bulk} onChange={setBulk} style={{ width: 220 }} />
            <Button disabled={!picked.size || !bulk.trim()} onClick={() => save([...picked], bulk.trim())}>{picked.size ? `Put ${plural(picked.size, "course")} in it` : "Put ticked courses in it"}</Button>
          </div>
          <div className="u-table-wrap"><table className="u-table names-t">
            <thead><tr><th scope="col"><span className="u-hide">Tick</span></th><th scope="col">Course name</th><th scope="col">Where</th><th scope="col">Department</th></tr></thead>
            <tbody>{q.data.courses.map((c: any) => (
              <tr key={c.course}>
                <td><input type="checkbox" aria-label={`Tick ${c.course}`} checked={picked.has(c.course)} onChange={(e) => { const n = new Set(picked); if (e.target.checked) n.add(c.course); else n.delete(c.course); setPicked(n); }} /></td>
                <th scope="row">{c.course}</th>
                <td className="u-muted u-small">{[c.earlier ? "earlier terms" : "", c.now ? "this year" : ""].filter(Boolean).join(", ")}, {plural(c.responses, "response")}</td>
                <td><DeptInput c={c} onSave={(v) => save([c.course], v)} /></td>
              </tr>
            ))}</tbody>
          </table></div>
        </div>
      )}</div>
    </details>
  );
}

function DeptInput({ c, onSave }: { c: any; onSave: (v: string) => void }) {
  const [v, setV] = useState(c.chosen || "");
  return <span className="u-row"><TextInput list="deptNames" value={v} placeholder={c.from_code || "Not set"} aria-label={`Department for ${c.course}`} onChange={setV}
    onBlur={() => { if (v.trim() !== (c.chosen || "")) onSave(v.trim()); }} style={{ width: 200 }} />{c.from_code && !c.chosen ? <span className="u-muted u-small">from its code</span> : null}</span>;
}

// --- Who hasn't answered --------------------------------------------------------------------

export function Missing({ base }: { base: any }) {
  const [term, setTerm] = useReviewTerm(base);
  const qc = useQueryClient();
  const key = `/api/evals/review/missing?term=${encodeURIComponent(term)}`;
  const q = useQuery<any>({ queryKey: [key], enabled: !!term, placeholderData: keepPreviousData });
  const [by, setBy] = useStored<"student" | "course">("ev-miss-by", "student");
  const [openOnly, setOpenOnly] = useStored("ev-miss-open", false);
  const { time, when } = useTimes(base);
  const head = <Head kicker="Course evaluations" title="Not done yet" actions={<TermPick base={base} value={term} onChange={setTerm} />} />;
  if (!term) return <>{head}<p className="u-muted">No term has started yet.</p></>;
  if (q.isPending) return <>{head}<Loading /></>;
  if (q.error) return <>{head}<Notice tone="error">{(q.error as Error).message}</Notice></>;
  const d = q.data;
  const courses = d.courses.filter((c: any) => !openOnly || c.state === "open");
  const students = new Map<string, any>();
  courses.forEach((c: any) => c.missing.forEach((p: any) => { if (!students.has(p.id)) students.set(p.id, { ...p, courses: [] }); students.get(p.id).courses.push(c); }));
  const list = [...students.values()].sort((a, b) => (a.sortable || a.name).localeCompare(b.sortable || b.name));
  const emails = list.map((p) => p.email).filter(Boolean);
  const total = courses.reduce((a: number, c: any) => a + c.enrolled, 0), answered = courses.reduce((a: number, c: any) => a + c.answered, 0);
  const chip = (c: any) => <span className={`pill ${c.state === "open" ? "ok" : c.state === "scheduled" ? "waiting" : "none"}`}>{c.state === "open" ? `open until ${time(c.closes_at)}` : c.state === "scheduled" ? `opens ${when(c.opens_at)}`
    : d.catchup_until && c.missing.some((p: any) => p.makeup) ? `closed, make-up open${c.shared ? " (results shared)" : ""}` : c.shared ? "closed, results shared" : "closed"}</span>;
  return (
    <>
      {head}
      <p className="lede-quiet"><strong>{answered} of {total}</strong> responses in {plural(courses.length, "course")} opened so far. {plural(list.length, "student")} still to answer at least one. Students who missed it in class can finish during a make-up period, without teachers reopening anything.</p>
      <Makeup d={d} term={term} when={when} refresh={() => qc.invalidateQueries({ queryKey: [key] })} />
      <div className="u-row ev-filters">
        <Segmented small label="Show" value={by} onChange={setBy} options={[["student", "By student"], ["course", "By course"]]} />
        <Check checked={openOnly} onChange={setOpenOnly}>Only courses open right now</Check>
        <Button disabled={!emails.length} onClick={async () => { try { await navigator.clipboard.writeText(emails.join(", ")); toast(`Copied ${plural(emails.length, "email address", "email addresses")}.`); } catch { fail(new Error("Your browser blocked copying.")); } }}>Copy {plural(emails.length, "email address", "email addresses")}</Button>
      </div>
      {!courses.length ? <p className="u-muted">{openOnly ? "No course is open right now." : "No course has been opened yet this term."}</p>
        : by === "student" ? (list.length ? <Sheet flush>
          <DataTable id="ev-missing" rows={list} rowKey={(p: any) => String(p.id)} noun={["student", "students"]} findText={(p: any) => `${p.name} ${p.courses.map((c: any) => c.course).join(" ")}`} findLabel="Find a student or course"
            columns={[
              { key: "n", label: "Student", rowHeader: true, sort: (p: any) => p.sortable || p.name, render: (p: any) => <Hl>{p.name}</Hl> },
              { key: "e", label: "Email", render: (p: any) => <span className="mono-ish">{p.email}</span> },
              { key: "c", label: "Not done", sort: (p: any) => p.courses.length, render: (p: any) => <ul className="miss-courses">{p.courses.map((c: any) => <li key={c.window || c.course}>{c.course}, {c.teacher} {chip(c)}</li>)}</ul> },
            ]} />
        </Sheet> : <p className="u-muted">Everyone has answered.</p>)
        : courses.map((c: any) => (
          <Sheet key={c.window || c.course} title={<span className="ev-h-row"><span>{c.course}, {c.teacher}</span>{chip(c)}</span>} hint={`${c.answered} of ${c.enrolled} answered`}>
            {c.missing.length ? <ul className="miss-names">{c.missing.map((p: any) => <li key={p.id} title={p.email}>{p.name}</li>)}</ul> : <p>Everyone has answered.</p>}
          </Sheet>
        ))}
      {d.no_roster.length ? <p className="u-muted">No class list for: {d.no_roster.join(", ")}. Canvas didn't list its students for whoever opened it; opening it again (by its teacher) fixes that.</p> : null}
      <p className="u-muted u-small">Who hasn't answered says nothing about what anyone answered. Teachers don't see this list.</p>
    </>
  );
}

function Makeup({ d, term, when, refresh }: { d: any; term: string; when: (iso?: string) => string; refresh: () => void }) {
  const toDay = (t: number) => { const x = new Date(t); return `${x.getFullYear()}-${String(x.getMonth() + 1).padStart(2, "0")}-${String(x.getDate()).padStart(2, "0")}`; };
  const [day, setDay] = useState(d.catchup_until ? toDay(Date.parse(d.catchup_until) - 60000) : toDay(Date.now() + 7 * 864e5));
  const [busy, setBusy] = useState("");
  if (!d.term_open) return null;
  const owed = new Set<string>();
  d.courses.forEach((c: any) => c.missing.forEach((p: any) => { if (p.makeup) owed.add(p.id); }));
  const told = new Set(d.reminded_ids || []);
  const fresh = [...owed].filter((id) => !told.has(id));
  const run = async (k: string, path: string, body: object, done?: (o: any) => string) => {
    setBusy(k);
    try { const o = await api<any>(path, body); if (done) toast(done(o)); refresh(); } catch (e) { fail(e); } finally { setBusy(""); }
  };
  const catchup = (until: string, done: string) => run("catchup", `/api/evals/terms/${term}/catchup`, { until }, () => done);
  if (!d.catchup_until) return (
    <Sheet tone="setup" className="makeup" title="Make-up period" hint="Missed it in class? Let students answer closed courses on their own, from Insights, until a day you choose. Only students who were on the class list when it was opened, and haven't answered, can. Teachers don't have to do anything. Answers made up after you've shared a course's results join them; the teacher can't tell who answered late or when.">
      <div className="u-row"><label className="u-row u-small">Until the end of <TextInput type="date" value={day} onChange={setDay} style={{ width: 160 }} /></label>
        <Button variant="primary" busy={busy === "catchup" && "Starting…"} onClick={() => catchup(day, "Make-up period started.")}>Start make-up</Button></div>
    </Sheet>
  );
  const remind = (onlyNew: boolean) => run(onlyNew ? "new" : "all", `/api/evals/terms/${term}/remind`, { only_new: onlyNew }, (r) => `Sent to ${plural(r.sent, "student")}.`);
  return (
    <Sheet className="makeup is-on" title={`Make-up open until the end of ${lastDay(d.catchup_until)}`}
      hint={`${plural(owed.size, "student")} can make up at least one course now: it's on their Home page and under Course evaluations. Each course that closes before the last day joins in by itself, for the students who missed it.${told.size ? ` ${plural(fresh.length, "of them hasn't", "of them haven't")} been messaged yet.` : ""}`}>
      <div className="u-stack">
        <div className="u-row">
          {told.size ? <>
            <Button variant="primary" disabled={!fresh.length || !d.messages_on} busy={busy === "new" && "Sending…"} onClick={() => remind(true)}>Message {plural(fresh.length, "new student")}</Button>
            <Button disabled={!owed.size || !d.messages_on} busy={busy === "all" && "Sending…"} onClick={() => remind(false)}>Message all {owed.size} again</Button>
          </> : <Button variant="primary" disabled={!owed.size || !d.messages_on} busy={busy === "all" && "Sending…"} onClick={() => remind(false)}>Message {plural(owed.size, "student")}</Button>}
          {d.reminded_at ? <span className="u-muted u-small">Last messaged {when(d.reminded_at)}</span> : null}
        </div>
        <div className="u-row">
          <label className="u-row u-small">Change the last day <TextInput type="date" value={day} onChange={setDay} style={{ width: 160 }} /></label>
          <Button disabled={!day} busy={busy === "catchup" && "Saving…"} onClick={() => catchup(day, "Saved.")}>Save</Button>
          <Button variant="quiet" onClick={() => catchup("", "Make-up period ended.")}>End make-up now</Button>
        </div>
        <p className="u-muted u-small">{d.messages_on ? "The message comes from your Canvas account, one to each student, and says to open Insights, Course evaluations by the last day. It doesn't name the courses." : "Messages to students are turned off (Settings, Insights admins), so copy their email addresses below instead."}</p>
      </div>
    </Sheet>
  );
}

// --- Every comment -----------------------------------------------------------------------

export function Comments({ base }: { base: any }) {
  const [term, setTerm] = useReviewTerm(base);
  const q = useQuery<any>({ queryKey: [`/api/evals/review/comments?term=${encodeURIComponent(term)}`], enabled: !!term, placeholderData: keepPreviousData });
  const [teacher, setTeacher] = useStored("ev-c-t", "");
  const [k, setK] = useStored("ev-c-k", "");
  const [search, setSearch] = useState("");
  const nav = useNavigate();
  const head = <Head kicker="Course evaluations" title="Every comment" actions={<TermPick base={base} value={term} onChange={setTerm} />} />;
  if (!term) return <>{head}<p className="u-muted">No term has started yet.</p></>;
  if (q.isPending) return <>{head}<Loading /></>;
  if (q.error) return <>{head}<Notice tone="error">{(q.error as Error).message}</Notice></>;
  const d = q.data;
  const teachers = [...new Set(d.comments.map((c: any) => c.teacher))].sort() as string[];
  const s = search.trim().toLowerCase();
  const rows = d.comments.filter((c: any) => (!teacher || c.teacher === teacher) && (!k || c.key === k) && (!s || c.text.toLowerCase().includes(s)));
  return (
    <>
      {head}
      <div className="u-row ev-filters">
        <Select auto aria-label="Teacher" value={teacher} onChange={setTeacher} options={[["", "Every teacher"], ...teachers.map((t) => [t, t] as [string, string])]} />
        <Select auto aria-label="Question" value={k} onChange={setK} options={[["", "Every question"], ...Object.entries(d.questions as Record<string, string>).map(([kk, l]) => [kk, l.length > 60 ? `${l.slice(0, 57)}…` : l] as [string, string])]} />
        <SearchBox value={search} onChange={setSearch} label="Search comments" />
      </div>
      <p className="u-muted u-small" role="status">{plural(rows.length, "comment")}{rows.length > 400 ? ", the first 400 shown" : ""}</p>
      <Sheet><ul className="feed">{rows.slice(0, 400).map((c: any, i: number) => (
        <li key={i} className={cx(c.hidden && "hidden-c")}>
          <p className="feed-meta"><a href={`/evals/review/${c.window}`} onClick={(e) => { e.preventDefault(); nav(`/evals/review?panel=review:${c.window}`); }}>{c.teacher}, {c.course}</a> <span className="u-muted">{d.questions[c.key] || c.question}</span></p>
          <p>{c.text}</p>
        </li>
      ))}</ul></Sheet>
    </>
  );
}

// --- Earlier terms --------------------------------------------------------------------------

function Names() {
  const qc = useQueryClient();
  const q = useQuery<any>({ queryKey: ["/api/evals/review/teacher-names"] });
  const [busy, setBusy] = useState("");
  const unmatched = q.data ? q.data.names.filter((n: any) => !n.teacher).length : 0;
  const refresh = () => evalsKeys(qc);
  if (q.isPending) return <Sheet title="Match teacher names to Canvas"><Loading /></Sheet>;
  if (q.error) return <Sheet title="Match teacher names to Canvas"><Notice tone="error">{(q.error as Error).message}</Notice></Sheet>;
  const d = q.data;
  const byId: Record<string, string> = Object.fromEntries(d.choices.map((c: any) => [c.id, c.name]));
  const easy = d.names.filter((n: any) => !n.teacher && n.suggested.length === 1);
  return (
    <details className="u-sheet ev-details names" open={unmatched > 0}>
      <summary className="u-sheet-h">Match teacher names to Canvas {unmatched ? `(${unmatched} not matched)` : "(all matched)"}</summary>
      <div className="u-sheet-body u-stack">
        <p className="u-muted">BigQuery names teachers by first name. Match each name to the teacher's Canvas account once: their evaluations from now on use that name, their earlier terms show up with their new results, and sharing earlier comments goes to the right person. A Canvas teacher who isn't matched gets their first name, or first name and last initial if that name is taken.</p>
        <div className="u-table-wrap"><table className="u-table names-t">
          <thead><tr><th scope="col">Name in BigQuery</th><th scope="col">Courses</th><th scope="col">Canvas teacher</th><th scope="col"><span className="u-hide">Share</span></th></tr></thead>
          <tbody>{d.names.map((n: any) => (
            <tr key={n.label}>
              <th scope="row">{n.label}</th>
              <td className="u-muted u-small">{[n.courses.join(", "), n.terms.length ? plural(n.terms.length, "earlier term") : "this year only"].filter(Boolean).join(". ")}</td>
              <td>
                <Select auto aria-label={`Canvas teacher for ${n.label}`} value={n.teacher ? String(n.teacher.id) : ""} onChange={async (v) => {
                  try { await api("/api/evals/review/teacher-names", { label: n.label, teacher_id: v ? Number(v) : null }); toast(v ? "Matched." : "Cleared."); refresh(); } catch (e) { fail(e); }
                }} options={[["", "Not matched"], ...n.suggested.map((id: number) => [String(id), `${byId[id]} (suggested)`] as [string, string]), ...d.choices.filter((c: any) => !n.suggested.includes(c.id)).map((c: any) => [String(c.id), c.name] as [string, string])]} />
                {!n.teacher && n.suggested.length ? <span className="suggest u-small u-muted"> Suggested: {n.suggested.map((id: number) => byId[id]).join(" or ")}</span> : null}
              </td>
              <td>{n.teacher && n.earlier > n.shared ? <Button variant="quiet" size="small" busy={busy === n.label && "Sharing…"} onClick={async () => {
                setBusy(n.label);
                try {
                  const hist = (await api<any>("/api/evals/review/history")).history.filter((h: any) => h.teacher === n.label && !h.shared_with_name);
                  for (const h of hist) await api(`/api/evals/review/history/${h.id}/share`, { teacher_id: n.teacher.id });
                  toast(`Shared ${plural(hist.length, "term")}.`); refresh();
                } catch (e) { fail(e); } finally { setBusy(""); }
              }}>Share {plural(n.earlier - n.shared, "earlier term")} with {n.teacher.name.split(" ")[0]}</Button> : null}</td>
            </tr>
          ))}</tbody>
        </table></div>
        {easy.length ? <p className="match-all"><Button busy={busy === "all" && "Matching…"} onClick={async () => {
          setBusy("all");
          try { for (const n of easy) await api("/api/evals/review/teacher-names", { label: n.label, teacher_id: n.suggested[0] }); toast("Matched."); refresh(); } catch (e) { fail(e); } finally { setBusy(""); }
        }}>Match {plural(easy.length, "suggested teacher")}</Button> <span className="u-muted u-small">Matches each name to its suggestion above.</span></p> : null}
        {d.choices.length ? null : <p className="u-muted">No Canvas teachers to choose from yet. Teachers appear once they've opened Insights; Canvas admins see everyone.</p>}
      </div>
    </details>
  );
}

export function Earlier() {
  const q = useQuery<any>({ queryKey: ["/api/evals/review/history"] });
  const qc = useQueryClient();
  const [teacher, setTeacher] = useStored("ev-early-t", "");
  const [who, setWho] = useState("");
  const [busy, setBusy] = useState("");
  const theirs = (q.data?.history || []).filter((h: any) => h.teacher === teacher);
  const one = useQuery<any>({ queryKey: [`/api/evals/review/history/${theirs[0]?.id}`], enabled: !!teacher && !!theirs.length });
  const head = <Head kicker="Course evaluations" title="Earlier terms" />;
  if (q.isPending) return <>{head}<Loading /></>;
  if (q.error) return <>{head}<Notice tone="error">{(q.error as Error).message}</Notice></>;
  const d = q.data;
  if (!d.history.length) return <>{head}<Names /><p className="u-muted">No earlier terms yet. The nightly job copies them from BigQuery once it can read the evaluations table (see the setup guide).</p></>;
  const teachers = [...new Set(d.history.map((h: any) => h.teacher))] as string[];
  const rows = d.history.filter((h: any) => !teacher || h.teacher === teacher);
  const choices = one.data?.choices || [];
  const pick = who || String(choices[0]?.id || "");
  return (
    <>
      {head}
      <Names />
      <p className="lede-quiet"><Help text={`Results from the form used before Insights, copied each night from BigQuery without names. Teachers already see these terms' averages next to their new results. Share a term to let its teacher read the full results and comments too.`} /></p>
      <div className="u-row ev-filters">
        <Select auto aria-label="Teacher" value={teacher} onChange={(v) => { setTeacher(v); setWho(""); }} options={[["", "Every teacher"], ...teachers.map((t) => [t, t] as [string, string])]} />
        {teacher && choices.length ? <>
          <span className="u-small">Share every {teacher} term with</span>
          <Select auto aria-label="Canvas teacher" value={pick} onChange={setWho} options={choices.map((c: any) => [String(c.id), `${c.name}${c.label ? ` (${c.label})` : ""}`] as [string, string])} />
          <Button variant="primary" busy={busy && busy} onClick={async () => {
            let done = 0;
            for (const h of theirs) {
              setBusy(`Shared ${done} of ${theirs.length}…`);
              try { await api(`/api/evals/review/history/${h.id}/share`, { teacher_id: Number(pick) }); done++; } catch (e) { fail(e); break; }
            }
            setBusy(""); toast(`Shared ${done} of ${theirs.length}.`); evalsKeys(qc);
          }}>Share all {theirs.length} terms</Button>
        </> : null}
      </div>
      <Sheet flush>
        <DataTable id="ev-earlier" rows={rows} rowKey={(h: any) => String(h.id)} noun={["term", "terms"]} findText={(h: any) => `${h.teacher} ${h.course}`} findLabel="Find a teacher or course"
          columns={[
            { key: "t", label: "Teacher", sort: (h: any) => h.teacher, render: (h: any) => <Hl>{h.teacher}</Hl> },
            { key: "c", label: "Course", rowHeader: true, sort: (h: any) => h.course, render: (h: any) => <Link to={`/evals/earlier/${h.id}`}><Hl>{h.course}</Hl></Link> },
            { key: "y", label: "Term", sort: (h: any) => `${h.school_year} ${h.semester}`, render: (h: any) => `${h.school_year} ${h.semester}` },
            { key: "n", label: "Responses", num: true, sort: (h: any) => h.n, render: (h: any) => h.n },
            { key: "m", label: "Comments", num: true, sort: (h: any) => h.comments, render: (h: any) => h.comments },
            { key: "s", label: "Teacher sees it", sort: (h: any) => h.shared_with_name || "", render: (h: any) => h.shared_with_name ? <span className="pill ok">Shared with {h.shared_with_name}</span> : <span className="u-muted">Not shared</span> },
          ]} />
      </Sheet>
    </>
  );
}

export function EarlierOne({ base, id }: { base: any; id: string }) {
  const key = `/api/evals/review/history/${encodeURIComponent(id)}`;
  const q = useQuery<any>({ queryKey: [key] });
  const qc = useQueryClient();
  const { when } = useTimes(base);
  const r = q.data;
  return (
    <>
      <Head kicker={r ? `${r.teacher}, ${r.term} (earlier form)` : "Earlier terms"} title={r?.course || "Loading…"} />
      <p className="ev-back"><Link to="/evals/earlier">← Earlier terms</Link></p>
      {q.isPending ? <Loading /> : q.error ? <Notice tone="error">{(q.error as Error).message}</Notice> : <>
        <ShareEarlier key={`${r.shared_with}-${r.note}`} r={r} id={id} when={when} after={() => { qc.invalidateQueries({ queryKey: [key] }); qc.invalidateQueries({ queryKey: ["/api/evals/review/history"] }); }} />
        <Results r={r} opts={{ reviewer: true, history: id, refresh: key }} />
      </>}
    </>
  );
}

function ShareEarlier({ r, id, when, after }: { r: any; id: string; when: (iso?: string) => string; after: () => void }) {
  const [who, setWho] = useState(String(r.shared_with || r.choices[0]?.id || ""));
  const [note, setNote] = useState(r.note || "");
  const [busy, setBusy] = useState("");
  const go = async (k: string, body: object, done: string) => { setBusy(k); try { await api(`/api/evals/review/history/${id}/share`, body); toast(done); after(); } catch (e) { fail(e); } finally { setBusy(""); } };
  return (
    <Sheet className={r.shared_with ? "decision shared" : "decision"} title={r.shared_with ? `Shared with ${r.shared_with_name} by ${r.shared_by}, ${when(r.shared_at)}` : "Not shared with the teacher"}
      hint={`Choose the teacher in Canvas these results belong to: BigQuery only has a first name (${r.teacher}). They'll see the numbers and the comments you don't hide, without names.`}>
      <div className="u-stack">
        <Labelled label="Teacher">{(i) => <Select id={i} value={who} onChange={setWho} options={r.choices.map((c: any) => [String(c.id), `${c.name}${c.label ? ` (${c.label})` : ""}`] as [string, string])} />}</Labelled>
        <Labelled label="Note to the teacher" wide>{(i) => <TextArea id={i} rows={2} maxLength={2000} value={note} onChange={setNote} placeholder="Optional: a note the teacher sees with the results" />}</Labelled>
        <div className="u-row">
          <Button variant="primary" disabled={!who} busy={busy === "share" && "Sharing…"} onClick={() => go("share", { teacher_id: Number(who), note }, r.shared_with ? "Updated." : "Shared.")}>{r.shared_with ? "Update" : "Share"}</Button>
          {r.shared_with ? <Button variant="quiet" busy={busy === "stop" && "…"} onClick={() => go("stop", { teacher_id: null }, "No longer shared.")}>Stop sharing</Button> : null}
        </div>
      </div>
    </Sheet>
  );
}

