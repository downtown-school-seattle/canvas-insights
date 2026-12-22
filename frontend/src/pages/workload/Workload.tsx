// Test & project calendar: major work due each school day, by class year,
// with the days a student has too much of it. A day opens beside the
// calendar. As the classic page (workload.js).

import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router";
import { api } from "../../lib/api";
import { ago } from "../../lib/time";
import { remember } from "../../shell/Find";
import { Button, Loading, Notice, NumberInput, PageHead, Select, Sheet, Tag, TextInput, cx, plural } from "../../ui/basics";
import { PanelSection, SidePanel, usePanel, WithPanel } from "../../ui/panel";
import { toast } from "../../ui/toast";
import "./workload.css";
import { appName } from "../../lib/boot";

const dayName = (d: string) => new Date(d + "T12:00:00").toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric" });
const addDays = (d: string, n: number) => { const x = new Date(d + "T12:00:00"); x.setDate(x.getDate() + n); return x.toISOString().slice(0, 10); };

export default function Workload() {
  const [params, setParams] = useSearchParams();
  const start = params.get("start") || "";
  const key = `/api/workload${start ? `?start=${start}` : ""}`;
  const q = useQuery<any>({ queryKey: [key], placeholderData: keepPreviousData });
  const qc = useQueryClient();
  const [panel, open, close] = usePanel();
  const [reading, setReading] = useState(false);
  const tried = useRef(false);
  useEffect(() => { document.title = `Test & project calendar · ${appName()}`; remember("Test & project calendar"); }, []);
  const read = async (quiet: boolean) => {
    setReading(true);
    try { await api("/api/workload/read", quiet ? { if_stale: true } : {}); await qc.invalidateQueries({ predicate: (x) => String(x.queryKey[0]).startsWith("/api/workload") }); if (!quiet) toast("Read from Canvas."); }
    catch (e) { if (!quiet) toast((e as Error).message, { kind: "error" }); } finally { setReading(false); }
  };
  const d = q.data;
  // Read Canvas by itself the first time an admin opens a stale calendar.
  useEffect(() => { if (d?.can_read && (d.stale || !d.read_at) && !tried.current) { tried.current = true; read(true); } }, [d]); // eslint-disable-line react-hooks/exhaustive-deps
  const go = (s: string) => { const n = new URLSearchParams(params); if (s) n.set("start", s); else n.delete("start"); setParams(n); };
  const openDay = panel?.startsWith("day:") ? panel.slice(4) : null;
  return (
    <WithPanel panel={openDay && d?.grid[openDay] ? <DayPanel d={d} day={openDay} onClose={close} /> : null}>
      <PageHead kicker="Test & project calendar" title="Test & project calendar" />
      {q.isPending ? <Loading /> : q.error ? <Notice tone="error">{(q.error as Error).message}</Notice> : (
        <div className={cx("u-stack", q.isPlaceholderData && "wl-busy")}>
          <div className="u-row between">
            <div className="u-row">
              <Button variant="quiet" onClick={() => go(addDays(d.days[0], -7))}>← Earlier</Button>
              <Button variant="quiet" onClick={() => go("")}>This week</Button>
              <Button variant="quiet" onClick={() => go(addDays(d.days[0], 7))}>Later →</Button>
            </div>
            <div className="u-row">
              <span className="u-muted u-small" aria-live="polite">{reading ? "Reading every course's major work from Canvas… (a minute or so)" : d.read_at ? `Read from Canvas ${ago(d.read_at)}, ${plural(d.courses, "course")}` : `Not read from Canvas yet.${d.can_read ? "" : " It's read when an Insights admin opens it."}`}</span>
              {d.can_read ? <Button busy={reading && "Reading…"} onClick={() => read(false)}>Read Canvas now</Button> : null}
            </div>
          </div>
          <p className="u-muted u-small wl-explain">Each number is how many students have major work (tests, projects, essays: what Insights calls summative) due that day; heavy is {d.limit} or more. Choose a day for what's due.</p>
          {d.mine.length ? <TryDate d={d} /> : null}
          <Grid d={d} openDay={openDay} onOpen={(day) => (openDay === day ? close() : open(`day:${day}`))} />
          {d.manage ? <Limit d={d} /> : null}
        </div>
      )}
    </WithPanel>
  );
}

