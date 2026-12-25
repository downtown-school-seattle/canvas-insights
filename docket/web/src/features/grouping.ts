// How a project's tasks are grouped into list sections or board columns, and what
// moving a task into a group changes.
import { dueGroup, type DueGroup } from "@/dates";
import type { Project, Status, Task } from "@/types";

export type GroupBy = "section" | "status" | "priority" | "assignee" | "due";
export interface Group {
  id: string; title: string; tasks: Task[];
  /** What a task dropped or added here gets. Null: can't drop here (the grouping is read-only). */
  change: Record<string, unknown> | null;
  tone?: Status | "high" | "normal" | "low" | "overdue";
  sectionId?: string | null;
}

export const GROUP_LABEL: Record<GroupBy, string> = { section: "Sections", status: "Status", priority: "Priority", assignee: "Assignee", due: "Due date" };

const STATUSES: [Status, string][] = [["todo", "To do"], ["doing", "In progress"], ["waiting", "Waiting"], ["done", "Done"]];
const PRIORITIES: [string, string][] = [["high", "High"], ["normal", "Medium"], ["low", "Low"]];
const DUES: [DueGroup | "done", string][] = [["overdue", "Overdue"], ["today", "Today"], ["week", "This week"], ["later", "Later"], ["none", "No due date"], ["done", "Done"]];

export function byRank(a: Task, b: Task) {
  return a.rank - b.rank;
}

export function groupTasks(tasks: Task[], by: GroupBy, project: Project | null, today: string, nameOf: (e: string) => string): Group[] {
  if (by === "section" && project) {
    const known = new Set(project.sections.map((s) => s.id));
    const loose = tasks.filter((t) => !t.section_id || !known.has(t.section_id));
    // Tasks in no section come after the named ones (and only show when there are some).
    const none: Group = { id: "s:", title: project.sections.length ? "No section" : "Tasks", tasks: loose, change: { section_id: null }, sectionId: null };
    return [
      ...project.sections.map((s) => ({ id: "s:" + s.id, title: s.name, tasks: tasks.filter((t) => t.section_id === s.id), change: { section_id: s.id }, sectionId: s.id })),
      ...(loose.length || !project.sections.length ? [none] : []),
    ];
  }
  if (by === "status") return STATUSES.map(([k, l]) => ({ id: "st:" + k, title: l, tasks: tasks.filter((t) => t.status === k), change: { status: k }, tone: k }));
  if (by === "priority") return PRIORITIES.map(([k, l]) => ({ id: "pr:" + k, title: l, tasks: tasks.filter((t) => t.priority === k), change: { priority: k }, tone: k as Group["tone"] }));
  if (by === "due") {
    return DUES.map(([k, l]) => ({ id: "d:" + k, title: l, change: null, tone: k === "overdue" ? "overdue" as const : undefined,
      tasks: tasks.filter((t) => (k === "done" ? t.status === "done" : t.status !== "done" && dueGroup(t.due, today) === k)) }));
  }
  // assignee
  const people = [...new Set(tasks.flatMap((t) => t.assignees))].sort((a, b) => nameOf(a).localeCompare(nameOf(b)));
  return [
    ...people.map((e) => ({ id: "a:" + e, title: nameOf(e), tasks: tasks.filter((t) => t.assignees.includes(e)), change: { assignees: [e] } })),
    { id: "a:", title: "No assignee", tasks: tasks.filter((t) => !t.assignees.length), change: { assignees: [] } },
  ];
}

/** Where a task lands when dropped just before `beforeKey` (or at the end) of a group. */
export function placement(group: Task[], moving: string, beforeKey: string | null): { before?: string; after?: string; rank: number } {
  const list = group.filter((t) => t.key !== moving);
  const i = beforeKey ? list.findIndex((t) => t.key === beforeKey) : list.length;
  const at = i < 0 ? list.length : i;
  const prev = list[at - 1], next = list[at];
  const rank = prev && next ? (prev.rank + next.rank) / 2 : prev ? prev.rank + 1024 : next ? next.rank - 1024 : 1024;
  return next ? { before: next.key, rank } : prev ? { after: prev.key, rank } : { rank };
}
