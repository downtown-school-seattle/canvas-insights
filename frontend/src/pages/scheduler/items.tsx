// Editing one thing in a list (a teacher, a course) in the side panel. The
// part is saved as a whole, with this one changed and the rest as they are
// on the server, so two people editing different teachers don't collide.

import { useEffect } from "react";
import { useDraft, useUnsavedGuard } from "../../lib/state";
import { useConfirm } from "../../ui/overlay";
import { toast } from "../../ui/toast";
import { useSaveParts } from "./common";
import { useSched } from "./data";

export function useItemEditor<T extends { id: string; name: string }>(part: "teachers" | "courses", list: T[], id: string, blank: () => T,
  onSaved: (newId: string) => void, onRemoved: () => void) {
  const { D } = useSched();
  const isNew = id === "new";
  const source = isNew ? null : list.find((x) => x.id === id) || null;
  const ed = useDraft<T>(source || blank());
  const { save, saving, error, setError } = useSaveParts();
  const confirm = useConfirm();
  useUnsavedGuard(ed.dirty);
  // A different item opened: start from it.
  useEffect(() => { ed.setDraft(JSON.parse(JSON.stringify(source || blank()))); setError(""); }, [id]); // eslint-disable-line react-hooks/exhaustive-deps

  const doSave = async () => {
    const current = (D.setup[part] as unknown as T[]);
    const next = isNew ? [...current, ed.draft] : current.map((x) => (x.id === id ? ed.draft : x));
    const ok = await save({ [part]: next }, `Saved ${ed.draft.name || "it"}.`);
    if (ok && isNew) {
      // The server gives a new one its id (from its name): find it.
      onSaved("");
    }
    return ok;
  };
  const remove = async () => {
    if (isNew) { onRemoved(); return; }
    if (!(await confirm({ title: `Remove ${ed.draft.name || "this"}?`, body: "It comes out of this year's setup. Every save keeps a version, so this can be undone on Versions.", yes: "Remove", danger: true }))) return;
    const current = (D.setup[part] as unknown as T[]);
    const ok = await save({ [part]: current.filter((x) => x.id !== id) }, `Removed ${ed.draft.name}.`);
    if (ok) onRemoved();
  };
  return { ...ed, isNew, missing: !isNew && !source, save: doSave, saving, error, remove, notify: toast };
}
