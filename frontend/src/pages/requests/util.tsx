// Requests' shared words, dates and pieces. Dates are in the school's time
// zone (from /api/requests/me), as on the classic page.

import { createContext, useContext } from "react";
import { State } from "../../ui/asked";

export type Me = {
  student_courses: { id: number; name: string }[]; teacher_courses: { id: number; name: string }[];
  admin: boolean; settings: boolean; calendar: boolean; student_invites: boolean;
  sees_all?: { absences?: boolean; bookings?: boolean };
  changes?: { on: boolean; registrar?: boolean; advisor?: boolean };
  options: {
    timezone: string; reasons: string[]; lookahead_days: number; notice_hours: number; test_minutes: number; min_gap_minutes: number;
    accommodations: string[]; accommodation_notes: Record<string, string>; blocks: Record<string, number[]>;
    start_times: { time: string; label: string }[]; test_time_note?: string;
    mine?: { state: "off" | "tags" | "unread"; accommodations: string[] };
  };
};

export const MeCtx = createContext<Me | null>(null);
export const useMe = () => useContext(MeCtx)!;

export const COURSE_STATUS: Record<string, string> = { pending: "Waiting for approval", approved: "Approved", changes: "Changes requested" };
export const CHANGE_STATUS: Record<string, string> = { waiting: "Waiting for approvals", ready: "Approved: with the registrar", done: "Done", declined: "Declined", cancelled: "Cancelled" };
export const CHANGE_CLASS: Record<string, string> = { waiting: "pending", ready: "pending", done: "approved", declined: "changes", cancelled: "cancelled" };

export const plural = (n: number, one: string, many?: string) => `${n} ${n === 1 ? one : many || one + "s"}`;
export function day(iso: string) {
  if (!iso) return "";
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, d)).toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric", timeZone: "UTC" });
}
export const dates = (a: string, b: string) => (a === b ? day(a) : `${day(a)} to ${day(b)}`);
export function clock(hhmm: string) {
  if (!hhmm) return "";
  const [h, m] = hhmm.split(":").map(Number);
  return `${((h + 11) % 12) + 1}:${String(m).padStart(2, "0")} ${h < 12 ? "AM" : "PM"}`;
}
export const when = (iso: string, tz: string) =>
  new Date(iso).toLocaleString(undefined, { weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit", timeZone: tz });
export const todayIn = (tz: string) => new Date().toLocaleDateString("en-CA", { timeZone: tz });
export const localDue = (iso: string, tz: string) => new Date(iso).toLocaleDateString("en-CA", { timeZone: tz });
export function addDays(iso: string, n: number) {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, d + n)).toISOString().slice(0, 10);
}
/** "2026-12-04T23:59" in the school's zone -> "-08:00". */
export function offsetFor(local: string, tz: string) {
  const d = new Date(local + ":00Z");
  const parts = new Intl.DateTimeFormat("en-US", { timeZone: tz, timeZoneName: "longOffset" }).formatToParts(d);
  const off = parts.find((p) => p.type === "timeZoneName")?.value || "GMT";
  return off === "GMT" ? "Z" : off.replace("GMT", "");
}
export const safeUrl = (u: unknown) => (typeof u === "string" && /^https?:\/\//i.test(u) ? u : null);

export function bookingTime(b: { status: string; start?: string; second_start?: string }) {
  if (b.status === "needs_time" || !b.start) return "Time to be set";
  return clock(b.start) + (b.second_start ? ` and ${clock(b.second_start)}` : "");
}

export function CourseBadge({ c }: { c: { status: string; updated_after_decision?: boolean } }) {
  return <State kind={c.status}>{COURSE_STATUS[c.status]}{c.updated_after_decision ? ", plan updated since" : ""}</State>;
}
export function BookingBadge({ b }: { b: { status: string } }) {
  return <State kind={b.status}>{({ scheduled: "Booked", needs_time: "Needs a time", cancelled: "Cancelled" } as Record<string, string>)[b.status] || b.status}</State>;
}
export function Kind({ kind }: { kind?: string }) {
  const names: Record<string, string> = { S: "Summative", F: "Formative" };
  return kind ? <span className={`kind kind-${kind}`} title={names[kind]} aria-label={names[kind]}>{kind}</span> : <span className="kind kind-none" aria-hidden="true" />;
}
