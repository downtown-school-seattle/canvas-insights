// The task pane: slides in over the page you're on, with every field changed in place.
import {
  ClipboardListIcon, CornerUpLeftIcon, StampIcon,
  BellIcon, BellOffIcon, CalendarIcon, CheckIcon, ChevronRightIcon, CircleDotIcon, DiamondIcon, ExternalLinkIcon,
  FlagIcon, FolderIcon, GitBranchIcon, LinkIcon, LockIcon,
  MoreHorizontalIcon, NetworkIcon, PaperclipIcon, PlusIcon, RepeatIcon, Share2Icon, TagIcon, Trash2Icon,
  UploadIcon, UserIcon, XIcon,
 HardDriveIcon, TargetIcon,} from "lucide-react";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { addTask, canComment, canEdit, taskAction, toggleDone, updateTask, uploadFile } from "@/actions";
import { del, put } from "@/api";
import { mutate, refresh, setData, useData } from "@/data";
import { ago, exact, short } from "@/dates";
import { cn } from "@/lib/utils";
import { useNames } from "@/names";
import { href, Link, TaskLink } from "@/router";
import type { Comment, DocNode, ProjectData, TaskDetail } from "@/types";
import { Avatar, AvatarStack, LabelChip, Name, PriorityBadge, Problem, ProjectIcon, Spinner, StatusBadge, StatusDot, useMe } from "@/components/common";
import { AssigneeField, ChoiceList, DateField, FieldPopover, LabelList, MultiList, PeopleList } from "@/components/pickers";
import { RichEditor, type RichEditorHandle } from "@/components/richLazy";
import { RichView, docIsEmpty } from "@/components/richView";
import { attempt, confirm, toast } from "@/components/toast";
import { Badge, Input, Textarea } from "@/components/ui/basics";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuSeparator, DropdownMenuTrigger, Popover, PopoverContent, PopoverTrigger, Tooltip,
} from "@/components/ui/menus";
import { DoneCircle } from "@/features/TaskTable";
import { DriveSearch } from "@/features/DriveSearch";
import { fileIcon, fileSize as size } from "@/components/files";

export function TaskPane({ taskKey, onClose }: { taskKey: string; onClose: () => void }) {
  const { data, error, reload } = useData<TaskDetail>(`/tasks/${taskKey}`);
  const pane = useRef<HTMLDivElement>(null);
  const closeRef = useRef(onClose);
  closeRef.current = onClose;
  useEffect(() => pane.current?.focus(), []);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || e.defaultPrevented) return;
      const t = e.target as HTMLElement;
      if (t.closest("[role=dialog]:not([data-pane]), [role=menu], [role=listbox], dialog, [data-radix-popper-content-wrapper]")) return;
      if (t.closest("input, textarea, [contenteditable=true]")) { t.blur(); return; }
      closeRef.current();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  useEffect(() => { if (data) document.title = `${data.task.title} · ${data.task.key}`; }, [data]);

  return (
    <div ref={pane} tabIndex={-1} role="dialog" data-pane="" aria-modal="false" aria-labelledby="pane-title"
      className="absolute top-12 bottom-0 right-0 z-30 flex w-full flex-col border-l bg-background shadow-2xl outline-none animate-pane md:w-[min(680px,calc(100%-2rem))]">
      {error ? (
        <><div className="flex h-12 items-center justify-end border-b px-3"><Button variant="ghost" size="icon-sm" aria-label="Close" onClick={onClose}><XIcon /></Button></div>
          <Problem error={error} retry={reload} /></>
      ) : !data ? <Spinner /> : <Content d={data} onClose={onClose} />}
    </div>
  );
}

