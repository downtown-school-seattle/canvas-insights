// The save bar: appears once something's changed, says so, and saves it
// (or Ctrl/⌘ S does). Discard puts everything back.

import { useEffect } from "react";
import { Button } from "./basics";

export function SaveBar({ dirty, saving, error, onSave, onDiscard, what = "changes", label = "Save" }: {
  dirty: boolean; saving?: boolean; error?: string; onSave: () => void; onDiscard: () => void; what?: string; label?: string;
}) {
  useEffect(() => {
    if (!dirty) return;
    const h = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") { e.preventDefault(); if (!saving) onSave(); }
    };
    document.addEventListener("keydown", h);
    return () => document.removeEventListener("keydown", h);
  }, [dirty, saving, onSave]);
  if (!dirty && !error) return null;
  return (
    <div className="u-savebar" role="region" aria-label="Unsaved changes">
      <span className="u-grow">{error ? <span className="u-err" role="alert">{error}</span> : <>Unsaved {what}</>}</span>
      <Button variant="quiet" onClick={onDiscard} disabled={saving}>Discard</Button>
      <Button variant="primary" onClick={onSave} busy={saving ? "Saving…" : false}>{label} <kbd className="u-kbd" aria-hidden="true">Ctrl S</kbd></Button>
    </div>
  );
}
