// Workload: open tasks per person, week by week, so work can be shared out fairly.
import { BarChart3Icon, ChevronRightIcon } from "lucide-react";
import { Fragment, useState } from "react";
import { useData } from "@/data";
import { monthDay } from "@/dates";
import { cn } from "@/lib/utils";
import type { Task } from "@/types";
import { Avatar, Empty, Name, PageHeader, Problem, Spinner } from "@/components/common";
import { TaskTable } from "@/features/TaskTable";

interface Row { email: string; open: number; overdue: number; done: number; weeks: number[]; busiest: number; tasks: Task[] }

export function Workload() {
  const { data, error, reload } = useData<{ people: Row[]; weeks: string[] }>("/workload");
  const [open, setOpen] = useState<string | null>(null);
  const max = Math.max(1, ...(data?.people || []).flatMap((p) => p.weeks));
  return (
    <div className="flex min-h-full flex-col">
      <PageHeader title="Workload" icon={<span className="flex size-9 items-center justify-center rounded-xl bg-muted"><BarChart3Icon className="size-5 text-muted-foreground" /></span>}
        subtitle="Open tasks for everyone on your teams' projects, by the week they're due. Darker means busier." />
      <div className="px-4 py-5 md:px-6">
        {error ? <Problem error={error} retry={reload} /> : !data ? <Spinner /> : !data.people.length ? (
          <Empty title="No one to show yet">When tasks in your teams' projects have people on them, they show here.</Empty>
        ) : (
          <div className="overflow-x-auto rounded-xl border bg-card">
            <table className="w-full min-w-[720px] text-[13px]">
              <thead>
                <tr className="border-b text-xs text-muted-foreground">
                  <th className="px-4 py-2 text-left font-medium">Person</th><th className="w-16 px-2 text-right font-medium">Open</th><th className="w-16 px-2 text-right font-medium">Overdue</th>
                  {data.weeks.map((w) => <th key={w} className="w-16 px-1 text-center font-medium">{monthDay(w)}</th>)}
                </tr>
              </thead>
              <tbody>
                {data.people.map((p) => (
                  <Fragment key={p.email}>
                    <tr className="cursor-pointer border-b last:border-0 hover:bg-muted/40" onClick={() => setOpen(open === p.email ? null : p.email)}>
                      <td className="px-4 py-2.5">
                        <button type="button" aria-expanded={open === p.email} className="flex items-center gap-2 text-left">
                          <ChevronRightIcon className={cn("size-4 text-muted-foreground transition-transform", open === p.email && "rotate-90")} />
                          <Avatar email={p.email} size="sm" tip={false} /><span className="font-medium"><Name email={p.email} /></span>
                        </button>
                      </td>
                      <td className="px-2 text-right tabular-nums">{p.open}</td>
                      <td className={cn("px-2 text-right tabular-nums", p.overdue > 0 && "font-medium text-destructive")}>{p.overdue}</td>
                      {p.weeks.map((n, i) => (
                        <td key={i} className="px-1 py-1.5">
                          <div title={`${n} due the week of ${monthDay(data.weeks[i])}`}
                            className={cn("flex h-8 items-center justify-center rounded-md text-xs font-medium tabular-nums", n ? "text-foreground" : "text-muted-foreground/50", n >= 6 && "text-white dark:text-neutral-900")}
                            style={{ background: n ? `color-mix(in oklch, var(--series-1) ${Math.round(15 + (n / max) * 75)}%, transparent)` : "var(--muted)" }}>
                            {n || "–"}
                          </div>
                        </td>
                      ))}
                    </tr>
                    {open === p.email && (
                      <tr className="border-b bg-muted/20"><td colSpan={3 + data.weeks.length} className="px-4 pb-3">
                        {p.tasks.length ? <TaskTable groups={[{ id: "w:" + p.email, title: "Open tasks", tasks: p.tasks, change: null }]} columns={["due", "project"]} /> : <p className="py-3 text-muted-foreground">No open tasks.</p>}
                      </td></tr>
                    )}
                  </Fragment>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
