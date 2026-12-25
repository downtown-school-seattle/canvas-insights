// A team: its projects, its people, and a timeline across its projects.
import { LockIcon, PlusIcon, UsersIcon, XIcon } from "lucide-react";
import { useState } from "react";
import { del, post, put } from "@/api";
import { refresh, setData, useData } from "@/data";
import { cn } from "@/lib/utils";
import { Link, navigate, setQuery, usePlace } from "@/router";
import type { Project, TeamRef } from "@/types";
import { Avatar, Empty, Name, PageHeader, Problem, ProjectIcon, Spinner, useMe } from "@/components/common";
import { PeopleList } from "@/components/pickers";
import { attempt, confirm } from "@/components/toast";
import { Badge, FieldRow, Input, NativeSelect, Textarea } from "@/components/ui/basics";
import { Button } from "@/components/ui/button";
import { Checkbox, Popover, PopoverContent, PopoverTrigger } from "@/components/ui/menus";
import { TimelineView } from "@/features/Timeline";

interface TeamData {
  team: TeamRef & { group: string }; members: { email: string; lead: boolean; added: boolean; via_group: boolean }[];
  projects: Project[]; can_manage: boolean; can_create: boolean; known: string[];
  forms: RequestForm[];
}
interface RequestForm { id?: string; name: string; intro: string; project: string; approver: string | null; approval?: boolean }

export function TeamPage({ id }: { id: string }) {
  const me = useMe();
  const place = usePlace();
  const tab = place.query.get("tab") || "projects";
  const path = `/teams/${encodeURIComponent(id)}`;
  const { data, error, reload } = useData<TeamData>(path);
  const [lead, setLead] = useState(false);
  const [adding, setAdding] = useState(false);
  if (error) return <Problem error={error} retry={reload} />;
  if (!data) return <Spinner />;
  const live = data.projects.filter((p) => !p.archived);
  const old = data.projects.filter((p) => p.archived);
  const changed = (d: TeamData) => { setData(path, d); refresh("/me"); };
  return (
    <div className="flex min-h-full flex-col">
      <PageHeader title={data.team.name} icon={<span className="flex size-9 items-center justify-center rounded-xl bg-muted"><UsersIcon className="size-5 text-muted-foreground" /></span>}
        subtitle={`${data.members.length} ${data.members.length === 1 ? "member" : "members"} · ${live.length} project${live.length === 1 ? "" : "s"}`}
        actions={data.can_create && <Button size="sm" onClick={() => navigate("/projects/new?team=" + data.team.id)}><PlusIcon />New project</Button>}>
        <nav className="-mb-px mt-3 flex gap-1">
          {[["projects", "Projects"], ["members", "Members"], ["requests", "Request forms"], ["timeline", "Timeline"]].map(([k, l]) => (
            <button key={k} type="button" aria-current={tab === k ? "page" : undefined} onClick={() => setQuery({ tab: k === "projects" ? null : k })}
              className={cn("h-9 border-b-2 border-transparent px-2.5 text-[13px] font-medium text-muted-foreground hover:text-foreground", tab === k && "border-primary text-foreground")}>{l}</button>
          ))}
        </nav>
      </PageHeader>
      <div className="flex flex-col gap-4 px-4 py-5 md:px-6">
        {tab === "projects" && (live.length ? (
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
            {live.map((p) => (
              <Link key={p.key} to={"/p/" + p.key} className="flex flex-col gap-3 rounded-xl border bg-card p-4 text-foreground shadow-xs transition-shadow hover:shadow-md hover:no-underline">
                <div className="flex items-center gap-3"><ProjectIcon code={p.key} size="md" /><span className="min-w-0 flex-1"><span className="block truncate text-sm font-semibold">{p.name}</span><span className="text-xs text-muted-foreground">{p.key}</span></span>
                  {p.visibility === "private" && <LockIcon className="size-3.5 text-muted-foreground" aria-label="Private" />}</div>
                {p.description && <p className="line-clamp-2 text-[13px] text-muted-foreground">{p.description}</p>}
              </Link>
            ))}
          </div>
        ) : <Empty title="No projects yet">{data.can_create ? "Start one with New project." : "When a lead starts one, it shows here."}</Empty>)}
        {tab === "projects" && old.length > 0 && (
          <details className="text-[13px]"><summary className="cursor-pointer text-muted-foreground">{old.length} archived project{old.length === 1 ? "" : "s"}</summary>
            <ul className="mt-2 flex flex-col gap-1">{old.map((p) => <li key={p.key}><Link to={"/p/" + p.key}>{p.name}</Link></li>)}</ul></details>
        )}
        {tab === "members" && (
          <div className="max-w-3xl rounded-xl border bg-card">
            <div className="flex items-center gap-3 border-b p-4">
              <p className="flex-1 text-[13px] text-muted-foreground">{data.team.group ? `Everyone in ${data.team.group} is a member automatically.` : "Members can edit the team's open projects. Leads can also add people and start projects."}</p>
              {data.can_manage && (
                <Popover open={adding} onOpenChange={setAdding}>
                  <PopoverTrigger asChild><Button size="sm"><PlusIcon />Add member</Button></PopoverTrigger>
                  <PopoverContent align="end" className="w-80 p-0">
                    <PeopleList people={data.known.filter((k) => !data.members.some((m) => m.email === k))} chosen={[]} allowAny single placeholder="Name or school email"
                      onToggle={(e) => void attempt(async () => { changed(await post<TeamData>(`${path}/members`, { email: e, lead })); setAdding(false); })} />
                    <label className="flex items-center gap-2 border-t p-3 text-[13px]"><Checkbox checked={lead} onCheckedChange={(v) => setLead(!!v)} />Add as a lead</label>
                  </PopoverContent>
                </Popover>
              )}
            </div>
            <ul>
              {data.members.map((m) => (
                <li key={m.email} className="flex items-center gap-3 border-b px-4 py-3 last:border-0">
                  <Avatar email={m.email} size="lg" />
                  <div className="min-w-0 flex-1">
                    <p className="flex items-center gap-2 text-[13px] font-medium"><Name email={m.email} />{m.lead && <Badge variant="accent">Lead</Badge>}{m.email === me.me && <Badge variant="outline">You</Badge>}</p>
                    <p className="truncate text-xs text-muted-foreground">{m.email}{m.via_group ? " · from the team's group" : ""}</p>
                  </div>
                  {data.can_manage && m.added && (
                    <Button variant="ghost" size="icon-sm" aria-label={`Remove ${m.email}`} onClick={async () => {
                      if (await confirm(`Remove ${m.email} from the team?`, "Projects they were added to directly stay as they are.", "Remove")) void attempt(async () => changed(await del<TeamData>(`${path}/members/${encodeURIComponent(m.email)}`)));
                    }}><XIcon /></Button>
                  )}
                </li>
              ))}
            </ul>
          </div>
        )}
        {tab === "requests" && <RequestForms data={data} path={path} onSaved={changed} />}
        {tab === "timeline" && <TimelineView path={`${path}/timeline`} editable={false} />}
      </div>
    </div>
  );
}

