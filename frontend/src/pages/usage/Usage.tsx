// Usage: how many people open each part of Insights each week, and what the
// records say about whether it's working. Insights admins only.

import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { remember } from "../../shell/Find";
import { Loading, Notice, PageHead, Sheet } from "../../ui/basics";
import { Segmented } from "../../ui/pick";
import { appName } from "../../lib/boot";

const AREAS: Record<string, string> = { recovery: "Work recovery", requests: "Requests", eap: "Academic support", counseling: "College counseling", planner: "4-year plan", summary: "Summary email" };

function weekLabel(w: string) {  // "2026-W49" -> "Nov 30"
  const [y, n] = w.split("-W").map(Number);
  const jan4 = new Date(Date.UTC(y, 0, 4));
  const monday = new Date(jan4.getTime() - ((jan4.getUTCDay() + 6) % 7) * 86400000 + (n - 1) * 7 * 86400000);
  return monday.toLocaleDateString(undefined, { month: "short", day: "numeric", timeZone: "UTC" });
}

export default function Usage() {
  const q = useQuery<any>({ queryKey: ["/api/usage"] });
  const [role, setRole] = useState<"staff" | "student">("staff");
  useEffect(() => { document.title = `Usage · ${appName()}`; remember("Usage"); }, []);
  if (q.isPending) return <><PageHead title="Usage" /><Loading /></>;
  if (q.error) return <><PageHead title="Usage" /><Notice tone="error">{(q.error as Error).message}</Notice></>;
  const d = q.data;
  const rows = d.weeks.filter((r: any) => r.role === role);
  const weeks = [...new Set<string>(d.weeks.map((r: any) => r.week))].sort();
  const areas = Object.keys(d.labels).filter((a) => rows.some((r: any) => r.area === a));
  const max = Math.max(1, ...rows.map((r: any) => r.people));
  const groups: Record<string, any[]> = {};
  d.outcomes.forEach((o: any) => { (groups[o.area] = groups[o.area] || []).push(o); });
  return (
    <div className="usage-page">
      <PageHead title="Usage" />
      <div className="u-stack">
        <Sheet title="Who opens what" hint="Different people who opened each part, by week (hover for page opens). Counted when a page opens, not each click inside it."
          className="usage-opens">
          <div className="usage-pick"><Segmented label="Who" value={role} onChange={setRole} options={[["staff", "Staff"], ["student", "Students"]]} /></div>
          {!weeks.length ? <p className="u-muted">Nothing counted yet. Page opens are counted from this deploy on.</p>
            : !areas.length ? <p className="u-muted">{role === "student" ? "No students have opened Insights yet." : "No staff have opened Insights yet."}</p>
              : <div className="u-table-wrap" tabIndex={0} role="region" aria-label="People each week"><table className="usage-t">
                <thead><tr><th scope="col">People each week</th>{weeks.map((w) => <th key={w} scope="col" className="num">{weekLabel(w)}</th>)}</tr></thead>
                <tbody>{areas.map((a) => <tr key={a}><th scope="row">{d.labels[a]}</th>{weeks.map((w) => {
                  const r = rows.find((x: any) => x.area === a && x.week === w);
                  if (!r) return <td key={w} className="num zero">–</td>;
                  return <td key={w} className={`num heat h${Math.min(4, Math.ceil((r.people / max) * 4))}`} title={`${r.opens} opens by ${r.people} ${r.people === 1 ? "person" : "people"}`}>{r.people}</td>;
                })}</tr>)}</tbody>
              </table></div>}
        </Sheet>
        <h2 className="u-section-h">Is it working? The last {d.window_days} days</h2>
        <div className="pr-grid">{Object.keys(AREAS).filter((a) => groups[a]).map((a) => (
          <Sheet key={a} title={AREAS[a]}>
            <dl className="outcomes">{groups[a].flatMap((o: any) => [<dt key={`t${o.measure}`}>{o.measure}</dt>,
              <dd key={`d${o.measure}`}><strong>{o.value === null || o.value === undefined ? "–" : String(o.value)}</strong>{o.note ? <span className="u-muted u-small"> {o.note}</span> : null}</dd>])}</dl>
          </Sheet>
        ))}</div>
        <p className="u-fine">Counts only, never who: each person becomes a code that changes every week, so nobody's activity can be looked up. Outcomes come from the records Insights already keeps, over the last few months.</p>
      </div>
    </div>
  );
}
