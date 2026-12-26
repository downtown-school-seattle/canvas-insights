// Goals: what the school is working toward, with progress from the projects behind each.
import { ArrowLeftIcon, PlusIcon, TargetIcon } from "lucide-react";
import { useEffect, useState } from "react";
import { post, put } from "@/api";
import { refresh, setData, useData } from "@/data";
import { ago, long } from "@/dates";
import { cn } from "@/lib/utils";
import { Link, navigate, setQuery, TaskLink, usePlace } from "@/router";
import type { Goal, Project } from "@/types";
import { Avatar, Empty, Name, PageHeader, Problem, ProjectIcon, Spinner, StatusDot, useMe } from "@/components/common";
import { DateField, PeopleList } from "@/components/pickers";
import { attempt } from "@/components/toast";
import { Badge, FieldRow, Input, SettingsCard, Textarea } from "@/components/ui/basics";
import { Button } from "@/components/ui/button";
import { Dialog, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Checkbox, Popover, PopoverContent, PopoverTrigger, Progress } from "@/components/ui/menus";

function progressFrom(projects: number, tasks: number): string {
  const parts = [projects && `${projects} project${projects === 1 ? "" : "s"}`, tasks && `${tasks} linked task${tasks === 1 ? "" : "s"}`].filter(Boolean);
  return parts.length ? " across " + parts.join(" and ") : "";
}

const TONE: Record<string, "success" | "warning" | "danger"> = { on_track: "success", at_risk: "warning", off_track: "danger" };

export function GoalStatus({ status }: { status?: string }) {
  const me = useMe();
  if (!status) return <Badge variant="outline" className="rounded-full">No update yet</Badge>;
  return <Badge variant={TONE[status]} className="rounded-full">{me.choices.goal_statuses.find(([k]) => k === status)?.[1]}</Badge>;
}

export function Goals() {
  const place = usePlace();
  const { data, error, reload } = useData<{ goals: Goal[]; people: string[] }>("/goals");
  const adding = place.query.get("new") === "1";
  return (
    <div className="flex min-h-full flex-col">
      <PageHeader title="Goals" icon={<span className="flex size-9 items-center justify-center rounded-xl bg-muted"><TargetIcon className="size-5 text-muted-foreground" /></span>}
        subtitle="What we're working toward. Progress counts finished tasks in each goal's projects, and tasks linked to it."
        actions={<Button size="sm" onClick={() => setQuery({ new: "1" })}><PlusIcon />New goal</Button>} />
      <div className="px-4 py-5 md:px-6">
        {error ? <Problem error={error} retry={reload} /> : !data ? <Spinner /> : !data.goals.length ? (
          <Empty title="No goals yet" icon={<TargetIcon className="size-5" />} action={<Button size="sm" onClick={() => setQuery({ new: "1" })}><PlusIcon />New goal</Button>}>Set one, link the projects and tasks that move it, and post a short update now and then.</Empty>
        ) : (
          <div className="overflow-hidden rounded-xl border bg-card">
            <div className="hidden grid-cols-[minmax(0,1fr)_9rem_10rem_8rem] gap-4 border-b px-5 py-2 text-xs font-medium text-muted-foreground md:grid"><span>Goal</span><span>Status</span><span>Progress</span><span>Owner</span></div>
            {data.goals.map((g) => (
              <Link key={g.id} to={"/goals/" + g.id} className="grid items-center gap-x-4 gap-y-2 border-b px-5 py-3.5 text-foreground last:border-0 hover:bg-muted/40 hover:no-underline md:grid-cols-[minmax(0,1fr)_9rem_10rem_8rem]">
                <span className="min-w-0"><span className="block truncate text-sm font-medium">{g.title}</span>{g.due && <span className="text-xs text-muted-foreground">Due {long(g.due)}</span>}</span>
                <span><GoalStatus status={g.latest?.status} /></span>
                <span className="flex items-center gap-2"><Progress value={g.percent} className="flex-1" aria-label={`${g.percent}% done`} /><span className="w-9 text-right text-xs tabular-nums">{g.percent}%</span></span>
                <span className="flex items-center gap-2 truncate text-[13px]"><Avatar email={g.owner} size="xs" tip={false} /><Name email={g.owner} /></span>
              </Link>
            ))}
          </div>
        )}
      </div>
      <Dialog open={adding} onOpenChange={(o) => !o && setQuery({ new: null })} label="New goal">
        {adding && data && <NewGoal people={data.people} onDone={() => setQuery({ new: null })} />}
      </Dialog>
    </div>
  );
}

