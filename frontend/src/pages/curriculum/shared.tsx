// What Scope & sequence's views share: the year's data, the shared lists,
// a course page's state, summative types, and documents. The classic
// page's styles (app.css) are reused, since app.css is on every page.

import { createContext, useContext } from "react";
import { plural } from "../../ui/basics";

export const LIST = "/api/curriculum";
export const listKey = (year: string) => `${LIST}${year ? `?year=${encodeURIComponent(year)}` : ""}`;

/** The year's data, with hidden courses kept apart (leads see them, to unhide them). */
export type Cur = any & { allCourses: any[]; courses: any[] };
export const CurCtx = createContext<{ data: Cur; key: string }>(null as any);
export const useCur = () => useContext(CurCtx);

export const safeUrl = (u: unknown) => (typeof u === "string" && /^https?:\/\//i.test(u) ? u : null);
export function CLink({ href, children }: { href?: string; children: React.ReactNode }) {
  const h = safeUrl(href);
  return h ? <a href={h} target="_blank" rel="noopener">{children}</a> : <>{children}</>;
}
export const fullDate = (iso?: string) => (iso ? new Date(iso).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" }) : "");
export const shortDate = (iso?: string) => (iso ? new Date(iso).toLocaleDateString(undefined, { month: "short", day: "numeric" }) : "No due date");
export const ago = (iso?: string) => (iso ? new Date(iso).toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }) : "");
export const uid = () => Math.random().toString(36).slice(2, 12);
export const gradeLabel = (g?: string) => (g ? `${/^\d+$/.test(g.trim()) ? "Grade " : "Grades "}${g}` : "");
export const editable = (d: Cur) => d.year === d.current_year;
export const byKey = (d: Cur, key: string) => d.courses.find((c: any) => c.key === key);
export const courseHref = (key: string) => `/curriculum/course/${encodeURIComponent(key)}`;

// --- Shared lists: list types (Skills, Themes, ...) and their items ----------------

export const kinds = (d: Cur): any[] => d.lists.kinds || [];
export const itemById = (d: Cur, id: string) => (d.lists.items || []).find((i: any) => i.id === id);
export function itemName(d: Cur, id: string) { const i = itemById(d, id); return i ? i.name + (i.retired ? " (retired)" : "") : null; }
export const checksOf = (u: any, kind: string): any[] => (u.checks || {})[kind] || [];
export const anyChecks = (d: Cur, u: any) => kinds(d).some((k) => checksOf(u, k.id).length);
export const checkCount = (d: Cur, u: any) => kinds(d).reduce((n, k) => n + checksOf(u, k.id).length, 0);
/** The items a course in this department picks from, grouped for display. */
export function groupsFor(d: Cur, kind: any, dept: string, keep?: Set<string>) {
  const all = (d.lists.items || []).filter((i: any) => i.kind === kind.id && (!i.retired || keep?.has(i.id)));
  if (!kind.per_department) return [{ label: kind.name, items: all }];
  return [
    { label: `School-wide ${kind.name.toLowerCase()}`, items: all.filter((i: any) => !i.department) },
    { label: `${dept} ${kind.name.toLowerCase()}`, items: all.filter((i: any) => i.department === dept) },
  ];
}

export const unitWritten = (d: Cur, u: any) => !!(u.title && u.description && anyChecks(d, u));
export function pageState(d: Cur, c: any) {
  const p = c.page;
  if (p.private) return { key: "draft", label: "Draft in progress" };
  if (!p.exists || (!p.units.length && !p.description)) return { key: "none", label: "Not started" };
  if (p.status === "reviewed") return { key: "reviewed", label: "Reviewed" };
  if (p.status === "ready") return { key: "ready", label: "Ready for review" };
  return { key: "draft", label: `Draft: ${p.units.filter((u: any) => unitWritten(d, u)).length} of ${plural(p.units.length, "unit")} written` };
}
export const Pill = ({ state }: { state: { key: string; label: string } }) => <span className={`pill pill-${state.key}`}>{state.label}</span>;

export const TYPE_ORDER = ["test", "writing", "project", "lab", "oral", "other"];
export function TypeBar({ c }: { c: any }) {
  const { data } = useCur();
  const counts: Record<string, number> = {};
  for (const it of c.summatives) counts[it.type] = (counts[it.type] || 0) + 1;
  const label = TYPE_ORDER.filter((t) => counts[t]).map((t) => `${counts[t]} ${data.types[t].toLowerCase()}`).join(", ");
  return (
    <span className="type-bar" role="img" aria-label={label || "No summatives"}>
      {TYPE_ORDER.filter((t) => counts[t]).map((t) => <span key={t} className={`type-seg type-${t}`} title={`${counts[t]} ${data.types[t].toLowerCase()}`} style={{ flexGrow: counts[t] }} />)}
    </span>
  );
}
export function TypeLegend() {
  const { data } = useCur();
  return <div className="legend">{TYPE_ORDER.map((t) => <span key={t} className="legend-item"><span className={`type-swatch type-${t}`} />{data.types[t]}</span>)}</div>;
}

// --- Documents (linked from Canvas, or pasted) --------------------------------------

const DOC_KINDS: Record<string, string> = { doc: "Doc", sheet: "Sheet", slides: "Slides", form: "Form", drawing: "Drawing", folder: "Folder", file: "File", pdf: "PDF", video: "Video", image: "Image", site: "Site", link: "Link" };
export const DocKind = ({ d }: { d: any }) => <span className="doc-kind">{DOC_KINDS[d.kind] || "Link"}</span>;
export const DocLink = ({ d }: { d: any }) => <span className="doc-line"><DocKind d={d} /> <CLink href={d.url}>{d.title || d.link_text || d.url}</CLink></span>;
export const unitDoc = (d: any) => ({ key: d.key, url: d.url, title: d.title || d.link_text || d.url, kind: d.kind || "link" });
export function accessNote(d: any) {
  if (d.open === false) return { warn: true, text: "You can't open this in Drive" };
  if (!d.access) return null;
  if (d.access === "anyone") return { warn: false, text: "Anyone with the link" };
  if (d.access.indexOf("domain:") === 0) return { warn: false, text: `Anyone at ${d.access.slice(7)}` };
  return { warn: true, text: "Only people it's shared with" };
}
export function placeText(year: string, p: any) {
  const from = p.course && p.course.indexOf(year) !== 0 ? ` (${p.course})` : "";
  if (p.where === "module") return `Linked in the module ${p.name}${from}`;
  if (p.where === "assignment") return `In the assignment ${p.name}${from}`;
  if (p.where === "page") return `On the page ${p.name}${from}`;
  return `In the syllabus${from}`;
}
