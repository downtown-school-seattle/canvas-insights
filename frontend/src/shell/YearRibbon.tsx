// The year ribbon, under the menu bar on every page: the school year's
// weeks, shaded by how many summatives fall in each (every course for
// staff, a student's own for a student), with its terms, breaks, exam
// weeks and today. Point at a week to see it; staff click one to open the
// Test & project calendar at that week. Arrow keys move along it.

import { useQuery } from "@tanstack/react-query";
import { useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router";
import { boot } from "../lib/boot";
import { plural } from "../ui/basics";
import { milestones, surprisesOn } from "../lib/surprise";

type Mark = { name: string; kind: "break" | "exams" | "event"; start: string; end: string };
type Duty = { name: string; date: string; state: string };
type Year = { start: string; end: string; today: string; terms: { name: string; start: string; end: string }[]; marks: Mark[]; weeks: Record<string, number>; scope: "school" | "mine"; duties?: Duty[] };

const addDays = (d: Date, n: number) => new Date(d.getFullYear(), d.getMonth(), d.getDate() + n);  // calendar days, so daylight saving doesn't shift them
const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const parse = (s: string) => { const [y, m, d] = s.split("-").map(Number); return new Date(y, m - 1, d); };
const mondayOf = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate() - ((d.getDay() + 6) % 7));
const short = (s: string) => parse(s).toLocaleDateString(undefined, { month: "short", day: "numeric" });