function NewGoal({ people, onDone }: { people: string[]; onDone: () => void }) {
  const me = useMe();
  const [title, setTitle] = useState("");
  const [owner, setOwner] = useState(me.me);
  const [due, setDue] = useState<string | null>(null);
  const [description, setDescription] = useState("");
  return (
    <form onSubmit={(e) => { e.preventDefault(); void attempt(async () => { const r = await post<{ id: string }>("/goals", { title, owner, due, description }); refresh("/goals"); onDone(); navigate("/goals/" + r.id); }); }}>
      <DialogHeader><DialogTitle>New goal</DialogTitle></DialogHeader>
      <div className="flex flex-col gap-4">
        <FieldRow label="Goal"><Input value={title} onChange={(e) => setTitle(e.target.value)} required maxLength={200} placeholder="Every student has a laptop by spring" autoFocus /></FieldRow>
        <div className="grid grid-cols-2 gap-3">
          <FieldRow label="Owner">
            <Popover>
              <PopoverTrigger className="flex h-8 items-center gap-2 rounded-md border px-2 text-left text-sm"><Avatar email={owner} size="xs" tip={false} /><span className="truncate"><Name email={owner} /></span></PopoverTrigger>
              <PopoverContent className="w-72 p-0"><PeopleList people={people} chosen={[owner]} single onToggle={(e) => setOwner(e)} /></PopoverContent>
            </Popover>
          </FieldRow>
          <FieldRow label="Due" hint="optional"><span className="flex h-8 items-center rounded-md border px-1"><DateField value={due} onChange={setDue} placeholder="No date" /></span></FieldRow>
        </div>
        <FieldRow label="Description" hint="optional"><Textarea value={description} onChange={(e) => setDescription(e.target.value)} rows={3} maxLength={10000} /></FieldRow>
      </div>
      <DialogFooter><Button variant="outline" onClick={onDone}>Cancel</Button><Button type="submit" disabled={!title.trim()}>Create goal</Button></DialogFooter>
    </form>
  );
}

