// Toasts: a line at the bottom saying what just happened, with Undo when it
// can be undone. Usable from anywhere: toast("Saved."), toast(msg, {undo}).

import { useEffect, useState } from "react";

type Toast = { id: number; text: string; kind?: "error" | "ok"; undo?: () => void; action?: { label: string; run: () => void } };
type Opts = { kind?: "error" | "ok"; undo?: () => void; action?: { label: string; run: () => void } };

let next = 1;
let items: Toast[] = [];
const subs = new Set<(t: Toast[]) => void>();
const emit = () => subs.forEach((fn) => fn(items));

export function toast(text: string, opts: Opts = {}) {
  const t: Toast = { id: next++, text, ...opts };
  items = [...items.slice(-2), t];
  emit();
  const ms = opts.undo || opts.action ? 8000 : opts.kind === "error" ? 6500 : 2800;
  setTimeout(() => dismiss(t.id), ms);
  return t.id;
}
export function dismiss(id: number) {
  items = items.filter((t) => t.id !== id);
  emit();
}

export function Toaster() {
  const [list, setList] = useState<Toast[]>(items);
  useEffect(() => {
    subs.add(setList);
    return () => { subs.delete(setList); };
  }, []);
  return (
    <div className="u-toasts" role="status" aria-live="polite">
      {list.map((t) => (
        <div key={t.id} className={"u-toast" + (t.kind === "error" ? " error" : "")}>
          <span>{t.text}</span>
          {t.undo ? <button type="button" onClick={() => { dismiss(t.id); t.undo!(); }}>Undo</button> : null}
          {t.action ? <button type="button" onClick={() => { dismiss(t.id); t.action!.run(); }}>{t.action.label}</button> : null}
          <button type="button" aria-label="Dismiss" onClick={() => dismiss(t.id)}>×</button>
        </div>
      ))}
    </div>
  );
}
