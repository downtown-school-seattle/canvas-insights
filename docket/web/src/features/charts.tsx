// Small charts drawn in SVG (no chart package): stat tiles, bar lists, lines and
// grouped bars. Colours come from validated slots (--series-*, --status-*); every chart
// has a hover tooltip, a legend when it has two or more series, and a table view.
import { useEffect, useRef, useState, type ReactNode } from "react";
import { cn } from "@/lib/utils";
import { Card } from "@/components/ui/basics";

export function useWidth<T extends HTMLElement>() {
  const ref = useRef<T>(null);
  const [w, setW] = useState(0);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const ro = new ResizeObserver(([e]) => setW(Math.floor(e.contentRect.width)));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  return [ref, w] as const;
}

/** About five x labels, always the last, never one crowding it. */
function showTick(i: number, n: number) {
  const step = Math.ceil(n / 5);
  return i === n - 1 || (i % step === 0 && n - 1 - i >= Math.ceil(step / 2) + 1);
}

export function StatTile({ label, value, note, tone }: { label: string; value: number | string; note?: ReactNode; tone?: "critical" }) {
  return (
    <Card className="gap-1 px-5 py-4">
      <p className="text-[13px] text-muted-foreground">{label}</p>
      <p className={cn("text-3xl font-semibold tracking-tight tabular-nums", tone === "critical" && Number(value) > 0 && "text-destructive")}>{value}</p>
      {note && <p className="text-xs text-muted-foreground">{note}</p>}
    </Card>
  );
}

export function ChartCard({ title, description, legend, children, table, className }: {
  title: string; description?: string; legend?: { label: string; color: string }[]; children: ReactNode;
  table: { head: string[]; rows: (string | number)[][] }; className?: string;
}) {
  const [asTable, setAsTable] = useState(false);
  return (
    <Card className={cn("gap-3 px-5 py-4", className)}>
      <div className="flex items-start gap-2">
        <div className="min-w-0 flex-1">
          <h2 className="text-sm font-semibold">{title}</h2>
          {description && <p className="text-xs text-muted-foreground">{description}</p>}
        </div>
        <button type="button" onClick={() => setAsTable((v) => !v)} aria-pressed={asTable}
          className="shrink-0 rounded-md px-1.5 py-0.5 text-xs text-muted-foreground hover:bg-muted hover:text-foreground">{asTable ? "View chart" : "View as table"}</button>
      </div>
      {legend && legend.length > 1 && !asTable && (
        <ul className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
          {legend.map((l) => <li key={l.label} className="flex items-center gap-1.5"><span className="size-2.5 rounded-sm" style={{ background: l.color }} />{l.label}</li>)}
        </ul>
      )}
      {asTable ? (
        <div className="overflow-x-auto">
          <table className="w-full text-[13px]">
            <thead><tr className="border-b text-left text-xs text-muted-foreground">{table.head.map((h, i) => <th key={h} className={cn("py-1.5 font-medium", i > 0 && "text-right")}>{h}</th>)}</tr></thead>
            <tbody>{table.rows.map((r, i) => <tr key={i} className="border-b last:border-0">{r.map((c, j) => <td key={j} className={cn("py-1.5", j > 0 && "text-right tabular-nums")}>{c}</td>)}</tr>)}</tbody>
          </table>
        </div>
      ) : children}
    </Card>
  );
}

function Tip({ x, y, children }: { x: number; y: number; children: ReactNode }) {
  return (
    <div role="presentation" className="pointer-events-none absolute z-10 -translate-x-1/2 -translate-y-full rounded-md border bg-popover px-2 py-1 text-xs whitespace-nowrap text-popover-foreground shadow-md"
      style={{ left: x, top: y - 8 }}>{children}</div>
  );
}