function Content({ d, onClose }: { d: TaskDetail; onClose: () => void }) {
  const me = useMe();
  const t = d.task;
  const p = d.project;
  const editable = canEdit(p);
  const commentable = canComment(p);
  const done = t.status === "done";
  const set = (c: Record<string, unknown>) => updateTask(t.key, c);
  const fileInput = useRef<HTMLInputElement>(null);
  const [dropping, setDropping] = useState(false);
  const [addingSub, setAddingSub] = useState(false);
  const [uploading, setUploading] = useState(0);

  const upload = async (files: FileList | File[]) => {
    const list = [...files];
    if (!list.length) return;
    setUploading((n) => n + list.length);
    for (const f of list) { await uploadFile(t.key, f); setUploading((n) => n - 1); }
  };
  const remove = async () => {
    const subs = d.subtasks.length;
    if (!(await confirm(`Delete “${t.title}”?`, `It${subs ? ` and its ${subs} subtask${subs === 1 ? "" : "s"}` : ""} will be gone for everyone. This can't be undone.`))) return;
    await attempt(async () => { await del(`/tasks/${t.key}`); onClose(); window.setTimeout(() => refresh(), 0); }, "Task deleted.");
  };

  return (
    <>
      <div className="flex h-12 shrink-0 items-center gap-1 border-b px-3">
        <Button variant={done ? "default" : "outline"} size="sm" disabled={!editable} onClick={() => void toggleDone(t)}
          className={cn(done ? "bg-success text-white hover:bg-success/90 dark:text-neutral-900" : "hover:border-success hover:bg-success-soft hover:text-success")}>
          <CheckIcon />{done ? "Completed" : "Mark complete"}
        </Button>
        <span className="flex-1" />
        {commentable && (
          <Tooltip content="Attach a file">
            <Button variant="ghost" size="icon-sm" aria-label="Attach a file" onClick={() => fileInput.current?.click()}><PaperclipIcon /></Button>
          </Tooltip>
        )}
        {editable && !t.parent_id && (
          <Tooltip content="Add a subtask"><Button variant="ghost" size="icon-sm" aria-label="Add a subtask" onClick={() => setAddingSub(true)}><NetworkIcon /></Button></Tooltip>
        )}
        <Tooltip content="Copy task link">
          <Button variant="ghost" size="icon-sm" aria-label="Copy task link" onClick={() => void navigator.clipboard?.writeText(location.origin + href("/t/" + t.key)).then(() => toast("Link copied."), () => toast("Couldn't copy.", "error"))}><LinkIcon /></Button>
        </Tooltip>
        <DropdownMenu>
          <DropdownMenuTrigger asChild><Button variant="ghost" size="icon-sm" aria-label="More actions"><MoreHorizontalIcon /></Button></DropdownMenuTrigger>
          <DropdownMenuContent align="end" className="w-52">
            <DropdownMenuItem onSelect={() => void taskAction(t.key, "/watch", { on: !d.watching })}>{d.watching ? <><BellOffIcon />Stop following</> : <><BellIcon />Follow task</>}</DropdownMenuItem>
            <DropdownMenuItem onSelect={() => window.open(href("/t/" + t.key), "_blank", "noopener")}><ExternalLinkIcon />Open in new tab</DropdownMenuItem>
            {d.can_delete && <><DropdownMenuSeparator /><DropdownMenuItem variant="destructive" onSelect={() => void remove()}><Trash2Icon />Delete task</DropdownMenuItem></>}
          </DropdownMenuContent>
        </DropdownMenu>
        <span className="mx-1 h-5 w-px bg-border" />
        <Tooltip content="Close (Esc)"><Button variant="ghost" size="icon-sm" aria-label="Close" onClick={onClose}><XIcon /></Button></Tooltip>
        <input ref={fileInput} type="file" multiple hidden onChange={(e) => { void upload(e.target.files || []); e.target.value = ""; }} />
      </div>

      <div className={cn("relative min-h-0 flex-1 overflow-y-auto overscroll-contain", dropping && "after:absolute after:inset-2 after:rounded-xl after:border-2 after:border-dashed after:border-primary after:bg-accent/40")}
        onDragOver={(e) => { if (commentable && e.dataTransfer.types.includes("Files")) { e.preventDefault(); setDropping(true); } }}
        onDragLeave={(e) => { if (e.currentTarget === e.target) setDropping(false); }}
        onDrop={(e) => { if (!commentable) return; e.preventDefault(); setDropping(false); void upload(e.dataTransfer.files); }}>
        {p.own && <div className="flex items-center gap-2 border-b bg-muted/60 px-6 py-2 text-xs text-muted-foreground"><LockIcon className="size-3.5" />Only you and the people it's assigned to can see this task.</div>}
        {p.archived && <div className="border-b bg-warning-soft px-6 py-2 text-xs text-warning">This project is archived, so the task can't change.</div>}
        <div className="flex flex-col gap-5 px-5 pt-4 pb-6 md:px-6">
          <div className="flex flex-wrap items-center gap-1 text-xs text-muted-foreground">
            {p.own ? <Link to="/my-tasks" className="text-muted-foreground hover:text-foreground">My tasks</Link>
              : <Link to={"/p/" + p.key} className="flex items-center gap-1.5 text-muted-foreground hover:text-foreground"><ProjectIcon code={p.key} size="sm" />{p.name}</Link>}
            {d.parent && <><ChevronRightIcon className="size-3" /><TaskLink taskKey={d.parent.key} className="max-w-[18rem] truncate text-muted-foreground hover:text-foreground">{d.parent.title}</TaskLink></>}
            <ChevronRightIcon className="size-3" /><span className="font-mono">{t.key}</span>
          </div>

          <h2 id="pane-title" className="sr-only">{t.title}</h2>
          <TitleEditor value={t.title} disabled={!editable} onSave={(v) => void set({ title: v })} done={done} />

          <dl className="grid grid-cols-[7.5rem_minmax(0,1fr)] items-center gap-x-3 gap-y-1 text-[13px]">
            <Field icon={<UserIcon />} label="Assignee">
              <AssigneeField people={d.people} chosen={t.assignees} disabled={!editable} onChange={(a) => void set({ assignees: a })} />
            </Field>
            <Field icon={<CalendarIcon />} label="Due date">
              <div className="flex flex-wrap items-center gap-0.5">
                {(t.start || editable) && (
                  <DateField value={t.start} disabled={!editable} label="Start date" placeholder="Start" plain onChange={(v) => void set(v && t.due && v > t.due ? { start: v, due: v } : { start: v })} />
                )}
                <span className="px-0.5 text-muted-foreground">→</span>
                <DateField value={t.due} disabled={!editable} done={done} onChange={(v) => void set(v && t.start && v < t.start ? { start: v, due: v } : { due: v })} />
                {d.on_calendar && <span className="ml-1 text-xs text-muted-foreground">On Google Calendar</span>}
              </div>
            </Field>
            {!p.own && (
              <Field icon={<FolderIcon />} label="Project">
                <div className="flex flex-wrap items-center gap-1">
                  <Link to={"/p/" + p.key} className="inline-flex h-7 items-center gap-1.5 rounded-md px-1.5 text-foreground hover:bg-muted hover:no-underline"><ProjectIcon code={p.key} size="sm" />{p.name}</Link>
                  {!t.parent_id && p.sections.length > 0 && (
                    <FieldPopover label="Section" disabled={!editable} width="w-56"
                      trigger={<span className="text-muted-foreground">{p.sections.find((s) => s.id === t.section_id)?.name || "No section"}<ChevronRightIcon className="ml-0.5 inline size-3 rotate-90" /></span>}>
                      {(close) => <ChoiceList choices={[["", "No section"], ...p.sections.map((s) => [s.id, s.name] as [string, string])]} value={t.section_id || ""}
                        onChange={(v) => { close(); void set({ section_id: v || null }); }} />}
                    </FieldPopover>
                  )}
                </div>
              </Field>
            )}
            <Field icon={<CircleDotIcon />} label="Status">
              <FieldPopover label="Status" disabled={!editable} width="w-44" trigger={<StatusBadge status={t.status} />}>
                {(close) => <ChoiceList choices={me.choices.statuses as [string, string][]} value={t.status} render={(k) => <StatusBadge status={k as typeof t.status} />}
                  onChange={(v) => { close(); void set({ status: v }); }} />}
              </FieldPopover>
            </Field>
            <Field icon={<FlagIcon />} label="Priority">
              <FieldPopover label="Priority" disabled={!editable} width="w-40" trigger={<PriorityBadge priority={t.priority} />}>
                {(close) => <ChoiceList choices={[["high", "High"], ["normal", "Medium"], ["low", "Low"]]} value={t.priority} onChange={(v) => { close(); void set({ priority: v }); }} />}
              </FieldPopover>
            </Field>
            {(!p.own || t.labels.length > 0) && (
              <Field icon={<TagIcon />} label="Labels">
                <FieldPopover label="Labels" disabled={!editable} width="w-64"
                  trigger={t.labels.length ? <span className="flex flex-wrap gap-1">{t.labels.map((l) => <LabelChip key={l} text={l} />)}</span> : <span className="text-muted-foreground">Add labels</span>}>
                  {() => <LabelList known={d.labels} chosen={t.labels} onChange={(labels) => void set({ labels })} />}
                </FieldPopover>
              </Field>
            )}
            {!p.own && !t.parent_id && <WaitsOn d={d} editable={editable} />}
            <Field icon={<RepeatIcon />} label="Repeats">
              <FieldPopover label="Repeats" disabled={!editable} width="w-52"
                trigger={<span className={cn(!t.repeat && "text-muted-foreground")}>{me.choices.repeats.find(([k]) => k === t.repeat)?.[1]}</span>}>
                {(close) => <ChoiceList choices={me.choices.repeats as [string, string][]} value={t.repeat} onChange={(v) => { close(); void set({ repeat: v }); }} />}
              </FieldPopover>
              {t.repeat && !t.due && <span className="ml-1 text-xs text-warning">Needs a due date</span>}
            </Field>
            {!p.own && (d.milestones.length > 0 || t.milestone_id) && (
              <Field icon={<DiamondIcon />} label="Milestone">
                <FieldPopover label="Milestone" disabled={!editable} width="w-60"
                  trigger={<span className={cn(!t.milestone_id && "text-muted-foreground")}>{d.milestones.find((m) => m.id === t.milestone_id)?.name || "None"}</span>}>
                  {(close) => <ChoiceList choices={[["", "None"], ...d.milestones.map((m) => [m.id, `${m.name} · ${short(m.date, me.today)}`] as [string, string])]}
                    value={t.milestone_id || ""} onChange={(v) => { close(); void set({ milestone_id: v }); }} />}
                </FieldPopover>
              </Field>
            )}
            {(d.goal_choices.length > 0 || d.goals.length > 0) && (
              <Field icon={<TargetIcon />} label="Goals">
                <FieldPopover label="Goals" disabled={!editable} width="w-72"
                  trigger={d.goals.length
                    ? <span className="flex min-w-0 flex-wrap gap-x-2 gap-y-0.5">{d.goals.map((g) => <span key={g.id} className="truncate">{g.title}</span>)}</span>
                    : <span className="text-muted-foreground">Count toward a goal</span>}>
                  {() => <MultiList choices={d.goal_choices.map((g) => [g.id, g.title] as [string, string])} chosen={d.goals.map((g) => g.id)}
                    placeholder="Find a goal" empty="No goals match" onChange={(goal_ids) => void set({ goal_ids })} />}
                </FieldPopover>
                {d.goals.length > 0 && <Link to={d.goals.length === 1 ? "/goals/" + d.goals[0].id : "/goals"} className="ml-1 shrink-0 text-xs text-muted-foreground">See progress</Link>}
              </Field>
            )}
            {t.source && (
              <Field icon={<CornerUpLeftIcon />} label="From">
                <a href={t.source.href} className="px-1.5 text-[13px]">{t.source.label}</a>
              </Field>
            )}
            {t.requested_by && (
              <Field icon={<ClipboardListIcon />} label="Asked by">
                <span className="flex items-center gap-1.5 px-1.5 text-[13px]"><Avatar email={t.requested_by} /><Name email={t.requested_by} />{t.request_form && <span className="text-muted-foreground">· {t.request_form}</span>}</span>
              </Field>
            )}
            {!p.own && !t.parent_id && (t.approval || (editable && !done)) && <ApprovalField d={d} editable={editable && !done} />}
          </dl>

          <section aria-label="Description" className="flex flex-col gap-1.5">
            <h3 className="text-[13px] font-medium text-muted-foreground">Description</h3>
            {editable ? (
              <div className="-mx-2 rounded-md px-2 py-1.5 transition-colors hover:bg-muted/50 focus-within:bg-background focus-within:ring-1 focus-within:ring-border">
                <RichEditor value={t.description_doc} people={d.people} label="Description" placeholder="What is this task about? Add details, steps, links…"
                  onSave={(doc) => void set({ description_doc: doc })} contentClassName="min-h-[3em]" />
              </div>
            ) : t.description_doc && !docIsEmpty(t.description_doc) ? <RichView doc={t.description_doc} /> : <p className="text-sm text-muted-foreground">No description.</p>}
          </section>

          <Subtasks d={d} editable={editable} adding={addingSub} setAdding={setAddingSub} />
          <Checklist d={d} editable={editable} />
          <Attachments d={d} editable={editable} commentable={commentable} uploading={uploading} onUpload={() => fileInput.current?.click()} />
          <Activity d={d} />
        </div>
      </div>

      <footer className="shrink-0 border-t bg-muted/30">
        {commentable && <Composer d={d} />}
        <div className="flex items-center gap-2 px-5 py-2 text-xs text-muted-foreground md:px-6">
          <span>Followers</span>
          <AvatarStack emails={t.watchers} max={6} size="sm" />
          <Button variant="ghost" size="sm" className="ml-auto h-6 text-xs" onClick={() => void taskAction(t.key, "/watch", { on: !d.watching })}>
            {d.watching ? <><BellOffIcon />Leave</> : <><BellIcon />Follow</>}
          </Button>
        </div>
      </footer>
    </>
  );
}

const APPROVAL_WORDS = { waiting: "Waiting", approved: "Approved", sent_back: "Sent back" } as const;
const APPROVAL_LOOK = { waiting: "warning", approved: "success", sent_back: "danger" } as const;

/** Ask one person to approve this task. They see it on their Ask a team page even without the project. */
function ApprovalField({ d, editable }: { d: TaskDetail; editable: boolean }) {
  const t = d.task;
  const a = t.approval;
  const [who, setWho] = useState<string | null>(null);
  const [note, setNote] = useState("");
  const send = (to: string | null) => void attempt(async () => {
    setData(`/tasks/${t.key}`, await put<TaskDetail>(`/tasks/${t.key}/approval`, { to, note }));
    setWho(null); setNote("");
  }, to ? "Asked for approval." : "Took back the ask.");
  return (
    <Field icon={<StampIcon />} label="Approval">
      <div className="flex min-w-0 flex-col gap-1 px-1.5 py-1 text-[13px]">
        {a && (
          <span className="flex flex-wrap items-center gap-1.5">
            <Badge variant={APPROVAL_LOOK[a.state]}>{APPROVAL_WORDS[a.state]}</Badge>
            <Name email={a.to} />
            {a.reply && <span className="text-muted-foreground">“{a.reply}”</span>}
          </span>
        )}
        {editable && (who === null ? (
          <span className="flex gap-1">
            <Popover onOpenChange={(open) => { if (!open) setWho(null); }}>
              <PopoverTrigger asChild><Button variant="ghost" size="sm" className="-ml-2 w-fit text-muted-foreground">{a ? "Ask again" : "Ask someone to approve"}</Button></PopoverTrigger>
              <PopoverContent align="start" className="w-80 p-0">
                <PeopleList people={d.people} chosen={[]} allowAny single placeholder="Who approves? Name or school email" onToggle={(e) => setWho(e)} />
              </PopoverContent>
            </Popover>
            {a?.state === "waiting" && <Button variant="ghost" size="sm" className="w-fit text-muted-foreground" onClick={() => send(null)}>Take back</Button>}
          </span>
        ) : (
          <form className="flex flex-col gap-1.5" onSubmit={(e) => { e.preventDefault(); send(who); }}>
            <span>Ask <Name email={who} /> to approve. They'll see the title, description and dates, nothing else in the project.</span>
            <Textarea value={note} onChange={(e) => setNote(e.target.value)} rows={2} maxLength={1000} placeholder="A note for them (optional)" />
            <span className="flex gap-1.5"><Button type="submit" size="sm">Ask</Button><Button type="button" variant="ghost" size="sm" onClick={() => setWho(null)}>Cancel</Button></span>
          </form>
        ))}
      </div>
    </Field>
  );
}

function Field({ icon, label, children }: { icon: ReactNode; label: string; children: ReactNode }) {
  return (
    <>
      <dt className="flex h-8 items-center gap-2 text-muted-foreground [&_svg]:size-4">{icon}{label}</dt>
      <dd className="flex min-h-8 min-w-0 items-center">{children}</dd>
    </>
  );
}

function TitleEditor({ value, onSave, disabled, done }: { value: string; onSave: (v: string) => void; disabled: boolean; done: boolean }) {
  const [draft, setDraft] = useState(value);
  const ref = useRef<HTMLTextAreaElement>(null);
  useEffect(() => setDraft(value), [value]);
  useEffect(() => { const el = ref.current; if (el) { el.style.height = "auto"; el.style.height = el.scrollHeight + "px"; } }, [draft]);
  return (
    <textarea ref={ref} value={draft} rows={1} readOnly={disabled} aria-label="Task name" maxLength={200}
      className={cn("-mx-2 resize-none overflow-hidden rounded-md border border-transparent bg-transparent px-2 py-1 font-serif text-2xl leading-tight font-semibold tracking-tight outline-none hover:border-border focus:border-ring focus:ring-[3px] focus:ring-ring/20 read-only:hover:border-transparent",
        done && "text-muted-foreground")}
      onChange={(e) => setDraft(e.target.value.replace(/\n/g, " "))}
      onBlur={() => { const v = draft.trim(); if (!v) setDraft(value); else if (v !== value) onSave(v); }}
      onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); (e.target as HTMLElement).blur(); } if (e.key === "Escape") { setDraft(value); (e.target as HTMLElement).blur(); e.stopPropagation(); } }} />
  );
}

