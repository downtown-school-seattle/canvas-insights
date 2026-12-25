import { Kbd } from "@/components/ui/basics";
import { Dialog, DialogHeader, DialogTitle } from "@/components/ui/dialog";

const KEYS: [string[], string][] = [
  [["Ctrl", "K"], "Search and jump anywhere"], [["/"], "Search"], [["Tab", "Q"], "Create a task"],
  [["N"], "Add a task on this page"], [["G", "H"], "Go to Home"], [["G", "M"], "Go to My tasks"], [["G", "I"], "Go to Inbox"],
  [["Esc"], "Close the task pane or a menu"], [["Ctrl", "Enter"], "Send a comment"], [["Shift", "Click"], "Select several tasks"],
  [["←", "→"], "On a timeline bar: move it a day"], [["?"], "Show these shortcuts"],
];

export function Shortcuts({ open, onClose }: { open: boolean; onClose: () => void }) {
  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()} label="Keyboard shortcuts">
      <DialogHeader><DialogTitle>Keyboard shortcuts</DialogTitle></DialogHeader>
      <dl className="grid gap-y-2.5 text-sm">
        {KEYS.map(([keys, what]) => (
          <div key={what} className="flex items-center justify-between gap-4">
            <dt className="text-muted-foreground">{what}</dt>
            <dd className="flex gap-1">{keys.map((k) => <Kbd key={k}>{k}</Kbd>)}</dd>
          </div>
        ))}
      </dl>
    </Dialog>
  );
}
