// The course view's small charts, drawn the same way as the classic page
// (app.css styles them): a sparkline of recent scores, a student's scores
// over time with the school's low-grade line, and a class's score spread on
// one assignment.

import { pct, plural, type Row } from "./data";

type Pt = Row & { pct: number; due_at: string };

export function trendPoints(rows: Row[]): Pt[] {
  return rows.filter((r): r is Pt => r.pct !== null && r.pct !== undefined && !!r.due_at).slice().sort((a, b) => (a.due_at < b.due_at ? -1 : a.due_at > b.due_at ? 1 : 0));
}
function yScale(points: Pt[], top: number, bottom: number) {
  const lo = Math.max(0, Math.min(50, ...points.map((p) => p.pct)) - 5);
  const hi = Math.max(100, ...points.map((p) => p.pct));
  return (v: number) => bottom - ((v - lo) / (hi - lo)) * (bottom - top);
}

/** Scaled to this student's own scores (at least 12 points tall), so a change shows in a small space. */
function fitScale(points: Pt[], top: number, bottom: number) {
  let lo = Math.min(...points.map((p) => p.pct)), hi = Math.max(...points.map((p) => p.pct));
  const pad = Math.max(0, 12 - (hi - lo)) / 2;
  lo = Math.max(0, lo - pad); hi = Math.min(110, hi + pad);
  if (hi - lo < 12) { if (lo === 0) hi = 12; else lo = hi - 12; }
  return (v: number) => bottom - ((v - lo) / (hi - lo)) * (bottom - top);
}

export function Sparkline({ points, low }: { points: Pt[]; low: number }) {
  if (points.length < 2) return null;
  const w = 64, h = 20, pad = 3;
  const x = (i: number) => pad + (i * (w - 2 * pad)) / (points.length - 1);
  const y = fitScale(points, pad, h - pad);
  const last = points[points.length - 1];
  return (
    <svg className="spark" width={w} height={h} viewBox={`0 0 ${w} ${h}`} role="img" aria-label={`Score trend, last ${pct(last.pct)}`}>
      <title>{points.map((p) => `${p.name}: ${pct(p.pct)}`).join("\n")}</title>
      <polyline points={points.map((p, i) => `${x(i).toFixed(1)},${y(p.pct).toFixed(1)}`).join(" ")} fill="none" className="spark-line" />
      <circle cx={x(points.length - 1)} cy={y(last.pct)} r={2.5} className={last.pct < low ? "spark-dot low" : "spark-dot"} />
    </svg>
  );
}

export function TrendChart({ points, low, date }: { points: Pt[]; low: number; date: (iso: string) => string }) {
  if (points.length < 2) return null;
  const w = 640, h = 120, left = 36, right = 12, top = 12, bottom = h - 22;
  const x = (i: number) => left + (i * (w - left - right)) / (points.length - 1);
  const y = yScale(points, top, bottom);
  const grid = [50, 70, 90, 100].filter((v) => y(v) >= top - 1 && y(v) <= bottom + 1);
  return (
    <figure className="trend">
      <svg viewBox={`0 0 ${w} ${h}`} role="img" aria-label={`Scores over time, ${points.length} assignments`}>
        {grid.map((v) => <g key={v}><line x1={left} x2={w - right} y1={y(v)} y2={y(v)} className={v === low ? "grid low" : "grid"} /><text x={left - 6} y={y(v) + 4} className="axis" textAnchor="end">{v}%</text></g>)}
        {!grid.includes(low) && y(low) >= top && y(low) <= bottom ? <line x1={left} x2={w - right} y1={y(low)} y2={y(low)} className="grid low" /> : null}
        <polyline points={points.map((p, i) => `${x(i).toFixed(1)},${y(p.pct).toFixed(1)}`).join(" ")} fill="none" className="trend-line" />
        {points.map((p, i) => <circle key={i} cx={x(i)} cy={y(p.pct)} r={4} className={p.pct < low ? "trend-dot low" : "trend-dot"}><title>{`${p.name}, ${date(p.due_at)}: ${pct(p.pct)}`}</title></circle>)}
        <text x={left} y={h - 4} className="axis">{date(points[0].due_at)}</text>
        <text x={w - right} y={h - 4} className="axis" textAnchor="end">{date(points[points.length - 1].due_at)}</text>
      </svg>
      <figcaption>Scores in due-date order. The red line is {low}%. Point at a dot for the assignment.</figcaption>
    </figure>
  );
}

export function SpreadStrip({ spread, median, scale, low }: { spread?: number[]; median?: number | null; scale: { lo: number; hi: number }; low: number }) {
  if (!spread || !spread.length) return <span className="u-muted">–</span>;
  const step = 5, bins = Math.round((scale.hi - scale.lo) / step), w = 100, h = 24, bw = w / bins;
  const counts = new Array(bins).fill(0);
  spread.forEach((v) => { counts[Math.max(0, Math.min(bins - 1, Math.floor((Math.min(v, scale.hi - 0.01) - scale.lo) / step)))]++; });
  const most = Math.max(...counts);
  const x = (v: number) => ((Math.min(scale.hi, Math.max(scale.lo, v)) - scale.lo) / (scale.hi - scale.lo)) * w;
  const summary = `${plural(spread.length, "graded score")}: median ${pct(median)}, lowest ${pct(spread[0])}, highest ${pct(spread[spread.length - 1])}${low ? `; ${spread.filter((v) => v < low).length} below ${low}%` : ""}`;
  return (
    <span className="spread">
      <svg className="spread-svg" width={w} height={h + 5} viewBox={`0 0 ${w} ${h + 5}`} role="img" aria-label={summary}>
        <title>{summary}</title>
        <line x1={0} x2={w} y1={h - 1.5} y2={h - 1.5} className="spread-axis" />
        {low ? <line x1={x(low)} x2={x(low)} y1={0} y2={h - 1} className="spread-low" /> : null}
        {counts.map((c, i) => {
          if (!c) return null;
          const bh = Math.max(3, (c / most) * (h - 6));
          return <rect key={i} x={(i * bw + 1).toFixed(1)} y={(h - 2 - bh).toFixed(1)} width={Math.max(2, bw - 2).toFixed(1)} height={bh.toFixed(1)} rx={1.5}
            className={"spread-bar" + (low && scale.lo + (i + 1) * step <= low ? " low" : "")} />;
        })}
        {median !== null && median !== undefined ? <path d={`M${x(median).toFixed(1)},${h - 1} l-3.5,5 h7 z`} className="spread-median" /> : null}
      </svg>
      <span className="spread-med">{pct(median)}</span>
    </span>
  );
}
