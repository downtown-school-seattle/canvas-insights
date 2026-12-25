// The Create → Task dialog: a task anywhere, with its details, in one go.
import { useState } from "react";
import { addTask } from "@/actions";
import { patch } from "@/api";
import { useData } from "@/data";
import { currentPath, openTask } from "@/router";
import type { DocNode, ProjectData } from "@/types";
import { ProjectIcon, useMe } from "@/components/common";
import { AssigneeField, ChoiceList, DateField, FieldPopover } from "@/components/pickers";
import { RichEditor } from "@/components/richLazy";
import { docIsEmpty } from "@/components/richView";
import { toast } from "@/components/toast";
import { Button } from "@/components/ui/button";
import { Dialog, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Label } from "@/components/ui/basics";

export function CreateTask({ open, onClose }: { open: boolean; onClose: () => void }) {
  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()} label="Create a task" className="max-w-xl">
      {open && <Body onClose={onClose} />}
    </Dialog>
  );
}

function Body({ onClose }: { onClose: () => void }) {
  const me = useMe();
  const projects = me.projects.filter((p) => !p.archived && (p.level === "edit" || p.level === "lead"));
  const [project, setProject] = useState<string>(() => currentPath().match(/^\/p\/([A-Z0-9]+)/)?.[1] || "");
  const [title, setTitle] = useState("");
  const [assignees, setAssignees] = useState<string[]>([me.me]);
  const [due, setDue] = useState<string | null>(null);
  const [priority, setPriority] = useState("normal");
  const [doc, setDoc] = useState<DocNode | null>(null);
  const [busy, setBusy] = useState(false);
  const { data } = useData<ProjectData>(project ? `/projects/${project}` : null);
  const chosen = projects.find((p) => p.key === project);
  const people = project ? data?.people || [] : [me.me];
  const submit = async () => {
    if (!title.trim() || busy) return;
    setBusy(true);
    const t = await addTask({ title: title.trim(), project: project || undefined, assignees, due, priority });
    if (t && doc && !docIsEmpty(doc)) await patch(`/tasks/${t.key}`, { description_doc: doc }).catch(() => {});
    setBusy(false);
    if (t) { onClose(); toast(`Created “${t.title}”.`, "ok", { label: "Open", run: () => openTask(t.key) }); }
  };
  return (
    <form onSubmit={(e) => { e.preventDefault(); void submit(); }}>
      <DialogHeader><DialogTitle>New task</DialogTitle></DialogHeader>
      <input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Task name" aria-label="Task name" maxLength={200} autoFocus
        className="w-full bg-transparent text-lg font-semibold outline-none placeholder:text-muted-foreground/70" />
      <div className="mt-3 grid grid-cols-[6.5rem_minmax(0,1fr)] items-center gap-y-1 text-[13px]">
        <Label className="text-muted-foreground">Project</Label>
        <FieldPopover label="Project" width="w-64" trigger={chosen ? <><ProjectIcon code={chosen.key} size="xs" />{chosen.name}</> : <span>My tasks <span className="text-muted-foreground">(only you and assignees)</span></span>}>
          {(close) => <ChoiceList choices={[["", "My tasks"], ...projects.map((p) => [p.key, p.name] as [string, string])]} value={project}
            onChange={(v) => { close(); setProject(v); setAssignees(v ? [] : [me.me]); }} />}
        </FieldPopover>
        <Label className="text-muted-foreground">Assignee</Label>
        <AssigneeField people={people} chosen={assignees} onChange={setAssignees} />
        <Label className="text-muted-foreground">Due date</Label>
        <DateField value={due} onChange={setDue} />
        <Label className="text-muted-foreground">Priority</Label>
        <FieldPopover label="Priority" width="w-40" trigger={<span>{({ high: "High", normal: "Medium", low: "Low" } as Record<string, string>)[priority]}</span>}>
          {(close) => <ChoiceList choices={[["high", "High"], ["normal", "Medium"], ["low", "Low"]]} value={priority} onChange={(v) => { close(); setPriority(v); }} />}
        </FieldPopover>
      </div>
      <div className="mt-3 rounded-lg border px-3 py-2 focus-within:border-ring focus-within:ring-[3px] focus-within:ring-ring/20">
        <RichEditor value={null} people={people} label="Description" placeholder="Add a description…" onSave={setDoc} contentClassName="min-h-16" toolbar="always" />
      </div>
      <DialogFooter>
        <Button variant="outline" onClick={onClose}>Cancel</Button>
        <Button type="submit" disabled={!title.trim() || busy}>{busy ? "Creating…" : "Create task"}</Button>
      </DialogFooter>
    </form>
  );
}