function WaitsOn({ d, editable }: { d: TaskDetail; editable: boolean }) {
  const t = d.task;
  const [open, setOpen] = useState(false);
  const { data } = useData<ProjectData>(open ? `/projects/${d.project.key}` : null);
  const chosen = d.waits_on.map((w) => w.key);
  const toggle = (k: string) => void updateTask(t.key, { waits_on: chosen.includes(k) ? chosen.filter((x) => x !== k) : [...chosen, k] });
  return (
    <Field icon={<GitBranchIcon />} label="Waits on">
      <div className="flex min-w-0 flex-wrap items-center gap-1">
        {d.waits_on.map((w) => (
          <span key={w.key} className="inline-flex h-7 max-w-full items-center gap-1.5 rounded-md border px-2">
            <StatusDot status={w.status} /><TaskLink taskKey={w.key} className="truncate text-foreground">{w.title}</TaskLink>
            {editable && <button type="button" aria-label={`Stop waiting on ${w.key}`} className="text-muted-foreground hover:text-foreground" onClick={() => toggle(w.key)}><XIcon className="size-3" /></button>}
          </span>
        ))}
        {editable && (
          <FieldPopover label="Choose tasks this waits on" width="w-80" open={open} onOpenChange={setOpen}
            trigger={<span className="text-muted-foreground">{chosen.length ? <PlusIcon className="size-4" /> : "Nothing"}</span>}>
            {() => !data ? <Spinner className="py-6" /> : (
              <ChoiceList choices={data.tasks.filter((x) => x.key !== t.key && !x.parent_id).map((x) => [x.key, x.title] as [string, string])}
                value={"" as string} render={(k, l) => <><span className="font-mono text-[11px] text-muted-foreground">{k}</span><span className="truncate">{l}</span>{chosen.includes(k) && <CheckIcon className="ml-auto text-primary" />}</>}
                onChange={toggle} />
            )}
          </FieldPopover>
        )}
        {!editable && !chosen.length && <span className="px-1.5 text-muted-foreground">Nothing</span>}
      </div>
    </Field>
  );
}

