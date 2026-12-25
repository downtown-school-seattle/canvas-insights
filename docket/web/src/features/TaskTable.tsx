// The list view, as in Asana: sections that fold, a row per task with its fields you can
// change in place, drag (by the handle) to reorder or move between sections, and
// Ctrl/Shift click to select several for the bulk bar.
import { DndContext, DragOverlay, PointerSensor, useDraggable, useDroppable, useSensor, useSensors, type DragEndEvent } from "@dnd-kit/core";
import { ChevronRightIcon, GripVerticalIcon, Link2Icon, ListChecksIcon, MoreHorizontalIcon, NetworkIcon, PlusIcon, RepeatIcon } from "lucide-react";
import { useMemo, useRef, useState, type ReactNode } from "react";
import { canEdit, moveTask, toggleDone, updateTask } from "@/actions";
import { useWidth } from "@/features/charts";
import { cn } from "@/lib/utils";
import { href, Link, openTask, usePlace } from "@/router";
import type { Task } from "@/types";
import { DueText, LabelChip, PriorityBadge, ProjectIcon, StatusBadge } from "@/components/common";
import { AssigneeField, ChoiceList, DateField, FieldPopover } from "@/components/pickers";
import { Checkbox } from "@/components/ui/menus";
import { placement, type Group } from "./grouping";
import { selectClick, useSelection } from "./selection";

export type Column = "assignee" | "due" | "priority" | "status" | "project" | "labels";
const WIDTH: Record<Column, string> = { assignee: "160px", due: "116px", priority: "100px", status: "128px", project: "170px", labels: "150px" };
const TITLE: Record<Column, string> = { assignee: "Assignee", due: "Due date", priority: "Priority", status: "Status", project: "Project", labels: "Labels" };

export function DoneCircle({ task, size = "md", disabled }: { task: Task; size?: "sm" | "md"; disabled?: boolean }) {
  const done = task.status === "done";
  return (
    <button type="button" disabled={disabled} aria-pressed={done} aria-label={done ? `Mark “${task.title}” not done` : `Mark “${task.title}” done`}
      onClick={(e) => { e.stopPropagation(); void toggleDone(task); }}
      className={cn("group/done flex shrink-0 items-center justify-center rounded-full border transition-colors disabled:pointer-events-none",
        size === "md" ? "size-[18px]" : "size-4",
        done ? "border-success bg-success text-white dark:text-neutral-900" : "border-muted-foreground/50 text-transparent hover:border-success hover:bg-success-soft hover:text-success")}>
      <svg viewBox="0 0 24 24" className="size-3" fill="none" stroke="currentColor" strokeWidth={3.5} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M5 12.5l4.5 4.5L19 7.5" /></svg>
    </button>
  );
}

export function TaskMeta({ task }: { task: Task }) {
  return (
    <>
      {!!task.subtasks_total && <span className="inline-flex items-center gap-0.5 text-xs text-muted-foreground" title="Subtasks done"><NetworkIcon className="size-3" />{task.subtasks_done}/{task.subtasks_total}</span>}
      {!!task.checklist_total && <span className="inline-flex items-center gap-0.5 text-xs text-muted-foreground" title="Steps done"><ListChecksIcon className="size-3" />{task.checklist_done}/{task.checklist_total}</span>}
      {!!task.links_count && <span className="inline-flex items-center gap-0.5 text-xs text-muted-foreground" title="Files and links"><Link2Icon className="size-3" />{task.links_count}</span>}
      {task.repeat && <RepeatIcon className="size-3 text-muted-foreground" aria-label="Repeats" />}
    </>
  );
}

const NAME_MIN = 300;
function fitColumns(columns: Column[], width: number): Column[] {
  if (!width || width < 672) return columns; // the stacked phone layout shows its own few details
  const kept: Column[] = [];
  let room = width - NAME_MIN;
  for (const c of columns) {
    const w = parseInt(WIDTH[c], 10);
    if (w > room) break;
    kept.push(c); room -= w;
  }
  return kept;
}

