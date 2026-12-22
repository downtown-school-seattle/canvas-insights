// A student's mark, the same everywhere a student appears: their initials
// in a circle, its ring telling how they're doing where the list knows
// (red: flagged, amber: worth a look, green: on track), and, where the
// term's numbers are already loaded, a small line of their grades so far
// with absences as dots beneath.

import { useQuery } from "@tanstack/react-query";
import type { ReactNode } from "react";

export type Tone = "red" | "amber" | "green" | undefined;

export function initials(name: string) {
  const parts = (name || "").replace(/\(.*?\)/g, "").trim().split(/\s+/).filter(Boolean);
  if (!parts.length) return "?";
  return ((parts[0][0] || "") + (parts.length > 1 ? parts[parts.length - 1][0] : "")).toUpperCase();
}

export function Mark({ name, tone, size = "sm" }: { name: string; tone?: Tone; size?: "sm" | "lg" }) {
  return <span className={`u-mark ${size}${tone ? ` t-${tone}` : ""}`} aria-hidden="true">{initials(name)}</span>;
}

/** A name with its mark, for a list's first column. */
export function Who({ name, tone, toneLabel, children }: { name: string; tone?: Tone; toneLabel?: string; children: ReactNode }) {
  return <span className="u-who"><Mark name={name} tone={tone} /><span className="u-who-text">{children}{tone && toneLabel ? <span className="u-hide"> ({toneLabel})</span> : null}</span></span>;
}

/** The term so far, small: the running grade as a line, absences as dots. */
/** `fit`: scale to this student's own range (at least 10 points tall) instead of 0–100%, so a change shows. */
export function TermLine({ grades, absent, low, label, fit }: { grades: (number | null)[]; absent?: number[]; low?: number; label: string; fit?: boolean }) {
  const W = 96, H = 22, n = grades.length;
  if (n < 2) return null;
  const seen = grades.filter((v): v is number => v !== null && v !== undefined);
  let lo = 0, hi = 100;
  if (fit && seen.length) {
    lo = Math.min(...seen); hi = Math.max(...seen);
    const pad = Math.max(0, 10 - (hi - lo)) / 2;
    lo = Math.max(0, lo - pad); hi = Math.min(100, hi + pad);
    if (hi - lo < 10) { if (lo === 0) hi = 10; else lo = hi - 10; }
  }
  const x = (i: number) => 2 + (i / (n - 1)) * (W - 4);
  const y = (v: number) => 2 + (1 - (Math.max(lo, Math.min(hi, v)) - lo) / (hi - lo)) * (H - 9);
  let d = "";
  grades.forEach((v, i) => { if (v !== null && v !== undefined) d += `${d ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`; });
  const last = [...grades].reverse().find((v) => v !== null && v !== undefined) as number | undefined;
  return (
    <svg className="u-termline" viewBox={`0 0 ${W} ${H}`} width={W} height={H} role="img" aria-label={label}>
      {low && low >= lo && low <= hi ? <line x1={0} x2={W} y1={y(low)} y2={y(low)} className="low" /> : null}
      <path d={d} className={last !== undefined && low && last < low ? "line low-now" : "line"} />
      {(absent || []).map((a, i) => (a ? <circle key={i} cx={x(i)} cy={H - 2.5} r={Math.min(2.5, 1.2 + a * 0.4)} className="abs" /> : null))}
    </svg>
  );
}

/** A student's mark for a panel or page head, with their term so far once it's been read. */
/** `read`: read the term from Canvas if it isn't loaded yet; otherwise only show it when it is. */
export function StudentLead({ sid, name, tone, read = true }: { sid?: string | number; name: string; tone?: Tone; read?: boolean }) {
  const q = useQuery<any>({ queryKey: [`/api/students/${encodeURIComponent(String(sid))}/term`], enabled: read && !!sid, staleTime: 5 * 60_000, retry: false });
  const d = q.data;
  return (
    <span className="u-lead">
      <Mark name={name} tone={tone} size="lg" />
      {d && d.weeks?.length > 1 ? <TermLine grades={d.average} absent={d.absent} low={d.low_grade}
        label={`Running grade this term${d.average.filter((v: any) => v !== null).length ? `, now ${Math.round([...d.average].reverse().find((v: any) => v !== null))}%` : ""}; ${d.absent.reduce((a: number, b: number) => a + b, 0)} days absent`} /> : null}
    </span>
  );
}