function Section({ title, count, action, children }: { title: string; count?: string; action?: ReactNode; children: ReactNode }) {
  return (
    <section aria-label={title} className="flex flex-col gap-2">
      <div className="flex items-center gap-2">
        <h3 className="text-[13px] font-medium text-muted-foreground">{title}</h3>
        {count && <span className="text-xs text-muted-foreground tabular-nums">{count}</span>}
        <span className="ml-auto">{action}</span>
      </div>
      {children}
    </section>
  );
}

function Subtasks({ d, editable, adding, setAdding }: { d: TaskDetail; editable: boolean; adding: boolean; setAdding: (b: boolean) => void }) {
  const t = d.task;
  if (t.parent_id || (!editable && !d.subtasks.length)) return null;
  const doneCount = d.subtasks.filter((s) => s.status === "done").length;
  return (
    <Section title="Subtasks" count={d.subtasks.length ? `${doneCount} of ${d.subtasks.length}` : undefined}>
      {d.subtasks.length > 0 && (
        <ul className="overflow-hidden rounded-lg border">
          {d.subtasks.map((s) => (
            <li key={s.key} className="flex h-10 items-center gap-2.5 border-b px-3 text-[13px] last:border-b-0 hover:bg-muted/50">
              <DoneCircle task={s} size="sm" disabled={!editable} />
              <TaskLink taskKey={s.key} className={cn("min-w-0 flex-1 truncate text-foreground hover:no-underline", s.status === "done" && "text-muted-foreground line-through")}>{s.title}</TaskLink>
              <DateField value={s.due} done={s.status === "done"} disabled={!editable} placeholder="" onChange={(v) => void updateTask(s.key, { due: v })} />
              <AssigneeField people={d.people} chosen={s.assignees} compact disabled={!editable} onChange={(a) => void updateTask(s.key, { assignees: a })} />
            </li>
          ))}
        </ul>
      )}
      {editable && (adding ? (
        <form className="flex gap-2" onSubmit={async (e) => {
          e.preventDefault();
          const input = e.currentTarget.elements.namedItem("title") as HTMLInputElement;
          const title = input.value.trim();
          if (!title) return;
          input.value = "";
          await addTask({ title, project: d.project.own ? undefined : d.project.key, parent: t.key });
          input.focus();
        }}>
          <Input name="title" placeholder="Subtask name, then Enter" aria-label="Subtask name" autoFocus maxLength={200}
            onKeyDown={(e) => { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); setAdding(false); } }}
            onBlur={(e) => { if (!e.target.value) setAdding(false); }} />
        </form>
      ) : <Button variant="ghost" size="sm" className="w-fit text-muted-foreground" onClick={() => setAdding(true)}><PlusIcon />Add subtask</Button>)}
    </Section>
  );
}