export function TaskTable({ groups, columns, people, draggable = false, onAdd, sectionTools, footer, emptyText, showKey = false }: {
  groups: Group[]; columns: Column[]; people?: string[]; draggable?: boolean;
  onAdd?: (group: Group, title: string) => Promise<unknown>; sectionTools?: (g: Group) => ReactNode; footer?: ReactNode;
  emptyText?: ReactNode; showKey?: boolean;
}) {
  const [closed, setClosed] = useState<Record<string, boolean>>(() => Object.fromEntries(groups.filter((g) => g.id === "st:done" || g.id === "d:done").map((g) => [g.id, true])));
  const [dragging, setDragging] = useState<Task | null>(null);
  const [over, setOver] = useState<string | null>(null);
  const sensors = useSensors(useSensor(PointerSensor, { activationConstraint: { distance: 4 } }));
  const order = useMemo(() => groups.flatMap((g) => (closed[g.id] ? [] : g.tasks.map((t) => t.key))), [groups, closed]);
  // On a narrower screen, keep the task name readable: drop the last columns that don't fit.
  const [boxRef, boxWidth] = useWidth<HTMLDivElement>();
  columns = fitColumns(columns, boxWidth);
  const template = `minmax(0,1fr) ${columns.map((c) => WIDTH[c]).join(" ")}`;

  const onEnd = (e: DragEndEvent) => {
    setDragging(null); setOver(null);
    const key = String(e.active.id);
    const target = e.over ? String(e.over.id) : null;
    if (!target) return;
    const [kind, id] = target.split("|");
    const group = groups.find((g) => (kind === "end" ? g.id === id : g.tasks.some((t) => t.key === id)));
    if (!group || !group.change) return;
    const task = groups.flatMap((g) => g.tasks).find((t) => t.key === key)!;
    const beforeKey = kind === "end" ? null : id;
    if (beforeKey === key) return;
    const where = placement(group.tasks, key, beforeKey);
    const changes = Object.fromEntries(Object.entries(group.change).filter(([f, v]) => JSON.stringify((task as any)[f]) !== JSON.stringify(v)));
    void moveTask(key, where, changes);
  };

  const body = (
    <div ref={boxRef} className="@container min-w-0 text-[13px]">
      <div aria-hidden="true" className="sticky top-0 z-10 hidden h-8 items-center border-b bg-background text-xs font-medium text-muted-foreground @2xl:grid"
        style={{ gridTemplateColumns: template }}>
        <span className="pl-10">Task name</span>
        {columns.map((c) => <span key={c} className="border-l px-2 leading-8">{TITLE[c]}</span>)}
      </div>
      {groups.map((g) => {
        const open = !closed[g.id];
        return (
          <section key={g.id} aria-label={g.title} className="mt-3 first:mt-1">
            <div className="group/sec flex h-9 items-center gap-1 pr-2">
              <button type="button" aria-expanded={open} onClick={() => setClosed({ ...closed, [g.id]: open })}
                className="flex h-7 min-w-0 items-center gap-1.5 rounded-md px-1.5 text-[14px] font-semibold hover:bg-muted">
                <ChevronRightIcon className={cn("size-4 text-muted-foreground transition-transform", open && "rotate-90")} />
                {g.tone && g.id.startsWith("st:") ? <StatusBadge status={g.tone as Task["status"]} className="text-[13px]" /> : <span className={cn("truncate", g.tone === "overdue" && "text-destructive")}>{g.title}</span>}
                <span className="font-normal text-muted-foreground tabular-nums">{g.tasks.length}</span>
              </button>
              {sectionTools?.(g)}
            </div>
            {open && (
              <div className="border-t">
                <div role="list">
                {g.tasks.map((t) => (
                  <Row key={t.key} task={t} columns={columns} template={template} people={people} order={order}
                    draggable={draggable && !!g.change} over={over === "row|" + t.key} showKey={showKey} />
                ))}
                </div>
                {(draggable && g.change) || onAdd ? (
                  <EndZone id={g.id} active={over === "end|" + g.id} enabled={draggable && !!g.change}>
                    {onAdd ? <QuickAddRow onAdd={(title) => onAdd(g, title)} quickKey={g === groups[0]} /> : <div className="h-3" />}
                  </EndZone>
                ) : null}
              </div>
            )}
          </section>
        );
      })}
      {!groups.some((g) => g.tasks.length) && emptyText}
      {footer}
    </div>
  );

  if (!draggable) return body;
  return (
    <DndContext sensors={sensors} onDragStart={(e) => setDragging(groups.flatMap((g) => g.tasks).find((t) => t.key === e.active.id) || null)}
      onDragOver={(e) => setOver(e.over ? String(e.over.id) : null)} onDragEnd={onEnd} onDragCancel={() => { setDragging(null); setOver(null); }}
      accessibility={{ screenReaderInstructions: { draggable: "To move a task, press space, then the arrow keys, then space again." } }}>
      {body}
      <DragOverlay dropAnimation={null}>
        {dragging && (
          <div className="flex h-10 items-center gap-2 rounded-md border bg-background px-3 text-[13px] shadow-xl ring-1 ring-primary/20">
            <DoneCircle task={dragging} /><span className="truncate font-medium">{dragging.title}</span>
          </div>
        )}
      </DragOverlay>
    </DndContext>
  );
}

