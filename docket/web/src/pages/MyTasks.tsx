// My tasks: everything assigned to you, grouped by when it's due, as a list or calendar.
import { CalendarDaysIcon, ListIcon } from "lucide-react";
import { addTask } from "@/actions";
import { useData } from "@/data";
import { addDays } from "@/dates";
import { cn } from "@/lib/utils";
import { person } from "@/names";
import { setQuery, usePlace } from "@/router";
import type { Task } from "@/types";
import { AllDone, Avatar, PageHeader, Problem, Spinner, useMe } from "@/components/common";
import { CalendarView } from "@/features/CalendarView";
import { groupTasks, type Group } from "@/features/grouping";
import { BulkBar } from "@/features/selection";
import { TaskTable } from "@/features/TaskTable";

const TABS: [string, string][] = [["assigned", "Assigned to me"], ["watching", "Following"], ["created", "Made by me"]];

export function MyTasks() {
  const me = useMe();
  const place = usePlace();
  const tab = place.query.get("tab") || "assigned";
  const view = place.query.get("view") || "list";
  const path = "/my-tasks?tab=" + tab;
  const { data, error, reload } = useData<{ tasks: Task[] }>(path);
  const own = { key: me.own_key, name: "Own tasks", own: true, level: "lead" as const, archived: false };
  const groups = data ? groupTasks(data.tasks, "due", null, me.today, (e) => person(e).name) : [];
  const dueFor = (g: Group) => ({ "d:today": me.today, "d:week": addDays(me.today, 1), "d:later": addDays(me.today, 7), "d:overdue": me.today } as Record<string, string>)[g.id] ?? null;
  const open = data?.tasks.filter((t) => t.status !== "done").length ?? 0;

  return (
    <div className="flex min-h-full flex-col">
      <PageHeader title="My tasks" icon={<Avatar email={me.me} size="lg" tip={false} />} subtitle={data ? `${open} open` : "\u00a0"}>
        <div className="-mb-px mt-3 flex flex-wrap items-end justify-between gap-2">
          <nav aria-label="Views" className="flex gap-1">
            {([["list", "List", ListIcon], ["calendar", "Calendar", CalendarDaysIcon]] as const).map(([k, l, Icon]) => (
              <button key={k} type="button" aria-current={view === k ? "page" : undefined} onClick={() => setQuery({ view: k === "list" ? null : k })}
                className={cn("flex h-9 items-center gap-1.5 border-b-2 border-transparent px-2.5 text-[13px] font-medium text-muted-foreground hover:text-foreground", view === k && "border-primary text-foreground")}>
                <Icon className="size-4" />{l}
              </button>
            ))}
          </nav>
          <div className="mb-1.5 flex rounded-md bg-muted p-0.5 text-xs" role="group" aria-label="Which tasks">
            {TABS.map(([k, l]) => (
              <button key={k} type="button" aria-pressed={tab === k} onClick={() => setQuery({ tab: k === "assigned" ? null : k })}
                className={cn("rounded px-2.5 py-1 font-medium whitespace-nowrap text-muted-foreground", tab === k && "bg-background text-foreground shadow-xs")}>{l}</button>
            ))}
          </div>
        </div>
      </PageHeader>
      <div className="flex-1 px-4 pb-24 md:px-6">
        {error ? <Problem error={error} retry={reload} /> : !data ? <Spinner /> : view === "calendar" ? (
          <div className="pt-4"><CalendarView tasks={data.tasks} editable onAdd={tab === "assigned" ? (title, due) => addTask({ title, due }, { paths: [path], me: me.me, project: own }) : undefined} /></div>
        ) : (
          <>
            <TaskTable groups={groups.filter((g) => g.tasks.length || g.id === "d:today")} columns={["due", "project", "priority"]}
              onAdd={tab === "assigned" ? (g, title) => addTask({ title, due: dueFor(g) }, { paths: [path], me: me.me, project: own }) : undefined} />
            {open === 0 && <AllDone title={tab === "assigned" ? "Nothing open. Nice work." : "Nothing open here"}>{tab === "assigned" ? "Add a task above when something comes up." : undefined}</AllDone>}
          </>
        )}
      </div>
      <BulkBar people={[]} labels={[]} />
    </div>
  );
}