function Checklist({ d, editable }: { d: TaskDetail; editable: boolean }) {
  const t = d.task;
  const [adding, setAdding] = useState(false);
  if (!t.checklist.length && !adding) {
    return editable ? null : null;
  }
  return (
    <Section title="Checklist" count={`${t.checklist_done} of ${t.checklist.length}`}
      action={editable && !adding ? <Button variant="ghost" size="icon-xs" aria-label="Add a checklist item" onClick={() => setAdding(true)}><PlusIcon /></Button> : null}>
      <ul className="flex flex-col">
        {t.checklist.map((c, i) => (
          <li key={i} className="group/check flex min-h-8 items-center gap-2.5 rounded-md px-1 hover:bg-muted/50">
            <input type="checkbox" checked={c.done} disabled={!editable} className="size-4 accent-[var(--success)]" aria-label={c.text}
              onChange={() => {
                mutate<TaskDetail>(`/tasks/${t.key}`, (old) => ({ ...old, task: { ...old.task, checklist: old.task.checklist.map((x, j) => (j === i ? { ...x, done: !x.done } : x)) } }));
                void taskAction(t.key, `/checklist/${i}/toggle`);
              }} />
            <span className={cn("flex-1 text-[13px]", c.done && "text-muted-foreground line-through")}>{c.text}</span>
            {editable && <Button variant="ghost" size="icon-xs" className="opacity-0 group-hover/check:opacity-100 focus-visible:opacity-100" aria-label={`Remove ${c.text}`}
              onClick={() => void taskAction(t.key, `/checklist/${i}`, {}, "DELETE")}><XIcon /></Button>}
          </li>
        ))}
      </ul>
      {adding && (
        <form onSubmit={async (e) => {
          e.preventDefault();
          const input = e.currentTarget.elements.namedItem("text") as HTMLInputElement;
          const text = input.value.trim();
          if (!text) return;
          input.value = "";
          await taskAction(t.key, "/checklist", { text });
          input.focus();
        }}>
          <Input name="text" placeholder="Checklist item, then Enter" aria-label="New checklist item" autoFocus maxLength={200}
            onKeyDown={(e) => { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); setAdding(false); } }}
            onBlur={(e) => { if (!e.target.value) setAdding(false); }} />
        </form>
      )}
    </Section>
  );
}

