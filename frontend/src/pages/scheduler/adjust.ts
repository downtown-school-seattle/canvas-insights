// Adjusting a build by hand (schedule_adjust.py): what a move would do,
// worked out here as someone drags so the page can show it live, and the
// moves themselves, saved one at a time with Undo and Redo.

import { useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useState } from "react";
import { api } from "../../lib/api";
import { dismiss, toast } from "../../ui/toast";
import { overlap, type Setup, type Student } from "./data";

export type Section = { id: string; course: string; code: string; name: string; n: number; term: string; block: string; teacher: string;
  teacher_name: string; room: string; room_name: string; students: string[]; capacity: number; size: number };
export type StudentResult = { sections: string[]; unmet: { course: string; required: boolean; reason: string }[]; alternates: { asked: string; got: string }[] };
export type Result = { status: string; message: string; sections: Section[]; students: Record<string, StudentResult>;
  duties: { duty: string; name: string; block: string; staff: string[]; staff_names: string[]; short: number }[]; warnings: string[]; stats: any; reasons?: string[] };
export type Run = { id: string; name: string; at: string; by: string; year: string; space: string; chosen: boolean; status: string;
  result: Result; students: Record<string, { name: string; grade: number }>; adjustments: { at: string; by: string; what: string }[]; original_stats: any | null };

export type Move = { section: string; block: string; room?: string } | { student: string; from: string; to: string };

export const secLabel = (s: Section) => `${s.name} ${s.n}`;

/** Moving a section to a block: refused (why), or who'd come out of it. */
export function checkSection(res: Result, setup: Setup, sec: Section, block: string): { bad?: string; lose: string[] } {
  if (block === sec.block) return { lose: [] };
  const course = setup.courses.find((c) => c.id === sec.course);
  const bname = setup.blocks.find((b) => b.id === block)?.name || block;
  if (course?.blocks?.length && !course.blocks.includes(block)) return { bad: `${course.name} can only meet in ${course.blocks.map((b) => setup.blocks.find((x) => x.id === b)?.name || b).join(", ")}.`, lose: [] };
  const t = setup.teachers.find((x) => x.id === sec.teacher);
  if (t?.unavailable.includes(block)) return { bad: `${t.name} can't teach in ${bname}.`, lose: [] };
  const clash = res.sections.find((o) => o.id !== sec.id && o.teacher === sec.teacher && o.block === block && overlap(o.term, sec.term));
  if (clash) return { bad: `${sec.teacher_name} teaches ${secLabel(clash)} in ${bname}.`, lose: [] };
  if (res.duties.some((d) => d.block === block && d.staff.includes(sec.teacher))) return { bad: `${sec.teacher_name} supervises in ${bname}.`, lose: [] };
  const byId = Object.fromEntries(res.sections.map((s) => [s.id, s]));
  const lose = sec.students.filter((sid) => (res.students[sid]?.sections || []).some((k) => k !== sec.id && byId[k] && byId[k].block === block && overlap(byId[k].term, sec.term)));
  return { lose };
}

/** Moving a student into a section (from another, or from nowhere). */
export function checkStudent(res: Result, students: Student[], sid: string, from: string, to: Section): { bad?: string; warn?: string } {
  const mine = res.students[sid]?.sections || [];
  if (mine.includes(to.id)) return { bad: "Already in it." };
  const byId = Object.fromEntries(res.sections.map((s) => [s.id, s]));
  const st = students.find((s) => s.id === sid);
  if (st?.unavailable?.includes(to.block)) return { bad: `Not available in that block.` };
  const same = mine.find((k) => k !== from && byId[k]?.course === to.course);
  if (same) return { bad: `Already in ${secLabel(byId[same])}.` };
  const clash = mine.find((k) => k !== from && byId[k] && byId[k].block === to.block && overlap(byId[k].term, to.term));
  if (clash) return { bad: `Has ${secLabel(byId[clash])} then.` };
  if (to.size >= to.capacity) return { warn: `Full: ${to.size + 1} for ${to.capacity} seats.` };
  return {};
}

