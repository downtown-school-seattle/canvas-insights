// A project's settings, people and milestones. Leads only (the server checks).
import { ArchiveIcon, ArrowLeftIcon, DiamondIcon, GlobeIcon, LockIcon, XIcon } from "lucide-react";
import { useState } from "react";
import { del, patch, post } from "@/api";
import { refresh, setData, useData } from "@/data";
import { long, short } from "@/dates";
import { Link, navigate } from "@/router";
import type { Level, Milestone, Project, ProjectData } from "@/types";
import { Avatar, Name, Problem, ProjectIcon, Spinner, useMe } from "@/components/common";
import { DateField } from "@/components/pickers";
import { attempt, confirm } from "@/components/toast";
import { Badge, FieldRow, Input, NativeSelect, OptionCards, SettingsCard, Textarea } from "@/components/ui/basics";
import { Button } from "@/components/ui/button";

interface Access {
  project: Project; rows: { email: string; can: Level; guest: boolean; until: string | null; expired: boolean }[];
}
const LEVEL: Record<Level, string> = { view: "Can view", comment: "Can comment", edit: "Can edit", lead: "Lead" };

export function ProjectSettings({ projectKey }: { projectKey: string }) {
  const path = `/projects/${projectKey}/access`;
  const { data, error, reload } = useData<Access>(path);
  const { data: pd } = useData<ProjectData>(`/projects/${projectKey}`);
  if (error) return <Problem error={error} retry={reload} />;
  if (!data) return <Spinner />;
  const p = data.project;
  const changed = (a: Access) => {
    setData(path, a);
    refresh("/me", "/projects/");
  };
  return (
    <div className="mx-auto flex max-w-3xl flex-col gap-5 px-4 py-6 md:px-6">
      <Link to={"/p/" + p.key} className="flex w-fit items-center gap-1.5 text-[13px] text-muted-foreground hover:text-foreground"><ArrowLeftIcon className="size-4" />Back to project</Link>
      <div className="flex items-center gap-3"><ProjectIcon code={p.key} size="lg" /><div><h1 className="text-xl font-semibold tracking-tight">{p.name}</h1><p className="text-[13px] text-muted-foreground">Settings and people</p></div></div>
      <Details p={p} onSaved={changed} />
      <People data={data} onChanged={changed} />
      <Milestones projectKey={p.key} milestones={pd?.milestones || []} />
      <SettingsCard title={p.archived ? "Restore this project" : "Archive this project"}
        description={p.archived ? "It returns to menus and people can change its tasks again." : "It leaves the menus and its tasks can't change. Nothing is deleted, and you can restore it."}>
        <div><Button variant={p.archived ? "default" : "outline"} className={p.archived ? "" : "text-destructive hover:bg-danger-soft hover:text-destructive"} onClick={() => void attempt(async () => {
          await post(`/projects/${p.key}/archive`, { archived: !p.archived }); refresh(); if (!p.archived) navigate("/");
        }, p.archived ? "Project restored." : "Project archived.")}><ArchiveIcon />{p.archived ? "Restore project" : "Archive project"}</Button></div>
      </SettingsCard>
    </div>
  );
}

function Details({ p, onSaved }: { p: Project; onSaved: (a: Access) => void }) {
  const [name, setName] = useState(p.name);
  const [description, setDescription] = useState(p.description);
  const [visibility, setVisibility] = useState(p.visibility);
  const dirty = name !== p.name || description !== p.description || visibility !== p.visibility;
  return (
    <form onSubmit={(e) => { e.preventDefault(); void attempt(async () => onSaved(await patch<Access>(`/projects/${p.key}`, { name, description, visibility })), "Saved."); }}>
      <SettingsCard title="Details" footer={<Button type="submit" size="sm" disabled={!dirty}>Save changes</Button>}>
        <FieldRow label="Name"><Input value={name} onChange={(e) => setName(e.target.value)} required maxLength={80} /></FieldRow>
        <FieldRow label="Description"><Textarea value={description} onChange={(e) => setDescription(e.target.value)} rows={3} maxLength={10000} /></FieldRow>
        <div className="flex flex-col gap-2"><span className="text-[13px] font-medium">Who can see it</span>
          <OptionCards name="vis" value={visibility} onChange={setVisibility} options={[
            { value: "staff", title: "All staff", body: p.team ? `${p.team.name} can edit; other staff can see and comment.` : "The team can edit; other staff can comment.", icon: <GlobeIcon />, disabled: !p.team },
            { value: "private", title: "Private", body: "Only people added below.", icon: <LockIcon /> },
          ]} />
        </div>
      </SettingsCard>
    </form>
  );
}

