// Over the years: students joining and leaving mid-year, by school year,
// grade and reason, from the arrival and exit checklists (staff aren't counted).

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Empty, Figure, Figures, Help, Loading, Notice, Sheet } from "../../ui/basics";
import { Segmented } from "../../ui/pick";
import { DataTable } from "../../ui/table";

const GRADE = (g: string) => (g === "?" ? "Grade not known" : `Grade ${g}`);

export function Years() {
  const q = useQuery<any>({ queryKey: ["/api/transitions/years"] });
  const [pick, setPick] = useState("");
  if (q.isPending) return <Loading />;
  if (q.error) return <Notice tone="error">{(q.error as Error).message}</Notice>;
  const years: any[] = q.data.years;
  if (!years.length) return <Sheet><Empty title="Nothing to count yet">Each arrival and exit checklist is counted here by school year, grade and reason.</Empty></Sheet>;
  const year = years.find((y) => y.year === pick) || years[0];
  const grades = Object.entries(year.grades as Record<string, { arrival: number; exit: number }>)
    .map(([g, v]) => ({ g, ...v })).sort((a, b) => (a.g === "?" ? 99 : Number(a.g)) - (b.g === "?" ? 99 : Number(b.g)));
  return (
    <div className="u-stack tr-years">
      <p className="tr-lede"><Help text="Students who joined or left partway through a year, counted from the checklists. Give a reason when you start one, or on the checklist later, and it's counted here." /></p>
      <Sheet title="Each year" flush>
        <DataTable id="tr-years" rows={years} rowKey={(y: any) => y.year} noun={["year", "years"]}
          columns={[
            { key: "y", label: "School year", rowHeader: true, sort: (y: any) => y.year, render: (y: any) => y.year },
            { key: "a", label: "Joined", num: true, sort: (y: any) => y.arrival, render: (y: any) => y.arrival },
            { key: "e", label: "Left", num: true, sort: (y: any) => y.exit, render: (y: any) => y.exit },
            { key: "n", label: "Net", num: true, sort: (y: any) => y.arrival - y.exit, render: (y: any) => { const n = y.arrival - y.exit; return n > 0 ? `+${n}` : n < 0 ? `−${-n}` : "0"; } },
          ]} />
      </Sheet>
      {years.length > 1 ? <div className="tr-years-pick"><Segmented label="School year" value={year.year} onChange={setPick} options={years.slice(0, 6).map((y) => [y.year, y.year] as const)} /></div> : null}
      <Figures>
        <Figure value={year.arrival} label={`joined in ${year.year}`} />
        <Figure value={year.exit} label={`left in ${year.year}`} />
      </Figures>
      <div className="tr-years-two">
        <Reasons title="Why students left" counts={year.reasons.exit} total={year.exit} />
        <Reasons title="Why students joined" counts={year.reasons.arrival} total={year.arrival} />
      </div>
      <Sheet title="By grade" flush>
        <DataTable id="tr-years-grade" rows={grades} rowKey={(r: any) => r.g} noun={["grade", "grades"]}
          columns={[
            { key: "g", label: "Grade", rowHeader: true, sort: (r: any) => (r.g === "?" ? 99 : Number(r.g)), render: (r: any) => GRADE(r.g) },
            { key: "a", label: "Joined", num: true, sort: (r: any) => r.arrival, render: (r: any) => r.arrival },
            { key: "e", label: "Left", num: true, sort: (r: any) => r.exit, render: (r: any) => r.exit },
          ]} />
      </Sheet>
    </div>
  );
}

function Reasons({ title, counts, total }: { title: string; counts: Record<string, number>; total: number }) {
  const rows = Object.entries(counts).sort((a, b) => (a[0] === "Not given" ? 1 : b[0] === "Not given" ? -1 : b[1] - a[1]));
  return (
    <Sheet title={title}>
      {rows.length ? (
        <ul className="tr-reasons">
          {rows.map(([r, n]) => (
            <li key={r} className={r === "Not given" ? "none" : undefined}>
              <span className="tr-reason-name">{r}</span>
              <span className="tr-reason-n">{n}</span>
              <span className="tr-reason-bar" aria-hidden="true"><span style={{ width: `${total ? (100 * n) / total : 0}%` }} /></span>
            </li>
          ))}
        </ul>
      ) : <p className="u-small u-muted">None this year.</p>}
    </Sheet>
  );
}