function Grid({ d, openDay, onOpen }: { d: any; openDay: string | null; onOpen: (day: string) => void }) {
  const weeks: string[][] = [];
  for (let i = 0; i < d.days.length; i += 5) weeks.push(d.days.slice(i, i + 5));
  const rows: [string, (x: string) => number, (x: string) => number][] = [];
  if (d.mine.length) rows.push(["Your students", (x) => d.grid[x].mine.busy, (x) => d.grid[x].mine.heavy.length]);
  d.years.forEach((y: number) => rows.push([`Class of ${y}`, (x) => d.grid[x].years[y].busy, (x) => d.grid[x].years[y].heavy]));
  if (d.grid[d.days[0]]?.years[""] !== undefined && d.days.some((x: string) => d.grid[x].years[""].busy)) rows.push(["Others", (x) => d.grid[x].years[""].busy, (x) => d.grid[x].years[""].heavy]);
  return (
    <>{weeks.map((w) => (
      <Sheet flush key={w[0]}>
        <div className="u-table-wrap"><table className="u-table wl-table">
          <thead><tr><th scope="col">Students with major work due</th>{w.map((x) => <th key={x} scope="col" className={x === openDay ? "open" : undefined}>{dayName(x)}<span className="u-fine" style={{ display: "block" }}>{plural(d.grid[x].items.length, "item")}</span></th>)}</tr></thead>
          <tbody>{rows.map(([label, busy, heavy]) => (
            <tr key={label}><th scope="row">{label}</th>{w.map((x) => {
              const n = busy(x), h = heavy(x);
              return (
                <td key={x}><button type="button" className={cx("wl-cell", h ? "is-heavy" : n ? "is-busy" : "")} aria-pressed={x === openDay} onClick={() => onOpen(x)}>
                  <span className="wl-n">{n || "·"}</span>{h ? <span className="wl-heavy">{h} heavy</span> : null}
                  <span className="u-hide"> {label}, {dayName(x)}{n ? ": with major work due" : ": nothing due"}{h ? `, ${d.limit} or more for ${h}` : ""}</span>
                </button></td>
              );
            })}</tr>
          ))}</tbody>
        </table></div>
      </Sheet>
    ))}</>
  );
}

function DayPanel({ d, day, onClose }: { d: any; day: string; onClose: () => void }) {
  const [, open] = usePanel();
  const g = d.grid[day];
  const i = d.days.indexOf(day);
  return (
    <SidePanel kicker="Major work due" title={dayName(day)} onClose={onClose}
      onPrev={i > 0 ? () => open(`day:${d.days[i - 1]}`) : undefined} onNext={i < d.days.length - 1 ? () => open(`day:${d.days[i + 1]}`) : undefined}>
      <PanelSection title={plural(g.items.length, "item")}>
        {g.items.length ? <ul className="wl-items">{g.items.map((it: any, n: number) => <li key={n}><strong>{it.course}</strong> <span>{it.name}</span>{it.mine ? <Tag tone="ink">Yours</Tag> : null}</li>)}</ul> : <p className="u-muted">No major work due.</p>}
      </PanelSection>
      {g.mine.heavy.length ? <PanelSection title={`Your students with ${d.limit} or more`}>
        <ul className="wl-items">{g.mine.heavy.map((s: any, n: number) => <li key={n}><strong>{s.name}</strong> <span className="u-small">{s.items.join("; ")}</span></li>)}</ul>
      </PanelSection> : null}
    </SidePanel>
  );
}

function TryDate({ d }: { d: any }) {
  const [course, setCourse] = useState(String(d.mine[0].id));
  const [day, setDay] = useState(addDays(d.days[0], 7));
  const [r, setR] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  return (
    <Sheet title="Try a date" hint="Before you set a test or project's due date: how many of your students already have major work due that day.">
      <div className="u-stack">
        <div className="u-row">
          <label className="u-row u-small">Course <Select auto value={course} onChange={setCourse} options={d.mine.map((c: any) => [String(c.id), c.name] as [string, string])} /></label>
          <label className="u-row u-small">Due <TextInput type="date" value={day} onChange={setDay} style={{ width: 160 }} /></label>
          <Button variant="primary" busy={busy && "Checking…"} onClick={async () => {
            setBusy(true);
            try { setR(await api(`/api/workload/try?course=${course}&day=${day}`)); } catch (e) { toast((e as Error).message, { kind: "error" }); } finally { setBusy(false); }
          }}>Check this date</Button>
        </div>
        {r ? <div role="status" className="u-stack wl-try">
          <p><strong>{r.already} of {r.students}</strong> students in {r.course} already have major work due on {dayName(r.day)}.</p>
          {r.own.length ? <p className="u-fine">This course already has: {r.own.join(", ")}</p> : null}
          {r.over.length ? <><p>{plural(r.over.length, "student")} would have {r.limit} or more:</p><ul className="wl-items">{r.over.map((s: any, n: number) => <li key={n}><strong>{s.name}</strong> <span className="u-small">{s.items.join("; ")}</span></li>)}</ul></>
            : <Notice tone="ok">Nobody would reach {r.limit} that day.</Notice>}
        </div> : null}
      </div>
    </Sheet>
  );
}

function Limit({ d }: { d: any }) {
  const qc = useQueryClient();
  const [n, setN] = useState<number | "">(d.limit);
  return (
    <details className="u-sheet wl-limit">
      <summary className="u-sheet-h">What counts as a heavy day</summary>
      <div className="u-sheet-body u-row">
        <label className="u-row u-small">A student has a heavy day with <NumberInput min={2} max={10} value={n} onChange={setN} style={{ width: 70 }} /> or more major items due</label>
        <Button onClick={async () => {
          try { await api("/api/workload/settings", { limit: Number(n) }); toast("Saved."); qc.invalidateQueries({ predicate: (x) => String(x.queryKey[0]).startsWith("/api/workload") }); }
          catch (e) { toast((e as Error).message, { kind: "error" }); }
        }}>Save</Button>
      </div>
    </details>
  );
}
