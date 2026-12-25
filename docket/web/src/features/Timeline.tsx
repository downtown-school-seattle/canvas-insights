// The timeline: a bar per task from its start to its due date. Drag a bar to move it
// (tasks waiting on it move too), drag its ends to change its length. With the keyboard:
// focus a bar, then the arrow keys move it a day; with Shift they change its length.
import { ClockIcon, DiamondIcon } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { updateTask } from "@/actions";
import { useData } from "@/data";
import { addDays, daysBetween, long, monthDay } from "@/dates";
import { within } from "@/school";
import { cn as cx } from "@/lib/utils";
import { TaskLink, openTask } from "@/router";
import type { Task, Timeline } from "@/types";
import { AvatarStack, Empty, Problem, Spinner, StatusDot, useMe } from "@/components/common";
import { toast } from "@/components/toast";

interface Change { key: string; startShift: number; endShift: number }

export function TimelineView({ path, tasks, editable, tools }: { path: string; tasks?: Task[]; editable: boolean; tools?: React.ReactNode }) {
  const { school_dates } = useMe();
  const { data, error, reload } = useData<{ timeline: Timeline }>(path);
  const [dayW, setDayW] = useState(() => (window.innerWidth < 700 ? 22 : 30));
  const [change, setChange] = useState<Change | null>(null);
  const labelW = window.innerWidth < 768 ? 150 : 240;
  const scroller = useRef<HTMLDivElement>(null);
  const pending = useRef<{ key: string; timer: number; change: Change } | null>(null);
  const byKey = new Map((tasks || []).map((t) => [t.key, t]));

  // Start scrolled to a few days before today.
  const tl = data?.timeline;
  useEffect(() => {
    if (tl?.today != null && scroller.current) scroller.current.scrollLeft = Math.max(0, (tl.today - 7) * dayW);
  }, [tl?.begin]); // eslint-disable-line react-hooks/exhaustive-deps

  if (error) return <Problem error={error} retry={reload} />;
  if (!tl) return <Spinner />;
  const width = tl.days * dayW;
  const taskRows = tl.rows.filter((r) => r.kind !== "milestone");
  const marks = tl.rows.filter((r) => r.kind === "milestone");
  const school = within(school_dates, tl.begin, addDays(tl.begin, tl.days - 1)).map((s) => {
    const from = Math.max(0, daysBetween(tl.begin, s.start));
    return { ...s, at: from, span: Math.min(tl.days, daysBetween(tl.begin, s.end) + 1) - from };
  });

  const save = (c: Change) => {
    const row = tl.rows.find((r) => r.key === c.key);
    if (!row || (!c.startShift && !c.endShift)) return;
    const t = byKey.get(c.key);
    const start = addDays(row.start_iso!, c.startShift);
    const due = addDays(row.due_iso!, c.endShift);
    if (start > due) { toast("A task can't end before it starts.", "error"); return; }
    if (c.startShift === c.endShift) {
      // A move: keep a due-only task due-only. Tasks waiting on it move too.
      const body: Record<string, unknown> = { due, move: true };
      if (!t || t.start) body.start = start;
      void updateTask(c.key, body);
    } else {
      void updateTask(c.key, c.startShift ? { start, due: t?.due ? undefined : due } : (t && !t.start && t.due ? { start: row.start_iso, due } : { due }));
    }
  };

  const drag = (e: React.PointerEvent, key: string, mode: "move" | "start" | "end") => {
    if (!editable || e.button !== 0) return;
    e.preventDefault();
    e.stopPropagation();
    const sx = e.clientX;
    let moved = false;
    let c: Change = { key, startShift: 0, endShift: 0 };
    const move = (ev: PointerEvent) => {
      const d = Math.round((ev.clientX - sx) / dayW);
      if (Math.abs(ev.clientX - sx) > 4) moved = true;
      c = { key, startShift: mode === "end" ? 0 : d, endShift: mode === "start" ? 0 : d };
      setChange(c);
    };
    const up = () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      window.removeEventListener("pointercancel", up);
      setChange(null);
      if (moved) save(c);
      else if (mode === "move") openTask(key);
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
    window.addEventListener("pointercancel", up);
  };

  const nudge = (e: React.KeyboardEvent, key: string) => {
    if (e.key === "Enter" || e.key === " ") { e.preventDefault(); openTask(key); return; }
    if (!editable || (e.key !== "ArrowLeft" && e.key !== "ArrowRight")) return;
    e.preventDefault();
    const step = e.key === "ArrowRight" ? 1 : -1;
    const was = pending.current?.key === key ? pending.current.change : { key, startShift: 0, endShift: 0 };
    const next = e.shiftKey ? { ...was, endShift: was.endShift + step } : { key, startShift: was.startShift + step, endShift: was.endShift + step };
    if (pending.current) window.clearTimeout(pending.current.timer);
    const timer = window.setTimeout(() => { pending.current = null; setChange(null); save(next); }, 600);
    pending.current = { key, timer, change: next };
    setChange(next);
  };

  const BAR: Record<string, string> = {
    todo: "bg-muted border-border text-foreground border-l-muted-foreground/50",
    doing: "bg-primary border-primary text-primary-foreground",
    waiting: "bg-warning-soft border-warning/50 border-l-warning text-warning",
    done: "bg-success-soft border-success/40 border-l-success text-success",
  };
  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-3">
        <span className="text-xs text-muted-foreground">{editable ? "Drag a bar to move it (tasks waiting on it move too), or drag its ends to change the dates." : "Click a bar to open the task."}</span>
        <span className="ml-auto">{tools}</span>
        <div className="flex rounded-md bg-muted p-0.5 text-xs" role="group" aria-label="Zoom">
          {([["Months", 14], ["Weeks", 30], ["Days", 48]] as const).map(([l, w]) => (
            <button key={l} type="button" aria-pressed={dayW === w} onClick={() => setDayW(w)}
              className={cx("rounded px-2.5 py-1 font-medium text-muted-foreground", dayW === w && "bg-background text-foreground shadow-xs")}>{l}</button>
          ))}
        </div>
      </div>
      {!taskRows.length ? <Empty title="Nothing on the timeline yet">Give tasks a start or due date to see them here.</Empty> : (
        <div className="max-h-[70vh] overflow-auto rounded-xl border bg-card" ref={scroller}>
          <div className="relative min-w-full" style={{ width: width + labelW }}>
            <div className="sticky top-0 z-20 flex h-12 border-b bg-card">
              <div className="sticky left-0 z-30 flex items-center border-r bg-card px-3 text-xs font-medium text-muted-foreground" style={{ width: labelW }}>Task</div>
              <div className="relative h-full shrink-0" style={{ width }}>
                {tl.ticks.map((t, i) => (
                  <span key={i} className={cx("absolute bottom-1.5 flex h-4 items-end border-l pl-1 text-[11px] leading-none whitespace-nowrap text-muted-foreground", t.month_start && "border-foreground/25")}
                    style={{ left: t.at * dayW }}>
                    {t.month && <b className="mr-1 font-semibold text-foreground">{t.month}</b>}{dayW >= 14 || t.month ? t.label : ""}
                  </span>
                ))}
                {tl.today != null && <span className="absolute top-1.5 z-10 -translate-x-1/2 rounded-full bg-destructive px-1.5 text-[10px] font-semibold text-white dark:text-neutral-900" style={{ left: tl.today * dayW + dayW / 2 }}>Today</span>}
                {marks.map((m, i) => (
                  <span key={i} className="absolute top-1.5 flex -translate-x-1.5 items-center gap-1 text-[11px] font-medium whitespace-nowrap text-chart-5" style={{ left: (m.at || 0) * dayW + dayW / 2 }} title={`${m.name} · ${m.date}`}>
                    <DiamondIcon className="size-3 fill-current" /><span className="bg-card pr-1 text-foreground">{m.name}</span>
                  </span>
                ))}
              </div>
            </div>
            <div className="relative">
              <div className="pointer-events-none absolute inset-y-0 z-0" style={{ width, left: labelW }} aria-hidden="true">
                {tl.weekends.map((w, i) => <span key={i} className="absolute inset-y-0 bg-muted/50" style={{ left: w.at * dayW, width: w.span * dayW }} />)}
                {school.map((s, i) => <span key={i} className={cx("absolute inset-y-0 border-x border-border", s.kind === "break" ? "bg-muted" : s.kind === "exams" ? "bg-warning-soft/60" : "")} style={{ left: s.at * dayW, width: s.span * dayW }} />)}
                {marks.map((m, i) => <span key={i} className="absolute inset-y-0 border-l border-dashed border-chart-5/60" style={{ left: (m.at || 0) * dayW + dayW / 2 }} />)}
                {tl.today != null && <span className="absolute inset-y-0 w-0.5 -translate-x-px bg-destructive/70" style={{ left: tl.today * dayW + dayW / 2 }} />}
              </div>
              {taskRows.map((r, i) => r.kind === "group" ? (
                <div key={"g" + i} className="relative flex h-9 border-b bg-muted/60"><div className="sticky left-0 flex items-center px-3 text-[13px] font-semibold">{r.title}</div></div>
              ) : (
                <div key={r.key} className="relative flex h-10 border-b border-border/60 last:border-b-0">
                  <div className="sticky left-0 z-10 flex min-w-0 items-center gap-2 border-r bg-card px-3 text-[13px]" style={{ width: labelW }}>
                    <StatusDot status={r.status!} />
                    <TaskLink taskKey={r.key!} className="truncate text-foreground hover:no-underline">{r.title}</TaskLink>
                    {!!r.waits_on?.length && <span className="shrink-0 text-warning" title={"Waits on " + r.waits_on.join(", ")}><ClockIcon className="size-3.5" /></span>}
                  </div>
                  <div className="relative z-[1] h-full shrink-0" style={{ width }}>
                    {(() => {
                      const c = change?.key === r.key ? change : null;
                      const left = (r.start! + (c?.startShift || 0)) * dayW;
                      const w = Math.max(dayW, (r.span! + (c ? c.endShift - c.startShift : 0)) * dayW);
                      const label = `${r.key} ${r.title}: ${long(addDays(r.start_iso!, c?.startShift || 0))} to ${long(addDays(r.due_iso!, c?.endShift || 0))}${r.late ? ", late" : r.at_risk ? ", at risk" : ""}`;
                      return (
                        <div role="button" tabIndex={0} title={label}
                          className={cx("group/bar absolute top-1.5 flex h-7 touch-none items-center gap-1.5 overflow-hidden rounded-md border border-l-4 px-2 text-xs font-medium whitespace-nowrap shadow-xs select-none focus-visible:ring-[3px] focus-visible:ring-ring/40 focus-visible:outline-none",
                            BAR[r.status!], editable ? "cursor-grab" : "cursor-pointer", r.late && "ring-2 ring-destructive/70",
                            r.at_risk && "bg-[repeating-linear-gradient(-45deg,transparent_0_6px,color-mix(in_oklch,var(--warning)_18%,transparent)_6px_12px)]",
                            c && "z-10 cursor-grabbing opacity-90 shadow-lg")}
                          style={{ left, width: w }} onPointerDown={(e) => drag(e, r.key!, "move")} onKeyDown={(e) => nudge(e, r.key!)}>
                          {editable && <span className="absolute inset-y-0 left-0 w-2 cursor-ew-resize hover:bg-foreground/10" onPointerDown={(e) => drag(e, r.key!, "start")} aria-hidden="true" />}
                          <span className="sr-only">{label}</span>
                          <span aria-hidden="true" className="min-w-0 flex-1 truncate">{r.title}</span>
                          {!!r.assignees?.length && w >= 64 && <span aria-hidden="true" className="contents"><AvatarStack emails={r.assignees} max={2} size="xs" /></span>}
                          {editable && <span className="absolute inset-y-0 right-0 w-2 cursor-ew-resize hover:bg-foreground/10" onPointerDown={(e) => drag(e, r.key!, "end")} aria-hidden="true" />}
                        </div>
                      );
                    })()}
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}
      {school.length > 0 && taskRows.length > 0 && (
        <p className="text-xs text-muted-foreground"><b className="font-medium text-foreground">School dates, shaded:</b> {school.map((s) => `${s.name} (${s.start === s.end ? monthDay(s.start) : `${monthDay(s.start)} – ${monthDay(s.end)}`})`).join(", ")}</p>
      )}
      {tl.undated.length > 0 && (
        <details className="rounded-lg border px-3 py-2 text-[13px]">
          <summary className="cursor-pointer text-muted-foreground">{tl.undated.length} task{tl.undated.length === 1 ? "" : "s"} without dates</summary>
          <ul className="mt-2 flex flex-col gap-1.5">{tl.undated.map((t) => <li key={t.key} className="flex items-center gap-2"><StatusDot status={t.status} /><TaskLink taskKey={t.key} className="text-foreground">{t.title}</TaskLink><span className="font-mono text-[11px] text-muted-foreground">{t.key}</span></li>)}</ul>
        </details>
      )}
    </div>
  );
}
