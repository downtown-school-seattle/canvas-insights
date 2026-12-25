// The board, as in Asana: a column per section (or status, priority, assignee), cards
// you drag between and within columns, and "Add task" at the foot of each column.
import { DndContext, DragOverlay, MouseSensor, TouchSensor, useDraggable, useDroppable, useSensor, useSensors, type DragEndEvent } from "@dnd-kit/core";
import { PlusIcon } from "lucide-react";
import { useState, type ReactNode } from "react";
import { canEdit, moveTask } from "@/actions";
import { cn } from "@/lib/utils";
import { href, openTask } from "@/router";
import type { Project, Task } from "@/types";
import { AvatarStack, DueText, LabelChip, PriorityBadge, StatusBadge } from "@/components/common";
import { Button } from "@/components/ui/button";
import { placement, type Group } from "./grouping";
import { selectClick, useSelection } from "./selection";
import { DoneCircle, QuickAddRow, TaskMeta } from "./TaskTable";

export function Board({ groups, editable, onAdd, onAddSection, sectionTools }: {
  groups: Group[]; project: Project; people: string[]; editable: boolean;
  onAdd: (g: Group, title: string) => Promise<unknown>; onAddSection?: () => void; sectionTools?: (g: Group) => ReactNode;
}) {
  const [dragging, setDragging] = useState<Task | null>(null);
  const [over, setOver] = useState<string | null>(null);
  const [adding, setAdding] = useState<string | null>(null);
  // A small move starts a drag with a mouse; on a phone, press and hold first so swiping still scrolls.
  const sensors = useSensors(useSensor(MouseSensor, { activationConstraint: { distance: 5 } }),
    useSensor(TouchSensor, { activationConstraint: { delay: 250, tolerance: 6 } }));
  const all = groups.flatMap((g) => g.tasks);
  const order = all.map((t) => t.key);

  const onEnd = (e: DragEndEvent) => {
    setDragging(null); setOver(null);
    const key = String(e.active.id);
    if (!e.over) return;
    const [kind, id] = String(e.over.id).split("|");
    const group = groups.find((g) => (kind === "col" ? g.id === id : g.tasks.some((t) => t.key === id)));
    if (!group?.change) return;
    const task = all.find((t) => t.key === key)!;
    if (kind === "card" && id === key) return;
    const where = placement(group.tasks, key, kind === "card" ? id : null);
    const changes = Object.fromEntries(Object.entries(group.change).filter(([f, v]) => JSON.stringify((task as any)[f]) !== JSON.stringify(v)));
    void moveTask(key, where, changes);
  };

  return (
    <DndContext sensors={sensors} onDragStart={(e) => setDragging(all.find((t) => t.key === e.active.id) || null)}
      onDragOver={(e) => setOver(e.over ? String(e.over.id) : null)} onDragEnd={onEnd} onDragCancel={() => { setDragging(null); setOver(null); }}>
      <div className="flex snap-x gap-3 overflow-x-auto pt-1 pb-6">
        {groups.map((g) => (
          <Column key={g.id} group={g} over={over} editable={editable} tools={sectionTools?.(g)}>
            {g.tasks.map((t) => <Card key={t.key} task={t} order={order} draggable={editable && !!g.change} over={over === "card|" + t.key} />)}
            {editable && g.change && (adding === g.id ? (
              <div className="rounded-lg border bg-background shadow-xs">
                <QuickAddRow placeholder="Task name" onAdd={(title) => onAdd(g, title)} />
                <div className="flex justify-end px-2 pb-1.5"><Button size="sm" variant="ghost" onClick={() => setAdding(null)}>Done</Button></div>
              </div>
            ) : (
              <Button variant="ghost" size="sm" className="justify-start text-muted-foreground" onClick={() => setAdding(g.id)}><PlusIcon />Add task</Button>
            ))}
          </Column>
        ))}
        {onAddSection && (
          <button type="button" onClick={onAddSection}
            className="flex h-10 w-72 shrink-0 items-center gap-2 rounded-lg border border-dashed px-3 text-[13px] font-medium text-muted-foreground hover:bg-muted hover:text-foreground">
            <PlusIcon className="size-4" />Add section
          </button>
        )}
      </div>
      <DragOverlay dropAnimation={null}>{dragging && <div className="w-72 rotate-2"><CardBody task={dragging} /></div>}</DragOverlay>
    </DndContext>
  );
}

