// Page addresses without reloads. Screens use short addresses (/p/SYS, /t/SYS-12); in the
// browser they sit under /docket, which only this file and api.ts know.
import { type AnchorHTMLAttributes, type MouseEvent, useSyncExternalStore } from "react";
import { BASE } from "./api";

/** The address in the browser for a screen's address. */
export const href = (to: string) => BASE + (to === "/" ? "" : to);
/** The screen's address, from the browser's. */
export const currentPath = () => location.pathname.slice(BASE.length).replace(/\/+$/, "") || "/";

export interface Place {
  path: string;
  /** The page's query. With a task panel open, the query of the page behind it. */
  query: URLSearchParams;
  /** The page a task panel opened over, if it opened from inside the app. */
  background: string | null;
}

const subs = new Set<() => void>();
let current = read();

function read(): Place {
  const state = (history.state || {}) as { background?: string };
  const background = state.background ?? null;
  const behind = currentPath().startsWith("/t/") && background ? background.split("?")[1] || "" : location.search;
  return { path: currentPath(), query: new URLSearchParams(behind), background };
}

function changed() {
  current = read();
  subs.forEach((fn) => fn());
}

window.addEventListener("popstate", changed);

export function navigate(to: string, opts: { replace?: boolean; background?: string | null } = {}) {
  const state = opts.background ? { background: opts.background } : {};
  if (opts.replace) history.replaceState(state, "", href(to));
  else history.pushState(state, "", href(to));
  changed();
  if (!opts.background && !opts.replace) window.scrollTo(0, 0);
}

/** Open a task in the side panel over the page you're on. */
export function openTask(key: string) {
  const here = current.path.startsWith("/t/") ? current.background || "/" : current.path + location.search;
  navigate("/t/" + key, { background: here });
}

export function here(): string {
  return currentPath() + location.search;
}

/** Change the page's query (filters, tabs) in place. With a task panel open, the page behind it. */
export function setQuery(changes: Record<string, string | null>) {
  const q = new URLSearchParams(current.query);
  for (const [k, v] of Object.entries(changes)) {
    if (v === null || v === "") q.delete(k);
    else q.set(k, v);
  }
  const s = q.toString();
  if (current.path.startsWith("/t/") && current.background) {
    navigate(currentPath(), { replace: true, background: current.background.split("?")[0] + (s ? "?" + s : "") });
  } else {
    navigate(currentPath() + (s ? "?" + s : ""), { replace: true, background: current.background });
  }
}

export function usePlace(): Place {
  return useSyncExternalStore(
    (fn) => {
      subs.add(fn);
      return () => subs.delete(fn);
    },
    () => current,
  );
}

function plainClick(e: MouseEvent) {
  return e.button === 0 && !e.metaKey && !e.ctrlKey && !e.shiftKey && !e.altKey;
}

export function Link({ to, onClick, ...rest }: { to: string } & AnchorHTMLAttributes<HTMLAnchorElement>) {
  return (
    <a
      href={href(to)}
      onClick={(e) => {
        onClick?.(e);
        if (e.defaultPrevented || !plainClick(e)) return;
        e.preventDefault();
        navigate(to);
      }}
      {...rest}
    />
  );
}

export function TaskLink({ taskKey, onClick, ...rest }: { taskKey: string } & AnchorHTMLAttributes<HTMLAnchorElement>) {
  return (
    <a
      href={href("/t/" + taskKey)}
      onClick={(e) => {
        onClick?.(e);
        if (e.defaultPrevented || !plainClick(e)) return;
        e.preventDefault();
        openTask(taskKey);
      }}
      {...rest}
    />
  );
}