/** Horizontal bars, one per row, optionally split into stacked parts. */
export function BarList({ rows, parts, empty = "Nothing to show yet." }: {
  rows: { label: ReactNode; key: string; values: number[] }[]; parts: { label: string; color: string }[]; empty?: string;
}) {
  const [tip, setTip] = useState<{ x: number; y: number; text: ReactNode } | null>(null);
  const box = useRef<HTMLDivElement>(null);
  const max = Math.max(1, ...rows.map((r) => r.values.reduce((a, b) => a + b, 0)));
  if (!rows.length) return <p className="py-6 text-center text-[13px] text-muted-foreground">{empty}</p>;
  return (
    <div ref={box} className="relative flex flex-col gap-2.5" onMouseLeave={() => setTip(null)}>
      {rows.map((r) => {
        const total = r.values.reduce((a, b) => a + b, 0);
        return (
          <div key={r.key} className="grid grid-cols-[minmax(0,9rem)_minmax(0,1fr)_2.5rem] items-center gap-3 text-[13px]">
            <span className="truncate">{r.label}</span>
            <div className="flex h-3 gap-0.5">
              {r.values.map((v, i) => v > 0 && (
                <span key={i} className="h-full rounded-[3px] first:rounded-l-[4px] last:rounded-r-[4px]" style={{ width: `${(v / max) * 100}%`, background: parts[i].color }}
                  onMouseMove={(e) => { const b = box.current!.getBoundingClientRect(); setTip({ x: e.clientX - b.left, y: e.clientY - b.top, text: <><b className="font-medium">{v}</b> {parts[i].label.toLowerCase()}</> }); }} />
              ))}
            </div>
            <span className="text-right text-muted-foreground tabular-nums">{total}</span>
          </div>
        );
      })}
      {tip && <Tip x={tip.x} y={tip.y}>{tip.text}</Tip>}
    </div>
  );
}

/** A line chart over shared x labels, with a crosshair that reads out every series. */
export function LineChart({ labels, series, height = 180 }: { labels: string[]; series: { label: string; color: string; values: number[] }[]; height?: number }) {
  const [ref, w] = useWidth<HTMLDivElement>();
  const [at, setAt] = useState<number | null>(null);
  const pad = { l: 28, r: 12, t: 10, b: 22 };
  const max = Math.max(1, ...series.flatMap((s) => s.values));
  const top = Math.ceil(max / 5) * 5 || 5;
  const iw = Math.max(0, w - pad.l - pad.r), ih = height - pad.t - pad.b;
  const x = (i: number) => pad.l + (labels.length > 1 ? (i / (labels.length - 1)) * iw : iw / 2);
  const y = (v: number) => pad.t + ih - (v / top) * ih;
  const ticks = [0, top / 2, top];
  return (
    <div ref={ref} className="relative" onMouseLeave={() => setAt(null)}>
      {w > 0 && (
        <svg width={w} height={height} role="img" aria-label={series.map((s) => `${s.label}: ${s.values[s.values.length - 1]} now`).join(", ")}
          onMouseMove={(e) => { const r = e.currentTarget.getBoundingClientRect(); const i = Math.round(((e.clientX - r.left - pad.l) / iw) * (labels.length - 1)); setAt(Math.max(0, Math.min(labels.length - 1, i))); }}>
          {ticks.map((t) => (
            <g key={t}>
              <line x1={pad.l} x2={w - pad.r} y1={y(t)} y2={y(t)} className="stroke-border" strokeDasharray={t ? "2 3" : undefined} />
              <text x={pad.l - 6} y={y(t)} dy="0.32em" textAnchor="end" className="fill-muted-foreground text-[10px]">{t}</text>
            </g>
          ))}
          {labels.map((l, i) => showTick(i, labels.length) && (
            <text key={i} x={x(i)} y={height - 6} textAnchor={i === labels.length - 1 ? "end" : i === 0 ? "start" : "middle"} className="fill-muted-foreground text-[10px]">{l}</text>
          ))}
          {series.map((s) => (
            <path key={s.label} d={s.values.map((v, i) => `${i ? "L" : "M"}${x(i)},${y(v)}`).join("")} fill="none" stroke={s.color} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
          ))}
          {at !== null && (
            <>
              <line x1={x(at)} x2={x(at)} y1={pad.t} y2={pad.t + ih} className="stroke-muted-foreground/50" />
              {series.map((s) => <circle key={s.label} cx={x(at)} cy={y(s.values[at])} r={4} fill={s.color} className="stroke-card" strokeWidth={2} />)}
            </>
          )}
        </svg>
      )}
      {at !== null && w > 0 && (
        <Tip x={x(at)} y={pad.t + 4}>
          <p className="mb-0.5 font-medium">{labels[at]}</p>
          {series.map((s) => <p key={s.label} className="flex items-center gap-1.5"><span className="size-2 rounded-sm" style={{ background: s.color }} />{s.label}: <b className="font-medium tabular-nums">{s.values[at]}</b></p>)}
        </Tip>
      )}
    </div>
  );
}

