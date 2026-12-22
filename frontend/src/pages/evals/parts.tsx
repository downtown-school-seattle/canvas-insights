// Pieces the evaluation views share: the diverging bar, the scale key, a
// course's results, comments, the term-by-term trend and the heat shades.
// Their styles are the classic page's (evals-classic.css).

import { useQueryClient } from "@tanstack/react-query";
import { createContext, useContext, useState } from "react";
import { Link } from "react-router";
import { api } from "../../lib/api";
import { PageHead, Sheet, cx, plural } from "../../ui/basics";
import { toast } from "../../ui/toast";

export const LIST = "/api/evals";
export const mean = (n?: number | null) => (n === null || n === undefined ? "–" : n.toFixed(1));

export function useTimes(base: any) {
  const timeZone = base?.timezone || undefined;
  const time = (iso?: string) => (iso ? new Date(iso).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit", timeZone }) : "");
  const day = (iso?: string) => (iso ? new Date(iso).toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric", timeZone }) : "");
  const when = (iso?: string) => (!iso ? "" : new Date(iso).toDateString() === new Date().toDateString() ? time(iso) : `${day(iso)}, ${time(iso)}`);
  return { time, day, when };
}
// A make-up period ends at midnight; say the last day.
export const lastDay = (iso: string) => new Date(Date.parse(iso) - 60000).toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" });

export function tone(i: number, n: number) {
  const mid = (n - 1) / 2;
  if (i === mid) return "neutral";
  return (i < mid ? "neg" : "pos") + Math.min(2, Math.ceil(Math.abs(i - mid)));
}

/** Disagree to the left of the middle, agree to the right; neutral sits across the middle. */
export function Bar({ counts, scale, label }: { counts: number[]; scale: string[]; label: string }) {
  const n = counts.reduce((a, b) => a + b, 0);
  const aria = `${label}: ${scale.map((s, i) => `${s} ${counts[i]}`).join(", ")}`;
  if (!n) return <span className="dbar" role="img" aria-label={aria}><span className="dbar-empty">No answers</span></span>;
  const mid = (scale.length - 1) / 2;
  let left = 0;
  counts.forEach((c, i) => { if (i < mid) left += c; else if (i === mid) left += c / 2; });
  return (
    <span className="dbar" role="img" aria-label={aria}>
      <span className="dbar-mid" aria-hidden="true" />
      <span className="dbar-track" style={{ left: `${50 - (left / n) * 50}%` }}>
        {counts.map((c, i) => (c ? <span key={i} className={`seg ${tone(i, scale.length)}`} title={`${scale[i]}: ${c}`} style={{ width: `${(c / n) * 50}%` }} /> : null))}
      </span>
    </span>
  );
}

export function ScaleKey({ scale }: { scale: string[] }) {
  return <ul className="scale-key" aria-hidden="true">{scale.map((s, i) => <li key={s}><span className={`sw ${tone(i, scale.length)}`} />{s}</li>)}</ul>;
}

type Opts = { reviewer?: boolean; window?: string; history?: string; refresh?: string };

function Comments({ label, comments, k, opts }: { label: string; comments: any[]; k: string; opts: Opts }) {
  const qc = useQueryClient();
  const [busy, setBusy] = useState("");
  return (
    <div className="comments-block">
      <h3>{label}</h3>
      {!comments.length ? <p className="u-muted">No comments.</p> : (
        <ul className="quotes">{comments.map((c, i) => (
          <li key={c.id || `${c.response}-${i}`} className={c.hidden ? "hidden-c" : undefined}>
            <p>{c.text}</p>
            {opts.reviewer ? <p className="q-meta">
              {c.response ? <a href={`#resp-${c.response}`} onClick={(e) => { e.preventDefault(); document.getElementById(`resp-${c.response}`)?.scrollIntoView({ behavior: "smooth" }); }}>Response {c.response.slice(1, 5)}</a> : null}
              {c.hidden ? <span className="pill gap">Hidden from the teacher</span> : null}
              <button type="button" className="u-btn quiet small" disabled={busy === String(i)} onClick={async () => {
                setBusy(String(i));
                try {
                  if (opts.history) await api(`/api/evals/review/history/${opts.history}/hide`, { id: c.id, hidden: !c.hidden });
                  else await api(`/api/evals/review/windows/${opts.window}/hide`, { response: c.response, key: k, hidden: !c.hidden });
                  if (opts.refresh) await qc.invalidateQueries({ queryKey: [opts.refresh] });
                } catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setBusy(""); }
              }}>{c.hidden ? "Show to the teacher" : "Hide from the teacher"}</button>
            </p> : null}
          </li>
        ))}</ul>
      )}
    </div>
  );
}

function History({ r, reviewer }: { r: any; reviewer: boolean }) {
  return (
    <Sheet title={reviewer ? "Compared with this teacher's earlier terms" : "Compared with your earlier terms"} hint={`Averages out of ${r.scale.length} for each term, in every course${reviewer ? " they" : " you"} taught.`}>
      <div className="u-table-wrap"><table className="u-table hist">
        <thead><tr><th scope="col">Term</th><th scope="col">Course</th><th scope="col" className="num">Responses</th>{r.sections.map((s: any) => <th key={s.key} scope="col" className="num">{s.title}</th>)}</tr></thead>
        <tbody>
          {r.history.map((h: any, i: number) => <tr key={i}><td>{h.school_year} {h.semester}</td><td>{h.course}</td><td className="num">{h.n}</td>{r.sections.map((s: any) => <td key={s.key} className="num">{mean(h.sections[s.key])}</td>)}</tr>)}
          <tr className="this"><td>This term</td><td>{r.course || ""}</td><td className="num">{r.n}</td>{r.sections.map((s: any) => <td key={s.key} className="num">{mean(s.mean)}</td>)}</tr>
        </tbody>
      </table></div>
    </Sheet>
  );
}

/** A course's results, for its teacher or a reviewer. */
export function Results({ r, opts = {} }: { r: any; opts?: Opts }) {
  const reviewer = !!opts.reviewer;
  return (
    <>
      {r.note && !reviewer ? <section className="note-from"><h2>A note from your reviewer</h2><p>{r.note}</p></section> : null}
      <Sheet title={<span className="ev-h-row"><span>At a glance</span><ScaleKey scale={r.scale} /></span>} hint={`${plural(r.n, "response")}${r.enrolled ? ` from ${plural(r.enrolled, "student")}` : ""}. Averages are out of ${r.scale.length}.`}>
        <ol className="glance">{r.sections.map((s: any) => {
          const counts = r.scale.map((_: string, i: number) => s.questions.reduce((a: number, q: any) => a + q.counts[i], 0));
          return <li key={s.key}><a href={`#sec-${s.key}`} className="glance-name" onClick={(e) => { e.preventDefault(); document.getElementById(`sec-${s.key}`)?.scrollIntoView({ behavior: "smooth" }); }}>{s.title}</a>
            <Bar counts={counts} scale={r.scale} label={s.title} /><span className="glance-mean">{mean(s.mean)}</span></li>;
        })}</ol>
      </Sheet>
      {r.history?.length ? <History r={r} reviewer={reviewer} /> : null}
      {r.sections.map((s: any) => (
        <Sheet key={s.key} id={`sec-${s.key}`} title={<span className="ev-h-row"><span>{s.title}</span><span className="sec-mean">Average {mean(s.mean)}</span></span>}>
          <ul className="qs">{s.questions.map((q: any) => <li key={q.key || q.text}><span className="q-text">{q.text}</span><Bar counts={q.counts} scale={r.scale} label={q.text} /><span className="q-mean">{mean(q.mean)}</span></li>)}</ul>
          {s.comment_key ? <Comments label={s.comment_label} comments={s.comments} k={s.comment_key} opts={opts} /> : null}
        </Sheet>
      ))}
      {r.open?.length ? <Sheet title="In their words">{r.open.map((o: any) => <Comments key={o.key} label={o.label} comments={o.comments} k={o.key} opts={opts} />)}</Sheet> : null}
    </>
  );
}

/** Overall average by term, each point labelled, with the scale's words on the side. */
export function TrendChart({ points, label }: { points: { term: string; avg: number | null }[]; label: string }) {
  const pts = points.filter((p) => p.avg !== null && p.avg !== undefined) as { term: string; avg: number }[];
  if (!pts.length) return null;
  const W = 720, H = 200, L = 112, R = 56, T = 26, B = 48;
  const lo = Math.min(3, Math.floor((Math.min(...pts.map((p) => p.avg)) - 0.1) * 2) / 2), hi = 5;
  const x = (i: number) => (pts.length === 1 ? L + (W - L - R) / 2 : L + (i * (W - L - R)) / (pts.length - 1));
  const y = (v: number) => T + ((hi - v) / (hi - lo)) * (H - T - B);
  const words: Record<number, string> = { 1: "Strongly disagree", 2: "Disagree", 3: "Neutral", 4: "Agree", 5: "Strongly agree" };
  const grid = [];
  for (let v = Math.ceil(lo); v <= hi; v++) grid.push(v);
  return (
    <div className="trend-wrap" tabIndex={0} role="region" aria-label={`${label}, over the years`}>
      <svg viewBox={`0 0 ${W} ${H}`} className="trend" role="img" aria-label={`${label}: ${pts.map((p) => `${p.term} ${p.avg.toFixed(1)}`).join(", ")}`}>
        {grid.map((v) => <g key={v}><line x1={L} x2={W - R} y1={y(v)} y2={y(v)} className="grid" /><text x={L - 10} y={y(v) + 4} className="axis" textAnchor="end">{v} {words[v]}</text></g>)}
        {pts.length > 1 ? <polyline points={pts.map((p, i) => `${x(i)},${y(p.avg)}`).join(" ")} className="trend-line" /> : null}
        {pts.map((p, i) => {
          const last = i === pts.length - 1;
          const [yr, sem] = p.term.split(" ");
          return (
            <g key={p.term}>
              <circle cx={x(i)} cy={y(p.avg)} r={last ? 5 : 4} className={last ? "trend-dot last" : "trend-dot"} />
              <text x={x(i)} y={y(p.avg) - 11} className={cx("val", last && "last")} textAnchor="middle">{p.avg.toFixed(1)}</text>
              <text x={x(i)} y={H - 24} className="axis" textAnchor="middle">{sem || ""}</text>
              <text x={x(i)} y={H - 7} className="axis faint" textAnchor="middle">{yr || ""}</text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}

const shortTerm = (term: string) => { const [yr, sem] = term.split(" "); return `${(sem || "").slice(0, 2)} ’${sem === "Fall" ? yr.slice(2, 4) : yr.slice(7, 9)}`; };

/** A teacher's last few terms as words, earliest first. */
export function TermRun({ points }: { points: { term: string; avg: number | null }[] }) {
  const pts = (points.filter((p) => p.avg !== null && p.avg !== undefined) as { term: string; avg: number }[]).slice(-4);
  return (
    <span className="run" aria-label={`Averages by term: ${pts.map((p) => `${p.term} ${p.avg.toFixed(1)}`).join(", ")}`}>
      {pts.map((p, i) => <span key={p.term} className={cx("run-step", i === pts.length - 1 && "last")} title={p.term}><span className="run-v">{p.avg.toFixed(1)}</span><span className="run-t">{shortTerm(p.term)}</span></span>)}
    </span>
  );
}

/** Shade what's shown, so equal numbers match; finest between Agree and Strongly agree. */
export function heat(v?: number | null) {
  if (v === null || v === undefined) return "h-none";
  v = Math.round(v * 10) / 10;
  return v < 3.5 ? "h1" : v < 3.8 ? "h2" : v < 4.1 ? "h3" : v < 4.4 ? "h4" : "h5";
}

export function Live({ children }: { children: React.ReactNode }) {
  return <span className="live"><span className="dot" aria-hidden="true" />{children}</span>;
}

/** The page's tabs, drawn under each view's heading as on every other page. */
export const EvTabs = createContext<{ tabs: [string, string][]; cur: string } | null>(null);

export function Head(props: React.ComponentProps<typeof PageHead>) {
  const t = useContext(EvTabs);
  return (
    <>
      <PageHead {...props} />
      {t && t.tabs.length > 1 ? (
        <nav className="u-tabs ev-tabs" aria-label="Course evaluations">
          {t.tabs.map(([k, label]) => <Link key={k} to={`/evals${k ? `/${k}` : ""}`} aria-current={k === t.cur ? "page" : undefined}>{label}</Link>)}
        </nav>
      ) : null}
    </>
  );
}