function Attachments({ d, editable, commentable, uploading, onUpload }: { d: TaskDetail; editable: boolean; commentable: boolean; uploading: number; onUpload: () => void }) {
  const me = useMe();
  const t = d.task;
  const [linking, setLinking] = useState(false);
  const [searching, setSearching] = useState(false);
  const [making, setMaking] = useState("");
  if (!commentable && !t.links.length) return null;
  return (
    <Section title="Files and links" count={t.links.length ? String(t.links.length) : undefined} action={commentable && (
      <DropdownMenu>
        <DropdownMenuTrigger asChild><Button variant="ghost" size="sm" className="h-7 text-muted-foreground"><PlusIcon />Add</Button></DropdownMenuTrigger>
        <DropdownMenuContent align="end" className="w-60">
          <DropdownMenuItem onSelect={onUpload} disabled={!d.can_make_files}><UploadIcon />Upload from computer</DropdownMenuItem>
          {me.google.enabled && <DropdownMenuItem onSelect={() => setSearching(true)}><HardDriveIcon />Find in Google Drive</DropdownMenuItem>}
          <DropdownMenuItem onSelect={() => setLinking(true)}><LinkIcon />Add a link</DropdownMenuItem>
          {editable && d.can_make_files && <DropdownMenuSeparator />}
          {editable && d.can_make_files && me.choices.file_kinds.map(([k, l]) => (
            <DropdownMenuItem key={k} onSelect={async () => { setMaking(k); await taskAction(t.key, "/files", { kind: k }); setMaking(""); }}>
              {fileIcon(k === "doc" ? "DOC" : k === "sheet" ? "SHEET" : "SLIDES", "")}New Google {l}
            </DropdownMenuItem>
          ))}
          {me.google.enabled && !d.can_make_files && <><DropdownMenuSeparator /><DropdownMenuItem asChild><Link to="/settings">Connect Google to attach files</Link></DropdownMenuItem></>}
        </DropdownMenuContent>
      </DropdownMenu>
    )}>
      {(t.links.length > 0 || uploading > 0 || making) && (
        <ul className="grid gap-2 sm:grid-cols-2">
          {t.links.map((l, i) => (
            <li key={i} className="group/file flex items-center gap-3 rounded-lg border p-2.5 hover:bg-muted/40">
              <span className="flex size-9 shrink-0 items-center justify-center rounded-md bg-muted [&_svg]:size-5">{fileIcon(l.label, l.mime)}</span>
              <div className="min-w-0 flex-1">
                <a href={l.url} target="_blank" rel="noopener noreferrer" className="block truncate text-[13px] font-medium text-foreground">{l.title || l.url}</a>
                <p className="truncate text-xs text-muted-foreground">{[l.uploaded ? "Uploaded" : l.made_by_docket ? "Made in Docket" : l.from_drive ? "From Google Drive" : l.kind, size(l.size)].filter(Boolean).join(" · ")} · <Name email={l.added_by} /></p>
              </div>
              <div className="flex opacity-0 group-hover/file:opacity-100 focus-within:opacity-100">
                {l.made_by_docket && editable && d.can_make_files && (
                  <Tooltip content="Share with everyone on the project"><Button variant="ghost" size="icon-xs" aria-label={`Share ${l.title}`} onClick={() => void taskAction(t.key, `/links/${i}/share`)}><Share2Icon /></Button></Tooltip>
                )}
                {(editable || l.added_by === me.me) && <Button variant="ghost" size="icon-xs" aria-label={`Remove ${l.title}`} onClick={() => void taskAction(t.key, `/links/${i}`, {}, "DELETE")}><XIcon /></Button>}
              </div>
            </li>
          ))}
          {Array.from({ length: uploading + (making ? 1 : 0) }, (_, i) => (
            <li key={"u" + i} className="flex items-center gap-3 rounded-lg border border-dashed p-2.5 text-[13px] text-muted-foreground">
              <span className="size-4 animate-spin rounded-full border-2 border-muted border-t-primary" />{making ? "Making the file in Google Drive…" : "Uploading to Google Drive…"}
            </li>
          ))}
        </ul>
      )}
      {linking && (
        <form className="flex flex-wrap gap-2" onSubmit={async (e) => {
          e.preventDefault();
          const f = e.currentTarget;
          const url = (f.elements.namedItem("url") as HTMLInputElement).value.trim();
          const title = (f.elements.namedItem("title") as HTMLInputElement).value.trim();
          if (url && (await taskAction(t.key, "/links", { url, title }))) { f.reset(); setLinking(false); }
        }}>
          <Input name="url" type="url" placeholder="https://…" aria-label="Link address" autoFocus required className="min-w-48 flex-1" />
          <Input name="title" placeholder="Name (optional)" aria-label="Link name" className="w-40" maxLength={200} />
          <Button type="submit" size="sm" className="h-8">Add</Button>
          <Button variant="ghost" size="sm" className="h-8" onClick={() => setLinking(false)}>Cancel</Button>
        </form>
      )}
      {commentable && !t.links.length && !linking && !uploading && (
        <div className="flex gap-2">
          <button type="button" onClick={() => (d.can_make_files ? onUpload() : setLinking(true))}
            className="flex flex-1 items-center justify-center gap-2 rounded-lg border border-dashed py-4 text-[13px] text-muted-foreground hover:bg-muted/50">
            <PaperclipIcon className="size-4" />{d.can_make_files ? "Drop files here or click to upload" : "Add a link"}
          </button>
          {me.google.enabled && (
            <button type="button" onClick={() => setSearching(true)}
              className="flex items-center justify-center gap-2 rounded-lg border border-dashed px-4 py-4 text-[13px] text-muted-foreground hover:bg-muted/50">
              <HardDriveIcon className="size-4" />Find in Drive
            </button>
          )}
        </div>
      )}
      {commentable && <DriveSearch taskKey={t.key} open={searching} onClose={() => setSearching(false)} />}
    </Section>
  );
}