function People({ data, onChanged }: { data: Access; onChanged: (a: Access) => void }) {
  const me = useMe();
  const p = data.project;
  const [email, setEmail] = useState("");
  const [can, setCan] = useState<Level>("edit");
  const [until, setUntil] = useState<string | null>(null);
  const outside = email.includes("@") && !email.trim().toLowerCase().endsWith("@" + me.me.split("@")[1]);
  return (
    <SettingsCard title="People" description={p.visibility === "staff" && p.team ? `Everyone in ${p.team.name} can edit, and other staff can comment. Add people here to give them more, or to share with others.` : "Only the people here can see this project."}>
      <form className="flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); void attempt(async () => { onChanged(await post<Access>(`/projects/${p.key}/members`, { email: email.trim(), can, until })); setEmail(""); setUntil(null); }); }}>
        <FieldRow label="Add someone" className="min-w-52 flex-1"><Input type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="name@school.org" required /></FieldRow>
        <FieldRow label="Access" className="w-36"><NativeSelect value={can} onChange={(e) => setCan(e.target.value as Level)}>{(outside ? me.choices.guest_levels : me.choices.levels).map((l) => <option key={l} value={l}>{LEVEL[l]}</option>)}</NativeSelect></FieldRow>
        <Button type="submit" disabled={outside}>Add</Button>
        {outside && <p className="basis-full text-xs text-muted-foreground">That's an address outside school. Docket is for faculty and staff.</p>}
      </form>
      <ul className="-mx-5 border-t">
        {data.rows.map((r) => (
          <li key={r.email} className="flex items-center gap-3 border-b px-5 py-2.5 last:border-0">
            <Avatar email={r.email} size="md" />
            <div className="min-w-0 flex-1">
              <p className="flex items-center gap-1.5 text-[13px] font-medium"><Name email={r.email} />{r.email === me.me && <Badge variant="outline">You</Badge>}{r.guest && <Badge variant="warning">Guest</Badge>}</p>
              <p className="truncate text-xs text-muted-foreground">{r.email}{r.guest && r.until && (r.expired ? ` · access ended ${long(r.until)}` : ` · until ${long(r.until)}`)}</p>
            </div>
            <NativeSelect className="w-32" aria-label={`Access for ${r.email}`} value={r.can}
              onChange={(e) => void attempt(async () => onChanged(await post<Access>(`/projects/${p.key}/members`, { email: r.email, can: e.target.value, until: r.until })))}>
              {(r.guest ? me.choices.guest_levels : me.choices.levels).map((l) => <option key={l} value={l}>{LEVEL[l]}</option>)}
            </NativeSelect>
            <Button variant="ghost" size="icon-sm" aria-label={`Remove ${r.email}`} onClick={async () => {
              if (await confirm(`Remove ${r.email}?`, "They'll lose access to this project.", "Remove")) void attempt(async () => onChanged(await del<Access>(`/projects/${p.key}/members/${encodeURIComponent(r.email)}`)));
            }}><XIcon /></Button>
          </li>
        ))}
        {!data.rows.length && <li className="px-5 py-4 text-[13px] text-muted-foreground">Nobody added yet.</li>}
      </ul>
    </SettingsCard>
  );
}

function Milestones({ projectKey, milestones }: { projectKey: string; milestones: Milestone[] }) {
  const me = useMe();
  const [name, setName] = useState("");
  const [date, setDate] = useState<string | null>(null);
  const after = () => refresh(`/projects/${projectKey}`);
  return (
    <SettingsCard title="Milestones" description="Key dates, shown on the timeline and dashboard. Tasks can be tied to one.">
      {milestones.length > 0 && (
        <ul className="-mx-5 border-y">
          {[...milestones].sort((a, b) => a.date.localeCompare(b.date)).map((m) => (
            <li key={m.id} className="flex items-center gap-3 border-b px-5 py-2.5 text-[13px] last:border-0">
              <DiamondIcon className="size-3.5 fill-current text-muted-foreground" /><span className="flex-1">{m.name}</span><span className="text-muted-foreground">{short(m.date, me.today)}</span>
              <Button variant="ghost" size="icon-sm" aria-label={`Remove ${m.name}`} onClick={() => void attempt(async () => { await del(`/projects/${projectKey}/milestones/${m.id}`); after(); })}><XIcon /></Button>
            </li>
          ))}
        </ul>
      )}
      <form className="flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); void attempt(async () => { await post(`/projects/${projectKey}/milestones`, { name, date }); setName(""); setDate(null); after(); }); }}>
        <FieldRow label="Milestone" className="min-w-52 flex-1"><Input value={name} onChange={(e) => setName(e.target.value)} required maxLength={80} placeholder="Report cards due" /></FieldRow>
        <FieldRow label="Date"><span className="flex h-8 items-center rounded-md border px-1"><DateField value={date} onChange={setDate} placeholder="Pick a date" /></span></FieldRow>
        <Button type="submit" variant="outline" disabled={!date}>Add milestone</Button>
      </form>
    </SettingsCard>
  );
}
