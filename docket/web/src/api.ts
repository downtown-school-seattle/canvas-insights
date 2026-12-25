// Every call to the server goes through here. Changes are sent as JSON (the server
// refuses anything else), and the browser adds the Origin header the server checks.
import type { Names } from "./types";
import { addNames } from "./names";

/** Where Docket lives inside Insights. */
export const BASE = "/docket";
// From the page itself; the server refuses changes without it, so another site can't make them as you.
const CSRF = document.getElementById("root")?.dataset.csrf || "";

export class ApiError extends Error {
  status: number;
  code: string;
  constructor(message: string, status: number, code = "") {
    super(message);
    this.status = status;
    this.code = code;
  }
}

// Answers that mean nothing in Docket will work for this person right now.
const BLOCKED = new Set(["not_added", "staff_only", "off", "not_ready", "no_email"]);

type Method = "GET" | "POST" | "PATCH" | "PUT" | "DELETE";

const listeners = new Set<(e: ApiError) => void>();
/** Hear about answers that affect the whole app (not on Docket, signed out). */
export function onApiProblem(fn: (e: ApiError) => void) {
  listeners.add(fn);
  return () => {
    listeners.delete(fn);
  };
}

export async function call<T>(method: Method, path: string, body?: unknown): Promise<T> {
  let response: Response;
  try {
    response = await fetch(BASE + "/api" + path, {
      method,
      credentials: "same-origin",
      cache: "no-store",
      // Every change goes as JSON, even a delete: the server refuses changes sent any other way.
      headers: method === "GET" ? { Accept: "application/json" } : { Accept: "application/json", "Content-Type": "application/json", "X-CSRF-Token": CSRF },
      body: method === "GET" ? undefined : JSON.stringify(body ?? {}),
      redirect: "manual",
    });
  } catch {
    throw new ApiError("Can't reach Docket. Check your connection and try again.", 0, "offline");
  }
  if (response.type === "opaqueredirect" || response.status === 401) {
    const e = new ApiError("Your sign-in has run out. Open Docket again from the left-hand menu in Canvas.", 401, "signed_out");
    listeners.forEach((fn) => fn(e));
    throw e;
  }
  let data: any = null;
  try {
    data = await response.json();
  } catch {
    data = null;
  }
  if (!response.ok) {
    const e = new ApiError((data && data.error) || "Something went wrong. Try again.", response.status, (data && data.code) || "");
    if (BLOCKED.has(e.code)) listeners.forEach((fn) => fn(e));
    throw e;
  }
  if (data && data.names) addNames(data.names as Names);
  return data as T;
}

/** Send a file (the one change that isn't JSON). The header is one only this app's pages
 * can add, which the server requires along with its same-origin check. */
export async function upload<T>(path: string, file: File): Promise<T> {
  const form = new FormData();
  form.append("file", file);
  let response: Response;
  try {
    response = await fetch(BASE + "/api" + path, { method: "POST", body: form, credentials: "same-origin", headers: { "X-CSRF-Token": CSRF, "X-Docket-Upload": "1" } });
  } catch {
    throw new ApiError("Can't reach Docket. Check your connection and try again.", 0, "offline");
  }
  const data = await response.json().catch(() => null);
  if (!response.ok) throw new ApiError((data && data.error) || "That file didn't upload. Try again.", response.status, (data && data.code) || "");
  if (data && data.names) addNames(data.names as Names);
  return data as T;
}

export const get = <T,>(path: string) => call<T>("GET", path);
export const post = <T,>(path: string, body: unknown = {}) => call<T>("POST", path, body);
export const patch = <T,>(path: string, body: unknown) => call<T>("PATCH", path, body);
export const put = <T,>(path: string, body: unknown) => call<T>("PUT", path, body);
export const del = <T,>(path: string) => call<T>("DELETE", path);

export const enc = encodeURIComponent;
