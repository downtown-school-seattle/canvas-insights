// Home, as in Asana: a greeting, your tasks at a glance, your projects and goals.
import { ArrowRightIcon, CheckCircle2Icon, PlusIcon, StampIcon, TargetIcon, UsersIcon } from "lucide-react";
import { useState } from "react";
import { addTask } from "@/actions";
import { useData } from "@/data";
import { long, parse } from "@/dates";
import { cn } from "@/lib/utils";
import { person } from "@/names";
import { Link, TaskLink, navigate } from "@/router";
import type { Goal, Task } from "@/types";
import { AllDone, DueText, Name, ProjectIcon, Spinner, useMe } from "@/components/common";
import { Card, CardHeader, CardTitle } from "@/components/ui/basics";
import { Button } from "@/components/ui/button";
import { Progress } from "@/components/ui/menus";
import { DoneCircle, QuickAddRow } from "@/features/TaskTable";

function greeting(hour: number) {
  return hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening";
}

export function Home() {
  const me = useMe();
  const { data } = useData<{ tasks: Task[] }>("/my-tasks?tab=assigned");
  const goals = useData<{ goals: Goal[] }>(me.guest ? null : "/goals").data;
  const [tab, setTab] = useState<"upcoming" | "overdue" | "done">("upcoming");
  const tasks = data?.tasks || [];
  const monday = (() => { const d = parse(me.today)!; d.setDate(d.getDate() - ((d.getDay() + 6) % 7)); return d.toISOString().slice(0, 10); })();
  const doneWeek = tasks.filter((t) => t.status === "done" && t.done_at && t.done_at.slice(0, 10) >= monday).length;
  const lists = {
    upcoming: tasks.filter((t) => t.status !== "done" && (!t.due || t.due >= me.today)),
    overdue: tasks.filter((t) => t.status !== "done" && t.due && t.due < me.today),
    done: tasks.filter((t) => t.status === "done"),
  };
  const projects = me.projects.filter((p) => !p.archived);
  const first = person(me.me).name.split(" ")[0];
  const own = { key: me.own_key, name: "Own tasks", own: true, level: "lead" as const, archived: false };

  return (
    <div className="mx-auto flex max-w-6xl flex-col gap-6 px-4 py-8 md:px-8">
      {/* Laid out like Insights' Home: greeting, then the day, on the left. */}
      <header className="flex flex-col items-start gap-1">
        <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">{greeting(new Date().getHours())}{first ? `, ${first}` : ""}</h1>
        <p className="text-[15px] font-medium text-muted-foreground">{long(me.today)}</p>
        <div className="mt-2 flex flex-wrap items-center justify-start gap-x-4 gap-y-1 rounded-2xl bg-muted px-4 py-1.5 text-[13px] whitespace-nowrap text-muted-foreground sm:rounded-full">
          <span className="flex items-center gap-1.5"><CheckCircle2Icon className="size-4 text-success" /><b className="font-semibold text-foreground tabular-nums">{doneWeek}</b> done this week</span>
          <span className="h-4 w-px bg-border" />
          <span className="flex items-center gap-1.5"><b className="font-semibold text-foreground tabular-nums">{lists.overdue.length}</b> overdue</span>
          <span className="h-4 w-px bg-border" />
          <span className="flex items-center gap-1.5"><UsersIcon className="size-4" /><b className="font-semibold text-foreground tabular-nums">{projects.length}</b> projects</span>
        </div>
      </header>

      {me.to_approve > 0 && (
        <Link to="/ask?tab=approve" className="flex items-center gap-3 rounded-xl border border-warning/40 bg-warning/10 px-4 py-3 text-[13.5px] text-foreground hover:no-underline hover:bg-warning/15">
          <StampIcon className="size-5 shrink-0 text-warning" />
          <span className="flex-1"><b className="font-semibold">{me.to_approve} {me.to_approve === 1 ? "task is" : "tasks are"} waiting for your approval.</b> Only you can let {me.to_approve === 1 ? "it" : "them"} go ahead.</span>
          <span className="flex items-center gap-1 font-medium text-primary">Review<ArrowRightIcon className="size-4" /></span>
        </Link>
      )}

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)] [&>*]:min-w-0">
        <Card className="gap-0 py-0">
          <CardHeader className="items-center pt-4 pb-2">
            <CardTitle className="flex-1 text-base"><Link to="/my-tasks" className="text-foreground hover:no-underline">My tasks</Link></CardTitle>
            <Button variant="ghost" size="sm" onClick={() => navigate("/my-tasks")}>See all<ArrowRightIcon /></Button>
          </CardHeader>
          <div className="flex gap-1 border-b px-5" role="tablist">
            {([["upcoming", "Upcoming"], ["overdue", "Overdue"], ["done", "Completed"]] as const).map(([k, l]) => (
              <button key={k} role="tab" aria-selected={tab === k} type="button" onClick={() => setTab(k)}
                className={cn("-mb-px flex h-9 items-center gap-1.5 border-b-2 border-transparent px-2 text-[13px] font-medium text-muted-foreground hover:text-foreground", tab === k && "border-primary text-foreground")}>
                {l}{k === "overdue" && lists.overdue.length > 0 && <span className="rounded-full bg-danger-soft px-1.5 text-[11px] text-destructive">{lists.overdue.length}</span>}
              </button>
            ))}
          </div>
          {tab === "upcoming" && <div className="border-b"><QuickAddRow placeholder="Add a task for yourself" onAdd={(title) => addTask({ title }, { paths: ["/my-tasks?tab=assigned"], me: me.me, project: own })} quickKey /></div>}
          {!data ? <Spinner className="py-10" /> : (
            <ul className="max-h-[22rem] overflow-y-auto">
              {lists[tab].slice(0, 30).map((t) => (
                <li key={t.key} className="flex h-11 items-center gap-3 border-b px-5 text-[13px] last:border-0 hover:bg-muted/40">
                  <DoneCircle task={t} />
                  <TaskLink taskKey={t.key} className={cn("min-w-0 flex-1 truncate text-foreground hover:no-underline", t.status === "done" && "text-muted-foreground line-through")}>{t.title}</TaskLink>
                  {!t.project.own && <span className="flex max-w-36 shrink-0 items-center gap-1.5 truncate text-xs text-muted-foreground max-sm:hidden"><ProjectIcon code={t.project.key} size="xs" />{t.project.name}</span>}
                  <DueText due={t.due} done={t.status === "done"} className="w-20 shrink-0 text-right text-xs" />
                </li>
              ))}
              {!lists[tab].length && (
                <li>{tab === "overdue" ? <AllDone title="Nothing overdue" /> : tab === "done" ? <AllDone title="Nothing finished yet" /> : <AllDone title="You're all caught up">Add a task above when something comes up.</AllDone>}</li>
              )}
            </ul>
          )}
        </Card>

        <div className="flex flex-col gap-4">
          <Card className="gap-3">
            <CardHeader className="items-center"><CardTitle className="flex-1 text-base">Projects</CardTitle></CardHeader>
            <div className="grid grid-cols-1 gap-1 px-3 sm:grid-cols-2">
              {me.teams.some((t) => t.can_create) && (
                <Link to="/projects/new" className="flex items-center gap-3 rounded-lg p-2 text-[13px] text-muted-foreground hover:bg-muted hover:no-underline">
                  <span className="flex size-8 items-center justify-center rounded-lg border border-dashed"><PlusIcon className="size-4" /></span>Create project
                </Link>
              )}
              {projects.slice(0, 7).map((p) => (
                <Link key={p.key} to={"/p/" + p.key} className="flex min-w-0 items-center gap-3 rounded-lg p-2 text-[13px] text-foreground hover:bg-muted hover:no-underline">
                  <ProjectIcon code={p.key} size="md" />
                  <span className="min-w-0"><span className="block truncate font-medium">{p.name}</span><span className="block truncate text-xs text-muted-foreground">{p.team?.name || "Shared with you"}</span></span>
                </Link>
              ))}
            </div>
            {!projects.length && (me.admin && !me.teams.length
              ? <p className="px-5 text-[13px] text-muted-foreground">Projects belong to teams. <Link to="/admin?new=1">Make your first team</Link> to get started.</p>
              : <p className="px-5 text-[13px] text-muted-foreground">You're not on any projects yet.</p>)}
          </Card>
          {!me.guest && (
            <Card className="gap-3">
              <CardHeader className="items-center">
                <CardTitle className="flex-1 text-base"><Link to="/goals" className="text-foreground hover:no-underline">Goals</Link></CardTitle>
                <TargetIcon className="size-4 text-muted-foreground" />
              </CardHeader>
              <ul className="flex flex-col gap-3 px-5">
                {(goals?.goals || []).slice(0, 4).map((g) => (
                  <li key={g.id}>
                    <Link to={"/goals/" + g.id} className="flex flex-col gap-1.5 text-[13px] text-foreground hover:no-underline">
                      <span className="flex items-center gap-2"><span className="min-w-0 flex-1 truncate font-medium">{g.title}</span><span className="text-xs text-muted-foreground tabular-nums">{g.percent}%</span></span>
                      <Progress value={g.percent} aria-label={`${g.title}: ${g.percent}%`} />
                      <span className="text-xs text-muted-foreground"><Name email={g.owner} /></span>
                    </Link>
                  </li>
                ))}
                {goals && !goals.goals.length && <li className="text-[13px] text-muted-foreground">No goals yet. <Link to="/goals?new=1">Set one</Link>.</li>}
              </ul>
            </Card>
          )}
        </div>
      </div>
    </div>
  );
}