function Column({ group, over, editable, tools, children }: { group: Group; over: string | null; editable: boolean; tools?: ReactNode; children: ReactNode }) {
  const { setNodeRef } = useDroppable({ id: "col|" + group.id, disabled: !editable || !group.change });
  const hot = over === "col|" + group.id || group.tasks.some((t) => over === "card|" + t.key);
  return (
    <section aria-label={group.title} className="group/sec flex w-72 shrink-0 snap-start flex-col">
      <div className="flex h-9 items-center gap-1.5 px-1">
        {group.id.startsWith("st:") ? <StatusBadge status={group.tone as Task["status"]} className="text-[13px]" />
          : <h2 className={cn("truncate text-[14px] font-semibold", group.tone === "overdue" && "text-destructive")}>{group.title}</h2>}
        <span className="text-[13px] text-muted-foreground tabular-nums">{group.tasks.length}</span>
        <span className="ml-auto">{tools}</span>
      </div>
      <div ref={setNodeRef} className={cn("flex min-h-24 flex-1 flex-col gap-2 rounded-xl p-1.5 transition-colors", hot ? "bg-accent/70 ring-2 ring-primary/30" : "bg-muted/60")}>
        {children}
      </div>
    </section>
  );
}

function CardBody({ task, selected }: { task: Task; selected?: boolean }) {
  const done = task.status === "done";
  return (
    <div className={cn("flex flex-col gap-2 rounded-lg border bg-card p-3 text-[13px] shadow-xs transition-shadow hover:border-foreground/15 hover:shadow-md", selected && "border-primary ring-2 ring-primary/25")}>
      {(task.priority !== "normal" || task.labels.length > 0) && (
        <div className="flex flex-wrap gap-1"><PriorityBadge priority={task.priority} quiet />{task.labels.map((l) => <LabelChip key={l} text={l} />)}</div>
      )}
      <div className="flex items-start gap-2">
        <span className="mt-px"><DoneCircle task={task} size="sm" disabled={!canEdit(task.project)} /></span>
        <a href={href("/t/" + task.key)} draggable={false} onClick={(e) => { if (e.button === 0 && !e.metaKey && !e.ctrlKey && !e.shiftKey) e.preventDefault(); }}
          className={cn("flex-1 leading-snug font-medium break-words text-foreground hover:no-underline", done && "text-muted-foreground line-through decoration-muted-foreground/50")}>{task.title}</a>
      </div>
      <div className="flex min-h-5 flex-wrap items-center gap-x-2 gap-y-1">
        <AvatarStack emails={task.assignees} max={2} size="xs" />
        <DueText due={task.due} start={task.start} done={done} className="text-xs" />
        <TaskMeta task={task} />
        <span className="ml-auto shrink-0 font-mono text-[10.5px] whitespace-nowrap text-muted-foreground">{task.key}</span>
      </div>
    </div>
  );
}

function Card({ task, order, draggable, over }: { task: Task; order: string[]; draggable: boolean; over: boolean }) {
  const selected = useSelection().includes(task.key);
  const drag = useDraggable({ id: task.key, disabled: !draggable || task.id.startsWith("pending-") });
  const drop = useDroppable({ id: "card|" + task.key, disabled: !draggable });
  const { role: _role, tabIndex: _tab, ...dragAttrs } = drag.attributes;
  return (
    <div ref={drop.setNodeRef} className={cn("relative", over && "before:absolute before:inset-x-1 before:-top-1.5 before:h-0.5 before:rounded before:bg-primary")}>
      <div ref={drag.setNodeRef} {...drag.listeners} {...dragAttrs} role="group" aria-label={`${task.title}, ${task.key}`}
        aria-roledescription="draggable task"
        className={cn("rounded-lg outline-none focus-visible:ring-[3px] focus-visible:ring-ring/40", drag.isDragging && "opacity-30", task.id.startsWith("pending-") && "opacity-60")}
        onClick={(e) => { if ((e.target as HTMLElement).closest("button")) return; if (!selectClick(task.key, order, e)) openTask(task.key); }}
      >
        <CardBody task={task} selected={selected} />
      </div>
    </div>
  );
}
