// Import from Jira: upload the CSV Jira exports, choose where it goes, check what Docket
// will make (statuses, people, sections), then import. Nothing is written until the last step.
import { ArrowRightIcon, CheckCircle2Icon, ChevronRightIcon, FileSpreadsheetIcon, FolderPlusIcon, FolderIcon, TriangleAlertIcon, UploadIcon } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { post } from "@/api";
import { refresh } from "@/data";
import { useNames } from "@/names";
import { navigate, usePlace } from "@/router";
import type { Status } from "@/types";
import { PageHeader, Spinner, StatusBadge, useMe } from "@/components/common";
import { fileSize } from "@/components/files";
import { toast } from "@/components/toast";
import { Badge, FieldRow, Input, NativeSelect, OptionCards, SettingsCard } from "@/components/ui/basics";
import { Button } from "@/components/ui/button";
import { Collapsible, CollapsibleContent, CollapsibleTrigger, Switch } from "@/components/ui/menus";
import { cn } from "@/lib/utils";

const MAX_BYTES = 10 * 1024 * 1024;

interface Preview {
  issues: number; epics: string[]; sprints: string[]; subtasks: number; comments: number; attachments: number;
  already_here: number; statuses: { jira: string; docket: Status; count: number }[];
  people: { name: string; count: number; match: string | null }[]; candidates: string[]; bad_dates: number;
  suggested: { key: string; name: string };
  sample: { key: string; title: string; status: Status; assignee: string; due: string | null }[];
}
interface Done { project: string; created: number; subtasks: number; skipped: number; sections: number }

