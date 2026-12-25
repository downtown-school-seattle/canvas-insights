// Admin: who's on Docket, the account Docket sends email from, and teams.
import { PencilIcon, PlusIcon, ShieldIcon, UsersIcon } from "lucide-react";
import { useState } from "react";
import { del, patch, post } from "@/api";
import { refresh, setData, useData } from "@/data";
import { ago, exact } from "@/dates";
import { Link } from "@/router";
import type { TeamRef } from "@/types";
import { Avatar, Empty, Name, PageHeader, Problem, Spinner, useMe } from "@/components/common";
import { attempt, confirm } from "@/components/toast";
import { Badge, FieldRow, Input, SettingsCard } from "@/components/ui/basics";
import { Button } from "@/components/ui/button";
import { Dialog, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";

interface PersonRow { email: string; ways: string[]; first_seen: string | null; added: boolean; you: boolean }
interface PeopleData { members: PersonRow[]; waiting: PersonRow[] }

function AdminOnly() {
  return <Problem error={{ message: "Only admins can see this page.", status: 403 }} />;
}

export function AdminPeople() {
  const me = useMe();
  const path = "/admin/people";
  const { data, error, reload } = useData<PeopleData>(me.admin ? path : null);
  const [email, setEmail] = useState("");
  if (!me.admin) return <AdminOnly />;
  if (error) return <Problem error={error} retry={reload} />;
  if (!data) return <Spinner />;
  const set = (d: PeopleData) => { setData(path, d); refresh("/me", "/teams"); };
  const add = (a: string) => attempt(async () => { set(await post<PeopleData>(path, { email: a })); setEmail(""); }, `${a} can use Docket now.`);
  return (
    <div className="flex min-h-full flex-col">
      <PageHeader title="People on Docket" icon={<span className="flex size-9 items-center justify-center rounded-xl bg-muted"><ShieldIcon className="size-5 text-muted-foreground" /></span>}
        subtitle="Faculty and staff join the first time they open Docket. Add someone here to give them tasks before then, or take someone off." />
      <div className="flex max-w-3xl flex-col gap-5 px-4 py-6 md:px-6">
        <SettingsCard title="Add someone">
          <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); void add(email.trim()); }}>
            <Input type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder={`name@${me.me.split("@")[1]}`} required aria-label="School email" />
            <Button type="submit"><PlusIcon />Add</Button>
          </form>
        </SettingsCard>
        {data.waiting.length > 0 && (
          <SettingsCard title="Taken off Docket" description="An admin took them off the list. Let them back in here.">
            <ul className="-mx-5 border-t">
              {data.waiting.map((r) => (
                <li key={r.email} className="flex items-center gap-3 border-b px-5 py-2.5 last:border-0">
                  <Avatar email={r.email} size="md" />
                  <div className="min-w-0 flex-1"><p className="text-[13px] font-medium"><Name email={r.email} /></p><p className="truncate text-xs text-muted-foreground">{r.email}{r.first_seen && <> · first opened <span title={exact(r.first_seen)}>{ago(r.first_seen)}</span></>}</p></div>
                  <Button size="sm" onClick={() => void add(r.email)}>Let in</Button>
                </li>
              ))}
            </ul>
          </SettingsCard>
        )}
        <SettingsCard title={`On Docket · ${data.members.length}`}>
          <ul className="-mx-5 border-t">
            {data.members.map((r) => (
              <li key={r.email} className="flex items-center gap-3 border-b px-5 py-2.5 last:border-0">
                <Avatar email={r.email} size="md" />
                <div className="min-w-0 flex-1">
                  <p className="flex items-center gap-1.5 text-[13px] font-medium"><Name email={r.email} />{r.you && <Badge variant="outline">You</Badge>}</p>
                  <p className="truncate text-xs text-muted-foreground">{r.email} · {r.ways.length ? r.ways.join(", ") : "Admin"}</p>
                </div>
                {r.added && !r.you && (
                  <Button variant="ghost" size="sm" onClick={async () => {
                    const other = r.ways.filter((w) => w !== "Added");
                    if (await confirm(`Take ${r.email} off the list?`, other.length ? `They stay on Docket through: ${other.join(", ")}.` : "They won't be able to open Docket. Their tasks stay.", "Take off")) {
                      void attempt(async () => set(await del<PeopleData>(`${path}/${encodeURIComponent(r.email)}`)));
                    }
                  }}>Take off list</Button>
                )}
              </li>
            ))}
          </ul>
        </SettingsCard>
      </div>
    </div>
  );
}

