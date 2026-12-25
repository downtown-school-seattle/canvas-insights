// Project templates: the school's recurring work (drills, the summer rollover, a new
// colleague's first weeks), ready to start as a project. The list, then the start screen:
// choose where it goes and the year (or start date), who holds each role, which tasks to
// leave out, then start. Nothing is written until the last step.
import { ArrowRightIcon, CalendarClockIcon, CheckCircle2Icon, ChevronRightIcon, FolderIcon, FolderPlusIcon, LayoutTemplateIcon, RepeatIcon, Trash2Icon, TriangleAlertIcon } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { del, post } from "@/api";
import { refresh, useData } from "@/data";
import { short } from "@/dates";
import { useNames } from "@/names";
import { Link, navigate, usePlace } from "@/router";
import { Empty, PageHeader, Problem, Spinner, useMe } from "@/components/common";
import { attempt, confirm, toast } from "@/components/toast";
import { Badge, FieldRow, Input, NativeSelect, OptionCards, SettingsCard } from "@/components/ui/basics";
import { Button } from "@/components/ui/button";
import { Checkbox, Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/menus";

export interface TemplateSummary {
  id: string; name: string; summary: string; category: string; dates: "school_year" | "from_start";
  built_in: boolean; tasks: number; roles: string[]; sections: string[]; can_delete: boolean;
}
interface Role { id: string; name: string; hint: string; match: string | null }
interface PreviewTask {
  id: string; title: string; section: string | null; role: string | null; due: string | null;
  subtasks: number; checklist: number; repeat: string; already_here: boolean;
}
interface Preview {
  template: { id: string; name: string; summary: string; description: string; category: string; key: string;
    dates: "school_year" | "from_start"; start_label: string; sections: string[]; built_in: boolean };
  years: { year: number; label: string }[]; suggested_year: number | null;
  roles: Role[]; candidates: string[]; tasks: PreviewTask[]; milestones: { name: string; date: string | null }[];
  counts: { tasks: number; subtasks: number; checklist: number; already_here: number };
}
interface Done { project: string; created: number; subtasks: number; skipped: number; notified: number }

const REPEAT_WORD: Record<string, string> = { weekdays: "Weekdays", weekly: "Weekly", biweekly: "Every 2 weeks", monthly: "Monthly", yearly: "Yearly" };

/** A short code for a new project: the template's own, with the year's last two digits. */
function suggestKey(t: Preview["template"], label: string) {
  const base = (t.key || t.name.toUpperCase().replace(/[^A-Z0-9 ]/g, " ").split(/\s+/).filter(Boolean).map((w) => w[0]).join(""))
    .replace(/[^A-Z0-9]/g, "").replace(/^[0-9]+/, "");
  const yy = label.match(/(\d{2})-\d{2}$/)?.[1] ?? "";
  return (base.slice(0, 6 - yy.length) + yy).slice(0, 6) || "NEW";
}

// --- The list ----------------------------------------------------------------------------------

export function Templates() {
  const me = useMe();
  const into = usePlace().query.get("project");  // "Add tasks from a template" in a project's menu
  const open = (id: string) => `/templates/${encodeURIComponent(id)}${into ? `?project=${encodeURIComponent(into)}` : ""}`;
  const { data, error, reload } = useData<{ templates: TemplateSummary[] }>("/templates");
  if (me.guest) return <Empty title="Templates are for staff">Ask someone on staff to start a project from a template and add you to it.</Empty>;
  if (error) return <Problem error={error} retry={reload} />;
  if (!data) return <div className="flex justify-center p-10"><Spinner /></div>;
  const ours = data.templates.filter((t) => !t.built_in);
  const builtIn = data.templates.filter((t) => t.built_in);
  const categories = [...new Set(builtIn.map((t) => t.category || "Other"))];

  const remove = async (t: TemplateSummary) => {
    if (await confirm(`Delete the template “${t.name}”?`, "Projects already started from it stay as they are.", "Delete template")) {
      void attempt(async () => { await del(`/templates/${encodeURIComponent(t.id)}`); refresh("/templates"); }, "Template deleted.");
    }
  };

  return (
    <div className="flex min-h-full flex-col">
      <PageHeader title="Templates" icon={<LayoutTemplateIcon className="size-5 text-muted-foreground" />}
        subtitle="Work the school does every year, ready to start as a project with its tasks, dates and checklists." />
      <div className="flex w-full max-w-4xl flex-col gap-8 px-4 py-6 md:px-6">
        <section>
          <h2 className="text-sm font-semibold">Your school's templates</h2>
          {ours.length ? (
            <div className="mt-3 grid gap-3 sm:grid-cols-2">{ours.map((t) => <TemplateCard key={t.id} t={t} to={open(t.id)} onDelete={t.can_delete ? () => void remove(t) : undefined} />)}</div>
          ) : (
            <p className="mt-1 text-[13px] text-muted-foreground">
              None yet. Start from one of Docket's below, change it to fit how the school does things, then choose <b className="font-medium text-foreground">Save as template</b> in the project's menu. Next year, start from your version.
            </p>
          )}
        </section>
        {categories.map((c) => (
          <section key={c}>
            <h2 className="text-sm font-semibold">{c}</h2>
            <div className="mt-3 grid gap-3 sm:grid-cols-2">{builtIn.filter((t) => (t.category || "Other") === c).map((t) => <TemplateCard key={t.id} t={t} to={open(t.id)} />)}</div>
          </section>
        ))}
      </div>
    </div>
  );
}

function TemplateCard({ t, to, onDelete }: { t: TemplateSummary; to: string; onDelete?: () => void }) {
  return (
    <article className="flex flex-col gap-2 rounded-xl border bg-card p-4 shadow-xs">
      <div className="flex items-start gap-2">
        <h3 className="min-w-0 flex-1 text-[14px] font-semibold leading-snug">
          <Link to={to} className="text-foreground hover:underline">{t.name}</Link>
        </h3>
        {onDelete && <Button variant="ghost" size="icon-sm" aria-label={`Delete ${t.name}`} className="-mt-1 -mr-1 text-muted-foreground" onClick={onDelete}><Trash2Icon /></Button>}
      </div>
      {t.summary && <p className="text-[13px] text-muted-foreground">{t.summary}</p>}
      <p className="mt-auto flex flex-wrap items-center gap-x-3 gap-y-1 pt-1 text-xs text-muted-foreground">
        <span>{t.tasks} {t.tasks === 1 ? "task" : "tasks"}</span>
        <span className="inline-flex items-center gap-1"><CalendarClockIcon className="size-3.5" />{t.dates === "school_year" ? "Dated for a school year" : "Dated from a start date"}</span>
        {t.roles.length > 0 && <span>{t.roles.length} {t.roles.length === 1 ? "role" : "roles"}</span>}
      </p>
      <div className="pt-1"><Button size="sm" variant="outline" onClick={() => navigate(to)}>Use template<ArrowRightIcon /></Button></div>
    </article>
  );
}

// --- Starting one --------------------------------------------------------------------------------

export function StartTemplate({ id }: { id: string }) {
  const me = useMe();
  const place = usePlace();
  const name = useNames();
  const editable = me.projects.filter((p) => !p.own && !p.archived && (p.level === "edit" || p.level === "lead"));
  const teams = me.teams.filter((t) => t.can_create).sort((a, b) => Number(b.member) - Number(a.member));
  const startProject = place.query.get("project");
  const startsInProject = !!startProject && editable.some((p) => p.key === startProject);
  const [where, setWhere] = useState<"new" | "existing">(startsInProject ? "existing" : teams.length ? "new" : "existing");
  const [project, setProject] = useState(startsInProject ? startProject! : editable[0]?.key || "");
  const [team, setTeam] = useState(teams[0]?.id || "");
  const [year, setYear] = useState<number | null>(null);
  const [start, setStart] = useState("");
  const [newName, setNewName] = useState<string | null>(null);
  const [newKey, setNewKey] = useState<string | null>(null);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [problem, setProblem] = useState("");
  const [loading, setLoading] = useState(false);
  const [people, setPeople] = useState<Record<string, string>>({});
  const [skip, setSkip] = useState<Set<string>>(new Set());
  const [starting, setStarting] = useState(false);
  const [done, setDone] = useState<Done | null>(null);

  const targetId = where === "existing" ? project : team;
  useEffect(() => {
    if (!targetId) return;
    let stale = false;
    setLoading(true);
    setProblem("");
    post<Preview>("/templates/preview", {
      template: id, ...(year ? { year } : {}), ...(start ? { start } : {}),
      ...(where === "existing" ? { project } : { new: { team_id: team } }),
    })
      .then((p) => {
        if (stale) return;
        setPreview(p);
        // Keep people already chosen; suggest the rest.
        setPeople((old) => Object.fromEntries(p.roles.map((r) => [r.id, old[r.id] ?? r.match ?? ""])));
        if (p.template.dates === "school_year" && year === null) setYear(p.suggested_year ?? p.years[0]?.year ?? null);
      })
      .catch((e: Error) => { if (!stale) { setPreview(null); setProblem(e.message); } })
      .finally(() => { if (!stale) setLoading(false); });
    return () => { stale = true; };
  }, [id, where, targetId, year, start]); // people chosen and names typed don't change the preview

  const t = preview?.template;
  const yearLabel = preview?.years.find((y) => y.year === year)?.label ?? "";
  const projectName = newName ?? (t ? (t.dates === "school_year" && yearLabel ? `${t.name} ${yearLabel}` : t.name) : "");
  const projectKey = newKey ?? (t ? suggestKey(t, yearLabel) : "");
  const roleName = useMemo(() => Object.fromEntries((preview?.roles || []).map((r) => [r.id, r.name])), [preview]);
  const bySection = useMemo(() => {
    const out = new Map<string, PreviewTask[]>();
    for (const x of preview?.tasks || []) {
      const k = x.section || "Tasks";
      out.set(k, [...(out.get(k) || []), x]);
    }
    return [...out.entries()];
  }, [preview]);

  const dated = t ? (t.dates === "school_year" ? !!year : !!start) : false;
  const toMake = preview ? preview.tasks.filter((x) => !x.already_here && !skip.has(x.id)).length : 0;
  const canStart = !!preview && dated && toMake > 0 && !starting && !loading
    && (where === "existing" ? !!project : !!team && !!projectName.trim() && /^[A-Z][A-Z0-9]{1,5}$/.test(projectKey));

  const run = async () => {
    if (!preview) return;
    setStarting(true);
    try {
      const r = await post<Done>("/templates/start", {
        template: id, ...(year && t?.dates === "school_year" ? { year } : {}), ...(start && t?.dates === "from_start" ? { start } : {}),
        ...(where === "existing" ? { project } : { new: { team_id: team, key: projectKey, name: projectName.trim() } }),
        people: Object.fromEntries(Object.entries(people).map(([k, v]) => [k, v || null])),
        skip: [...skip],
      });
      setDone(r);
      refresh();
    } catch (e) {
      toast((e as Error).message, "error");
    } finally {
      setStarting(false);
    }
  };

  if (me.guest) return <Empty title="Templates are for staff">Ask someone on staff to start a project from a template and add you to it.</Empty>;
  if (!teams.length && !editable.length) return <Empty title="You can't start a project yet">Projects belong to a team. Ask a team lead or an admin to add you to one.</Empty>;

  if (done) {
    const extras = [done.subtasks > 0 && `${done.subtasks} subtasks`, done.skipped > 0 && `${done.skipped} already there, skipped`].filter(Boolean).join(" · ");
    return (
      <div className="flex min-h-full flex-col">
        <PageHeader title={t?.name || "Template"} />
        <div className="mx-auto flex w-full max-w-lg flex-col items-center gap-4 px-4 py-16 text-center">
          <span className="flex size-12 items-center justify-center rounded-full bg-success-soft"><CheckCircle2Icon className="size-6 text-success" /></span>
          <h2 className="text-lg font-semibold">Added {done.created} {done.created === 1 ? "task" : "tasks"} to {done.project}</h2>
          <p className="text-[13px] text-muted-foreground">
            {extras && <>{extras}. </>}
            {done.notified ? `${done.notified} ${done.notified === 1 ? "person was" : "people were"} told about their tasks, once each.` : "Nobody else was notified."}
          </p>
          <Button onClick={() => navigate("/p/" + done.project)}>Open {done.project}<ArrowRightIcon /></Button>
        </div>
      </div>
    );
  }

  return (
    <div className="flex min-h-full flex-col">
      <PageHeader title={t?.name || "Template"} subtitle={t?.summary || "Nothing is made until you choose Start."}
        actions={<Button variant="ghost" size="sm" onClick={() => navigate("/templates")}>All templates</Button>} />
      <div className="flex w-full max-w-3xl flex-col gap-5 px-4 py-6 md:px-6">
        {t?.description && (
          <Collapsible>
            <CollapsibleTrigger className="group flex items-center gap-1 text-[13px] font-medium text-primary">
              <ChevronRightIcon className="size-4 transition-transform group-data-[state=open]:rotate-90" />About this template
            </CollapsibleTrigger>
            <CollapsibleContent>
              <p className="mt-2 whitespace-pre-line text-[13px] text-muted-foreground">{t.description}</p>
            </CollapsibleContent>
          </Collapsible>
        )}

        <SettingsCard title="1. Where it goes">
          <OptionCards name="where" value={where} onChange={setWhere} options={[
            { value: "new", title: "A new project", body: "The usual choice: one project for this work.", icon: <FolderPlusIcon />, disabled: !teams.length },
            { value: "existing", title: "A project you have", body: "Add the tasks to one you can edit.", icon: <FolderIcon />, disabled: !editable.length },
          ]} />
          {where === "new" ? (
            <div className="grid gap-3 sm:grid-cols-[1fr_1fr_8rem]">
              <FieldRow label="Team"><NativeSelect value={team} onChange={(e) => setTeam(e.target.value)}>{teams.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}</NativeSelect></FieldRow>
              <FieldRow label="Project name"><Input value={projectName} onChange={(e) => setNewName(e.target.value)} maxLength={80} /></FieldRow>
              <FieldRow label="Short code"><Input value={projectKey} onChange={(e) => setNewKey(e.target.value.toUpperCase().replace(/[^A-Z0-9]/g, "").slice(0, 6))} className="font-mono uppercase" /></FieldRow>
            </div>
          ) : (
            <FieldRow label="Project">
              <NativeSelect value={project} onChange={(e) => setProject(e.target.value)}>{editable.map((p) => <option key={p.key} value={p.key}>{p.name} ({p.key})</option>)}</NativeSelect>
            </FieldRow>
          )}
        </SettingsCard>

        {t && (
          <SettingsCard title="2. When" description={t.dates === "school_year"
            ? "Dates are placed in the school year you choose. A date that falls on a weekend moves to the Friday before."
            : `Dates count from the ${t.start_label.toLowerCase()}. A date that falls on a weekend moves to the Friday before.`}>
            {t.dates === "school_year" ? (
              <FieldRow label="School year" className="max-w-56">
                <NativeSelect value={year ?? ""} onChange={(e) => setYear(Number(e.target.value))}>
                  {preview!.years.map((y) => <option key={y.year} value={y.year}>{y.label}</option>)}
                </NativeSelect>
              </FieldRow>
            ) : (
              <FieldRow label={t.start_label} className="max-w-56">
                <Input type="date" value={start} onChange={(e) => setStart(e.target.value)} required />
              </FieldRow>
            )}
          </SettingsCard>
        )}

        {problem && (
          <div role="alert" className="flex gap-3 rounded-xl border border-destructive/40 bg-danger-soft p-4 text-[13px]">
            <TriangleAlertIcon className="mt-0.5 size-4 shrink-0 text-destructive" /><p>{problem}</p>
          </div>
        )}
        {loading && !preview && <div className="flex items-center gap-2 text-[13px] text-muted-foreground"><Spinner />Reading the template…</div>}

        {preview && preview.roles.length > 0 && (
          <SettingsCard title="3. Who does what" description="Each role's tasks go to the person you choose. Leave a role open to assign its tasks later.">
            <ul className="divide-y rounded-lg border">
              {preview.roles.map((r) => (
                <li key={r.id} className="grid items-center gap-2 px-3 py-2 text-[13px] sm:grid-cols-[1fr_16rem]">
                  <span className="min-w-0">
                    <span className="font-medium">{r.name}</span>
                    {r.hint && !r.hint.includes("@") && <span className="block text-xs text-muted-foreground">{r.hint}</span>}
                    <span className="block text-xs text-muted-foreground">{preview.tasks.filter((x) => x.role === r.id).length} tasks</span>
                  </span>
                  <NativeSelect aria-label={`Person for ${r.name}`} value={people[r.id] || ""} onChange={(e) => setPeople({ ...people, [r.id]: e.target.value })}>
                    <option value="">Assign later</option>
                    {preview.candidates.map((a) => <option key={a} value={a}>{name(a).name}</option>)}
                  </NativeSelect>
                </li>
              ))}
            </ul>
          </SettingsCard>
        )}

        {preview && (
          <SettingsCard title={preview.roles.length ? "4. The tasks" : "3. The tasks"}
            description="Untick anything the school doesn't do. You can change everything once it's started.">
            {preview.counts.already_here > 0 && (
              <p className="flex items-center gap-2 text-[13px]"><Badge variant="secondary">Skipped</Badge>{preview.counts.already_here} of these were started in this project before, and won't be added again.</p>
            )}
            {bySection.map(([section, rows]) => (
              <div key={section}>
                <h3 className="mb-2 text-[13px] font-semibold">{section}</h3>
                <ul className="divide-y rounded-lg border">
                  {rows.map((x) => (
                    <li key={x.id} className="flex items-center gap-3 px-3 py-2 text-[13px]">
                      <Checkbox aria-label={`Include ${x.title}`} checked={!x.already_here && !skip.has(x.id)} disabled={x.already_here}
                        onCheckedChange={(on) => setSkip((old) => { const next = new Set(old); if (on) next.delete(x.id); else next.add(x.id); return next; })} />
                      <span className="min-w-0 flex-1">
                        <span className={x.already_here || skip.has(x.id) ? "text-muted-foreground line-through" : ""}>{x.title}</span>
                        <span className="block text-xs text-muted-foreground">
                          {[x.role && roleName[x.role], x.checklist > 0 && `${x.checklist}-step checklist`, x.subtasks > 0 && `${x.subtasks} subtasks`].filter(Boolean).join(" · ")}
                        </span>
                      </span>
                      {x.repeat && <span className="inline-flex items-center gap-1 text-xs text-muted-foreground max-sm:hidden"><RepeatIcon className="size-3.5" />{REPEAT_WORD[x.repeat] || x.repeat}</span>}
                      <span className="w-24 shrink-0 text-right text-xs tabular-nums text-muted-foreground">{x.due ? short(x.due, me.today) : dated ? "No date" : ""}</span>
                    </li>
                  ))}
                </ul>
              </div>
            ))}
            {preview.milestones.length > 0 && (
              <div>
                <h3 className="mb-2 text-[13px] font-semibold">Milestones</h3>
                <ul className="flex flex-col gap-1 text-[13px]">
                  {preview.milestones.map((m) => (
                    <li key={m.name} className="flex gap-3"><span className="flex-1">{m.name}</span><span className="text-xs tabular-nums text-muted-foreground">{m.date ? short(m.date, me.today) : ""}</span></li>
                  ))}
                </ul>
              </div>
            )}
          </SettingsCard>
        )}

        {preview && (
          <div className="flex flex-wrap items-center justify-end gap-3">
            <p className="text-xs text-muted-foreground">{dated ? "Each person given tasks hears once, not once a task." : t?.dates === "school_year" ? "Choose the school year first." : `Choose the ${t?.start_label.toLowerCase()} first.`}</p>
            <Button onClick={() => void run()} disabled={!canStart}>
              {starting ? <><Spinner />Starting…</> : toMake > 0 ? `Start with ${toMake} ${toMake === 1 ? "task" : "tasks"}` : "Nothing new to add"}
            </Button>
          </div>
        )}
      </div>
    </div>
  );
}
