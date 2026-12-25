// A project: header, views (List, Board, Calendar, Timeline, Dashboard) and the toolbar.
import {
  ArchiveIcon, ArrowUpDownIcon, CalendarDaysIcon, ChevronDownIcon, FilterIcon, GanttChartIcon, KanbanSquareIcon,
  LayersIcon, LayoutDashboardIcon, ListIcon, LockIcon, MoreHorizontalIcon, PencilIcon, PlusIcon, SettingsIcon, Trash2Icon,
  UsersIcon, XIcon,
 DownloadIcon, LayoutTemplateIcon, NotebookPenIcon,} from "lucide-react";
import { lazy, Suspense, useEffect, useState } from "react";
import { addTask, canEdit } from "@/actions";
import { del, patch, post } from "@/api";
import { refresh, setData, useData } from "@/data";
import { anyFilter, applyFilters, readFilters, type Filters } from "@/filters";
import { cn } from "@/lib/utils";
import { person } from "@/names";
import { Link, navigate, setQuery, usePlace } from "@/router";
import type { Project, ProjectData, Status } from "@/types";
import { AvatarStack, Empty, Name, Problem, ProjectIcon, Spinner, StatusDot, useMe } from "@/components/common";
import { attempt, confirm, toast } from "@/components/toast";
import { FieldRow, Input, OptionCards } from "@/components/ui/basics";
import { Button } from "@/components/ui/button";
import { Dialog, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuRadioGroup, DropdownMenuRadioItem,
  DropdownMenuSeparator, DropdownMenuSub, DropdownMenuSubContent, DropdownMenuSubTrigger, DropdownMenuTrigger,
} from "@/components/ui/menus";
import { GROUP_LABEL, groupTasks, type Group, type GroupBy } from "@/features/grouping";
import { BulkBar } from "@/features/selection";
import { MoreButton, TaskTable } from "@/features/TaskTable";
import { Board } from "@/features/Board";

// The calendar, timeline and dashboard load when someone first opens them.
const CalendarView = lazy(() => import("@/features/CalendarView").then((m) => ({ default: m.CalendarView })));
const TimelineView = lazy(() => import("@/features/Timeline").then((m) => ({ default: m.TimelineView })));
const Dashboard = lazy(() => import("@/features/Dashboard").then((m) => ({ default: m.Dashboard })));

const VIEWS = [
  ["list", "List", ListIcon], ["board", "Board", KanbanSquareIcon], ["calendar", "Calendar", CalendarDaysIcon],
  ["timeline", "Timeline", GanttChartIcon], ["dashboard", "Dashboard", LayoutDashboardIcon],
] as const;