function EndZone({ id, active, enabled, children }: { id: string; active: boolean; enabled: boolean; children: ReactNode }) {
  const { setNodeRef } = useDroppable({ id: "end|" + id, disabled: !enabled });
  return <div ref={setNodeRef} className={cn("relative", active && "before:absolute before:inset-x-0 before:top-0 before:h-0.5 before:bg-primary")}>{children}</div>;
}

function Row({ task, columns, template, people, order, draggable, over, showKey }: {
  task: Task; columns: Column[]; template: string; people?: string[]; order: string[]; draggable: boolean; over: boolean; showKey: boolean;
}) {
  const selected = useSelection().includes(task.key);
  const pending = task.id.startsWith("pending-");
  const editable = canEdit(task.project) && !pending;
  const place = usePlace();
  const open = place.path === "/t/" + task.key;
  const done = task.status === "done";
  const drag = useDraggable({ id: task.key, disabled: !draggable || !editable });
  const drop = useDroppable({ id: "row|" + task.key, disabled: !draggable });
  const set = (c: Record<string, unknown>) => void updateTask(task.key, c);

  return (
    <div ref={drop.setNodeRef} role="listitem" aria-busy={pending || undefined}
      className={cn("group/row relative grid min-h-10 items-center border-b transition-colors hover:bg-muted/50 @max-2xl:flex @max-2xl:flex-wrap @max-2xl:py-1.5",
        selected && "bg-accent/60 hover:bg-accent/70", open && "bg-accent/40", pending && "opacity-60",
        drag.isDragging && "opacity-40", over && "before:absolute before:inset-x-0 before:-top-px before:z-10 before:h-0.5 before:bg-primary")}
      style={{ gridTemplateColumns: template }}
      onClick={(e) => {
        if (pending || (e.target as HTMLElement).closest("button,a,input,[role=checkbox]")) return;
        if (!selectClick(task.key, order, e)) openTask(task.key);
      }}>
      <div className="flex min-w-0 items-center gap-1.5 py-1.5 pr-2 pl-1 @max-2xl:basis-full">
        <span className="flex w-8 shrink-0 items-center justify-center gap-0.5">
          {draggable && editable ? (
            <button type="button" ref={drag.setNodeRef} {...drag.listeners} {...drag.attributes} aria-label={`Drag “${task.title}”`}
              className="flex h-6 w-3.5 cursor-grab items-center justify-center rounded text-muted-foreground opacity-0 group-hover/row:opacity-100 focus-visible:opacity-100 active:cursor-grabbing @max-2xl:hidden">
              <GripVerticalIcon className="size-3.5" />
            </button>
          ) : <span className="w-3.5" />}
          <Checkbox checked={selected} aria-label={`Select “${task.title}”`} onClick={(e) => { e.stopPropagation(); selectClick(task.key, order, e, true); }}
            className={cn("size-3.5 opacity-0 group-hover/row:opacity-100 focus-visible:opacity-100 @max-2xl:hidden", selected && "opacity-100")} />
        </span>
        <DoneCircle task={task} disabled={!editable} />
        <div className="flex min-w-0 flex-1 flex-wrap items-center gap-x-2 gap-y-0.5">
          <a href={href("/t/" + task.key)} onClick={(e) => { if (e.button === 0 && !e.metaKey && !e.ctrlKey && !e.shiftKey) { e.preventDefault(); openTask(task.key); } else if (e.shiftKey) { e.preventDefault(); selectClick(task.key, order, e); } }}
            className={cn("min-w-0 truncate font-medium text-foreground hover:no-underline", done && "text-muted-foreground line-through decoration-muted-foreground/50")}>
            {task.title}
          </a>
          {showKey && <span className="font-mono text-[11px] text-muted-foreground">{task.key}</span>}
          {pending && <span className="text-xs text-muted-foreground">Saving…</span>}
          {task.parent_key && <span className="text-xs text-muted-foreground">in {task.parent_key}</span>}
          <TaskMeta task={task} />
          {!columns.includes("labels") && task.labels.map((l) => <LabelChip key={l} text={l} className="@max-2xl:hidden" />)}
        </div>
      </div>
      {columns.map((c) => (
        <div key={c} className={cn("flex h-full min-w-0 items-center border-l border-transparent px-1 group-hover/row:border-border @max-2xl:h-auto @max-2xl:border-0",
          c === "due" && "@max-2xl:order-1 @max-2xl:pl-[3.5rem]", c === "assignee" && "@max-2xl:order-2", c === "project" && "@max-2xl:order-3",
          c !== "due" && c !== "assignee" && c !== "project" && "@max-2xl:hidden")}>
          {c === "assignee" && (people && editable
            ? <AssigneeField people={people} chosen={task.assignees} onChange={(a) => set({ assignees: a })} className="w-full justify-start" />
            : <AssigneeField people={[]} chosen={task.assignees} onChange={() => {}} disabled className="w-full justify-start" />)}
          {c === "due" && (editable
            ? <DateField value={task.due} done={done} onChange={(v) => set(v && task.start && v < task.start ? { start: v, due: v } : { due: v })} placeholder="" />
            : <span className="px-1.5"><DueText due={task.due} start={task.start} done={done} /></span>)}
          {c === "priority" && (
            <FieldPopover label={`Priority: ${({ high: "High", normal: "Medium", low: "Low" } as Record<string, string>)[task.priority] || task.priority}`} disabled={!editable} width="w-40" trigger={task.priority === "normal" ? <span className="px-1 text-muted-foreground/0 group-hover/row:text-muted-foreground/60">—</span> : <PriorityBadge priority={task.priority} />}>
              {(close) => <ChoiceList choices={[["high", "High"], ["normal", "Medium"], ["low", "Low"]]} value={task.priority} onChange={(v) => { close(); set({ priority: v }); }} />}
            </FieldPopover>
          )}
          {c === "status" && (
            <FieldPopover label={`Status: ${({ todo: "To do", doing: "In progress", waiting: "Waiting", done: "Done" } as Record<string, string>)[task.status] || task.status}`} disabled={!editable} width="w-44" trigger={<StatusBadge status={task.status} />}>
              {(close) => <ChoiceList choices={[["todo", "To do"], ["doing", "In progress"], ["waiting", "Waiting"], ["done", "Done"]]} value={task.status}
                render={(k) => <StatusBadge status={k as Task["status"]} />} onChange={(v) => { close(); set({ status: v }); }} />}
            </FieldPopover>
          )}
          {c === "project" && (task.project.own
            ? <span className="px-1.5 text-muted-foreground">My task</span>
            : <Link to={"/p/" + task.project.key} className="flex min-w-0 items-center gap-1.5 rounded-md px-1.5 py-1 text-foreground hover:bg-muted hover:no-underline">
                <ProjectIcon code={task.project.key} size="xs" /><span className="truncate">{task.project.name}</span>
              </Link>)}
          {c === "labels" && <span className="flex min-w-0 gap-1 overflow-hidden px-1">{task.labels.map((l) => <LabelChip key={l} text={l} />)}</span>}
        </div>
      ))}
    </div>
  );
}

