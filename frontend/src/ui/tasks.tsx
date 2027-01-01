// Long tasks (insights/tasks.py): a row showing how far one has got, and the hook that keeps the list fresh.
// The work itself runs on the server, so closing the page never stops it.

import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api, queryClient } from "../lib/api";
import { ago } from "../lib/time";
import { cx, plural } from "./basics";

export type Task = {
  id: string; kind: string; title: string; link: string; state: "queued" | "running" | "done" | "failed";
  stage: string; stage_at: string; done: number; total: number; unit: string; by: string; started: string;
  ended: string; message: string; limit: number | null; stuck: boolean; mine: boolean; result?: { run?: string };
};

export const TASKS_KEY = ["/api/tasks"];
const live = (t: Task) => t.state === "running" || t.state === "queued";

/** Everything the signed-in person has running (or just finished): asked for often while something runs. */
export function useTasks() {
  return useQuery<{ tasks: Task[] }>({
    queryKey: TASKS_KEY, staleTime: 3000,
    refetchInterval: (q) => ((q.state.data?.tasks || []).some(live) ? 5000 : 60_000),
  });
}

/** Call after starting something long, so Running now shows it straight away. */
export const tasksChanged = () => queryClient.invalidateQueries({ queryKey: TASKS_KEY });

function useClock(on: boolean) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    if (!on) return;
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, [on]);
  return now;
}

const mmss = (s: number) => `${Math.floor(s / 60)}:${String(Math.max(0, Math.floor(s % 60))).padStart(2, "0")}`;

/** What it's doing and how far it has got: counted work gets "3 of 8"; a build gets its time against its limit. */
export function TaskRow({ t, onDismiss, compact }: { t: Task; onDismiss?: () => void; compact?: boolean }) {
  const running = live(t);
  const now = useClock(running && !t.total);
  let value: number | null = null;
  let status = t.stage;
  if (t.state === "queued") status = t.stage || "Waiting for the server";
  else if (running && t.total) {
    value = t.done / t.total;
    status = `${t.stage ? `${t.stage}: ` : ""}${t.done} of ${plural(t.total, t.unit.replace(/s$/, "") || "item", t.unit || "items")}`;
  } else if (running && t.limit) {
    const secs = (now - Date.parse(t.started)) / 1000;
    value = Math.min(0.97, secs / t.limit);
    status = `${t.stage || "Working"} · ${mmss(secs)} of up to ${mmss(t.limit)}`;
  }
  if (t.stuck) status = "It hasn't said anything for a while: it may have stopped.";
  if (!running) status = t.message || (t.state === "done" ? "Done." : "It stopped.");
  return (
    <div className={cx("u-task", `is-${t.state}`, compact && "compact")}>
      <div className="u-task-head">
        {running ? null : <span className="u-task-mark" aria-hidden="true">{t.state === "done" ? "✓" : "!"}</span>}
        {t.link ? <a href={t.link} className="u-task-title">{t.title}</a> : <strong className="u-task-title">{t.title}</strong>}
        {onDismiss && !running ? <button type="button" className="u-task-x" onClick={onDismiss} aria-label={`Clear ${t.title}`}>×</button> : null}
      </div>
      {running ? (
        <div className={cx("u-task-bar", value === null && "is-waiting")} role="progressbar" aria-label={t.title}
          aria-valuemin={0} aria-valuemax={100} {...(value === null ? {} : { "aria-valuenow": Math.round(value * 100) })}>
          <span style={value === null ? undefined : { width: `${Math.round(value * 100)}%` }} />
        </div>
      ) : null}
      <p className="u-task-status" role={running ? "status" : undefined}>{status}</p>
      {!compact ? <p className="u-fine">{running ? `Started ${ago(t.started)}` : `Finished ${ago(t.ended || t.started)}`}{t.by && !t.mine ? ` by ${t.by}` : ""}{running ? ". It runs on the server: you can close this page." : ""}</p> : null}
    </div>
  );
}

export async function dismiss(id: string) {
  try { await api(`/api/tasks/${encodeURIComponent(id)}`, {}); } catch { /* it goes after half an hour anyway */ }
  tasksChanged();
}
