// Find a file in your Google Drive and attach it to a task. Docket asks Google for file
// names and links only (never contents), through the server, as the person signed in.
import { HardDriveIcon, LockIcon } from "lucide-react";
import { useEffect, useState } from "react";
import { taskAction } from "@/actions";
import { get } from "@/api";
import { connectGoogle } from "@/google";
import { ago } from "@/dates";
import { useNames } from "@/names";
import { Spinner, useMe } from "@/components/common";
import { fileIcon, fileKind } from "@/components/files";
import { Button } from "@/components/ui/button";
import { Command, CommandEmpty, CommandInput, CommandItem, CommandList } from "@/components/ui/command";
import { Dialog } from "@/components/ui/dialog";

type DriveFile = { id: string; name: string; mime: string; modified: string | null; shared: boolean; owner: string };

export function DriveSearch({ taskKey, open, onClose }: { taskKey: string; open: boolean; onClose: () => void }) {
  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()} label="Attach from Google Drive" className="mt-[12vh] mb-auto max-w-xl overflow-hidden">
      <Body taskKey={taskKey} onClose={onClose} />
    </Dialog>
  );
}

function Body({ taskKey, onClose }: { taskKey: string; onClose: () => void }) {
  const me = useMe();
  const name = useNames();
  const [q, setQ] = useState("");
  const [files, setFiles] = useState<DriveFile[] | null>(null);
  const [allowed, setAllowed] = useState(me.google.search);
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState("");

  useEffect(() => {
    if (!allowed) return;
    let stale = false;
    setFiles(null);
    const t = window.setTimeout(() => {
      get<{ can_search: boolean; files: DriveFile[] }>(`/tasks/${taskKey}/drive?q=` + encodeURIComponent(q.trim()))
        .then((r) => { if (stale) return; setAllowed(r.can_search); setFiles(r.files); setProblem(""); })
        .catch((e: Error) => { if (!stale) { setFiles([]); setProblem(e.message); } });
    }, q ? 250 : 0);
    return () => { stale = true; window.clearTimeout(t); };
  }, [q, taskKey, allowed]);

  if (!allowed) {
    return (
      <div className="flex flex-col items-center gap-3 px-4 py-6 text-center">
        <span className="flex size-10 items-center justify-center rounded-full bg-muted"><HardDriveIcon className="size-5 text-muted-foreground" /></span>
        <h2 className="text-base font-semibold">Search your Google Drive</h2>
        <p className="max-w-sm text-[13px] text-muted-foreground">
          {me.google.connected
            ? "Connect Google again and tick “See information about your Google Drive files”. Docket only sees file names and links, never what's inside."
            : "Connect your Google account so you can find Docs, Sheets and other files to attach. Docket only sees file names and links, never what's inside."}
        </p>
        <div className="flex gap-2">
          <Button variant="ghost" size="sm" onClick={onClose}>Not now</Button>
          <Button size="sm" data-autofocus="" onClick={connectGoogle}>Connect Google</Button>
        </div>
      </div>
    );
  }

  const attach = async (f: DriveFile) => {
    setBusy(f.id);
    const done = await taskAction(taskKey, "/drive", { file_id: f.id });
    setBusy("");
    if (done) onClose();
  };

  return (
    <div className="-m-5">
      <Command shouldFilter={false} className="rounded-xl">
        <CommandInput value={q} onValueChange={setQ} placeholder="Search your Google Drive…" autoFocus />
        <CommandList className="max-h-[min(60vh,420px)]">
          {files === null ? (
            <div className="flex items-center justify-center gap-2 py-8 text-[13px] text-muted-foreground"><Spinner />Searching Drive…</div>
          ) : (
            <>
              <CommandEmpty>{problem || (q.trim() ? `No files called “${q.trim()}”.` : "No recent files.")}</CommandEmpty>
              {!q.trim() && files.length > 0 && <p className="px-3 pt-2 pb-1 text-xs font-medium text-muted-foreground">Recently opened</p>}
              {files.map((f) => (
                <CommandItem key={f.id} value={f.id} onSelect={() => void attach(f)} disabled={!!busy} className="gap-3 py-2">
                  <span className="flex size-8 shrink-0 items-center justify-center rounded-md bg-muted [&_svg]:size-4">{fileIcon("", f.mime)}</span>
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-[13px] font-medium">{f.name}</span>
                    <span className="block truncate text-xs text-muted-foreground">
                      {[fileKind(f.mime), f.modified && "edited " + ago(f.modified), f.owner && f.owner !== me.me ? name(f.owner).name : ""].filter(Boolean).join(" · ")}
                    </span>
                  </span>
                  {busy === f.id ? <Spinner /> : !f.shared && (
                    <span className="flex shrink-0 items-center gap-1 text-xs text-muted-foreground"><LockIcon className="size-3" />Only you</span>
                  )}
                </CommandItem>
              ))}
            </>
          )}
        </CommandList>
      </Command>
      <p className="border-t px-3 py-2 text-xs text-muted-foreground">
        Attaching doesn't change who can open a file. Share it in Google Drive if others need it.
      </p>
    </div>
  );
}