function Activity({ d }: { d: TaskDetail }) {
  const me = useMe();
  const [all, setAll] = useState(false);
  const items = useMemo(() => {
    const list: ({ k: "c"; at: string; c: Comment } | { k: "h"; at: string; h: TaskDetail["history"][0] })[] = [
      ...d.comments.map((c) => ({ k: "c" as const, at: c.created, c })),
      ...(all ? d.history.map((h) => ({ k: "h" as const, at: h.at, h })) : []),
    ];
    return list.sort((a, b) => String(a.at).localeCompare(String(b.at)));
  }, [d.comments, d.history, all]);
  return (
    <Section title="Activity" action={
      <div className="flex rounded-md bg-muted p-0.5 text-xs" role="group" aria-label="Show">
        {[["Comments", false], ["All activity", true]].map(([l, v]) => (
          <button key={String(l)} type="button" aria-pressed={all === v} onClick={() => setAll(v as boolean)}
            className={cn("rounded px-2 py-0.5 text-muted-foreground", all === v && "bg-background text-foreground shadow-xs")}>{l as string}</button>
        ))}
      </div>
    }>
      {!items.length && <p className="text-[13px] text-muted-foreground">No comments yet.</p>}
      <ol className="flex flex-col gap-4">
        {items.map((it, i) => it.k === "h" ? (
          <li key={"h" + i} className="flex items-baseline gap-2 pl-2 text-xs text-muted-foreground">
            <span className="size-1.5 shrink-0 translate-y-[-1px] rounded-full bg-border" />
            <span><span className="font-medium text-foreground"><Name email={it.h.actor} /></span> {it.h.text} · <time dateTime={it.at} title={exact(it.at)}>{ago(it.at)}</time></span>
          </li>
        ) : <CommentItem key={it.c.id} taskKey={d.task.key} c={it.c} mine={it.c.author === me.me} people={d.people} />)}
      </ol>
    </Section>
  );
}

