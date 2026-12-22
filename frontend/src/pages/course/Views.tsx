// The course view's other views: grading, missing work, blind spots and
// report card readiness, as on the classic page.

import { Who } from "../../ui/mark";
import { useStored } from "../../lib/state";
import { Check, Figure, Figures, Notice, Select, Sheet } from "../../ui/basics";
import { usePanel } from "../../ui/panel";
import { DataTable, Hl } from "../../ui/table";
import { SpreadStrip } from "./charts";
import { DiffTags, SpeedGrader, Titled, days, plural, share, useCourse } from "./data";

const view = (c: ReturnType<typeof useCourse>) => c.d.views[c.d.selected.group][c.d.selected.tag];
const inTagText = (c: ReturnType<typeof useCourse>) => (c.tag === "all" ? "" : ` in ${(c.d.tags.find((x) => x.key === c.tag) || { label: "" }).label}`);

export function Grading() {
  const c = useCourse();
  const v = view(c).feedback;
  const s = v.summary;
  const low = c.d.students.thresholds.low_grade;
  const every: number[] = v.assignments.flatMap((a: any) => a.spread || []);
  const scale = { lo: Math.min(50, ...every.map((x) => Math.floor(x / 10) * 10)), hi: Math.max(100, ...every.map((x) => Math.ceil(x / 5) * 5)) };
  return (
    <>
      <Figures>
        <Figure value={s.awaiting} hot={s.awaiting > 0} label={`submissions waiting for a grade${s.awaiting ? `, across ${plural(s.assignments_awaiting, "assignment")}` : ""}`} />
        <Figure value={days(s.oldest_wait_days)} label="longest current wait" />
        <Figure value={days(s.median_turnaround_days)} label="typical time from submission to grade" />
        <Figure value={share(s.comment_rate)} label="of graded work has a comment" />
      </Figures>
      <Sheet flush>
        <DataTable id="co-grading" rows={v.assignments as any[]} rowKey={(a) => String(a.assignment_id)} noun={["assignment", "assignments"]}
          findText={(a) => a.name} findLabel="Find an assignment" empty={`Nothing has been submitted or graded${inTagText(c)} yet.`}
          columns={[
            { key: "name", label: "Assignment", rowHeader: true, sort: (a) => a.name, render: (a) => <><Titled name={a.name} url={a.url} kind={a.kind}><Hl>{a.name}</Hl></Titled>
              <div className="sg-line"><SpeedGrader assignment={a.assignment_id} label={a.awaiting ? `Grade ${a.awaiting} in SpeedGrader` : "SpeedGrader"} strong={!!a.awaiting} /></div></> },
            { key: "due", label: "Due", sort: (a) => a.due_at || "", render: (a) => <span className="u-small u-nowrap">{a.due_at ? c.date(a.due_at) : "No due date"}</span> },
            { key: "sub", label: "Submitted", num: true, sort: (a) => a.submitted, render: (a) => a.submitted },
            { key: "gr", label: "Graded", num: true, sort: (a) => a.graded, render: (a) => a.graded },
            { key: "wait", label: "Waiting", num: true, sort: (a) => a.awaiting, render: (a) => <span className={a.awaiting ? "co-hot" : "u-muted"}>{a.awaiting}</span> },
            { key: "old", label: "Longest wait", num: true, sort: (a) => a.oldest_wait_days ?? -1, render: (a) => days(a.oldest_wait_days) },
            { key: "turn", label: "Typical turnaround", num: true, sort: (a) => a.median_turnaround_days ?? -1, render: (a) => days(a.median_turnaround_days) },
            { key: "com", label: "With comments", num: true, sort: (a) => (a.graded ? a.with_comments / a.graded : -1), render: (a) => (a.graded ? share(a.with_comments / a.graded) : "–") },
            { key: "spread", label: <span title="How many graded scores fell in each 5% band; the mark underneath is the median">Scores</span>, sort: (a) => a.median_pct ?? -1,
              render: (a) => <SpreadStrip spread={a.spread} median={a.median_pct} scale={scale} low={low} /> },
          ]} />
      </Sheet>
      <p className="u-fine">Turnaround runs from submission to the last time Canvas recorded a grade, so regrading lengthens it. Paper work scored without an online submission counts as graded but has no turnaround.</p>
    </>
  );
}

