// Patterns, for the student support team: who's changing, whether support
// helped, which courses generate support, and whether accommodations get used.
// Grades are worked out from Student support's read of Canvas and never kept.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link, useParams } from "react-router";
import { api } from "../../lib/api";
import { remember } from "../../shell/Find";
import { AppLink } from "../../shell/Shell";
import { Button, Empty, Figure, Figures, Loading, Notice, PageHead, Sheet, Tag } from "../../ui/basics";
import { TermLine, Who } from "../../ui/mark";
import { Segmented } from "../../ui/pick";
import { DataTable, Hl } from "../../ui/table";
import "./patterns.css";
import { appName } from "../../lib/boot";

const TABS = [["", "Who's changing"], ["support", "Did the support work?"], ["courses", "Courses and support"], ["accommodations", "Accommodations used"]] as const;
const day = (d: string) => (d ? new Date(d.slice(0, 10) + "T12:00:00").toLocaleDateString(undefined, { month: "short", day: "numeric" }) : "");
const signed = (v: number | null | undefined, unit = "") => (v === null || v === undefined ? "–" : `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v)}${unit}`);

export default function Patterns() {
  const { tab = "" } = useParams();
  useEffect(() => { document.title = `Patterns · ${appName()}`; remember("Patterns"); }, []);
  return (
    <>
      <PageHead kicker="Student support" title="Patterns" />
      <nav className="u-tabs" aria-label="Patterns">{TABS.map(([k, t]) =>
        <Link key={k} to={k ? `/patterns/${k}` : "/patterns"} aria-current={tab === k ? "page" : undefined}>{t}</Link>)}</nav>
      {tab === "support" ? <Support /> : tab === "courses" ? <Courses /> : tab === "accommodations" ? <Accommodations /> : <Changes />}
    </>
  );
}

function ReadNote({ at, onRefresh, busy }: { at: string; onRefresh: () => void; busy: boolean }) {
  return (
    <p className="pt-read u-fine">{at ? `From Student support's read of Canvas, ${new Date(at).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" })}. ` : ""}
      Grades are worked out here and never kept. <Button size="small" variant="quiet" busy={busy} onClick={onRefresh}>Read Canvas again</Button></p>
  );
}

function useCanvasPart(part: string) {
  const qc = useQueryClient();
  const q = useQuery<any>({ queryKey: [`/api/patterns/${part}`], staleTime: 5 * 60_000 });
  const [busy, setBusy] = useState(false);
  const refresh = async () => {
    setBusy(true);
    try { qc.setQueryData([`/api/patterns/${part}`], await api<any>(`/api/patterns/${part}?refresh=1`)); } finally { setBusy(false); }
  };
  return { q, refresh, busy };
}

const seenGrades = (w: (number | null)[]) => (w || []).filter((v): v is number => v !== null && v !== undefined);
const gradeNow = (w: (number | null)[]) => seenGrades(w).pop() ?? null;

/** Where the running grade is now, how far it moved over the eight weeks, and its shape. */
function GradeChange({ week, change: given }: { week: (number | null)[]; change?: number | null }) {
  const seen = seenGrades(week);
  if (!seen.length) return <span className="u-fine">No graded work yet</span>;
  // The same window as "What changed": now against two weeks ago.
  const w = week || [], end = w.length - 1 - [...w].reverse().findIndex((v) => v !== null && v !== undefined);
  const earlier = w.slice(Math.max(0, end - 2), end).find((v) => v !== null && v !== undefined) as number | undefined;
  const now = seen[seen.length - 1], then = earlier ?? now, change = given ?? Math.round(now - then);
  return (
    <span className="pt-grade">
      <span className="pt-grade-now">{Math.round(now)}%</span>
      {earlier !== undefined || given != null ? <span className={"pt-grade-change" + (change <= -3 ? " is-down" : change >= 3 ? " is-up" : "")}>
        {change === 0 ? "no change" : `${change > 0 ? "+" : "−"}${Math.abs(change)} pts`}<span className="u-fine"> in two weeks</span></span> : null}
      <TermLine fit grades={week} label={`Running grade over the last eight weeks: ${seen.map((v) => Math.round(v) + "%").join(", ")}`} />
    </span>
  );
}

