// Changes to tasks, shown at once everywhere the task appears, then confirmed by the server.
import { del, patch, post, upload } from "./api";
import { mutate, mutateEverywhere, refresh, setData } from "./data";
import type { Level, ProjectRef, Task, TaskDetail } from "./types";
import { toast } from "./components/toast";

export function canEdit(p: { own: boolean; level: Level | null; archived?: boolean }) {
  return !p.archived && (p.own || p.level === "edit" || p.level === "lead");
}
export function canComment(p: { own: boolean; level: Level | null; archived?: boolean }) {
  return !p.archived && (p.own || p.level === "comment" || p.level === "edit" || p.level === "lead");
}

function showLocally(key: string, changes: Partial<Task>) {
  const fix = (t: any) => (t && t.key === key ? { ...t, ...changes } : t);
  mutateEverywhere((data: any) => {
    if (!data || typeof data !== "object") return data;
    let out = data;
    if (Array.isArray(data.tasks) && data.tasks.some((t: any) => t.key === key)) out = { ...out, tasks: data.tasks.map(fix) };
    if (data.task && data.task.key === key) out = { ...out, task: fix(data.task) };
    if (Array.isArray(data.subtasks) && data.subtasks.some((t: any) => t.key === key)) out = { ...out, subtasks: data.subtasks.map(fix) };
    return out;
  });
}

export async function updateTask(key: string, changes: Record<string, unknown>, quiet = false): Promise<TaskDetail | null> {
  showLocally(key, changes as Partial<Task>);
  try {
    const d = await patch<TaskDetail>(`/tasks/${key}`, changes);
    setData(`/tasks/${key}`, d);
    if (d.note) toast(d.note);
    refresh();
    return d;
  } catch (e) {
    if (!quiet) toast((e as Error).message, "error");
    refresh();
    return null;
  }
}

/** Done or not done, with an Undo, as Asana does. */
export async function toggleDone(t: { key: string; title: string; status: string; repeat?: string }) {
  const was = t.status;
  const status = was === "done" ? "todo" : "done";
  const ok = await updateTask(t.key, { status });
  if (ok && status === "done") {
    toast(t.repeat ? `Done. The next one is ready.` : `“${t.title}” is done.`, "ok", { label: "Undo", run: () => void updateTask(t.key, { status: was }) });
  }
}

let pendingId = 0;

/**
 * Add a task. With `show`, it appears at once in those cached lists (dimmed until
 * the server has saved it), so typing a few tasks in a row feels instant.
 */
export async function addTask(
  body: { title: string; project?: string; due?: string | null; status?: string; assignees?: string[]; parent?: string;
          section_id?: string | null; priority?: string; after?: string },
  show?: { paths: string[]; project: ProjectRef; me: string },
) {
  if (show) {
    const id = `pending-${++pendingId}`;
    const t: Task = {
      id, key: id, title: body.title, status: (body.status || "todo") as Task["status"], priority: "normal",
      assignees: body.assignees ?? [show.me], start: null, due: body.due ?? null, labels: [], repeat: "", parent_id: null,
      milestone_id: null, section_id: body.section_id ?? null, rank: Number.MAX_SAFE_INTEGER, checklist_done: 0,
      checklist_total: 0, links_count: 0, updated: null, created: null, done_at: null, project: show.project,
    };
    for (const p of show.paths) mutate<{ tasks: Task[] }>(p, (d) => ({ ...d, tasks: [...d.tasks, t] }));
  }
  try {
    const r = await post<{ task: Task }>("/tasks", body);
    refresh();
    return r.task;
  } catch (e) {
    toast((e as Error).message, "error");
    refresh();
    return null;
  }
}

export async function taskAction(key: string, path: string, body: unknown = {}, method: "POST" | "PATCH" | "DELETE" = "POST") {
  try {
    const d = method === "DELETE" ? await del<TaskDetail>(`/tasks/${key}${path}`)
      : method === "PATCH" ? await patch<TaskDetail>(`/tasks/${key}${path}`, body)
      : await post<TaskDetail>(`/tasks/${key}${path}`, body);
    setData(`/tasks/${key}`, d);
    if (d.note) toast(d.note);
    refresh();
    return d;
  } catch (e) {
    toast((e as Error).message, "error");
    return null;
  }
}

/**
 * A drag: a new place in the custom order (just after `after` or before `before`), and
 * maybe a new section, status, assignees, priority or due date. `rank` is where it now
 * sits, worked out by the caller, so the list reorders before the server answers.
 */
export async function moveTask(key: string, where: { before?: string; after?: string; rank?: number }, changes: Record<string, unknown> = {}) {
  showLocally(key, { ...(changes as Partial<Task>), ...(where.rank !== undefined ? { rank: where.rank } : {}) });
  try {
    const d = await post<TaskDetail>(`/tasks/${key}/move`, { before: where.before, after: where.after, ...changes });
    setData(`/tasks/${key}`, d);
    refresh();
    return true;
  } catch (e) {
    toast((e as Error).message, "error");
    refresh();
    return false;
  }
}

/** Change or delete many tasks at once. */
export async function bulkChange(keys: string[], changes: Record<string, unknown> | "delete") {
  if (changes !== "delete") for (const k of keys) showLocally(k, changes as Partial<Task>);
  try {
    const r = await post<{ done: string[]; failed: { key: string; error: string }[] }>("/tasks/bulk",
      changes === "delete" ? { keys, delete: true } : { keys, changes });
    refresh();
    const n = r.done.length;
    if (r.failed.length) toast(`${n} changed. ${r.failed.length} couldn't be: ${r.failed[0].error}`, "error");
    else toast(changes === "delete" ? `Deleted ${n} task${n === 1 ? "" : "s"}.` : `Updated ${n} task${n === 1 ? "" : "s"}.`);
    return r;
  } catch (e) {
    toast((e as Error).message, "error");
    refresh();
    return null;
  }
}

export async function uploadFile(key: string, file: File) {
  try {
    const d = await upload<TaskDetail>(`/tasks/${key}/upload`, file);
    setData(`/tasks/${key}`, d);
    toast(d.note || `Attached ${file.name}.`);
    refresh();
    return true;
  } catch (e) {
    toast((e as Error).message, "error");
    return false;
  }
}
