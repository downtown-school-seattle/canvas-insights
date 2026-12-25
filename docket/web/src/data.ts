// A small cache of API answers: screens ask with useData(path), get the cached answer
// at once if there is one, and refresh in the background. After a change, refresh()
// reloads whatever is on screen, so every view stays in step without page reloads.
import { useCallback, useEffect, useSyncExternalStore } from "react";
import { ApiError, get } from "./api";

interface Entry {
  data?: unknown;
  error?: ApiError;
  loading: boolean;
  promise?: Promise<void>;
  users: number;
  version: number;
}

const cache = new Map<string, Entry>();
const subs = new Set<() => void>();
let tick = 0;

function notify() {
  tick++;
  subs.forEach((fn) => fn());
}

function entry(path: string): Entry {
  let e = cache.get(path);
  if (!e) {
    e = { loading: false, users: 0, version: 0 };
    cache.set(path, e);
  }
  return e;
}

export function load(path: string): Promise<void> {
  const e = entry(path);
  if (e.promise) return e.promise;
  e.loading = true;
  const version = ++e.version;
  notify();
  e.promise = get<unknown>(path)
    .then((data) => {
      if (version !== e.version) return;
      e.data = data;
      e.error = undefined;
    })
    .catch((err: ApiError) => {
      if (version !== e.version) return;
      e.error = err;
    })
    .finally(() => {
      e.loading = false;
      e.promise = undefined;
      notify();
    });
  return e.promise;
}

/** Put an answer in the cache directly (a change returned the new state). */
export function setData(path: string, data: unknown) {
  const e = entry(path);
  e.version++;
  e.promise = undefined;
  e.data = data;
  e.error = undefined;
  e.loading = false;
  notify();
}

/** Change a cached answer in place, for instant feedback before the server replies. */
export function mutate<T>(path: string, change: (old: T) => T) {
  const e = cache.get(path);
  if (!e || e.data === undefined) return;
  e.data = change(e.data as T);
  notify();
}

export function cached<T>(path: string): T | undefined {
  return cache.get(path)?.data as T | undefined;
}

/** Reload what's on screen (or only the paths starting with one of the prefixes); forget the rest. */
export function refresh(...prefixes: string[]) {
  for (const [path, e] of cache) {
    if (prefixes.length && !prefixes.some((p) => path.startsWith(p))) continue;
    if (e.users > 0) {
      e.promise = undefined;
      void load(path);
    } else {
      cache.delete(path);
    }
  }
}

export function useData<T>(path: string | null) {
  useSyncExternalStore(
    (fn) => {
      subs.add(fn);
      return () => subs.delete(fn);
    },
    () => tick,
  );
  useEffect(() => {
    if (!path) return;
    const e = entry(path);
    e.users++;
    if (e.data === undefined || !e.loading) void load(path);
    return () => {
      e.users--;
    };
  }, [path]);
  const e = path ? cache.get(path) : undefined;
  const reload = useCallback(() => (path ? load(path) : Promise.resolve()), [path]);
  return {
    data: e?.data as T | undefined,
    error: e?.data === undefined ? e?.error : undefined,
    loading: !!e?.loading,
    reload,
  };
}

// Refresh what's on screen when someone comes back to the tab, as Asana and Jira do.
if (typeof document !== "undefined") {
  let hiddenAt = 0;
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) hiddenAt = Date.now();
    else if (Date.now() - hiddenAt > 30_000) refresh();
  });
}

/** Change every cached answer at once (to show a change everywhere before the server replies). */
export function mutateEverywhere(change: (data: unknown) => unknown) {
  let any = false;
  for (const e of cache.values()) {
    if (e.data === undefined) continue;
    const next = change(e.data);
    if (next !== e.data) { e.data = next; any = true; }
  }
  if (any) notify();
}