export function GoalPage({ id }: { id: string }) {
  const me = useMe();
  const path = `/goals/${encodeURIComponent(id)}`;
  const { data, error, reload } = useData<{ goal: Goal; projects: Project[] }>(path);
  const [status, setStatus] = useState("on_track");
  const [body, setBody] = useState("");
  useEffect(() => { if (data?.goal.latest) setStatus(data.goal.latest.status); }, [data?.goal.latest]);
  if (error) return <Problem error={error} retry={reload} />;
  if (!data) return <Spinner />;
  const g = data.goal;
  const keys = g.projects.flatMap((p) => (p.key ? [p.key] : []));
  const linked = new Set(keys);
  const hidden = g.projects.length - keys.length;
  const setProjects = (keys: string[]) => void attempt(async () => { setData(path, await put(`${path}/projects`, { projects: keys })); refresh("/goals"); });
  return (
    <div className="mx-auto flex max-w-4xl flex-col gap-5 px-4 py-6 md:px-6">
      <Link to="/goals" className="flex w-fit items-center gap-1.5 text-[13px] text-muted-foreground hover:text-foreground"><ArrowLeftIcon className="size-4" />Goals</Link>
      <header className="flex flex-wrap items-start gap-3">
        <div className="min-w-0 flex-1">
          <h1 className="text-2xl font-semibold tracking-tight">{g.title}</h1>
          <p className="mt-1 flex items-center gap-2 text-[13px] text-muted-foreground"><Avatar email={g.owner} size="xs" tip={false} /><Name email={g.owner} />{g.due && <span>· Due {long(g.due)}</span>}</p>
        </div>
        <GoalStatus status={g.latest?.status} />
      </header>
      {g.description && <p className="text-sm whitespace-pre-wrap">{g.description}</p>}
      <div className="grid gap-4 md:grid-cols-[minmax(0,1fr)_18rem]">
        <SettingsCard title="Updates">
          {g.can_edit && (
            <form className="flex flex-col gap-2" onSubmit={(e) => { e.preventDefault(); void attempt(async () => { setData(path, await post(`${path}/updates`, { status, body })); setBody(""); refresh("/goals"); }, "Update posted."); }}>
              <div className="flex rounded-md bg-muted p-0.5 text-xs" role="radiogroup" aria-label="How it's going">
                {me.choices.goal_statuses.map(([k, l]) => (
                  <button type="button" key={k} role="radio" aria-checked={status === k} onClick={() => setStatus(k)}
                    className={cn("flex-1 rounded px-2 py-1 font-medium text-muted-foreground", status === k && "bg-background text-foreground shadow-xs")}>{l}</button>
                ))}
              </div>
              <Textarea value={body} onChange={(e) => setBody(e.target.value)} rows={3} placeholder="What's happened, what's next, anything in the way?" aria-label="Update" required maxLength={5000} />
              <div className="flex justify-end"><Button type="submit" size="sm" disabled={!body.trim()}>Post update</Button></div>
            </form>
          )}
          {!g.updates.length ? <p className="text-[13px] text-muted-foreground">No updates yet.</p> : (
            <ol className="flex flex-col gap-4">
              {g.updates.map((u, i) => (
                <li key={i} className="flex gap-3">
                  <Avatar email={u.author} size="md" />
                  <div className="min-w-0 flex-1">
                    <p className="flex flex-wrap items-center gap-2 text-[13px]"><b className="font-semibold"><Name email={u.author} /></b><GoalStatus status={u.status} /><span className="text-xs text-muted-foreground">{ago(u.at)}</span></p>
                    <p className="mt-1 text-sm whitespace-pre-wrap">{u.body}</p>
                  </div>
                </li>
              ))}
            </ol>
          )}
        </SettingsCard>
        <div className="flex flex-col gap-4">
          <SettingsCard title="Progress">
            <p className="text-3xl font-semibold tabular-nums">{g.percent}%</p>
            <Progress value={g.percent} aria-label={`${g.percent}% done`} />
            <p className="text-xs text-muted-foreground">{g.done} of {g.total} tasks done{progressFrom(g.projects.length, g.tasks.length)}.</p>
          </SettingsCard>
          <SettingsCard title="Projects">
            <ul className="flex flex-col gap-1.5">
              {(g.can_edit ? data.projects : data.projects.filter((p) => linked.has(p.key))).map((p) => (
                <li key={p.key} className="flex items-center gap-2 text-[13px]">
                  {g.can_edit && <Checkbox checked={linked.has(p.key)} aria-label={`Link ${p.name}`} onCheckedChange={(v) => setProjects(v ? [...keys, p.key] : keys.filter((k) => k !== p.key))} />}
                  <ProjectIcon code={p.key} size="xs" /><Link to={"/p/" + p.key} className="truncate text-foreground">{p.name}</Link>
                </li>
              ))}
              {hidden > 0 && <li className="text-[13px] text-muted-foreground">{hidden === 1 ? "A private project" : `${hidden} private projects`}</li>}
            </ul>
          </SettingsCard>
          <SettingsCard title="Linked tasks">
            {!g.tasks.length ? (
              <p className="text-[13px] text-muted-foreground">None yet. Open a task and pick this goal under Goals to count it here.</p>
            ) : (
              <ul className="flex flex-col gap-1.5">
                {g.tasks.map((t, i) => (
                  <li key={t.key || "private-" + i} className="flex min-w-0 items-center gap-2 text-[13px]">
                    <StatusDot status={t.status} />
                    {t.key ? <TaskLink taskKey={t.key} className="truncate text-foreground">{t.title}</TaskLink>
                      : <span className="truncate text-muted-foreground">{t.title}</span>}
                    {t.project && <span className="ml-auto shrink-0 truncate text-xs text-muted-foreground">{t.project}</span>}
                  </li>
                ))}
              </ul>
            )}
          </SettingsCard>
        </div>
      </div>
    </div>
  );
}