export function ProjectPage({ projectKey }: { projectKey: string }) {
  const me = useMe();
  const place = usePlace();
  const view = place.query.get("view") || "list";
  const showOld = place.query.get("done") === "1";
  const path = `/projects/${projectKey}${showOld ? "?done=1" : ""}`;
  const { data, error, reload } = useData<ProjectData>(path);
  const f = readFilters(place.query);
  const [addingSection, setAddingSection] = useState(false);
  const [savingTemplate, setSavingTemplate] = useState(false);
  const [renaming, setRenaming] = useState<Group | null>(null);

  useEffect(() => { if (data) document.title = `${data.project.name} · ${me.title}`; }, [data, me.title]);
  if (error) return <Problem error={error} retry={reload} />;
  if (!data) return <Spinner />;
  const p = data.project;
  const editable = canEdit(p);
  const defaultGroup: GroupBy = p.sections.length ? "section" : "status";
  const groupBy = (place.query.get("group") as GroupBy) || (view === "board" ? defaultGroup : defaultGroup);
  const top = data.tasks.filter((t) => !t.parent_id);
  const shown = applyFilters(anyFilter(f) ? data.tasks : top, f, me.me, me.today);
  const groups = groupTasks(shown, groupBy, p, me.today, (e) => person(e).name);
  const manual = f.sort === "manual";

  const add = (g: Group | null, title: string) => addTask({
    title, project: p.key, assignees: f.who === "me" ? [me.me] : [], ...(g?.change as object || {}),
  }, { paths: [path], me: me.me, project: { key: p.key, name: p.name, own: false, level: p.level, archived: p.archived } });

  const sectionTools = (g: Group) => (editable && g.sectionId ? (
    <DropdownMenu>
      <DropdownMenuTrigger asChild><MoreButton aria-label={`Section actions for ${g.title}`} /></DropdownMenuTrigger>
      <DropdownMenuContent align="start">
        <DropdownMenuItem onSelect={() => setRenaming(g)}><PencilIcon />Rename section</DropdownMenuItem>
        <DropdownMenuItem variant="destructive" onSelect={async () => {
          if (await confirm(`Delete “${g.title}”?`, g.tasks.length ? `Its ${g.tasks.length} task${g.tasks.length === 1 ? "" : "s"} will stay, under No section.` : "The section is empty.", "Delete section")) {
            void attempt(async () => { await del(`/projects/${p.key}/sections/${g.sectionId}`); refresh(); });
          }
        }}><Trash2Icon />Delete section</DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  ) : null);

  return (
    <div className="flex min-h-full flex-col">
      <header className="border-b px-4 pt-4 md:px-6">
        <div className="flex items-start gap-3">
          <ProjectIcon code={p.key} size="md" className="mt-0.5" />
          <div className="min-w-0 flex-1">
            <div className="flex items-center gap-2 text-xs text-muted-foreground">
              {p.team ? <Link to={"/teams/" + p.team.id} className="text-muted-foreground hover:text-foreground">{p.team.name}</Link> : <span>Shared with you</span>}
              <span>·</span><span className="font-mono">{p.key}</span>
              {p.visibility === "private" && <span className="inline-flex items-center gap-1"><LockIcon className="size-3" />Private</span>}
            </div>
            <h1 className="truncate text-xl font-semibold tracking-tight">{p.name}</h1>
          </div>
          <div className="flex shrink-0 items-center gap-2">
            <span className="max-sm:hidden"><AvatarStack emails={data.people} max={4} size="md" /></span>
            {p.level === "lead" && <Button variant="outline" size="sm" onClick={() => navigate(`/p/${p.key}/access`)}><UsersIcon />Share</Button>}
            {p.level === "lead" && (
              <DropdownMenu>
                <DropdownMenuTrigger asChild><Button variant="ghost" size="icon-sm" aria-label="Project actions"><MoreHorizontalIcon /></Button></DropdownMenuTrigger>
                <DropdownMenuContent align="end">
                  <DropdownMenuItem onSelect={() => navigate(`/p/${p.key}/access`)}><SettingsIcon />Settings and people</DropdownMenuItem>
                  <DropdownMenuItem onSelect={() => navigate(`/import/jira?project=${p.key}`)}><DownloadIcon />Import from Jira</DropdownMenuItem>
                  <DropdownMenuItem onSelect={() => navigate(`/templates?project=${p.key}`)}><LayoutTemplateIcon />Add tasks from a template</DropdownMenuItem>
                  <DropdownMenuItem onSelect={() => navigate(`/notes?project=${p.key}`)}><NotebookPenIcon />Add tasks from meeting notes</DropdownMenuItem>
                  <DropdownMenuItem onSelect={() => setSavingTemplate(true)}><LayoutTemplateIcon />Save as template</DropdownMenuItem>
                  <DropdownMenuItem onSelect={() => void attempt(async () => { await post(`/projects/${p.key}/archive`, { archived: !p.archived }); refresh(); }, p.archived ? "Project restored." : "Project archived.")}>
                    <ArchiveIcon />{p.archived ? "Restore project" : "Archive project"}
                  </DropdownMenuItem>
                </DropdownMenuContent>
              </DropdownMenu>
            )}
          </div>
        </div>
        <nav aria-label="Views" className="-mb-px mt-3 flex gap-1 overflow-x-auto">
          {VIEWS.map(([k, label, Icon]) => (
            <button key={k} type="button" aria-current={view === k ? "page" : undefined} onClick={() => setQuery({ view: k === "list" ? null : k, group: null })}
              className={cn("flex h-9 shrink-0 items-center gap-1.5 border-b-2 border-transparent px-2 text-[13px] sm:px-2.5 font-medium text-muted-foreground hover:text-foreground",
                view === k && "border-primary text-foreground")}>
              <Icon className="hidden size-4 sm:block" />{label}
            </button>
          ))}
        </nav>
      </header>

      {p.archived && <div className="border-b bg-warning-soft px-6 py-2 text-[13px] text-warning">This project is archived. Nothing can change until a lead restores it.</div>}
      {!editable && !p.archived && <div className="border-b bg-muted px-6 py-2 text-[13px] text-muted-foreground">You can {p.level === "comment" ? "read and comment on" : "see"} this project. Ask a lead if you need to change tasks.</div>}

      {(view === "list" || view === "board") && (
        <div className="flex flex-wrap items-center gap-2 px-4 py-2.5 md:px-6">
          {editable && (
            <div className="flex">
              <Button size="sm" className="rounded-r-none" onClick={() => document.querySelector<HTMLElement>("[data-quick-add]")?.focus()}><PlusIcon />Add task</Button>
              <DropdownMenu>
                <DropdownMenuTrigger asChild><Button size="sm" className="rounded-l-none border-l border-primary-foreground/20 px-1.5" aria-label="More ways to add"><ChevronDownIcon /></Button></DropdownMenuTrigger>
                <DropdownMenuContent align="start"><DropdownMenuItem onSelect={() => setAddingSection(true)}><LayersIcon />Add section</DropdownMenuItem></DropdownMenuContent>
              </DropdownMenu>
            </div>
          )}
          <div className="ml-auto flex flex-wrap items-center gap-1">
            <FilterMenu f={f} people={data.people} labels={data.labels} />
            {view === "list" && <SortMenu sort={f.sort} />}
            {(view === "list" || view === "board") && <GroupMenu value={groupBy} hasSections={!!p.sections.length} board={view === "board"} />}
          </div>
        </div>
      )}

      <div className="min-h-0 flex-1 px-4 pb-24 md:px-6">
        {view === "board" ? (
          <Board groups={groups} project={p} people={data.people} editable={editable} onAdd={add} onAddSection={groupBy === "section" && editable ? () => setAddingSection(true) : undefined} sectionTools={sectionTools} />
        ) : view === "calendar" ? (
          <div className="pt-3"><Suspense fallback={<Spinner />}><CalendarView tasks={shown} editable={editable} tools={<FilterMenu f={f} people={data.people} labels={data.labels} />}
            onAdd={(title, due) => addTask({ title, project: p.key, due, assignees: [] }, { paths: [path], me: me.me, project: { key: p.key, name: p.name, own: false, level: p.level, archived: p.archived } })} /></Suspense></div>
        ) : view === "timeline" ? (
          <div className="pt-3"><Suspense fallback={<Spinner />}><TimelineView path={`/projects/${p.key}/timeline?${new URLSearchParams(Object.entries(f).filter(([k, v]) => v && k !== "sort")).toString()}`}
            tasks={data.tasks} editable={editable} tools={<FilterMenu f={f} people={data.people} labels={data.labels} />} /></Suspense></div>
        ) : view === "dashboard" ? (
          <Suspense fallback={<Spinner />}><Dashboard projectKey={p.key} /></Suspense>
        ) : (
          <TaskTable groups={groups} people={data.people} draggable={editable && manual && !anyFilter(f)} showKey
            columns={["assignee", "due", "priority", groupBy === "status" ? "labels" : "status"]}
            onAdd={editable ? add : undefined} sectionTools={groupBy === "section" ? sectionTools : undefined}
            emptyText={anyFilter(f) ? <Empty title="No tasks match these filters" icon={<FilterIcon className="size-5" />} action={<Button variant="outline" size="sm" onClick={() => setQuery({ who: null, status: null, label: null, due: null })}>Clear filters</Button>} /> : undefined}
            footer={
              <div className="mt-4 flex flex-wrap items-center gap-3">
                {editable && groupBy === "section" && <Button variant="ghost" size="sm" className="text-muted-foreground" onClick={() => setAddingSection(true)}><PlusIcon />Add section</Button>}
                <Button variant="ghost" size="sm" className="text-muted-foreground" onClick={() => setQuery({ done: showOld ? null : "1" })}>
                  {showOld ? "Hide older finished tasks" : "Show tasks finished more than two weeks ago"}
                </Button>
              </div>
            } />
        )}
      </div>

      <BulkBar people={data.people} labels={data.labels} sections={p.sections} />
      <SectionDialog open={addingSection} project={p} onClose={() => setAddingSection(false)} path={path} />
      <SectionDialog open={!!renaming} project={p} group={renaming} onClose={() => setRenaming(null)} path={path} />
      <SaveTemplateDialog open={savingTemplate} project={p} onClose={() => setSavingTemplate(false)} />
    </div>
  );
}

