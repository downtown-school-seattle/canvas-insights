// A project's dashboard, as in Asana: headline numbers, progress over time, and where
// the open work sits (by status, section and person).
import { DiamondIcon } from "lucide-react";
import { useData } from "@/data";
import { long, monthDay, short } from "@/dates";
import { person } from "@/names";
import type { Milestone, ProjectStats } from "@/types";
import { Avatar, Problem, Spinner, useMe } from "@/components/common";
import { Card } from "@/components/ui/basics";
import { BarList, ChartCard, GroupedBars, LineChart, PartsBar, StatTile } from "./charts";

// The same colours Insights' own charts draw with: the school's colour for the work that's moving or
// done, a quiet grey for totals, and amber, green and red only where they mean waiting, done and late.
const S1 = "var(--ink)", S2 = "var(--pencil)", WAIT = "var(--amber)", DONE = "var(--green)", LATE = "var(--red)";

export function Dashboard({ projectKey }: { projectKey: string }) {
  const me = useMe();
  const { data, error, reload } = useData<{ stats: ProjectStats; milestones: Milestone[] }>(`/projects/${projectKey}/dashboard`);
  if (error) return <Problem error={error} retry={reload} />;
  if (!data) return <Spinner />;
  const s = data.stats;
  const weeks = s.weeks.map((w) => monthDay(w.week));
  const status = [
    { label: "To do", value: s.by_status.todo || 0, color: "var(--rule-strong)" },
    { label: "In progress", value: s.by_status.doing || 0, color: S1 },
    { label: "Waiting", value: s.by_status.waiting || 0, color: WAIT },
    { label: "Done", value: s.by_status.done || 0, color: DONE },
  ];
  const upcoming = data.milestones.filter((m) => m.date >= me.today).sort((a, b) => a.date.localeCompare(b.date));
  const pct = s.total ? Math.round((s.done / s.total) * 100) : 0;

  return (
    <div className="flex flex-col gap-4 py-4">
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <StatTile label="Completed" value={s.done} note={`${pct}% of ${s.total} tasks · ${s.done_this_week} this week`} />
        <StatTile label="Open" value={s.open} note={`${s.unassigned} unassigned · ${s.no_date} without a date`} />
        <StatTile label="Overdue" value={s.overdue} tone="critical" note={s.overdue ? "Past their due date" : "Nothing late"} />
        <StatTile label="Due this week" value={s.due_this_week} note="Through Sunday" />
      </div>
      <div className="grid gap-3 lg:grid-cols-2">
        <ChartCard title="Progress over time" description="All tasks in the project, and how many are done, week by week."
          legend={[{ label: "All tasks", color: S2 }, { label: "Done", color: S1 }]}
          table={{ head: ["Week of", "All tasks", "Done"], rows: s.weeks.map((w, i) => [weeks[i], w.total, w.done]) }}>
          <LineChart labels={weeks} series={[{ label: "All tasks", color: S2, values: s.weeks.map((w) => w.total) }, { label: "Done", color: S1, values: s.weeks.map((w) => w.done) }]} />
        </ChartCard>
        <ChartCard title="Made and finished each week" legend={[{ label: "Made", color: S2 }, { label: "Finished", color: S1 }]}
          table={{ head: ["Week of", "Made", "Finished"], rows: s.weeks.map((w, i) => [weeks[i], w.created, w.completed]) }}>
          <GroupedBars labels={weeks} series={[{ label: "Made", color: S2, values: s.weeks.map((w) => w.created) }, { label: "Finished", color: S1, values: s.weeks.map((w) => w.completed) }]} />
        </ChartCard>
        <ChartCard title="Tasks by status" table={{ head: ["Status", "Tasks"], rows: status.map((p) => [p.label, p.value]) }}>
          <PartsBar parts={status} />
        </ChartCard>
        <ChartCard title="Open tasks by person" legend={[{ label: "On time", color: S1 }, { label: "Overdue", color: LATE }]}
          table={{ head: ["Person", "Open", "Overdue"], rows: s.by_person.map((r) => [r.email ? person(r.email).name : "No assignee", r.open, r.overdue]) }}>
          <BarList parts={[{ label: "On time", color: S1 }, { label: "Overdue", color: LATE }]}
            rows={s.by_person.slice(0, 8).map((r) => ({
              key: r.email || "-", values: [r.open - r.overdue, r.overdue],
              label: r.email ? <span className="flex items-center gap-2"><Avatar email={r.email} size="xs" tip={false} /><span className="truncate">{person(r.email).name}</span></span> : <span className="text-muted-foreground">No assignee</span>,
            }))} empty="No open tasks." />
        </ChartCard>
        <ChartCard title="Tasks by section" legend={[{ label: "Open", color: S1 }, { label: "Done", color: DONE }]}
          table={{ head: ["Section", "Open", "Done"], rows: s.by_section.map((r) => [r.name, r.open, r.done]) }}>
          <BarList parts={[{ label: "Open", color: S1 }, { label: "Done", color: DONE }]}
            rows={s.by_section.map((r) => ({ key: r.name, label: r.name, values: [r.open, r.done] }))} />
        </ChartCard>
        <Card className="gap-3 px-5 py-4">
          <h2 className="text-sm font-semibold">Upcoming milestones</h2>
          {upcoming.length ? (
            <ul className="flex flex-col divide-y">
              {upcoming.map((m) => (
                <li key={m.id} className="flex items-center gap-3 py-2 text-[13px]">
                  <DiamondIcon className="size-3.5 fill-current text-muted-foreground" /><span className="flex-1">{m.name}</span>
                  <span className="text-muted-foreground" title={long(m.date)}>{short(m.date, me.today)}</span>
                </li>
              ))}
            </ul>
          ) : <p className="text-[13px] text-muted-foreground">No upcoming milestones. A lead can add them in the project's settings.</p>}
        </Card>
      </div>
    </div>
  );
}
