// The project filters (the same rules as app/filters.py), applied in the browser so
// changing a filter is instant. They live in the address, so a filtered view can be shared.
import { addDays } from "./dates";
import type { Task } from "./types";

export interface Filters { who: string; status: string; label: string; due: string; sort: string }

export function readFilters(q: URLSearchParams): Filters {
  return { who: q.get("who") || "", status: q.get("status") || "", label: q.get("label") || "", due: q.get("due") || "", sort: q.get("sort") || "manual" };
}

export function anyFilter(f: Filters) {
  return !!(f.who || f.status || f.label || f.due);
}

const PRIORITY: Record<string, number> = { high: 0, normal: 1, low: 2 };
const STATUS: Record<string, number> = { todo: 0, doing: 1, waiting: 2, done: 3 };
const num = (t: Task) => parseInt(t.key.split("-")[1] || "0", 10);

export function applyFilters(tasks: Task[], f: Filters, me: string, today: string): Task[] {
  const week = addDays(today, 7);
  const out = tasks.filter((t) => {
    if (f.who === "me" && !t.assignees.includes(me)) return false;
    if (f.who === "nobody" && t.assignees.length) return false;
    if (f.who && !["me", "nobody"].includes(f.who) && !t.assignees.includes(f.who)) return false;
    if (f.status && t.status !== f.status) return false;
    if (f.label && !t.labels.includes(f.label)) return false;
    if (f.due === "overdue" && !(t.due && t.due < today && t.status !== "done")) return false;
    if (f.due === "week" && !(t.due && today <= t.due && t.due <= week)) return false;
    if (f.due === "none" && t.due) return false;
    return true;
  });
  return sortTasks(out, f.sort);
}

export function sortTasks(tasks: Task[], how: string): Task[] {
  const by = (fn: (t: Task) => (string | number)[]) => [...tasks].sort((a, b) => {
    const x = fn(a), y = fn(b);
    for (let i = 0; i < x.length; i++) if (x[i] !== y[i]) return x[i] < y[i] ? -1 : 1;
    return 0;
  });
  if (how === "manual") return [...tasks].sort((a, b) => a.rank - b.rank);
  if (how === "priority") return by((t) => [PRIORITY[t.priority] ?? 1, t.due || "9999", num(t)]);
  if (how === "status") return by((t) => [STATUS[t.status] ?? 0, t.due || "9999", num(t)]);
  if (how === "title") return by((t) => [t.title.toLowerCase()]);
  if (how === "updated" || how === "created") return by((t) => [String(t[how] || "")]).reverse();
  return by((t) => [t.due || "9999-12-31", PRIORITY[t.priority] ?? 1, num(t)]);
}