function CommentItem({ taskKey, c, mine, people }: { taskKey: string; c: Comment; mine: boolean; people: string[] }) {
  const names = useNames();
  const [editing, setEditing] = useState(false);
  const handle = useRef<RichEditorHandle | null>(null);
  return (
    <li className="group/c flex gap-3">
      <Avatar email={c.author} size="md" />
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-2 text-[13px]">
          <span className="font-semibold">{names(c.author).name}</span>
          <time className="text-xs text-muted-foreground" dateTime={c.created} title={exact(c.created)}>{ago(c.created)}</time>
          {c.edited && <span className="text-xs text-muted-foreground">(edited)</span>}
          {mine && !editing && (
            <DropdownMenu>
              <DropdownMenuTrigger asChild><Button variant="ghost" size="icon-xs" className="ml-auto opacity-0 group-hover/c:opacity-100 focus-visible:opacity-100 data-[state=open]:opacity-100" aria-label="Comment actions"><MoreHorizontalIcon /></Button></DropdownMenuTrigger>
              <DropdownMenuContent align="end">
                <DropdownMenuItem onSelect={() => setEditing(true)}>Edit comment</DropdownMenuItem>
                <DropdownMenuItem variant="destructive" onSelect={async () => { if (await confirm("Delete this comment?", "It'll be gone for everyone.")) void taskAction(taskKey, `/comments/${c.id}`, {}, "DELETE"); }}>Delete comment</DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
          )}
        </div>
        {editing ? (
          <div className="mt-1 rounded-lg border bg-background p-2">
            <RichEditor value={c.doc} people={people} label="Edit comment" autoFocus handle={handle} toolbar="always"
              onSubmit={async (doc) => { if (await taskAction(taskKey, `/comments/${c.id}`, { doc }, "PATCH")) setEditing(false); }} />
            <div className="mt-2 flex justify-end gap-2">
              <Button variant="ghost" size="sm" onClick={() => setEditing(false)}>Cancel</Button>
              <Button size="sm" onClick={async () => { const doc = handle.current?.editor?.getJSON() as DocNode; if (doc && !docIsEmpty(doc) && (await taskAction(taskKey, `/comments/${c.id}`, { doc }, "PATCH"))) setEditing(false); }}>Save</Button>
            </div>
          </div>
        ) : <RichView doc={c.doc} className="mt-0.5" />}
      </div>
    </li>
  );
}

function Composer({ d }: { d: TaskDetail }) {
  const me = useMe();
  const handle = useRef<RichEditorHandle | null>(null);
  const [empty, setEmpty] = useState(true);
  const [sending, setSending] = useState(false);
  const [key, setKey] = useState(0);
  const send = async (doc?: DocNode) => {
    const json = doc || (handle.current?.editor?.getJSON() as DocNode | undefined);
    if (!json || docIsEmpty(json) || sending) return;
    setSending(true);
    if (await taskAction(d.task.key, "/comments", { doc: json })) { setKey((k) => k + 1); setEmpty(true); }
    setSending(false);
  };
  return (
    <div className="flex gap-3 px-5 pt-3 md:px-6">
      <Avatar email={me.me} size="md" />
      <div className="min-w-0 flex-1 rounded-lg border bg-background px-3 py-2 shadow-xs focus-within:border-ring focus-within:ring-[3px] focus-within:ring-ring/20">
        <RichEditor key={key} value={null} people={d.people} label="Comment" placeholder="Add a comment… (@ to mention)" handle={handle}
          onSubmit={(doc) => void send(doc)} onEmptyChange={setEmpty} contentClassName="max-h-48 overflow-y-auto" />
        <div className="flex items-center justify-end gap-2">
          {!empty && <span className="text-[11px] text-muted-foreground max-sm:hidden">Ctrl Enter to send</span>}
          <Button size="sm" disabled={empty || sending} onClick={() => void send()}>{sending ? "Sending…" : "Comment"}</Button>
        </div>
      </div>
    </div>
  );
}


