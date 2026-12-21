// The Scheduler's data: what /api/scheduler sends for a year (or a draft of
// it), kept current, and the names each page needs to show ids by.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { createContext, useCallback, useContext, useMemo, type ReactNode } from "react";
import { useSearchParams } from "react-router";
import { api } from "../../lib/api";

export type Block = { id: string; name: string; day: string };
export type Room = { id: string; name: string; capacity: number; features: string[]; unavailable: string[] };
export type Teacher = { id: string; name: string; email: string; host_id: string; max_sections: number; max_per_day: number;
  unavailable: string[]; prefer_free: string[]; home_room: string; note: string };
export type Course = { id: string; code: string; name: string; bb_code: string; term: string; sections: number; sections_max: number;
  capacity: number; min_size: number; teachers: { id: string; max: number }[]; blocks: string[]; prefer_blocks: string[]; needs: string[];
  rooms: string[]; spread: boolean; note: string };
export type Rule = { kind: "different_block" | "same_block"; courses: string[]; note: string };
export type Duty = { id: string; name: string; per_block: number; blocks: string[]; staff: string[]; max_per_person: number; room: string };
export type Request = { course: string; required: boolean; alternates: string[] };
export type Student = { id: string; name: string; first_name: string; last_name: string; email: string; host_id: string; grade: number;
  source: string; incoming: boolean; requests: Request[]; unavailable: string[]; note: string; canvas_id?: string };
export type Setup = {
  exists: boolean; blocks: Block[]; rooms: Room[]; teachers: Teacher[]; courses: Course[]; rules: Rule[]; duties: Duty[];
  pins: { course: string; section: number; block: string; teacher: string; room: string }[];
  templates: { grade: number; requests: Request[] }[];
  options: { time_limit: number; seniors_first: boolean; plan_statuses: string[] };
  export: any;
};
export type RunMeta = { id: string; name: string; at: string; by: string; space: string; version: string; status: string;
  stats: Stats; chosen: boolean; adjusted?: number };
export type Stats = { requests: number; met: number; alternates: number; unmet: number; unmet_required: number; required: number;
  students: number; students_complete: number; sections: number; average_size: number; seconds?: number };
export type Draft = { id: string; name: string; status: "open" | "merged" | "set_aside"; at: string; by: string; base?: string; merged_at?: string };
export type Payload = {
  year: string; years: string[]; next_year: string; setup: Setup; students: Student[]; runs: RunMeta[];
  issues: { level: string; text: string }[]; demand: { course: string; first: number; alternate: number; seats: number; seats_max: number }[];
  fields: Record<string, Record<string, string>>; bb_layouts: Record<string, { name: string; kind: string; columns: [string, string][] }>;
  max_time: number; has_previous: boolean; blackbaud: boolean; draft: Draft | null; drafts: Draft[]; head: any;
};

export const TERMS: Record<string, string> = { Y: "Full year", S1: "Semester 1", S2: "Semester 2" };
export const TERM_HALVES: Record<string, number[]> = { Y: [0, 1], S1: [0], S2: [1] };
export const overlap = (a: string, b: string) => (TERM_HALVES[a] || [0, 1]).some((h) => (TERM_HALVES[b] || [0, 1]).includes(h));

type Ctx = {
  D: Payload;
  year: string;
  draft: string;
  /** "?year=…&draft=…" for links that keep where you are. */
  qs: string;
  locked: boolean;
  names: { course: (id: string) => string; code: (id: string) => string; teacher: (id: string) => string; block: (id: string) => string; room: (id: string) => string };
  /** POST with the year and draft, putting a returned payload in place. */
  send: <T = any>(path: string, body?: Record<string, unknown>) => Promise<T>;
  refresh: () => Promise<void>;
  setWhere: (year: string, draft: string) => void;
};

const SchedCtx = createContext<Ctx | null>(null);
export function useSched() {
  const c = useContext(SchedCtx);
  if (!c) throw new Error("useSched outside the Scheduler");
  return c;
}

const byId = <T extends { id: string }>(list: T[]) => Object.fromEntries(list.map((x) => [x.id, x])) as Record<string, T>;

export function SchedProvider({ children, fallback, error }: { children: ReactNode; fallback: ReactNode; error: (e: Error) => ReactNode }) {
  const [params, setParams] = useSearchParams();
  const year = params.get("year") || "";
  const draft = params.get("draft") || "";
  const qc = useQueryClient();
  const path = "/api/scheduler" + (year ? `?year=${encodeURIComponent(year)}${draft ? `&draft=${encodeURIComponent(draft)}` : ""}` : "");
  const q = useQuery<Payload>({ queryKey: [path], refetchInterval: 120_000 });

  const D = q.data;
  const value = useMemo<Ctx | null>(() => {
    if (!D) return null;
    const c = byId(D.setup.courses), t = byId(D.setup.teachers), b = byId(D.setup.blocks), r = byId(D.setup.rooms);
    const realDraft = D.draft ? D.draft.id : "";
    const qs = `?year=${encodeURIComponent(D.year)}${realDraft ? `&draft=${encodeURIComponent(realDraft)}` : ""}`;
    return {
      D, year: D.year, draft: realDraft, qs, locked: !!D.draft && D.draft.status !== "open",
      names: {
        course: (id) => c[id]?.name || id, code: (id) => c[id]?.code || id, teacher: (id) => t[id]?.name || id,
        block: (id) => b[id]?.name || id, room: (id) => r[id]?.name || id,
      },
      send: async (p, body) => {
        const out = await api(p, { year: D.year, draft: realDraft, ...(body || {}) });
        if (out && (out as any).setup) qc.setQueryData([path], { ...D, ...(out as any) });
        else qc.invalidateQueries({ queryKey: [path] });
        return out;
      },
      refresh: async () => { await qc.invalidateQueries({ queryKey: [path] }); },
      setWhere: () => {},
    };
  }, [D, qc, path]);

  const setWhere = useCallback((y: string, d: string) => {
    setParams((p) => { const n = new URLSearchParams(p); n.set("year", y); if (d) n.set("draft", d); else n.delete("draft"); n.delete("panel"); return n; });
  }, [setParams]);

  if (q.error && !D) return <>{error(q.error as Error)}</>;
  if (!value) return <>{fallback}</>;
  return <SchedCtx.Provider value={{ ...value, setWhere }}>{children}</SchedCtx.Provider>;
}
