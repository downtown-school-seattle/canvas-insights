// Dates as Docket words them (the same rules as app/dates.py). Dates are plain
// YYYY-MM-DD days, so they're read as local days, never shifted by time zones.
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

export function parse(iso: string | null | undefined): Date | null {
  if (!iso) return null;
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso);
  if (!m) return null;
  return new Date(+m[1], +m[2] - 1, +m[3]);
}

export function iso(d: Date): string {
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
}

export function addDays(isoDay: string, n: number): string {
  const d = parse(isoDay)!;
  d.setDate(d.getDate() + n);
  return iso(d);
}

export function daysBetween(a: string, b: string): number {
  return Math.round((parse(b)!.getTime() - parse(a)!.getTime()) / 86_400_000);
}

/** Monday is the first day of the week, as on the server. */
function weekday(d: Date) {
  return (d.getDay() + 6) % 7;
}

export type DueGroup = "overdue" | "today" | "week" | "later" | "none";

export function dueGroup(due: string | null, today: string): DueGroup {
  const d = parse(due);
  if (!d) return "none";
  const t = parse(today)!;
  if (d < t) return "overdue";
  if (d.getTime() === t.getTime()) return "today";
  const end = new Date(t);
  end.setDate(t.getDate() + 6 - weekday(t));
  return d <= end ? "week" : "later";
}

export function short(value: string | null, today: string): string {
  const d = parse(value);
  if (!d) return "No date";
  const t = parse(today)!;
  const diff = Math.round((d.getTime() - t.getTime()) / 86_400_000);
  if (diff === 0) return "Today";
  if (diff === 1) return "Tomorrow";
  if (diff === -1) return "Yesterday";
  if (diff > 0 && diff <= 6) return DAYS[d.getDay()];
  if (d.getFullYear() === t.getFullYear()) return `${MONTHS[d.getMonth()]} ${d.getDate()}`;
  return `${MONTHS[d.getMonth()]} ${d.getDate()}, ${d.getFullYear()}`;
}

/** A start-to-due span, short: "Dec 23 – Jan 1, 2027", "Jan 7 – 17". */
export function span(start: string, due: string, today: string): string {
  const a = parse(start), b = parse(due), t = parse(today);
  if (!a || !b || !t) return short(due, today);
  const nearA = short(start, today), nearB = short(due, today);
  if (!/\d/.test(nearA) || !/\d/.test(nearB)) return `${nearA} – ${nearB}`; // Today, Fri...
  const year = b.getFullYear() !== t.getFullYear() ? `, ${b.getFullYear()}` : "";
  const end = a.getMonth() === b.getMonth() && a.getFullYear() === b.getFullYear() ? `${b.getDate()}` : `${MONTHS[b.getMonth()]} ${b.getDate()}`;
  return `${MONTHS[a.getMonth()]} ${a.getDate()} – ${end}${year}`;
}

/** "Oct 19": a day without its year, for chart labels. */
export function monthDay(value: string): string {
  const d = parse(value);
  return d ? `${MONTHS[d.getMonth()]} ${d.getDate()}` : "";
}

export function long(value: string | null): string {
  const d = parse(value);
  return d ? `${DAYS[d.getDay()]}, ${MONTHS[d.getMonth()]} ${d.getDate()}, ${d.getFullYear()}` : "";
}

/** "3 min ago", "Yesterday", "Mar 4" for a moment (an ISO time from the server). */
export function ago(when: string | null | undefined): string {
  if (!when) return "";
  const t = new Date(when);
  if (isNaN(t.getTime())) return "";
  const s = (Date.now() - t.getTime()) / 1000;
  if (s < 60) return "Just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  if (s < 172800) return "Yesterday";
  const now = new Date();
  return t.getFullYear() === now.getFullYear()
    ? `${MONTHS[t.getMonth()]} ${t.getDate()}`
    : `${MONTHS[t.getMonth()]} ${t.getDate()}, ${t.getFullYear()}`;
}

export function exact(when: string | null | undefined): string {
  if (!when) return "";
  const t = new Date(when);
  return isNaN(t.getTime()) ? "" : t.toLocaleString();
}