/** Save the project's sections, tasks, checklists, subtasks and dependencies as one of the
 * school's own templates. The people on it become roles, matched to them again next time. */
function SaveTemplateDialog({ open, onClose, project }: { open: boolean; onClose: () => void; project: Project }) {
  const [name, setName] = useState("");
  const [summary, setSummary] = useState("");
  const [dates, setDates] = useState<"school_year" | "from_start">("school_year");
  const [saving, setSaving] = useState(false);
  useEffect(() => { if (open) { setName(project.name.replace(/\s*\d{4}-\d{2}$/, "")); setSummary(""); } }, [open, project.name]);
  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()} label="Save as template">
      <form onSubmit={(e) => {
        e.preventDefault();
        setSaving(true);
        void attempt(async () => {
          const r = await post<{ id: string; name: string; tasks: number }>(`/projects/${project.key}/template`, { name, summary, dates });
          refresh("/templates");
          onClose();
          toast(`Saved “${r.name}” with ${r.tasks} ${r.tasks === 1 ? "task" : "tasks"}. All staff can start from it.`, "ok",
            { label: "See templates", run: () => navigate("/templates") });
        }).finally(() => setSaving(false));
      }}>
        <DialogHeader>
          <DialogTitle>Save as template</DialogTitle>
          <p className="text-sm text-muted-foreground">Copies this project's sections, tasks, checklists, subtasks and dependencies, so next time starts from how you did it. Comments, files and history stay here.</p>
        </DialogHeader>
        <div className="flex flex-col gap-4">
          <FieldRow label="Template name"><Input value={name} onChange={(e) => setName(e.target.value)} maxLength={80} required /></FieldRow>
          <FieldRow label="What it's for" hint="optional"><Input value={summary} onChange={(e) => setSummary(e.target.value)} maxLength={200} /></FieldRow>
          <div className="flex flex-col gap-2">
            <span className="text-[13px] font-medium">How its dates work</span>
            <OptionCards name="template-dates" value={dates} onChange={setDates} options={[
              { value: "school_year", title: "Same dates each school year", body: "Like drills or the summer rollover." },
              { value: "from_start", title: "Counted from a start date", body: "Like someone's first day." },
            ]} />
          </div>
          <p className="text-xs text-muted-foreground">Each person with tasks here becomes a role named after them, so you can choose who does what when it's started.</p>
        </div>
        <DialogFooter><Button variant="outline" type="button" onClick={onClose}>Cancel</Button><Button type="submit" disabled={saving || !name.trim()}>{saving ? "Saving…" : "Save template"}</Button></DialogFooter>
      </form>
    </Dialog>
  );
}