interface TeamRow extends TeamRef { group: string; people: number }

function queryFlag(name: string) {
  return new URLSearchParams(window.location.search).get(name) === "1";
}

export function AdminTeams() {
  const me = useMe();
  const { data, error, reload } = useData<{ teams: TeamRow[] }>(me.admin ? "/admin/teams" : null);
  const [editing, setEditing] = useState<TeamRow | "new" | null>(() => queryFlag("new") ? "new" : null);
  if (!me.admin) return <AdminOnly />;
  if (error) return <Problem error={error} retry={reload} />;
  if (!data) return <Spinner />;
  return (
    <div className="flex min-h-full flex-col">
      <PageHeader title="Teams" icon={<span className="flex size-9 items-center justify-center rounded-xl bg-muted"><UsersIcon className="size-5 text-muted-foreground" /></span>}
        subtitle="A team holds projects and the people who work on them. Team leads add people and start projects."
        actions={<Button size="sm" onClick={() => setEditing("new")}><PlusIcon />New team</Button>} />
      <div className="max-w-4xl px-4 py-6 md:px-6">
        {!data.teams.length ? <Empty title="No teams yet" icon={<UsersIcon className="size-5" />} action={<Button size="sm" onClick={() => setEditing("new")}><PlusIcon />New team</Button>}>Make the first one, then add its people.</Empty> : (
          <div className="overflow-hidden rounded-xl border bg-card">
            {data.teams.map((t) => (
              <div key={t.id} className="flex items-center gap-3 border-b px-5 py-3 last:border-0">
                <span className="flex size-9 items-center justify-center rounded-lg bg-muted"><UsersIcon className="size-4 text-muted-foreground" /></span>
                <div className="min-w-0 flex-1">
                  <Link to={"/teams/" + t.id} className="text-sm font-medium text-foreground">{t.name}</Link>
                  <p className="flex flex-wrap gap-x-2 text-xs text-muted-foreground"><span>{t.people} {t.people === 1 ? "person" : "people"}</span>{t.group && <span>· group {t.group}</span>}{t.slack && <span>· Slack {t.slack}</span>}</p>
                </div>
                <Button variant="ghost" size="sm" onClick={() => setEditing(t)}><PencilIcon />Edit</Button>
              </div>
            ))}
          </div>
        )}
      </div>
      <Dialog open={!!editing} onOpenChange={(o) => !o && setEditing(null)} label={editing === "new" ? "New team" : "Edit team"}>
        {editing && <TeamForm team={editing === "new" ? undefined : editing} onDone={() => setEditing(null)} />}
      </Dialog>
    </div>
  );
}

function TeamForm({ team, onDone }: { team?: TeamRow; onDone: () => void }) {
  const [name, setName] = useState(team?.name || "");
  const [group, setGroup] = useState(team?.group || "");
  const [slack, setSlack] = useState(team?.slack || "");
  return (
    <form onSubmit={(e) => {
      e.preventDefault();
      void attempt(async () => {
        const body = { name, group, slack };
        if (team) setData("/admin/teams", await patch(`/teams/${team.id}`, body)); else await post("/teams", body);
        refresh("/admin/teams", "/me", "/teams");
        onDone();
      }, team ? "Team saved." : "Team made.");
    }}>
      <DialogHeader><DialogTitle>{team ? "Edit team" : "New team"}</DialogTitle></DialogHeader>
      <div className="flex flex-col gap-4">
        <FieldRow label="Name"><Input value={name} onChange={(e) => setName(e.target.value)} required maxLength={80} placeholder="Facilities" autoFocus /></FieldRow>
        <FieldRow label="Google Group" hint="optional: everyone in it joins the team"><Input type="email" value={group} onChange={(e) => setGroup(e.target.value)} placeholder="facilities@school.org" /></FieldRow>
        <FieldRow label="Slack channel" hint="optional: new and finished tasks are posted there"><Input value={slack} onChange={(e) => setSlack(e.target.value)} placeholder="#facilities" /></FieldRow>
      </div>
      <DialogFooter><Button variant="outline" onClick={onDone}>Cancel</Button><Button type="submit">{team ? "Save" : "Create team"}</Button></DialogFooter>
    </form>
  );
}
