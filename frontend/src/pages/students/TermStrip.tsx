// A student's term at a glance (term_strip.py): absences, missing work and
// how graded work has gone, week by week on one set of weeks, with a
// crosshair and the week's note under the pointer or the arrow keys, and the
// same numbers as a table. Read from Canvas as the viewer; nothing is kept.

import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Notice } from "../../ui/basics";
import type { Note } from "../../ui/notes";

type Term = { weeks: string[]; today: string; absent: number[]; missing: number[]; late: number[]; average: (number | null)[]; week_average: (number | null)[];
  low_grade: number; events: { day: string; kind: string; text: string }[]; courses: { name: string; unreadable?: boolean; pct: (number | null)[]; missing: number[] }[]; canvas_note?: string };

const md = (iso: string) => new Date(iso + "T12:00:00").toLocaleDateString(undefined, { month: "short", day: "numeric" });
const pct = (v: number | null | undefined) => (v === null || v === undefined ? "–" : Math.round(v) + "%");
const plural = (n: number, one: string) => `${n} ${n === 1 ? one : one + "s"}`;
const AXIS = 22, ABS = 34, MISS = 46, GRADE = 104, PLANS = 26, GAP = 10;

/** The student's official notes the viewer may see (none when not set up or not theirs to see). */
export function useNotes(sid: string) {
  return useQuery<{ notes: Note[] }>({ queryKey: [`/api/notes/student/${encodeURIComponent(sid)}`], retry: false, staleTime: 5 * 60_000 });
}

export function TermStrip({ sid }: { sid: string }) {
  const q = useQuery<Term>({ queryKey: [`/api/students/${encodeURIComponent(sid)}/term`], staleTime: 5 * 60_000 });
  const nq = useNotes(sid);
  const notes = nq.data?.notes || [];
  return (
    <section className="u-sheet ts" aria-labelledby="tsH">
      <div className="u-row between" style={{ padding: "15px 18px 0" }}>
        <h2 id="tsH" className="u-sheet-h" style={{ padding: 0 }}>Term at a glance</h2>
        <span className="ts-key" aria-hidden="true"><span className="k-abs" />absent<span className="k-miss" />missing<span className="k-line" />running grade<span className="k-dot" />that week's work<span className="k-ev" />support{notes.length ? <><span className="k-note" />notes</> : null}</span>
      </div>
      <div className="u-sheet-body">
        {q.isPending ? <><div className="ts-loading" aria-hidden="true" /><p className="u-fine">Reading Canvas…</p></>
          : q.error ? <Notice tone="error">{(q.error as Error).message}</Notice>
          : !q.data!.weeks.length ? <p className="u-muted">Nothing to show yet this term.</p>
          : <Body d={q.data!} notes={notes} />}
      </div>
    </section>
  );
}

