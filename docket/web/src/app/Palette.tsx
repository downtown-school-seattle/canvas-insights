// Ctrl K or /: find any task, project or page and jump to it.
import { ArrowRightIcon, SearchIcon } from "lucide-react";
import { useEffect, useState } from "react";
import { get } from "@/api";
import { navigate, openTask } from "@/router";
import type { Project, Task } from "@/types";
import { ProjectIcon, StatusDot, useMe } from "@/components/common";
import { Command, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList } from "@/components/ui/command";
import { Dialog } from "@/components/ui/dialog";

export function Palette({ open, onClose }: { open: boolean; onClose: () => void }) {
  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()} label="Search" className="mt-[12vh] mb-auto max-w-xl overflow-hidden">
      <Body onClose={onClose} />
    </Dialog>
  );
}

function Body({ onClose }: { onClose: () => void }) {
  const me = useMe();
  const [q, setQ] = useState("");
  const [found, setFound] = useState<{ tasks: Task[]; projects: Project[] } | null>(null);
  useEffect(() => {
    const needle = q.trim();
    if (needle.length < 2) { setFound(null); return; }
    let stale = false;
    const t = window.setTimeout(() => {
      get<{ tasks: Task[]; projects: Project[] }>("/search?q=" + encodeURIComponent(needle)).then((f) => { if (!stale) setFound(f); }).catch(() => {});
    }, 120);
    return () => { stale = true; window.clearTimeout(t); };
  }, [q]);
  const go = (fn: () => void) => { onClose(); fn(); };
  const pages: [string, string][] = [["Home", "/"], ["My tasks", "/my-tasks"], ["Inbox", "/inbox"],
    ...(me.guest ? [] : [["Goals", "/goals"], ["Workload", "/people"]] as [string, string][]), ["Settings", "/settings"]];
  const projects = found ? found.projects : me.projects.filter((p) => !p.archived).slice(0, 6);
  return (
    <div className="-m-5">
      <Command shouldFilter={!found} className="rounded-xl">
        <CommandInput value={q} onValueChange={setQ} placeholder="Search tasks, projects and pages…" autoFocus
          onKeyDown={(e) => { if (e.key === "Enter" && found && !found.tasks.length && !found.projects.length && q.trim()) go(() => navigate("/search?q=" + encodeURIComponent(q.trim()))); }} />
        <CommandList className="max-h-[min(60vh,420px)]">
          <CommandEmpty>Nothing found.</CommandEmpty>
          {found && found.tasks.length > 0 && (
            <CommandGroup heading="Tasks">
              {found.tasks.slice(0, 8).map((t) => (
                <CommandItem key={t.key} value={t.key + " " + t.title} onSelect={() => go(() => openTask(t.key))}>
                  <StatusDot status={t.status} /><span className="truncate">{t.title}</span>
                  <span className="ml-auto shrink-0 font-mono text-[11px] text-muted-foreground">{t.key}</span>
                </CommandItem>
              ))}
            </CommandGroup>
          )}
          {projects.length > 0 && (
            <CommandGroup heading="Projects">
              {projects.map((p) => (
                <CommandItem key={p.key} value={"project " + p.name + " " + p.key} onSelect={() => go(() => navigate("/p/" + p.key))}>
                  <ProjectIcon code={p.key} size="xs" /><span className="truncate">{p.name}</span>
                  <span className="ml-auto shrink-0 text-xs text-muted-foreground">{p.team?.name}</span>
                </CommandItem>
              ))}
            </CommandGroup>
          )}
          {!found && (
            <CommandGroup heading="Go to">
              {pages.map(([label, to]) => (
                <CommandItem key={to} value={"go " + label} onSelect={() => go(() => navigate(to))}><ArrowRightIcon />{label}</CommandItem>
              ))}
            </CommandGroup>
          )}
          {found && q.trim() && (
            <CommandGroup>
              <CommandItem value={"all results " + q} onSelect={() => go(() => navigate("/search?q=" + encodeURIComponent(q.trim())))}>
                <SearchIcon />See all results for “{q.trim()}”
              </CommandItem>
            </CommandGroup>
          )}
        </CommandList>
      </Command>
    </div>
  );
}
