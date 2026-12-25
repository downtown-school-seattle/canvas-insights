// The course's students: flags, grades and comments at a glance, and each
// student opened beside the list with every grade and comment.

import { flagEdge, flagLevel, flagGroup, FLAG_GROUPS } from "../../ui/flags";
import { Who } from "../../ui/mark";
import { useState } from "react";
import { useStored } from "../../lib/state";
import { Button, Check, Notice, Sheet, Tag } from "../../ui/basics";
import { PanelSection, SidePanel, usePanel } from "../../ui/panel";
import { DataTable, Hl } from "../../ui/table";
import { toast } from "../../ui/toast";
import { Sparkline, TrendChart, trendPoints } from "./charts";
import { DiffTags, SpeedGrader, Titled, average, pct, plural, useCourse, type Row, type Student } from "./data";

const inTag = (tag: string) => (r: Row) => tag === "all" || (r.tags || []).includes(tag);
const hasComments = (r: Row) => r.comments.length > 0 || r.rubric.some((m) => m.comments);

export function Students() {
  const { d, tag } = useCourse();
  const sv = d.students;
  const t = sv.thresholds;
  const [flag, setFlag] = useStored("co-flag", "");
  const [panel, open] = usePanel();
  const scope = sv.students.filter((s) => d.selected.group === "all" || s.group_keys.includes(d.selected.group));
  const counts: Record<string, number> = {};
  for (const s of scope) for (const f of s.flags) counts[f.key] = (counts[f.key] || 0) + 1;
  const flagged = scope.filter((s) => s.flags.length).length;
  const group = d.groups.find((g) => g.key === d.selected.group);
  const withTags = scope.some((s) => s.diff_tags.length);
  const rows = scope.filter((s) => !flag || s.flags.some((f) => f.key === flag));
  const tagged = (s: Student) => s.feedback.filter(inTag(tag));
  const tagLabel = (d.tags.find((x) => x.key === tag) || { label: "All work" }).label;

  return (
    <>
      <p className="co-lede">
        {group && group.type !== "all" ? <><span className="dtag big">{group.label}</span> </> : null}
        {flagged ? <><strong className="co-attn">{plural(flagged, "student")}</strong> of {scope.length} may need support. Open a student to see why, along with every grade and comment.</>
          : <>No support flags for these {plural(scope.length, "student")}. Open a student to see every grade and comment.</>}
      </p>
      {d.diff_tags_note ? <Notice>Differentiation tags aren't showing: {d.diff_tags_note}.</Notice> : null}
      <Sheet flush>
        <DataTable id={`co-students`} rows={rows} rowKey={(s) => String(s.student_id)} rowClass={(s) => flagEdge(s.flags)} group={{ of: (s) => flagGroup(s.flags), order: FLAG_GROUPS }} selected={panel?.startsWith("student:") ? panel.slice(8) : null}
          onOpen={(s) => open(`student:${s.student_id}`)} noun={["student", "students"]}
          findText={(s) => [s.name, ...tagged(s).flatMap((r) => [r.name, ...r.comments.map((c) => c.text), ...r.rubric.map((m) => m.comments || "")])].join(" ")}
          findLabel="Find a student or assignment"
          tools={<div className="u-chips" role="group" aria-label="Show students">
            <button type="button" className="u-chip" aria-pressed={!flag} onClick={() => setFlag("")}>Everyone <span className="u-fine">{scope.length}</span></button>
            {Object.keys(sv.flag_labels).filter((k) => counts[k]).map((k) => (
              <button key={k} type="button" className="u-chip co-flagchip" aria-pressed={flag === k} onClick={() => setFlag(flag === k ? "" : k)}>{sv.flag_labels[k]} <span className="u-fine">{counts[k]}</span></button>
            ))}
          </div>}
          empty="No students have this flag."
          columns={[
            { key: "name", label: "Student", rowHeader: true, sort: (s) => s.sortable_name.toLowerCase(), render: (s) => <Who name={s.name}><Hl>{s.name}</Hl>{s.sections.length ? <span className="u-fine u-line">{s.sections.join(", ")}</span> : null}</Who> },
            ...(withTags ? [{ key: "tags", label: "Tags", sort: (s: Student) => (s.diff_tags.length ? "0" + s.diff_tags.join() : "1"), render: (s: Student) => <DiffTags keys={s.diff_tags} limit={2} /> }] : []),
            { key: "grade", label: "Canvas grade", num: true, sort: (s) => (s.current_score === null ? -1 : s.current_score), render: (s) => <span className={s.current_score !== null && s.current_score < t.low_grade ? "co-hot" : ""}>{pct(s.current_score)}</span> },
            { key: "avg", label: tag === "all" ? "Average" : `${tagLabel} avg`, num: true, sort: (s) => average(tagged(s)) ?? -1,
              render: (s) => <span className="co-avg"><Sparkline points={trendPoints(tagged(s))} low={t.low_grade} />{pct(average(tagged(s)))}</span> },
            { key: "comments", label: "Comments", num: true, sort: (s) => s.comment_count, render: (s) => <span className={s.comment_count ? "" : "u-muted"}>{s.comment_count}</span> },
            { key: "flags", label: "Flags", sort: (s) => s.flags.length, render: (s) => s.flags.length ? <span className="co-flags">{s.flags.map((f) => <span key={f.key} className={`flag ${flagLevel(f.key)}`} title={f.detail}>{f.label}</span>)}</span> : <span className="u-zero"><span aria-hidden="true">–</span><span className="u-hide">No flags</span></span> },
          ]} />
      </Sheet>
      <details className="co-help">
        <summary>How flags work</summary>
        <ul>
          <li>Missing work: {t.missing} or more missing in the last {t.window_days} days.</li>
          <li>Low grade: Canvas current grade below {t.low_grade}%.</li>
          <li>Low summative average: below {t.low_summative}% on summative work.</li>
          <li>Scores dropping: the last {t.decline_window} scores average {t.decline_points} or more points below the {t.decline_window} before them.</li>
          <li>Often late: {t.late} or more late in the last {t.window_days} days.</li>
          <li>Nothing turned in lately: none of the work due in the last {t.window_days} days has been turned in or scored.</li>
          <li>Averages are points earned over points possible. Comments include rubric comments. Your school sets these thresholds.</li>
        </ul>
      </details>
    </>
  );
}

function Score({ r, low }: { r: Row; low: number }) {
  return (
    <span className="score">
      {r.late ? <span className="tag-late">Late</span> : null}
      {r.missing ? <span className="tag-missing">Missing</span> : null}
      {r.excused ? <span className="none">Excused</span> : r.score === null || r.score === undefined ? (r.missing ? null : <span className="none">Not scored</span>) : <>
        <span className="frac">{r.points ? `${Number.isInteger(r.score) ? r.score : r.score.toFixed(1)} / ${r.points}` : String(r.score)}</span>
        {r.points ? <span className={"pct" + ((r.pct ?? 100) < low ? " low" : "")}>{pct(r.pct)}</span> : null}
      </>}
    </span>
  );
}

export function StudentPanel({ id, onClose }: { id: number; onClose: () => void }) {
  const { d, tag, date } = useCourse();
  const [onlyComments, setOnlyComments] = useStored("co-only-comments", false);
  const [, open] = usePanel();
  const [copied, setCopied] = useState(false);
  const list = d.students.students;
  const i = list.findIndex((s) => s.student_id === id);
  const st = list[i];
  if (!st) return <SidePanel title="Not in this course" onClose={onClose}><p>That student isn't in this course's current list.</p></SidePanel>;
  const t = d.students.thresholds;
  const tagged = st.feedback.filter(inTag(tag));
  const rows = onlyComments ? tagged.filter(hasComments) : tagged;
  const inTagText = tag === "all" ? "" : ` in ${(d.tags.find((x) => x.key === tag) || { label: "" }).label}`;
  const copy = async () => {
    const out = [st.name];
    for (const r of rows) {
      const lines = r.comments.filter((c) => !c.by_student).map((c) => `- ${c.text}`).concat(r.rubric.filter((m) => m.comments).map((m) => `- ${m.criterion}: ${m.comments}`));
      if (lines.length) out.push("", r.name + (r.pct !== null && r.pct !== undefined ? ` (${pct(r.pct)})` : ""), ...lines);
    }
    try { await navigator.clipboard.writeText(out.join("\n")); setCopied(true); setTimeout(() => setCopied(false), 2500); } catch { toast("Your browser blocked copying.", { kind: "error" }); }
  };
  return (
    <SidePanel kicker={st.sections.join(", ") || "Student"} title={st.name} onClose={onClose}
      onPrev={i > 0 ? () => open(`student:${list[i - 1].student_id}`) : undefined} onNext={i < list.length - 1 ? () => open(`student:${list[i + 1].student_id}`) : undefined}>
      {st.flags.length ? <PanelSection title="Why they're flagged"><ul className="co-why">{st.flags.map((f) => <li key={f.key}><strong>{f.label}.</strong> {f.detail}.</li>)}</ul></PanelSection> : null}
      {st.diff_tags.length ? <PanelSection title="Tags"><DiffTags keys={st.diff_tags} /></PanelSection> : null}
      <PanelSection title="Averages">
        <div className="co-avgs">
          <span>Canvas grade <b className={st.current_score !== null && st.current_score < t.low_grade ? "co-hot" : ""}>{pct(st.current_score)}</b></span>
          <span>Summative <b>{pct(st.averages.S)}</b></span><span>Formative <b>{pct(st.averages.F)}</b></span><span>All work <b>{pct(st.averages.all)}</b></span>
        </div>
        <TrendChart points={trendPoints(tagged)} low={t.low_grade} date={date} />
      </PanelSection>
      <PanelSection title={`Work${inTagText}`}>
        <div className="u-row between" style={{ marginBottom: 8 }}>
          <Check checked={onlyComments} onChange={setOnlyComments}>Only work with comments</Check>
          {st.comment_count ? <Button variant="quiet" size="small" onClick={copy}>{copied ? "Copied" : "Copy comments"}</Button> : null}
        </div>
        {rows.length ? (
          <ul className="co-entries">
            {rows.map((r) => (
              <li key={r.assignment_id} className="co-entry">
                <div className="co-entry-top">
                  <div><Titled name={r.name} url={r.url} kind={r.kind} />{r.due_at ? <span className="u-fine"> due {date(r.due_at)}</span> : null}</div>
                  <span className="co-entry-right"><Score r={r} low={t.low_grade} /><SpeedGrader assignment={r.assignment_id} student={st.student_id} /></span>
                </div>
                {r.comments.map((c, n) => <blockquote key={n} className={"note-in-margin" + (c.by_student ? " student" : "")}><p>{c.text}</p><cite>{c.by_student ? "Student" : c.author || "Teacher"}{c.at ? `, ${date(c.at)}` : ""}</cite></blockquote>)}
                {r.rubric.filter((m) => m.comments || (m.points !== null && m.points !== undefined)).length ? (
                  <ul className="rubric" aria-label="Rubric">{r.rubric.filter((m) => m.comments || (m.points !== null && m.points !== undefined)).map((m, n) => (
                    <li key={n}><span className="crit">{m.criterion}</span>{m.points !== null && m.points !== undefined ? <span className="pts">{m.points} pts</span> : null}{m.comments ? <span className="rc">{m.comments}</span> : null}</li>
                  ))}</ul>
                ) : null}
              </li>
            ))}
          </ul>
        ) : <p className="u-muted u-small">{onlyComments ? `No comments on work${inTagText} yet.` : `No scored or commented work${inTagText} yet.`}</p>}
      </PanelSection>
      {st.flags.length === 0 ? <Tag tone="green">No flags</Tag> : null}
    </SidePanel>
  );
}