/** Bars side by side for each x label (two or three series at most). */
export function GroupedBars({ labels, series, height = 180 }: { labels: string[]; series: { label: string; color: string; values: number[] }[]; height?: number }) {
  const [ref, w] = useWidth<HTMLDivElement>();
  const [tip, setTip] = useState<{ i: number; s: number } | null>(null);
  const pad = { l: 28, r: 8, t: 10, b: 22 };
  const max = Math.max(1, ...series.flatMap((s) => s.values));
  const top = Math.ceil(max / 4) * 4 || 4;
  const iw = Math.max(0, w - pad.l - pad.r), ih = height - pad.t - pad.b;
  const band = iw / labels.length;
  const bw = Math.max(3, Math.min(14, (band - 8) / series.length - 2));
  const y = (v: number) => pad.t + ih - (v / top) * ih;
  return (
    <div ref={ref} className="relative" onMouseLeave={() => setTip(null)}>
      {w > 0 && (
        <svg width={w} height={height} role="img" aria-label={`${series.map((s) => s.label).join(" and ")} per week`}>
          {[0, top / 2, top].map((t) => (
            <g key={t}>
              <line x1={pad.l} x2={w - pad.r} y1={y(t)} y2={y(t)} className="stroke-border" strokeDasharray={t ? "2 3" : undefined} />
              <text x={pad.l - 6} y={y(t)} dy="0.32em" textAnchor="end" className="fill-muted-foreground text-[10px]">{t}</text>
            </g>
          ))}
          {labels.map((l, i) => {
            const cx = pad.l + band * i + band / 2;
            const group = series.length * (bw + 2) - 2;
            return (
              <g key={i}>
                {series.map((s, j) => {
                  const v = s.values[i];
                  const h = Math.max(v ? 2 : 0, (v / top) * ih);
                  const bx = cx - group / 2 + j * (bw + 2);
                  return (
                    <g key={s.label} onMouseEnter={() => setTip({ i, s: j })}>
                      <rect x={bx - 2} y={pad.t} width={bw + 4} height={ih} fill="transparent" />
                      {v > 0 && <path d={`M${bx},${pad.t + ih} v${-(h - 3)} q0,-3 3,-3 h${bw - 6} q3,0 3,3 v${h - 3} z`} fill={s.color} opacity={tip && (tip.i !== i || tip.s !== j) ? 0.55 : 1} />}
                    </g>
                  );
                })}
                {showTick(i, labels.length) && <text x={cx} y={height - 6} textAnchor="middle" className="fill-muted-foreground text-[10px]">{l}</text>}
              </g>
            );
          })}
        </svg>
      )}
      {tip && w > 0 && (
        <Tip x={pad.l + band * tip.i + band / 2} y={y(series[tip.s].values[tip.i])}>
          {labels[tip.i]}: <b className="font-medium">{series[tip.s].values[tip.i]}</b> {series[tip.s].label.toLowerCase()}
        </Tip>
      )}
    </div>
  );
}

/** One bar split into parts that add up to the whole, with a labelled key. */
export function PartsBar({ parts }: { parts: { label: string; value: number; color: string }[] }) {
  const total = parts.reduce((a, p) => a + p.value, 0);
  if (!total) return <p className="py-6 text-center text-[13px] text-muted-foreground">No tasks yet.</p>;
  return (
    <div className="flex flex-col gap-4">
      <div className="flex h-4 gap-0.5" role="img" aria-label={parts.map((p) => `${p.label} ${p.value}`).join(", ")}>
        {parts.filter((p) => p.value).map((p) => (
          <span key={p.label} title={`${p.label}: ${p.value}`} className="h-full rounded-[3px] first:rounded-l-[4px] last:rounded-r-[4px]" style={{ width: `${(p.value / total) * 100}%`, background: p.color }} />
        ))}
      </div>
      <ul className="grid grid-cols-2 gap-x-6 gap-y-2 text-[13px]">
        {parts.map((p) => (
          <li key={p.label} className="flex items-center gap-2">
            <span className="size-2.5 rounded-sm" style={{ background: p.color }} /><span className="flex-1">{p.label}</span>
            <span className="tabular-nums">{p.value}</span><span className="w-10 text-right text-xs text-muted-foreground tabular-nums">{Math.round((p.value / total) * 100)}%</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