export function QuickAddRow({ onAdd, placeholder = "Add task…", quickKey }: { onAdd: (title: string) => Promise<unknown>; placeholder?: string; quickKey?: boolean }) {
  const ref = useRef<HTMLInputElement>(null);
  return (
    <form className="flex h-9 items-center gap-2 pl-[2.6rem] text-muted-foreground focus-within:text-foreground" onSubmit={async (e) => {
      e.preventDefault();
      const title = ref.current!.value.trim();
      if (!title) return;
      ref.current!.value = "";
      await onAdd(title);
      ref.current?.focus();
    }}>
      <PlusIcon className="size-4 shrink-0" />
      <input ref={ref} placeholder={placeholder} aria-label={placeholder} maxLength={200} autoComplete="off" data-quick-add={quickKey ? "" : undefined}
        onKeyDown={(e) => { if (e.key === "Escape") (e.target as HTMLInputElement).blur(); }}
        className="h-full min-w-0 flex-1 bg-transparent text-[13px] outline-none placeholder:text-muted-foreground max-md:text-base" />
    </form>
  );
}

export function MoreButton(props: React.ComponentProps<"button">) {
  return (
    <button type="button" {...props} className={cn("flex size-7 items-center justify-center rounded-md text-muted-foreground opacity-0 group-hover/sec:opacity-100 hover:bg-muted hover:text-foreground focus-visible:opacity-100 data-[state=open]:opacity-100", props.className)}>
      <MoreHorizontalIcon className="size-4" />
    </button>
  );
}