function Waiting() {
  return <><Loading label="Reading every current course from Canvas…" /><p className="u-muted u-small">The same read as Student support. The first time can take up to a minute.</p></>;
}

function Changes() {
  const { q, refresh, busy } = useCanvasPart("changes");
  const [picked, setWay] = useState<"down" | "up" | null>(null);
  if (q.isPending) return <Waiting />;
  if (q.error) return <Notice tone="error">{(q.error as Error).message}</Notice>;
  const all: any[] = q.data.students;
  // Open on Slipping, unless no one is and someone is turning a corner.
  const way = picked ?? (!all.some((r) => r.way === "down") && all.some((r) => r.way === "up") ? "up" : "down");
  const rows = all.filter((r) => r.way === way);
  return (
    <>
      <Sheet flush hint="The last two weeks against the four before: the running grade, graded work, missing work, attendance lines reached and concerns in official notes. Ranked by how much changed, with the reasons. It isn't a prediction or a risk score.">
        <DataTable id="pt-changes" rows={rows} rowKey={(r: any) => r.sid} findText={(r: any) => r.name} findLabel="Find a student"
          noun={["student", "students"]} empty={way === "down" ? "No one's last two weeks stand out as worse." : "No one's last two weeks stand out as better."}
          tools={<Segmented label="Which way" small value={way} onChange={setWay} options={[["down", `Slipping (${all.filter((r) => r.way === "down").length})`], ["up", `Turning a corner (${all.filter((r) => r.way === "up").length})`]]} />}
          columns={[
            { key: "name", label: "Student", rowHeader: true, sort: (r: any) => r.name, render: (r: any) => <Who name={r.name} tone={r.way === "down" ? "amber" : "green"}><AppLink href={`/students/${r.sid}`}><Hl>{r.name}</Hl></AppLink></Who> },
            { key: "line", label: "Running grade", sort: (r: any) => gradeNow(r.week) ?? -1, render: (r: any) => <GradeChange week={r.week} change={r.change} /> },
            { key: "why", label: "What changed", render: (r: any) => <ul className="pt-why">{r.reasons.map((x: string, i: number) => <li key={i}>{x}</li>)}
              {r.also.length ? <li className="u-fine">Also: {r.also.join("; ")}</li> : null}</ul> },
            { key: "size", label: "How much", num: true, sort: (r: any) => r.size, render: (r: any) => <span className="u-small">{Math.round(r.size)}</span> },
          ]} />
      </Sheet>
      <ReadNote at={q.data.read_at} onRefresh={refresh} busy={busy} />
    </>
  );
}