export function JiraImport() {
  const me = useMe();
  const place = usePlace();
  const name = useNames();
  const fileRef = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<{ name: string; size: number; text: string } | null>(null);
  const editable = me.projects.filter((p) => !p.own && !p.archived && (p.level === "edit" || p.level === "lead"));
  const teams = me.teams.filter((t) => t.can_create).sort((a, b) => Number(b.member) - Number(a.member));
  const startProject = place.query.get("project");
  const [where, setWhere] = useState<"new" | "existing">(startProject && editable.some((p) => p.key === startProject) ? "existing" : teams.length ? "new" : "existing");
  const [project, setProject] = useState(startProject && editable.some((p) => p.key === startProject) ? startProject : editable[0]?.key || "");
  const [team, setTeam] = useState(teams[0]?.id || "");
  const [newName, setNewName] = useState("");
  const [newKey, setNewKey] = useState("");
  const [preview, setPreview] = useState<Preview | null>(null);
  const [problem, setProblem] = useState("");
  const [loading, setLoading] = useState(false);
  const [people, setPeople] = useState<Record<string, string>>({});
  const [sections, setSections] = useState<"epic" | "sprint" | "none">("epic");
  const [comments, setComments] = useState(true);
  const [importing, setImporting] = useState(false);
  const [done, setDone] = useState<Done | null>(null);
  const [dragging, setDragging] = useState(false);

  const target = useMemo(() => (where === "existing" ? { project } : { new: { team_id: team, key: newKey, name: newName } }), [where, project, team, newKey, newName]);
  const previewTarget = where === "existing" ? project : team;

  useEffect(() => {
    if (!file || !previewTarget) return;
    let stale = false;
    setLoading(true);
    setProblem("");
    post<Preview>("/import/jira/preview", { csv: file.text, ...(where === "existing" ? { project } : { new: { team_id: team } }) })
      .then((p) => {
        if (stale) return;
        setPreview(p);
        setPeople(Object.fromEntries(p.people.map((x) => [x.name, x.match || ""])));
        setSections(p.epics.length ? "epic" : p.sprints.length ? "sprint" : "none");
        if (!newName) setNewName(p.suggested.name);
        if (!newKey) setNewKey(p.suggested.key);
      })
      .catch((e: Error) => { if (!stale) { setPreview(null); setProblem(e.message); } })
      .finally(() => { if (!stale) setLoading(false); });
    return () => { stale = true; };
  }, [file, where, previewTarget]); // the name and code typed don't change the preview

  const choose = (f: File | undefined) => {
    if (!f) return;
    if (f.size > MAX_BYTES) { toast(`That file is ${fileSize(f.size)}. Docket takes exports up to 10 MB: export fewer issues at a time.`, "error"); return; }
    if (!/\.csv$/i.test(f.name) && f.type !== "text/csv") { toast("Choose the .csv file Jira exported.", "error"); return; }
    f.text().then((text) => { setFile({ name: f.name, size: f.size, text }); setDone(null); }, () => toast("Docket couldn't read that file.", "error"));
  };

  const run = async () => {
    if (!file || !preview) return;
    setImporting(true);
    try {
      const r = await post<Done>("/import/jira", { csv: file.text, ...target, sections, comments,
        people: Object.fromEntries(Object.entries(people).map(([k, v]) => [k, v || null])) });
      setDone(r);
      refresh();
    } catch (e) {
      toast((e as Error).message, "error");
    } finally {
      setImporting(false);
    }
  };

  const toMake = preview ? preview.issues - preview.already_here - (sections === "epic" ? preview.epics.length : 0) : 0;
  const canImport = !!preview && toMake > 0 && !importing && (where === "existing" ? !!project : !!team && !!newName.trim() && !!newKey.trim());

  if (done) {
    return (
      <div className="flex min-h-full flex-col">
        <PageHeader title="Import from Jira" />
        <div className="mx-auto flex w-full max-w-lg flex-col items-center gap-4 px-4 py-16 text-center">
          <span className="flex size-12 items-center justify-center rounded-full bg-success-soft"><CheckCircle2Icon className="size-6 text-success" /></span>
          <h2 className="text-lg font-semibold">Imported {done.created} {done.created === 1 ? "task" : "tasks"} into {done.project}</h2>
          <p className="text-[13px] text-muted-foreground">
            {[done.subtasks && `${done.subtasks} as subtasks`, done.sections && `${done.sections} ${done.sections === 1 ? "section" : "sections"}`,
              done.skipped && `${done.skipped} already here, skipped`].filter(Boolean).join(" · ") || "Everything came across"}. Nobody was notified.
          </p>
          <div className="flex gap-2">
            <Button variant="outline" onClick={() => { setDone(null); setFile(null); setPreview(null); }}>Import another</Button>
            <Button onClick={() => navigate("/p/" + done.project)}>Open {done.project}<ArrowRightIcon /></Button>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="flex min-h-full flex-col">
      <PageHeader title="Import from Jira" subtitle="Bring Jira issues into Docket as tasks. Nothing changes until you choose Import." />
      <div className="flex w-full max-w-3xl flex-col gap-5 px-4 py-6 md:px-6">
        <SettingsCard title="1. Your Jira export">
          <Collapsible>
            <CollapsibleTrigger className="group flex items-center gap-1 text-[13px] font-medium text-primary">
              <ChevronRightIcon className="size-4 transition-transform group-data-[state=open]:rotate-90" />How to export from Jira
            </CollapsibleTrigger>
            <CollapsibleContent>
              <ol className="mt-2 ml-5 list-decimal space-y-1 text-[13px] text-muted-foreground">
                <li>In Jira, open <b className="font-medium text-foreground">Filters → View all issues</b> (or your project's issue list).</li>
                <li>Filter to the issues you want, for example <span className="font-mono text-xs">project = HELP</span>. Up to 1,000 at a time.</li>
                <li>Choose <b className="font-medium text-foreground">Export → Export Excel CSV (all fields)</b>, and upload that file here.</li>
              </ol>
              <p className="mt-2 text-xs text-muted-foreground">Docket reads the file only. It never connects to Jira, so it needs no Jira password or token.</p>
            </CollapsibleContent>
          </Collapsible>
          <input ref={fileRef} type="file" accept=".csv,text/csv" className="sr-only" aria-label="Choose a Jira CSV export" onChange={(e) => { choose(e.target.files?.[0]); e.target.value = ""; }} />
          {file ? (
            <div className="flex items-center gap-3 rounded-lg border p-3">
              <span className="flex size-9 items-center justify-center rounded-md bg-muted [&_svg]:size-5"><FileSpreadsheetIcon className="text-[oklch(0.55_0.14_150)]" /></span>
              <div className="min-w-0 flex-1"><p className="truncate text-[13px] font-medium">{file.name}</p><p className="text-xs text-muted-foreground">{fileSize(file.size)}</p></div>
              <Button variant="outline" size="sm" onClick={() => fileRef.current?.click()}>Choose another</Button>
            </div>
          ) : (
            <button type="button" onClick={() => fileRef.current?.click()}
              onDragOver={(e) => { e.preventDefault(); setDragging(true); }} onDragLeave={() => setDragging(false)}
              onDrop={(e) => { e.preventDefault(); setDragging(false); choose(e.dataTransfer.files[0]); }}
              className={cn("flex flex-col items-center gap-2 rounded-lg border border-dashed px-4 py-8 text-[13px] text-muted-foreground transition-colors hover:bg-muted/50",
                dragging && "border-primary bg-accent/40")}>
              <UploadIcon className="size-5" />
              <span><span className="font-medium text-foreground">Choose a CSV file</span> or drop it here</span>
              <span className="text-xs">Up to 10 MB</span>
            </button>
          )}
        </SettingsCard>

        <SettingsCard title="2. Where it goes">
          <OptionCards name="where" value={where} onChange={setWhere} options={[
            { value: "new", title: "A new project", body: "Make a project for these issues.", icon: <FolderPlusIcon />, disabled: !teams.length },
            { value: "existing", title: "A project you have", body: "Add them to one you can edit.", icon: <FolderIcon />, disabled: !editable.length },
          ]} />
          {where === "new" ? (
            <div className="grid gap-3 sm:grid-cols-[1fr_1fr_8rem]">
              <FieldRow label="Team"><NativeSelect value={team} onChange={(e) => setTeam(e.target.value)}>{teams.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}</NativeSelect></FieldRow>
              <FieldRow label="Project name"><Input value={newName} onChange={(e) => setNewName(e.target.value)} maxLength={80} /></FieldRow>
              <FieldRow label="Short code"><Input value={newKey} onChange={(e) => setNewKey(e.target.value.toUpperCase().replace(/[^A-Z0-9]/g, "").slice(0, 6))} className="font-mono uppercase" /></FieldRow>
            </div>
          ) : (
            <FieldRow label="Project">
              <NativeSelect value={project} onChange={(e) => setProject(e.target.value)}>{editable.map((p) => <option key={p.key} value={p.key}>{p.name} ({p.key})</option>)}</NativeSelect>
            </FieldRow>
          )}
        </SettingsCard>

        {problem && (
          <div role="alert" className="flex gap-3 rounded-xl border border-destructive/40 bg-danger-soft p-4 text-[13px]">
            <TriangleAlertIcon className="mt-0.5 size-4 shrink-0 text-destructive" /><p>{problem}</p>
          </div>
        )}
        {file && loading && !preview && <div className="flex items-center gap-2 text-[13px] text-muted-foreground"><Spinner />Reading the export…</div>}

        {preview && (
          <SettingsCard title="3. Check what Docket will make" description="Change anything that doesn't look right, then import.">
            <dl className="grid grid-cols-2 gap-2 sm:grid-cols-4">
              {([["Issues", preview.issues], ["Subtasks", preview.subtasks], ["Comments", preview.comments], ["Attachments", preview.attachments]] as const).map(([k, v]) => (
                <div key={k} className="rounded-lg border px-3 py-2"><dt className="text-xs text-muted-foreground">{k}</dt><dd className="text-lg font-semibold tabular-nums">{v}</dd></div>
              ))}
            </dl>
            {(preview.already_here > 0 || preview.bad_dates > 0) && (
              <ul className="flex flex-col gap-1 text-[13px]">
                {preview.already_here > 0 && <li className="flex items-center gap-2"><Badge variant="secondary">Skipped</Badge>{preview.already_here} of these were imported here before, and won't be added again.</li>}
                {preview.bad_dates > 0 && <li className="flex items-center gap-2"><Badge variant="warning">Dates</Badge>{preview.bad_dates} {preview.bad_dates === 1 ? "date" : "dates"} weren't in a format Docket knows, and will be left empty.</li>}
              </ul>
            )}

            <div>
              <h3 className="mb-2 text-[13px] font-semibold">Statuses</h3>
              <ul className="divide-y rounded-lg border">
                {preview.statuses.map((s) => (
                  <li key={s.jira} className="flex items-center gap-3 px-3 py-2 text-[13px]">
                    <span className="min-w-0 flex-1 truncate">{s.jira}</span>
                    <span className="text-xs text-muted-foreground tabular-nums">{s.count}</span>
                    <ArrowRightIcon className="size-3.5 text-muted-foreground" />
                    <span className="w-28"><StatusBadge status={s.docket} /></span>
                  </li>
                ))}
              </ul>
            </div>

            {preview.people.length > 0 && (
              <div>
                <h3 className="text-[13px] font-semibold">People</h3>
                <p className="mb-2 text-xs text-muted-foreground">Who each Jira assignee is in Docket. Docket matched names where it could.</p>
                <ul className="divide-y rounded-lg border">
                  {preview.people.map((x) => (
                    <li key={x.name} className="grid items-center gap-2 px-3 py-2 text-[13px] sm:grid-cols-[1fr_16rem]">
                      <span className="min-w-0 truncate">{x.name} <span className="text-xs text-muted-foreground">· {x.count} {x.count === 1 ? "issue" : "issues"}</span></span>
                      <NativeSelect aria-label={`Docket person for ${x.name}`} value={people[x.name] || ""} onChange={(e) => setPeople({ ...people, [x.name]: e.target.value })}>
                        <option value="">Leave unassigned</option>
                        {preview.candidates.map((a) => <option key={a} value={a}>{name(a).name}</option>)}
                      </NativeSelect>
                    </li>
                  ))}
                </ul>
              </div>
            )}

            <div>
              <h3 className="mb-2 text-[13px] font-semibold">Sections</h3>
              <OptionCards name="sections" value={sections} onChange={setSections} options={[
                { value: "epic", title: "By epic", body: preview.epics.length ? `${preview.epics.length} epics become sections` : "No epics in this export", disabled: !preview.epics.length },
                { value: "sprint", title: "By sprint", body: preview.sprints.length ? `${preview.sprints.length} sprints become sections` : "No sprints in this export", disabled: !preview.sprints.length },
                { value: "none", title: "No sections", body: "All tasks in one list" },
              ]} />
            </div>

            <label className="flex items-center justify-between gap-4 rounded-lg border px-3 py-2.5 text-[13px]">
              <span>Bring comments across <span className="block text-xs text-muted-foreground">Each is added by you, marked "From Jira" with its date.</span></span>
              <Switch checked={comments} onCheckedChange={setComments} disabled={!preview.comments} />
            </label>

            {preview.sample.length > 0 && (
              <div>
                <h3 className="mb-2 text-[13px] font-semibold">A few of them</h3>
                <ul className="divide-y rounded-lg border">
                  {preview.sample.map((s) => (
                    <li key={s.key || s.title} className="flex items-center gap-3 px-3 py-2 text-[13px]">
                      <span className="w-16 shrink-0 font-mono text-[11px] text-muted-foreground">{s.key}</span>
                      <span className="min-w-0 flex-1 truncate">{s.title}</span>
                      <span className="max-sm:hidden"><StatusBadge status={s.status} /></span>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </SettingsCard>
        )}

        {preview && (
          <div className="flex flex-wrap items-center justify-end gap-3">
            <p className="text-xs text-muted-foreground">Nobody is notified about imported tasks.</p>
            <Button onClick={() => void run()} disabled={!canImport}>
              {importing ? <><Spinner />Importing…</> : toMake > 0 ? `Import ${toMake} ${toMake === 1 ? "task" : "tasks"}` : "Nothing new to import"}
            </Button>
          </div>
        )}
      </div>
    </div>
  );
}
