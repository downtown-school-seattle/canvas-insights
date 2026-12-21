import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate } from "react-router";
import { Button, Figure, Figures, Issues, Notice, Sheet, Tag, plural } from "../../ui/basics";
import { DataTable } from "../../ui/table";
import { toast } from "../../ui/toast";
import { useSched } from "./data";

export function Overview() {
  const { D, qs, send, names } = useSched();
  const nav = useNavigate();
  const s = D.setup;
  const sections = s.courses.reduce((n, c) => n + c.sections, 0);
  const reqs = D.students.reduce((n, st) => n + st.requests.length, 0);
  const [starting, setStarting] = useState("");
  const [err, setErr] = useState("");
  const stops = D.issues.filter((i) => i.level === "stop");
  const warns = D.issues.filter((i) => i.level === "warn");
  const start = async (from: string) => {
    setStarting(from);
    setErr("");
    try {
      const out = await send<{ message?: string }>("/api/scheduler/start", { from });
      toast(out.message || "Started.");
      nav("/scheduler/courses" + qs);
    } catch (e) { setErr((e as Error).message); } finally { setStarting(""); }
  };
  const conflicts = useQuery<{ pairs: { a_name: string; b_name: string; students: number; singletons: number }[] }>({
    queryKey: [`/api/scheduler/conflicts${qs}`], enabled: !!(D.students.length && s.courses.length),
  });
  const demand = D.demand.filter((d) => d.first || d.alternate || d.seats);
  const cmap = Object.fromEntries(s.courses.map((c) => [c.id, c]));

  return (
    <>
      <Figures>
        <Figure value={s.courses.length} label="courses" />
        <Figure value={sections} label="sections" />
        <Figure value={s.teachers.length} label="teachers" />
        <Figure value={D.students.length} label="students" />
        <Figure value={reqs} label="requests" />
      </Figures>
      {!s.exists ? (
        <Sheet title={`Start ${D.year}`} hint="Begin from what Insights already knows, then adjust. Nothing is final until you export it.">
          <div className="u-row">
            {D.has_previous ? <Button variant="primary" busy={starting === "previous" && "Starting…"} onClick={() => start("previous")}>Copy an earlier year's setup</Button> : null}
            <Button variant={D.has_previous ? "default" : "primary"} busy={starting === "insights" && "Starting…"} onClick={() => start("insights")}
              title="Courses, sections and teachers from the scope & sequence's copy of Canvas, plus the 4-year planner's course list">Start from this year's courses</Button>
            <Link className="u-btn quiet" to={"/scheduler/blocks" + qs}>Start from scratch</Link>
          </div>
          {err ? <Notice tone="error">{err}</Notice> : null}
        </Sheet>
      ) : null}
      <Sheet title={stops.length ? "Before you can build" : "Ready to build"} hint={stops.length ? undefined : "Everything needed is here. Warnings below are worth a look first."}>
        <div className="u-stack">
          <Issues items={[...stops, ...warns]} />
          {!stops.length ? <div><Link className="u-btn primary" to={"/scheduler/build" + qs}>Build the schedule</Link></div> : null}
        </div>
      </Sheet>
      {demand.length ? (
        <Sheet flush title="Requests and seats" hint="How many asked for each course, against the seats its sections hold. A course over its seats needs another section (or a bigger one).">
          <DataTable id="sched-seats" rows={demand} rowKey={(d) => d.course} findText={(d) => `${cmap[d.course]?.name || ""} ${cmap[d.course]?.code || ""}`} findLabel="Find a course" noun={["course", "courses"]}
            rowClass={(d) => (d.first > d.seats_max ? "hot" : undefined)}
            columns={[
              { key: "c", label: "Course", rowHeader: true, sort: (d) => names.course(d.course), render: (d) => <><Link to={`/scheduler/courses${qs}&panel=course:${encodeURIComponent(d.course)}`}>{names.course(d.course)}</Link> <span className="u-fine">{names.code(d.course)}</span></> },
              { key: "a", label: "Asked", num: true, sort: (d) => d.first, render: (d) => d.first },
              { key: "alt", label: "As an alternate", num: true, sort: (d) => d.alternate, render: (d) => d.alternate || "" },
              { key: "s", label: "Sections", num: true, sort: (d) => cmap[d.course]?.sections || 0, render: (d) => { const c = cmap[d.course]; return c ? (c.sections === c.sections_max ? c.sections : `${c.sections}–${c.sections_max}`) : ""; } },
              { key: "seats", label: "Seats", num: true, sort: (d) => d.seats_max, render: (d) => d.seats_max },
              { key: "fill", label: "Full", sort: (d) => d.first / Math.max(1, d.seats_max), render: (d) => <SeatBar asked={d.first} seats={d.seats_max} /> },
            ]} />
        </Sheet>
      ) : null}
      <Sheet flush title="Courses asked for together" hint="Pairs many students want in the same year. A course that runs once (a singleton) can't share a block with another the same students need.">
        {!(D.students.length && s.courses.length) ? <p className="u-empty">Add courses and students first.</p>
          : conflicts.isPending ? <p className="u-empty">Loading…</p>
          : conflicts.error ? <Notice tone="error">{(conflicts.error as Error).message}</Notice>
          : <DataTable id="sched-pairs" rows={conflicts.data!.pairs.slice(0, 20)} rowKey={(r) => r.a_name + "|" + r.b_name} empty="No pairs yet." noun={["pair", "pairs"]}
              columns={[
                { key: "a", label: "Course", rowHeader: true, render: (r) => r.a_name },
                { key: "b", label: "and", render: (r) => r.b_name },
                { key: "n", label: "Students", num: true, sort: (r) => r.students, render: (r) => r.students },
                { key: "x", label: "", srLabel: "Runs once", render: (r) => r.singletons === 2 ? <Tag tone="red">Both run once</Tag> : r.singletons ? <Tag tone="amber">One runs once</Tag> : null },
              ]} />}
      </Sheet>
    </>
  );
}

/** How full a course's seats are, as a short bar (over the line is red). */
export function SeatBar({ asked, seats }: { asked: number; seats: number }) {
  const f = seats ? asked / seats : 0;
  return (
    <span className="sc-seatbar" title={`${plural(asked, "request")} for ${plural(seats, "seat")}`}>
      <span className="track"><span className={"fill" + (f > 1 ? " over" : f > 0.9 ? " near" : "")} style={{ width: Math.min(100, f * 100) + "%" }} /></span>
      <span className="u-fine">{seats ? Math.round(f * 100) + "%" : "–"}</span>
    </span>
  );
}
