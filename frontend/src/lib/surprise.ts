// Little surprises: rare, quiet touches that never get in the way. Each person
// can switch them off in Your settings; students never see them, and none of
// them makes a sound, blocks a task or moves something about to be clicked.

import { boot } from "./boot";

export function surprisesOn(): boolean {
  const b = boot();
  return (b.ui as { surprises?: string }).surprises !== "off" && !b.user.student;
}

/** True the first time this key is seen in this browser (then never again). */
export function firstTime(key: string): boolean {
  try {
    const k = `insights:once:${key}`;
    if (localStorage.getItem(k)) return false;
    localStorage.setItem(k, "1");
    return true;
  } catch {
    return false;
  }
}

/** Now and then (about one time in five), the playful line instead of the plain one. */
export function playful(plain: string, fun: string): string {
  return surprisesOn() && Math.random() < 0.2 ? fun : plain;
}

export const UNDONE = ["Undone. Nobody saw a thing.", "Undone. As you were."];
export const undone = (plain = "Undone.") => playful(plain, UNDONE[Math.floor(Math.random() * UNDONE.length)]);

// Accent colours for "recess" and the wordmark's colour of the day: the stripe
// and marks only, never text, so nothing's harder to read.
const ACCENTS = ["#c0622b", "#7656a8", "#2f8a8a", "#b2427d", "#5a6b2f", "#d19a1c"];
const KEY = "insights:accent";

export function applyAccent() {
  let c: string | null = null;
  try { c = sessionStorage.getItem(KEY); } catch { /* storage off */ }
  const root = document.documentElement;
  if (c && surprisesOn()) root.style.setProperty("--brand", c);
  else root.style.removeProperty("--brand");
}

/** Recess: the next accent colour for this tab, and back to the school's after the last. */
export function recess(): string {
  let i = -1;
  try { i = ACCENTS.indexOf(sessionStorage.getItem(KEY) || ""); } catch { /* storage off */ }
  const next = i + 1 < ACCENTS.length ? ACCENTS[i + 1] : null;
  try { if (next) sessionStorage.setItem(KEY, next); else sessionStorage.removeItem(KEY); } catch { /* storage off */ }
  applyAccent();
  return next ? "Recess! A new colour for this tab. Type recess again for another." : "Recess is over: the school's colour is back.";
}

/** The wordmark's colour of the day (the same all day, for everyone). */
export function colourOfTheDay() {
  const d = new Date();
  const day = Math.floor((d.getTime() - new Date(d.getFullYear(), 0, 0).getTime()) / 86400000);
  try { sessionStorage.setItem(KEY, ACCENTS[day % ACCENTS.length]); } catch { /* storage off */ }
  applyAccent();
}

// --- School-year milestones on the year strip ---------------------------------------

type Span = { start: string; end: string };
export type Milestone = { day: string; text: string };

const iso = (d: Date) => d.toISOString().slice(0, 10);
const parse = (s: string) => new Date(`${s}T12:00:00Z`);

/** The 100th school day, the last day before winter break, and the last day of school. */
export function milestones(terms: Span[], breaks: (Span & { name: string })[]): Milestone[] {
  if (!terms.length) return [];
  const first = terms.reduce((a, t) => (t.start < a ? t.start : a), terms[0].start);
  const last = terms.reduce((a, t) => (t.end > a ? t.end : a), terms[0].end);
  const off = (s: string) => breaks.some((b) => b.start <= s && b.end >= s);
  const inTerm = (s: string) => terms.some((t) => t.start <= s && t.end >= s);
  const days: string[] = [];
  for (let d = parse(first); iso(d) <= last; d = new Date(d.getTime() + 86400000)) {
    const s = iso(d);
    const wd = d.getUTCDay();
    if (wd !== 0 && wd !== 6 && inTerm(s) && !off(s)) days.push(s);
  }
  const out: Milestone[] = [];
  if (days.length > 100) out.push({ day: days[99], text: "Day 100. Halfway-ish." });
  const winter = breaks.find((b) => b.start.slice(5, 7) === "12" || (b.start <= `${b.start.slice(0, 4)}-12-25` && b.end >= `${b.start.slice(0, 4)}-12-25`));
  if (winter) {
    const before = days.filter((d) => d < winter.start).pop();
    if (before) out.push({ day: before, text: "Last day before winter break. Go home on time." });
  }
  if (days.length) out.push({ day: days[days.length - 1], text: "Last day of school. You made it." });
  return out;
}