type Step = { label: string; moves: Move[]; undo: Move[]; toast?: number };

/** Apply moves to a build, saved; with Undo and Redo (Ctrl Z, Ctrl Shift Z). */
export function useAdjust(run: Run, onSaved?: () => void) {
  const qc = useQueryClient();
  const [past, setPast] = useState<Step[]>([]);
  const [future, setFuture] = useState<Step[]>([]);
  const [busy, setBusy] = useState(false);
  const key = ["/api/scheduler/runs/" + encodeURIComponent(run.id)];

  const send = useCallback(async (moves: Move[]) => {
    const out = await api<{ run: Run; warnings: string[]; dropped: { student: string; section: string }[]; message: string }>(
      `/api/scheduler/runs/${encodeURIComponent(run.id)}/adjust`, { moves, save: true });
    qc.setQueryData(key, out.run);
    qc.invalidateQueries({ predicate: (q) => String(q.queryKey[0]).startsWith("/api/scheduler?") || q.queryKey[0] === "/api/scheduler" });
    onSaved?.();
    return out;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [run.id, qc, onSaved]);

  /** Do moves; `undo` builds the moves that put them back, from what the server said. */
  const apply = useCallback(async (label: string, moves: Move[], undo: (dropped: { student: string; section: string }[]) => Move[]) => {
    if (busy) return false;
    setBusy(true);
    try {
      const out = await send(moves);
      const step: Step = { label, moves, undo: undo(out.dropped || []) };
      setPast((p) => [...p.slice(-49), step]);
      setFuture([]);
      const warn = out.warnings?.length ? ` ${out.warnings.slice(0, 2).join(" ")}${out.warnings.length > 2 ? ` And ${out.warnings.length - 2} more.` : ""}` : "";
      step.toast = toast(`${out.message}${warn}`, { undo: () => { void undoLast(step); } });
      return true;
    } catch (e) {
      toast((e as Error).message, { kind: "error" });
      return false;
    } finally {
      setBusy(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [busy, send]);

  const undoLast = useCallback(async (step?: Step) => {
    const s = step || past[past.length - 1];
    if (!s) return;
    if (s.toast) dismiss(s.toast);
    setBusy(true);
    try {
      await send(s.undo);
      setPast((p) => p.filter((x) => x !== s));
      setFuture((f) => [...f, s]);
      toast(`Undid: ${s.label}.`);
    } catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setBusy(false); }
  }, [past, send]);

  const redo = useCallback(async () => {
    const s = future[future.length - 1];
    if (!s) return;
    setBusy(true);
    try {
      await send(s.moves);
      setFuture((f) => f.slice(0, -1));
      setPast((p) => [...p, s]);
      toast(`Redid: ${s.label}.`);
    } catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setBusy(false); }
  }, [future, send]);

  useEffect(() => {
    const h = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement).tagName;
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") { e.preventDefault(); if (e.shiftKey) void redo(); else void undoLast(); }
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "y") { e.preventDefault(); void redo(); }
    };
    document.addEventListener("keydown", h);
    return () => document.removeEventListener("keydown", h);
  }, [undoLast, redo]);

  return { apply, undo: () => undoLast(), redo, canUndo: past.length > 0, canRedo: future.length > 0, busy, lastLabel: past[past.length - 1]?.label, nextLabel: future[future.length - 1]?.label };
}

/** Moves for a section to another block, and its undo. */
export function moveSection(adj: ReturnType<typeof useAdjust>, sec: Section, block: string, bname: (id: string) => string) {
  return adj.apply(`${secLabel(sec)} to ${bname(block)}`, [{ section: sec.id, block }],
    (dropped) => [{ section: sec.id, block: sec.block, room: sec.room }, ...dropped.map((d) => ({ student: d.student, from: "", to: d.section }))]);
}

export function moveStudents(adj: ReturnType<typeof useAdjust>, sids: string[], from: string, to: string, label: string) {
  return adj.apply(label, sids.map((sid) => ({ student: sid, from, to })), () => sids.map((sid) => ({ student: sid, from: to, to: from })));
}
