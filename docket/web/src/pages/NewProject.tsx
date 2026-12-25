import { GlobeIcon, LockIcon } from "lucide-react";
import { useState } from "react";
import { post } from "@/api";
import { refresh } from "@/data";
import { Link, navigate, usePlace } from "@/router";
import { Empty, ProjectIcon, useMe } from "@/components/common";
import { attempt } from "@/components/toast";
import { FieldRow, Input, NativeSelect, OptionCards, Textarea } from "@/components/ui/basics";
import { Button } from "@/components/ui/button";

function suggestKey(name: string) {
  const words = name.toUpperCase().replace(/[^A-Z0-9 ]/g, " ").split(/\s+/).filter(Boolean);
  if (!words.length) return "";
  return (words.length > 1 ? words.map((w) => w[0]).join("") : words[0]).replace(/^[0-9]+/, "").slice(0, words.length > 1 ? 6 : 3);
}

export function NewProject() {
  const me = useMe();
  const place = usePlace();
  const teams = me.teams.filter((t) => t.can_create);
  const [team, setTeam] = useState(place.query.get("team") || teams[0]?.id || "");
  const [name, setName] = useState("");
  const [key, setKey] = useState<string | null>(null);
  const [description, setDescription] = useState("");
  const [visibility, setVisibility] = useState<"staff" | "private">("staff");
  const code = key ?? suggestKey(name);
  if (!teams.length && me.admin) return (
    <Empty title="Start with a team" action={<Button size="sm" onClick={() => navigate("/admin?new=1")}>New team</Button>}>
      Every project belongs to a team: the people who work on it. Make your first team, then start its projects.
    </Empty>
  );
  if (!teams.length) return <Empty title="You can't start a project yet">Projects belong to a team. Ask a team lead or an admin to add you to one.</Empty>;
  return (
    <div className="mx-auto flex max-w-2xl flex-col gap-6 px-4 py-10">
      <div className="flex items-center gap-3">
        <ProjectIcon code={code || "NP"} size="lg" />
        <div><h1 className="text-2xl font-semibold tracking-tight">New project</h1><p className="text-[13px] text-muted-foreground">List, board, calendar and timeline for one piece of work. You'll be its lead.</p></div>
      </div>
      <form className="flex flex-col gap-5 rounded-xl border bg-card p-6 shadow-xs" onSubmit={(e) => {
        e.preventDefault();
        void attempt(async () => {
          const r = await post<{ key: string }>("/projects", { team, name, key: code, description, visibility });
          refresh("/me");
          navigate("/p/" + r.key);
        });
      }}>
        <FieldRow label="Project name"><Input value={name} onChange={(e) => setName(e.target.value)} required maxLength={80} placeholder="Gym renovation" autoFocus className="h-9" /></FieldRow>
        <div className="grid gap-4 sm:grid-cols-[minmax(0,1fr)_10rem]">
          <FieldRow label="Team"><NativeSelect value={team} onChange={(e) => setTeam(e.target.value)} className="h-9">{teams.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}</NativeSelect></FieldRow>
          <FieldRow label="Short code" hint="like GYM-12">
            <Input value={code} onChange={(e) => setKey(e.target.value.toUpperCase())} required maxLength={6} pattern="[A-Za-z][A-Za-z0-9]{1,5}" placeholder="GYM" className="h-9 font-mono uppercase" />
          </FieldRow>
        </div>
        <FieldRow label="Description" hint="optional"><Textarea value={description} onChange={(e) => setDescription(e.target.value)} maxLength={10000} rows={3} placeholder="What's this project for?" /></FieldRow>
        <div className="flex flex-col gap-2">
          <span className="text-[13px] font-medium">Who can see it</span>
          <OptionCards name="visibility" value={visibility} onChange={setVisibility} options={[
            { value: "staff", title: "All staff", body: "The team can edit; other staff can see and comment.", icon: <GlobeIcon /> },
            { value: "private", title: "Only people I add", body: "Hidden from everyone else, even the team.", icon: <LockIcon /> },
          ]} />
        </div>
        <div className="flex flex-wrap items-center justify-end gap-2 border-t pt-4">
          <span className="mr-auto flex flex-col gap-1 text-[13px]">
            <Link to="/templates">Or start from a template</Link>
            <Link to="/import/jira">Or import a project from Jira</Link>
          </span>
          <Button variant="outline" onClick={() => history.back()}>Cancel</Button><Button type="submit" disabled={!name.trim() || !code}>Create project</Button>
        </div>
      </form>
    </div>
  );
}
