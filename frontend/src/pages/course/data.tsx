// The course view's data: /api/courses/<id>/insights for the chosen
// section or tag, kind of work and grading period, as on the classic page.

import { createContext, useContext } from "react";
import { safeUrl } from "../requests/util";

export type Comment = { text: string; author?: string; at?: string; by_student?: boolean };
export type Row = { assignment_id: number; name: string; url?: string; kind?: string; due_at?: string; score?: number | null; points?: number; pct?: number | null;
  late?: boolean; missing?: boolean; excused?: boolean; comments: Comment[]; rubric: { criterion: string; points?: number | null; comments?: string }[]; tags?: string[] };
export type Student = { student_id: number; name: string; sortable_name: string; sections: string[]; current_score: number | null; comment_count: number;
  flags: { key: string; label: string; detail: string }[]; feedback: Row[]; diff_tags: string[]; group_keys: string[]; averages: { S: number | null; F: number | null; all: number | null } };
export type Group = { key: string; label: string; short?: string; set?: string; type: string; students: number };

export type CourseData = {
  course: { name: string }; canvas_url: string; generated_at: string; school?: { timezone: string };
  selected: { group: string; tag: string; period: string | null };
  groups: Group[]; tags: { key: string; label: string; type: string; count: number }[]; periods?: { key: string; label: string; current?: boolean }[];
  students: { students: Student[]; thresholds: Record<string, number>; flag_labels: Record<string, string> };
  views: Record<string, Record<string, { feedback: any; missing: any; blind_spots: any }>>;
  readiness?: any; diff_tags_note?: string;
};

type Ctx = { id: string; d: CourseData; tz: string | undefined; tag: string; group: string;
  setGroup: (k: string) => void; date: (iso?: string) => string; sg: (assignmentId: number, studentId?: number) => string | null };
export const CourseCtx = createContext<Ctx | null>(null);
export const useCourse = () => useContext(CourseCtx)!;

export const pct = (p: number | null | undefined) => (p === null || p === undefined ? "–" : Math.round(p) + "%");
export const share = (x: number | null | undefined) => (x === null || x === undefined ? "–" : Math.round(x * 100) + "%");
export const plural = (n: number, one: string, many?: string) => `${n} ${n === 1 ? one : many || one + "s"}`;
export function days(n: number | null | undefined) {
  if (n === null || n === undefined) return "–";
  if (n < 1 / 24) return "under an hour";
  if (n < 1) return Math.round(n * 24) + " hr";
  return n.toFixed(1) + " days";
}
export function average(rows: Row[]) {
  let earned = 0, possible = 0;
  for (const r of rows) if (r.pct !== null && r.pct !== undefined) { earned += r.score || 0; possible += r.points || 0; }
  return possible ? (100 * earned) / possible : null;
}

const KIND_NAMES: Record<string, string> = { S: "Summative", F: "Formative" };
export function Titled({ name, url, kind, children }: { name: string; url?: string; kind?: string; children?: React.ReactNode }) {
  const href = safeUrl(url);
  return (
    <span className="titled">
      {kind ? <span className={`kind kind-${kind}`} title={KIND_NAMES[kind]} aria-label={KIND_NAMES[kind]}>{kind}</span> : null}
      {href ? <a href={href} target="_blank" rel="noopener">{children ?? name}</a> : children ?? name}
    </span>
  );
}

export function SpeedGrader({ assignment, student, label = "SpeedGrader", strong }: { assignment: number; student?: number; label?: string; strong?: boolean }) {
  const { sg } = useCourse();
  const href = sg(assignment, student);
  return href ? <a className={"sg" + (strong ? " strong" : "")} href={href} target="_blank" rel="noopener" title="Open in SpeedGrader">{label}</a> : null;
}

/** A student's differentiation tags; each filters the view to its students. */
export function DiffTags({ keys, limit }: { keys: string[]; limit?: number }) {
  const { d, setGroup } = useCourse();
  if (!keys?.length) return null;
  const shown = limit && keys.length > limit + 1 ? keys.slice(0, limit) : keys;
  const more = keys.length - shown.length;
  const g = (k: string) => d.groups.find((x) => x.key === k);
  return (
    <span className="dtags">
      {shown.map((k) => { const x = g(k); return x ? <button key={k} type="button" className="dtag" title={`${x.label}: show only these students`} onClick={(e) => { e.stopPropagation(); setGroup(k); }}>{x.short || x.label}</button> : null; })}
      {more ? <span className="dtag more" title={keys.slice(shown.length).map((k) => g(k)?.short || g(k)?.label || "").join("\n")}>+{more} more</span> : null}
    </span>
  );
}
