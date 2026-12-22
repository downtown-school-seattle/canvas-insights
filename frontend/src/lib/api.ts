// Talking to Insights: the same rules as the classic pages (common.js api()):
// JSON in and out, the CSRF token on every change, and a signed-out person
// sent to Canvas to sign in again, coming back where they were.

import { QueryClient } from "@tanstack/react-query";
import { boot } from "./boot";

export class ApiError extends Error {
  status: number;
  data: Record<string, unknown>;
  constructor(message: string, status: number, data: Record<string, unknown>) {
    super(message);
    this.status = status;
    this.data = data;
  }
}

const SPOT = "insights:spot";

let inFlight = 0;
const listeners = new Set<(n: number) => void>();
export function changesInFlight() {
  return inFlight;
}
export function onInFlight(fn: (n: number) => void) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}
function bump(d: number) {
  inFlight += d;
  listeners.forEach((fn) => fn(inFlight));
}

// Leaving while a change is on its way asks first.
if (typeof window !== "undefined") {
  window.addEventListener("beforeunload", (e) => {
    if (inFlight > 0) {
      e.preventDefault();
      e.returnValue = "";
    }
  });
}

export type ApiOpts = { keepalive?: boolean; signal?: AbortSignal };

/** Resolves when the browser is online again (at once if it is). */
function online(): Promise<void> {
  if (typeof navigator === "undefined" || navigator.onLine !== false) return Promise.resolve();
  return new Promise((ok) => window.addEventListener("online", () => ok(), { once: true }));
}

// What everyone sees in more than one place: after any change, these refresh
// too, so the badge, Home and the inbox agree with what was just done.
const EVERYWHERE = ["/api/home", "/api/inbox", "/api/year"];

export async function api<T = any>(path: string, body?: unknown, opts: ApiOpts = {}): Promise<T> {
  // A change made while offline waits for the connection, since it never left this browser.
  if (body !== undefined) await online();
  const init: RequestInit = { credentials: "same-origin", headers: {}, keepalive: !!opts.keepalive, signal: opts.signal };
  const changing = body !== undefined;
  if (changing) {
    init.method = "POST";
    (init.headers as Record<string, string>)["Content-Type"] = "application/json";
    (init.headers as Record<string, string>)["X-CSRF-Token"] = boot().csrf;
    init.body = JSON.stringify(body);
    bump(1);
  }
  let resp: Response;
  try {
    resp = await fetch(path, init);
  } catch (e) {
    if (changing) bump(-1);
    if ((e as Error).name === "AbortError") throw e;
    throw new ApiError("Couldn't reach Insights. Check your connection and try again.", 0, {});
  }
  if (changing) bump(-1);
  let out: any = {};
  try {
    out = await resp.json();
  } catch {
    /* not JSON */
  }
  if (resp.status === 401 && out.reauth_url) {
    try {
      sessionStorage.setItem(SPOT, JSON.stringify({ url: location.pathname + location.search + location.hash, y: Math.round(scrollY), reauth: true, at: Date.now() }));
    } catch {
      /* blocked */
    }
    location.assign(out.reauth_url);
    throw new ApiError("Signing you in to Canvas again…", 401, out);
  }
  if (!resp.ok) throw new ApiError(out.message || `Something went wrong (HTTP ${resp.status}).`, resp.status, out);
  if (changing && !opts.keepalive) setTimeout(() => queryClient.invalidateQueries({ predicate: (q) => EVERYWHERE.some((k) => String(q.queryKey[0]).startsWith(k)) }), 0);
  return out as T;
}

/** Pages keep themselves current: a quiet refetch while the tab is in use,
 * and straight away when someone comes back to it. Changes made here update
 * what's shown immediately (see useAction). */
export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 30_000,
      gcTime: 10 * 60_000,
      refetchOnWindowFocus: true,
      retry: (n, e) => n < 1 && !(e instanceof ApiError && e.status >= 400 && e.status < 500),
      queryFn: ({ queryKey, signal }) => api(String(queryKey[0]), undefined, { signal }),
    },
  },
});
