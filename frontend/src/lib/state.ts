// State that outlives a click: what someone typed in a find box, how they
// sorted a table, which panel was open, and edits not saved yet.

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useBlocker } from "react-router";
import { boot } from "./boot";
import { useConfirm } from "../ui/overlay";

const key = (k: string) => `insights:${boot().user.id}:ui:${k}`;

/** useState kept for the tab (sessionStorage), so coming back to a page
 * finds it as it was left. */
export function useStored<T>(name: string, initial: T): [T, (v: T) => void] {
  const [v, setV] = useState<T>(() => {
    try {
      const raw = sessionStorage.getItem(key(name));
      return raw === null ? initial : (JSON.parse(raw) as T);
    } catch {
      return initial;
    }
  });
  const set = useCallback((next: T) => {
    setV(next);
    try {
      if (next === initial || next === null || next === "") sessionStorage.removeItem(key(name));
      else sessionStorage.setItem(key(name), JSON.stringify(next));
    } catch {
      /* full or blocked */
    }
    // initial is a constant for each caller
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [name]);
  return [v, set];
}

const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);
const copy = <T,>(x: T): T => (x === undefined ? x : JSON.parse(JSON.stringify(x)));

/** Edit a copy of what the server sent. `dirty` says whether it differs;
 * a fresh copy from the server replaces the draft only while nothing has
 * been changed (so a page refreshing itself never throws away typing). */
export function useDraft<T>(source: T) {
  const [draft, setDraft] = useState<T>(() => copy(source));
  const base = useRef<T>(copy(source));
  const dirty = useMemo(() => !same(draft, base.current), [draft]);
  useEffect(() => {
    if (same(source, base.current)) return;
    if (!dirty) setDraft(copy(source));
    base.current = copy(source);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [source]);
  const reset = useCallback(() => setDraft(copy(base.current)), []);
  /** Change part of the draft in place: update(d => { d.name = "x" }). */
  const update = useCallback((fn: (d: T) => void) => setDraft((d) => { const n = copy(d); fn(n); return n; }), []);
  return { draft, setDraft, update, dirty, reset };
}

/** Leaving with unsaved changes asks first: another page in Insights, and
 * closing or reloading the tab. */
export function useUnsavedGuard(dirty: boolean, message = "You have changes that aren't saved. Leave without saving them?") {
  const confirm = useConfirm();
  const blocker = useBlocker(({ currentLocation, nextLocation }) => dirty && currentLocation.pathname !== nextLocation.pathname);
  useEffect(() => {
    if (blocker.state !== "blocked") return;
    confirm({ title: "Leave without saving?", body: message, yes: "Leave", no: "Stay", danger: true })
      .then((go) => (go ? blocker.proceed() : blocker.reset()));
  }, [blocker, message, confirm]);
  useEffect(() => {
    if (!dirty) return;
    const h = (e: BeforeUnloadEvent) => { e.preventDefault(); e.returnValue = ""; };
    window.addEventListener("beforeunload", h);
    return () => window.removeEventListener("beforeunload", h);
  }, [dirty]);
}
