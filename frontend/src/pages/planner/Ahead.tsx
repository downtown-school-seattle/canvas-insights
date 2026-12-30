// Looking ahead: next year's and the year after's sections and teachers, from
// students' 4-year plans, and which graduation requirements plans don't cover
// yet. For the people who keep the planner. An estimate, and it says so.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api } from "../../lib/api";
import { Button, Empty, Figure, Figures, Labelled, Loading, Notice, NumberInput, PageHead, Sheet, Tag, plural, Help } from "../../ui/basics";
import { Segmented } from "../../ui/pick";
import { DataTable, Hl } from "../../ui/table";
import { toast } from "../../ui/toast";
import { appName } from "../../lib/boot";

const KEY = "/api/planner/ahead";

export function Ahead({ tabs, school }: { tabs: React.ReactNode; school?: string }) {
  const q = useQuery<any>({ queryKey: [KEY] });
  const [pick, setPick] = useState("");
  useEffect(() => { document.title = `Looking ahead · ${appName()}`; }, []);
  const head = <><PageHead kicker={school || "4-year plan"} title="Looking ahead" />{tabs}</>;
  if (q.isPending) return <>{head}<Loading /></>;
  if (q.error) return <>{head}<Notice tone="error">{(q.error as Error).message}</Notice></>;
  const d = q.data;
  const year = d.years.find((y: any) => y.label === pick) || d.years[0];
  return (
    <div className="pl-ahead">
      {head}
      <p className="u-lede"><Help text={`How many sections and teachers next year and the year after might need, from what students have planned. Students who haven't planned a year yet, and new students, are counted the way planned students in their grade chose. An estimate to start from, not a schedule.`} /></p>
      <div className="u-row between pl-ahead-pick">
        <Segmented label="School year" value={year.label} onChange={setPick} options={d.years.map((y: any) => [y.label, y.label] as const)} />
      </div>
      <Figures>
        <Figure value={year.enrolled} label={`students${year.incoming ? `, ${year.incoming} new` : ""}`} />
        <Figure value={`${year.planned_students} of ${year.enrolled - year.incoming}`} label="have planned this year" />
        <Figure value={year.sections} label="sections" />
        <Figure value={year.teachers} label="teachers' worth" />
      </Figures>
      {year.no_share_grades.length ? <Notice tone="warn">No one in grade {year.no_share_grades.join(" or ")} has planned {year.label} yet, so those students aren't in the course counts.</Notice> : null}
      <Settings key={JSON.stringify(d.settings) + year.label} year={year} settings={d.settings} />
      <Sheet title="By department" hint={`Teachers' worth is sections over ${plural(d.settings.per_teacher, "section")} a teacher.`} flush>
        <DataTable id="pl-ahead-dept" rows={year.departments} rowKey={(r: any) => r.department} noun={["department", "departments"]}
          empty="No one has planned this year yet."
          columns={[
            { key: "d", label: "Department", rowHeader: true, sort: (r: any) => r.department, render: (r: any) => r.department },
            { key: "c", label: "Courses", num: true, sort: (r: any) => r.courses, render: (r: any) => r.courses },
            { key: "s", label: "Sections", num: true, sort: (r: any) => r.sections, render: (r: any) => r.sections },
            { key: "t", label: "Teachers' worth", num: true, sort: (r: any) => r.teachers, render: (r: any) => r.teachers },
          ]} />
      </Sheet>
      <Sheet title="By course" hint="Section sizes come from that year's Scheduler setup where a course has one." flush>
        <DataTable id="pl-ahead-course" rows={year.courses} rowKey={(r: any) => r.code || r.name} noun={["course", "courses"]}
          findText={(r: any) => `${r.code} ${r.name} ${r.department}`} findLabel="Find a course" empty="No one has planned this year yet."
          columns={[
            { key: "n", label: "Course", rowHeader: true, sort: (r: any) => r.name, render: (r: any) => <><Hl>{r.name}</Hl>{r.code && r.code !== r.name ? <span className="u-fine pl-ahead-code"> {r.code}</span> : null}</> },
            { key: "d", label: "Department", phone: false, sort: (r: any) => r.department, render: (r: any) => r.department },
            { key: "p", label: "Planned", num: true, sort: (r: any) => r.planned, render: (r: any) => r.planned },
            { key: "e", label: "Estimate", num: true, sort: (r: any) => r.estimate, render: (r: any) => r.estimate },
            { key: "c", label: "Per section", num: true, sort: (r: any) => r.capacity, render: (r: any) => <>{r.capacity}{r.from_scheduler ? <> <Tag>Scheduler</Tag></> : null}</> },
            { key: "s", label: "Sections", num: true, sort: (r: any) => r.sections, render: (r: any) => r.sections },
          ]} />
      </Sheet>
      <Gaps gaps={d.gaps} />
    </div>
  );
}

const byGrade = (m: Record<string, number>) => Object.entries(m).map(([g, n]) => `${n} in ${g}th`).join(", ");

function Settings({ year: y, settings }: { year: any; settings: any }) {
  const qc = useQueryClient();
  const year: string = y.label;
  const fromRavenna = y.incoming_from !== "entered" && !!y.ravenna_by_grade;
  const [size, setSize] = useState<number | "">(settings.size);
  const [per, setPer] = useState<number | "">(settings.per_teacher);
  // Empty means "Ravenna's numbers" where Ravenna has them; a number typed here replaces them (all in 9th).
  const [incoming, setIncoming] = useState<number | "">(settings.incoming?.[year] ?? (y.ravenna_by_grade ? "" : 0));
  const [busy, setBusy] = useState(false);
  useEffect(() => { setIncoming(settings.incoming?.[year] ?? (y.ravenna_by_grade ? "" : 0)); }, [year, settings, y.ravenna_by_grade]);
  const save = async (useRavenna = false) => {
    setBusy(true);
    try {
      const value = useRavenna || (incoming === "" && y.ravenna_by_grade) ? null : incoming || 0;
      const got = await api(KEY, { size, per_teacher: per, incoming: { ...settings.incoming, [year]: value } });
      qc.setQueryData([KEY], got);
      toast("Worked out again");
    } catch (e) {
      toast((e as Error).message, { kind: "error" });
    } finally {
      setBusy(false);
    }
  };
  return (
    <Sheet title="What it assumes" tone="plain">
      <div className="u-form-grid pl-ahead-set">
        <Labelled label={`New students expected in ${year}`}
          hint={fromRavenna ? `From Ravenna: ${byGrade(y.ravenna_by_grade)}. Type a number to use it instead (counted in grade 9).`
            : y.ravenna_by_grade ? `Ravenna says ${byGrade(y.ravenna_by_grade)}. Clear this to use Ravenna's numbers.` : "Counted in grade 9."}>
          {(i) => <NumberInput id={i} min={0} max={500} value={incoming} onChange={setIncoming} placeholder={fromRavenna ? String(y.incoming) : undefined} />}</Labelled>
        <Labelled label="Students per section" hint="Where the Scheduler has no size.">{(i) => <NumberInput id={i} min={1} max={60} value={size} onChange={setSize} />}</Labelled>
        <Labelled label="Sections a teacher takes">{(i) => <NumberInput id={i} min={1} max={10} value={per} onChange={setPer} />}</Labelled>
      </div>
      <span className="u-row">
        <Button busy={busy} onClick={() => save()}>Work it out again</Button>
        {y.incoming_from === "entered" && y.ravenna_by_grade ? <Button variant="quiet" onClick={() => save(true)}>Use Ravenna's numbers</Button> : null}
      </span>
    </Sheet>
  );
}

function Gaps({ gaps }: { gaps: any[] }) {
  return (
    <Sheet title="Graduation requirements plans don't cover yet" hint="By class year: students whose plans leave a requirement short, and which requirements.">
      {gaps.length ? (
        <ul className="pl-ahead-gaps">
          {gaps.map((g) => {
            const top = Object.entries(g.by_requirement as Record<string, number>).sort((a, b) => b[1] - a[1]);
            return (
              <li key={g.class_of}>
                <div className="u-row between"><strong>Class of {g.class_of}</strong><span className="u-small">{g.short} of {plural(g.students, "student")} short</span></div>
                {top.length ? <p className="u-small pl-ahead-reqs">{top.map(([n, c]) => `${n} (${c})`).join(", ")}</p> : <p className="u-small pl-ahead-reqs">Every plan covers every requirement.</p>}
              </li>
            );
          })}
        </ul>
      ) : <Empty>No current students with a class year yet.</Empty>}
    </Sheet>
  );
}
