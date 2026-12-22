// Report card readiness across the school: is each course's Canvas
// gradebook finished for a grading period (readiness.py)?

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useStored } from "../../lib/state";
import { Button, Check, Loading, Notice, Select, Sheet, Tag, plural, Help } from "../../ui/basics";
import { DataTable, Hl } from "../../ui/table";
import { toast } from "../../ui/toast";

export function Reports({ date }: { date: (iso?: string) => string }) {
  const [period, setPeriod] = useStored("sp-rc-period", "");
  const [onlyFix, setOnlyFix] = useStored("sp-rc-only", false);
  const q = useQuery<any>({ queryKey: [`/api/support/readiness${period ? `?period=${encodeURIComponent(period)}` : ""}`], placeholderData: keepPreviousData, staleTime: 5 * 60_000 });
  if (q.isPending) return <Loading label="Checking every course's gradebook…" />;
  if (q.error) return <Notice tone="error">{(q.error as Error).message}</Notice>;
  const d = q.data;
  const fixN = (x: any) => d.fix.reduce((n: number, k: string) => n + (x.counts[k] || 0), 0);
  const ready = d.rows.filter((x: any) => x.ready).length;
  const rows = d.rows.filter((x: any) => !onlyFix || !x.ready);
  const copy = async () => {
    const groups: Record<string, any[]> = {};
    d.rows.filter((x: any) => !x.ready).forEach((x: any) => (x.teachers.length ? x.teachers : ["No teacher listed"]).forEach((t: string) => { (groups[t] ||= []).push(x); }));
    const text = Object.keys(groups).sort().map((t) => `${t}\n${groups[t].map((x) => `- ${x.name}: ${d.fix.filter((k: string) => x.counts[k]).map((k: string) => `${x.counts[k]} ${d.labels[k].toLowerCase()}`).join("; ")}`).join("\n")}`).join("\n\n");
    try { await navigator.clipboard.writeText(`Gradebook check, ${d.period}: what's left to grade in Canvas\n\n${text}`.trim()); toast("Copied: a list by teacher of what's left."); } catch { toast("Your browser blocked copying.", { kind: "error" }); }
  };
  return (
    <>
      <p className="sp-lede"><Help text={`Is each course's Canvas gradebook finished? Grades don't flow to Blackbaud, so this is what to fix before they're copied over. Only work that counts toward the grade, and only current students.`} /></p>
      <p className="u-small" role="status"><strong>{ready} of {plural(d.rows.length, "course")}</strong> ready for {d.period}.{d.not_in_period ? ` ${d.not_in_period === 1 ? "1 course doesn't" : `${d.not_in_period} courses don't`} use this grading period.` : ""}</p>
      <Sheet flush>
        <DataTable<any> id="sp-reports" rows={rows} rowKey={(x) => String(x.course_id ?? x.name)} noun={["course", "courses"]}
          findText={(x) => `${x.name} ${x.code || ""} ${x.teachers.join(" ")}`} findLabel="Find a course or teacher"
          empty={onlyFix ? `Every course is ready for ${d.period}.` : "No courses match."}
          tools={<>
            <Select auto value={d.period} onChange={setPeriod} aria-label="Grading period" options={d.periods.map((p: string) => [p, p] as [string, string])} />
            <Check checked={onlyFix} onChange={setOnlyFix}>Only courses with something to fix</Check>
            <Button variant="quiet" onClick={copy}>Copy a list for teachers</Button>
          </>}
          columns={[
            { key: "name", label: "Course", rowHeader: true, sort: (x) => x.name, render: (x) => <><Hl>{x.name}</Hl><span className="u-fine" style={{ display: "block" }}><Hl>{x.teachers.join(", ") || "No teacher listed"}</Hl></span></> },
            { key: "state", label: "To fix", sort: (x) => fixN(x), render: (x) => <span className="u-chips">{x.ready ? <Tag tone="green">Ready</Tag> : d.fix.filter((k: string) => x.counts[k]).map((k: string) => <Tag key={k} tone="amber">{x.counts[k]} {d.labels[k].toLowerCase()}</Tag>)}
              {d.look.filter((k: string) => x.counts[k]).map((k: string) => <Tag key={k}>{x.counts[k]} {d.labels[k].toLowerCase()}</Tag>)}</span> },
            { key: "what", label: "What", render: (x) => (
              <details className="sp-rc"><summary>{x.ready ? "Look" : "Show what's left"}</summary>
                {[...d.fix, ...d.look].filter((k: string) => x.items[k].length).map((k: string) => (
                  <div key={k}><h4 className="u-label">{d.labels[k]}</h4><ul className="u-small">{x.items[k].map((it: any, i: number) => (
                    <li key={i}>{it.url ? <a href={it.url} target="_blank" rel="noopener">{it.assignment}</a> : it.assignment}{it.due_at ? <span className="u-muted">, due {date(it.due_at)}</span> : null}
                      {it.students.length ? <span className="u-muted">: {it.students.join(", ")}{it.count > it.students.length ? ` and ${it.count - it.students.length} more` : ""}</span> : null}</li>
                  ))}</ul></div>
                ))}
                <a href={x.gradebook} target="_blank" rel="noopener" className="u-small">Open the gradebook in Canvas</a>
              </details>
            ) },
          ]} />
      </Sheet>
    </>
  );
}
