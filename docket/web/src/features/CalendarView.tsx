// The calendar, as in Asana: a month of tasks on their due dates. Drag a task to another
// day to change its date, or hover a day and press + to add one there. On a phone it
// becomes a list of days.
import { DndContext, MouseSensor, TouchSensor, useDraggable, useDroppable, useSensor, useSensors, type DragEndEvent } from "@dnd-kit/core";
import { ChevronLeftIcon, ChevronRightIcon, PlusIcon } from "lucide-react";
import { useMemo, useState } from "react";
import { canEdit, updateTask } from "@/actions";
import { addDays, iso, long, parse } from "@/dates";
import { cn } from "@/lib/utils";
import { openTask } from "@/router";
import { isBreak, on } from "@/school";
import type { SchoolDate, Task } from "@/types";
import { AllDone, Avatar, useMe } from "@/components/common";
import { Button } from "@/components/ui/button";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/menus";

const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const TONE: Record<string, string> = { todo: "border-l-muted-foreground/40", doing: "border-l-primary", waiting: "border-l-warning", done: "border-l-success" };

export function CalendarView({ tasks, editable, onAdd, tools }: { tasks: Task[]; editable: boolean; onAdd?: (title: string, due: string) => Promise<unknown>; tools?: React.ReactNode }) {
  const me = useMe();
  const [month, setMonth] = useState(() => me.today.slice(0, 7));
  const [adding, setAdding] = useState<string | null>(null);
  const sensors = useSensors(useSensor(MouseSensor, { activationConstraint: { distance: 5 } }), useSensor(TouchSensor, { activationConstraint: { delay: 250, tolerance: 6 } }));
  const first = parse(month + "-01")!;
  const start = addDays(month + "-01", -((first.getDay() + 6) % 7));
  const weeks = Math.ceil((((first.getDay() + 6) % 7) + new Date(first.getFullYear(), first.getMonth() + 1, 0).getDate()) / 7);
  const days = Array.from({ length: weeks * 7 }, (_, i) => addDays(start, i));
  const byDay = useMemo(() => {
    const m = new Map<string, Task[]>();
    for (const t of tasks) if (t.due) m.set(t.due, [...(m.get(t.due) || []), t]);
    for (const list of m.values()) list.sort((a, b) => Number(a.status === "done") - Number(b.status === "done") || a.rank - b.rank);
    return m;
  }, [tasks]);
  const shift = (n: number) => { const d = new Date(first.getFullYear(), first.getMonth() + n, 1); setMonth(iso(d).slice(0, 7)); };
  const onEnd = (e: DragEndEvent) => {
    const day = e.over ? String(e.over.id) : null;
    const t = tasks.find((x) => x.key === e.active.id);
    if (!t || !day || t.due === day) return;
    void updateTask(t.key, t.start && day < t.start ? { start: day, due: day } : { due: day });
  };
  const undated = tasks.filter((t) => !t.due && t.status !== "done").length;
  const school = me.school_dates;
  // On a phone, a school date shows once, on the day it starts (or the 1st, if it runs on from last month).
  const starting = (d: string) => on(school, d).filter((s) => s.start === d || d.endsWith("-01"));
  const agenda = days.filter((d) => d.startsWith(month) && (byDay.has(d) || starting(d).length));

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="min-w-40 text-base font-semibold">{MONTHS[first.getMonth()]} {first.getFullYear()}</h2>
        <div className="flex items-center">
          <Button variant="ghost" size="icon-sm" aria-label="Previous month" onClick={() => shift(-1)}><ChevronLeftIcon /></Button>
          <Button variant="ghost" size="icon-sm" aria-label="Next month" onClick={() => shift(1)}><ChevronRightIcon /></Button>
        </div>
        <Button variant="outline" size="sm" onClick={() => setMonth(me.today.slice(0, 7))}>Today</Button>
        <span className="ml-auto flex items-center gap-3">
          {undated > 0 && <span className="text-xs text-muted-foreground max-sm:hidden">{undated} open task{undated === 1 ? "" : "s"} without a due date</span>}
          {tools}
        </span>
      </div>

      <div className="md:hidden">
        {agenda.length ? (
          <ol className="flex flex-col gap-4">
            {agenda.map((d) => (
              <li key={d}>
                <h3 className={cn("mb-1.5 text-xs font-medium text-muted-foreground", d === me.today && "text-primary")}>{long(d)}</h3>
                {starting(d).map((s) => <p key={s.name + s.start} className="mb-1.5 text-xs text-muted-foreground"><b className="font-medium text-foreground">{s.name}</b>{s.end > s.start && ` until ${long(s.end)}`}</p>)}
                <div className="flex flex-col gap-1">{(byDay.get(d) || []).map((t) => <Chip key={t.key} task={t} draggable={false} wide />)}</div>
              </li>
            ))}
          </ol>
        ) : <AllDone title="Nothing due this month" />}
      </div>

      <DndContext sensors={sensors} onDragEnd={onEnd}>
        <div className="overflow-hidden rounded-xl border max-md:hidden" role="grid" aria-label={`${MONTHS[first.getMonth()]} ${first.getFullYear()}`}>
          <div className="grid grid-cols-7 border-b bg-muted/40" role="row">
            {DAYS.map((d) => <div key={d} role="columnheader" className="px-2 py-1.5 text-xs font-medium text-muted-foreground">{d}</div>)}
          </div>
          {Array.from({ length: weeks }, (_, w) => (
            <div key={w} role="row" className="grid grid-cols-7">
              {days.slice(w * 7, w * 7 + 7).map((d, j) => (
                <Day key={d} day={d} inMonth={d.startsWith(month)} today={d === me.today} weekend={j >= 5} last={w === weeks - 1}
                  tasks={byDay.get(d) || []} school={on(school, d)} away={isBreak(school, d)} editable={editable && !!onAdd} adding={adding === d} setAdding={setAdding}
                  onAdd={onAdd ? (title) => onAdd(title, d) : undefined} dragEnabled={editable} />
              ))}
            </div>
          ))}
        </div>
      </DndContext>
    </div>
  );
}