function Body({ d, notes }: { d: Term; notes: Note[] }) {
  const box = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  const [at, setAt] = useState(-1);
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const f = () => setWidth(el.clientWidth);
    f();
    const ro = new ResizeObserver(f);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  const n = d.weeks.length;
  const thisWeek = d.weeks.indexOf(d.weeks.filter((w) => w <= d.today).pop() || "");
  const W0 = width || 600;
  const gutter = W0 < 520 ? 86 : 118, right = 40;
  const cw = Math.max(8, (W0 - gutter - right) / n);
  const W = gutter + cw * n + right;
  const inTerm = notes.filter((nt) => nt.date && nt.date >= d.weeks[0]);
  const rows: [string, number][] = [["Absent", ABS], ["Missing work", MISS], ["Graded work", GRADE], ["Support", PLANS], ...(inTerm.length ? [["Notes", PLANS] as [string, number]] : [])];
  const top: Record<string, number> = {};
  let y = AXIS;
  rows.forEach(([k, h]) => { top[k] = y; y += h + GAP; });
  const H = y;
  const x = (i: number) => gutter + i * cw;
  const bar = (i: number, v: number, max: number, rowTop: number, h: number, cls: string) => {
    if (!v) return null;
    const bh = Math.max(3, (v / max) * (h - 12)), bw = Math.max(3, cw - 4), bx = x(i) + (cw - bw) / 2, by = rowTop + h - bh;
    return <g key={cls + i}><path d={`M${bx},${rowTop + h} v${-(bh - 2)} q0,-2 2,-2 h${bw - 4} q2,0 2,2 v${bh - 2} z`} className={cls} />
      {cw >= 14 ? <text x={bx + bw / 2} y={by - 3} className="ts-val" textAnchor="middle">{v}</text> : null}</g>;
  };
  const vals = d.average.concat(d.week_average).filter((v): v is number => v !== null);
  const lo = Math.max(0, Math.min(d.low_grade - 10, ...vals.map((v) => v - 5)));
  const gy = (v: number) => top["Graded work"] + 6 + (1 - (v - lo) / (100 - lo)) * (GRADE - 12);
  let path = "", pen = false, last: number | null = null;
  d.average.forEach((v, i) => { if (v === null) { pen = false; return; } path += `${pen ? "L" : "M"}${(x(i) + cw / 2).toFixed(1)},${gy(v).toFixed(1)}`; pen = true; last = i; });
  const months: { i: number; m: string }[] = [];
  let lastM = "", lastX = -99;
  d.weeks.forEach((w, i) => { const m = new Date(w + "T12:00:00").toLocaleDateString(undefined, { month: "short" }); if (m === lastM) return; lastM = m; if (x(i) - lastX < 30) return; months.push({ i, m }); lastX = x(i); });
  const evsIn = (i: number) => d.events.filter((e) => e.day >= d.weeks[i] && (i + 1 >= n || e.day < d.weeks[i + 1]));
  const notesIn = (i: number) => inTerm.filter((e) => e.date >= d.weeks[i] && (i + 1 >= n || e.date < d.weeks[i + 1]));

  return (
    <>
      <div className="ts-chart" ref={box}>
        {width ? (
          <svg viewBox={`0 0 ${W} ${H}`} width={W} height={H} className="ts-svg" role="img" tabIndex={0}
            aria-label={`Term at a glance: ${n} weeks from ${md(d.weeks[0])}. The table below has the same numbers.`}
            onPointerMove={(e) => { const r = (e.currentTarget as SVGSVGElement).getBoundingClientRect(); const i = Math.floor(((e.clientX - r.left) * (W / r.width) - gutter) / cw); setAt(i >= 0 && i < n ? i : -1); }}
            onPointerLeave={() => setAt(-1)} onFocus={() => setAt((a) => (a < 0 ? thisWeek : a))} onBlur={() => setAt(-1)}
            onKeyDown={(e) => { if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return; e.preventDefault(); setAt((a) => Math.max(0, Math.min(n - 1, (a < 0 ? thisWeek : a) + (e.key === "ArrowRight" ? 1 : -1)))); }}>
            {thisWeek >= 0 ? <rect x={x(thisWeek)} y={AXIS - 4} width={cw} height={H - AXIS + 4} className="ts-now" rx={3} /> : null}
            {months.map(({ i, m }) => <text key={i} x={x(i) + 1} y={13} className="ts-month">{m}</text>)}
            {rows.map(([k, h]) => <g key={k}><text x={0} y={top[k] + (k === "Graded work" ? 14 : h / 2 + 4)} className="ts-label">{k}</text>
              {k !== "Support" && k !== "Notes" ? <line x1={gutter} x2={W - right} y1={top[k] + h} y2={top[k] + h} className="ts-base" /> : null}</g>)}
            {d.absent.map((v, i) => bar(i, v, 5, top.Absent, ABS, "ts-abs"))}
            {d.missing.map((v, i) => bar(i, v, Math.max(3, ...d.missing), top["Missing work"], MISS, "ts-miss"))}
            <line x1={gutter} x2={W - right} y1={gy(d.low_grade)} y2={gy(d.low_grade)} className="ts-low" />
            <text x={W - right + 4} y={gy(d.low_grade) + 4} className="ts-axis">{Math.round(d.low_grade)}%</text>
            <text x={W - right + 4} y={gy(100) + 4} className="ts-axis">100%</text>
            {d.week_average.map((v, i) => v === null ? null : <circle key={i} cx={x(i) + cw / 2} cy={gy(v)} r={4} className={"ts-dot" + (v < d.low_grade ? " is-low" : "")} />)}
            {path ? <path d={path} className="ts-line" /> : null}
            {last !== null ? <><circle cx={x(last) + cw / 2} cy={gy(d.average[last]!)} r={4} className="ts-end" /><text x={x(last) + cw / 2 + 8} y={gy(d.average[last]!) - 6} className="ts-val">{pct(d.average[last])}</text></> : null}
            {d.events.map((e, k) => {
              const i = d.weeks.indexOf(d.weeks.filter((w) => w <= e.day).pop() || "");
              if (i < 0) return null;
              const dow = (new Date(e.day + "T12:00:00").getDay() + 6) % 7;
              const cx = x(i) + 3 + (dow / 6) * (cw - 6), cy = top.Support + PLANS / 2;
              return <path key={k} d={`M${cx},${cy - 6} l6,6 l-6,6 l-6,-6 z`} className={`ts-ev ts-ev-${e.kind}`} />;
            })}
            {inTerm.map((e, k) => {
              const i = d.weeks.indexOf(d.weeks.filter((w) => w <= e.date).pop() || "");
              if (i < 0) return null;
              const dow = (new Date(e.date + "T12:00:00").getDay() + 6) % 7;
              return <circle key={"n" + k} cx={x(i) + 3 + (dow / 6) * (cw - 6)} cy={top.Notes + PLANS / 2} r={4.5} className={`ts-note g-${e.group}`} />;
            })}
            {at >= 0 ? <rect x={x(at)} y={AXIS - 4} width={cw} height={H - AXIS + 4} className="ts-cross" rx={3} /> : null}
          </svg>
        ) : null}
      </div>
      <div className="ts-readout"><div className="ts-tip" aria-live="polite">
        {at < 0 ? <span className="u-muted">Point at a week, or use the arrow keys, to see it in detail.</span> : <>
          <strong>Week of {md(d.weeks[at])}{at === thisWeek ? " (this week)" : ""}</strong>
          <span>{d.absent[at] ? `Absent ${plural(d.absent[at], "day")} (planned)` : "No planned absences"}</span>
          <span>{d.missing[at] ? `${plural(d.missing[at], "piece")} of work due this week now missing: ${d.courses.filter((c) => c.missing?.[at]).map((c) => c.name + (c.missing[at] > 1 ? ` ×${c.missing[at]}` : "")).join(", ")}` : "Nothing due this week is missing"}</span>
          {d.late[at] ? <span>{plural(d.late[at], "piece")} turned in late</span> : null}
          <span>Running grade {pct(d.average[at])}{d.week_average[at] !== null ? `, this week's graded work ${pct(d.week_average[at])}` : ""}</span>
          {evsIn(at).map((e, k) => <span key={k} className="ts-tip-ev">{e.text}, {md(e.day)}</span>)}
          {notesIn(at).map((e, k) => <span key={"n" + k} className="ts-tip-ev">{e.label}: {e.subject || e.type}, {e.author}, {md(e.date)}</span>)}
        </>}
      </div></div>
      {d.canvas_note ? <p className="u-fine">{d.canvas_note}</p> : null}
      {d.courses.length ? <ul className="ts-courses">{d.courses.map((c, i) => {
        const latest = (c.pct || []).filter((v) => v !== null).pop() ?? null;
        const miss = (c.missing || []).reduce((a, b) => a + b, 0);
        return <li key={i}>{c.unreadable ? <><span className="ts-c-name">{c.name}</span><span className="ts-c-note">Your Canvas account can't read it</span></> : <>
          <span className="ts-c-name">{c.name}</span><span className={"ts-c-grade" + (latest !== null && latest < d.low_grade ? " is-low" : "")}>{pct(latest)}</span>
          <span className={"ts-c-note" + (miss ? " is-missing" : "")}>{miss ? `${miss} missing this term` : "Nothing missing"}</span></>}</li>;
      })}</ul> : null}
      <details className="ts-table"><summary>Show as a table</summary>
        <div className="u-table-wrap"><table className="u-table">
          <thead><tr>{["Week of", "Absent (days)", "Missing", "Late", "Running grade", "That week's graded work", "Support", ...(inTerm.length ? ["Notes"] : [])].map((h) => <th key={h} scope="col">{h}</th>)}</tr></thead>
          <tbody>{d.weeks.map((w, i) => <tr key={w}><th scope="row">{md(w)}</th><td className="num">{d.absent[i]}</td><td className="num">{d.missing[i]}</td><td className="num">{d.late[i]}</td>
            <td className="num">{pct(d.average[i])}</td><td className="num">{pct(d.week_average[i])}</td><td>{evsIn(i).map((e) => e.text).join("; ")}</td>
            {inTerm.length ? <td>{notesIn(i).map((e) => `${e.label}: ${e.subject || e.type} (${e.author})`).join("; ")}</td> : null}</tr>)}</tbody>
        </table></div>
      </details>
      <p className="u-fine">Read from Canvas just now, as you; Insights keeps none of it. The running grade is the average of each course's percentage of graded work so far: close to Canvas's grade, but Canvas can weight assignment groups. Absences are the planned ones in Requests.</p>
    </>
  );
}