function SectionDialog({ open, onClose, project, group, path }: { open: boolean; onClose: () => void; project: Project; group?: Group | null; path: string }) {
  const [name, setName] = useState("");
  useEffect(() => { if (open) setName(group?.title || ""); }, [open, group]);
  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()} label={group ? "Rename section" : "Add section"} className="max-w-sm">
      <form onSubmit={(e) => {
        e.preventDefault();
        void attempt(async () => {
          const r = group ? await patch<{ project: Project }>(`/projects/${project.key}/sections/${group.sectionId}`, { name })
                          : await post<{ project: Project }>(`/projects/${project.key}/sections`, { name });
          setData(path, undefined as never);
          refresh();
          onClose();
          return r;
        });
      }}>
        <DialogHeader><DialogTitle>{group ? "Rename section" : "Add a section"}</DialogTitle></DialogHeader>
        <Input value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. This term" aria-label="Section name" maxLength={80} autoFocus required />
        <DialogFooter><Button variant="outline" onClick={onClose}>Cancel</Button><Button type="submit">{group ? "Save" : "Add section"}</Button></DialogFooter>
      </form>
    </Dialog>
  );
}

function FilterMenu({ f, people, labels }: { f: Filters; people: string[]; labels: string[] }) {
  const me = useMe();
  const count = [f.who, f.status, f.label, f.due].filter(Boolean).length;
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button variant={count ? "secondary" : "ghost"} size="sm" className={cn(count && "text-primary")}><FilterIcon />Filter{count ? ` · ${count}` : ""}</Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-56">
        <DropdownMenuSub>
          <DropdownMenuSubTrigger>Assignee<span className="ml-auto truncate pl-2 text-xs text-muted-foreground">{f.who === "me" ? "Me" : f.who === "nobody" ? "Nobody" : f.who ? <Name email={f.who} /> : "Anyone"}</span></DropdownMenuSubTrigger>
          <DropdownMenuSubContent>
            <DropdownMenuRadioGroup value={f.who} onValueChange={(v) => setQuery({ who: v || null })}>
              <DropdownMenuRadioItem value="">Anyone</DropdownMenuRadioItem>
              <DropdownMenuRadioItem value="me">Me</DropdownMenuRadioItem>
              <DropdownMenuRadioItem value="nobody">Nobody</DropdownMenuRadioItem>
              <DropdownMenuSeparator />
              {people.filter((x) => x !== me.me).map((x) => <DropdownMenuRadioItem key={x} value={x}><Name email={x} /></DropdownMenuRadioItem>)}
            </DropdownMenuRadioGroup>
          </DropdownMenuSubContent>
        </DropdownMenuSub>
        <DropdownMenuSub>
          <DropdownMenuSubTrigger>Status<span className="ml-auto pl-2 text-xs text-muted-foreground">{me.choices.statuses.find(([k]) => k === f.status)?.[1] || "Any"}</span></DropdownMenuSubTrigger>
          <DropdownMenuSubContent>
            <DropdownMenuRadioGroup value={f.status} onValueChange={(v) => setQuery({ status: v || null })}>
              <DropdownMenuRadioItem value="">Any status</DropdownMenuRadioItem>
              {me.choices.statuses.map(([k, l]) => <DropdownMenuRadioItem key={k} value={k}><StatusDot status={k as Status} />{l}</DropdownMenuRadioItem>)}
            </DropdownMenuRadioGroup>
          </DropdownMenuSubContent>
        </DropdownMenuSub>
        <DropdownMenuSub>
          <DropdownMenuSubTrigger>Due date<span className="ml-auto pl-2 text-xs text-muted-foreground">{me.choices.due.find(([k]) => k === f.due)?.[1] || "Any"}</span></DropdownMenuSubTrigger>
          <DropdownMenuSubContent>
            <DropdownMenuRadioGroup value={f.due} onValueChange={(v) => setQuery({ due: v || null })}>
              {me.choices.due.map(([k, l]) => <DropdownMenuRadioItem key={k} value={k}>{l}</DropdownMenuRadioItem>)}
            </DropdownMenuRadioGroup>
          </DropdownMenuSubContent>
        </DropdownMenuSub>
        {labels.length > 0 && (
          <DropdownMenuSub>
            <DropdownMenuSubTrigger>Label<span className="ml-auto truncate pl-2 text-xs text-muted-foreground">{f.label || "Any"}</span></DropdownMenuSubTrigger>
            <DropdownMenuSubContent>
              <DropdownMenuRadioGroup value={f.label} onValueChange={(v) => setQuery({ label: v || null })}>
                <DropdownMenuRadioItem value="">Any label</DropdownMenuRadioItem>
                {labels.map((l) => <DropdownMenuRadioItem key={l} value={l}>{l}</DropdownMenuRadioItem>)}
              </DropdownMenuRadioGroup>
            </DropdownMenuSubContent>
          </DropdownMenuSub>
        )}
        <DropdownMenuSeparator />
        <DropdownMenuItem onSelect={() => setQuery({ who: "me" })}>Just my tasks</DropdownMenuItem>
        <DropdownMenuItem onSelect={() => setQuery({ due: "overdue" })}>Overdue</DropdownMenuItem>
        {count > 0 && <DropdownMenuItem onSelect={() => setQuery({ who: null, status: null, label: null, due: null })}><XIcon />Clear filters</DropdownMenuItem>}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

function SortMenu({ sort }: { sort: string }) {
  const me = useMe();
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button variant={sort !== "manual" ? "secondary" : "ghost"} size="sm" className={cn(sort !== "manual" && "text-primary")}><ArrowUpDownIcon />Sort{sort !== "manual" ? `: ${me.choices.sorts.find(([k]) => k === sort)?.[1]}` : ""}</Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-52">
        <DropdownMenuLabel>Sort tasks by</DropdownMenuLabel>
        <DropdownMenuRadioGroup value={sort} onValueChange={(v) => setQuery({ sort: v === "manual" ? null : v })}>
          {me.choices.sorts.map(([k, l]) => <DropdownMenuRadioItem key={k} value={k}>{l}</DropdownMenuRadioItem>)}
        </DropdownMenuRadioGroup>
        {sort !== "manual" && <p className="px-2 pb-1.5 text-xs text-muted-foreground">Dragging tasks works in custom order.</p>}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

function GroupMenu({ value, hasSections, board }: { value: GroupBy; hasSections: boolean; board: boolean }) {
  const options = (["section", "status", "priority", "assignee", ...(board ? [] : ["due"])] as GroupBy[]).filter((g) => g !== "section" || hasSections || !board);
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild><Button variant="ghost" size="sm"><LayersIcon />{board ? "Columns" : "Group"}: {GROUP_LABEL[value]}</Button></DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-48">
        <DropdownMenuLabel>{board ? "Columns by" : "Group tasks by"}</DropdownMenuLabel>
        <DropdownMenuRadioGroup value={value} onValueChange={(v) => setQuery({ group: v })}>
          {options.map((g) => <DropdownMenuRadioItem key={g} value={g}>{GROUP_LABEL[g]}</DropdownMenuRadioItem>)}
        </DropdownMenuRadioGroup>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