export function YearRibbon() {
  const b = boot();
  const q = useQuery<Year>({ queryKey: ["/api/year"], staleTime: 10 * 60_000 });
  const nav = useNavigate();
  const [at, setAt] = useState<number | null>(null);
  const box = useRef<HTMLDivElement>(null);
  const weeks = useMemo(() => {
    if (!q.data) return [];
    const y = q.data;
    const first = mondayOf(parse(y.start));
    // Show the teaching year: from the first week with a term or summative, or September, to the last.
    const out: { start: string; end: string; n: number; marks: Mark[]; duties: Duty[]; term: string; month: string | null; today: boolean }[] = [];
    let prevMonth = -1;
    for (let d = first; d <= parse(y.end); d = addDays(d, 7)) {
      const s = iso(d), e = iso(addDays(d, 6));
      const marks = y.marks.filter((m) => m.start <= e && m.end >= s);
      const term = y.terms.find((t) => t.start <= e && t.end >= s)?.name || "";
      const mid = addDays(d, 3);
      const month = mid.getMonth() !== prevMonth ? mid.toLocaleDateString(undefined, { month: "short" }) : null;
      prevMonth = mid.getMonth();
      const duties = (y.duties || []).filter((x) => x.date >= s && x.date <= e);
      out.push({ start: s, end: e, n: y.weeks[s] || 0, marks, duties, term, month, today: y.today >= s && y.today <= e });
    }
    const used = (w: (typeof out)[number]) => w.n || w.term || w.marks.length;
    const lo = Math.max(0, out.findIndex(used)), hi = out.length - 1 - [...out].reverse().findIndex(used);
    return hi >= lo && out.some(used) ? out.slice(Math.max(0, lo - 1), Math.min(out.length, hi + 2)) : out;
  }, [q.data]);
  const miles = useMemo(() => (q.data && surprisesOn() ? milestones(q.data.terms, q.data.marks.filter((m) => m.kind === "break")) : []), [q.data]);
  if (!q.data || !weeks.length) return null;
  const y = q.data;
  const mileIn = (w: { start: string; end: string }) => miles.find((m) => m.day >= w.start && m.day <= w.end);
  const todayMile = miles.find((m) => m.day === y.today);
  const max = Math.max(4, ...weeks.map((w) => w.n));
  const level = (n: number) => (n === 0 ? 0 : Math.min(4, Math.ceil((n / max) * 4)));
  const nowIdx = weeks.findIndex((w) => w.today);
  const cur = at ?? (nowIdx >= 0 ? nowIdx : 0);
  const shown = at !== null ? weeks[at] : null;
  const staff = !b.user.student;
  const term = y.terms.find((t) => t.start <= y.today && t.end >= y.today);
  const nextMark = y.marks.find((m) => m.end >= y.today);
  const yearLabel = `${y.start.slice(0, 4)}–${y.end.slice(2, 4)}`;
  const say = (w: (typeof weeks)[number]) => [
    `Week of ${short(w.start)}`,
    y.scope === "mine" ? `${plural(w.n, "summative")} in your classes` : plural(w.n, "summative"),
    ...w.marks.map((m) => m.name), mileIn(w)?.text || "", w.term && !w.marks.some((m) => m.kind === "break") ? w.term : "",
    ...w.duties.map((x) => `Runbook: ${x.name}${x.state === "done" ? " (done)" : ""}`),
  ].filter(Boolean).join(", ");
  const open = (i: number) => { if (staff) nav(`/calendar?start=${weeks[i].start}`); };
  const move = (i: number) => {
    const j = Math.max(0, Math.min(weeks.length - 1, i));
    setAt(j);
    box.current?.querySelectorAll<HTMLButtonElement>("button.u-yr-week")[j]?.focus();
  };
  const weekNo = nowIdx >= 0 ? weeks.slice(0, nowIdx + 1).filter((w) => w.term && !w.marks.some((m) => m.kind === "break")).length : 0;
  const teaching = weeks.filter((w) => w.term && !w.marks.some((m) => m.kind === "break")).length;
  return (
    <div className="u-yr" aria-label={`The ${yearLabel} school year`} role="group">
      <div className="u-yr-side">
        <strong>{yearLabel}</strong>
        <span>{shown ? say(shown) : todayMile ? todayMile.text : term ? `${term.name}${weekNo && teaching ? `, week ${weekNo} of ${teaching}` : ""}` : nextMark ? `${nextMark.name} ${nextMark.start <= y.today ? "now" : `from ${short(nextMark.start)}`}` : "Today"}</span>
      </div>
      <div className="u-yr-track" ref={box} onMouseLeave={() => setAt(null)}>
        {weeks.map((w, i) => {
          const brk = w.marks.some((m) => m.kind === "break");
          const exams = w.marks.some((m) => m.kind === "exams");
          const event = w.marks.some((m) => m.kind === "event");
          const termStart = i > 0 && w.term && w.term !== weeks[i - 1].term;
          return (
            <span key={w.start} className={`u-yr-cell${termStart ? " tstart" : ""}`}>
            {w.month ? <span className="u-yr-month" aria-hidden="true">{w.month}</span> : null}
            <button type="button" tabIndex={i === cur ? 0 : -1} aria-label={say(w)} aria-current={w.today ? "date" : undefined}
              className={`u-yr-week l${brk ? 0 : level(w.n)}${brk ? " brk" : ""}${exams ? " exams" : ""}${w.today ? " today" : ""}${staff ? "" : " still"}`}
              onMouseEnter={() => setAt(i)} onFocus={() => setAt(i)} onBlur={() => setAt(null)} onClick={() => open(i)}
              onKeyDown={(e) => {
                if (e.key === "ArrowRight") { e.preventDefault(); move(i + 1); }
                if (e.key === "ArrowLeft") { e.preventDefault(); move(i - 1); }
                if (e.key === "Home") { e.preventDefault(); move(0); }
                if (e.key === "End") { e.preventDefault(); move(weeks.length - 1); }
              }}>
              {event ? <span className="u-yr-dot" aria-hidden="true" /> : null}
              {mileIn(w) ? <span className="u-yr-mile" aria-hidden="true" /> : null}
              {w.duties.length ? <span className={`u-yr-duty${w.duties.every((x) => x.state === "done") ? " done" : ""}`} aria-hidden="true" /> : null}
            </button>
            </span>
          );
        })}
      </div>
    </div>
  );
}
