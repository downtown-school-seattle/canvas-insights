// The 4-year planner's arithmetic: credits as fractions, subject colours,
// what usually comes next, and how a sample plan fills itself in.

export const LIST = "/api/planner";

const FRAC: Record<string, string> = { 0.25: "¼", 0.5: "½", 0.75: "¾" };
export function fmt(n: number) {
  n = Math.round((Number(n) || 0) * 4) / 4;
  const whole = Math.floor(n), part = n - whole;
  if (!part) return String(whole);
  return (whole ? String(whole) : "") + FRAC[part];
}
export const credits = (n: number) => `${fmt(n)} ${n > 0 && n <= 1 ? "credit" : "credits"}`;
const KNOWN = ["english", "language", "math", "science", "history", "art", "health", "pe", "interdisciplinary", "electives"];
export const subjClass = (id: string) => `s-${KNOWN.includes(id) ? id : "other"}`;
export const isGoa = (c: any) => !!c && c.provider === "goa";
export const nameOf = (i: any) => i.name || i.code || "Course";
export const OTHER_LABEL = "Art, PE, health and more";
export const summerLabel = (col: any) => `Summer before grade ${col.grade}`;
export const when = (iso?: string) => (iso ? new Date(iso).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" }) : "");

export function reqName(base: any, id: string) { const r = (base.requirements || []).find((x: any) => x.id === id); return r ? r.name : "Electives"; }
export const coreIds = (base: any) => new Set<string>((base.requirements || []).filter((r: any) => r.core).map((r: any) => r.id));
export const beforeEntry = (base: any): any[] => base.before_entry || [];

export function planCourse(i: any) {
  return { id: i.id, code: i.code, name: i.name, subject: i.subject, credits: i.credits, provider: i.provider || "", summer: !!i.summer, where: i.where || "", auto: !!i.auto };
}

export function codeStep(code?: string) {
  const m = /^([A-Za-z]+)\s?(\d)/.exec(code || "");
  return m ? { prefix: m[1].toUpperCase(), level: Number(m[2]) } : null;
}

export type Option = { c: any; rank: "next" | "also" | "later"; why: string };

/** A subject's courses for one student: "next" (the usual next step), "also" (open now), "later" (needs something first). */
export function options(base: any, subject: string, taken: Set<string>, planned: Set<string>): Option[] {
  const cat = (base.catalog || []).filter((c: any) => c.subject === subject && !planned.has(c.code.toLowerCase()) && !taken.has(c.code.toLowerCase()));
  const steps: Record<string, number> = {};
  for (const code of taken) { const st = codeStep(code); if (st) steps[st.prefix] = Math.max(steps[st.prefix] || 0, st.level); }
  const lowest: Record<string, number> = {};
  for (const c of cat) { const st = codeStep(c.code); if (st) lowest[st.prefix] = Math.min(lowest[st.prefix] || 99, st.level); }
  const anyTaken = Object.keys(steps).length > 0;
  const order = ["next", "also", "later"];
  return cat.map((c: any): Option => {
    const after = (c.after || []).map((x: string) => x.toLowerCase());
    if (after.length) { const met = after.some((x: string) => taken.has(x)); return { c, rank: met ? "next" : "later", why: met ? "" : `After ${c.after.join(" or ")}` }; }
    const st = codeStep(c.code);
    if (st && steps[st.prefix] !== undefined) {
      if (st.level === steps[st.prefix] + 1) return { c, rank: "next", why: "" };
      if (st.level <= steps[st.prefix]) return { c, rank: "also", why: "" };
      return { c, rank: "later", why: `After level ${st.level - 1}` };
    }
    if (st && !anyTaken && st.level === lowest[st.prefix]) return { c, rank: "next", why: "" };
    if (st && anyTaken && lowest[st.prefix] === st.level) return { c, rank: "also", why: "" };
    return { c, rank: st && st.level > (lowest[st.prefix] || 0) ? "later" : "also", why: "" };
  }).sort((a: Option, b: Option) => order.indexOf(a.rank) - order.indexOf(b.rank) || a.c.code.localeCompare(b.c.code));
}

/**
 * Sample plans fill themselves in: each later year gets the usual next course
 * in each subject (marked Suggested). Chosen courses stay put; a removed
 * suggestion keeps that subject empty that year. Returns the years to save.
 */
export function flowPlan(base: any, p: any) {
  const taken = new Set<string>(beforeEntry(base).map((c) => c.code.toLowerCase()));
  const active = new Set<string>();
  const note = (i: any) => { const c = (i.code || "").toLowerCase(); if (c) { taken.add(c); if (codeStep(i.code)) active.add(i.subject); } };
  const changes: { year: string; courses: any[] }[] = [];
  for (const col of p.columns) {
    const plannable = !col.before_entry && col.when !== "past";
    if (!plannable) { col.items.filter((i: any) => i.status !== "none").forEach(note); continue; }
    const fixed = col.items.filter((i: any) => !(i.source === "plan" && i.auto));
    const have = new Set(fixed.map((i: any) => i.subject));
    const skip = new Set(col.plan.no_flow || []);
    const plannedHere = new Set<string>(fixed.map((i: any) => (i.code || "").toLowerCase()).filter(Boolean));
    const autos: any[] = [];
    for (const subject of active) {
      if (have.has(subject) || skip.has(subject)) continue;
      const pick = options(base, subject, taken, plannedHere).find((o) => o.rank === "next");
      if (pick) { autos.push({ ...pick.c, id: "", auto: true }); plannedHere.add(pick.c.code.toLowerCase()); }
    }
    const before = col.items.filter((i: any) => i.source === "plan" && i.auto).map((i: any) => i.code).sort().join("|");
    const after = autos.map((i) => i.code).sort().join("|");
    if (before !== after) changes.push({ year: col.year, courses: fixed.filter((i: any) => i.source === "plan").map(planCourse).concat(autos) });
    fixed.concat(autos).forEach(note);
  }
  return changes;
}