function Support() {
  const { q, refresh, busy } = useCanvasPart("support");
  if (q.isPending) return <Waiting />;
  if (q.error) return <Notice tone="error">{(q.error as Error).message}</Notice>;
  const { summary, rows } = q.data;
  const done = rows.filter((r: any) => !r.too_soon);
  return (
    <div className="u-stack">
      <Notice>Each support is compared with the four weeks before it. Students are usually picked at their hardest moment, so some of them would improve anyway: read this as a sign of what's working, not proof.</Notice>
      {summary.length ? summary.map((s: any) => (
        <Sheet key={s.kind} title={s.label} hint={s.waiting ? `${s.waiting} more started too recently to tell.` : undefined}>
          {s.n ? <Figures>
            <Figure value={s.n} label="started in the last 20 weeks, with weeks to compare" />
            <Figure value={`${s.better} of ${s.n}`} label="did better afterwards" />
            <Figure value={signed(s.missing_change)} label="missing work a week (median change)" />
            <Figure value={signed(s.graded_change, " pts")} label="graded work (median change)" />
          </Figures> : <p className="u-muted">None with enough weeks afterwards yet.</p>}
        </Sheet>
      )) : <Empty title="Nothing to compare yet">Academic support plans, work recovery plans and students discussed at support meetings show here once they've started.</Empty>}
      {done.length ? <Sheet flush title="Each one">
        <DataTable id="pt-support" rows={done} rowKey={(r: any) => `${r.kind}|${r.sid}|${r.date}`} findText={(r: any) => `${r.name} ${r.label}`} findLabel="Find a student"
          noun={["support", "supports"]} columns={[
            { key: "name", label: "Student", rowHeader: true, sort: (r: any) => r.name, render: (r: any) => <AppLink href={`/students/${r.sid}`}><Hl>{r.name}</Hl></AppLink> },
            { key: "label", label: "Support", render: (r: any) => <AppLink href={r.href}>{r.label}</AppLink> },
            { key: "date", label: "Started", sort: (r: any) => r.date, render: (r: any) => day(r.date) },
            { key: "missing", label: "Missing a week", render: (r: any) => `${r.missing_before} → ${r.missing_after}` },
            { key: "graded", label: "Graded work", render: (r: any) => r.graded_before === null || r.graded_after === null ? "–" : `${r.graded_before}% → ${r.graded_after}%` },
            { key: "way", label: "Afterwards", sort: (r: any) => r.way, render: (r: any) => <Tag tone={r.way === "better" ? "green" : r.way === "worse" ? "red" : undefined}>{r.way === "better" ? "Better" : r.way === "worse" ? "Worse" : r.way === "mixed" ? "Mixed" : "About the same"}</Tag> },
          ]} />
      </Sheet> : null}
      <ReadNote at={q.data.read_at} onRefresh={refresh} busy={busy} />
    </div>
  );
}

function Courses() {
  const q = useQuery<any>({ queryKey: ["/api/patterns/courses"] });
  if (q.isPending) return <Loading />;
  if (q.error) return <Notice tone="error">{(q.error as Error).message}</Notice>;
  return (
    <Sheet flush hint="How often each course comes up in support this year, across its sections: work recovery plans, academic support plans and attendance lines, per ten students in the course. Accommodated tests are shown alongside. About courses, never teachers: use it for Scope & sequence and scheduling.">
      <DataTable id="pt-courses" rows={q.data.courses} rowKey={(r: any) => r.course} findText={(r: any) => r.course} findLabel="Find a course"
        noun={["course", "courses"]} empty="No course has come up in support yet."
        columns={[
          { key: "course", label: "Course", rowHeader: true, sort: (r: any) => r.course, render: (r: any) => <Hl>{r.course}</Hl> },
          { key: "per10", label: "Per 10 students", num: true, sort: (r: any) => r.per10 ?? -1, render: (r: any) => r.per10 ?? "–" },
          { key: "recovery", label: "Work recovery", num: true, sort: (r: any) => r.recovery, render: (r: any) => r.recovery },
          { key: "eap", label: "Academic support", num: true, sort: (r: any) => r.eap, render: (r: any) => r.eap },
          { key: "attendance", label: "Attendance lines", num: true, sort: (r: any) => r.attendance, render: (r: any) => r.attendance },
          { key: "tests", label: "Accommodated tests", num: true, sort: (r: any) => r.tests, render: (r: any) => r.tests },
          { key: "students", label: "Students", num: true, sort: (r: any) => r.students, render: (r: any) => r.students || "–" },
        ]} />
    </Sheet>
  );
}

function Accommodations() {
  const q = useQuery<any>({ queryKey: ["/api/patterns/accommodations"] });
  if (q.isPending) return <Loading />;
  if (q.error) return <Notice tone="error">{(q.error as Error).message}</Notice>;
  if (!q.data.mapped) return <Empty title="No test accommodations from tags yet">Choose which differentiation tags give which test accommodations on Settings → Requests, and this shows who has them but doesn't use them.</Empty>;
  return (
    <Sheet flush hint="Students whose differentiation tags give them test accommodations, who had two or more summatives in the last twelve weeks but booked none, or booked with under two days' notice. Often a student who needs a conversation, not a policy change.">
      <DataTable id="pt-acc" rows={q.data.students} rowKey={(r: any) => r.sid} findText={(r: any) => r.name} findLabel="Find a student"
        noun={["student", "students"]} empty="Everyone with test accommodations is using them."
        columns={[
          { key: "name", label: "Student", rowHeader: true, sort: (r: any) => r.name, render: (r: any) => <AppLink href={`/students/${r.sid}`}><Hl>{r.name}</Hl></AppLink> },
          { key: "tests", label: "Summatives, 12 weeks", num: true, sort: (r: any) => r.tests, render: (r: any) => r.tests },
          { key: "booked", label: "Booked", num: true, sort: (r: any) => r.booked, render: (r: any) => r.booked },
          { key: "note", label: "", render: (r: any) => <span className="u-small">{r.note}</span> },
        ]} />
    </Sheet>
  );
}
