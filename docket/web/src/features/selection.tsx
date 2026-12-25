// Selecting several tasks (Ctrl or Shift click, or the row checkboxes) and changing them
// together from the bar that appears at the bottom, as in Asana.
import { CalendarIcon, CheckIcon, FlagIcon, FolderInputIcon, TagIcon, Trash2Icon, UserPlusIcon, XIcon } from "lucide-react";
import { useEffect, useState, useSyncExternalStore } from "react";
import { bulkChange } from "@/actions";
import type { Section } from "@/types";
import { confirm } from "@/components/toast";
import { ChoiceList, DatePanel, FieldPopover, LabelList, PeopleList } from "@/components/pickers";
import { Button } from "@/components/ui/button";

let chosen: string[] = [];
let anchor: string | null = null;
const subs = new Set<() => void>();
function set(next: string[]) { chosen = next; subs.forEach((f) => f()); }

export function useSelection() {
  return useSyncExternalStore((f) => { subs.add(f); return () => { subs.delete(f); }; }, () => chosen);
}
export function clearSelection() { set([]); anchor = null; }
export function isSelecting() { return chosen.length > 0; }

/** A click on a row: with Ctrl/Cmd toggles it, with Shift selects the range from the last one. */
export function selectClick(key: string, order: string[], e: { shiftKey: boolean; metaKey: boolean; ctrlKey: boolean }, toggleOnly = false) {
  if (e.shiftKey && anchor && order.includes(anchor)) {
    const [a, b] = [order.indexOf(anchor), order.indexOf(key)].sort((x, y) => x - y);
    set([...new Set([...chosen, ...order.slice(a, b + 1)])]);
    return true;
  }
  if (e.metaKey || e.ctrlKey || toggleOnly) {
    set(chosen.includes(key) ? chosen.filter((k) => k !== key) : [...chosen, key]);
    anchor = key;
    return true;
  }
  return false;
}

export function BulkBar({ people, labels, sections }: { people: string[]; labels: string[]; sections?: Section[] }) {
  const keys = useSelection();
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape" && chosen.length && !(e.target as HTMLElement).closest("[role=dialog],[role=menu],input,textarea")) clearSelection(); };
    window.addEventListener("keydown", onKey);
    return () => { window.removeEventListener("keydown", onKey); clearSelection(); };
  }, []);
  if (!keys.length) return null;
  const run = async (changes: Record<string, unknown> | "delete") => { setBusy(true); const r = await bulkChange(keys, changes); setBusy(false); if (r) clearSelection(); };
  return (
    <div role="toolbar" aria-label={`${keys.length} tasks selected`}
      className="fixed inset-x-0 bottom-5 z-40 mx-auto flex w-fit max-w-[calc(100vw-1.5rem)] items-center gap-1 overflow-x-auto rounded-xl border bg-popover p-1.5 pl-3 text-popover-foreground shadow-xl animate-in">
      <span className="mr-1 text-[13px] font-medium whitespace-nowrap tabular-nums">{keys.length} selected</span>
      <span className="mx-1 h-5 w-px bg-border" />
      <Button size="sm" variant="ghost" disabled={busy} onClick={() => void run({ status: "done" })}><CheckIcon />Complete</Button>
      <FieldPopover label="Assign" width="w-72" trigger={<><UserPlusIcon className="size-4 text-muted-foreground" />Assign</>}>
        {(close) => <PeopleList people={people} chosen={[]} single onToggle={(e) => { close(); void run({ add_assignee: e }); }} />}
      </FieldPopover>
      <FieldPopover label="Due date" width="w-auto p-2" trigger={<><CalendarIcon className="size-4 text-muted-foreground" />Due</>}>
        {(close) => <DatePanel value={null} close={close} onChange={(v) => void run({ due: v })} />}
      </FieldPopover>
      <FieldPopover label="Priority" width="w-44" trigger={<><FlagIcon className="size-4 text-muted-foreground" />Priority</>}>
        {(close) => <ChoiceList choices={[["high", "High"], ["normal", "Medium"], ["low", "Low"]]} value={"" as string} onChange={(v) => { close(); void run({ priority: v }); }} />}
      </FieldPopover>
      {labels && (
        <FieldPopover label="Add a label" width="w-64" trigger={<><TagIcon className="size-4 text-muted-foreground" />Label</>}>
          {(close) => <LabelList known={labels} chosen={[]} onChange={(l) => { close(); if (l[0]) void run({ add_label: l[l.length - 1] }); }} />}
        </FieldPopover>
      )}
      {sections && sections.length > 0 && (
        <FieldPopover label="Move to section" width="w-56" trigger={<><FolderInputIcon className="size-4 text-muted-foreground" />Move</>}>
          {(close) => <ChoiceList choices={[["", "Untitled section"], ...sections.map((s) => [s.id, s.name] as [string, string])]} value={"-"}
            onChange={(v) => { close(); void run({ section_id: v || null }); }} />}
        </FieldPopover>
      )}
      <Button size="sm" variant="ghost" className="text-destructive hover:bg-danger-soft hover:text-destructive" disabled={busy} onClick={async () => {
        if (await confirm(`Delete ${keys.length} task${keys.length === 1 ? "" : "s"}?`, "They'll be gone for everyone, with their subtasks. This can't be undone.")) void run("delete");
      }}><Trash2Icon />Delete</Button>
      <span className="mx-1 h-5 w-px bg-border" />
      <Button size="icon-sm" variant="ghost" aria-label="Clear selection" onClick={clearSelection}><XIcon /></Button>
    </div>
  );
}