function Day({ day, inMonth, today, weekend, last, tasks, school, away, editable, adding, setAdding, onAdd, dragEnabled }: {
  day: string; inMonth: boolean; today: boolean; weekend: boolean; last: boolean; tasks: Task[]; school: SchoolDate[]; away: boolean; editable: boolean;
  adding: boolean; setAdding: (d: string | null) => void; onAdd?: (title: string) => Promise<unknown>; dragEnabled: boolean;
}) {
  const { setNodeRef, isOver } = useDroppable({ id: day });
  const shown = tasks.slice(0, 3);
  return (
    <div ref={setNodeRef} role="gridcell"
      className={cn("group/day relative flex min-h-28 flex-col gap-1 border-r border-b p-1.5 [&:nth-child(7n)]:border-r-0",
        last && "border-b-0", weekend && "bg-muted/30", !inMonth && "bg-muted/50 text-muted-foreground", away && "bg-muted", isOver && "bg-accent/60")}>
      <div className="flex items-center justify-between">
        <span className="sr-only">{[long(day), ...school.map((s) => s.name)].join(", ")}</span>
        <span aria-hidden="true" className={cn("flex size-6 items-center justify-center rounded-full text-xs font-medium", today && "bg-primary text-primary-foreground", !inMonth && "text-muted-foreground")}>
          {parse(day)!.getDate()}
        </span>
        {editable && !adding && (
          <button type="button" aria-label={`Add a task on ${long(day)}`} onClick={() => setAdding(day)}
            className="flex size-6 items-center justify-center rounded-md text-muted-foreground opacity-0 group-hover/day:opacity-100 hover:bg-muted focus-visible:opacity-100">
            <PlusIcon className="size-3.5" />
          </button>
        )}
      </div>
      {/* The name on the first day of each week it covers, so a two-week break isn't written fourteen times. */}
      {school.filter((s) => s.start === day || parse(day)!.getDay() === 1).map((s) => (
        <span key={s.name + s.start} title={s.name} className={cn("truncate px-1 text-[11px] font-medium text-muted-foreground", s.kind === "exams" && "text-warning")}>{s.name}</span>
      ))}
      {shown.map((t) => <Chip key={t.key} task={t} draggable={dragEnabled && canEdit(t.project)} />)}
      {tasks.length > 3 && (
        <Popover>
          <PopoverTrigger className="rounded px-1.5 text-left text-xs text-muted-foreground hover:bg-muted">+{tasks.length - 3} more</PopoverTrigger>
          <PopoverContent className="flex w-64 flex-col gap-1 p-2">
            <p className="px-1 pb-1 text-xs font-medium text-muted-foreground">{long(day)}</p>
            {tasks.map((t) => <Chip key={t.key} task={t} draggable={false} wide />)}
          </PopoverContent>
        </Popover>
      )}
      {adding && onAdd && (
        <form onSubmit={async (e) => {
          e.preventDefault();
          const input = e.currentTarget.elements.namedItem("title") as HTMLInputElement;
          const title = input.value.trim();
          if (!title) return;
          input.value = "";
          await onAdd(title);
          setAdding(null);
        }}>
          <input name="title" autoFocus placeholder="Task name" aria-label={`New task on ${long(day)}`} maxLength={200}
            onBlur={(e) => { if (!e.target.value) setAdding(null); }} onKeyDown={(e) => { if (e.key === "Escape") setAdding(null); }}
            className="h-7 w-full rounded-md border border-ring bg-background px-1.5 text-xs outline-none ring-[3px] ring-ring/20" />
        </form>
      )}
    </div>
  );
}

function Chip({ task, draggable, wide }: { task: Task; draggable: boolean; wide?: boolean }) {
  const drag = useDraggable({ id: task.key, disabled: !draggable });
  const done = task.status === "done";
  return (
    <button type="button" ref={drag.setNodeRef} {...drag.listeners} {...drag.attributes} onClick={() => openTask(task.key)}
      aria-roledescription={draggable ? "draggable task" : undefined}
      style={drag.transform ? { transform: `translate(${drag.transform.x}px, ${drag.transform.y}px)`, zIndex: 20, position: "relative" } : undefined}
      className={cn("flex w-full items-start gap-1.5 rounded-md border border-l-[3px] bg-card px-1.5 py-1 text-left text-xs shadow-xs hover:bg-muted",
        TONE[task.status], done && "text-muted-foreground line-through", drag.isDragging && "shadow-lg ring-1 ring-primary/30", wide && "py-1.5 text-[13px]")}>
      <span className="sr-only">{task.title}{done ? ", done" : ""}</span>
      <span aria-hidden="true" className="line-clamp-2 min-w-0 flex-1 leading-snug break-words" title={task.title}>{task.title}</span>
      {task.assignees[0] && <Avatar email={task.assignees[0]} size="xs" tip={false} className="size-4 text-[8px]" />}
    </button>
  );
}