/** The forms anyone on staff can use to ask this team for something, each sending to one of its projects. */
function RequestForms({ data, path, onSaved }: { data: TeamData; path: string; onSaved: (d: TeamData) => void }) {
  const live = data.projects.filter((p) => !p.archived);
  const [rows, setRows] = useState<RequestForm[] | null>(null);
  const editing = rows !== null;
  const list = rows ?? data.forms;
  const change = (i: number, c: Partial<RequestForm>) => setRows(list.map((r, j) => (j === i ? { ...r, ...c } : r)));
  const save = () => void attempt(async () => {
    onSaved(await put<TeamData>(`${path}/forms`, { forms: list.map((r) => ({ ...r, approver: r.approver || null })) }));
    setRows(null);
  }, "Request forms saved.");
  if (!data.can_manage && !data.forms.length) return <Empty title="No request forms">A lead can add forms here, so people across school can ask {data.team.name} for things.</Empty>;
  return (
    <div className="flex max-w-3xl flex-col gap-3">
      <p className="text-[13px] text-muted-foreground">
        Anyone on staff can ask {data.team.name} for something from <Link to="/ask">Ask a team</Link> in the menu. Each request becomes a task in the form's project, and the person who asked sees only its status, who has it and its date.
      </p>
      {list.map((f, i) => editing ? (
        <div key={f.id || i} className="flex flex-col gap-3 rounded-xl border bg-card p-4">
          <div className="grid gap-3 sm:grid-cols-2">
            <FieldRow label="Form name"><Input value={f.name} maxLength={80} onChange={(e) => change(i, { name: e.target.value })} placeholder="Tech help" /></FieldRow>
            <FieldRow label="Sends to">
              <NativeSelect value={f.project} onChange={(e) => change(i, { project: e.target.value })}>
                {live.map((p) => <option key={p.key} value={p.key}>{p.name}</option>)}
              </NativeSelect>
            </FieldRow>
          </div>
          <FieldRow label="What to tell people" hint="Optional"><Textarea value={f.intro} maxLength={600} rows={2} onChange={(e) => change(i, { intro: e.target.value })} placeholder="Say which room, and how urgent it is." /></FieldRow>
          <FieldRow label="Who approves" hint="Optional: requests wait for this person's yes">
            <Input type="email" value={f.approver || ""} onChange={(e) => change(i, { approver: e.target.value })} placeholder="School email" />
          </FieldRow>
          <Button variant="ghost" size="sm" className="w-fit text-muted-foreground" onClick={() => setRows(list.filter((_, j) => j !== i))}><XIcon />Remove this form</Button>
        </div>
      ) : (
        <div key={f.id || i} className="flex items-start gap-3 rounded-xl border bg-card px-4 py-3">
          <div className="min-w-0 flex-1">
            <p className="text-[13.5px] font-medium">{f.name}</p>
            <p className="text-xs text-muted-foreground">Sends to {live.find((p) => p.key === f.project)?.name || f.project}{f.approver ? <> · approved by <Name email={f.approver} /></> : f.approval ? " · needs approval" : ""}</p>
            {f.intro && <p className="mt-1 text-[13px] text-muted-foreground">{f.intro}</p>}
          </div>
        </div>
      ))}
      {data.can_manage && (
        <div className="flex flex-wrap gap-2">
          {editing ? (
            <>
              <Button size="sm" variant="outline" disabled={!live.length || list.length >= 12}
                onClick={() => setRows([...list, { name: "", intro: "", project: live[0]?.key || "", approver: null }])}><PlusIcon />Add a form</Button>
              <Button size="sm" onClick={save}>Save forms</Button>
              <Button size="sm" variant="ghost" onClick={() => setRows(null)}>Cancel</Button>
            </>
          ) : (
            <Button size="sm" variant="outline" disabled={!live.length} onClick={() => setRows(list.length ? list : [{ name: "", intro: "", project: live[0]?.key || "", approver: null }])}>
              {list.length ? "Change forms" : <><PlusIcon />Add a request form</>}
            </Button>
          )}
          {!live.length && <span className="self-center text-xs text-muted-foreground">Start a project first: forms send to one.</span>}
        </div>
      )}
    </div>
  );
}