export function Missing() {
  const c = useCourse();
  const v = view(c).missing;
  const s = v.summary;
  const [all, setAll] = useStored("co-missing-all", false);
  const [panel, open] = usePanel();
  const rows = (v.students as any[]).filter((r) => all || r.missing > 0 || r.late > 0);
  return (
    <>
      <Figures>
        <Figure value={s.flagged} hot={s.flagged > 0} label={`students with ${s.threshold}+ missing in the last ${s.window_days} days`} />
        <Figure value={s.with_missing} label={`of ${plural(s.students, "student")} have something missing`} />
        <Figure value={s.missing_total} label="missing assignments" />
        <Figure value={s.late_total} label="late submissions" />
      </Figures>
      <Sheet flush>
        <DataTable id="co-missing" rows={rows} rowKey={(r) => String(r.student_id)} noun={["student", "students"]} findText={(r) => r.name} findLabel="Find a student"
          selected={panel?.startsWith("student:") ? panel.slice(8) : null} onOpen={(r) => open(`student:${r.student_id}`)}
          tools={<Check checked={all} onChange={setAll}>Include students with nothing missing or late</Check>}
          empty={`Nothing missing or late${inTagText(c)} for these students.`}
          columns={[
            { key: "name", label: "Student", rowHeader: true, sort: (r) => r.name, render: (r) => <Who name={r.name} tone={r.flagged ? "red" : undefined}><Hl>{r.name}</Hl>{r.flagged ? <span className="flag" style={{ marginLeft: 6 }}>Flagged</span> : null}
              {r.sections.length ? <span className="u-fine" style={{ display: "block" }}>{r.sections.join(", ")}</span> : null}<DiffTags keys={r.diff_tags} limit={2} /></Who> },
            { key: "recent", label: `Missing, last ${s.window_days} days`, num: true, sort: (r) => r.recent_missing, render: (r) => <span className={r.flagged ? "co-hot" : r.recent_missing ? "" : "u-muted"}>{r.recent_missing}</span> },
            { key: "missing", label: "Missing, all", num: true, sort: (r) => r.missing, render: (r) => <span className={r.missing ? "" : "u-muted"}>{r.missing}</span> },
            { key: "late", label: "Late", num: true, sort: (r) => r.late, render: (r) => <span className={r.late ? "" : "u-muted"}>{r.late}</span> },
            { key: "items", label: "What's missing", render: (r) => r.missing_items.length ? (
              <ul className="co-missing-items">{r.missing_items.map((m: any) => <li key={m.assignment_id}><Titled name={m.name} url={m.url} kind={m.kind} /> <span className="u-fine">{m.due_at ? `due ${c.date(m.due_at)}` : ""}</span> <SpeedGrader assignment={m.assignment_id} student={r.student_id} /></li>)}</ul>
            ) : <span className="u-fine">Nothing missing; {plural(r.late, "late submission")}.</span> },
          ]} />
      </Sheet>
      <p className="u-fine">Canvas marks online work missing on its own. Paper and no-submission work only counts when it's marked Missing in the gradebook; Blind spots lists where that isn't happening.</p>
    </>
  );
}

const FIXES: Record<string, string> = {
  untracked_type: "To track it, set work that wasn't turned in to Missing in the gradebook, or collect it online.",
  no_due_date: "To track it, add a due date.",
  unpublished_past_due: "Publish it if students need it, or clear the due date if it isn't in use.",
};

export function Blind() {
  const c = useCourse();
  const v = view(c).blind_spots;
  const s = v.summary;
  return (
    <>
      <Figures>
        <Figure value={share(s.tracked_share)} label="of graded assignments Canvas can track as missing" />
        <Figure value={s.by_reason.untracked_type} hot={s.by_reason.untracked_type > 0} label="paper or no-submission, nothing marked missing" />
        <Figure value={s.by_reason.no_due_date} hot={s.by_reason.no_due_date > 0} label="graded but no due date" />
        <Figure value={s.by_reason.unpublished_past_due} label="unpublished and past due" />
      </Figures>
      {!v.assignments.length ? <Sheet><p className="u-empty">No blind spots. Canvas can track every graded assignment{inTagText(c)}.</p></Sheet>
        : Object.keys(v.reasons).map((reason) => {
          const rows = v.assignments.filter((a: any) => a.reason === reason);
          if (!rows.length) return null;
          return (
            <Sheet key={reason} flush title={v.reasons[reason]} hint={FIXES[reason]}>
              <div className="u-table-wrap"><table className="u-table"><tbody>{rows.map((a: any) => (
                <tr key={a.assignment_id ?? a.name}><th scope="row"><Titled name={a.name} url={a.url} kind={a.kind} /></th>
                  <td className="u-small u-nowrap">{a.due_at ? c.date(a.due_at) : "No due date"}</td>
                  <td className="u-small u-muted">{a.students_without_score ? `${plural(a.students_without_score, "student")} without a score` : ""}</td></tr>
              ))}</tbody></table></div>
            </Sheet>
          );
        })}
    </>
  );
}

export function Reports({ onPeriod }: { onPeriod: (v: string) => void }) {
  const c = useCourse();
  const r = c.d.readiness;
  if (!r) return <Notice>Report card readiness isn't available for this course.</Notice>;
  const fixN = r.fix.reduce((n: number, k: string) => n + r.counts[k], 0);
  const kind = (k: string) => !r.items[k].length ? null : (
    <Sheet key={k} title={`${r.labels[k]} (${r.counts[k]})`}>
      <ul className="co-report">{r.items[k].map((it: any, i: number) => (
        <li key={i}>{it.url ? <a href={it.url} target="_blank" rel="noopener">{it.assignment}</a> : it.assignment}
          {it.due_at ? <span className="u-muted">, due {c.date(it.due_at)}</span> : null}
          {it.students.length ? <span className="u-muted">: {it.students.join(", ")}{it.count > it.students.length ? ` and ${it.count - it.students.length} more` : ""}</span> : null}</li>
      ))}</ul>
    </Sheet>
  );
  return (
    <>
      <div className="u-row" style={{ marginBottom: 12 }}>
        <label className="u-row u-small">Grading period
          <Select auto value={r.period.key} onChange={onPeriod} aria-label="Grading period"
            options={r.periods.map((p: any) => [p.key, p.label + (p.current ? " (in progress)" : p.ended ? " (ended)" : "")] as [string, string])} /></label>
      </div>
      <Notice tone={r.ready ? "ok" : "warn"}>{r.ready ? `Ready for report cards: nothing to fix in ${r.period.label} (${r.checked} assignments that count checked).`
        : `${plural(fixN, "thing")} to fix before ${r.period.label} grades are copied to report cards.`}</Notice>
      {r.fix.map(kind)}
      {r.look.some((k: string) => r.counts[k]) ? <h3 className="u-section-h">Worth a look</h3> : null}
      {r.look.map(kind)}
      <p className="u-fine">Only work that counts toward the final grade, and only current students. “Past due, no score” means Canvas has no grade at all (not even 0): give a score or excuse it. “Not posted” grades are hidden from students and families until you post them.</p>
    </>
  );
}
